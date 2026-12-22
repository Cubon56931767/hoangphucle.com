"""Máy dự phòng: MacBook tự nhận khách khi Mac Mini mất điện hay mất mạng, rồi tự trả lại khi Mac Mini chạy lại.

Ba lớp, từ ngoài vào:
1. Mac Mini chạy bình thường: mọi khách vào Mac Mini như cũ.
2. Mac Mini tắt, MacBook đang mở: MacBook chạy một bản sao của trang ở chế độ CHỈ ĐỌC (CHE_DO_DU_PHONG=1 trong
   app.py) và nối vào cùng Cloudflare Tunnel. Khách đọc bài, tải file LaTeX, dùng Tài liệu tham khảo như thường.
3. Cả hai máy tắt: Worker trên Cloudflare hiện bản chụp các trang chính (du_phong.py) và cho người dùng LaTeX
   tải dự án của mình (latex_du_phong.py).

Vì sao MacBook chỉ đọc: SQLite không ghép được hai bản cùng bị ghi. Nếu MacBook cũng nhận lời nhắn, đơn Sàn ảo...
thì khi Mac Mini chạy lại sẽ có hai bản dữ liệu khác nhau và phải bỏ một bản. Chỉ đọc thì không mất gì: Mac Mini
luôn là nơi duy nhất ghi, MacBook chỉ cầm tạm một bản chép.

Phần chạy trên Mac Mini (loop, trong serve.py):
    - Mỗi phút ghi nhịp tim may-du-phong/nhip.json lên R2 (bucket sao lưu), khi .env có MAY_DU_PHONG_GUI=1.
    - Mỗi MAY_DU_PHONG_PHUT phút (mặc định 15), nếu cơ sở dữ liệu có đổi: chụp bằng lệnh sao lưu của SQLite, nén,
      mã hoá bằng R2_BACKUP_KEY rồi ghi đè may-du-phong/site.db.gz.mahoa. Chỉ một file, ghi đè, không đầy bucket.
    - 3 tiếng một lần chụp trang dự phòng, 30 phút một lần đẩy bản xuất LaTeX (khi có R2_BUCKET_DU_PHONG).

Phần chạy trên MacBook (LaunchAgent của tài khoản, không cần sudo), cài bằng:
    python3 may_du_phong.py cai-dat          (chạy trong ~/personal-site trên MacBook)
    - Chép nguyên thư mục trang từ Mac Mini qua Tailscale về ~/hoangphucle-du-phong (code, bài, file Thư viện,
      file LaTeX, .env, tunnel). Không chép cơ sở dữ liệu (lấy bản mới nhất từ R2 lúc cần).
    - Mỗi phút xem nhịp tim. Nhịp cũ quá 3 phút VÀ hoangphucle.com không trả lời (hay đang hiện trang dự phòng)
      hai lần liền thì nhận khách: tải bản dữ liệu mới nhất từ R2, bật trang chỉ đọc, bật tunnel.
    - Nhịp tim mới trở lại thì trả khách: tắt tunnel trước, rồi tắt trang.
    - Lúc Mac Mini chạy: 15 phút một lần chép lại thư mục trang để bản sao luôn mới.

Lệnh khác (trên MacBook): trang-thai, dong-bo, nhan-khach, tra-khach, go-cai-dat.
"""
import gzip
import json
import logging
import os
import plistlib
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import r2

BASE = Path(__file__).resolve().parent
PREFIX = "may-du-phong/"
HEARTBEAT_KEY = PREFIX + "nhip.json"
DB_KEY = PREFIX + "site.db.gz.mahoa"
DB_INFO_KEY = PREFIX + "ban.json"

HEARTBEAT_SECONDS = 60
SNAPSHOT_SECONDS = 3 * 3600
LATEX_SECONDS = 30 * 60
STALE_SECONDS = 180  # Nhịp cũ hơn mức này mới tính là Mac Mini có thể đã tắt.
FRESH_SECONDS = 120  # Nhịp mới hơn mức này thì Mac Mini đã chạy lại.
FAILS_TO_TAKE_OVER = 2
TAKE_OVER_GRACE = 300  # Vừa nhận khách: chờ chừng này cho trang và tunnel lên rồi mới coi tunnel tắt là mất.
SYNC_SECONDS = 15 * 60

