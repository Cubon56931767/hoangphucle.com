"""Đăng nhập Spotify một lần, chạy trên MacBook, trong thư mục personal-site:

    python3 spotify_login.py [CLIENT_ID]

Script mở một máy chủ tạm ở http://127.0.0.1:8888/callback, nhận mã từ Spotify,
đổi lấy refresh token (mã đăng nhập dài hạn), ghi thẳng vào .env trên Mac Mini qua SSH,
rồi khởi động lại trang. Không cần sudo.
Token không được in ra màn hình. Không cần client secret (mật khẩu của app) nhờ cách PKCE.
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPE = "user-read-currently-playing user-read-recently-played"
WAIT_SECONDS = 1800

MINI = "chumay@may-chu"
SSH_KEY = os.path.expanduser("~/.ssh/khoa_may_chu")
# Token đi qua đường vào chuẩn (stdin) của SSH, không nằm trên dòng lệnh, nên không lộ ra danh sách tiến trình.
REMOTE_WRITE = r"""set -eu
cd /Users/chumay/personal-site
[ -s .env ] || { echo "Khong thay file .env" >&2; exit 1; }
umask 077
tmp=$(mktemp .env.tam.XXXXXX)
grep -v -E '^SPOTIFY_(CLIENT_ID|REFRESH_TOKEN)=' .env > "$tmp" || true
cat >> "$tmp"
chmod 600 "$tmp"
mv "$tmp" .env
grep -c -E '^SPOTIFY_(CLIENT_ID|REFRESH_TOKEN)=' .env
"""
# Trang chạy dưới tên người dùng thường nên tự dừng được. launchd sẽ bật lại sau khoảng 13 giây, không cần sudo.
REMOTE_RESTART = r"""set -eu
pid=$(launchctl print system/com.hoangphucle.site | awk '$1 == "pid" {print $3; exit}')
[ -n "$pid" ]
kill "$pid"
"""

PAGE ="""<!doctype html><html lang="vi"><meta charset="utf-8"><title>Spotify</title>
<body style="font-family:sans-serif;margin:3rem"><h1>{title}</h1><p>{text}</p></body></html>"""


def make_verifier():
    """Chuỗi ngẫu nhiên 64 ký tự, Spotify yêu cầu từ 43 đến 128 ký tự."""
    return secrets.token_urlsafe(48)


def make_challenge(verifier):
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def authorize_link(client_id, challenge, state):
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    })


def wait_for_code(expected_state):
    """Chờ Spotify gọi về máy chủ tạm. Trả về mã, hoặc dừng script nếu có lỗi."""
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(url.query)
            if url.path != "/callback":
                self.reply(404, "Không tìm thấy", "Đường dẫn này không dùng tới.")
                return
            if not secrets.compare_digest(query.get("state", [""])[0], expected_state):
                self.reply(400, "Có lỗi", "Mã kiểm tra không khớp. Hãy chạy lại script.")
                result["error"] = "Mã kiểm tra (state) không khớp."
                return
            if "code" not in query:
                self.reply(400, "Chưa xong", "Bạn chưa bấm đồng ý, nên Spotify không cấp quyền.")
                result["error"] = "Spotify báo: " + query.get("error", ["không rõ"])[0]
                return
            result["code"] = query["code"][0]
            self.reply(200, "Xong rồi", "Bạn quay lại cửa sổ Terminal nhé. Có thể đóng trang này.")

        def reply(self, status, title, text):
            body = PAGE.format(title=title, text=text).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass  # Đường dẫn gọi về có chứa mã, nên không in ra màn hình.

    try:
        server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    except OSError:
        sys.exit("Cổng 8888 trên máy này đang bận. Hãy tắt chương trình đang dùng cổng đó rồi chạy lại.")
    server.timeout = 5
    deadline = time.monotonic() + WAIT_SECONDS
    try:
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if "error" in result:
        sys.exit(result["error"] + " Chưa ghi gì lên Mac Mini.")
    if "code" not in result:
        sys.exit(f"Đã chờ {WAIT_SECONDS // 60} phút mà chưa thấy Spotify gọi về. Chưa ghi gì lên Mac Mini. Hãy chạy lại script.")
    return result["code"]


def exchange_code(client_id, code, verifier):
    """Đổi mã lấy refresh token. Không in token, kể cả khi có lỗi."""
    form = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "code_verifier": verifier,
    }).encode()
    request = urllib.request.Request(
        TOKEN_URL, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read(1024 * 1024))
    except urllib.error.HTTPError as error:
        with error:
            try:
                reason = json.loads(error.read(4096)).get("error", "không rõ")
            except (ValueError, AttributeError):
                reason = "không rõ"
        sys.exit(f"Spotify không đổi được mã (lỗi {error.code}: {reason}). Chưa ghi gì lên Mac Mini.")
    except (urllib.error.URLError, socket.timeout, OSError, ValueError):
        sys.exit("Không kết nối được tới Spotify. Chưa ghi gì lên Mac Mini. Kiểm tra mạng rồi chạy lại.")
    token = data.get("refresh_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        sys.exit("Spotify không trả về refresh token. Chưa ghi gì lên Mac Mini. Hãy chạy lại script.")
    return token


def write_env_on_mini(client_id, token):
    """Ghi hai dòng vào .env trên Mac Mini. Không in token ra màn hình."""
    lines = f"SPOTIFY_CLIENT_ID={client_id}\nSPOTIFY_REFRESH_TOKEN={token}\n"
    try:
        done = subprocess.run(ssh_command(REMOTE_WRITE), input=lines, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        sys.exit("Không chạy được SSH tới Mac Mini. Kiểm tra Tailscale đã bật chưa, rồi chạy lại script.")
    if done.returncode != 0 or done.stdout.strip() != "2":
        sys.exit("Chưa ghi được vào .env trên Mac Mini. Kiểm tra Tailscale đã bật chưa, rồi chạy lại script.")


def ssh_command(remote):
    return [
        "ssh", "-i", SSH_KEY, "-o", "IdentitiesOnly=yes", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
        MINI, remote,
    ]


def restart_site_on_mini():
    """Khởi động lại trang để nhận cấu hình mới. Trả về False nếu chưa làm được."""
    try:
        done = subprocess.run(ssh_command(REMOTE_RESTART), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def main():
    print("Bước 1. Client ID của app Spotify.")
    print("        Lấy ở developer.spotify.com, mục Dashboard, trong app bạn vừa tạo.")
    client_id = sys.argv[1].strip() if len(sys.argv) > 1 else input("Client ID: ").strip()
    if not (len(client_id) == 32 and client_id.isalnum()):
        sys.exit("Client ID thường dài 32 ký tự, chỉ có chữ và số. Hãy kiểm tra rồi chạy lại.")

    verifier = make_verifier()
    state = secrets.token_urlsafe(16)
    print()
    print("Bước 2. Trình duyệt sẽ tự mở trang của Spotify. Đăng nhập rồi bấm Agree (đồng ý).")
    print("        Script chỉ xin hai quyền: xem bài bạn đang phát và bài vừa nghe.")
    print("        Spotify sẽ ghi thêm việc xem tên và playlist công khai của bạn, nhưng trang không đọc những thứ đó.")
    print("        Nếu trình duyệt không tự mở, hãy mở đường link này:")
    print()
    link = authorize_link(client_id, make_challenge(verifier), state)
    print(link)
    print()
    webbrowser.open(link)
    print(f"Đang chờ bạn bấm đồng ý (tối đa {WAIT_SECONDS // 60} phút)...")
    code = wait_for_code(state)

    print("Bước 3. Spotify đã đồng ý. Đang đổi mã lấy refresh token (mã đăng nhập dài hạn)...")
    token = exchange_code(client_id, code, verifier)

    print("Bước 4. Đang ghi vào file .env trên Mac Mini qua SSH. Token không hiện ra màn hình...")
    write_env_on_mini(client_id, token)

    print()
    print("Xong. Mac Mini đã có đủ hai dòng SPOTIFY_CLIENT_ID và SPOTIFY_REFRESH_TOKEN.")
    print("Bước 5. Đang khởi động lại trang để nhận cấu hình mới...")
    if restart_site_on_mini():
        print("        Xong. Trang sẽ chạy lại sau khoảng 15 giây. Mở nhạc rồi xem https://hoangphucle.com/dang-dien-ra")
    else:
        print("        Chưa khởi động lại được. Chạy lệnh này trên MacBook, rồi gõ mật khẩu Mac Mini:")
        print()
        print(f"    ssh -t -i ~/.ssh/khoa_may_chu -o IdentitiesOnly=yes {MINI} "
              "'sudo launchctl kickstart -k system/com.hoangphucle.site'")
    print()
    print("Lưu ý: Spotify cho mã này dùng 6 tháng. Hết hạn thì chạy lại script này.")


if __name__ == "__main__":
    main()
