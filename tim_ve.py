"""Tìm chuyến bay, xem nơi bán và gợi ý chặng bay cho trang công khai /ve-re/tim (app.py lo phần chia lượt).

- Tìm chuyến và xem nơi bán dùng Google Flights qua SerpApi (google_ve.ask), giá đã gồm thuế và phí bắt buộc cho
  1 người lớn. Mỗi lần tìm hay xem nơi bán tốn 1 lượt, chung số lượt với google_ve; kết quả tìm giữ SEARCH_SECONDS,
  nơi bán giữ OPTIONS_SECONDS trong bộ nhớ, dùng chung cho mọi khách, nên tìm lại không tốn thêm.
  Chỉ tìm vé một chiều; chiều về tìm riêng (vé nội địa thường mua từng chiều).
- Hết lượt trong ngày, khách tìm quá nhiều hay trông như máy: fallback() trả giá lưu sẵn (không tốn lượt): giá
  Google của ngày đó nếu là chặng chính, vé Aviasales lưu sẵn, và link mở thẳng Google Flights đúng chặng, đúng ngày.
- Nơi bán: SerpApi trả "booking_request" {url, post_data}. Đã thử thật ngày 18/11/2026: mở
  https://www.google.com/travel/clk/f?<post_data> bằng GET hay POST đều ra cùng một trang chuyển thẳng sang nơi bán
  (ví dụ vietjetair.com đã điền sẵn chặng và ngày), nên trang chỉ cần một link thường. Trang không bán vé, không giữ
  thông tin thẻ: chủ trang trả tiền trên trang của nơi bán.
- Gợi ý chặng bay không tốn lượt nào: đọc lịch giá Google của sáu chặng chính (google_ve.prices) và giá Aviasales lưu
  sẵn (san_ve.popular_from).
"""
import logging
import re
import statistics
import threading
import time
import urllib.parse
from collections import OrderedDict
from datetime import date, datetime, timedelta

import google_ve
from market import vn_number

log = logging.getLogger("site.tim_ve")

AHEAD_DAYS = 330
SEARCH_SECONDS = 3 * 3600
OPTIONS_SECONDS = 3600
CACHE_MAX = 80
FLIGHTS_MAX = 30
OPTIONS_MAX = 15
IATA = re.compile(r"[A-Z]{3}")
TOKEN = re.compile(r"[A-Za-z0-9_=-]{20,2000}")
CLICK_URL = "https://www.google.com/travel/clk/f"
POST_DATA = re.compile(r"[A-Za-z0-9_.~%=&-]{4,4000}")
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
LEVELS = {"low": ("thap", "Giá đang thấp hơn mọi khi"), "typical": ("binh-thuong", "Giá đang ở mức bình thường"),
          "high": ("cao", "Giá đang cao hơn mọi khi")}
# Mã thành phố của Aviasales mà Google Flights không nhận: đổi sang mã sân bay.
CITY_AIRPORT = {"NHA": "CXR", "SEL": "ICN", "TYO": "NRT", "OSA": "KIX", "BJS": "PEK", "JKT": "CGK", "LON": "LHR",
                "PAR": "CDG", "NYC": "JFK", "MOW": "SVO"}
SUGGEST_DAYS = 60
SUGGEST_PER_ROUTE = 3
CHEAP_PLACES = 8

_cache = OrderedDict()
_cache_lock = threading.Lock()


# --- Chữ và số ---


def money(price):
    return f"{vn_number(price, 0)} đ"


def duration_text(minutes):
    if not isinstance(minutes, int) or minutes <= 0:
        return ""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} phút"
    return f"{hours} giờ {rest} phút" if rest else f"{hours} giờ"


def day_text(day):
    return f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}"


def airport(code):
    code = (code or "").strip().upper()
    return CITY_AIRPORT.get(code, code)


def _int(value, low=0, high=10**12):
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else None


def _text(value, limit=120):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _moment(value):
    """ "2027-02-03 16:55" thành datetime, chữ lạ thì None."""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M") if isinstance(value, str) else None
    except ValueError:
        return None


