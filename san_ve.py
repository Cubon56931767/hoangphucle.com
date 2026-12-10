"""Săn vé máy bay giá rẻ: lớp lấy giá vé (không có bảng, route hay giao diện). Tên sân bay, hãng bay ở san_bay.py.

Nguồn: Travelpayouts Data API (dữ liệu của Aviasales), miễn phí với token lấy trong tài khoản Travelpayouts của chủ trang.
Chủ trang tự ghi vào .env: TRAVELPAYOUTS_TOKEN=... và (tuỳ chọn) TRAVELPAYOUTS_MARKER=... Không có token thì mọi hàm
trả rỗng và không gọi mạng. SAN_VE_ENABLED=0 hoặc MARKET_ENABLED=0 (kiểm thử) cũng tắt hẳn.
Không dùng Amadeus Self-Service (đóng 17/07/2026), Kiwi Tequila (chỉ nhận theo lời mời), không đọc trang Google Flights
hay trang hãng bay, không vượt rào chống bot.

QUAN TRỌNG: đây là giá ĐÃ LƯU từ các lượt tìm vé của người dùng Aviasales (tài liệu nói trong khoảng 48 giờ qua),
không phải giá trực tiếp. Chặng ít người tìm (nhiều chặng nội địa Việt Nam) có thể không có giá, hoặc giá đã cũ.
Giá thật phải xem lại trên Aviasales hay trang hãng trước khi mua.

--- API dùng ở đây (ghi lại ngày 16/11/2026) ---
Gốc: https://api.travelpayouts.com. Xác thực: header "X-Access-Token: <token>" (API cũng nhận ?token=, nhưng trang này
không bao giờ đưa token vào URL, để token không lọt vào log). Gọi thử không token: HTTP 401, Content-Type text/plain,
thân "Unauthorized" (đã thử thật ngày 16/11/2026 với prices_for_dates, grouped_prices, /v1/city-directions và
/v2/prices/latest).
Câu trả lời JSON {"success": true|false, "data": ..., "error": null|"...", "currency": "<mã tiền>"}. Ngày giờ theo
ISO 8601; departure_at mang giờ địa phương kèm múi giờ (ví dụ "2026-12-12T07:00:00+07:00"). Nên xin gzip
(Accept-Encoding: gzip), urllib không tự giải nén nên _gunzip làm việc đó, có giới hạn kích thước.

1. GET /aviasales/v3/prices_for_dates  (dùng cho cheapest và popular_from)
   Vé rẻ nhất cho ngày hay tháng cụ thể. Travelpayouts khuyên dùng hàm này thay cho /v1/prices/cheap,
   /v1/prices/direct, /v1/city-directions và /v2/prices/latest.
   Tham số: origin, destination (mã IATA thành phố hoặc sân bay; bỏ destination thì lấy mọi điểm đến),
   departure_at và return_at (YYYY-MM hoặc YYYY-MM-DD; vé một chiều thì bỏ return_at), one_way (true/false),
   direct (true = chỉ bay thẳng, mặc định false), sorting (price mặc định, hoặc route = theo độ phổ biến),
   unique (true = mỗi điểm đến một vé, khi chỉ có origin), limit (mặc định 30, tối đa 1000), page (mặc định 1),
   market (dữ liệu của thị trường nào; mặc định theo nơi đi, không rõ thì ru; trang không gửi),
   currency (mặc định rub).
   Mỗi dòng trong "data" (danh sách): origin, destination (mã thành phố), origin_airport, destination_airport,
   price, airline, flight_number, departure_at, return_at, transfers, return_transfers, duration (phút, cả đi và về),
   duration_to, duration_back, link (đường dẫn tương đối, nối sau https://www.aviasales.com để mở đúng vé).
   Không có found_at, nên Offer lấy giờ máy chủ lấy về.
2. GET /aviasales/v3/grouped_prices  (dùng cho lich_thang: giá rẻ nhất từng ngày trong tháng)
   Tham số như trên, thêm group_by=departure_at (mặc định) hoặc month. "data" là từ điển {"2026-12-01": {dòng như
   trên}, ...}.
3. Không dùng nhưng đã xem: /v1/city-directions (data là {mã điểm đến: {origin, destination, price, transfers, airline,
   flight_number, departure_at, return_at, expires_at}}), /v2/prices/latest (data là danh sách {origin, destination,
   depart_date, return_date, number_of_changes, value, found_at, distance, actual}, cần period_type). _offer vẫn đọc
   được các trường kiểu cũ này (value, depart_date, number_of_changes, found_at) nếu sau này cần.
4. File dữ liệu, không cần token: https://api.travelpayouts.com/data/en/airports.json, airlines.json, cities.json,
   countries.json. Có cả /data/vi/..., nhưng ngày 16/11/2026 mọi ô "name" tiếng Việt đều null, nên san_bay.py tự giữ
   tên tiếng Việt. Ở đó Cam Ranh là sân bay CXR thuộc thành phố NHA (Nha Trang).

Tiền tệ: xin currency=vnd. Tài liệu không liệt kê các mã tiền được nhận, nên chưa chắc VND có. Trang đọc trường
"currency" trong câu trả lời: là "vnd" thì dùng luôn; là tiền khác (hoặc API báo lỗi về currency) thì từ đó xin usd
và đổi ra đồng theo tỷ giá bán của Vietcombank (cùng nguồn với bảng giá ở prices.py), làm tròn tới nghìn đồng.
Không có tỷ giá thì bỏ giá đó chứ không đoán. Giá ngoài khoảng 100.000 đến 2 tỷ đồng bị coi là sai và bỏ.

Giới hạn của Travelpayouts (bài "API rate limits" trên support.travelpayouts.com, áp dụng từ 14/06/2024): tính theo
phút, từ 60 đến 600 lần mỗi phút tuỳ hàm; vượt thì bị chặn tới hết phút đó. Câu trả lời có header X-Rate-Limit,
X-Rate-Limit-Remaining, X-Rate-Limit-Reset (số giây tới lúc mở lại).
Trang tự giới hạn chặt hơn nhiều: tối đa CALLS_PER_HOUR (60) lần mỗi giờ cho cả trang; mỗi truy vấn giữ 3 giờ trong
bộ nhớ (LRU, tối đa CACHE_MAX khoá); quá 3 giờ vẫn trả số cũ (tới 24 giờ) và lấy lại ở nền như co_phieu._cached.
Lỗi 429, 5xx hay lỗi mạng: tạm ngừng gọi 1, 2, 4... phút (tối đa 1 giờ), có Reset thì chờ ít nhất chừng đó.
401/403 (token sai): ngừng 6 giờ. Chờ tối đa 10 giây mỗi lần gọi, thân câu trả lời tối đa 2 MB (giải nén tối đa 8 MB),
không theo chuyển hướng (để token không bị gửi sang máy khác). Log chỉ ghi tên hàm API và mã lỗi, không ghi URL hay token.

Nguồn tài liệu: https://support.travelpayouts.com/hc/en-us/articles/203956163 (Aviasales Data API, trang này chặn máy
đọc tự động nên đọc qua kết quả tìm kiếm), https://support.travelpayouts.com/hc/en-us/articles/4402565416594 (giới hạn),
https://travelpayouts-data-api.readthedocs.io/ và https://travelpayouts.github.io/slate/ (v1, v2, file dữ liệu).
Lần đầu có token thật, nên gọi thử một lần để xác nhận dạng câu trả lời v3 và việc VND có được nhận hay không.

--- Hàm cho phần khác dùng ---
enabled(), cheapest(...), popular_from(...), lich_thang(...), score(...), booking_link(offer), tinh_trang().
cheapest, popular_from, lich_thang không bao giờ ném lỗi và không bắt trang chờ quá khoảng 1 giây khi chưa có số
(trả [] và lấy ở nền). Việc chạy nền (kiểm tra giá theo lịch) muốn chờ lấy xong thì truyền wait=15.

Offer (dict, khoá cố định): origin, destination (mã sân bay nếu nguồn có, không thì mã thành phố), depart
("YYYY-MM-DD", ngày địa phương), return (None hoặc "YYYY-MM-DD"), price (int, đồng), currency ("VND"), airline (mã IATA),
airline_name, flight_number ("VJ123" hoặc None), transfers (số điểm dừng nhiều nhất của một chiều), duration_min
(thời gian bay chiều đi, phút, hoặc None), found_at (ISO 8601 UTC), link (link Aviasales tới đúng vé, hoặc None),
source ("travelpayouts").
"""
import calendar
import json
import logging
import math
import os
import re
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import OrderedDict, deque
from datetime import date, datetime, timedelta, timezone

