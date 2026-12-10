"""Sao lưu 2 tiếng một lần: cơ sở dữ liệu và file trong Thư viện.

Trang tự chạy lúc 0:30, 2:30, 4:30... (giờ Việt Nam) trong serve.py, không cần cài thêm gì.
Máy vừa bật lại sau khi mất điện mà bản mới nhất đã cũ quá 2 tiếng thì sao lưu bù ngay.
Muốn sao lưu ngay thì chạy trên Mac Mini, trong thư mục trang:
    .venv/bin/python sao_luu.py

Nơi lưu: BACKUP_DIR trong .env. Bỏ trống thì lưu vào backups/hang-dem/ ngay trong thư mục trang.
Lưu cùng ổ đĩa thì cứu được khi lỡ xoá hay cơ sở dữ liệu hỏng, nhưng không cứu được khi hỏng ổ.
Nên đặt BACKUP_DIR sang ổ cứng gắn ngoài. Xem README, mục Sao lưu.

- Cơ sở dữ liệu: chép bằng cách sao lưu có sẵn của SQLite (an toàn cả khi trang đang chạy),
  kiểm tra bản chép không hỏng. Giữ mọi bản trong KEEP_DAYS ngày gần nhất, cũ hơn thì mỗi ngày giữ một bản
  (bản muộn nhất trong ngày) tới KEEP_DAILY_DAYS ngày.
- Thư viện: chép thêm file mới. File đã xoá trên trang vẫn giữ trong bản sao lưu thêm KEEP_REMOVED_DAYS ngày.
- Không chép .env, vì file đó chứa mật khẩu và mã bí mật.
"""
import logging
import os
import shutil
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from gio import TIMEZONE

log = logging.getLogger("site.backup")

KEEP_DAYS = 3
KEEP_DAILY_DAYS = 30
KEEP_REMOVED_DAYS = 30
INTERVAL_HOURS = 2
RUN_MINUTE = 30
DB_PREFIX = "site-"
HANG_SECONDS = 10 * 60
HANG_TEXT = "Không vào được nơi lưu. Nếu lưu vào iCloud, hãy mở Mac Mini và cho Python quyền đọc ghi iCloud Drive."


class BackupError(Exception):
    """Lý do bằng tiếng Việt, để báo qua Telegram và hiện trong /admin."""


def default_target(base_dir):
    value = os.environ.get("BACKUP_DIR", "").strip()
    return Path(value).expanduser() if value else Path(base_dir) / "backups" / "hang-dem"


def copy_time(path):
    """Giờ ghi trong tên bản sao lưu. Tên khác mẫu thì trả về None, và file đó không bao giờ bị xoá."""
    try:
        return datetime.strptime(path.name, f"{DB_PREFIX}%Y%m%d-%H%M.db")
    except ValueError:
        return None


def copy_times(target):
    return [made for made in map(copy_time, Path(target).glob(f"{DB_PREFIX}*.db")) if made]


def backup_is_due(target, now):
    """Đúng khi chưa có bản nào, hoặc bản mới nhất đã cũ quá một chu kỳ, ví dụ vừa mất điện."""
    times = copy_times(target)
    return not times or now.replace(tzinfo=None) - max(times) >= timedelta(hours=INTERVAL_HOURS)


def remove_old_copies(target, now):
    """Giữ mọi bản trong KEEP_DAYS ngày gần nhất. Cũ hơn thì mỗi ngày chỉ giữ bản muộn nhất, tới KEEP_DAILY_DAYS ngày,
    cũ hơn nữa thì bỏ. Chỉ gọi sau khi vừa chép thành công, nên luôn còn bản mới nhất.
    Mỗi bản khoảng nửa MB, nên 30 ngày chỉ tốn vài chục MB."""
    now = now.replace(tzinfo=None)
    recent = now - timedelta(days=KEEP_DAYS)
    oldest = now - timedelta(days=KEEP_DAILY_DAYS)
    copies = sorted(((made, path) for path in target.glob(f"{DB_PREFIX}*.db") if (made := copy_time(path))), reverse=True)
    kept_days = set()
    for made, path in copies:  # Mới trước, nên bản đầu tiên gặp của mỗi ngày là bản muộn nhất.
        if made >= recent:
            continue
        if made <= oldest or made.date() in kept_days:
            path.unlink()
        else:
            kept_days.add(made.date())


def backup_database(db_path, target, now):
    target.mkdir(parents=True, exist_ok=True)
    # Mất điện giữa lúc chép có thể để lại file dở.
    for leftover in target.glob(f"{DB_PREFIX}*.dang-chep*"):
        leftover.unlink()
    final = target / f"{DB_PREFIX}{now:%Y%m%d-%H%M}.db"
    temp = final.with_suffix(".dang-chep")
    source = sqlite3.connect(db_path, timeout=30)
    dest = sqlite3.connect(temp)
    try:
        source.backup(dest)
        check = dest.execute("PRAGMA integrity_check").fetchone()[0]
    except BaseException:
        dest.close()
        source.close()
        try:
            temp.unlink(missing_ok=True)  # Ổ đầy giữa chừng: không để file dở chiếm chỗ tới lần sau.
        except OSError:
            pass  # Giữ lỗi gốc để báo; lần sau sẽ dọn file dở.
        raise
    dest.close()
    source.close()
    if check != "ok":
        temp.unlink(missing_ok=True)
        raise BackupError("Bản chép cơ sở dữ liệu bị hỏng, chưa thay bản cũ.")
    os.replace(temp, final)
    os.chmod(final, 0o600)
    remove_old_copies(target, now)
    return final


