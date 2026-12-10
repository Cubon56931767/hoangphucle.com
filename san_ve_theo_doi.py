"""Săn vé máy bay riêng của chủ trang: theo dõi chặng bay, kiểm giá ở nền, báo Telegram khi vé rẻ.

Mọi thứ ở đây chỉ chủ trang thấy: trang /admin/san-ve (sau đăng nhập và Cloudflare Access) và bot Telegram riêng.
Không trang công khai hay file JSON nào đọc hai bảng ve_theo_doi và ve_gia.

Giá vé lấy từ san_ve.py (giá lưu sẵn của Travelpayouts, không tốn tiền), tên sân bay từ san_bay.py. Hai file đó
nhập muộn (import bên trong hàm): thiếu file hay thiếu mã TRAVELPAYOUTS_TOKEN thì trang và bot vẫn chạy bình thường,
chỉ là chưa có giá.

Lệnh Telegram (bangtin.py gọi qua owner_commands trong app.py):
    /sanve                                         các chặng đang săn, kèm giá rẻ nhất lần kiểm gần nhất
    /sanve HAN SGN 12/2026 1tr5                    thêm: cả tháng 12/2026, giá dưới 1.500.000 đồng
    /sanve ha noi - phu quoc 20/12-31/12 2tr       tên thành phố gõ không dấu cũng được
    /sanve ha noi - phu quoc 20/12-31/12 ve 2/1-5/1 3tr   khứ hồi (về từ 2/1 đến 5/1)
    /sanve 3                                       giá mới nhất của theo dõi số 3, kèm link đặt vé
    /dungsan 3   /chaylai 3   /bove 3              tạm dừng, chạy lại, bỏ theo dõi số 3
    /vere HAN                                      những nơi bay rẻ nhất từ Hà Nội hôm nay

Vòng nền (loop, chạy trong serve.py): 5 phút thức một lần, kiểm tối đa PER_TICK chặng đã quá 3 giờ chưa kiểm, để các
chặng tự dàn đều ra, không dồn một lúc. Mỗi lần kiểm giữ vài vé rẻ nhất (mỗi ngày bay một vé) trong ve_gia 180 ngày,
rồi nhờ san_ve.score so với các lần kiểm trước. Vé được chấm là đáng mua thì nhắn một tin, kèm nút mở trang đặt vé.
Báo lại cùng một chặng chỉ khi giá rẻ thêm ít nhất 5% so với lần báo trước, hoặc đã quá 48 giờ và giá vẫn thấp hơn.
Chặng đã qua hết ngày đi thì tự tạm dừng.
"""
import logging
import re
import sqlite3
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone

import tro_ly
from gio import TIMEZONE

log = logging.getLogger("site.san_ve")

CHECK_EVERY = timedelta(hours=3)
TICK_SECONDS = 300
PER_TICK = 2
KEEP_DAYS = 180
HISTORY_DAYS = 60
CHART_DAYS = 60
OFFERS_KEPT = 5
ENGINE_LIMIT = 20
REALERT_DROP = 0.05
REALERT_AFTER = timedelta(hours=48)
WATCHES_MAX = 30
NOTE_MAX = 200
PRICE_MIN = 100_000
PRICE_MAX = 500_000_000
SPAN_MAX_DAYS = 92
RETURN_GAP_MAX = 180  # Ngày về cách ngày đi cuối tối đa bao nhiêu ngày ("ve 10/12" sau "20/12" là gõ nhầm, không phải năm sau).
AHEAD_MAX_DAYS = 366
TRANSFERS_MAX = 2
CHEAP_FROM_MAX = 10
LINK_MAX = 2000
BRIEF_MAX = 10

LEVELS = {"rat-tot": "Rất tốt", "tot": "Tốt", "binh-thuong": "Bình thường", "khong-co": "Chưa có giá"}
TRANSFER_CHOICES = (("", "Không giới hạn"), ("0", "Chỉ bay thẳng"), ("1", "Tối đa 1 điểm dừng"),
                    ("2", "Tối đa 2 điểm dừng"))
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
IATA = re.compile(r"[A-Z]{3}")