BAGS = (
    (re.compile(r"^(\d+) free carry-on$", re.I), lambda m: f"{m[1]} kiện xách tay miễn phí"),
    (re.compile(r"^1st checked bag: (\d+)(?:-(\d+))?$", re.I), lambda m: "Kiện ký gửi thứ nhất: " + _span(m)),
    (re.compile(r"^2nd checked bag: (\d+)(?:-(\d+))?$", re.I), lambda m: "Kiện ký gửi thứ hai: " + _span(m)),
    (re.compile(r"^1st checked bag: free$", re.I), lambda m: "Kiện ký gửi thứ nhất miễn phí"),
    (re.compile(r"^carry-on bag for a fee$", re.I), lambda m: "Hành lý xách tay có tính phí"),
    (re.compile(r"^checked bag(?:gage)? for a fee$", re.I), lambda m: "Hành lý ký gửi có tính phí"),
)
FARE_NOTES = (
    ("non-refundable", "Không hoàn tiền"), ("refundable", "Được hoàn tiền"), ("free change", "Đổi vé miễn phí"),
    ("change fee", "Đổi vé có tính phí"), ("no changes", "Không được đổi vé"),
    ("seat selection for a fee", "Chọn chỗ có tính phí"), ("free seat selection", "Chọn chỗ miễn phí"),
)


def _span(match):
    low, high = int(match[1]), int(match[2]) if match[2] else None
    return money(low) if high is None or high == low else f"{money(low)} đến {money(high)}"


def bag_text(value):
    """Dòng hành lý tiếng Anh của Google thành tiếng Việt. Dạng chưa biết thì bỏ ("" ), không hiện tiếng Anh."""
    text = _text(value)
    for pattern, make in BAGS:
        found = pattern.match(text)
        if found:
            return make(found)
    return ""


def fare_text(value):
    text = _text(value).lower()
    for key, name in FARE_NOTES:
        if text.startswith(key):
            return name
    return ""


# --- Kiểm tra ô nhập ---


def check(origin, dest, day_value, today, resolve=None):
    """(nơi đi, nơi đến, ngày, lỗi). resolve(chữ) đổi "ha noi" thành "HAN" (san_ve_theo_doi.resolve)."""
    def code_of(text):
        text = " ".join(str(text or "").split())[:60]
        if not text:
            return ""
        found = resolve(text) if resolve else None
        found = found or (text.upper() if re.fullmatch(r"[A-Za-z]{3}", text) else "")
        return airport(found) if found and IATA.fullmatch(airport(found)) else ""

    start, end = code_of(origin), code_of(dest)
    if not start or not end:
        return start, end, None, "Chưa hiểu nơi đi hay nơi đến. Gõ mã sân bay (SGN, HAN, BKK) hoặc tên thành phố."
    if start == end:
        return start, end, None, "Nơi đi và nơi đến trùng nhau."
    try:
        day = date.fromisoformat(str(day_value or "")[:10])
    except ValueError:
        return start, end, None, "Chọn ngày bay."
    if day < today:
        return start, end, day, "Ngày bay đã qua."
    if day > today + timedelta(days=AHEAD_DAYS):
        return start, end, day, f"Google Flights chỉ có giá khoảng {AHEAD_DAYS} ngày tới."
    return start, end, day, ""


# --- Đọc câu trả lời ---


def parse_flights(data):
    """Danh sách chuyến (rẻ trước, "nên xem" của Google đánh dấu best) và nhận xét giá. data lạ thì rỗng."""
    flights = []
    for group, best in (("best_flights", True), ("other_flights", False)):
        rows = data.get(group) if isinstance(data, dict) else None
        for row in rows if isinstance(rows, list) else []:
            item = _flight(row, best)
            if item:
                flights.append(item)
    flights.sort(key=lambda item: (item["price"], item["depart_at"]))
    return flights[:FLIGHTS_MAX], insights(data.get("price_insights") if isinstance(data, dict) else None)


