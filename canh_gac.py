"""Canh gác hoangphucle.com: 2 phút xem trang một lần, sập thì nhắn Telegram cho bạn.

Chạy riêng, không nằm trong trang, vì trang sập thì mọi thứ bên trong trang cũng đứng theo.
launchd của tài khoản bạn chạy file này 2 phút một lần (LaunchAgent, không cần sudo).
Dùng Python của máy (/usr/local/bin/python3), không dùng .venv của trang, để .venv hỏng vẫn báo được.
Chỉ dùng thư viện có sẵn của Python. Mã bot đọc từ .env, không ghi ra log hay màn hình.

Cài một lần trên Mac Mini:   /usr/local/bin/python3 canh_gac.py cai
Gửi thử một tin Telegram:    /usr/local/bin/python3 canh_gac.py thu
"""
import http.client
import json
import os
import plistlib
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATE_PATH = BASE_DIR / "data" / "canh-gac.json"
LOG_PATH = BASE_DIR / "logs" / "canh-gac.log"
LOCAL_URL = "http://127.0.0.1:8090/"
PUBLIC_URL = "https://hoangphucle.com/"
SERVICE = "system/com.hoangphucle.site"
LABEL = "com.hoangphucle.canh-gac"
INTERVAL_SECONDS = 120
FAILS_BEFORE_ALERT = 2  # Hai lần liền (khoảng 2 đến 4 phút) mới báo, để lần khởi động lại bình thường không làm phiền.
RETRY_SECONDS = 5
REMIND_SECONDS = 30 * 60
OUTBOX_MAX = 10
TIMEOUT_SECONDS = 15
# Có chữ "bot" nên trang không tính lần kiểm tra này vào Thống kê lượt xem.
USER_AGENT = "hoangphucle-canh-gac/1.0 (bot)"
SYSTEM_CERTS = "/etc/ssl/cert.pem"
VN = timezone(timedelta(hours=7))
RELOAD_COMMAND = (
    "ssh -t -i ~/.ssh/khoa_may_chu -o IdentitiesOnly=yes chumay@may-chu "
    "\"sudo sh -c 'launchctl bootout system/com.hoangphucle.site; sleep 2; "
    "launchctl bootstrap system /Library/LaunchDaemons/com.hoangphucle.site.plist'\""
)


def read_env(path):
    """Đọc .env dạng KEY=VALUE. Không in gì ra."""
    values = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip().removeprefix("export ").strip()] = value
    return values


def tls_context():
    # Python tải từ python.org không có sẵn danh sách chứng chỉ, nên dùng của macOS.
    return ssl.create_default_context(cafile=SYSTEM_CERTS if os.path.exists(SYSTEM_CERTS) else None)


# Trang chết dở có thể trả câu trả lời cụt hay sai dạng (http.client.HTTPException, không phải OSError).
# Không bắt lỗi đó thì canh gác dừng giữa chừng, đúng lúc cần báo nhất.
NETWORK_ERRORS = (urllib.error.URLError, OSError, ValueError, http.client.HTTPException)