USAGE = (
    "Cách thêm chặng: /sanve HAN SGN 12/2026 1tr5\n"
    "hoặc /sanve ha noi - phu quoc 20/12-31/12 2tr\n"
    "Khứ hồi thì thêm ngày về: /sanve ha noi - phu quoc 20/12-31/12 ve 2/1-5/1 3tr\n"
    "Thêm chữ bay thẳng nếu chỉ muốn chuyến bay thẳng. Giá viết 1tr5, 1.500k hay 1500000 đều được."
)
NO_ENGINE = ("Chưa bật nguồn giá vé: chủ trang cần thêm TRAVELPAYOUTS_TOKEN vào file .env rồi khởi động lại trang. "
             "Các chặng vẫn được lưu, có mã là trang bắt đầu kiểm giá.")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ve_theo_doi (
    id INTEGER PRIMARY KEY,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    date_from TEXT NOT NULL,
    date_to TEXT NOT NULL,
    return_from TEXT,
    return_to TEXT,
    max_price INTEGER,
    max_transfers INTEGER,
    active INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_checked TEXT,
    last_alert_price INTEGER,
    last_alert_at TEXT
);
CREATE TABLE IF NOT EXISTS ve_gia (
    watch_id INTEGER NOT NULL,
    checked_at TEXT NOT NULL,
    depart TEXT NOT NULL,
    ret TEXT,
    price INTEGER NOT NULL,
    airline TEXT,
    transfers INTEGER,
    link TEXT,
    PRIMARY KEY (watch_id, checked_at, depart)
);
CREATE INDEX IF NOT EXISTS ve_gia_luc ON ve_gia (checked_at);
"""


# --- Nguồn giá vé và bảng sân bay (file của phần khác, nhập muộn) ---


def engine():
    """Module san_ve, hoặc None khi chưa có file hay file lỗi lúc nhập."""
    try:
        import san_ve
    except Exception:  # Thiếu file, hay lỗi ngay trong file: trang và bot vẫn phải chạy.
        return None
    return san_ve


def airports():
    try:
        import san_bay
    except Exception:
        return None
    return san_bay


def enabled(module=None):
    """Có nguồn giá vé và đã có mã TRAVELPAYOUTS_TOKEN chưa. Không bao giờ đọc hay trả về chính mã đó."""
    module = engine() if module is None else module
    if module is None:
        return False
    try:
        return bool(module.enabled())
    except Exception:
        return False


def tidy(text):
    """Chữ lấy từ nguồn ngoài (tên hãng, lý do chấm điểm): bỏ ký tự điều khiển, không để dấu gạch dài lọt vào tin."""
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFC", text).replace(" \u2014 ", ", ").replace("\u2014", "-")
    text = "".join(char for char in text if unicodedata.category(char) not in ("Cc", "Cf", "Cs", "Co"))
    return " ".join(text.split())


def _ask(function, *args, **kwargs):
    """Gọi một hàm của san_bay (None khi thiếu hàm); lỗi hay kết quả không phải chữ thì None."""
    try:
        value = function(*args, **kwargs)
    except Exception:
        return None
    return value if isinstance(value, str) and value.strip() else None


def place(code):
    """ "Hà Nội (HAN)". Thiếu san_bay.py hay mã lạ thì chỉ hiện mã."""
    module = airports()
    return tidy(_ask(getattr(module, "ten", None), code) or "") or code


def city(code):
    """ "Hà Nội", dùng cho dòng ngắn trong bản tin sáng."""
    module = airports()
    return tidy(_ask(getattr(module, "thanh_pho", None), code) or "") or code


def airline_name(offer):
    name = tidy(offer.get("airline_name"))
    if name:
        return name
    code = offer.get("airline")
    if not isinstance(code, str) or not code:
        return ""
    module = airports()
    return tidy(_ask(getattr(module, "hang_bay", None), code) or "") or code


def resolve(text, strict=False):
    """Mã IATA từ chữ gõ tay ("ha noi", "tphcm", "HAN"). strict: chỉ nhận chữ bảng sân bay hiểu được.
    Không strict thì ba chữ cái bất kỳ cũng được coi là mã (sân bay nước ngoài như BKK, ICN)."""
    text = " ".join(str(text or "").split())
    if not text:
        return None
    module = airports()
    if module is not None:
        for variant in dict.fromkeys((text, fold(text))):  # Thử nguyên chữ gõ, rồi bản bỏ dấu.
            code = _ask(getattr(module, "ma_san_bay", None), variant)
            if code and IATA.fullmatch(code):
                return code
    if not strict and re.fullmatch(r"[A-Za-z]{3}", text):
        return text.upper()
    return None


def vn_airports():
    """[(mã, tên)] sân bay Việt Nam cho ô chọn trong /admin/san-ve. Thiếu san_bay.py thì rỗng, chỉ còn ô gõ mã."""
    module = airports()
    raw = getattr(module, "VIET_NAM", None) if module else None
    if isinstance(raw, dict):
        codes = list(raw)
    elif isinstance(raw, (list, tuple, set, frozenset)):
        codes = [item[0] if isinstance(item, (list, tuple)) and item else item for item in raw]
    else:
        codes = []
    result, seen = [], set()
    for code in codes:
        if isinstance(code, str) and IATA.fullmatch(code) and code not in seen:
            seen.add(code)
            result.append((code, place(code)))
    if isinstance(raw, (set, frozenset)):
        result.sort(key=lambda item: tro_ly.fold(item[1]))
    return result


# --- Ngày giờ, tiền ---


def utc_now():
    return datetime.now(timezone.utc)


def stamp(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def vn_today(now):
    return now.astimezone(TIMEZONE).date()


def parse_time(value):
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def clock_text(value):
    """ "14:05 16/11" theo giờ Việt Nam."""
    moment = parse_time(value)
    return moment.astimezone(TIMEZONE).strftime("%H:%M %d/%m") if moment else ""


def as_date(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def month_end(day):
    following = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    return following - timedelta(days=1)


def day_text(value, weekday=False, year=True):
    day = as_date(value)
    text = day.strftime("%d/%m/%Y" if year else "%d/%m")
    return f"{WEEKDAYS[day.weekday()]} {text}" if weekday else text


def range_text(start, end):
    """ "20/12 đến 31/12/2026", "tháng 12/2026", hay một ngày "20/12/2026"."""
    first, last = as_date(start), as_date(end)
    if first == last:
        return day_text(first)
    if first.day == 1 and last == month_end(first):
        return f"tháng {first.month}/{first.year}"
    if first.year == last.year:
        return f"{first:%d/%m} đến {last:%d/%m/%Y}"
    return f"{day_text(first)} đến {day_text(last)}"


def dates_text(watch):
    text = "đi " + range_text(watch["date_from"], watch["date_to"])
    if watch["return_from"]:
        text += ", về " + range_text(watch["return_from"], watch["return_to"])
    return text


def money(value):
    return tro_ly.money(int(value))


def transfers_text(value):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return ""
    return "bay thẳng" if value == 0 else f"{value} điểm dừng"


def limit_text(value):
    """Điều kiện số điểm dừng của một theo dõi."""
    if value is None:
        return ""
    return "chỉ bay thẳng" if value == 0 else f"tối đa {value} điểm dừng"


def duration_text(minutes):
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0:
        return ""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} phút"
    return f"{hours} giờ" + (f" {rest} phút" if rest else "")


def route_text(watch, short=False):
    name = city if short else place
    return f"{name(watch['origin'])} → {name(watch['destination'])}"


def summary_text(watch):
    """Chặng, ngày và điều kiện của một theo dõi, trên một dòng."""
    parts = [route_text(watch), dates_text(watch)]
    if watch["max_price"]:
        parts.append(f"dưới {money(watch['max_price'])}")
    if watch["max_transfers"] is not None:
        parts.append(limit_text(watch["max_transfers"]))
    return ", ".join(parts)


# --- Đọc chữ gõ tay: giá, ngày, chặng bay ---


def fold(text):
    return tro_ly.fold(unicodedata.normalize("NFC", str(text or "")))


def parse_price(text):
    """ "1tr5" 1.500.000, "1.500k", "1,5tr", "1500000", "2 triệu", "1.500.000 đ". Sai thì None."""
    token = fold(text).replace(" ", "")
    token = re.sub(r"^(\d+)(tr|trieu|k|nghin|ngan)(\d+)$", r"\1,\3\2", token)
    return tro_ly.parse_amount(token) if token else None


def _year(text):
    if text is None:
        return None
    return 2000 + int(text) if len(text) == 2 else int(text)


def _make(day, month, year):
    try:
        return date(year, month, day)
    except (TypeError, ValueError):
        return None


# Ngày viết rời ("20/12 - 31/12", "20/12 đến 31/12") nối lại thành một chữ "20/12-31/12" trước khi tách chữ.
RANGE_JOIN = re.compile(r"(?<![\d/])(\d{1,2}(?:/\d{1,2}(?:/\d{2,4})?)?)\s*(?:-|–|den|toi)\s*(\d{1,2}/\d{1,2}(?:/\d{2,4})?)(?![\d/])")
MONTH_TOKEN = re.compile(r"(?:t|thang)?(\d{1,2})/(\d{4})")
MONTH_WORD = re.compile(r"(?:t|thang)(\d{1,2})")
YEAR_TOKEN = re.compile(r"20\d\d")
MONTH_AHEAD = r"\d{1,2}(?:/\d{4})?(?:\s|$)"  # Số tháng đứng sau chữ "thang": "12", "12/2026", không phải "20/12" hay "2tr".
DAY_TOKEN = re.compile(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?")
RANGE_TOKEN = re.compile(r"(\d{1,2})(?:/(\d{1,2})(?:/(\d{4}|\d{2}))?)?-(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?")
ROUTE_SPLIT = re.compile(r"\s*(?:->|=>|→|>|–|-)\s*|\s+(?:den|toi|di|bay|ra|vao)\s+")
# Chữ đệm được bỏ qua sau phần chặng bay: "đi ngày 20/12", "giá dưới 2tr", "tối đa 2tr", "khứ hồi".
FILLER = {"di", "ngay", "tu", "luot", "chieu", "gia", "duoi", "max", "toi", "da", "hoi", "va", "khoang", "<", "<=",
          "≤", "nhe", "-", "–", ":"}
DIRECT = "bay_thang"


def _date_token(token, following):
    """Đọc một chữ ngày. Trả ((loại, ...), số chữ đã dùng) hoặc None nếu không phải ngày."""
    match = MONTH_TOKEN.fullmatch(token)
    if match:
        return ("thang", int(match.group(1)), int(match.group(2))), 1
    match = MONTH_WORD.fullmatch(token)
    if match:
        if YEAR_TOKEN.fullmatch(following):
            return ("thang", int(match.group(1)), int(following)), 2
        return ("thang", int(match.group(1)), None), 1
    match = RANGE_TOKEN.fullmatch(token)
    if match:
        end = (int(match.group(4)), int(match.group(5)), _year(match.group(6)))
        if match.group(2):
            start = (int(match.group(1)), int(match.group(2)), _year(match.group(3)))
        else:  # "20-31/12": ngày đầu cùng tháng, cùng năm với ngày cuối.
            start = (int(match.group(1)), end[1], end[2])
        return ("ngay", start, end), 1
    match = DAY_TOKEN.fullmatch(token)
    if match:
        day = (int(match.group(1)), int(match.group(2)), _year(match.group(3)))
        return ("ngay", day, day), 1
    return None


def _span(found, anchor):
    """Khoảng ngày từ chữ đã đọc. Năm bỏ trống thì lấy lần gần nhất không trước anchor (hôm nay, hay ngày đi
    với khoảng ngày về). Trả ((ngày đầu, ngày cuối), lỗi)."""
    if found[0] == "thang":
        _, month, year = found
        if not 1 <= month <= 12:
            return None, "Tháng phải từ 1 đến 12."
        if year is None:
            year = anchor.year + (1 if month < anchor.month else 0)
        first = date(year, month, 1)
        return (first, month_end(first)), None
    _, (day1, month1, year1), (day2, month2, year2) = found
    if year2 is None:
        year2 = anchor.year
        end = _make(day2, month2, year2)
        if end is not None and end < anchor:
            year2 += 1
    end = _make(day2, month2, year2)
    if year1 is None:
        year1 = year2 if (month1, day1) <= (month2, day2) else year2 - 1
    start = _make(day1, month1, year1)
    if start is None or end is None:
        bad = f"{day1}/{month1}" if start is None else f"{day2}/{month2}"
        return None, f"Ngày {bad} không có thật. Viết ngày/tháng, ví dụ 20/12."
    return (start, end), None


def _starts_tail(tokens, index):
    """Chữ thứ index có phải chỗ hết tên chặng bay, bắt đầu phần ngày và giá không."""
    token = tokens[index]
    following = tokens[index + 1] if index + 1 < len(tokens) else ""
    if any(char.isdigit() for char in token):
        return True
    if token in (DIRECT, "thang", "ve", "ngay", "duoi", "max", "gia", "khu", "<", "<=", "≤"):
        return True
    if token in ("di", "tu") and any(char.isdigit() for char in following):
        return True
    # "tối đa 2tr" là giá, còn "tới Đà Nẵng" (cũng thành "toi da" khi bỏ dấu) là chặng bay.
    after = tokens[index + 2] if index + 2 < len(tokens) else ""
    return token == "toi" and following == "da" and any(char.isdigit() for char in after)


def parse_route(text):
    """(điểm đi, điểm đến, lỗi) từ phần chữ đứng trước ngày: "HAN SGN", "ha noi - phu quoc", "tphcm ra ha noi"."""
    text = re.sub(r"^(?:tu|chang)\s+", "", text.strip())
    text = re.sub(r"\s+(?:di|ngay|tu)$", "", text).strip()
    if not text:
        return None, None, "Thiếu chặng bay. " + USAGE
    parts = [part.strip() for part in ROUTE_SPLIT.split(text, maxsplit=1)]
    if len(parts) == 2 and parts[0] and parts[1]:
        origin, destination = resolve(parts[0]), resolve(parts[1])
        if origin and destination:
            return origin, destination, None
        unknown = parts[0] if not origin else parts[1]
        return None, None, f'Không biết sân bay nào ở "{unknown}". Gõ mã IATA (HAN, SGN, PQC...) hay tên thành phố.'
    words = text.split()
    # Không có dấu ngăn: thử mọi chỗ cắt, trước hết là chỗ cả hai nửa đều có trong bảng sân bay.
    for strict in (True, False):
        for cut in range(1, len(words)):
            origin = resolve(" ".join(words[:cut]), strict)
            destination = resolve(" ".join(words[cut:]), strict)
            if origin and destination:
                return origin, destination, None
    return None, None, f'Chưa hiểu chặng bay "{text}". Viết như HAN SGN hay ha noi - phu quoc.'


def parse_watch(text, today):
    """Đọc phần sau lệnh /sanve. Trả (theo dõi, None) hoặc (None, lời nhắc cách viết)."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return None, USAGE
    # "thẳng" và "tháng" bỏ dấu đều thành "thang", nên tìm "bay thẳng" trước khi bỏ dấu. Gõ không dấu thì
    # "bay thang" không có số tháng theo sau là bay thẳng ("bay thang 20/12", "bay thang 2tr"), "thang 12" là tháng 12.
    folded = fold(re.sub(r"(?:\bbay\s+)?thẳng\b", f" {DIRECT} ", unicodedata.normalize("NFC", raw).lower()))
    folded = re.sub(r"[,;](?=\s|$)", " ", folded)  # Dấu phẩy ngăn ý ("HAN SGN, 12/2026, 1tr5"), không phải "1,5tr".
    folded = re.sub(rf"\bbay\s+thang\b(?!\s+{MONTH_AHEAD})", f" {DIRECT} ", folded)
    folded = re.sub(rf"\bthang\s+(?={MONTH_AHEAD})", "thang", folded)
    folded = RANGE_JOIN.sub(r"\1-\2", folded)
    folded = re.sub(r"(\d)\s+(k|nghin|ngan|tr|trieu|dong|vnd)\b", r"\1\2", folded)
    tokens = folded.split()
    cut = next((index for index in range(len(tokens)) if _starts_tail(tokens, index)), len(tokens))
    origin, destination, error = parse_route(" ".join(tokens[:cut]))
    if error:
        return None, error
    depart = back = price = None
    transfers = None
    returning = round_trip = False
    index = cut
    while index < len(tokens):
        token = tokens[index]
        following = tokens[index + 1] if index + 1 < len(tokens) else ""
        if token == "ve":
            returning = True
            index += 1
            continue
        if token in (DIRECT, "thang"):  # "thang" còn lại là "thẳng" gõ không dấu: tháng có số đã nối thành "thang12".
            transfers, index = 0, index + 1
            continue
        if token == "khu":  # "khứ hồi": phải có ngày về.
            round_trip, index = True, index + 1
            continue
        if token in FILLER:
            index += 1
            continue
        found = _date_token(token, following)
        if found:
            reading, used = found
            if returning:
                if back is not None:
                    return None, "Chỉ ghi một khoảng ngày về. " + USAGE
                if depart is None:
                    return None, "Ghi ngày đi trước, rồi mới tới về và ngày về. " + USAGE
                span, error = _span(reading, depart[0])
                back = span
            else:
                if depart is not None:
                    return None, "Chỉ ghi một khoảng ngày đi. Khứ hồi thì thêm chữ ve trước ngày về. " + USAGE
                span, error = _span(reading, today)
                depart = span
            if error:
                return None, error
            index += used
            continue
        amount = parse_price(token)
        if amount is not None:
            if price is not None:
                return None, "Chỉ ghi một mức giá tối đa. " + USAGE
            if amount < PRICE_MIN:
                return None, (f"Giá {money(amount)} thấp quá. Viết 1tr5, 1500k hay 1500000 nhé "
                              f"(từ {money(PRICE_MIN)}).")
            price = amount
            index += 1
            continue
        return None, f'Chưa hiểu chữ "{token}". ' + USAGE
    if depart is None:
        return None, "Thiếu ngày đi, ví dụ 12/2026 (cả tháng), 20/12 hay 20/12-31/12. " + USAGE
    if (returning or round_trip) and back is None:
        return None, "Khứ hồi thì ghi thêm ve và ngày về, ví dụ ve 2/1-5/1. " + USAGE
    watch = {
        "origin": origin, "destination": destination,
        "date_from": max(depart[0], today).isoformat(), "date_to": depart[1].isoformat(),
        "return_from": back[0].isoformat() if back else None, "return_to": back[1].isoformat() if back else None,
        "max_price": price, "max_transfers": transfers, "note": "",
    }
    error = check(watch, today)
    return (None, error) if error else (watch, None)


