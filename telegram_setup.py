"""Nối trang với bot Telegram. Chạy một lần trên MacBook, trong thư mục personal-site:

    python3 telegram_setup.py

Script hỏi mã bot (gõ vào không hiện chữ), tìm cuộc trò chuyện của bạn với bot, gửi thử một tin,
ghi hai dòng vào .env trên Mac Mini qua SSH, rồi khởi động lại trang. Không cần sudo.
Mã bot không được in ra màn hình.
"""
import getpass
import re
import subprocess
import sys
import time

import telegram
from spotify_login import restart_site_on_mini, ssh_command

TOKEN_SHAPE = re.compile(r"\d+:[A-Za-z0-9_-]{30,}")
WAIT_SECONDS = 600
POLL_SECONDS = 3
TEST_MESSAGE = "Đã nối xong với hoangphucle.com. Từ giờ có lời nhắn mới là bot sẽ báo ở đây."
# Mã bot đi qua đường vào chuẩn (stdin) của SSH, không nằm trên dòng lệnh, nên không lộ ra danh sách tiến trình.
REMOTE_WRITE = r"""set -eu
cd /Users/chumay/personal-site
[ -s .env ] || { echo "Khong thay file .env" >&2; exit 1; }
umask 077
tmp=$(mktemp .env.tam.XXXXXX)
grep -v -E '^TELEGRAM_(BOT_TOKEN|CHAT_ID)=' .env > "$tmp" || true
cat >> "$tmp"
chmod 600 "$tmp"
mv "$tmp" .env
grep -c -E '^TELEGRAM_(BOT_TOKEN|CHAT_ID)=' .env
"""


def find_chat(token):
    """Chờ bạn nhắn cho bot. Hỏi lại trước khi nhận, vì ai biết tên bot cũng nhắn được."""
    offset = None
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            updates = telegram.call(token, "getUpdates", {"offset": offset} if offset else {})
        except telegram.TelegramError as error:
            sys.exit(f"Chưa tìm được cuộc trò chuyện ({error}). Chưa ghi gì lên Mac Mini.")
        for update in updates if isinstance(updates, list) else []:
            offset = update["update_id"] + 1
            chat = (update.get("message") or {}).get("chat") or {}
            if chat.get("type") != "private":
                continue
            answer = input(f"Có tin nhắn từ \"{chat.get('first_name', 'không rõ tên')}\". Đúng là bạn không? (c/k): ")
            if answer.strip().lower().startswith("c"):
                return chat["id"]
        time.sleep(POLL_SECONDS)
    sys.exit(f"Đã chờ {WAIT_SECONDS // 60} phút mà chưa thấy tin nhắn. Chưa ghi gì lên Mac Mini. Hãy chạy lại script.")


def write_env_on_mini(token, chat_id):
    lines = f"TELEGRAM_BOT_TOKEN={token}\nTELEGRAM_CHAT_ID={chat_id}\n"
    try:
        done = subprocess.run(ssh_command(REMOTE_WRITE), input=lines, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        sys.exit("Không chạy được SSH tới Mac Mini. Kiểm tra Tailscale đã bật chưa, rồi chạy lại script.")
    if done.returncode != 0 or done.stdout.strip() != "2":
        sys.exit("Chưa ghi được vào .env trên Mac Mini. Kiểm tra Tailscale đã bật chưa, rồi chạy lại script.")


def main():
    print("Bước 1. Trong Telegram, mở trò chuyện với @BotFather, gửi /newbot, đặt tên theo hướng dẫn.")
    print("        BotFather sẽ gửi cho bạn một mã. Sao chép mã đó rồi dán vào đây. Chữ không hiện ra khi dán, vẫn bình thường.")
    token = getpass.getpass("Mã bot: ").strip()
    if not TOKEN_SHAPE.fullmatch(token):
        sys.exit("Mã này không đúng dạng. Mã bot có dạng số, dấu hai chấm, rồi một chuỗi dài. Hãy kiểm tra rồi chạy lại.")
    try:
        bot = telegram.call(token, "getMe")
    except telegram.TelegramError as error:
        sys.exit(f"Telegram không nhận mã này ({error}). Chưa ghi gì lên Mac Mini.")

    print()
    print(f"Bước 2. Mở bot @{bot.get('username', '')} trong Telegram, bấm Start hoặc gửi một tin bất kỳ.")
    print(f"        Đang chờ tin nhắn của bạn (tối đa {WAIT_SECONDS // 60} phút)...")
    chat_id = find_chat(token)

    print("Bước 3. Đang gửi thử một tin...")
    try:
        telegram.call(token, "sendMessage", {"chat_id": chat_id, "text": TEST_MESSAGE})
    except telegram.TelegramError as error:
        sys.exit(f"Chưa gửi được tin thử ({error}). Chưa ghi gì lên Mac Mini.")

    print("Bước 4. Đang ghi vào file .env trên Mac Mini qua SSH. Mã bot không hiện ra màn hình...")
    write_env_on_mini(token, chat_id)

    print("Bước 5. Đang khởi động lại trang để nhận cấu hình mới...")
    if restart_site_on_mini():
        print("        Xong. Trang sẽ chạy lại sau vài giây. Thử gửi một lời nhắn ở https://hoangphucle.com/lien-he nhé.")
    else:
        print("        Chưa khởi động lại được. Mã đã ghi rồi, trang sẽ nhận khi khởi động lại lần sau.")
    print()
    print("Muốn tắt: xoá hai dòng TELEGRAM_ trong .env trên Mac Mini rồi khởi động lại trang.")


if __name__ == "__main__":
    main()
