"""Nối trang /tro-ly với lễ tân AI (~/tro-ly/le-tan-sdk). Chạy MỘT lần trên Mac Mini, trong thư mục personal-site:
    .venv/bin/python bat_tro_ly_web.py

Tạo một mã ngẫu nhiên (token) và ghi cùng giá trị vào hai nơi, không in ra màn hình:
- dòng TRO_LY_WEB_TOKEN=... trong .env của trang (giữ nguyên mọi dòng khác, file giữ quyền 600);
- ~/.tro-ly-kenh/web-le-tan/.env (thư mục 700, file 600) cho lễ tân.
Đã có token trong .env thì dùng lại token đó (chạy lại không làm lệch hai bên). Xong thì khởi động lại trang và lễ tân
(thêm "web" vào LE_TAN_KENH trong file launchd của lễ tân) để cả hai đọc token mới.
"""
import os
import re
import secrets
import sys
from pathlib import Path

from nhap_env import updated_env

BASE_DIR = Path(__file__).resolve().parent
SITE_ENV = BASE_DIR / ".env"
LE_TAN_DIR = Path.home() / ".tro-ly-kenh" / "web-le-tan"
KEY = "TRO_LY_WEB_TOKEN"
TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")


def current_token(text):
    match = re.search(r"^\s*(?:export\s+)?" + KEY + r"\s*=\s*(\S+)\s*$", text, re.M)
    return match.group(1) if match and TOKEN.fullmatch(match.group(1)) else ""


def write_private(path, text):
    """Ghi file quyền 600 ngay từ lúc tạo, rồi đổi tên: không lúc nào file có quyền rộng hơn."""
    tmp = path.with_name(path.name + ".tam")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def main():
    if not SITE_ENV.is_file():
        print("Không thấy .env của trang. Chạy lệnh này trong thư mục personal-site trên Mac Mini.")
        return 1
    text = SITE_ENV.read_text(encoding="utf-8")
    token = current_token(text)
    if token:
        print("Trang đã có TRO_LY_WEB_TOKEN, dùng lại.")
    else:
        token = secrets.token_urlsafe(32)
        new_text, _ = updated_env(text, KEY, token)
        write_private(SITE_ENV, new_text)
        print("Đã thêm TRO_LY_WEB_TOKEN vào .env của trang.")
    LE_TAN_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(LE_TAN_DIR.parent, 0o700)
    os.chmod(LE_TAN_DIR, 0o700)
    write_private(LE_TAN_DIR / ".env", f"{KEY}={token}\n")
    print(f"Đã ghi {LE_TAN_DIR / '.env'} (quyền 600).")
    print("Tiếp theo: khởi động lại trang và lễ tân (LE_TAN_KENH có thêm web).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