def check(watch, today):
    """Kiểm một theo dõi trước khi lưu (dùng chung cho bot và /admin/san-ve). Trả lỗi bằng tiếng Việt hoặc None."""
    for key, label in (("origin", "Điểm đi"), ("destination", "Điểm đến")):
        if not isinstance(watch.get(key), str) or not IATA.fullmatch(watch[key]):
            return f"{label} chưa đúng. Chọn sân bay hoặc gõ mã IATA ba chữ cái."
    if watch["origin"] == watch["destination"]:
        return "Điểm đi và điểm đến trùng nhau."
    start, end = as_date(watch.get("date_from")), as_date(watch.get("date_to"))
    if start is None or end is None:
        return "Thiếu ngày đi (từ ngày nào đến ngày nào)."
    if end < start:
        return "Ngày đi cuối phải sau ngày đi đầu."
    if end < today:
        return "Khoảng ngày đi đã qua rồi."
    if end > today + timedelta(days=AHEAD_MAX_DAYS):
        return f"Chỉ săn vé trong {AHEAD_MAX_DAYS} ngày tới."
    if (end - start).days > SPAN_MAX_DAYS:
        return f"Khoảng ngày đi dài tối đa {SPAN_MAX_DAYS} ngày. Tách thành hai theo dõi nhé."
    back_start, back_end = watch.get("return_from"), watch.get("return_to")
    if bool(back_start) != bool(back_end):
        return "Khứ hồi thì cần cả ngày về đầu và ngày về cuối (một ngày thì ghi hai ô giống nhau)."
    if back_start:
        back_start, back_end = as_date(back_start), as_date(back_end)
        if back_start is None or back_end is None:
            return "Ngày về chưa đúng."
        if back_end < back_start:
            return "Ngày về cuối phải sau ngày về đầu."
        if back_start < start or (back_start - end).days > RETURN_GAP_MAX:
            return f"Ngày về phải sau ngày đi, cách không quá {RETURN_GAP_MAX} ngày."
        if (back_end - back_start).days > SPAN_MAX_DAYS:
            return f"Khoảng ngày về dài tối đa {SPAN_MAX_DAYS} ngày."
        if back_end > today + timedelta(days=AHEAD_MAX_DAYS + SPAN_MAX_DAYS):
            return "Ngày về xa quá."
    price = watch.get("max_price")
    if price is not None and not (isinstance(price, int) and PRICE_MIN <= price <= PRICE_MAX):
        return f"Giá tối đa phải từ {money(PRICE_MIN)} đến {money(PRICE_MAX)}."
    transfers = watch.get("max_transfers")
    if transfers is not None and not (isinstance(transfers, int) and 0 <= transfers <= TRANSFERS_MAX):
        return "Số điểm dừng chưa đúng."
    if len(watch.get("note") or "") > NOTE_MAX:
        return f"Ghi chú tối đa {NOTE_MAX} ký tự."
    return None