PUBLIC_URL = "https://hoangphucle.com/"
AGENT = "hoangphucle-du-phong/1 (bot; kiem tra)"
LABEL_WATCH = "com.hoangphucle.du-phong.canh"
LABEL_SITE = "com.hoangphucle.du-phong.site"
LABEL_TUNNEL = "com.hoangphucle.du-phong.tunnel"
MAIN_DIR_ON_MINI = "/Users/chumay/personal-site"
# Không chép: môi trường Python của Mac Mini, nhật ký, bản sao lưu, bộ đệm, và cơ sở dữ liệu đang chạy
# (chép file SQLite đang được ghi có thể ra bản hỏng; bản đúng lấy từ R2).
RSYNC_EXCLUDES = (".venv", ".git", "logs", "backups", "tmp", "__pycache__", "node_modules", ".claude",
                  "data/site.db", "data/site.db-wal", "data/site.db-shm", "data/*.db", "data/*.db-*",
                  "data/latex/dich", "content/tuong-pixel", "content/phan-tich-the", "data/may-du-phong.json")

log = logging.getLogger("site.may-du-phong")


def _now():
    return datetime.now(timezone.utc)


def _setting(name, default=""):
    return os.environ.get(name, default).strip()


# ---------------------------------------------------------------- Mac Mini


def sending_enabled(environ=None):
    import sao_luu_r2

    environ = os.environ if environ is None else environ
    return environ.get("MAY_DU_PHONG_GUI", "").strip() == "1" and sao_luu_r2.enabled(environ)


def heartbeat(client, now=None):
    now = now or _now()
    body = {"luc": now.isoformat(timespec="seconds"), "may": socket.gethostname()[:60]}
    client.put(HEARTBEAT_KEY, json.dumps(body).encode(), "application/json")


def db_signature(db_path):
    parts = []
    for suffix in ("", "-wal"):
        path = Path(str(db_path) + suffix)
        if path.exists():
            info = path.stat()
            parts.append(f"{info.st_size}:{info.st_mtime_ns}")
    return "|".join(parts)


def hot_copy(client, key, db_path, now=None):
    """Chụp cơ sở dữ liệu bằng lệnh sao lưu của SQLite (đúng cả khi trang đang ghi), nén, mã hoá, gửi lên R2."""
    import sao_luu_r2

    now = now or _now()
    with tempfile.TemporaryDirectory(dir=Path(db_path).parent) as folder:
        copy = Path(folder) / "chup.db"
        source = sqlite3.connect(db_path, timeout=30)
        target = sqlite3.connect(copy)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        raw = copy.read_bytes()
    packed = gzip.compress(raw, compresslevel=6)
    client.put(DB_KEY, sao_luu_r2.encrypt(key, packed))
    info = {"luc": now.isoformat(timespec="seconds"), "byte": len(raw), "nen": len(packed)}
    client.put(DB_INFO_KEY, json.dumps(info).encode(), "application/json")
    return info


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    path = Path(path)
    temp = path.with_suffix(".tam")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(temp, path)


