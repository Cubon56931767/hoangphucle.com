"""Vé máy bay rẻ (/ve-re): giá vé rẻ nhất bay từ Hà Nội, TP.HCM, Đà Nẵng, viết sẵn thành chữ cho trang và cho curl.

Giá do san_ve.py lấy từ Travelpayouts (dữ liệu của Aviasales) và giữ trong bộ nhớ đệm, nên trang không phải chờ mạng.
Sáu chặng chính giữa Hà Nội, TP.HCM và Đà Nẵng dùng thêm giá Google Flights (google_ve.py, qua SerpApi): giá trọn gói,
đã gồm thuế và phí bắt buộc. Có giá Google thì thẻ vé và lịch giá của chặng đó dùng giá Google thay cho Aviasales.
File này chỉ đọc kết quả rồi lọc, sắp xếp, chia màu: không gọi mạng, không ghi gì xuống đĩa.

san_ve và san_bay được import lúc cần (engine()). Thiếu file, chủ trang chưa bật, hay máy chủ chưa gom xong giá
thì trang hiện "Mục này đang được chuẩn bị" và chưa có trong sơ đồ trang (available()).
Trang chỉ dùng popular_from() và cheapest(), là giá chung ai cũng xem được. Các chặng chủ trang theo dõi riêng
(trang quản trị, Telegram) không bao giờ đi qua file này.
"""
import importlib
import math
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import ban_chu
import google_ve
from gio import TIMEZONE
from market import vn_number
from search import fold
from terminal_card import SITE_URL, plain, wrap

# Nơi đi có tab riêng. Thứ tự là thứ tự tab trên trang.
CITIES = (("HAN", "Hà Nội"), ("SGN", "TP.HCM"), ("DAD", "Đà Nẵng"))
CITY_NAMES = dict(CITIES)
DEFAULT_CITY = "SGN"
MONTHS_SHOWN = 4  # Tháng này và ba tháng sau (để chọn được tháng Tết).
POPULAR_LIMIT = 100
DOMESTIC_MAX = 30
INTERNATIONAL_MAX = 15
CALENDAR_LIMIT = 400
TOP_DAYS = 5
OFFERS_MAX = 500
PRICE_MAX = 500_000_000
TEXT_MAX = 60
LINK_MAX = 2000
# Giá thấy quá chừng này giờ thì ghi thêm "giá cũ".
STALE_HOURS = 72
CODE = re.compile(r"[A-Z]{3}")
AIRLINE = re.compile(r"[A-Z0-9]{2,3}")
FLIGHT = re.compile(r"[A-Z0-9]{1,8}")
SORTS = {"gia": "Rẻ nhất", "ngay": "Bay sớm nhất", "ten": "Theo tên"}
DEFAULT_SORT = "gia"
# Bốn mức giá trên lịch, từ rẻ tới đắt (lớp CSS ve-muc-1 tới ve-muc-4).
LEVELS = ("Rẻ", "Khá rẻ", "Khá đắt", "Đắt")
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
WEEKDAYS_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
# Mùng 1 Tết Đinh Mùi. Phần "Vé Tết" so giá trước Tết (TET_BEFORE ngày) và sau Tết (TET_AFTER ngày), rồi tự ẩn.
TET = date(2027, 2, 6)
TET_NAME = "Tết Đinh Mùi"
TET_BEFORE = 12
TET_AFTER = 15
GOOGLE = "Google Flights"
# Chỉ dùng khi san_bay.py chưa có danh sách sân bay Việt Nam.
VIET_NAM = ("HAN", "SGN", "DAD", "CXR", "PQC", "HPH", "VCA", "VII", "HUI", "DLI", "UIH", "BMV", "VDO", "THD", "VDH",
            "TBB", "PXU", "VKG", "CAH", "VCL", "VCS", "DIN")