def clean_note(text):
    return tidy(str(text or ""))


FORM_KEYS = ("origin", "origin_text", "destination", "destination_text", "date_from", "date_to", "return_from",
             "return_to", "max_price", "max_transfers", "note")


def from_form(form, today):
    """Đọc biểu mẫu ở /admin/san-ve. Trả (theo dõi, lỗi, giá trị đã gõ để hiện lại khi lỗi)."""
    values = {key: str(form.get(key, "") or "").strip()[:300] for key in FORM_KEYS}
    places = {}
    for key, label in (("origin", "Điểm đi"), ("destination", "Điểm đến")):
        typed = values[f"{key}_text"]
        if typed:
            code = resolve(typed)
            if not code:
                return None, f'{label}: không biết sân bay nào ở "{typed}". Gõ mã IATA ba chữ cái (ví dụ BKK).', values
        else:
            code = values[key] if IATA.fullmatch(values[key]) else None
            if not code:
                return None, f"{label}: chọn một sân bay hoặc gõ mã.", values
        places[key] = code
    days = {}
    for key in ("date_from", "date_to", "return_from", "return_to"):
        days[key] = None
        if values[key]:
            day = as_date(values[key]) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", values[key]) else None
            if day is None:
                return None, "Ngày chưa đúng. Chọn ngày trên lịch.", values
            days[key] = day.isoformat()
    price = None
    if values["max_price"]:
        price = parse_price(values["max_price"])
        if price is None:
            return None, "Giá tối đa chưa đúng. Viết 1tr5, 1.500.000 hay 1500k.", values
    transfers = None
    if values["max_transfers"]:
        if values["max_transfers"] not in {choice for choice, _ in TRANSFER_CHOICES}:
            return None, "Số điểm dừng chưa đúng.", values
        transfers = int(values["max_transfers"])
    note = clean_note(form.get("note", ""))
    watch = {"origin": places["origin"], "destination": places["destination"], **days, "max_price": price,
             "max_transfers": transfers, "note": note}
    if not watch["date_from"] or not watch["date_to"]:
        return None, "Chọn cả ngày đi đầu và ngày đi cuối (một ngày thì chọn hai ô giống nhau).", values
    error = check(watch, today)
    if not error and as_date(watch["date_from"]) < today:
        watch["date_from"] = today.isoformat()
    return (None, error, values) if error else (watch, None, values)


def form_values(watch=None):
    """Giá trị điền sẵn cho biểu mẫu sửa. Sân bay không có trong danh sách chọn thì điền vào ô gõ mã."""
    if watch is None:
        return {key: "" for key in FORM_KEYS}
    listed = {code for code, _ in vn_airports()}
    values = {key: "" for key in FORM_KEYS}
    for key in ("origin", "destination"):
        if watch[key] in listed:
            values[key] = watch[key]
        else:
            values[f"{key}_text"] = watch[key]
    for key in ("date_from", "date_to", "return_from", "return_to"):
        values[key] = watch[key] or ""
    values["max_price"] = f"{watch['max_price']:,}".replace(",", ".") if watch["max_price"] else ""
    values["max_transfers"] = "" if watch["max_transfers"] is None else str(watch["max_transfers"])
    values["note"] = watch["note"] or ""
    return values


# --- Cơ sở dữ liệu ---


def get(db, watch_id):
    return db.execute("SELECT * FROM ve_theo_doi WHERE id = ?", (watch_id,)).fetchone()


def all_watches(db):
    return db.execute("SELECT * FROM ve_theo_doi ORDER BY active DESC, date_from, id").fetchall()


def running(db, today):
    return db.execute("SELECT * FROM ve_theo_doi WHERE active = 1 AND date_to >= ? ORDER BY date_from, id",
                      (today.isoformat(),)).fetchall()


def same_as(db, watch):
    row = db.execute(
        "SELECT id FROM ve_theo_doi WHERE origin = ? AND destination = ? AND date_from = ? AND date_to = ? "
        "AND IFNULL(return_from, '') = ? AND IFNULL(return_to, '') = ? AND active = 1",
        (watch["origin"], watch["destination"], watch["date_from"], watch["date_to"], watch["return_from"] or "",
         watch["return_to"] or ""),
    ).fetchone()
    return row[0] if row else None


def create(db, watch, now):
    cursor = db.execute(
        "INSERT INTO ve_theo_doi (origin, destination, date_from, date_to, return_from, return_to, max_price, "
        "max_transfers, active, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
        (watch["origin"], watch["destination"], watch["date_from"], watch["date_to"], watch["return_from"],
         watch["return_to"], watch["max_price"], watch["max_transfers"], watch["note"] or "", stamp(now)),
    )
    return cursor.lastrowid


SEARCH_KEYS = ("origin", "destination", "date_from", "date_to", "return_from", "return_to", "max_transfers")