import market
import prices
import san_bay
from gio import TIMEZONE
from spotify import tls_context

log = logging.getLogger("site.san_ve")

API = "https://api.travelpayouts.com"
PRICES_FOR_DATES = "/aviasales/v3/prices_for_dates"
GROUPED_PRICES = "/aviasales/v3/grouped_prices"
AVIASALES = "https://www.aviasales.com"
USER_AGENT = "hoangphucle.com (trang ca nhan)"

TIMEOUT_SECONDS = 10
BODY_MAX = 2 * 1024 * 1024
UNZIPPED_MAX = 8 * 1024 * 1024
ERROR_BODY_MAX = 2048

TTL = 3 * 3600
STALE_MAX = 24 * 3600
FAIL_RETRY = 15 * 60
CACHE_MAX = 300
CALLS_PER_HOUR = 60
PAUSE_FIRST = 60
PAUSE_MAX = 3600
AUTH_PAUSE = 6 * 3600
COLD_WAIT = 1.0
RATE_TTL = 6 * 3600

RANGE_DAYS_MAX = 92
ROUND_TRIP_KEYS_MAX = 4
MONTHS_AHEAD_MAX = 12
ROUTE_LIMIT = 300
POPULAR_LIMIT = 300
RESULT_MAX = 1000
PRICE_MIN = 100_000
PRICE_MAX = 2_000_000_000
DURATION_MAX = 4000
LINK_MAX = 1500

