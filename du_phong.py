"""Trang dự phòng: chụp vài trang công khai, cất lên R2, để Cloudflare Worker hiện ra khi Mac Mini tắt hay mất mạng.

Khi máy ở nhà không trả lời, Cloudflare Tunnel báo lỗi 530 (lỗi 1033) và khách thấy trang lỗi trắng của Cloudflare.
Worker trong cloudflare/trang-du-phong/worker.js đứng trước trang: máy chạy thì chuyển nguyên trang như cũ,
máy tắt thì lấy bản chụp gần nhất trong bucket R2 ra, kèm một dòng báo "đang xem bản lưu".

Chụp 3 tiếng một lần (may_du_phong.loop trong serve.py), khi .env có R2_BUCKET_DU_PHONG.
Chỉ chụp các trang công khai trong PAGES, không bao giờ chụp /admin hay trang cần đăng nhập.
Chụp ngay bằng tay (trên Mac Mini, trang đang chạy):
    .venv/bin/python du_phong.py
"""
import html
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import r2

ORIGIN = "http://127.0.0.1:8090"
PREFIX = "du-phong/"
# Trang công khai đáng xem nhất khi máy tắt. Thêm bớt ở đây.
PAGES = ("/", "/phan-tich", "/ghi-chep", "/thu-vien", "/rieng-tu", "/lich", "/trang", "/cv", "/tham-khao")
# Từng bài trong các trang danh sách trên cũng được chụp, tối đa MAX_POSTS bài (mới nhất đứng đầu danh sách).
POST_LINK = re.compile(r'href="(/(?:phan-tich|ghi-chep)/[a-z0-9][a-z0-9-]{0,120})"')
MAX_POSTS = 80
# Tên trình duyệt tự xưng là máy, để bộ lọc bot (loc_bot.py) không đếm lượt chụp vào số khách.
# Chỉ dùng chữ không dấu: tiêu đề HTTP không nhận chữ có dấu (UnicodeEncodeError khi gửi).
AGENT = "hoangphucle-du-phong/1 (bot; snapshot)"
ASSET = re.compile(r"""(?:href|src)="(/static/[^"?#]+\.(?:css|js|woff2|png|svg|ico|jpg|webp))(?:\?[^"]*)?\"""")
TYPES = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "woff2": "font/woff2",
         "png": "image/png", "svg": "image/svg+xml", "ico": "image/x-icon", "jpg": "image/jpeg", "webp": "image/webp"}
PAGE_MAX = 3 * 1024 * 1024


class SnapshotError(Exception):
    pass


def bucket_name(environ=None):
    environ = os.environ if environ is None else environ
    return environ.get("R2_BUCKET_DU_PHONG", "").strip()


def enabled(environ=None):
    environ = os.environ if environ is None else environ
    return bool(bucket_name(environ)) and not r2.missing(environ)


def object_key(path):
    """'/' -> du-phong/index.html, '/phan-tich' -> du-phong/phan-tich/index.html. Worker dùng đúng quy tắc này."""
    clean = path.strip("/")
    return PREFIX + (clean + "/" if clean else "") + "index.html"


def fetch(path, opener=urllib.request.urlopen):
    request = urllib.request.Request(ORIGIN + path, headers={"User-Agent": AGENT, "Accept-Language": "vi"})
    try:
        with opener(request, timeout=30) as response:
            return response.read(PAGE_MAX)
    except (urllib.error.URLError, OSError) as error:
        raise SnapshotError(f"Không mở được {path}: {type(error).__name__}") from None


def mark(page, taken):
    """Thêm dòng báo ngay sau thẻ <body>, để khách biết đang xem bản lưu chứ không phải trang đang chạy."""
    note = (f'<div class="du-phong" role="status">Máy chủ ở nhà đang tạm nghỉ. Bạn đang xem bản lưu lúc '
            f'{html.escape(taken)}. Lời nhắn, đăng nhập và số liệu trực tiếp sẽ chạy lại khi máy bật. '
            f'Cần dự án LaTeX hay danh mục tham khảo đã lưu? <a href="/latex/du-phong">Tải bản của bạn</a>.</div>')
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + note, page, count=1)


def snapshot(client, now, opener=urllib.request.urlopen):
    """Chụp PAGES và các file tĩnh chúng dùng, cất lên R2. Trả câu tóm tắt."""
    taken = now.strftime("%H:%M ngày %d/%m/%Y")
    assets, done, posts = set(), 0, []
    for path in PAGES:
        page = fetch(path, opener).decode("utf-8", "replace")
        assets.update(ASSET.findall(page))
        posts.extend(link for link in POST_LINK.findall(page) if link not in posts and link not in PAGES)
        client.put(object_key(path), mark(page, taken).encode("utf-8"), "text/html; charset=utf-8")
        done += 1
    for path in posts[:MAX_POSTS]:
        try:
            page = fetch(path, opener).decode("utf-8", "replace")
        except SnapshotError:
            continue  # Một bài lỗi thì bỏ qua bài đó.
        assets.update(ASSET.findall(page))
        client.put(object_key(path), mark(page, taken).encode("utf-8"), "text/html; charset=utf-8")
        done += 1
    for asset in sorted(assets):
        client.put(PREFIX + asset.lstrip("/"), fetch(asset, opener), TYPES[asset.rsplit(".", 1)[-1]])
    return f"Trang dự phòng: đã chụp {done} trang, {len(assets)} file tĩnh."


def client_from_env():
    if not enabled():
        return None
    return r2.Client(*(os.environ[name].strip() for name in r2.NEEDED[:3]), bucket_name())


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    sys.path.insert(0, str(base))
    from dotenv import load_dotenv

    load_dotenv(base / ".env")
    client = client_from_env()
    if client is None:
        print("Thiếu R2_BUCKET_DU_PHONG hoặc các dòng R2_ trong .env. Xem SANG-MAI-R2.md.")
        sys.exit(1)
    try:
        print(snapshot(client, datetime.now()))
    except (SnapshotError, r2.R2Error) as problem:
        print(problem)
        sys.exit(1)
