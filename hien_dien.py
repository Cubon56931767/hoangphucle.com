"""Khách cùng hiện diện: bao nhiêu người đang mở trang, và đang ở mục nào.

Chỉ nằm trong bộ nhớ, không ghi xuống đĩa. Mỗi khách là một mã băm (visitor_id của app.py) kèm tên mục
đang xem, quá 45 giây không báo lại thì tự biến mất. Không có IP, không có đường dẫn đầy đủ.
"""
import threading
import time

TTL_SECONDS = 45
VISITORS_MAX = 2000
SECTIONS = {
    "": "trang chủ", "phan-tich": "phân tích", "thi-truong": "thị trường", "doc-tin": "đọc tin",
    "dang-dien-ra": "đang diễn ra", "so-luu-but": "sổ lưu bút", "du-doan": "dự đoán", "vuon": "vườn ghi chú",
    "ghi-chep": "ghi chép", "may-chu": "máy chủ", "nhat-ky-may": "nhật ký máy", "ngay": "cỗ máy thời gian",
    "cv": "CV", "nghien-cuu": "nghiên cứu", "thu-vien": "thư viện", "danh-muc": "danh mục", "en": "English",
    "lien-he": "liên hệ", "hen": "đặt lịch",
}
OTHER = "trang khác"

_lock = threading.Lock()
_seen = {}  # mã khách -> (tên mục, lúc báo gần nhất)


def section_of(path):
    """Tên mục của một đường dẫn. Đường dẫn lạ thì gom vào "trang khác", không giữ lại chữ khách gửi."""
    first = (path or "/").split("?", 1)[0].strip("/").split("/", 1)[0].lower()
    return SECTIONS.get(first, OTHER)


def touch(visitor, path, now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        if visitor in _seen or len(_seen) < VISITORS_MAX:
            _seen[visitor] = (section_of(path), now)


def snapshot(now=None):
    """{"count": số người, "pages": [[tên mục, số người], ...]} xếp mục đông trước."""
    now = time.monotonic() if now is None else now
    with _lock:
        for visitor in [key for key, (_, at) in _seen.items() if now - at > TTL_SECONDS]:
            del _seen[visitor]
        places = [place for place, _ in _seen.values()]
    counts = {}
    for place in places:
        counts[place] = counts.get(place, 0) + 1
    pages = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return {"count": len(places), "pages": [list(item) for item in pages]}


def reset():
    with _lock:
        _seen.clear()