# Luật chấm giá (score). Đổi ở đây là đổi cho mọi nơi.
HISTORY_MIN = 3
ALL_TIME_LOW_MIN = 10
DROP_GREAT = 25.0
DROP_GOOD = 15.0

_TOKEN = re.compile(r"[A-Za-z0-9_-]{8,128}")
_MARKER = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_IATA = re.compile(r"[A-Z]{3}")
_MONTH = re.compile(r"(\d{4})-(\d{2})")

_lock = threading.Lock()
_store = OrderedDict()  # khoá -> [lúc lấy được, lúc thử gần nhất, danh sách Offer hoặc None, lần thử gần nhất lỗi]
_running = {}  # khoá -> threading.Event, đang lấy ở nền
_calls = deque()  # time.monotonic() của từng lần gọi trong giờ qua
_pause = {"until": 0.0, "step": 0}
_currency = {"ask": "vnd"}
_rates = {"at": 0.0, "tried": 0.0, "data": None}


class _HttpError(Exception):
    def __init__(self, status, reset=None, body=""):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.reset = reset
        self.body = body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Không theo chuyển hướng: header X-Access-Token sẽ bị gửi kèm sang chỗ mới."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# --- Bật, tắt ---


def _token():
    token = os.environ.get("TRAVELPAYOUTS_TOKEN", "").strip()
    return token if _TOKEN.fullmatch(token) else ""


def _marker():
    marker = os.environ.get("TRAVELPAYOUTS_MARKER", "").strip()
    return marker if _MARKER.fullmatch(marker) else ""


def enabled():
    """Có token và không bị tắt (SAN_VE_ENABLED=0 hay MARKET_ENABLED=0). Không gọi mạng."""
    return (bool(_token()) and os.environ.get("SAN_VE_ENABLED", "1") != "0"
            and os.environ.get("MARKET_ENABLED", "1") != "0")


# --- Gọi API ---


def _open(request):
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=tls_context()))
    return opener.open(request, timeout=TIMEOUT_SECONDS)


def _seconds(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _gunzip(body):
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = inflater.decompress(body, UNZIPPED_MAX + 1)
    if len(out) > UNZIPPED_MAX or inflater.unconsumed_tail:
        raise ValueError("Câu trả lời giải nén quá lớn")
    return out


def _http_json(path, params):
    """Một lần gọi Travelpayouts. Trả (JSON, {tên header giới hạn: giá trị}). Lỗi HTTP ném _HttpError."""
    url = API + path + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        "X-Access-Token": _token(), "Accept": "application/json", "Accept-Encoding": "gzip", "User-Agent": USER_AGENT,
    })
    try:
        with _open(request) as response:
            body = response.read(BODY_MAX + 1)
            encoding = (response.headers.get("Content-Encoding") or "").lower()
            limits = {name: response.headers.get(name) for name in ("X-Rate-Limit-Remaining", "X-Rate-Limit-Reset")}
    except urllib.error.HTTPError as error:
        try:
            text = error.read(ERROR_BODY_MAX).decode("utf-8", "replace")
        except Exception:  # Thân lỗi chỉ để đoán nguyên nhân, đọc không được cũng không sao.
            text = ""
        reset = _seconds(error.headers.get("X-Rate-Limit-Reset")) if error.headers else None
        error.close()
        raise _HttpError(error.code, reset, text) from None
    if len(body) > BODY_MAX:
        raise ValueError("Câu trả lời quá lớn")
    if "gzip" in encoding:
        body = _gunzip(body)
    return json.loads(body), limits


def _take_budget():
    now = time.monotonic()
    with _lock:
        while _calls and now - _calls[0] > 3600:
            _calls.popleft()
        if now < _pause["until"] or len(_calls) >= CALLS_PER_HOUR:
            return False
        _calls.append(now)
        return True


def _back_off(hint=None, seconds=None):
    with _lock:
        if seconds is None:
            _pause["step"] = min(_pause["step"] + 1, 12)
            seconds = min(PAUSE_FIRST * 2 ** (_pause["step"] - 1), PAUSE_MAX)
            if hint:
                seconds = max(seconds, min(hint, PAUSE_MAX))
        _pause["until"] = max(_pause["until"], time.monotonic() + seconds)


def _went_well(limits):
    with _lock:
        _pause["step"] = 0
    limits = limits or {}
    remaining, reset = _seconds(limits.get("X-Rate-Limit-Remaining")), _seconds(limits.get("X-Rate-Limit-Reset"))
    if remaining is not None and remaining < 1 and reset:
        _back_off(seconds=min(reset, PAUSE_MAX))


# --- Tiền tệ ---


