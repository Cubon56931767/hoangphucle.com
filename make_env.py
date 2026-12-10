"""Tạo file .env với bí mật ngẫu nhiên. Không in bí mật ra màn hình."""
import os
import secrets
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent / ".env"

if ENV_PATH.exists():
    raise SystemExit("File .env đã có sẵn, không ghi đè.")

content = (
    f"SECRET_KEY={secrets.token_hex(32)}\n"
    f"ADMIN_PASSWORD={secrets.token_urlsafe(32)}\n"
    "COOKIE_SECURE=1\n"
)
# Quyền 600: chỉ tài khoản này đọc được file.
descriptor = os.open(ENV_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w") as env_file:
    env_file.write(content)
print("Đã tạo .env. Mở file này để xem mật khẩu admin.")