def _flight(row, best, need_price=True):
    """Một chuyến đã kiểm tra. need_price=False cho "selected_flights" của trang nơi bán (không có giá chung)."""
    if not isinstance(row, dict):
        return None
    price = _int(row.get("price"), 50_000, 500_000_000)
    legs = []
    for leg in row.get("flights") if isinstance(row.get("flights"), list) else []:
        if not isinstance(leg, dict):
            return None
        start, end = leg.get("departure_airport") or {}, leg.get("arrival_airport") or {}
        if not isinstance(start, dict) or not isinstance(end, dict):
            return None
        leave, land = _moment(start.get("time")), _moment(end.get("time"))
        if not leave or not land:
            return None
        legs.append({"airline": _text(leg.get("airline"), 60), "number": _text(leg.get("flight_number"), 12),
                     "from": _text(start.get("id"), 3), "from_name": _text(start.get("name"), 80),
                     "to": _text(end.get("id"), 3), "to_name": _text(end.get("name"), 80),
                     "leave": leave, "land": land, "duration": duration_text(_int(leg.get("duration"))),
                     "plane": _text(leg.get("airplane"), 40)})
    if (price is None and need_price) or not legs:
        return None
    stops = []
    for stop in row.get("layovers") if isinstance(row.get("layovers"), list) else []:
        if isinstance(stop, dict):
            stops.append({"place": _text(stop.get("name"), 80) or _text(stop.get("id"), 3),
                          "duration": duration_text(_int(stop.get("duration"))), "overnight": bool(stop.get("overnight"))})
    token = row.get("booking_token")
    first, last = legs[0], legs[-1]
    later = (last["land"].date() - first["leave"].date()).days
    return {
        "price": price or 0, "price_text": money(price) if price else "", "best": best, "legs": legs, "stops": stops,
        "stops_text": "Bay thẳng" if len(legs) == 1 else f"{len(legs) - 1} điểm dừng",
        "direct": len(legs) == 1, "depart_at": first["leave"], "leave": f"{first['leave']:%H:%M}",
        "land": f"{last['land']:%H:%M}", "later": f"+{later} ngày" if later > 0 else "",
        "total": duration_text(_int(row.get("total_duration"))),
        "airlines": ", ".join(dict.fromkeys(leg["airline"] for leg in legs if leg["airline"])),
        "numbers": ", ".join(leg["number"] for leg in legs if leg["number"]),
        "token": token if isinstance(token, str) and TOKEN.fullmatch(token) else "",
    }


def insights(raw):
    """Nhận xét giá của Google: mức, khoảng thường gặp, lịch sử giá (ngày, giá) cho biểu đồ."""
    if not isinstance(raw, dict):
        return None
    level = LEVELS.get(raw.get("price_level"))
    typical = raw.get("typical_price_range")
    typical = typical if isinstance(typical, list) and len(typical) == 2 and all(_int(x, 1) for x in typical) else None
    history = []
    for pair in raw.get("price_history") if isinstance(raw.get("price_history"), list) else []:
        if isinstance(pair, list) and len(pair) == 2 and _int(pair[0], 1) and _int(pair[1], 1):
            history.append((datetime.fromtimestamp(pair[0], google_ve.TIMEZONE).date(), pair[1]))
    lowest = _int(raw.get("lowest_price"), 1)
    if not (level or typical or lowest or history):
        return None
    return {"level": level[0] if level else "", "level_text": level[1] if level else "",
            "typical": f"{money(typical[0])} đến {money(typical[1])}" if typical else "",
            "lowest": money(lowest) if lowest else "", "history": history}


def _link(request):
    """Link sang nơi bán từ booking_request {url, post_data}. Chỉ nhận đúng trang chuyển của Google."""
    if not isinstance(request, dict) or request.get("url") != CLICK_URL:
        return ""
    data = request.get("post_data")
    return f"{CLICK_URL}?{data}" if isinstance(data, str) and POST_DATA.fullmatch(data) else ""


def parse_options(data):
    """Nơi bán của một chuyến (rẻ trước, cùng giá thì hãng bán trực tiếp trước), kèm hành lý chung."""
    options = []
    for row in data.get("booking_options") if isinstance(data, dict) and isinstance(data.get("booking_options"), list) else []:
        part = row.get("together") if isinstance(row, dict) else None
        if not isinstance(part, dict):
            continue  # Vé tách hai chiều (departing/returning) chỉ có ở khứ hồi, trang không tìm khứ hồi.
        price = _int(part.get("price"), 50_000, 500_000_000)
        seller = _text(part.get("book_with"), 60)
        if price is None or not seller:
            continue
        bags = [text for text in (bag_text(item) for item in part.get("baggage_prices") or [] if isinstance(item, str)) if text]
        notes = [text for text in (fare_text(item) for item in part.get("extensions") or [] if isinstance(item, str)) if text]
        phone = _text(part.get("booking_phone"), 30)
        options.append({"seller": seller, "airline": part.get("airline") is True, "price": price,
                        "price_text": money(price), "title": _text(part.get("option_title"), 60), "bags": bags,
                        "notes": list(dict.fromkeys(notes)), "link": _link(part.get("booking_request")),
                        "phone": phone if re.fullmatch(r"[0-9 +().-]{6,30}", phone or "") else ""})
    options.sort(key=lambda item: (item["price"], not item["airline"], item["seller"]))
    return options[:OPTIONS_MAX]