def _vnd_rates():
    """{mã tiền: tỷ giá bán Vietcombank}. Chỉ gọi ở luồng nền, giữ RATE_TTL."""
    now = time.time()
    with _lock:
        cached, at, tried = _rates["data"], _rates["at"], _rates["tried"]
        if (cached and now - at < RATE_TTL) or now - tried < FAIL_RETRY:
            return cached or {}
        _rates["tried"] = now
    try:
        parsed = prices.parse_fx(prices.http_get(prices.VCB_URL))
    except Exception as error:  # Lỗi tỷ giá chỉ làm giá ngoại tệ bị bỏ qua.
        log.warning("Không lấy được tỷ giá Vietcombank cho săn vé: %s", type(error).__name__)
        parsed = None
    if parsed:
        data = {row["code"]: row["sell"] for row in parsed["rates"] if row.get("sell")}
        with _lock:
            _rates.update(at=time.time(), data=data)
        return data
    return cached or {}


def to_vnd(amount, currency, rates=None):
    """Giá từ API ra số nguyên đồng. Tiền khác VND đổi theo tỷ giá rates ({mã: đồng}), làm tròn nghìn đồng.
    Số lạ, thiếu tỷ giá hay giá ngoài khoảng hợp lý trả None."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
        return None
    code = currency.strip().upper() if isinstance(currency, str) else ""
    if code == "VND":
        value = int(round(amount))
    else:
        rate = (rates or {}).get(code)
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate <= 0:
            return None
        value = int(round(amount * rate / 1000.0)) * 1000
    return value if PRICE_MIN <= value <= PRICE_MAX else None


# --- Đọc câu trả lời ---


def _iata(value):
    code = value.strip().upper() if isinstance(value, str) else ""
    return code if _IATA.fullmatch(code) else ""


def _code(value):
    """Mã IATA từ tham số: 'HAN' giữ nguyên, chữ như 'ha noi' thì đọc bằng san_bay.ma_san_bay. Không hiểu trả ''."""
    if isinstance(value, str) and _IATA.fullmatch(value.strip()):
        return value.strip()
    return san_bay.ma_san_bay(value) or ""


def _day(value):
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def _whole(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) and value >= 0 else None


def _utc(value):
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _with_marker(url):
    """Thêm marker (mã đối tác Travelpayouts) vào cuối link, không đụng tới phần còn lại của link."""
    marker = _marker()
    if not marker or re.search(r"[?&]marker=", url):
        return url
    return url + ("&" if "?" in url else "?") + "marker=" + marker


def _ticket_link(value):
    """Trường link của API là đường dẫn tương đối ("/search/HAN1212SGN1?t=..."). Chỉ nhận đúng dạng đó."""
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//") or len(value) > LINK_MAX:
        return None
    if re.search(r"[\s\\<>\"']", value):
        return None
    return _with_marker(AVIASALES + value)


def _flight_number(airline, value):
    if isinstance(value, bool):
        return None
    text = str(value).strip().upper() if isinstance(value, (int, str)) else ""
    if re.fullmatch(r"\d{1,4}", text) and airline:
        return airline + text
    if re.fullmatch(r"[A-Z0-9]{2}\d{1,4}", text):
        return text
    return None


def _offer(row, currency, rates, fetched_at):
    """Một dòng của API ra một Offer. Dòng thiếu hay lạ trả None."""
    if not isinstance(row, dict):
        return None
    origin = _iata(row.get("origin_airport")) or _iata(row.get("origin"))
    destination = _iata(row.get("destination_airport")) or _iata(row.get("destination"))
    depart = _day(row.get("departure_at") or row.get("depart_date"))
    back = _day(row.get("return_at") or row.get("return_date"))
    price = to_vnd(row.get("price", row.get("value")), currency, rates)
    if not origin or not destination or origin == destination or not depart or price is None:
        return None
    if back and back < depart:
        return None
    airline = (row.get("airline") or "").strip().upper() if isinstance(row.get("airline"), str) else ""
    airline = airline if san_bay.la_ma_hang(airline) else ""
    transfers = _whole(row.get("transfers", row.get("number_of_changes")))
    back_transfers = _whole(row.get("return_transfers")) if back else None
    duration = _whole(row.get("duration_to")) or _whole(row.get("duration"))
    return {
        "origin": origin,
        "destination": destination,
        "depart": depart,
        "return": back,
        "price": price,
        "currency": "VND",
        "airline": airline,
        "airline_name": san_bay.hang_bay(airline) if airline else "",
        "flight_number": _flight_number(airline, row.get("flight_number")),
        "transfers": max(transfers or 0, back_transfers or 0),
        "duration_min": duration if duration and duration <= DURATION_MAX else None,
        "found_at": _utc(row.get("found_at")) or fetched_at,
        "link": _ticket_link(row.get("link")),
        "source": "travelpayouts",
    }


def _rows(data):
    """Dòng giá trong "data": danh sách (prices_for_dates) hoặc từ điển theo ngày/điểm đến (grouped_prices)."""
    rows = data.get("data")
    if isinstance(rows, list):
        return rows
    if isinstance(rows, dict):
        return list(rows.values())
    return None


def parse_offers(data, rates=None, asked="vnd", fetched_at=None):
    """Câu trả lời của prices_for_dates hay grouped_prices ra danh sách Offer. Câu trả lời lạ hoặc báo lỗi trả None.
    rates: {mã tiền: đồng}, chỉ cần khi API trả tiền khác VND."""
    if not isinstance(data, dict) or data.get("success") is False:
        return None
    rows = _rows(data)
    if rows is None:
        return None
    currency = data.get("currency") if isinstance(data.get("currency"), str) else asked
    fetched_at = fetched_at or _now_utc()
    offers = [_offer(row, currency, rates, fetched_at) for row in rows[:RESULT_MAX]]
    return [offer for offer in offers if offer]


# --- Bộ nhớ đệm và việc nền ---


def _request(key):
    kind = key[0]
    if kind == "dates":
        _, origin, destination, depart, back, direct = key
        params = {"origin": origin, "destination": destination, "departure_at": depart,
                  "one_way": "false" if back else "true", "direct": "true" if direct else "false",
                  "sorting": "price", "limit": ROUTE_LIMIT, "page": 1}
        if back:
            params["return_at"] = back
        return PRICES_FOR_DATES, params
    if kind == "popular":
        _, origin, month = key
        return PRICES_FOR_DATES, {"origin": origin, "departure_at": month, "one_way": "true", "direct": "false",
                                  "unique": "true", "sorting": "price", "limit": POPULAR_LIMIT, "page": 1}
    _, origin, destination, month, direct = key  # "calendar"
    return GROUPED_PRICES, {"origin": origin, "destination": destination, "departure_at": month,
                            "group_by": "departure_at", "direct": "true" if direct else "false"}


def _fetch(key):
    """Gọi API cho một khoá. Trả danh sách Offer (có thể rỗng), hoặc None nếu lần này lỗi."""
    path, params = _request(key)
    name = path.rsplit("/", 1)[-1]
    for attempt in range(2):
        with _lock:
            asked = _currency["ask"]
        try:
            data, limits = _http_json(path, {**params, "currency": asked})
        except _HttpError as error:
            if error.status == 400 and asked != "usd" and "currency" in error.body.lower() and attempt == 0:
                log.warning("Travelpayouts không nhận currency=%s, từ nay xin usd rồi đổi ra đồng.", asked)
                with _lock:
                    _currency["ask"] = "usd"
                if _take_budget():
                    continue
                return None
            if error.status == 400:
                return []  # Truy vấn không có dữ liệu (ví dụ ngày đã qua): coi như không có vé.
            if error.status in (401, 403):
                log.warning("Travelpayouts từ chối token (mã %s). Kiểm tra TRAVELPAYOUTS_TOKEN trong .env.", error.status)
                _back_off(seconds=AUTH_PAUSE)
            elif error.status == 429 or error.status >= 500:
                log.warning("Travelpayouts %s trả mã %s, tạm ngừng gọi.", name, error.status)
                _back_off(error.reset)
            else:
                log.warning("Travelpayouts %s trả mã %s.", name, error.status)
            return None
        except Exception as error:  # Lỗi mạng, hết giờ, JSON hỏng: tạm ngừng rồi thử lại sau.
            log.warning("Không lấy được giá vé (%s): %s", name, type(error).__name__)
            _back_off()
            return None
        _went_well(limits)
        if isinstance(data, dict) and data.get("success") is False and asked != "usd" and attempt == 0 \
                and "currency" in str(data.get("error") or "").lower():
            with _lock:
                _currency["ask"] = "usd"
            if _take_budget():
                continue
            return None
        currency = data.get("currency") if isinstance(data, dict) and isinstance(data.get("currency"), str) else asked
        rates = None
        if currency.strip().lower() != "vnd":
            if asked == "vnd":
                log.warning("Travelpayouts trả giá bằng %s dù xin vnd, từ nay xin usd rồi đổi ra đồng.", currency[:8])
                with _lock:
                    _currency["ask"] = "usd"
            rates = _vnd_rates()
        offers = parse_offers(data, rates, asked, _now_utc())
        if offers is None:
            log.warning("Câu trả lời %s của Travelpayouts có dạng lạ, bỏ qua.", name)
        return offers
    return None


def _load(key, event):
    try:
        offers = _fetch(key)
    except Exception as error:  # Không để luồng nền chết vì lỗi lạ.
        log.warning("Lỗi khi lấy giá vé: %s", type(error).__name__)
        offers = None
    now = time.time()
    with _lock:
        entry = _store.get(key)
        if offers is not None:
            _store[key] = [now, now, offers, False]
        elif entry:
            entry[1], entry[3] = now, True  # Lỗi thì giữ số cũ, FAIL_RETRY sau thử lại.
        else:
            _store[key] = [0.0, now, None, True]
        _store.move_to_end(key)
        while len(_store) > CACHE_MAX:
            _store.popitem(last=False)
        _running.pop(key, None)
    event.set()


def _start(key):
    """Bắt đầu lấy khoá này ở nền (nếu chưa lấy, còn lượt gọi và không đang tạm ngừng). Trả Event hoặc None."""
    with _lock:
        if key in _running:
            return _running[key]
    if not enabled() or not _take_budget():
        return None
    event = threading.Event()
    with _lock:
        if key in _running:  # Luồng khác vừa bắt đầu trước.
            return _running[key]
        _running[key] = event
    threading.Thread(target=_load, args=(key, event), daemon=True, name="san-ve").start()
    return event


def _lookup(key):
    """(danh sách Offer đang có hoặc None, Event nếu đang lấy mà chưa có gì để trả)."""
    now = time.time()
    with _lock:
        entry = _store.get(key)
        if entry:
            _store.move_to_end(key)
            entry = list(entry)
    if entry:
        at, tried, offers, failed = entry
        stale = offers is None or now - at >= TTL
        if stale and (not failed or now - tried >= FAIL_RETRY):
            _start(key)
        if offers is not None and now - at < STALE_MAX:
            return offers, None
        with _lock:
            return None, _running.get(key)
    return None, _start(key)


def _gather(keys, wait):
    """Gộp Offer của nhiều khoá. Khoá chưa có thì bắt đầu lấy cả loạt ở nền, rồi chờ chung tối đa wait giây."""
    deadline = time.monotonic() + max(0.0, min(float(wait), 60.0))
    found, pending = [], []
    for key in keys:
        offers, event = _lookup(key)
        if offers is not None:
            found.extend(offers)
        elif event is not None:
            pending.append((key, event))
    for key, event in pending:
        if event.wait(max(0.0, deadline - time.monotonic())):
            with _lock:
                entry = _store.get(key)
            if entry and entry[2] is not None:
                found.extend(entry[2])
    return found


def _wait_value(wait):
    return wait if isinstance(wait, (int, float)) and not isinstance(wait, bool) and math.isfinite(wait) else COLD_WAIT


# --- Ngày ---


def _today():
    return datetime.now(TIMEZONE).date()


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _months(start, end):
    """Các tháng 'YYYY-MM' từ start tới end."""
    months, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _periods(start, end):
    """Đúng một ngày thì hỏi theo ngày (YYYY-MM-DD), dài hơn thì hỏi theo từng tháng."""
    return [start.isoformat()] if start == end else _months(start, end)


def _sorted(offers):
    unique = {}
    for offer in offers:
        mark = (offer["origin"], offer["destination"], offer["depart"], offer["return"], offer["price"],
                offer["airline"], offer["flight_number"])
        unique.setdefault(mark, offer)
    return sorted(unique.values(), key=lambda offer: (offer["price"], offer["depart"], offer["return"] or ""))


def _limit(value, default):
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(1, min(value, RESULT_MAX))


# --- Hàm cho phần khác dùng ---


def cheapest(origin, destination, depart_from, depart_to, return_from=None, return_to=None, max_transfers=None,
             limit=20, *, wait=COLD_WAIT):
    """Vé rẻ nhất từ origin tới destination, ngày đi trong [depart_from, depart_to] (datetime.date), có ngày về thì
    là vé khứ hồi với ngày về trong [return_from, return_to]. max_transfers=0 là chỉ bay thẳng.

    Trả danh sách Offer xếp theo giá tăng dần (tối đa limit). Lấy từ bộ nhớ đệm; số cũ thì lấy lại ở nền. Chưa có
    thì chờ tối đa wait giây (mặc định 1) rồi trả [] và lấy tiếp ở nền. Không bao giờ ném lỗi; tắt thì trả [].
    Khoảng ngày đi dài hơn RANGE_DAYS_MAX ngày thì chỉ xét RANGE_DAYS_MAX ngày đầu.
    """
    try:
        if not enabled():
            return []
        origin, destination = _code(origin), _code(destination)
        if not _IATA.fullmatch(origin) or not _IATA.fullmatch(destination) or origin == destination:
            return []
        start, end = _as_date(depart_from), _as_date(depart_to) or _as_date(depart_from)
        if not start or not end:
            return []
        start, end = min(start, end), max(start, end)
        today = _today()
        start = max(start, today)
        end = min(end, start + timedelta(days=RANGE_DAYS_MAX))
        if end < start:
            return []
        back_start, back_end = _as_date(return_from), _as_date(return_to)
        round_trip = bool(back_start or back_end)
        if round_trip:
            back_start, back_end = back_start or start, back_end or back_start
            back_start, back_end = min(back_start, back_end), max(back_start, back_end)
            back_start = max(back_start, start)
            back_end = min(back_end, back_start + timedelta(days=RANGE_DAYS_MAX))
            if back_end < back_start:
                return []
        stops = _whole(max_transfers) if max_transfers is not None else None
        direct = stops == 0
        departs = _periods(start, end)
        backs = _periods(back_start, back_end) if round_trip else [None]
        keys = [("dates", origin, destination, go, back, direct) for go in departs for back in backs]
        keys = keys[:ROUND_TRIP_KEYS_MAX] if round_trip else keys

        low, high = start.isoformat(), end.isoformat()
        back_low = back_start.isoformat() if round_trip else None
        back_high = back_end.isoformat() if round_trip else None

        def fits(offer):
            if not low <= offer["depart"] <= high:
                return False
            if stops is not None and offer["transfers"] > stops:
                return False
            if round_trip:
                return offer["return"] is not None and back_low <= offer["return"] <= back_high
            return offer["return"] is None

        offers = [offer for offer in _gather(keys, _wait_value(wait)) if fits(offer)]
        return [dict(offer) for offer in _sorted(offers)[:_limit(limit, 20)]]
    except Exception as error:  # Hứa với phần khác: không bao giờ ném lỗi.
        log.warning("cheapest gặp lỗi: %s", type(error).__name__)
        return []


def popular_from(origin, month=None, limit=30, *, wait=COLD_WAIT):
    """Vé một chiều rẻ nhất đã biết từ origin tới nhiều điểm đến, mỗi điểm đến một vé, xếp theo giá tăng dần.
    month 'YYYY-MM' (từ tháng này tới MONTHS_AHEAD_MAX tháng sau), hoặc None là 30 ngày tới. Không bao giờ ném lỗi."""
    try:
        if not enabled():
            return []
        origin = _code(origin)
        if not _IATA.fullmatch(origin):
            return []
        today = _today()
        if month is None:
            low, high = today, today + timedelta(days=30)
        else:
            match = _MONTH.fullmatch(month.strip()) if isinstance(month, str) else None
            if not match or not 1 <= int(match.group(2)) <= 12:
                return []
            year, number = int(match.group(1)), int(match.group(2))
            first = date(year, number, 1)
            last = date(year, number, calendar.monthrange(year, number)[1])
            if last < today or first > today + timedelta(days=31 * MONTHS_AHEAD_MAX):
                return []
            low, high = max(first, today), last
        keys = [("popular", origin, item) for item in _months(low, high)]
        best = {}
        for offer in _gather(keys, _wait_value(wait)):
            if offer["origin"] == offer["destination"] or offer["destination"] == origin or offer["return"]:
                continue
            if not low.isoformat() <= offer["depart"] <= high.isoformat():
                continue
            old = best.get(offer["destination"])
            if old is None or (offer["price"], offer["depart"]) < (old["price"], old["depart"]):
                best[offer["destination"]] = offer
        return [dict(offer) for offer in _sorted(best.values())[:_limit(limit, 30)]]
    except Exception as error:
        log.warning("popular_from gặp lỗi: %s", type(error).__name__)
        return []


def lich_thang(origin, destination, month, direct=False, *, wait=COLD_WAIT):
    """Lịch giá một chiều của một tháng ('YYYY-MM'): mỗi ngày một vé rẻ nhất đã biết, xếp theo ngày đi.
    Dùng /aviasales/v3/grouped_prices. Không bao giờ ném lỗi."""
    try:
        if not enabled():
            return []
        origin, destination = _code(origin), _code(destination)
        match = _MONTH.fullmatch(month.strip()) if isinstance(month, str) else None
        if not _IATA.fullmatch(origin) or not _IATA.fullmatch(destination) or origin == destination or not match:
            return []
        year, number = int(match.group(1)), int(match.group(2))
        if not 1 <= number <= 12:
            return []
        today = _today()
        last = date(year, number, calendar.monthrange(year, number)[1])
        if last < today or date(year, number, 1) > today + timedelta(days=31 * MONTHS_AHEAD_MAX):
            return []
        key = ("calendar", origin, destination, f"{year:04d}-{number:02d}", bool(direct))
        days = {}
        for offer in _gather([key], _wait_value(wait)):
            if offer["return"] or offer["depart"] < today.isoformat() or (direct and offer["transfers"]):
                continue
            old = days.get(offer["depart"])
            if old is None or offer["price"] < old["price"]:
                days[offer["depart"]] = offer
        return [dict(days[day]) for day in sorted(days)]
    except Exception as error:
        log.warning("lich_thang gặp lỗi: %s", type(error).__name__)
        return []


def _vnd_text(value):
    return market.vn_number(value, 0) + " đ"


def score(offers, history, max_price=None):
    """Chấm vé rẻ nhất trong offers so với lịch sử giá của cùng một theo dõi. Hàm thuần, không gọi mạng.

    history: danh sách giá (int, đồng) đã thấy trước đây cho cùng theo dõi, không gồm lần này; có thể rỗng.
    median: trung vị của history. drop_pct: rẻ hơn trung vị bao nhiêu phần trăm (âm là đắt hơn), một chữ số lẻ.
    Luật (đơn giản, giải thích được):
    - "khong-co": không có vé nào.
    - "rat-tot": (không đặt max_price, hoặc giá <= max_price) VÀ (rẻ hơn trung vị từ 25% trở lên, hoặc thấp hơn mọi giá
      trước đây khi đã có từ 10 lần ghi nhận).
    - "tot": giá <= max_price, hoặc rẻ hơn trung vị từ 15% trở lên.
    - "binh-thuong": còn lại.
    So với trung vị chỉ tính khi history có từ 3 giá trở lên; ít hơn thì chỉ max_price mới làm thành vé rẻ.
    is_deal = level là "rat-tot" hoặc "tot". reason là một câu tiếng Việt cho khách đọc.
    """
    valid = [offer for offer in offers or [] if isinstance(offer, dict) and _whole(offer.get("price"))]
    seen = [price for price in (_whole(item) for item in history or []) if price]
    median = int(round(statistics.median(seen))) if seen else None
    limit = _whole(max_price) if max_price is not None else None
    if not valid:
        return {"best": None, "is_deal": False, "level": "khong-co",
                "reason": "Chưa thấy vé nào cho chặng này trong dữ liệu gần đây", "median": median, "drop_pct": None}
    best = min(valid, key=lambda offer: (offer["price"], offer.get("depart") or ""))
    price = best["price"]
    drop = (median - price) / median * 100 if median else None
    enough = len(seen) >= HISTORY_MIN
    under = limit is not None and price <= limit
    price_ok = limit is None or under
    lowest = len(seen) >= ALL_TIME_LOW_MIN and price < min(seen)
    big = enough and drop is not None and drop >= DROP_GREAT
    good = enough and drop is not None and drop >= DROP_GOOD

    if price_ok and (big or lowest):
        level = "rat-tot"
    elif under or good:
        level = "tot"
    else:
        level = "binh-thuong"

    def compared():
        if not seen:
            return "chưa có giá nào trước đây để so sánh"
        if not enough:
            return f"mới có {len(seen)} lần ghi nhận giá, cần ít nhất {HISTORY_MIN} lần để so với giá thường thấy"
        usual = f"giá thường thấy (khoảng {_vnd_text(median)})"
        if drop >= 1:
            return f"rẻ hơn {math.floor(drop)}% so với {usual}"
        if drop <= -1:
            return f"đắt hơn {math.floor(-drop)}% so với {usual}"
        return f"ngang {usual}"

    parts = []
    if lowest and level == "rat-tot":
        parts.append(f"thấp nhất trong {len(seen)} lần ghi nhận giá")
        if drop >= 1:
            parts.append(compared())
    elif enough or not under:
        parts.append(compared())
    if under:
        parts.append(f"dưới mức giá bạn đặt ({_vnd_text(limit)})")
        if not enough:
            parts.append(compared())
    elif limit is not None:
        parts.append(("nhưng vẫn " if good else "") + f"cao hơn mức giá bạn đặt ({_vnd_text(limit)})")
    if level == "binh-thuong" and enough and 1 <= drop < DROP_GOOD:
        parts.append("chưa đủ để gọi là vé rẻ")
    reason = ", ".join(parts)
    return {"best": best, "is_deal": level in ("rat-tot", "tot"), "level": level, "reason": reason[:1].upper() + reason[1:],
            "median": median, "drop_pct": round(drop, 1) if drop is not None else None}


def booking_link(offer):
    """Link https tới trang tìm vé Aviasales cho đúng chặng và ngày của offer (1 người lớn, hạng phổ thông).
    Dạng https://www.aviasales.com/search/HAN1212SGN1 (đi HAN 12/12 tới SGN, 1 người), khứ hồi HAN1212SGN20121.
    Có TRAVELPAYOUTS_MARKER thì thêm ?marker=... để Travelpayouts ghi nhận hoa hồng. Offer lạ thì trả trang chủ."""
    home = _with_marker(AVIASALES + "/")
    if not isinstance(offer, dict):
        return home
    origin, destination = _iata(offer.get("origin")), _iata(offer.get("destination"))
    depart, back = _as_date(offer.get("depart")), _as_date(offer.get("return"))
    if not origin or not destination or origin == destination or not depart:
        return home
    path = f"{origin}{depart:%d%m}{destination}"
    if back and back >= depart:
        path += f"{back:%d%m}"
    return _with_marker(f"{AVIASALES}/search/{path}1")


def tinh_trang():
    """Tình trạng cho trang quản trị: bật chưa, đã gọi bao nhiêu lần trong giờ qua, có đang tạm ngừng không."""
    now = time.monotonic()
    with _lock:
        calls = sum(1 for moment in _calls if now - moment <= 3600)
        paused = max(0, int(_pause["until"] - now))
        return {"enabled": enabled(), "calls_last_hour": calls, "calls_per_hour": CALLS_PER_HOUR,
                "paused_seconds": paused, "cached_queries": len(_store), "currency_asked": _currency["ask"],
                "marker": bool(_marker())}


def _reset_for_tests():
    with _lock:
        _store.clear()
        _running.clear()
        _calls.clear()
        _pause.update(until=0.0, step=0)
        _currency["ask"] = "vnd"
        _rates.update(at=0.0, tried=0.0, data=None)