def probe(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
            response.read(4096)
            return response.status == 200
    except NETWORK_ERRORS:
        return False


def service_state():
    """Trạng thái launchd của trang, đọc được không cần sudo. Lỗi thì trả {}."""
    try:
        text = subprocess.run(["launchctl", "print", SERVICE], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    info = {"penalty": "penalty box" in text}
    for line in text.splitlines():
        key, _, value = line.strip().partition(" = ")
        if key in ("state", "job state", "last exit code", "pid") and key not in info:
            info[key] = value.strip()
    return info


def check():
    """"ok", "trang" (Mac Mini không trả lời ở cổng 8090) hay "mang" (trong máy chạy, từ Internet không vào được)."""
    if not probe(LOCAL_URL):
        time.sleep(RETRY_SECONDS)
        if not probe(LOCAL_URL):
            return "trang"
    if not probe(PUBLIC_URL):
        time.sleep(RETRY_SECONDS)
        if not probe(PUBLIC_URL):
            return "mang"
    return "ok"


def clock(moment):
    return datetime.fromtimestamp(moment, VN).strftime("%H:%M %d/%m")


def minutes(seconds):
    return max(1, round(seconds / 60))


def down_text(kind, since, service):
    if kind == "mang":
        return (f"Từ Internet không vào được hoangphucle.com (từ {clock(since)}). Trong Mac Mini trang vẫn chạy, "
                "nên có thể tunnel Cloudflare hoặc mạng nhà đang lỗi.")
    lines = [f"Trang hoangphucle.com không chạy (từ {clock(since)}): Mac Mini không trả lời ở cổng 8090."]
    if service.get("penalty") or service.get("state") == "spawn scheduled":
        lines.append("launchd đang giữ dịch vụ ở trạng thái chờ sau một lần lỗi, nên trang không tự chạy lại. "
                     "Gõ lệnh này trên MacBook rồi nhập mật khẩu Mac Mini:")
        lines.append(RELOAD_COMMAND)
    elif service.get("state") == "running":
        lines.append("Dịch vụ vẫn đang chạy nhưng không trả lời. Nếu kéo dài, xem logs/site.log trên Mac Mini.")
    elif service:
        lines.append(f"Trạng thái launchd: {service.get('state', '?')}, lần thoát cuối: {service.get('last exit code', '?')}.")
    return "\n".join(lines)


def step(state, result, now, service=None):
    """Từ kết quả lần kiểm tra này ra trạng thái mới và các tin cần gửi. Không gọi mạng, để kiểm thử được."""
    state = dict(state or {})
    messages = []
    if result == "ok":
        if state.get("alerted"):
            messages.append(f"Trang chạy lại rồi lúc {clock(now)}, "
                            f"sập khoảng {minutes(now - state.get('since', now))} phút.")
        return {"fails": 0}, messages
    if state.get("kind") != result:
        # Lỗi mới, hay đổi kiểu lỗi (mạng lỗi rồi tới trang sập): đếm lại và báo lại.
        state.update(kind=result, fails=0, alerted=False, since=state.get("since") or now)
    state["fails"] = state.get("fails", 0) + 1
    if not state.get("alerted") and state["fails"] >= FAILS_BEFORE_ALERT:
        messages.append(down_text(result, state["since"], service or {}))
        state.update(alerted=True, last_alert=now)
    elif state.get("alerted") and now - state.get("last_alert", now) >= REMIND_SECONDS:
        messages.append(f"Trang vẫn chưa chạy lại, đã khoảng {minutes(now - state['since'])} phút.")
        state["last_alert"] = now
    return state, messages


def load_state():
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, STATE_PATH)


def send(token, chat_id, text):
    body = json.dumps({"chat_id": chat_id, "text": text, "disable_web_page_preview": True}).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
            return bool(json.loads(response.read(65536)).get("ok"))
    except (*NETWORK_ERRORS, AttributeError):  # AttributeError: Telegram trả JSON không phải đối tượng.
        return False  # Không ghi lỗi chi tiết: đường dẫn có mã bot.


def flush(state, messages, now, sender):
    """Đưa tin mới vào hàng chờ rồi gửi lần lượt. Tin nào chưa gửi được (mất mạng) thì để lần sau."""
    outbox = list(state.get("outbox") or []) + [{"at": now, "text": text} for text in messages]
    outbox = outbox[-OUTBOX_MAX:]
    while outbox:
        item = outbox[0]
        text = item["text"] if now - item["at"] < INTERVAL_SECONDS else f"(Gửi trễ, viết lúc {clock(item['at'])})\n{item['text']}"
        if not sender(text):
            break
        outbox.pop(0)
    state["outbox"] = outbox
    return state


def log(text):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now(VN):%Y-%m-%d %H:%M:%S} {text}\n")
    except OSError:
        pass


def run():
    env = read_env(BASE_DIR / ".env")
    token, chat_id = env.get("TELEGRAM_BOT_TOKEN", "").strip(), env.get("TELEGRAM_CHAT_ID", "").strip()
    old = load_state()
    result = check()
    now = time.time()
    state, messages = step(old, result, now, service_state() if result == "trang" else None)
    if result != (old.get("kind") or "ok"):
        log(f"kết quả: {result}")
    if token and chat_id:
        state = flush({**state, "outbox": old.get("outbox")}, messages, now, lambda text: send(token, chat_id, text))
    save_state(state)


def plist(python):
    return {
        "Label": LABEL,
        "ProgramArguments": [python, str(BASE_DIR / "canh_gac.py")],
        "WorkingDirectory": str(BASE_DIR),
        "StartInterval": INTERVAL_SECONDS,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "StandardOutPath": str(LOG_PATH),
        "StandardErrorPath": str(LOG_PATH),
    }


def install():
    python = sys.executable
    if ".venv" in Path(python).parts:
        print("Hãy chạy bằng Python của máy, không dùng .venv của trang: /usr/local/bin/python3 canh_gac.py cai")
        return 1
    target = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(plistlib.dumps(plist(python)))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
    done = subprocess.run(["launchctl", "bootstrap", domain, str(target)], capture_output=True, text=True)
    if done.returncode:
        print(f"Chưa bật được canh gác: {done.stderr.strip()}")
        return 1
    print(f"Đã bật canh gác: {INTERVAL_SECONDS // 60} phút xem trang một lần. File cấu hình: {target}")
    return 0


def test_message():
    env = read_env(BASE_DIR / ".env")
    token, chat_id = env.get("TELEGRAM_BOT_TOKEN", "").strip(), env.get("TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat_id):
        print("Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID trong .env.")
        return 1
    ok = send(token, chat_id, "Canh gác hoangphucle.com đang chạy. Trang sập thì mình nhắn ở đây.")
    print("Đã gửi tin thử." if ok else "Chưa gửi được tin thử (mạng hay Telegram lỗi).")
    return 0 if ok else 1


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "cai":
        sys.exit(install())
    if command == "thu":
        sys.exit(test_message())
    run()