def tick(db_path, latex_dir, state_path, now_ts, environ=None, clients=None):
    """Một vòng việc của Mac Mini. Trả danh sách lỗi (chữ tiếng Việt, không có khoá). clients chỉ để kiểm thử."""
    import du_phong
    import latex_du_phong
    import sao_luu_r2

    environ = os.environ if environ is None else environ
    clients = clients or {}
    state = _read_json(state_path)
    problems = []
    if sending_enabled(environ):
        try:
            client = clients.get("sao-luu") or r2.Client.from_env(environ)
            heartbeat(client)
            every = max(5, int(environ.get("MAY_DU_PHONG_PHUT", "15") or 15)) * 60
            signature = db_signature(db_path)
            if now_ts - state.get("db-luc", 0) >= every and signature != state.get("db-dau"):
                hot_copy(client, sao_luu_r2.load_key(environ), db_path)
                state.update({"db-luc": now_ts, "db-dau": signature})
        except (r2.R2Error, sao_luu_r2.OffsiteError, OSError, sqlite3.Error) as error:
            problems.append(f"Máy dự phòng: {error}")
    if du_phong.enabled(environ):
        client = clients.get("du-phong") or du_phong.client_from_env()
        if now_ts - state.get("chup-luc", 0) >= SNAPSHOT_SECONDS:
            try:
                du_phong.snapshot(client, datetime.now())
                state["chup-luc"] = now_ts
            except (du_phong.SnapshotError, r2.R2Error) as error:
                problems.append(f"Trang dự phòng: {error}")
                state["chup-luc"] = now_ts - SNAPSHOT_SECONDS + 600  # Lỗi thì 10 phút sau thử lại.
        if now_ts - state.get("latex-luc", 0) >= LATEX_SECONDS:
            try:
                latex_du_phong.xuat(client, db_path, latex_dir, state)
                state["latex-luc"] = now_ts
            except (r2.R2Error, OSError, sqlite3.Error) as error:
                problems.append(f"LaTeX dự phòng: {error}")
                state["latex-luc"] = now_ts - LATEX_SECONDS + 600
    _write_json(state_path, state)
    return problems


def loop(db_path, latex_dir, alert=None):
    """Chạy suốt trong serve.py. Lỗi chỉ báo Telegram khi mới bắt đầu lỗi, không nhắn mỗi phút."""
    state_path = Path(db_path).parent / "may-du-phong.json"
    time.sleep(30)  # Để trang khởi động xong rồi mới chụp.
    failing = False
    while True:
        try:
            problems = tick(db_path, latex_dir, state_path, time.time())
        except Exception as error:  # Không để một lỗi lạ dừng cả vòng.
            problems = [f"Máy dự phòng: lỗi {type(error).__name__}"]
        if problems:
            log.warning(" ".join(problems))
            if not failing and alert:
                alert("Sao lưu cho máy dự phòng đang lỗi: " + " ".join(problems))
        failing = bool(problems)
        time.sleep(HEARTBEAT_SECONDS)


# ---------------------------------------------------------------- MacBook


def mirror_dir():
    return Path(_setting("MAY_DU_PHONG_THU_MUC") or Path.home() / "hoangphucle-du-phong").expanduser()


def ssh_target():
    return _setting("MAY_DU_PHONG_SSH") or "chumay@may-chu"


def ssh_key():
    return str(Path(_setting("MAY_DU_PHONG_KHOA_SSH") or "~/.ssh/khoa_may_chu").expanduser())


def heartbeat_age(client, now=None):
    """Số giây từ nhịp tim gần nhất của Mac Mini, hay None nếu chưa có. R2 lỗi thì ném r2.R2Error."""
    data = client.get(HEARTBEAT_KEY)
    if not data:
        return None
    try:
        then = datetime.fromisoformat(json.loads(data)["luc"])
    except (ValueError, KeyError, TypeError):
        return None
    return ((now or _now()) - then).total_seconds()


def public_site_down(opener=urllib.request.urlopen):
    """Trang thật có đang hỏng không, nhìn từ Internet. Trang dự phòng của Worker cũng tính là hỏng."""
    request = urllib.request.Request(PUBLIC_URL + "?kiem-may-du-phong=1", headers={"User-Agent": AGENT})
    try:
        with opener(request, timeout=20) as response:
            return response.headers.get("x-trang-du-phong") == "1" or response.status >= 500
    except urllib.error.HTTPError as error:
        return error.code >= 500 or error.headers.get("x-trang-du-phong") == "1"
    except (urllib.error.URLError, OSError):
        return True


def rsync_binary():
    """macOS chỉ có openrsync ở /usr/bin, từng bỏ sót file. Có rsync thật (Homebrew) thì dùng bản đó."""
    for path in ("~/.homebrew/bin/rsync", "/opt/homebrew/bin/rsync", "/usr/local/bin/rsync"):
        full = Path(path).expanduser()
        if full.is_file() and os.access(full, os.X_OK):
            return str(full)
    return "rsync"


