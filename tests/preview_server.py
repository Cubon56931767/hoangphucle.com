"""Chạy thử trong máy với mật khẩu và dữ liệu giả. Không dùng để chạy thật.

Đổi cổng và nơi để dữ liệu thử bằng PREVIEW_PORT và PREVIEW_DATA.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("PREVIEW_PORT", "8090"))
DATA_DIR = Path(os.environ.get("PREVIEW_DATA", BASE_DIR / "tmp"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
READING_PATH = DATA_DIR / "preview_reading.json"

os.environ.update(
    SECRET_KEY="khoa-chi-de-thu-trong-may-0123456789-0123456789",
    ADMIN_PASSWORD="mat-khau-chi-de-thu-trong-may",
    COOKIE_SECURE="0",
    SITE_DB_PATH=str(DATA_DIR / "preview.db"),
    PUBLIC_READING_PATH=str(READING_PATH),
    SPOTIFY_CLIENT_ID="",
    SPOTIFY_REFRESH_TOKEN="",
    MARKET_ENABLED="0",
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_CHAT_ID="",
)
sys.path.insert(0, str(BASE_DIR))

if not READING_PATH.exists():
    now = datetime.now(timezone.utc)
    samples = [
        {
            "title": f"Tin thử số {number}: thị trường và công nghệ trong ngày",
            "source": "Nguồn thử",
            "topic": "Tin tức" if number % 2 else "Công nghệ",
            "date": (now - timedelta(hours=number)).isoformat(timespec="seconds"),
            "link": f"https://example.com/tin-thu-{number}",
            "snippet": "Đoạn tóm tắt ngắn để xem chữ hiển thị ra sao trên màn hình điện thoại. " * 2,
        }
        for number in range(35)
    ]
    samples[1]["title"] = "<b>Tiêu đề có thẻ HTML</b> phải hiện thành chữ thường"
    samples[2]["title"] = "Tiêu-đề-rất-dài-không-có-khoảng-trắng-" * 6
    # Vài tin đầu là nguồn ưu tiên. Tin số chẵn có ảnh, nếu máy có sips để tạo ảnh thử.
    for sample in samples[:6]:
        sample["priority"] = True
    if shutil.which("sips"):
        thumbs = DATA_DIR / "public_thumbs"
        thumbs.mkdir(exist_ok=True)
        name = "0123456789abcdef0123456789abcdef.jpg"
        width, height = 240, 160
        raw = b"".join(b"\x00" + b"\x10\x60\x30" * width for _ in range(height))

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        png = DATA_DIR / "preview_thumb.png"
        png.write_bytes(
            b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
        )
        subprocess.run(
            ["sips", "-s", "format", "jpeg", str(png), "--out", str(thumbs / name)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for sample in samples[::2]:
            sample["thumb"] = name
    READING_PATH.write_text(
        json.dumps({"generated_at": now.isoformat(timespec="seconds"), "items": samples}, ensure_ascii=False),
        encoding="utf-8",
    )

from waitress import serve  # noqa: E402

import dich_vu  # noqa: E402
from app import app  # noqa: E402

if os.environ.get("PREVIEW_SPOTIFY"):
    # Giả một bài đang phát để xem giao diện. Không gọi Spotify thật.
    class PreviewSpotify:
        enabled = True

        @staticmethod
        def current_track():
            # PREVIEW_SPOTIFY_DOI=20: cứ 20 giây đổi bài, để xem ô Đang nghe tự đổi.
            turn = int(time.time() // int(os.environ.get("PREVIEW_SPOTIFY_DOI", 0) or 1 << 40))
            return {
                "song": f"{os.environ['PREVIEW_SPOTIFY']} {turn % 100}" if os.environ.get("PREVIEW_SPOTIFY_DOI") else os.environ["PREVIEW_SPOTIFY"],
                "artist": "Khánh Ly, Trịnh Công Sơn",
                "url": f"https://open.spotify.com/track/{turn % 100:022d}" if os.environ.get("PREVIEW_SPOTIFY_DOI") else "https://open.spotify.com/track/thu-giao-dien",
                "live": os.environ.get("PREVIEW_SPOTIFY_RECENT") is None,
                "played_at": "2026-10-31T01:00:00+00:00",
            }

    dich_vu.spotify_client = PreviewSpotify()

if os.environ.get("PREVIEW_MARKET"):
    dich_vu.market_client = type("PreviewMarket", (), {"current": staticmethod(lambda: {
        "value": "1.741,62", "change": "-0,80%", "direction": "down", "date": "30/10/2026",
        "spark": "▁▂▃▄▅▆▇█▇▆▅▄▃▂▃▄▅▆▇▆▅▄▅▆▇█▇▆▅▄", "stamp": 0,
    })})()

serve(app, host="127.0.0.1", port=PORT, threads=4, ident=None, channel_timeout=30)
