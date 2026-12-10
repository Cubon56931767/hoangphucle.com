"""Điền sẵn trang "Đang diễn ra", chỉ vào những ô còn trống.

Ô nào đã có chữ (do bạn gõ trong /admin) thì giữ nguyên. Chạy một lần trên máy chạy trang:
    .venv/bin/python seed_now.py
"""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("SITE_DB_PATH", BASE_DIR / "data" / "site.db"))

VALUES = {
    "reading": "Tin tài chính và thị trường mỗi ngày.",
    "working_on": "Dựng trang cá nhân này và một app đọc tin RSS tự viết, chạy trên Mac Mini ở nhà.",
}

if not DB_PATH.exists():
    raise SystemExit(f"Chưa thấy {DB_PATH}. Hãy chạy trang một lần trước để nó tạo cơ sở dữ liệu.")

stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
db = sqlite3.connect(DB_PATH, timeout=5)
try:
    for key, value in VALUES.items():
        cur = db.execute(
            "UPDATE now_fields SET value = ?, updated_at = ? WHERE key = ? AND value = ''",
            (value, stamp, key),
        )
        print(("Đã điền: " if cur.rowcount else "Giữ nguyên (đã có chữ): ") + key)
    db.commit()
finally:
    db.close()