NEEDED_FILES = (".env", "serve.py", "app.py", "requirements.txt", "tunnel/config.yml", "bin/cloudflared")


def sync_from_mini(mirror, run=subprocess.run):
    """Chép thư mục trang từ Mac Mini (qua Tailscale). Không xoá gì ở MacBook. Trả True nếu chép được."""
    mirror.mkdir(parents=True, exist_ok=True)
    command = [rsync_binary(), "-az", "--timeout=60", "-e",
               f"ssh -i {ssh_key()} -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=10"]
    for item in RSYNC_EXCLUDES:
        command += ["--exclude", "/" + item]
    command += [f"{ssh_target()}:personal-site/", str(mirror) + "/"]
    result = run(command, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        log.warning("Chép từ Mac Mini lỗi (mã %s): %s", result.returncode, (result.stderr or "")[-300:])
        return False
    missing = [name for name in NEEDED_FILES if not (mirror / name).exists()]
    if missing:
        log.warning("Chép xong mà thiếu: %s", ", ".join(missing))
        return False
    for secret in (mirror / ".env", mirror / "tunnel"):
        if secret.exists():
            os.chmod(secret, 0o700 if secret.is_dir() else 0o600)
    return True


def tunnel_config(mirror):
    """config.yml của Mac Mini ghi đường dẫn tuyệt đối /Users/chumay/...; đổi sang thư mục bản sao."""
    source = mirror / "tunnel" / "config.yml"
    target = mirror / "tunnel" / "config-du-phong.yml"
    text = source.read_text().replace(MAIN_DIR_ON_MINI, str(mirror))
    target.write_text(text)
    os.chmod(target, 0o600)
    return target


def restore_db(client, key, mirror):
    """Lấy bản dữ liệu mới nhất: bản chụp 15 phút, thiếu thì bản sao lưu ngày gần nhất. Kiểm tra trước khi dùng."""
    import sao_luu_r2

    blob = client.get(DB_KEY)
    packed = True
    if blob is None:
        daily = sorted(name for name, _, _ in client.list(sao_luu_r2.DB_PREFIX))
        if not daily:
            raise sao_luu_r2.OffsiteError("Chưa có bản dữ liệu nào trên R2.")
        blob, packed = client.get(daily[-1]), False
    data = sao_luu_r2.decrypt(key, blob)
    if packed:
        data = gzip.decompress(data)
    folder = mirror / "data"
    folder.mkdir(parents=True, exist_ok=True)
    fresh = folder / "site.db.moi"
    fresh.write_bytes(data)
    check = sqlite3.connect(fresh)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sao_luu_r2.OffsiteError("Bản dữ liệu tải về bị hỏng.")
    finally:
        check.close()
    for suffix in ("-wal", "-shm"):
        Path(str(folder / "site.db") + suffix).unlink(missing_ok=True)  # Đi kèm bản cũ, bản mới không cần.
    os.replace(fresh, folder / "site.db")


def _launch_agents_dir():
    return Path.home() / "Library" / "LaunchAgents"


def _plist_path(label, mirror=None):
    """launchd nạp mọi plist trong ~/Library/LaunchAgents mỗi lần đăng nhập, nên ở đó chỉ có máy canh. Trang và
    tunnel nằm trong thư mục bản sao và chỉ được nạp (bootstrap) lúc nhận khách."""
    if label == LABEL_WATCH:
        return _launch_agents_dir() / f"{label}.plist"
    return (mirror or mirror_dir()) / "launchd-du-phong" / f"{label}.plist"


def write_plists(mirror):
    """Ba LaunchAgent. Chỉ máy canh tự chạy; trang và tunnel chỉ bật khi nhận khách."""
    logs = mirror / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    python = str(mirror / ".venv" / "bin" / "python")
    agents = {
        LABEL_WATCH: {"ProgramArguments": [python, str(mirror / "may_du_phong.py"), "canh"], "StartInterval": 60,
                      "RunAtLoad": True, "StandardOutPath": str(logs / "du-phong.log"),
                      "StandardErrorPath": str(logs / "du-phong.log")},
        LABEL_SITE: {"ProgramArguments": [python, str(mirror / "serve.py")], "KeepAlive": True, "RunAtLoad": True,
                     "EnvironmentVariables": {"CHE_DO_DU_PHONG": "1"}, "ThrottleInterval": 10,
                     "StandardOutPath": str(logs / "site.log"), "StandardErrorPath": str(logs / "site.log")},
        LABEL_TUNNEL: {"ProgramArguments": [str(mirror / "bin" / "cloudflared"), "tunnel", "--config",
                                            str(mirror / "tunnel" / "config-du-phong.yml"), "run"],
                       "KeepAlive": True, "RunAtLoad": True, "ThrottleInterval": 10,
                       "StandardOutPath": str(logs / "tunnel.log"), "StandardErrorPath": str(logs / "tunnel.log")},
    }
    for label, body in agents.items():
        path = _plist_path(label, mirror)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(plistlib.dumps({"Label": label, "WorkingDirectory": str(mirror), **body}))
    for label in (LABEL_SITE, LABEL_TUNNEL):
        # Bản cài trước 18/12/2026 để trang và tunnel ở đây, nên chúng tự chạy mỗi lần đăng nhập MacBook.
        (_launch_agents_dir() / f"{label}.plist").unlink(missing_ok=True)


def _launchctl(*args, run=subprocess.run):
    return run(["launchctl", *args], capture_output=True, text=True)


def start_agent(label, mirror=None, run=subprocess.run):
    _launchctl("bootstrap", f"gui/{os.getuid()}", str(_plist_path(label, mirror)), run=run)


def stop_agent(label, run=subprocess.run):
    """Trả True nếu việc đó đang chạy và vừa bị tắt."""
    return _launchctl("bootout", f"gui/{os.getuid()}/{label}", run=run).returncode == 0


def agent_loaded(label, run=subprocess.run):
    return _launchctl("print", f"gui/{os.getuid()}/{label}", run=run).returncode == 0


def _wait_for_site(seconds=90):
    for _ in range(seconds // 3):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8090/", timeout=5):
                return True
        except urllib.error.HTTPError:
            return True
        except (urllib.error.URLError, OSError):
            time.sleep(3)
    return False


def _port_busy():
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", 8090)) == 0


def _tell_owner(text):
    import telegram

    token, chat = _setting("TELEGRAM_BOT_TOKEN"), _setting("TELEGRAM_CHAT_ID")
    if token and chat:
        try:
            telegram.call(token, "sendMessage", {"chat_id": chat, "text": text})
        except Exception as error:
            log.warning("Không nhắn được Telegram: %s", type(error).__name__)


def take_over(client, key, mirror):
    if _port_busy():
        raise RuntimeError("Cổng 8090 trên MacBook đang bận (có thể là bản đang thử). Tắt nó rồi để máy tự thử lại.")
    restore_db(client, key, mirror)
    tunnel_config(mirror)
    start_agent(LABEL_SITE, mirror)
    if not _wait_for_site():
        stop_agent(LABEL_SITE)
        raise RuntimeError("Trang chỉ đọc trên MacBook không lên. Xem logs/site.log trong thư mục bản sao.")
    start_agent(LABEL_TUNNEL, mirror)


def give_back():
    stop_agent(LABEL_TUNNEL)  # Tắt tunnel trước để khách không bị đưa vào trang đang tắt.
    time.sleep(5)
    stop_agent(LABEL_SITE)


def watch_once(now_ts=None, client=None, key=None, mirror=None, down=None, sync=None, take=None, give=None,
               stop=None, loaded=None):
    """Một lần canh (LaunchAgent gọi mỗi phút). Các tham số sau now_ts chỉ để kiểm thử. Trả câu mô tả việc đã làm."""
    import sao_luu_r2

    now_ts = time.time() if now_ts is None else now_ts
    mirror = mirror or mirror_dir()
    state_path = mirror / "data" / "may-du-phong.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state = _read_json(state_path)
    stop = stop or stop_agent
    loaded = loaded or agent_loaded
    # Chưa nhận khách thì trang và tunnel của MacBook phải tắt, ai bật cũng vậy. Tunnel thừa làm Cloudflare chia khách
    # sang MacBook (18/12/2026): anh. và the-gioi. ra lỗi 502, hoangphucle.com ra bản chỉ đọc.
    if not state.get("dang-nhan") and any([stop(LABEL_TUNNEL), stop(LABEL_SITE)]):
        log.warning("Trang hay tunnel của MacBook đang chạy khi chưa nhận khách. Đã tắt.")
    client = client or r2.Client.from_env()
    key = key if key is not None else sao_luu_r2.load_key()
    down = down or public_site_down
    sync = sync or (lambda: sync_from_mini(mirror))
    take = take or (lambda: take_over(client, key, mirror))
    give = give or give_back
    try:
        age = heartbeat_age(client, datetime.fromtimestamp(now_ts, timezone.utc))
    except r2.R2Error:
        return "MacBook không vào được R2 (có thể chính MacBook mất mạng). Giữ nguyên."
    note = ""
    if state.get("dang-nhan"):
        if age is not None and age < FRESH_SECONDS:
            give()
            state.update({"dang-nhan": False, "lan-hong": 0, "tra-luc": now_ts})
            note = "Mac Mini đã chạy lại. MacBook đã trả khách."
            _tell_owner("Mac Mini đã chạy lại. Máy dự phòng (MacBook) đã tắt tunnel và trang chỉ đọc.")
        elif not loaded(LABEL_TUNNEL) and now_ts - state.get("nhan-luc", 0) > TAKE_OVER_GRACE:
            # Thường là MacBook vừa khởi động lại: launchd không tự bật lại trang và tunnel. Canh lại từ đầu.
            state.update({"dang-nhan": False, "lan-hong": 0})
            note = "Đang nhận khách mà tunnel không chạy (MacBook vừa khởi động lại?). Canh lại từ đầu."
        else:
            note = "MacBook đang nhận khách thay Mac Mini."
    elif age is None or age > STALE_SECONDS:
        if down():
            state["lan-hong"] = state.get("lan-hong", 0) + 1
            if state["lan-hong"] >= FAILS_TO_TAKE_OVER:
                try:
                    take()
                    state.update({"dang-nhan": True, "nhan-luc": now_ts})
                    note = "Mac Mini mất liên lạc. MacBook đã nhận khách (chỉ đọc)."
                    _tell_owner("Mac Mini mất liên lạc từ "
                                + (f"{int(age // 60)} phút trước" if age else "lâu rồi")
                                + ". MacBook đã nhận khách ở chế độ chỉ đọc. Mac Mini chạy lại thì MacBook tự trả.")
                except Exception as error:
                    note = f"Định nhận khách nhưng lỗi: {error}"
            else:
                note = "Mac Mini có thể đã tắt. Chờ thêm một lần nữa cho chắc."
        else:
            state["lan-hong"] = 0
            note = "Nhịp tim cũ nhưng trang vẫn chạy. Không làm gì."
    else:
        state["lan-hong"] = 0
        if now_ts - state.get("chep-luc", 0) >= SYNC_SECONDS:
            if sync():
                state["chep-luc"] = now_ts
                note = "Đã chép lại thư mục trang từ Mac Mini."
            else:
                note = "Chưa chép được từ Mac Mini (sẽ thử lại)."
        else:
            note = "Mac Mini chạy tốt."
    _write_json(state_path, state)
    return note


def install(source_dir=None):
    """Cài trên MacBook: chép bản sao, tạo .venv, ghi LaunchAgent, bật máy canh."""
    mirror = mirror_dir()
    print(f"Chép thư mục trang từ Mac Mini về {mirror} ...")
    if not sync_from_mini(mirror):
        print("Không chép được. Kiểm tra Tailscale và khoá SSH ~/.ssh/khoa_may_chu.")
        return 1
    for need in (mirror / ".env", mirror / "tunnel" / "config.yml", mirror / "bin" / "cloudflared"):
        if not need.exists():
            print(f"Thiếu {need.relative_to(mirror)} trong bản chép.")
            return 1
    venv = mirror / ".venv"
    if not (venv / "bin" / "python").exists():
        print("Tạo môi trường Python (.venv) ...")
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "-q", "-r",
                    str(mirror / "requirements.txt")], check=True)
    tunnel_config(mirror)
    write_plists(mirror)
    stop_agent(LABEL_WATCH)
    start_agent(LABEL_WATCH)
    state_path = mirror / "data" / "may-du-phong.json"
    state = _read_json(state_path)
    state["chep-luc"] = time.time()
    _write_json(state_path, state)
    print("Xong. MacBook sẽ canh mỗi phút. Xem: python3 may_du_phong.py trang-thai")
    return 0