def update(db, watch_id, watch):
    """Sửa một theo dõi. Lần báo trước bị quên (điều kiện đã khác) và trang kiểm lại ngay ở vòng sau.
    Đổi chặng, ngày hay số điểm dừng thì giá cũ không còn so được nên xoá lịch sử giá của theo dõi này.
    Trả về True nếu có theo dõi đó."""
    old = get(db, watch_id)
    if old is None:
        return False
    blank = (None, "")
    changed = any((None if old[key] in blank else old[key]) != (None if watch[key] in blank else watch[key])
                  for key in SEARCH_KEYS)
    db.execute(
        "UPDATE ve_theo_doi SET origin = ?, destination = ?, date_from = ?, date_to = ?, return_from = ?, "
        "return_to = ?, max_price = ?, max_transfers = ?, note = ?, last_checked = NULL, last_alert_price = NULL, "
        "last_alert_at = NULL WHERE id = ?",
        (watch["origin"], watch["destination"], watch["date_from"], watch["date_to"], watch["return_from"],
         watch["return_to"], watch["max_price"], watch["max_transfers"], watch["note"] or "", watch_id),
    )
    if changed:
        db.execute("DELETE FROM ve_gia WHERE watch_id = ?", (watch_id,))
    return True


def set_active(db, watch_id, active):
    """Tạm dừng (False) hay chạy lại (True). Chạy lại thì kiểm ngay ở vòng sau. Trả về True nếu có theo dõi đó."""
    if active:
        return db.execute("UPDATE ve_theo_doi SET active = 1, last_checked = NULL WHERE id = ?", (watch_id,)).rowcount > 0
    return db.execute("UPDATE ve_theo_doi SET active = 0 WHERE id = ?", (watch_id,)).rowcount > 0


def delete(db, watch_id):
    """Bỏ theo dõi, kèm lịch sử giá của nó. Trả về True nếu có theo dõi đó."""
    removed = db.execute("DELETE FROM ve_theo_doi WHERE id = ?", (watch_id,)).rowcount
    db.execute("DELETE FROM ve_gia WHERE watch_id = ?", (watch_id,))
    return removed > 0


def expire(db, today):
    """Tự tạm dừng các theo dõi đã qua hết ngày đi. Trả về số theo dõi vừa dừng."""
    return db.execute("UPDATE ve_theo_doi SET active = 0 WHERE active = 1 AND date_to < ?",
                      (today.isoformat(),)).rowcount


def purge(db, now):
    """Giá vé giữ KEEP_DAYS ngày."""
    cutoff = stamp(now - timedelta(days=KEEP_DAYS))
    return db.execute("DELETE FROM ve_gia WHERE checked_at < ?", (cutoff,)).rowcount


def due(db, now, limit=PER_TICK):
    """Các theo dõi đang chạy, chưa qua ngày, đã quá CHECK_EVERY chưa kiểm. Chưa kiểm lần nào thì trước."""
    return db.execute(
        "SELECT * FROM ve_theo_doi WHERE active = 1 AND date_to >= ? AND (last_checked IS NULL OR last_checked <= ?) "
        "ORDER BY last_checked IS NOT NULL, last_checked, id LIMIT ?",
        (vn_today(now).isoformat(), stamp(now - CHECK_EVERY), limit),
    ).fetchall()


def history_prices(db, watch_id, since, before=None):
    """Giá rẻ nhất của mỗi lần kiểm từ since (và trước before nếu có), cũ trước."""
    sql = "SELECT MIN(price) FROM ve_gia WHERE watch_id = ? AND checked_at >= ?"
    params = [watch_id, since]
    if before:
        sql += " AND checked_at < ?"
        params.append(before)
    sql += " GROUP BY checked_at ORDER BY checked_at"
    return [row[0] for row in db.execute(sql, params)]


def latest_rows(db, watch):
    """Các vé của lần kiểm gần nhất. Lần kiểm đó không thấy vé nào thì rỗng (không lấy giá của lần trước)."""
    if not watch["last_checked"]:
        return []
    return db.execute("SELECT * FROM ve_gia WHERE watch_id = ? AND checked_at = ? ORDER BY price, depart",
                      (watch["id"], watch["last_checked"])).fetchall()


def offer_of(row, watch):
    """Dòng ve_gia thành dạng Offer của san_ve (thiếu vài trường không lưu)."""
    return {
        "origin": watch["origin"], "destination": watch["destination"], "depart": row["depart"],
        "return": row["ret"], "price": row["price"], "currency": "VND", "airline": row["airline"] or "",
        "airline_name": "", "flight_number": "", "transfers": row["transfers"], "duration_min": None,
        "found_at": row["checked_at"], "link": row["link"] or "", "source": "ve_gia",
    }


def daily_lows(db, watch_id, now, days=CHART_DAYS):
    """[(ngày Việt Nam, giá rẻ nhất trong ngày)] cho biểu đồ, cũ trước."""
    since = stamp(now - timedelta(days=days))
    lows = {}
    for checked_at, price in db.execute(
        "SELECT checked_at, MIN(price) FROM ve_gia WHERE watch_id = ? AND checked_at >= ? GROUP BY checked_at",
        (watch_id, since),
    ):
        moment = parse_time(checked_at)
        if moment is None:
            continue
        day = moment.astimezone(TIMEZONE).date()
        lows[day] = min(price, lows.get(day, price))
    return sorted(lows.items())


# --- Chấm giá (san_ve.score) ---


def score(module, offers, history, max_price):
    """Kết quả của san_ve.score, đã kiểm dạng. Lỗi thì coi như không có vé đáng mua."""
    empty = {"best": None, "is_deal": False, "level": "khong-co", "reason": "", "median": None, "drop_pct": None}
    if module is None:
        return empty
    try:
        result = module.score(offers, history, max_price)
    except Exception as error:
        log.warning("Không chấm được giá vé: %s", type(error).__name__)
        return empty
    if not isinstance(result, dict):
        return empty
    level = result.get("level") if result.get("level") in LEVELS else ("khong-co" if not offers else None)
    best = result.get("best") if isinstance(result.get("best"), dict) and _price(result["best"].get("price")) else None
    return {"best": best, "is_deal": result.get("is_deal") is True, "level": level,
            "reason": tidy(result.get("reason")), "median": result.get("median"), "drop_pct": result.get("drop_pct")}


def state(db, watch, module=None):
    """Tình hình hiện tại của một theo dõi: vé lần kiểm gần nhất, vé rẻ nhất, mức (rat-tot...) và lý do."""
    rows = latest_rows(db, watch)
    offers = [offer_of(row, watch) for row in rows]
    result = {"checked_at": watch["last_checked"], "offers": offers, "best": offers[0] if offers else None,
              "level": None, "reason": "", "is_deal": False}
    if not watch["last_checked"]:
        return result
    if not offers:
        result["level"] = "khong-co"
        return result
    module = engine() if module is None else module
    if module is not None:
        moment = parse_time(watch["last_checked"])
        since = stamp(moment - timedelta(days=HISTORY_DAYS)) if moment else ""
        history = history_prices(db, watch["id"], since, before=watch["last_checked"])
        judged = score(module, offers, history, watch["max_price"])
        result.update(level=judged["level"], reason=judged["reason"], is_deal=judged["is_deal"])
    return result


# --- Kiểm giá ở nền ---


