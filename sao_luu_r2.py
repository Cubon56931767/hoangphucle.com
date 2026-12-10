"""Gửi bản sao lưu ra ngoài nhà, lên Cloudflare R2, đã mã hoá trước khi rời Mac Mini.

Vì sao: sao lưu 2 tiếng một lần (sao_luu.py) đang nằm trên iCloud hoặc cùng ổ. Cháy nhà, mất máy, hay tài khoản
iCloud gặp sự cố thì vẫn còn một bản ở Cloudflare. Cloudflare chỉ thấy chữ đã mã hoá: không có R2_BACKUP_KEY
thì không ai đọc được, kể cả Cloudflare.

Cách chạy: trang tự gửi mỗi ngày một lần, ngay sau lần sao lưu đầu tiên của ngày (thường lúc 0:30).
    - Cơ sở dữ liệu: co-so-du-lieu/site-YYYYMMDD-HHMM.db.mahoa (bản mới nhất vừa sao lưu).
    - Thư viện: thu-vien/<tên file>.mahoa, chỉ gửi file mới hoặc đổi cỡ.
    - LaTeX Editor: latex-tep/<số file>.mahoa (ảnh, PDF khách tải lên), chỉ gửi file mới hoặc vừa đổi.
Xoá bản cũ: đặt luật tự xoá (Object lifecycle) cho tiền tố co-so-du-lieu/ trên dashboard, ví dụ sau 90 ngày.

Cần thêm trong .env, ngoài 4 dòng R2_ ở r2.py:
    R2_BACKUP_KEY   khoá mã hoá, tạo bằng: python3 sao_luu_r2.py tao-khoa
                    Cất một bản trong trình quản lý mật khẩu. Mất khoá này là mất mọi bản sao lưu trên R2.

Lệnh (chạy trên Mac Mini, trong thư mục trang, trừ tao-khoa chạy ở đâu cũng được):
    python3 sao_luu_r2.py tao-khoa              in một khoá mới
    .venv/bin/python sao_luu_r2.py thu          thử ghi, đọc, xoá một file nhỏ trên R2
    .venv/bin/python sao_luu_r2.py gui          gửi ngay (không chờ tới ngày mai)
    .venv/bin/python sao_luu_r2.py gui-du-an    gửi ngay dữ liệu các dự án khác (R2_DU_AN_KHAC, xem du_an_khac.py)
    .venv/bin/python sao_luu_r2.py danh-sach [tiền tố]
    .venv/bin/python sao_luu_r2.py tai-ve <tên trên R2> <file ra>    tải và giải mã
    .venv/bin/python sao_luu_r2.py giai-ma <file .mahoa> <file ra>   giải mã file đã tải bằng dashboard
    .venv/bin/python sao_luu_r2.py cat-tru <file> [tiền tố]          cất một file cũ (nhật ký, dữ liệu cũ) lên R2, mã hoá
"""
import base64
import binascii
import json
import os
import secrets
import sys
from datetime import datetime
from pathlib import Path

import r2

MAGIC = b"HPL-R2-1\n"
NONCE_BYTES = 12
DB_PREFIX = "co-so-du-lieu/"
LIBRARY_PREFIX = "thu-vien/"
ARCHIVE_PREFIX = "cat-tru/"
# File nhị phân của LaTeX Editor (ảnh, PDF, phông khách tải lên), nằm ở data/latex/tep/<số>. Chữ của file .tex
# nằm trong cơ sở dữ liệu nên đã theo bản sao lưu cơ sở dữ liệu. Thư mục data/latex/dich và ra chỉ là bộ đệm dịch.
LATEX_PREFIX = "latex-tep/"
# Bản không mã hoá của file Thư viện, để khách tải thẳng từ R2 (chỉ khi R2_THU_VIEN_TAI=1).
PUBLIC_LIBRARY_PREFIX = "thu-vien-tai/"
SUFFIX = ".mahoa"
STATE_NAME = "r2-da-gui.json"