# --- Hỏi SerpApi (có giữ 1 giờ) ---


def peek(key, ttl):
    """Kết quả đang giữ cho khoá này (chưa quá ttl giây), hay None. Không gọi mạng."""
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            _cache.move_to_end(key)
            return hit[1]
    return None


def search_key(origin, dest, day):
    return ("tim", origin, dest, day.isoformat())


def options_key(token):
    return ("ban", token)


def _cached(key, make, ttl):
    hit = peek(key, ttl)
    if hit is not None:
        return hit, True
    now = time.monotonic()
    value = make()
    if value.get("error") == "":
        with _cache_lock:
            _cache[key] = (now, value)
            _cache.move_to_end(key)
            while len(_cache) > CACHE_MAX:
                _cache.popitem(last=False)
    return value, False


def forget():
    with _cache_lock:
        _cache.clear()


def _query(origin, dest, day, **extra):
    return {"engine": "google_flights", "departure_id": origin, "arrival_id": dest, "type": "2",
            "outbound_date": day.isoformat(), "currency": "VND", "hl": "vi", "gl": "vn", **extra}


def _run(params, read, public):
    """Gọi SerpApi một lượt; trả {"error": "", ...} hay {"error": "câu báo lỗi", "out": True khi hết lượt}."""
    if not google_ve.enabled():
        return {"error": "Mục tìm trực tiếp trên Google Flights đang tạm tắt.", "out": True}
    if (google_ve.public_left() if public else google_ve.admin_left()) <= 0:
        return {"error": "Đã hết lượt tìm trực tiếp trên Google Flights.", "out": True}
    try:
        data = google_ve.ask(params, public=public)
    except Exception as error:
        log.warning("SerpApi chưa trả lời: %s", type(error).__name__)
        return {"error": "Google Flights chưa trả lời. Thử lại sau ít phút."}
    if isinstance(data, dict) and isinstance(data.get("error"), str) and "hasn't returned any results" not in data["error"]:
        log.warning("SerpApi báo lỗi khi tìm chuyến")
        return {"error": "Google Flights không tìm được chuyến này. Kiểm tra lại mã sân bay và ngày."}
    return {"error": "", **read(data if isinstance(data, dict) else {}), "at": time.time()}


def search(origin, dest, day, public=False):
    """Các chuyến một chiều của một ngày. Trả (kết quả, có phải lấy từ bộ nhớ không)."""
    def read(data):
        flights, found = parse_flights(data)
        return {"flights": flights, "insights": found}
    return _cached(search_key(origin, dest, day), lambda: _run(_query(origin, dest, day), read, public), SEARCH_SECONDS)


def options(origin, dest, day, token, public=False):
    """Nơi bán của một chuyến (booking_token lấy từ kết quả tìm)."""
    def read(data):
        flights = data.get("selected_flights")
        chosen = _flight(flights[0], False, need_price=False) if isinstance(flights, list) and flights else None
        bags = data.get("baggage_prices", {}).get("together") if isinstance(data.get("baggage_prices"), dict) else None
        return {"options": parse_options(data), "flight": chosen, "insights": insights(data.get("price_insights")),
                "bags": [text for text in (bag_text(item) for item in bags or [] if isinstance(item, str)) if text]}
    return _cached(options_key(token), lambda: _run(_query(origin, dest, day, booking_token=token), read, public),
                   OPTIONS_SECONDS)


