"""Giá vé trọn gói từ Google Flights (đã gồm thuế và phí bắt buộc cho 1 người lớn), lấy qua SerpApi.

- Chỉ sáu chặng chính giữa Hà Nội, TP.HCM và Đà Nẵng (ROUTES). Mỗi chặng một lượt "lịch giá" (engine
  google_flights_calendar, một chiều): một lượt trả giá rẻ nhất của từng ngày bay trong khoảng DAYS ngày tới.
- Gói miễn phí của SerpApi là 250 lượt mỗi tháng. Mỗi chặng hỏi lại khoảng 2 ngày một lần (TTL), tức chừng 90 lượt
  một tháng cho cả sáu chặng. Trang tự đếm mọi lượt, cả lượt khách tìm chuyến ở /ve-re/tim (tim_ve.py): phần nền dừng ở
  BACKGROUND_CAP, khách dùng tối đa PUBLIC_DAILY lượt mỗi ngày, cả tháng dừng ở TOTAL_CAP để không vượt gói.
- Khách xem trang không bao giờ làm phát sinh lượt hỏi mới ngoài lịch đó: trang chỉ đọc bản đang giữ.
- Khoá SERPAPI_KEY nằm trong .env (nhập bằng nhap_env.py). Thiếu khoá thì mọi hàm trả rỗng, không gọi mạng.
- Máy chủ chỉ gửi nơi đi, nơi đến và khoảng ngày bay. SerpApi chỉ nhận khoá trong địa chỉ (?api_key=), nên địa chỉ
  này không bao giờ được ghi vào log: nguon_ngoai chỉ ghi tên lỗi.

Đã gọi thử thật ngày 18/11/2026 (SGN đi HAN, 20/11/2026 tới 28/02/2027): 101 ngày, mỗi ngày {"outbound_date",
"price"}, có ngày thêm "low_price": true. Giá khớp từng đồng với trang Google Flights, nơi ghi "Giá bao gồm các loại
phí và thuế bắt buộc cho 1 người lớn. Phí hành lý và các loại phí không bắt buộc khác có thể được áp dụng."
Giá trọn gói thường lẻ (3.205.181 đ) vì là giá vé cộng các khoản thuế, phí.
"""
import base64
import json
import logging
import os
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone

import nguon_ngoai
from gio import TIMEZONE

log = logging.getLogger("site.google_ve")

SEARCH = "https://serpapi.com/search.json"
ACCOUNT = "https://serpapi.com/account.json"
# (nơi đi, nơi đến). Thứ tự là thứ tự trên trang.
ROUTES = (("SGN", "HAN"), ("HAN", "SGN"), ("SGN", "DAD"), ("DAD", "SGN"), ("HAN", "DAD"), ("DAD", "HAN"))
DAYS = 100
TTL = 48 * 3600
RETRY = 3600
KEEP = 4 * 86400
BACKGROUND_CAP = 100
PUBLIC_DAILY = 5
TOTAL_CAP = 240
ACCOUNT_TTL = 600
PRICE_MIN = 100_000
PRICE_MAX = 200_000_000
COUNT_FILE = "google-ve-luot.json"

_count_lock = threading.Lock()


def _key():
    return os.environ.get("SERPAPI_KEY", "").strip()


def enabled():
    return bool(_key())


def has(origin, dest):
    return (origin, dest) in ROUTES


def routes_from(origin):
    return [dest for start, dest in ROUTES if start == origin]


def _today():
    return datetime.now(TIMEZONE).date()


# --- Đếm lượt trong tháng ---


def _count_path():
    folder = nguon_ngoai.data_dir()
    return folder / COUNT_FILE if folder else None


def _saved():
    path = _count_path()
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        saved = {}
    return saved if isinstance(saved, dict) else {}


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def used(month=None):
    """Số lượt đã dùng trong tháng (mặc định tháng này, giờ Việt Nam)."""
    month = month or _today().strftime("%Y-%m")
    saved = _saved()
    return _count(saved.get("luot")) if saved.get("thang") == month else 0


def public_used(day=None):
    """Số lượt khách (không phải chủ trang) đã dùng trong ngày."""
    day = day or _today().isoformat()
    saved = _saved()
    return _count(saved.get("khach")) if saved.get("ngay") == day else 0


def _add_use(public=False):
    today = _today()
    month, day = today.strftime("%Y-%m"), today.isoformat()
    with _count_lock:
        count = used(month) + 1
        guests = public_used(day) + (1 if public else 0)
        path = _count_path()
        if path is not None:
            try:
                nguon_ngoai.write_atomic(path, json.dumps(
                    {"thang": month, "luot": count, "ngay": day, "khach": guests}).encode("utf-8"))
            except OSError as error:
                log.warning("Không ghi được số lượt SerpApi: %s", type(error).__name__)
    return count


def quota_left():
    """Lượt còn cho phần lấy giá nền trong tháng."""
    return max(0, BACKGROUND_CAP - used())


def admin_left():
    """Lượt còn trong tháng cho việc tìm chuyến (tính cả lượt nền đã dùng)."""
    return max(0, TOTAL_CAP - used())


def public_left():
    """Lượt tìm trực tiếp còn cho khách hôm nay (không quá số còn của tháng)."""
    return max(0, min(PUBLIC_DAILY - public_used(), admin_left()))


class NoKey(Exception):
    pass