class OffsiteError(Exception):
    """Lý do bằng tiếng Việt, báo qua Telegram và hiện trong /admin."""


def new_key():
    return base64.b64encode(secrets.token_bytes(32)).decode()


def load_key(environ=None):
    environ = os.environ if environ is None else environ
    text = environ.get("R2_BACKUP_KEY", "").strip()
    if not text:
        return None
    try:
        key = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise OffsiteError("R2_BACKUP_KEY không đúng dạng. Tạo lại bằng: python3 sao_luu_r2.py tao-khoa")
    return key


def enabled(environ=None):
    environ = os.environ if environ is None else environ
    return not r2.missing(environ) and bool(environ.get("R2_BACKUP_KEY", "").strip())


def _aead(key):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise OffsiteError("Thiếu thư viện cryptography. Chạy: .venv/bin/python -m pip install -r requirements.txt") from None
    return AESGCM(key)


def encrypt(key, data):
    """AES-256-GCM: vừa giấu nội dung, vừa phát hiện nếu file bị sửa hay hỏng."""
    nonce = secrets.token_bytes(NONCE_BYTES)
    return MAGIC + nonce + _aead(key).encrypt(nonce, data, MAGIC)


def decrypt(key, blob):
    if not blob.startswith(MAGIC):
        raise OffsiteError("File này không phải bản sao lưu đã mã hoá của trang.")
    nonce = blob[len(MAGIC):len(MAGIC) + NONCE_BYTES]
    try:
        return _aead(key).decrypt(nonce, blob[len(MAGIC) + NONCE_BYTES:], MAGIC)
    except OffsiteError:
        raise
    except Exception:
        raise OffsiteError("Giải mã không được: sai khoá, hoặc file bị hỏng.") from None


def _read_state(path):
    try:
        state = json.loads(Path(path).read_text())
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(path, state):
    path = Path(path)
    temp = path.with_suffix(".tam")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    os.replace(temp, path)


def latest_copy(target):
    """Bản sao lưu cơ sở dữ liệu mới nhất trong thư mục sao lưu."""
    import sao_luu

    copies = sorted((made, path) for path in Path(target).glob(f"{sao_luu.DB_PREFIX}*.db") if (made := sao_luu.copy_time(path)))
    return copies[-1][1] if copies else None