def _price(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or not 0 < value < 10**11:  # NaN, số âm, số vô lý.
        return None
    return int(round(value))


def clean_offers(raw, watch, start, end):
    """Giữ vé đúng điều kiện của theo dõi (ngày đi, ngày về, số điểm dừng), giá là số dương. Rẻ trước."""
    if not isinstance(raw, (list, tuple)):
        return []
    back_start, back_end = as_date(watch["return_from"]), as_date(watch["return_to"])
    kept = []
    for offer in raw:
        if not isinstance(offer, dict):
            continue
        price = _price(offer.get("price"))
        depart = as_date(offer.get("depart")) if isinstance(offer.get("depart"), str) else None
        if price is None or depart is None or not start <= depart <= end:
            continue
        back = offer.get("return")
        if back_start:
            back = as_date(back) if isinstance(back, str) else None
            if back is None or not back_start <= back <= back_end:
                continue
        elif back:
            continue  # Theo dõi một chiều thì bỏ giá khứ hồi.
        transfers = offer.get("transfers")
        if isinstance(transfers, bool) or not isinstance(transfers, int) or transfers < 0:
            transfers = None
        if watch["max_transfers"] is not None and transfers is not None and transfers > watch["max_transfers"]:
            continue
        kept.append({**offer, "price": price, "depart": depart.isoformat(),
                     "return": back.isoformat() if back_start else None, "transfers": transfers})
    kept.sort(key=lambda offer: (offer["price"], offer["depart"]))
    return kept


def booking_url(module, offer):
    """Link đặt vé từ san_ve.booking_link. Chỉ nhận link https đầy đủ, không khoảng trắng."""
    link = None
    if module is not None:
        try:
            link = module.booking_link(offer)
        except Exception:
            link = None
    if not _safe_link(link):
        link = offer.get("link")
    return link if _safe_link(link) else ""


def _safe_link(link):
    return isinstance(link, str) and link.startswith("https://") and len(link) <= LINK_MAX and not any(
        char.isspace() or ord(char) < 32 for char in link)


def store(db, watch_id, checked_at, offers, module):
    """Lưu vài vé rẻ nhất của một lần kiểm, mỗi ngày bay một vé."""
    kept = {}
    for offer in offers:
        if offer["depart"] not in kept:
            kept[offer["depart"]] = offer
        if len(kept) >= OFFERS_KEPT:
            break
    for offer in kept.values():
        db.execute(
            "INSERT OR REPLACE INTO ve_gia (watch_id, checked_at, depart, ret, price, airline, transfers, link) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (watch_id, checked_at, offer["depart"], offer["return"], offer["price"],
             str(offer.get("airline") or "")[:10], offer["transfers"], booking_url(module, offer)),
        )
    return len(kept)


def should_alert(watch, price, now):
    """Báo lần đầu; báo lại khi giá rẻ thêm ít nhất REALERT_DROP so với lần báo trước, hoặc đã quá REALERT_AFTER
    mà giá vẫn thấp hơn lần báo trước."""
    last = watch["last_alert_price"]
    if last is None:
        return True
    if price <= last * (1 - REALERT_DROP):
        return True
    sent = parse_time(watch["last_alert_at"])
    return price < last and (sent is None or now - sent >= REALERT_AFTER)


def alert_text(watch, offer, result):
    lines = [f"✈️ Vé rẻ: {route_text(watch)}"]
    when = f"Đi {day_text(offer['depart'], weekday=True)}"
    if offer.get("return"):
        when += f", về {day_text(offer['return'], weekday=True)}"
    lines.append(when)
    price = f"Giá {money(offer['price'])}"
    if watch["max_price"]:
        price += f" (bạn đặt dưới {money(watch['max_price'])})"
    lines.append(price)
    flight = [airline_name(offer)]
    number = tidy(str(offer.get("flight_number") or ""))
    if number:
        code = str(offer.get("airline") or "")
        flight.append(f"chuyến {code + number if number.isdigit() and code else number}")
    flight += [transfers_text(offer.get("transfers")), duration_text(offer.get("duration_min"))]
    flight = ", ".join(part for part in flight if part)
    if flight:
        lines.append(flight[:1].upper() + flight[1:])
    if result.get("reason"):
        lines.append(f"Vì sao đáng mua: {result['reason']}")
    lines.append("Giá lưu sẵn của nguồn vé, lúc đặt có thể đã khác. Bấm nút để xem giá thật.")
    lines.append(f"Theo dõi số {watch['id']}{': ' + watch['note'] if watch['note'] else ''}. "
                 f"Xem thêm: /sanve {watch['id']}")
    return "\n".join(lines)


def keyboard(watch_id, link):
    rows = []
    if link:
        rows.append([{"text": "Mở trang đặt vé", "url": link}])
    rows.append([{"text": "Tạm dừng", "callback_data": f"sanve:dung:{watch_id}"},
                 {"text": "Bỏ theo dõi", "callback_data": f"sanve:bo:{watch_id}"}])
    return rows


def alert(db, watch, offer, result, send, now, link):
    """Nhắn một tin báo vé rẻ. Ghi lần báo trước khi gửi (không bao giờ báo trùng); gửi lỗi thì trả lại như cũ."""
    db.execute("UPDATE ve_theo_doi SET last_alert_price = ?, last_alert_at = ? WHERE id = ?",
               (offer["price"], stamp(now), watch["id"]))
    try:
        send(alert_text(watch, offer, result), keyboard(watch["id"], link))
    except Exception as error:
        db.execute("UPDATE ve_theo_doi SET last_alert_price = ?, last_alert_at = ? WHERE id = ?",
                   (watch["last_alert_price"], watch["last_alert_at"], watch["id"]))
        log.warning("Không báo được vé rẻ của theo dõi số %d: %s", watch["id"], type(error).__name__)
        return False
    log.info("Đã báo vé rẻ của theo dõi số %d", watch["id"])
    return True


def check_watch(db, watch, module, send, now):
    """Kiểm giá một theo dõi: hỏi san_ve, lưu vé rẻ nhất, chấm giá, báo nếu đáng mua. Trả kết quả chấm."""
    today = vn_today(now)
    start = max(as_date(watch["date_from"]), today)
    end = as_date(watch["date_to"])
    try:
        raw = module.cheapest(watch["origin"], watch["destination"], start.isoformat(), end.isoformat(),
                              watch["return_from"], watch["return_to"], max_transfers=watch["max_transfers"],
                              limit=ENGINE_LIMIT)
    except Exception as error:  # san_ve hứa không ném lỗi, nhưng vòng nền không dựa vào lời hứa đó.
        log.warning("Không lấy được giá vé: %s", type(error).__name__)
        raw = []
    offers = clean_offers(raw, watch, start, end)
    checked_at = stamp(now)
    history = history_prices(db, watch["id"], stamp(now - timedelta(days=HISTORY_DAYS)), before=checked_at)
    result = score(module, offers, history, watch["max_price"])
    db.execute("BEGIN IMMEDIATE")
    try:
        store(db, watch["id"], checked_at, offers, module)
        db.execute("UPDATE ve_theo_doi SET last_checked = ? WHERE id = ?", (checked_at, watch["id"]))
    except Exception:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")
    best = result["best"] or (offers[0] if offers else None)
    if best is not None:
        best = {**best, "price": _price(best.get("price"))}
    if (send is not None and result["is_deal"] and best is not None
            and (not watch["max_price"] or best["price"] <= watch["max_price"])
            and should_alert(watch, best["price"], now)):
        alert(db, watch, best, result, send, now, booking_url(module, best))
    return result


def tick(db, module, send, now):
    """Một vòng: dừng theo dõi đã qua ngày, dọn giá cũ, kiểm các theo dõi tới hạn. Trả về số của các theo dõi đã kiểm."""
    expire(db, vn_today(now))
    purge(db, now)
    if module is None or not enabled(module):
        return []
    checked = []
    for watch in due(db, now):
        try:
            check_watch(db, watch, module, send, now)
        except Exception as error:
            log.warning("Không kiểm được giá vé của theo dõi số %d: %s", watch["id"], type(error).__name__)
            try:  # Ghi là đã kiểm, để theo dõi lỗi không bị hỏi lại mỗi 5 phút.
                db.execute("UPDATE ve_theo_doi SET last_checked = ? WHERE id = ?", (stamp(now), watch["id"]))
            except sqlite3.Error:
                pass
        checked.append(watch["id"])
    return checked