def ask(params, timeout=60, public=False):
    """Một lượt tìm SerpApi, tính vào số lượt của tháng. Ném NoKey khi chưa có khoá, lỗi khác khi mạng hay SerpApi lỗi.
    Khoá chỉ nằm trong địa chỉ gửi đi, không bao giờ được ghi ra."""
    key = _key()
    if not key:
        raise NoKey()
    data = nguon_ngoai.get_json(SEARCH + "?" + urllib.parse.urlencode({**params, "api_key": key}),
                                timeout=timeout, limit=3_000_000)
    _add_use(public)
    return data


_account = {"at": None, "value": None}
_account_lock = threading.Lock()


def account():
    """{"left": số lượt SerpApi còn, "per_month": ...} theo chính SerpApi (trang tài khoản không tính lượt), giữ 10 phút.
    Chỉ đọc hai con số: trang tài khoản còn có email và khoá. None khi chưa hỏi được."""
    key = _key()
    if not key:
        return None
    with _account_lock:
        if _account["at"] is not None and time.monotonic() - _account["at"] < ACCOUNT_TTL:
            return _account["value"]
        if not nguon_ngoai.network_on():
            return _account["value"]
        _account["at"] = time.monotonic()
    try:
        data = nguon_ngoai.get_json(ACCOUNT + "?" + urllib.parse.urlencode({"api_key": key}), timeout=10, limit=200_000)
    except Exception as error:
        log.warning("Không đọc được số lượt SerpApi: %s", type(error).__name__)
        return _account["value"]

    def number(name):
        value = data.get(name) if isinstance(data, dict) else None
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

    left = number("total_searches_left")
    value = {"left": number("plan_searches_left") if left is None else left, "per_month": number("searches_per_month")}
    with _account_lock:
        _account["value"] = value if value["left"] is not None else None
    return _account["value"]


# --- Đọc câu trả lời ---


def parse(data, start, end):
    """{"gia": {"2027-02-03": 3205181, ...}, "tu": "...", "den": "..."} từ câu trả lời của lịch giá, hay None.
    Bỏ ngày ngoài khoảng đã hỏi, giá không phải số nguyên hay ngoài khoảng PRICE_MIN tới PRICE_MAX."""
    if not isinstance(data, dict) or data.get("error"):
        return None
    meta = data.get("search_metadata")
    if isinstance(meta, dict) and meta.get("status") not in (None, "Success"):
        return None
    prices = {}
    for row in data.get("prices") or []:
        if not isinstance(row, dict):
            continue
        day, price = row.get("outbound_date"), row.get("price")
        if not isinstance(day, str) or isinstance(price, bool) or not isinstance(price, int):
            continue
        try:
            when = date.fromisoformat(day)
        except ValueError:
            continue
        if start <= when <= end and PRICE_MIN <= price <= PRICE_MAX:
            prices[when.isoformat()] = min(price, prices.get(when.isoformat(), price))
    if not prices:
        return None
    return {"gia": dict(sorted(prices.items())), "tu": start.isoformat(), "den": end.isoformat()}


# --- Hỏi SerpApi ---


def _fetch(origin, dest):
    key = _key()
    if not key:
        return None
    if quota_left() <= 0:
        log.warning("Phần nền đã dùng hết %s lượt SerpApi của tháng, giữ giá cũ", BACKGROUND_CAP)
        return None
    start = _today()
    end = start + timedelta(days=DAYS)
    query = {"engine": "google_flights_calendar", "departure_id": origin, "arrival_id": dest, "type": "2",
             "date_range_start": start.isoformat(), "date_range_end": end.isoformat(), "currency": "VND",
             "hl": "vi", "gl": "vn"}
    return parse(ask(query), start, end)


def _make_source(origin, dest):
    return nguon_ngoai.Source(f"google-ve-{origin}-{dest}", lambda: _fetch(origin, dest), TTL, retry=RETRY, keep=KEEP)


SOURCES = {route: _make_source(*route) for route in ROUTES}


def prices(origin, dest):
    """{"days": {date: giá}, "at": datetime UTC} của chặng, hay None khi chưa có khoá, chưa có số hay không phải chặng chính.
    Số cũ quá hạn thì luồng nền hỏi lại; trang không chờ."""
    source = SOURCES.get((origin, dest))
    if source is None or not enabled():
        return None
    value = source.get()
    if not isinstance(value, dict) or not isinstance(value.get("gia"), dict):
        return None
    days = {}
    for day, price in value["gia"].items():
        try:
            days[date.fromisoformat(day)] = int(price)
        except (TypeError, ValueError):
            continue
    if not days:
        return None
    return {"days": days, "at": source.updated() or datetime.now(timezone.utc)}


def forget_all():
    for source in SOURCES.values():
        source.forget()


# --- Link Google Flights ---


def _tfs(origin, dest, day):
    """Tham số tfs của Google Flights cho vé một chiều, một người lớn, hạng phổ thông (đã so với link SerpApi trả về)."""
    leg = (b"\x12\x0a" + day.isoformat().encode() + b"\x6a\x07\x08\x01\x12\x03" + origin.encode()
           + b"\x72\x07\x08\x01\x12\x03" + dest.encode())
    raw = b"\x08\x1c\x10\x02\x1a" + bytes([len(leg)]) + leg + b"\x40\x01\x48\x01\x70\x01\x98\x01\x02"
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def link(origin, dest, day):
    """Trang Google Flights đúng chặng, đúng ngày, tính bằng đồng."""
    return "https://www.google.com/travel/flights?" + urllib.parse.urlencode(
        {"hl": "vi", "gl": "vn", "curr": "VND", "tfs": _tfs(origin, dest, day), "tfu": "EgIIAQ"})