# Tên nước cho các điểm đến quốc tế hay gặp, khi san_bay.py không có hàm quoc_gia().
COUNTRIES = {
    "BKK": "Thái Lan", "DMK": "Thái Lan", "HKT": "Thái Lan", "CNX": "Thái Lan", "USM": "Thái Lan",
    "SIN": "Singapore", "KUL": "Malaysia", "PEN": "Malaysia", "BKI": "Malaysia", "LGK": "Malaysia",
    "ICN": "Hàn Quốc", "SEL": "Hàn Quốc", "PUS": "Hàn Quốc", "CJU": "Hàn Quốc",
    "TYO": "Nhật Bản", "NRT": "Nhật Bản", "HND": "Nhật Bản", "OSA": "Nhật Bản", "KIX": "Nhật Bản",
    "NGO": "Nhật Bản", "FUK": "Nhật Bản",
    "TPE": "Đài Loan", "KHH": "Đài Loan", "RMQ": "Đài Loan", "HKG": "Hồng Kông", "MFM": "Ma Cao",
    "BJS": "Trung Quốc", "PEK": "Trung Quốc", "PKX": "Trung Quốc", "SHA": "Trung Quốc", "PVG": "Trung Quốc",
    "CAN": "Trung Quốc", "SZX": "Trung Quốc", "CTU": "Trung Quốc", "KMG": "Trung Quốc", "NNG": "Trung Quốc",
    "JKT": "Indonesia", "CGK": "Indonesia", "DPS": "Indonesia", "MNL": "Philippines", "CEB": "Philippines",
    "PNH": "Campuchia", "REP": "Campuchia", "SAI": "Campuchia", "VTE": "Lào", "LPQ": "Lào", "RGN": "Myanmar",
    "DEL": "Ấn Độ", "BOM": "Ấn Độ", "SYD": "Úc", "MEL": "Úc", "DXB": "UAE", "DOH": "Qatar",
    "PAR": "Pháp", "CDG": "Pháp", "FRA": "Đức", "LON": "Anh", "LHR": "Anh",
    "SFO": "Mỹ", "LAX": "Mỹ", "NYC": "Mỹ",
}


# --- Bộ máy giá (san_ve, san_bay) ---


def engine():
    """(san_ve, san_bay), hoặc (None, None) khi chưa có hai file đó. Import lúc cần để trang chạy được khi thiếu."""
    try:
        return importlib.import_module("san_ve"), importlib.import_module("san_bay")
    except Exception:
        return None, None


def _enabled(san_ve):
    try:
        return bool(san_ve.enabled())
    except Exception:
        return False


def available():
    """Trang có trong menu, sơ đồ trang và /trang chưa: chỉ khi bộ máy giá đã có và chủ trang đã bật."""
    san_ve, san_bay = engine()
    return bool(san_ve and san_bay) and _enabled(san_ve)


def _call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception:
        return None


def _offers(function, *args, **kwargs):
    """Kết quả của popular_from() hay cheapest(). Lỗi hay kiểu lạ thì coi như chưa có giá."""
    found = _call(function, *args, **kwargs)
    return list(found)[:OFFERS_MAX] if isinstance(found, (list, tuple)) else []


def _text(value, limit=TEXT_MAX):
    return plain(value)[:limit] if isinstance(value, str) else ""


def city(san_bay, code):
    """"Phú Quốc" cho PQC. san_bay không biết thì để mã."""
    name = _text(_call(san_bay.thanh_pho, code)) if san_bay else ""
    return name or code


def label(san_bay, code):
    """"Phú Quốc (PQC)"."""
    name = _text(_call(san_bay.ten, code)) if san_bay else ""
    return name or f"{city(san_bay, code)} ({code})"


def country(san_bay, code, domestic=False):
    if domestic:
        return ""
    finder = getattr(san_bay, "quoc_gia", None)
    name = _text(_call(finder, code)) if callable(finder) else ""
    return name or COUNTRIES.get(code, "")