def backup_library(library_dir, target, now):
    """Chép file mới. File đã xoá trên trang thì giữ thêm một thời gian rồi mới bỏ."""
    library_dir = Path(library_dir)
    folder = target / "thu-vien"
    folder.mkdir(parents=True, exist_ok=True)
    present = set()
    copied = 0
    if library_dir.is_dir():
        for path in library_dir.iterdir():
            if not path.is_file() or path.name.startswith("."):
                continue
            present.add(path.name)
            dest = folder / path.name
            (folder / (path.name + ".da-xoa")).unlink(missing_ok=True)
            if not dest.exists() or dest.stat().st_size != path.stat().st_size:
                shutil.copy2(path, dest)
                copied += 1
    limit = (now - timedelta(days=KEEP_REMOVED_DAYS)).timestamp()
    for path in folder.iterdir():
        if path.name not in present and path.is_file():
            # Đánh dấu ngày phát hiện bị xoá bằng thời gian sửa file, quá hạn thì bỏ hẳn.
            marker = path.with_name(path.name + ".da-xoa")
            if path.suffix == ".da-xoa":
                continue
            if not marker.exists():
                marker.touch()
            elif marker.stat().st_mtime < limit:
                path.unlink()
                marker.unlink()
    return copied


def run(db_path, library_dir, target, now=None):
    """Sao lưu một lần. Trả về câu tóm tắt. Lỗi thì BackupError."""
    now = now or datetime.now(TIMEZONE)
    target = Path(target)
    try:
        if target.resolve() == Path(db_path).resolve().parent:
            raise BackupError("BACKUP_DIR không được trùng thư mục data.")
        database = backup_database(db_path, target, now)
        copied = backup_library(library_dir, target, now)
    except (OSError, sqlite3.Error) as error:
        raise BackupError(f"Không sao lưu được: {type(error).__name__}: {error}") from None
    size = database.stat().st_size // 1024
    return f"Sao lưu xong lúc {now:%H:%M %d/%m}: cơ sở dữ liệu {size} KB, {copied} file Thư viện mới, vào {target}."


def next_run(now):
    slot = now.replace(hour=now.hour - now.hour % INTERVAL_HOURS, minute=RUN_MINUTE, second=0, microsecond=0)
    while slot <= now:
        slot += timedelta(hours=INTERVAL_HOURS)
    return slot


def loop(db_path, library_dir, target, record, alert, stop=None, offsite=None):
    """Chạy mãi ở luồng nền: chờ tới mốc kế tiếp, sao lưu, ghi kết quả. Lỗi thì nhắn Telegram.
    Lúc khởi động mà bản mới nhất đã cũ (vừa mất điện) hoặc chưa có bản nào thì sao lưu ngay.
    offsite(now): bước gửi ra ngoài nhà (sao_luu_r2.py) sau khi sao lưu trong máy thành công. Lỗi ở bước này
    chỉ báo riêng, không làm hỏng bản trong máy."""

    # Ghi kết quả và nhắn Telegram không được làm hỏng nhau, cũng không được làm chết vòng lặp:
    # ổ đầy thì ghi vào cơ sở dữ liệu cũng lỗi, nhưng tin báo lỗi vẫn phải tới được bạn.
    def note(message):
        try:
            record(message)
        except Exception as error:
            log.warning("Không ghi được kết quả sao lưu: %s", type(error).__name__)

    def warn(text):
        try:
            alert(text)
        except Exception as error:
            log.warning("Không báo được lỗi sao lưu: %s", type(error).__name__)

    def attempt(only_if_due=False):
        try:
            if only_if_due and not backup_is_due(target, datetime.now(TIMEZONE)):
                return
            now = datetime.now(TIMEZONE)
            message = run(db_path, library_dir, target, now)
            if offsite:
                try:
                    extra = offsite(now)
                    if extra:
                        message = f"{message} {extra}"
                except Exception as error:
                    reason = str(error) if type(error).__name__ in ("OffsiteError", "R2Error") else type(error).__name__
                    warn(f"Gửi bản sao lưu lên R2 bị lỗi: {reason} Bản trong máy vẫn lưu bình thường.")
                    message = f"{message} R2 LỖI: {reason}"
            note(message)
            log.info(message)
        except BackupError as error:
            log.warning("%s", error)
            warn(f"Sao lưu vừa rồi bị lỗi: {error}")
            note(f"LỖI: {error}")
        except Exception as error:  # Vòng nền không được chết.
            log.warning("Sao lưu gặp lỗi: %s", type(error).__name__)

    def guarded(**options):
        # macOS có thể giữ lệnh mở thư mục iCloud rất lâu để chờ người bấm cho phép. Treo thì báo, không im lặng.
        worker = threading.Thread(target=attempt, kwargs=options, daemon=True)
        worker.start()
        worker.join(HANG_SECONDS)
        if worker.is_alive():
            note(f"LỖI: {HANG_TEXT}")
            log.warning("%s", HANG_TEXT)
            warn(f"Sao lưu đang bị treo. {HANG_TEXT}")
            worker.join()

    guarded(only_if_due=True)
    while not (stop and stop.is_set()):
        now = datetime.now(TIMEZONE)
        wait = (next_run(now) - now).total_seconds()
        if stop:
            if stop.wait(wait):
                return
        else:
            time.sleep(wait)
        guarded()


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    sys.path.insert(0, str(base))
    from dotenv import load_dotenv

    load_dotenv(base / ".env")
    db = Path(os.environ.get("SITE_DB_PATH", base / "data" / "site.db"))
    try:
        print(run(db, db.parent / "thu-vien", default_target(base)))
    except BackupError as problem:
        print(problem)
        sys.exit(1)