def loop(db_path, send, stop=None, load=engine, clock=utc_now):
    """Chạy suốt trong serve.py. send(chữ, bàn phím nút) nhắn Telegram, None khi chưa cấu hình (vẫn kiểm giá cho
    trang quản trị, chỉ không báo). Mỗi vòng mở một kết nối SQLite rồi đóng; lỗi gì cũng không làm vòng chết."""
    while not (stop and stop.is_set()):
        try:
            db = sqlite3.connect(db_path, timeout=5, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                tick(db, load(), send, clock())
            finally:
                db.close()
        except Exception as error:
            log.warning("Săn vé gặp lỗi: %s", type(error).__name__)
        if stop is not None:
            if stop.wait(TICK_SECONDS):
                return
        else:
            time.sleep(TICK_SECONDS)


# --- Lệnh Telegram ---


def _number(text):
    return int(text) if re.fullmatch(r"[0-9]{1,9}", text or "") else None


def _best_line(watch, info):
    best = info["best"]
    if not watch["last_checked"]:
        return "Chưa kiểm giá lần nào."
    if best is None:
        return f"Lần kiểm {clock_text(watch['last_checked'])} chưa thấy vé nào."
    parts = [f"Rẻ nhất {money(best['price'])}, đi {day_text(best['depart'], year=False)}"]
    if best.get("return"):
        parts[0] += f" về {day_text(best['return'], year=False)}"
    name = airline_name(best)
    if name:
        parts.append(name)
    if transfers_text(best.get("transfers")):
        parts.append(transfers_text(best.get("transfers")))
    text = ", ".join(parts)
    if info["level"] in ("rat-tot", "tot", "binh-thuong"):
        text += f" ({LEVELS[info['level']].lower()})"
    return f"{text}. Kiểm lúc {clock_text(watch['last_checked'])}."


def list_text(db, now):
    rows = all_watches(db)
    if not rows:
        return "Chưa săn chặng nào.\n" + USAGE
    module = engine()
    today = vn_today(now)
    live = sum(1 for row in rows if row["active"] and row["date_to"] >= today.isoformat())
    lines = [f"Vé đang săn: {live} chặng đang chạy, {len(rows) - live} đang dừng."]
    for row in rows:
        status = "" if row["active"] else (" (đã qua ngày)" if row["date_to"] < today.isoformat() else " (tạm dừng)")
        lines.append(f"{row['id']}. {summary_text(row)}{status}")
        if row["active"]:
            lines.append(f"   {_best_line(row, state(db, row, module))}")
    lines.append(f"Xem link đặt vé: /sanve {rows[0]['id']}. Tạm dừng /dungsan số, chạy lại /chaylai số, bỏ /bove số.")
    if not enabled(module):
        lines.append(NO_ENGINE)
    return "\n".join(lines)


def detail_text(db, watch_id):
    watch = get(db, watch_id)
    if watch is None:
        return f"Không có theo dõi số {watch_id}. Gõ /sanve để xem danh sách."
    info = state(db, watch)
    lines = [f"Theo dõi số {watch['id']}: {summary_text(watch)}"]
    if watch["note"]:
        lines.append(f"Ghi chú: {watch['note']}")
    if not watch["active"]:
        lines.append(f"Đang tạm dừng. Chạy lại: /chaylai {watch['id']}")
    if not info["offers"]:
        lines.append(_best_line(watch, info))
        return "\n".join(lines)
    head = f"Lần kiểm {clock_text(watch['last_checked'])}"
    if info["level"] in LEVELS:
        head += f", mức giá: {LEVELS[info['level']].lower()}"
    lines.append(head + (f". {info['reason']}" if info["reason"] else "."))
    for number, offer in enumerate(info["offers"], start=1):
        text = f"{number}. {money(offer['price'])}, đi {day_text(offer['depart'], weekday=True)}"
        if offer["return"]:
            text += f", về {day_text(offer['return'], weekday=True)}"
        extra = [part for part in (airline_name(offer), transfers_text(offer["transfers"])) if part]
        lines.append(text + (", " + ", ".join(extra) if extra else ""))
        if offer["link"]:
            lines.append(f"   {offer['link']}")
    return "\n".join(lines)


def add_text(db, watch, now):
    if db.execute("SELECT COUNT(*) FROM ve_theo_doi WHERE active = 1").fetchone()[0] >= WATCHES_MAX:
        return f"Đang săn {WATCHES_MAX} chặng, nhiều nhất rồi. Bỏ bớt bằng /bove số rồi thêm lại."
    twin = same_as(db, watch)
    if twin:
        return f"Đã có theo dõi số {twin} cho đúng chặng và ngày này. Xem: /sanve {twin}"
    watch_id = create(db, watch, now)
    lines = [f"Đã thêm theo dõi số {watch_id}: {summary_text(watch)}.",
             "Trang kiểm giá trong vài phút tới rồi 3 giờ một lần, gặp vé rẻ là báo ngay ở đây."]
    # Ba chữ cái lạ vẫn được nhận (sân bay nước ngoài), nhưng nhắc kiểm lại kẻo gõ nhầm.
    unknown = [code for code in (watch["origin"], watch["destination"]) if place(code) == code]
    if unknown:
        lines.append(f"Lưu ý: bảng sân bay chưa có {', '.join(unknown)}. Gõ nhầm thì bỏ bằng /bove {watch_id}.")
    if not enabled():
        lines.append(NO_ENGINE)
    return "\n".join(lines)


def command_sanve(db, rest, now):
    """/sanve: danh sách; /sanve 3: chi tiết; /sanve <chặng> <ngày> <giá>: thêm theo dõi."""
    rest = (rest or "").strip()
    if not rest:
        return list_text(db, now)
    number = _number(rest)
    if number is not None:
        return detail_text(db, number)
    if fold(rest) in ("help", "giup", "?", "huong dan"):
        return USAGE
    watch, error = parse_watch(rest, vn_today(now))
    return error if error else add_text(db, watch, now)


def command_bove(db, rest, now):
    number = _number((rest or "").strip())
    if number is None:
        return "Cách dùng: /bove 3 (số theo dõi, xem bằng /sanve)."
    watch = get(db, number)
    if watch is None or not delete(db, number):
        return f"Không có theo dõi số {number}."
    return f"Đã bỏ theo dõi số {number}: {route_text(watch)}, {dates_text(watch)}."


def command_dungsan(db, rest, now):
    number = _number((rest or "").strip())
    if number is None:
        return "Cách dùng: /dungsan 3 (số theo dõi, xem bằng /sanve)."
    watch = get(db, number)
    if watch is None:
        return f"Không có theo dõi số {number}."
    if not watch["active"]:
        return f"Theo dõi số {number} đang tạm dừng rồi. Chạy lại: /chaylai {number}"
    set_active(db, number, False)
    return f"Đã tạm dừng theo dõi số {number}: {route_text(watch)}. Chạy lại: /chaylai {number}"


def command_chaylai(db, rest, now):
    number = _number((rest or "").strip())
    if number is None:
        return "Cách dùng: /chaylai 3 (số theo dõi, xem bằng /sanve)."
    watch = get(db, number)
    if watch is None:
        return f"Không có theo dõi số {number}."
    if watch["date_to"] < vn_today(now).isoformat():
        return f"Theo dõi số {number} đã qua hết ngày đi. Sửa ngày ở /admin/san-ve/{number} hay thêm chặng mới."
    if watch["active"]:
        return f"Theo dõi số {number} vẫn đang chạy."
    set_active(db, number, True)
    return f"Đã chạy lại theo dõi số {number}: {route_text(watch)}. Trang kiểm giá trong vài phút tới."


def command_vere(db, rest, now):
    """/vere HAN: những nơi bay rẻ nhất từ một thành phố (giá lưu sẵn hôm nay)."""
    text = fold(rest or "").strip()
    code = resolve(text) if text else None
    if not code:
        return "Cách dùng: /vere HAN hoặc /vere ha noi (thành phố hay mã sân bay nơi đi)."
    module = engine()
    if not enabled(module):
        return NO_ENGINE
    try:
        raw = module.popular_from(code, limit=30)
    except Exception as error:
        log.warning("Không lấy được vé rẻ từ %s: %s", code, type(error).__name__)
        raw = []
    cheapest = {}
    for offer in raw if isinstance(raw, (list, tuple)) else []:
        if not isinstance(offer, dict):
            continue
        price = _price(offer.get("price"))
        target = offer.get("destination")
        if price is None or not isinstance(target, str) or not IATA.fullmatch(target):
            continue
        if target not in cheapest or price < cheapest[target]["price"]:
            cheapest[target] = {**offer, "price": price}
    if not cheapest:
        return f"Chưa có giá vé nào từ {place(code)} trong dữ liệu lưu sẵn hôm nay. Thử lại sau nhé."
    items = sorted(cheapest.values(), key=lambda offer: offer["price"])[:CHEAP_FROM_MAX]
    lines = [f"Bay rẻ từ {place(code)} (giá lưu sẵn, có thể đã đổi):"]
    for number, offer in enumerate(items, start=1):
        text = f"{number}. {place(offer['destination'])}: {money(offer['price'])}"
        depart = as_date(offer.get("depart")) if isinstance(offer.get("depart"), str) else None
        if depart:
            text += f", đi {depart:%d/%m}"
            back = as_date(offer.get("return")) if isinstance(offer.get("return"), str) else None
            if back:
                text += f" về {back:%d/%m}"
        extra = [part for part in (airline_name(offer), transfers_text(offer.get("transfers"))) if part]
        lines.append(text + (", " + ", ".join(extra) if extra else ""))
    first = items[0]
    lines.append(f"Săn một chặng: /sanve {code} {first['destination']} "
                 f"{vn_today(now).month}/{vn_today(now).year} 1tr5")
    return "\n".join(lines)


def commands():
    """Lệnh thêm cho bot (bangtin.handle), dạng {tên: hàm(db, phần sau lệnh, giờ)}."""
    return {"sanve": command_sanve, "bove": command_bove, "dungsan": command_dungsan, "chaylai": command_chaylai,
            "vere": command_vere}


def button(db, data):
    """Nút dưới tin báo vé rẻ: "dung:3" tạm dừng, "bo:3" bỏ theo dõi số 3. bangtin.handle_button đã kiểm người bấm
    là chủ trang trước khi gọi tới đây. Trả câu trả lời hiện trên Telegram."""
    match = re.fullmatch(r"(dung|bo):([0-9]{1,9})", str(data or ""))
    if not match:
        return "Nút này không còn dùng được."
    number = int(match.group(2))
    watch = get(db, number)
    if watch is None:
        return f"Không còn theo dõi số {number}."
    if match.group(1) == "bo":
        delete(db, number)
        return f"Đã bỏ theo dõi số {number}."
    if not watch["active"]:
        return f"Theo dõi số {number} đang tạm dừng rồi. Chạy lại: /chaylai {number}"
    set_active(db, number, False)
    return f"Đã tạm dừng theo dõi số {number}. Chạy lại: /chaylai {number}"


# --- Bản tin 7 giờ sáng ---


def brief_lines(db, now):
    """Mục "Vé đang săn" cho bản tin sáng: giá rẻ nhất của mỗi chặng đang chạy, vé đáng mua có đánh dấu.
    Không có chặng nào đang chạy thì rỗng (bản tin không có mục này)."""
    rows = running(db, vn_today(now))
    if not rows:
        return []
    module = engine()
    lines = ["Vé đang săn:"]
    for row in rows[:BRIEF_MAX]:
        info = state(db, row, module)
        best = info["best"]
        text = f"- {route_text(row, short=True)} ({range_text(row['date_from'], row['date_to'])})"
        if best:
            text += f": {money(best['price'])}, đi {day_text(best['depart'], year=False)}"
            if info["is_deal"]:
                text += ". Đáng mua!"
        else:
            text += ": chưa có giá"
        lines.append(text)
    if len(rows) > BRIEF_MAX:
        lines.append(f"... và {len(rows) - BRIEF_MAX} chặng nữa, xem bằng /sanve.")
    if not enabled(module):
        lines.append("Chưa kiểm giá được: thiếu TRAVELPAYOUTS_TOKEN trong .env.")
    return lines


# --- Trang /admin/san-ve ---


def watch_view(db, watch, today, module=None):
    """Một theo dõi cho bảng ở trang quản trị: chữ đã soạn sẵn, mức giá, trạng thái."""
    info = state(db, watch, module)
    if watch["active"]:
        status, status_text = "chay", "Đang chạy"
    elif watch["date_to"] < today.isoformat():
        status, status_text = "het", "Đã qua ngày"
    else:
        status, status_text = "dung", "Tạm dừng"
    best = info["best"]
    return {
        "id": watch["id"], "row": watch, "route": route_text(watch), "origin": place(watch["origin"]),
        "destination": place(watch["destination"]), "dates": dates_text(watch),
        "max_price": money(watch["max_price"]) if watch["max_price"] else "",
        "transfers": limit_text(watch["max_transfers"]), "note": watch["note"],
        "status": status, "status_text": status_text,
        "best": None if best is None else {
            "price": money(best["price"]), "depart": day_text(best["depart"], weekday=True),
            "depart_iso": best["depart"] if isinstance(best["depart"], str) else "",
            "return": day_text(best["return"], weekday=True) if best["return"] else "",
            "airline": airline_name(best), "transfers": transfers_text(best["transfers"]), "link": best["link"],
        },
        "level": info["level"], "level_text": LEVELS.get(info["level"], ""), "reason": info["reason"],
        "is_deal": info["is_deal"],
        "checked": clock_text(watch["last_checked"]) if watch["last_checked"] else "",
        "alerted": (f"{money(watch['last_alert_price'])} lúc {clock_text(watch['last_alert_at'])}"
                    if watch["last_alert_price"] and watch["last_alert_at"] else ""),
        "offers": [{
            "price": money(offer["price"]), "depart": day_text(offer["depart"], weekday=True),
            "return": day_text(offer["return"], weekday=True) if offer["return"] else "",
            "airline": airline_name(offer), "transfers": transfers_text(offer["transfers"]), "link": offer["link"],
        } for offer in info["offers"]],
    }


def chart(db, watch, now):
    """Biểu đồ giá rẻ nhất mỗi ngày (bieu_do.py, SVG dựng sẵn), kèm đường giá trần nếu có. Ít hơn 2 ngày thì None."""
    import bieu_do

    lows = daily_lows(db, watch["id"], now)
    if len(lows) < 2:
        return None
    series = ["Rẻ nhất trong ngày"]
    rows = []
    for day, price in lows:
        values = [round(price / 1000)]
        if watch["max_price"]:
            values.append(round(watch["max_price"] / 1000))
        rows.append((f"{day:%d/%m}", values))
    if watch["max_price"]:
        series.append("Giá trần của bạn")
    figure = {"kind": "duong", "title": f"Giá vé {route_text(watch)}", "unit": "nghìn đồng",
              "source": "giá lưu sẵn của nguồn vé, mỗi ngày lấy lần kiểm rẻ nhất", "x_name": "Ngày kiểm",
              "series": series, "rows": rows, "places": [0] * len(series)}
    return bieu_do.figure(figure, f"sv{watch['id']}")