def airline_name(san_bay, offer):
    name = offer["airline_name"]
    if not name and offer["airline"] and san_bay:
        name = _text(_call(san_bay.hang_bay, offer["airline"]))
    return name if name and name != offer["airline"] else ""


def viet_nam(san_bay):
    codes = getattr(san_bay, "VIET_NAM", None)
    codes = [code for code in codes if isinstance(code, str)] if isinstance(codes, (list, tuple, set, frozenset)) else []
    return set(codes or VIET_NAM)


def booking(san_ve, raw):
    """Link đặt vé, chỉ nhận https. Không có thì chuỗi rỗng, thẻ vé vẫn hiện nhưng không có nút."""
    link = _call(san_ve.booking_link, raw) if san_ve else None
    if not isinstance(link, str) or not link.startswith("https://") or len(link) > LINK_MAX:
        return ""
    if any(char.isspace() or ord(char) < 32 for char in link):
        return ""
    return link


def has_marker(link):
    """Link có mã giới thiệu của chủ trang (Travelpayouts gắn marker=...) thì trang ghi rõ có thể nhận hoa hồng."""
    return isinstance(link, str) and "marker=" in link


# --- Chọn nơi đi, tháng, nơi đến từ địa chỉ trang ---


def month_options(today):
    """Tháng này và hai tháng sau: [{value: "2026-12", label: "Tháng 12", long: "tháng 12/2026"}]."""
    options = []
    for step in range(MONTHS_SHOWN):
        year, month = today.year + (today.month - 1 + step) // 12, (today.month - 1 + step) % 12 + 1
        options.append({"value": f"{year:04d}-{month:02d}",
                        "label": f"Tháng {month}" if year == today.year else f"Tháng {month}/{year}",
                        "long": f"tháng {month}/{year}"})
    return options


def month_days(value):
    """Ngày đầu và ngày cuối của tháng "2026-12"."""
    year, month = int(value[:4]), int(value[5:7])
    first = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return first, following - timedelta(days=1)


def _arg(args, key, size):
    value = args.get(key, "") if args is not None else ""
    return value.strip()[:size] if isinstance(value, str) else ""


def choose(args, today):
    """Đọc ?tu=, ?thang=, ?den=, ?xep=. Giá trị lạ thì về mặc định, không bao giờ báo lỗi."""
    months = month_options(today)
    origin = _arg(args, "tu", 8).upper()
    origin = origin if origin in CITY_NAMES else DEFAULT_CITY
    month = _arg(args, "thang", 8)
    month = month if month in {option["value"] for option in months} else months[0]["value"]
    asked = _arg(args, "den", 8).upper()
    dest = asked if CODE.fullmatch(asked) and asked != origin else ""
    sort = _arg(args, "xep", 8)
    sort = sort if sort in SORTS else DEFAULT_SORT
    return {"origin": origin, "month": month, "dest": dest, "asked": bool(asked), "sort": sort, "months": months}


def href(anchor="", **params):
    """"?tu=SGN&thang=2026-12#lich-gia". Bỏ tham số rỗng và kiểu sắp xếp mặc định cho link gọn."""
    kept = {key: value for key, value in params.items() if value and not (key == "xep" and value == DEFAULT_SORT)}
    return "?" + urlencode(kept) + (f"#{anchor}" if anchor else "")


# --- Viết số và giờ ---


def money(price):
    """1.250.000 đ"""
    return f"{vn_number(price, 0)} đ"


def short_price(price):
    """Chữ ngắn cho ô lịch hẹp: 890k, 1,25tr, 2tr."""
    thousands = round(price / 1000)
    if thousands < 1000:
        return f"{thousands}k"
    return vn_number(price / 1_000_000, 2).rstrip("0").rstrip(",") + "tr"