def uninstall():
    for label in (LABEL_TUNNEL, LABEL_SITE, LABEL_WATCH):
        stop_agent(label)
        _plist_path(label).unlink(missing_ok=True)
    print(f"Đã gỡ ba LaunchAgent. Thư mục bản sao {mirror_dir()} vẫn còn, tự xoá nếu muốn.")
    return 0


def status():
    mirror = mirror_dir()
    state = _read_json(mirror / "data" / "may-du-phong.json")
    client = r2.Client.from_env()
    if client is None:
        print("Thiếu các dòng R2_ trong .env.")
        return 1
    age = heartbeat_age(client)
    print("Nhịp tim Mac Mini: " + ("chưa có" if age is None else f"{int(age)} giây trước"))
    info = client.get(DB_INFO_KEY)
    if info:
        print("Bản dữ liệu trên R2: " + json.loads(info).get("luc", "?"))
    print("MacBook đang nhận khách: " + ("có" if state.get("dang-nhan") else "không"))
    if state.get("chep-luc"):
        print("Chép từ Mac Mini lần cuối: " + datetime.fromtimestamp(state["chep-luc"]).strftime("%H:%M %d/%m"))
    return 0


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    command = argv[1] if len(argv) > 1 else ""
    from dotenv import load_dotenv

    # Trên MacBook, khoá R2 và Telegram nằm trong .env của bản sao (chép từ Mac Mini).
    for env_file in (BASE / ".env", mirror_dir() / ".env"):
        if env_file.is_file():
            load_dotenv(env_file)
            break
    import sao_luu_r2

    if command == "canh":
        if not sao_luu_r2.enabled():
            print("Thiếu các dòng R2_ hay R2_BACKUP_KEY trong .env.")
            return 1
        note = watch_once()
        if note not in ("Mac Mini chạy tốt.",):
            log.info(note)
        return 0
    if command == "cai-dat":
        return install()
    if command == "go-cai-dat":
        return uninstall()
    if command == "trang-thai":
        return status()
    if command == "dong-bo":
        return 0 if sync_from_mini(mirror_dir()) else 1
    if command == "nhan-khach":
        state_path = mirror_dir() / "data" / "may-du-phong.json"
        # Ghi trước: máy canh thấy "chưa nhận khách" thì tắt trang và tunnel đang bật dở.
        _write_json(state_path, {**_read_json(state_path), "dang-nhan": True, "nhan-luc": time.time()})
        try:
            take_over(r2.Client.from_env(), sao_luu_r2.load_key(), mirror_dir())
        except Exception:
            _write_json(state_path, {**_read_json(state_path), "dang-nhan": False})
            raise
        print("MacBook đã nhận khách (chỉ đọc).")
        return 0
    if command == "tra-khach":
        give_back()
        _write_json(mirror_dir() / "data" / "may-du-phong.json",
                    {**_read_json(mirror_dir() / "data" / "may-du-phong.json"), "dang-nhan": False, "lan-hong": 0})
        print("MacBook đã trả khách.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
    sys.exit(main(sys.argv))
