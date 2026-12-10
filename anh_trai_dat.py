"""Ảnh Trái Đất mỗi ngày, chụp từ vệ tinh DSCOVR cách Trái Đất khoảng 1,5 triệu km (camera EPIC của NASA).

- Danh sách ảnh mới nhất: epic.gsfc.nasa.gov/api/natural, không cần mã. Ảnh của NASA thuộc phạm vi công cộng.
  NASA thường đăng ảnh chậm vài ngày so với lúc chụp.
- Mỗi ngày EPIC chụp khoảng 13 tấm khi Trái Đất xoay. Trang chọn tấm có tâm gần kinh độ của Việt Nam nhất,
  để thấy được Việt Nam và Biển Đông.
- Máy chủ tải tấm đó về một lần, thu nhỏ còn 1024 điểm ảnh (Pillow) rồi tự phục vụ từ data/ngoai/trai-dat/,
  vì trang không cho trình duyệt tải ảnh từ nơi khác (CSP). Giữ 3 tấm gần nhất, tấm cũ hơn tự xoá.

Vì sao không dùng Ảnh thiên văn mỗi ngày (APOD): từ tháng 11/2026 API của APOD trả sai ảnh và tựa đề, và phần lớn
ảnh APOD thuộc bản quyền của người chụp, không được chép về trang khác.
"""
import io
import math
import re
from datetime import datetime, timedelta, timezone

import nguon_ngoai

LIST_URL = "https://epic.gsfc.nasa.gov/api/natural"
IMAGE_URL = "https://epic.gsfc.nasa.gov/archive/natural/{y}/{m}/{d}/jpg/{name}.jpg"
VN = timezone(timedelta(hours=7))
VN_LON = 106.0
SIDE = 1024
KEEP_FILES = 3
NAME = re.compile(r"^epic_1b_\d{14}$")

try:
    from PIL import Image
except ImportError:  # Thiếu Pillow thì giữ nguyên ảnh gốc (lớn hơn, khoảng 0,5 MB).
    Image = None


def folder():
    base = nguon_ngoai.data_dir()
    return base / "trai-dat" if base else None


def pick(items):
    """Tấm có tâm gần kinh độ Việt Nam nhất trong danh sách của EPIC."""
    best, best_gap = None, None
    for item in items or []:
        if not isinstance(item, dict) or not NAME.match(str(item.get("image") or "")):
            continue
        centre = item.get("centroid_coordinates") or {}
        lon = centre.get("lon")
        if not isinstance(lon, (int, float)):
            continue
        gap = abs((lon - VN_LON + 180) % 360 - 180)
        if best_gap is None or gap < best_gap:
            best, best_gap = item, gap
    return best


def shrink(raw):
    """Thu ảnh về 1024 x 1024, JPEG chất lượng 82 (khoảng 100 tới 150 KB)."""
    if Image is None:
        return raw
    with Image.open(io.BytesIO(raw)) as picture:
        picture = picture.convert("RGB")
        picture.thumbnail((SIDE, SIDE))
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=82, optimize=True, progressive=True)
        return out.getvalue()


def fetch():
    items = nguon_ngoai.get_json(LIST_URL, timeout=30, limit=2_000_000)
    item = pick(items)
    if item is None:
        return None
    name = item["image"]
    taken = datetime.strptime(str(item["date"]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    target = folder()
    if target is None:
        return None
    path = target / f"{name}.jpg"
    if not path.exists():
        url = IMAGE_URL.format(y=taken.strftime("%Y"), m=taken.strftime("%m"), d=taken.strftime("%d"), name=name)
        raw, kind = nguon_ngoai.get_raw(url, {"Accept": "image/jpeg"}, timeout=60, limit=6_000_000)
        if "image/jpeg" not in kind and not raw.startswith(b"\xff\xd8"):
            return None
        nguon_ngoai.write_atomic(path, shrink(raw))
        for old in sorted(target.glob("epic_1b_*.jpg"))[:-KEEP_FILES]:
            try:
                old.unlink()
            except OSError:
                pass
    position = item.get("dscovr_j2000_position") or {}
    distance = None
    if all(isinstance(position.get(axis), (int, float)) for axis in "xyz"):
        distance = math.sqrt(sum(position[axis] ** 2 for axis in "xyz"))
    centre = item.get("centroid_coordinates") or {}
    return {"name": name, "taken": taken.isoformat(), "distance": round(distance, -3) if distance else None,
            "lat": centre.get("lat"), "lon": centre.get("lon")}


SOURCE = nguon_ngoai.Source("trai-dat", lambda: fetch(), ttl=6 * 3600, retry=3600)


def file_for(name):
    """Đường dẫn file ảnh cho route phục vụ ảnh, hay None nếu tên lạ hay chưa có file."""
    target = folder()
    if not target or not NAME.match(name or ""):
        return None
    path = target / f"{name}.jpg"
    return path if path.is_file() else None


def view():
    data = SOURCE.get()
    if not data or not file_for(data.get("name")):
        return None
    taken = datetime.fromisoformat(data["taken"]).astimezone(VN)
    days = (datetime.now(VN).date() - taken.date()).days
    ago = "hôm nay" if days <= 0 else ("hôm qua" if days == 1 else f"{days} ngày trước")
    distance = data.get("distance")
    return {
        "name": data["name"],
        "when": taken.strftime("%H:%M ngày %d/%m/%Y"),
        "ago": ago,
        "distance": f"{distance / 1e6:.2f}".replace(".", ",") + " triệu km" if distance else None,
    }