def parse_found(value):
    """Giờ thấy giá (ISO, giờ UTC) thành datetime có múi giờ. Chữ lạ thì None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def relative(moment, now):
    """"vừa xong", "5 phút trước", "3 giờ trước", "2 ngày trước"; quá 30 ngày thì ghi ngày."""
    seconds = (now - moment).total_seconds()
    if seconds < 60:
        return "vừa xong"
    if seconds < 3600:
        return f"{int(seconds // 60)} phút trước"
    if seconds < 86400:
        return f"{int(seconds // 3600)} giờ trước"
    if seconds < 30 * 86400:
        return f"{int(seconds // 86400)} ngày trước"
    return moment.astimezone(TIMEZONE).strftime("%d/%m/%Y")


def stops_text(transfers):
    if transfers is None:
        return ""
    return "Bay thẳng" if transfers == 0 else f"{transfers} điểm dừng"


def duration_text(minutes):
    if not minutes:
        return ""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} phút"
    return f"{hours} giờ {rest} phút" if rest else f"{hours} giờ"


# --- Đọc một chuyến bay (Offer) ---


def _day(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _count(value, high):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= high else None


def clean(raw, today):
    """Một Offer của san_ve đã kiểm tra: mã sân bay, giá (đồng, dương), ngày bay chưa qua. Thiếu thứ cần thì None."""
    if not isinstance(raw, dict):
        return None
    origin = raw.get("origin").upper() if isinstance(raw.get("origin"), str) else ""
    destination = raw.get("destination").upper() if isinstance(raw.get("destination"), str) else ""
    if not CODE.fullmatch(origin) or not CODE.fullmatch(destination) or origin == destination:
        return None
    price = raw.get("price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price):
        return None
    if not 0 < price < PRICE_MAX:
        return None
    currency = raw.get("currency") or "vnd"
    if not isinstance(currency, str) or currency.lower() != "vnd":
        return None
    depart = _day(raw.get("depart"))
    if not depart or depart < today:
        return None
    back = _day(raw.get("return"))
    airline = raw.get("airline").upper() if isinstance(raw.get("airline"), str) else ""
    number = str(raw.get("flight_number") or "").upper()
    return {
        "origin": origin, "destination": destination, "price": int(round(price)), "depart": depart,
        "return": back if back and back >= depart else None,
        "airline": airline if AIRLINE.fullmatch(airline) else "",
        "airline_name": _text(raw.get("airline_name")),
        "flight_number": number if FLIGHT.fullmatch(number) else "",
        "transfers": _count(raw.get("transfers"), 6), "duration_min": _count(raw.get("duration_min"), 6000),
        "found_at": parse_found(raw.get("found_at")), "raw": raw,
    }


def card(offer, san_ve, san_bay, now, domestic):
    """Mọi chữ của một thẻ vé."""
    code, depart, back, seen = offer["destination"], offer["depart"], offer["return"], offer["found_at"]
    flight = offer["flight_number"]
    if flight and offer["airline"] and not flight.startswith(offer["airline"]):
        flight = offer["airline"] + flight
    place, nation = city(san_bay, code), country(san_bay, code, domestic)
    return {
        "code": code, "city": place, "label": label(san_bay, code),
        # Singapore, Hồng Kông: tên nước trùng tên thành phố thì không ghi lại lần nữa.
        "country": "" if fold(nation) == fold(place) else nation, "domestic": domestic,
        "price": offer["price"], "price_text": money(offer["price"]), "price_short": short_price(offer["price"]),
        "depart": depart, "depart_iso": depart.isoformat(),
        "depart_text": f"{WEEKDAYS_SHORT[depart.weekday()]} {depart:%d/%m}",
        "depart_long": f"{WEEKDAYS[depart.weekday()]}, {depart:%d/%m/%Y}",
        "return_text": f"Khứ hồi, về {back:%d/%m}" if back else "Một chiều",
        "airline": offer["airline"], "airline_name": airline_name(san_bay, offer), "flight": flight,
        "transfers": offer["transfers"], "direct": offer["transfers"] == 0, "stops": stops_text(offer["transfers"]),
        "duration": duration_text(offer["duration_min"]),
        "seen": relative(seen, now) if seen else "", "seen_iso": seen.isoformat() if seen else "",
        "seen_full": seen.astimezone(TIMEZONE).strftime("%H:%M %d/%m/%Y") if seen else "",
        "stale": bool(seen and now - seen > timedelta(hours=STALE_HOURS)),
        "link": booking(san_ve, offer["raw"]), "google": False,
    }


def cheapest_by_destination(offers):
    """Mỗi nơi đến một chuyến rẻ nhất (cùng giá thì bay sớm hơn), rẻ trước."""
    best = {}
    for offer in offers:
        current = best.get(offer["destination"])
        if current is None or (offer["price"], offer["depart"]) < (current["price"], current["depart"]):
            best[offer["destination"]] = offer
    return sorted(best.values(), key=lambda offer: (offer["price"], offer["depart"], offer["destination"]))


def sort_cards(cards, key):
    if key == "ngay":
        return sorted(cards, key=lambda item: (item["depart"], item["price"], item["code"]))
    if key == "ten":
        return sorted(cards, key=lambda item: (fold(item["city"]), item["price"]))
    return sorted(cards, key=lambda item: (item["price"], item["depart"], item["code"]))


# --- Giá Google Flights (sáu chặng chính) ---


def google_offers(found, origin, dest, today):
    """Giá từng ngày của google_ve.prices() thành các chuyến cùng dạng clean(), đánh dấu "google"."""
    offers = []
    for day, price in sorted(found["days"].items()):
        if day < today or not 0 < price < PRICE_MAX:
            continue
        offers.append({"origin": origin, "destination": dest, "price": int(price), "depart": day, "return": None,
                       "airline": "", "airline_name": "", "flight_number": "", "transfers": None,
                       "duration_min": None, "found_at": found["at"], "raw": {}, "google": True})
    return offers


def google_card(google, offer, san_bay, now):
    """Thẻ vé cho giá Google: link sang đúng chặng, đúng ngày trên Google Flights."""
    item = card(offer, None, san_bay, now, True)
    item.update(google=True, link=google.link(offer["origin"], offer["destination"], offer["depart"]))
    return item


def tet(google, origin, today, san_bay):
    """Phần "Vé Tết": với mỗi chặng chính từ nơi đi, ngày rẻ nhất và ngày đắt nhất trước Tết, sau Tết. None khi đã qua
    Tết hay chưa có giá Google."""
    if google is None or today > TET + timedelta(days=TET_AFTER):
        return None
    windows = (("Trước Tết", max(today, TET - timedelta(days=TET_BEFORE)), TET - timedelta(days=1)),
               ("Sau Tết", max(today, TET + timedelta(days=1)), TET + timedelta(days=TET_AFTER)))
    routes, updated = [], None
    for dest in _call(google.routes_from, origin) or []:
        found = _call(google.prices, origin, dest)
        if not found:
            continue
        updated = max(updated, found["at"]) if updated else found["at"]
        rows = []
        for name, start, end in windows:
            days = {day: price for day, price in found["days"].items() if start <= day <= end}
            if start > end or not days:
                continue
            low = min(days, key=lambda day: (days[day], day))
            high = max(days, key=lambda day: (days[day], -day.toordinal()))
            rows.append({"name": name, "span": f"{start:%d/%m} đến {end:%d/%m}", "count": len(days),
                         "low": money(days[low]), "low_day": f"{WEEKDAYS[low.weekday()]} {low:%d/%m}",
                         "low_iso": low.isoformat(), "high": money(days[high]),
                         "high_day": f"{WEEKDAYS[high.weekday()]} {high:%d/%m}", "high_iso": high.isoformat(),
                         "link": google.link(origin, dest, low)})
        if rows:
            routes.append({"dest": dest, "city": city(san_bay, dest), "rows": rows,
                           "calendar_href": href("lich-gia", tu=origin, thang=f"{TET:%Y-%m}", den=dest)})
    if not routes:
        return None
    return {"name": TET_NAME, "date": f"{WEEKDAYS[TET.weekday()]}, {TET:%d/%m/%Y}", "routes": routes,
            "updated": updated.astimezone(TIMEZONE).strftime("%H:%M %d/%m") if updated else ""}


# --- Lịch giá theo ngày ---


def levels(prices):
    """Chia giá thành 4 mức theo thứ hạng (0 rẻ nhất, 3 đắt nhất), để một ngày giá cao bất thường không làm
    mọi ngày khác cùng một màu. Trả về {giá: mức}."""
    distinct = sorted(set(prices))
    count = len(distinct)
    return {price: min(len(LEVELS) - 1, index * len(LEVELS) // count) for index, price in enumerate(distinct)}


def calendar(offers, month, today, make_card):
    """Ô lịch tháng (thứ Hai đầu hàng), mỗi ngày giá rẻ nhất đã thấy, tô theo mức, ngày rẻ nhất có viền riêng."""
    first, last = month_days(month)
    by_day = {}
    for offer in offers:
        day = offer["depart"]
        if first <= day <= last and (day not in by_day or offer["price"] < by_day[day]["price"]):
            by_day[day] = offer
    cards = {day: make_card(offer) for day, offer in by_day.items()}
    level_of = levels(offer["price"] for offer in by_day.values())
    lowest = min(level_of) if level_of else None
    weeks, week = [], []
    day = first - timedelta(days=first.weekday())
    end = last + timedelta(days=6 - last.weekday())
    while day <= end:
        item = cards.get(day)
        cell = {"iso": day.isoformat(), "number": day.day, "in_month": first <= day <= last,
                "past": day < today, "today": day == today, "level": 0, "best": False, "price_short": "",
                "price_text": "", "link": "", "label": ""}
        when = f"{WEEKDAYS[day.weekday()]} {day:%d/%m}"
        if item:
            best = item["price"] == lowest
            cell.update(level=level_of[item["price"]] + 1, best=best, price_short=item["price_short"],
                        price_text=item["price_text"], link=item["link"],
                        label=f"{when}: {item['price_text']}" + (", rẻ nhất tháng" if best else ""))
        elif cell["in_month"]:
            cell["label"] = f"{when}: " + ("đã qua" if cell["past"] else "chưa có giá")
        week.append(cell)
        if len(week) == 7:
            weeks.append(week)
            week = []
        day += timedelta(days=1)
    legend = []
    for index, name in enumerate(LEVELS):
        prices = sorted(price for price, level in level_of.items() if level == index)
        if prices:
            span = money(prices[0]) if len(prices) == 1 else f"{money(prices[0])} đến {money(prices[-1])}"
            legend.append({"level": index + 1, "name": name, "span": span})
    top = sorted(cards.values(), key=lambda item: (item["price"], item["depart"]))[:TOP_DAYS]
    return {"weeks": weeks, "legend": legend, "top": top, "count": len(cards),
            "lowest": money(lowest) if lowest else "", "weekdays": WEEKDAYS_SHORT}


# --- Cả trang ---


def page(args, today, now, modules=None, google=None):
    """Mọi thứ trang /ve-re cần. modules=(san_ve, san_bay) và google (thay google_ve) để kiểm thử; bỏ trống thì
    dùng module thật."""
    choice = choose(args, today)
    origin, month, sort = choice["origin"], choice["month"], choice["sort"]
    chosen = next(option for option in choice["months"] if option["value"] == month)
    explicit = choice["dest"]
    view = {
        "enabled": False, "ready": False, "origin": origin, "city": CITY_NAMES[origin], "month": chosen,
        "sort": sort, "domestic": [], "international": [], "calendar": None, "dest": "", "dest_city": "",
        "dest_label": "", "dest_auto": False, "dest_missing": choice["asked"] and not explicit,
        "destinations": [], "affiliate": False, "international_max": INTERNATIONAL_MAX, "calendar_google": False,
        "calendar_updated": "", "tet": None,
        "cities": [{"code": code, "name": name, "current": code == origin,
                    "href": href(tu=code, thang=month, xep=sort)} for code, name in CITIES],
        "months": [{**option, "current": option["value"] == month,
                    "href": href(tu=origin, thang=option["value"], den=explicit, xep=sort)}
                   for option in choice["months"]],
        "sorts": [{"key": key, "name": name, "current": key == sort,
                   "href": href("noi-dia", tu=origin, thang=month, den=explicit, xep=key)} for key, name in SORTS.items()],
    }
    san_ve, san_bay = modules if modules is not None else engine()
    if not (san_ve and san_bay and _enabled(san_ve)):
        return view
    view["enabled"] = True
    google = google if google is not None else google_ve
    domestic_codes = viet_nam(san_bay)
    offers = [offer for offer in (clean(raw, today) for raw in
                                  _offers(san_ve.popular_from, origin, month=month, limit=POPULAR_LIMIT))
              if offer and offer["origin"] == origin]
    first, last = month_days(month)
    google_days = {}
    for code in _call(google.routes_from, origin) or []:
        found = _call(google.prices, origin, code)
        if found:
            google_days[code] = google_offers(found, origin, code, today)
    for code, days in google_days.items():
        # Chặng có giá Google: thẻ vé lấy ngày rẻ nhất trong tháng của Google, bỏ giá Aviasales của chặng đó.
        inside = [offer for offer in days if first <= offer["depart"] <= last]
        if inside:
            offers = [offer for offer in offers if offer["destination"] != code]
            offers.append(min(inside, key=lambda offer: (offer["price"], offer["depart"])))
    best = cheapest_by_destination(offers)
    inland = [offer for offer in best if offer["destination"] in domestic_codes][:DOMESTIC_MAX]
    abroad = [offer for offer in best if offer["destination"] not in domestic_codes][:INTERNATIONAL_MAX]

    def make(offer):
        if offer.get("google"):
            item = google_card(google, offer, san_bay, now)
        else:
            item = card(offer, san_ve, san_bay, now, offer["destination"] in domestic_codes)
        item["calendar_href"] = href("lich-gia", tu=origin, thang=month, den=item["code"], xep=sort)
        return item

    view["domestic"] = sort_cards([make(offer) for offer in inland], sort)
    view["international"] = sort_cards([make(offer) for offer in abroad], sort)
    listed = view["domestic"] + view["international"]
    view["destinations"] = [{"code": item["code"], "label": item["label"]}
                            for item in sorted(listed, key=lambda item: (not item["domestic"], fold(item["city"])))]
    known = {item["code"] for item in listed}
    dest = explicit
    if dest and dest not in known and dest not in domestic_codes:
        view["dest_missing"], dest = True, ""
    if not dest and (inland or abroad):
        dest, view["dest_auto"] = (inland or abroad)[0]["destination"], True
    links = [item["link"] for item in listed]
    if dest:
        start = max(first, today)
        found = [offer for offer in google_days.get(dest, []) if first <= offer["depart"] <= last]
        if found:
            view["calendar_google"] = True
            stamp = found[0]["found_at"]
            view["calendar_updated"] = stamp.astimezone(TIMEZONE).strftime("%H:%M %d/%m") if stamp else ""
        else:
            found = [offer for offer in (clean(raw, today) for raw in _offers(
                san_ve.cheapest, origin, dest, start.isoformat(), last.isoformat(), limit=CALENDAR_LIMIT))
                if offer and offer["origin"] == origin and offer["destination"] == dest]
        view["calendar"] = calendar(found, month, today, make)
        view.update(dest=dest, dest_city=city(san_bay, dest), dest_label=label(san_bay, dest))
        if dest not in known:
            view["destinations"].append({"code": dest, "label": view["dest_label"]})
        links += [item["link"] for item in view["calendar"]["top"]]
        links += [cell["link"] for week in view["calendar"]["weeks"] for cell in week]
    view["affiliate"] = any(has_marker(link) for link in links)
    view["tet"] = tet(google, origin, today, san_bay) if TET.strftime("%Y-%m") in {
        option["value"] for option in choice["months"]} else None
    view["ready"] = bool(listed or (view["calendar"] and view["calendar"]["count"]) or view["tet"])
    view["google"] = bool(google_days)
    return view


# --- Bản chữ cho curl ---


def _rows(title, cards):
    rows = [[title, "Hãng", "Chặng", "Ngày bay", "Giá"]]
    for item in cards:
        place = item["city"] + (f", {item['country']}" if item["country"] else "")
        source = GOOGLE if item["google"] else plain(item["airline_name"] or item["airline"])
        rows.append([plain(place), source, item["stops"], item["depart_text"], item["price_text"]])
    return rows


def text(pen, view):
    """curl hoangphucle.com/ve-re: hai bảng giá và những ngày rẻ nhất của lịch giá."""
    title = f"Vé máy bay rẻ từ {view['city']}, {view['month']['long']}"
    lines = []
    if not view["ready"]:
        lines.append("Mục này đang được chuẩn bị. Bạn quay lại sau nhé.")
    for name, cards in (("Nội địa", view["domestic"]), ("Quốc tế", view["international"])):
        if cards:
            lines += ban_chu.table(_rows(name, cards), pen, numeric_from=3) + [""]
    if view["tet"]:
        lines.append(pen.bold(f"Vé {view['tet']['name']} (mùng 1 là {view['tet']['date']})"))
        for route in view["tet"]["routes"]:
            lines.append(f"  {view['city']} đi {plain(route['city'])}")
            lines += [f"    {row['name']} ({row['span']}): rẻ nhất {row['low']}, {row['low_day']}" for row in route["rows"]]
        lines.append("")
    calendar_view = view["calendar"]
    if calendar_view and calendar_view["top"]:
        lines.append(pen.bold(f"Ngày rẻ nhất {view['city']} đi {plain(view['dest_city'])}"))
        lines += [f"  {item['depart_long']}: {item['price_text']}" for item in calendar_view["top"]] + [""]
    if view["ready"]:
        notes = ("Giá từ Travelpayouts (dữ liệu của Aviasales) theo các lượt tìm gần đây, có thể đã đổi hoặc hết vé. "
                 "Xem lại trên trang đặt vé trước khi mua. Số liệu để tham khảo, không phải lời khuyên.")
        if view["google"]:
            notes = ("Chặng chính giữa Hà Nội, TP.HCM, Đà Nẵng và phần Vé Tết dùng giá Google Flights cho 1 người lớn, "
                     "một chiều, đã gồm thuế và phí bắt buộc, chưa gồm hành lý ký gửi. " + notes)
        if view["affiliate"]:
            notes += " Link đặt vé có thể mang lại hoa hồng nhỏ cho trang, bạn không phải trả thêm."
        lines += [f"Xem lịch giá và đặt vé: {SITE_URL}/ve-re{href(tu=view['origin'], thang=view['month']['value'])}", "",
                  pen.dim(wrap(notes, ban_chu.WIDTH))]
    host = SITE_URL.removeprefix("https://")
    hints = [f"curl '{host}/ve-re{href(tu=code)}'" for code, _ in CITIES if code != view["origin"]]
    lines += ["", pen.dim("Gõ tiếp:")] + [pen.dim(f"  {hint}") for hint in hints]
    return ban_chu.page(pen, title, lines)