def push(client, key, target, library_dir, state_path, now, force=False):
    """Gửi bản cơ sở dữ liệu mới nhất (mỗi ngày một lần) và file Thư viện mới. Trả câu tóm tắt."""
    state = _read_state(state_path)
    parts = []
    today = now.strftime("%Y%m%d")
    if force or state.get("ngay") != today:
        copy = latest_copy(target)
        if copy is None:
            raise OffsiteError("Chưa có bản sao lưu nào trong máy để gửi lên R2.")
        client.put(DB_PREFIX + copy.name + SUFFIX, encrypt(key, copy.read_bytes()))
        state["ngay"] = today
        state["ban-cuoi"] = copy.name
        _write_state(state_path, state)
        parts.append(f"cơ sở dữ liệu {copy.stat().st_size // 1024} KB")
    sent = state.setdefault("thu-vien", {})
    count = 0
    library_dir = Path(library_dir)
    if library_dir.is_dir():
        for path in sorted(library_dir.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            size = path.stat().st_size
            if sent.get(path.name) == size:
                continue
            client.put(LIBRARY_PREFIX + path.name + SUFFIX, encrypt(key, path.read_bytes()))
            sent[path.name] = size
            _write_state(state_path, state)  # Ghi ngay từng file, lỡ đứt giữa chừng thì lần sau không gửi lại.
            count += 1
    if count:
        parts.append(f"{count} file Thư viện")
    count = _push_latex(client, key, Path(library_dir).parent / "latex" / "tep", state, state_path)
    if count:
        parts.append(f"{count} file LaTeX")
    if serve_library_from_r2():
        mirrored = state.setdefault("thu-vien-tai", {})
        fresh = 0
        if library_dir.is_dir():
            for path in sorted(library_dir.iterdir()):
                if not path.is_file() or path.name.startswith(".") or mirrored.get(path.name) == path.stat().st_size:
                    continue
                client.put(PUBLIC_LIBRARY_PREFIX + path.name, path.read_bytes())
                mirrored[path.name] = path.stat().st_size
                _write_state(state_path, state)
                fresh += 1
        if fresh:
            parts.append(f"{fresh} file cho khách tải")
    return ("R2: đã gửi " + ", ".join(parts) + ".") if parts else ""


def _push_latex(client, key, folder, state, state_path):
    """Gửi file nhị phân mới hay vừa ghi đè của LaTeX Editor. Nhận ra file đổi nhờ cỡ và giờ sửa."""
    if not folder.is_dir():
        return 0
    sent = state.setdefault("latex-tep", {})
    count = 0
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        info = path.stat()
        mark = f"{info.st_size}:{info.st_mtime_ns}"
        if sent.get(path.name) == mark:
            continue
        client.put(LATEX_PREFIX + path.name + SUFFIX, encrypt(key, path.read_bytes()))
        sent[path.name] = mark
        _write_state(state_path, state)
        count += 1
    return count


def serve_library_from_r2(environ=None):
    environ = os.environ if environ is None else environ
    return environ.get("R2_THU_VIEN_TAI", "").strip() == "1" and not r2.missing(environ)


def library_download_url(stored, size, filename, content_type, state_path):
    """Đường dẫn tải tạm thời từ R2 cho file Thư viện, hay None để trang tự gửi file như cũ.
    Chỉ dùng khi file đã chép lên R2 đúng cỡ hiện tại, nên file mới tải lên vẫn tải được ngay từ Mac Mini."""
    if not serve_library_from_r2():
        return None
    if _read_state(state_path).get("thu-vien-tai", {}).get(stored) != size:
        return None
    client = r2.Client.from_env()
    disposition = "attachment; filename*=UTF-8''" + r2.quote(filename)
    return client.presigned_url(PUBLIC_LIBRARY_PREFIX + stored, expires=300, query={
        "response-content-disposition": disposition, "response-content-type": content_type,
    })


def offsite_step(base_dir, db_path, library_dir, target):
    """Hàm cho sao_luu.loop gọi sau mỗi lần sao lưu thành công. None nếu R2 chưa bật.
    Gồm: gửi bản sao lưu mã hoá (khi có R2_BACKUP_KEY) và dữ liệu các dự án khác."""
    import du_an_khac

    if not enabled():
        return None
    state_path = Path(db_path).parent / STATE_NAME

    def step(now):
        parts, problems = [], []
        if enabled():
            try:
                parts.append(push(r2.Client.from_env(), load_key(), target, library_dir, state_path, now))
            except (OffsiteError, r2.R2Error) as error:
                problems.append(str(error))
            except OSError as error:
                problems.append(f"{type(error).__name__}: {error}")
            if os.environ.get(du_an_khac.ENV_NAME, "").strip():
                try:
                    state = _read_state(state_path)
                    summary, failed = du_an_khac.push(r2.Client.from_env(), load_key(), now, state)
                    _write_state(state_path, state)
                    parts.append(summary)
                    problems.extend("Dự án " + item for item in failed)
                except (OffsiteError, OSError) as error:
                    problems.append(f"Dự án khác: {error}")
        # Trang dự phòng giờ chụp 3 tiếng một lần trong may_du_phong.loop, không chụp ở đây nữa.
        if problems:
            raise OffsiteError(" ".join(problems))
        return " ".join(part for part in parts if part)

    return step


# --- Dòng lệnh ---

def _setup():
    base = Path(__file__).resolve().parent
    sys.path.insert(0, str(base))
    try:
        from dotenv import load_dotenv

        load_dotenv(base / ".env")
    except ImportError:
        pass
    return base


def _need_client():
    lacking = r2.missing()
    if lacking:
        raise OffsiteError("Thiếu trong .env: " + ", ".join(lacking) + ". Xem SANG-MAI-R2.md.")
    return r2.Client.from_env()


def _need_key():
    key = load_key()
    if key is None:
        raise OffsiteError("Thiếu R2_BACKUP_KEY trong .env. Xem SANG-MAI-R2.md.")
    return key


def main(argv):
    command = argv[1] if len(argv) > 1 else ""
    if command == "tao-khoa":
        print(new_key())
        print("Cất dòng trên vào trình quản lý mật khẩu NGAY, rồi mới đưa vào .env. Mất khoá là mất mọi bản trên R2.",
              file=sys.stderr)
        return 0
    base = _setup()
    import sao_luu

    db = Path(os.environ.get("SITE_DB_PATH", base / "data" / "site.db"))
    try:
        if command == "thu":
            client, key = _need_client(), _need_key()
            name = f"thu/thu-{datetime.now():%Y%m%d-%H%M%S}{SUFFIX}"
            sample = secrets.token_bytes(64)
            client.put(name, encrypt(key, sample))
            back = client.get(name)
            client.delete(name)
            if back is None or decrypt(key, back) != sample:
                raise OffsiteError("Ghi được nhưng đọc lại không khớp.")
            print(f"R2 chạy tốt: ghi, đọc, giải mã, xoá một file thử trong bucket {client.bucket}.")
        elif command == "gui":
            client, key = _need_client(), _need_key()
            sao_luu.run(db, db.parent / "thu-vien", sao_luu.default_target(base))
            print(push(client, key, sao_luu.default_target(base), db.parent / "thu-vien", db.parent / STATE_NAME,
                       datetime.now(), force=True) or "Không có gì mới để gửi.")
        elif command == "gui-du-an":
            import du_an_khac

            client, key = _need_client(), _need_key()
            if not du_an_khac.sources():
                raise OffsiteError(f"Chưa có dòng {du_an_khac.ENV_NAME} trong .env. Xem du_an_khac.py.")
            summary, failed = du_an_khac.push(client, key, datetime.now(), {})
            print(("R2: đã gửi " + summary + ".") if summary else "Không gửi được dự án nào.")
            for item in failed:
                print("Lỗi " + item)
            if failed:
                return 1
        elif command == "danh-sach":
            client = _need_client()
            items = client.list(argv[2] if len(argv) > 2 else "")
            for name, size, modified in items:
                print(f"{modified[:16]:16}  {size / 1024:10.0f} KB  {name}")
            print(f"{len(items)} file.")
        elif command == "tai-ve" and len(argv) == 4:
            client, key = _need_client(), _need_key()
            blob = client.get(argv[2])
            if blob is None:
                raise OffsiteError("Không có file này trên R2. Xem tên đúng bằng lệnh danh-sach.")
            _save(argv[3], decrypt(key, blob))
        elif command == "giai-ma" and len(argv) == 4:
            _save(argv[3], decrypt(_need_key(), Path(argv[2]).read_bytes()))
        elif command == "cat-tru" and len(argv) in (3, 4):
            client, key = _need_client(), _need_key()
            path = Path(argv[2])
            prefix = (argv[3].strip("/") + "/") if len(argv) == 4 else ""
            name = ARCHIVE_PREFIX + prefix + path.name + SUFFIX
            client.put(name, encrypt(key, path.read_bytes()))
            print(f"Đã cất {path.name} ({path.stat().st_size // 1024} KB) lên R2: {name}. File trong máy vẫn còn.")
        else:
            print(__doc__.split("Lệnh", 1)[1].split("\n", 1)[1])
            return 2
    except (OffsiteError, r2.R2Error, sao_luu.BackupError, ValueError) as problem:
        print(problem)
        return 1
    return 0


def _save(out, data):
    out = Path(out)
    if out.exists():
        raise OffsiteError(f"{out} đã có. Chọn tên khác để không ghi đè.")
    out.write_bytes(data)
    os.chmod(out, 0o600)
    print(f"Đã giải mã ra {out} ({len(data) // 1024} KB).")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