def fallback(origin, dest, day, today, now, san_ve=None, san_bay=None, google=google_ve):
    """Giá lưu sẵn cho một chặng, một ngày, không tốn lượt: link Google Flights, giá Google của ngày đó (chặng chính),
    và tối đa 5 vé Aviasales lưu sẵn đúng ngày (ve_re.card, link đặt vé của Aviasales)."""
    import ve_re

    view = {"google_link": google.link(origin, dest, day), "google_price": "", "google_at": "", "offers": []}
    try:
        found = google.prices(origin, dest) if google.has(origin, dest) else None
    except Exception:
        found = None
    if found and day in found["days"]:
        view["google_price"] = money(found["days"][day])
        view["google_at"] = found["at"].astimezone(google_ve.TIMEZONE).strftime("%H:%M %d/%m") if found["at"] else ""
    if san_ve is not None:
        try:
            rows = san_ve.cheapest(origin, dest, day.isoformat(), day.isoformat(), limit=20)
        except Exception:
            rows = []
        offers = [offer for offer in (ve_re.clean(raw, today) for raw in rows if isinstance(rows, (list, tuple)))
                  if offer and offer["depart"] == day]
        offers.sort(key=lambda offer: offer["price"])
        domestic = ve_re.viet_nam(san_bay) if san_bay else set()
        view["offers"] = [ve_re.card(offer, san_ve, san_bay, now, dest in domestic) for offer in offers[:5]]
    return view


def search_href(origin, dest, day):
    return "?" + urllib.parse.urlencode({"tu": origin, "den": dest, "ngay": day.isoformat()})


def options_href(origin, dest, day, token):
    return "?" + urllib.parse.urlencode({"tu": origin, "den": dest, "ngay": day.isoformat(), "chuyen": token})


# --- Gợi ý chặng bay (không tốn lượt) ---


def deals(origin, today, google=google_ve, city=lambda code: code):
    """Với mỗi chặng chính từ nơi đi: vài ngày bay rẻ nhất trong SUGGEST_DAYS ngày tới, so với giá giữa của chặng."""
    routes = []
    for dest in google.routes_from(origin):
        try:
            found = google.prices(origin, dest)
        except Exception:
            found = None
        if not found or len(found["days"]) < 5:
            continue
        middle = statistics.median(found["days"].values())
        ahead = {day: price for day, price in found["days"].items() if today <= day <= today + timedelta(days=SUGGEST_DAYS)}
        picks = sorted(ahead, key=lambda day: (ahead[day], day))[:SUGGEST_PER_ROUTE]
        days = [{"day": day_text(day), "iso": day.isoformat(), "price": money(ahead[day]),
                 "below": round((middle - ahead[day]) * 100 / middle) if middle else 0,
                 "href": search_href(origin, dest, day)} for day in picks]
        if days:
            routes.append({"dest": dest, "city": city(dest), "middle": money(round(middle)), "days": days})
    return routes


def cheap_places(origin, today, san_ve=None, city=lambda code: code, viet_nam=frozenset()):
    """Nơi bay rẻ từ nơi đi theo giá Aviasales lưu sẵn (tháng này và tháng sau), mỗi nơi một vé rẻ nhất."""
    if san_ve is None:
        return []
    best = {}
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    for month in (today.strftime("%Y-%m"), next_month.strftime("%Y-%m")):
        try:
            rows = san_ve.popular_from(origin, month=month, limit=60)
        except Exception:
            rows = []
        for row in rows if isinstance(rows, (list, tuple)) else []:
            if not isinstance(row, dict) or row.get("origin", origin) != origin:
                continue
            dest, price = row.get("destination"), _int(row.get("price"), 50_000, 500_000_000)
            try:
                day = date.fromisoformat(str(row.get("depart"))[:10])
            except ValueError:
                continue
            if not isinstance(dest, str) or not IATA.fullmatch(dest) or dest == origin or price is None or day < today:
                continue
            if dest not in best or price < best[dest][0]:
                best[dest] = (price, day)
    places = sorted(best.items(), key=lambda item: (item[1][0], item[0]))
    picked = []
    for wanted in (True, False):  # Trong nước trước, rồi nước ngoài, mỗi bên tối đa nửa danh sách.
        group = [item for item in places if (item[0] in viet_nam) == wanted][:CHEAP_PLACES // 2]
        picked += [{"dest": dest, "code": airport(dest), "city": city(dest), "domestic": wanted, "price": money(price),
                    "day": day_text(day), "iso": day.isoformat(), "href": search_href(origin, airport(dest), day)}
                   for dest, (price, day) in group]
    return picked
