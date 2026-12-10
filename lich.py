"""Lịch sự kiện (/lich): cổ tức, chốt quyền, đại hội cổ đông của các mã đang theo dõi, và các mốc vĩ mô.

Phần doanh nghiệp lấy từ VNDirect (api-finfo, mục events), cùng loại API công khai không chính thức co_phieu.py dùng.
Một lần gọi cho mọi mã (q=code:A,B,C), giữ trong bộ nhớ 12 tiếng qua co_phieu._cached, nên có giới hạn số lần gọi
và MARKET_ENABLED=0 (kiểm thử, chạy thử) thì không gọi mạng. Chỉ gửi mã cổ phiếu và khoảng ngày, không gửi gì về khách.

Ý nghĩa các ngày của VNDirect, đã đối chiếu với thông báo của doanh nghiệp (VNM tạm ứng cổ tức đợt 1/2026,
FPT thưởng cổ phiếu 9/2026):
- effectiveDate: ngày giao dịch không hưởng quyền (GDKHQ). Ngày đăng ký cuối cùng là ngày làm việc liền sau.
- Cổ tức tiền (DIVIDEND): expiredDate là ngày trả tiền. Cổ tức cổ phiếu, cổ phiếu thưởng: expiredDate là ngày đăng ký cuối cùng.
- Họp đại hội (MEETING): effectiveDate là ngày họp. Chốt quyền dự họp (meetingRight): expiredDate là ngày họp.

Phần vĩ mô (Fed họp, Việt Nam công bố CPI...) do chủ trang nhập ở /admin/lich, bảng macro_events.
Lần đầu chạy, bảng được gieo SEED: các ngày đã đối chiếu với nguồn chính thức, có ghi nguồn từng dòng.
"""
import re
from datetime import date, timedelta
from urllib.parse import urlsplit

import am_lich
import co_phieu
from market import vn_number

WINDOW_DAYS = 60
BRIEF_DAYS = 7
# Lấy lùi để còn thấy ngày trả cổ tức, hạn đăng ký mua của các đợt đã qua ngày GDKHQ.
LOOKBACK_DAYS = 120
AHEAD_DAYS = 75
CODES_MAX = 100
EVENTS_MAX = 2000
NOTE_MAX = 220
TITLE_MAX = 120
MACRO_NOTE_MAX = 300
SOURCE_MAX = 120
LINK_MAX = 500
SPAN_MAX_DAYS = 14
BRIEF_ITEMS = 10
OLDEST_DAYS = 400
FARTHEST_DAYS = 3 * 366
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
WEEKDAYS_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
EM_DASH = "\u2014"  # Dấu gạch dài, viết bằng mã để chính file này không chứa nó.

SCHEMA = """
CREATE TABLE IF NOT EXISTS macro_events (
    id INTEGER PRIMARY KEY,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS macro_events_by_day ON macro_events (starts_on);
"""

# Nhóm sự kiện, mỗi nhóm một màu trên trang (lớp CSS lich-<nhóm>).
GROUPS = {
    "vi-mo": "Vĩ mô",
    "co-tuc": "Cổ tức, cổ phiếu thưởng",
    "dai-hoi": "Đại hội, lấy ý kiến cổ đông",
    "phat-hanh": "Phát hành, niêm yết thêm",
    "canh-bao": "Cảnh báo, huỷ niêm yết",
}
# Loại sự kiện của VNDirect (trường type): (tên, nhóm). Loại khác (nhắc nhở, ký quỹ, dự kiến...) không hiện.
KINDS = {
    "DIVIDEND": ("Cổ tức tiền mặt", "co-tuc"),
    "STOCKDIV": ("Cổ tức bằng cổ phiếu", "co-tuc"),
    "KINDDIV": ("Cổ phiếu thưởng", "co-tuc"),
    "ADPAYDATE": ("Đổi ngày trả cổ tức", "co-tuc"),
    "MEETING": ("Đại hội cổ đông", "dai-hoi"),
    "meetingRight": ("Chốt quyền dự đại hội cổ đông", "dai-hoi"),
    "POLL": ("Lấy ý kiến cổ đông bằng văn bản", "dai-hoi"),
    "ISSUE": ("Quyền mua cổ phiếu phát hành thêm", "phat-hanh"),
    "CONVERT": ("Chuyển trái phiếu thành cổ phiếu", "phat-hanh"),
    "LISTED": ("Cổ phiếu niêm yết thêm được giao dịch", "phat-hanh"),
    "listedHose": ("Chào sàn HOSE", "phat-hanh"),
    "listedHnx": ("Chào sàn HNX", "phat-hanh"),
    "listedUpcom": ("Lên UPCOM", "phat-hanh"),
    "lastTradeHose": ("Phiên giao dịch cuối trên HOSE", "canh-bao"),
    "lastTradeHnx": ("Phiên giao dịch cuối trên HNX", "canh-bao"),
    "lastTradeUpcom": ("Phiên giao dịch cuối trên UPCOM", "canh-bao"),
    "delistedHose": ("Huỷ niêm yết trên HOSE", "canh-bao"),
    "delistedHnx": ("Huỷ niêm yết trên HNX", "canh-bao"),
    "delistedUpcom": ("Huỷ đăng ký giao dịch trên UPCOM", "canh-bao"),
    "suspend": ("Tạm ngừng giao dịch", "canh-bao"),
    "halt": ("Vào diện hạn chế giao dịch", "canh-bao"),
    "control": ("Vào diện kiểm soát", "canh-bao"),
    "alert": ("Vào diện cảnh báo", "canh-bao"),
}
EX_DATE = "GDKHQ"

FED_PAGE = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FED = "Cục Dự trữ Liên bang Mỹ (Fed)"
CPI_RULE = "https://baochinhphu.vn/chinh-phu-thay-doi-lich-pho-bien-mot-so-thong-tin-thong-ke-quan-trong-102260114171529601.htm"
CPI = "Cục Thống kê, theo Nghị định 13/2026/NĐ-CP"
FOMC = "Fed họp chính sách tiền tệ (FOMC)"
FED_TENTATIVE = "Fed ghi lịch năm 2027 là dự kiến, mỗi kỳ được chốt ở kỳ họp ngay trước đó."
# Gieo một lần khi bảng còn trống. Đối chiếu ngày 16/11/2026:
# - Lịch FOMC: trang chính thức của Fed (FED_PAGE, cập nhật 12/11/2026). Dấu * của Fed: kỳ có dự báo kinh tế (SEP).
# - CPI: Nghị định 13/2026/NĐ-CP (ban hành 13/1/2026, hiệu lực 10/4/2026) đưa ngày công bố CPI và báo cáo kinh tế,
#   xã hội về ngày 03 của tháng sau kỳ báo cáo; GDP quý IV và ước tính cả năm lần 2 công bố ngày 03/01 năm sau.
#   Nguồn: Báo Điện tử Chính phủ (CPI_RULE) và tin của Cục Thống kê (nso.gov.vn, 5/2026). Cục Thống kê đã đăng CPI
#   đúng ngày 03 các tháng 5 đến 11/2026, kể cả khi ngày 03 rơi vào Chủ nhật (3/5/2026).
SEED = (
    ("2026-12-03", "", "Cục Thống kê công bố CPI tháng 11/2026",
     "Cùng ngày có báo cáo tình hình kinh tế, xã hội tháng 11.", CPI, CPI_RULE),
    ("2026-12-08", "2026-12-09", FOMC, "Kỳ họp có công bố dự báo kinh tế (SEP).", FED, FED_PAGE),
    ("2027-01-03", "", "Cục Thống kê công bố CPI tháng 12 và cả năm 2026",
     "Cùng ngày có báo cáo kinh tế, xã hội năm 2026 và GDP ước tính quý IV, cả năm 2026.", CPI, CPI_RULE),
    ("2027-01-26", "2027-01-27", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-02-03", "", "Cục Thống kê công bố CPI tháng 1/2027",
     "Cùng ngày có báo cáo tình hình kinh tế, xã hội tháng 1.", CPI, CPI_RULE),
    ("2027-03-03", "", "Cục Thống kê công bố CPI tháng 2/2027",
     "Cùng ngày có báo cáo tình hình kinh tế, xã hội tháng 2.", CPI, CPI_RULE),
    ("2027-03-16", "2027-03-17", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-04-27", "2027-04-28", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-06-08", "2027-06-09", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-07-27", "2027-07-28", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-09-14", "2027-09-15", FOMC, FED_TENTATIVE, FED, FED_PAGE),
    ("2027-10-26", "2027-10-27", FOMC, "Fed ghi đây là kỳ họp về chiến lược chính sách tiền tệ. " + FED_TENTATIVE,
     FED, FED_PAGE),
    ("2027-11-16", "2027-11-17", FOMC, FED_TENTATIVE, FED, FED_PAGE),
)
SEEDED = "lich_da_gieo"


# --- Lịch vĩ mô (bảng macro_events) ---


def seed(db, stamp):
    """Gieo SEED một lần, khi bảng còn trống. Ghi nhớ đã gieo, để bạn xoá hết thì lịch không tự hiện lại."""
    if db.execute("SELECT 1 FROM settings WHERE key = ?", (SEEDED,)).fetchone():
        return 0
    added = 0
    if not db.execute("SELECT 1 FROM macro_events LIMIT 1").fetchone():
        db.executemany(
            "INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [row + (stamp,) for row in SEED],
        )
        added = len(SEED)
    db.execute("INSERT INTO settings (key, value) VALUES (?, '1') ON CONFLICT (key) DO NOTHING", (SEEDED,))
    return added


def _one_line(text, limit):
    text = " ".join(re.sub(rf"\s*{EM_DASH}\s*", ", ", str(text or "")).split())
    return text[:limit]


def _day(text):
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def check_event(form, today):
    """Một dòng lịch vĩ mô từ ô nhập ở /admin/lich. Trả về (dòng, None) hoặc (None, lỗi bằng tiếng Việt)."""
    starts, ends = _day(form.get("starts_on", "")), _day(form.get("ends_on", ""))
    title = _one_line(form.get("title"), TITLE_MAX + 1)
    note = _one_line(form.get("note"), MACRO_NOTE_MAX + 1)
    source = _one_line(form.get("source"), SOURCE_MAX + 1)
    link = (form.get("link") or "").strip()
    if starts is None:
        return None, "Ngày bắt đầu chưa đúng."
    if not today - timedelta(days=OLDEST_DAYS) <= starts <= today + timedelta(days=FARTHEST_DAYS):
        return None, "Ngày bắt đầu phải trong khoảng một năm trước tới ba năm tới."
    if form.get("ends_on") and (ends is None or not starts <= ends <= starts + timedelta(days=SPAN_MAX_DAYS)):
        return None, f"Ngày kết thúc phải từ ngày bắt đầu tới {SPAN_MAX_DAYS} ngày sau đó."
    if not title:
        return None, "Thiếu tên sự kiện."
    if len(title) > TITLE_MAX or len(note) > MACRO_NOTE_MAX or len(source) > SOURCE_MAX or len(link) > LINK_MAX:
        return None, "Có ô dài quá giới hạn."
    if link:
        parts = urlsplit(link)
        if parts.scheme not in ("http", "https") or not parts.hostname or any(char.isspace() for char in link):
            return None, "Link nguồn phải bắt đầu bằng http:// hay https://."
    return {"starts_on": starts.isoformat(), "ends_on": ends.isoformat() if ends and ends != starts else "",
            "title": title, "note": note, "source": source, "link": link}, None


def macro_rows(db, start, end):
    """Sự kiện vĩ mô còn diễn ra từ ngày start tới ngày end (sự kiện nhiều ngày đang dở cũng tính)."""
    return db.execute(
        "SELECT * FROM macro_events WHERE starts_on <= ? AND (CASE WHEN ends_on != '' THEN ends_on ELSE starts_on END) >= ? "
        "ORDER BY starts_on, id", (end.isoformat(), start.isoformat()),
    ).fetchall()


def span_text(starts, ends):
    """ "8 đến 9/12", "30/11 đến 1/12/2026". Sự kiện một ngày thì chuỗi rỗng."""
    if not ends or ends == starts:
        return ""
    if starts.year != ends.year:
        return f"{starts:%d/%m/%Y} đến {ends:%d/%m/%Y}"
    if starts.month != ends.month:
        return f"{starts.day}/{starts.month} đến {ends.day}/{ends.month}"
    return f"{starts.day} đến {ends.day}/{ends.month}"


# --- Sự kiện doanh nghiệp từ VNDirect ---


def _number(value):
    return co_phieu._number(value)


def _ratio(value):
    text = vn_number(value, 2)
    return text[:-3] if text.endswith(",00") else text.rstrip("0")


def _clean_note(text):
    """Ghi chú của VNDirect viết tắt nhiều. Đổi vài chữ cho dễ đọc, ngày ISO thành ngày kiểu Việt Nam."""
    text = _one_line(text, 600).rstrip(";,. ")
    text = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\3/\2/\1", text)
    text = re.sub(r"\b\d{1,3}(?:,\d{3})+\b", lambda match: match.group(0).replace(",", "."), text)
    text = re.sub(r"\b(\d{4,})(?= ?(?:đ|đồng)\b)", lambda match: vn_number(int(match.group(1)), 0), text)
    for short, full in ((r"\bđ/cp\b", "đồng/cổ phiếu"), (r"(?<=\d) ?(?:cp|CP)\b", " cổ phiếu"),
                        (r"\bCĐHH\b", "cổ đông hiện hữu"), (r"\bCBCNV\b", "người lao động"),
                        (r"\bĐHĐCĐ\b", "Đại hội đồng cổ đông"), (r"\bĐHCĐ\b", "Đại hội cổ đông"),
                        (r"\bV/v\s*:?\s*", "Về việc: ")):
        text = re.sub(short, full, text)
    return text[:NOTE_MAX] + ("..." if len(text) > NOTE_MAX else "")


def parse_events(data):
    """Các sự kiện VNDirect trả về, đã lọc dữ liệu lạ. Dữ liệu sai dạng thì None (để giữ số cũ, thử lại sau)."""
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None
    events, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or row.get("locale", "VN") != "VN" or row.get("type") not in KINDS:
            continue
        code, day = row.get("code"), _day(row.get("effectiveDate"))
        if not isinstance(code, str) or not co_phieu.CODE.fullmatch(code) or day is None:
            continue
        key = (code, row["type"], day, row.get("note"))
        if key in seen:
            continue
        seen.add(key)
        events.append({
            "code": code, "type": row["type"], "day": day, "end": _day(row.get("expiredDate")),
            "note": _clean_note(row.get("note")),
            "dividend": _number(row.get("dividend")), "ratio": _number(row.get("ratio")),
            "shares": _number(row.get("numberOfShares")), "period": _number(row.get("divPeriod")),
            "year": _number(row.get("divYear")),
            "trade": (_day(row.get("tradingStartDate")), _day(row.get("tradingEndDate"))),
            "register": (_day(row.get("registerStartDate")), _day(row.get("registerEndDate"))),
        })
    return events


def _fetch(codes, today):
    start, end = today - timedelta(days=LOOKBACK_DAYS), today + timedelta(days=AHEAD_DAYS)
    return parse_events(co_phieu._finfo(
        "events", q=f"code:{','.join(codes)}~locale:VN~effectiveDate:gte:{start.isoformat()}"
                    f"~effectiveDate:lte:{end.isoformat()}",
        sort="effectiveDate:asc", size=EVENTS_MAX,
    ))


def corporate(codes, today):
    """Sự kiện của các mã, lấy chung một lần. None nếu chưa lấy được (hoặc MARKET_ENABLED=0)."""
    codes = sorted({code for code in codes if isinstance(code, str) and co_phieu.CODE.fullmatch(code)})[:CODES_MAX]
    if not codes:
        return []
    # Khoá có chữ "lich:" để không trùng với khoá ("events", mã) nếu trang từng mã cũng lấy sự kiện.
    return co_phieu._cached(("events", "lich:" + ",".join(codes)), lambda: _fetch(codes, today))


def _when(day):
    return day.strftime("%d/%m/%Y") if day else ""


def _item(day, event, title=None, role="", detail="", short=""):
    name, group = KINDS[event["type"]]
    title = title or name
    brief = f"{event['code']}: {title}" + (f" ({role})" if role else "") + (f", {short}" if short else "")
    return {"day": day, "code": event["code"], "group": group, "title": title, "role": role,
            "detail": detail, "brief": brief, "source": "", "link": ""}


def _items(event):
    """Một sự kiện của VNDirect thành một hay hai dòng lịch (ví dụ ngày GDKHQ và ngày trả tiền cổ tức)."""
    kind, day, end, note = event["type"], event["day"], event["end"], event["note"]
    if kind == "DIVIDEND":
        amount = f"{vn_number(event['dividend'], 0)} đồng/cổ phiếu" if event["dividend"] else ""
        batch = (f"đợt {int(event['period'])}/{int(event['year'])}" if event["period"] and event["year"]
                 else f"năm {int(event['year'])}" if event["year"] else "")
        about = ", ".join(part for part in (amount, batch) if part) or note
        paid = f"Trả tiền ngày {_when(end)}." if end and end > day else ""
        items = [_item(day, event, role=EX_DATE, detail=f"{about}. {paid}".strip(), short=amount)]
        if end and end > day:
            items.append(_item(end, event, title="Trả cổ tức tiền mặt", role="Ngày trả tiền", detail=about, short=amount))
        return items
    if kind in ("STOCKDIV", "KINDDIV"):
        ratio = f"tỷ lệ 100:{_ratio(event['ratio'])}" if event["ratio"] else ""
        record = f"Ngày đăng ký cuối cùng {_when(end)}." if end and end > day else ""
        about = (f"Có 100 cổ phiếu được nhận thêm {_ratio(event['ratio'])} cổ phiếu." if event["ratio"] else note)
        return [_item(day, event, role=EX_DATE, detail=f"{about} {record}".strip(), short=ratio)]
    if kind == "ISSUE":
        (trade_from, trade_to), (register_from, register_to) = event["trade"], event["register"]
        windows = []
        if trade_from and trade_to:
            windows.append(f"Chuyển nhượng quyền {_when(trade_from)} đến {_when(trade_to)}.")
        if register_from and register_to:
            windows.append(f"Đăng ký, nộp tiền mua {_when(register_from)} đến {_when(register_to)}.")
        items = [_item(day, event, role=EX_DATE, detail=" ".join([note + "." if note else ""] + windows).strip())]
        if register_to and register_to > day:
            items.append(_item(register_to, event, title="Hạn cuối đăng ký mua cổ phiếu phát hành thêm",
                               role="Hạn chót", detail=note))
        return items
    if kind == "meetingRight":
        meeting = f"Họp ngày {_when(end)}." if end and end > day else ""
        return [_item(day, event, role=EX_DATE, detail=f"{note}. {meeting}".strip(". ") + ("." if meeting else ""))]
    if kind == "ADPAYDATE":
        return [_item(end or day, event, role="Ngày trả tiền mới" if end else "", detail=note)]
    if kind == "LISTED":
        shares = event["shares"]
        if shares is None or shares <= 0:
            return []  # Số âm là chứng chỉ quỹ ETF được mua lại, không phải cổ phiếu mới.
        return [_item(day, event, role="Ngày giao dịch", detail=f"{vn_number(shares, 0)} cổ phiếu.",
                      short=f"{vn_number(shares, 0)} cổ phiếu")]
    return [_item(day, event, role="Ngày họp" if kind == "MEETING" else "", detail=note)]


def entries(events, today, days=WINDOW_DAYS, codes=None):
    """Các dòng lịch từ hôm nay tới days ngày sau, chỉ của các mã trong codes (None là mọi mã)."""
    last = today + timedelta(days=days)
    found, seen = [], set()
    for event in events or ():
        if codes is not None and event["code"] not in codes:
            continue
        for item in _items(event):
            key = (item["day"], item["code"], item["title"], item["detail"])
            if today <= item["day"] <= last and key not in seen:
                seen.add(key)
                found.append(item)
    return found


# --- Gom lại theo ngày cho trang và bản tin ---


def macro_item(row, today):
    starts, ends = date.fromisoformat(row["starts_on"]), _day(row["ends_on"])
    span = span_text(starts, ends)
    title = row["title"]
    return {"day": max(starts, today), "code": "", "group": "vi-mo", "title": title, "role": span,
            "detail": row["note"], "brief": title + (f", {span}" if span else ""),
            "source": row["source"], "link": row["link"]}


def calendar(items, macro, today):
    """Các ngày có sự kiện, gần trước: [{day, iso, weekday, date, relative, events}]. Vĩ mô đứng đầu mỗi ngày."""
    days = {}
    for item in [macro_item(row, today) for row in macro] + list(items):
        days.setdefault(item["day"], []).append(item)
    groups = []
    for day in sorted(days):
        delta = (day - today).days
        relative = "Hôm nay" if delta == 0 else "Ngày mai" if delta == 1 else f"Còn {delta} ngày"
        events = sorted(days[day], key=lambda item: (item["group"] != "vi-mo", item["code"], item["title"]))
        groups.append({"day": day, "iso": day.isoformat(), "weekday": WEEKDAYS[day.weekday()],
                       "date": day.strftime("%d/%m/%Y"), "relative": relative, "today": delta == 0, "events": events})
    return groups


def grid(groups, today, days=WINDOW_DAYS):
    """Ô lịch theo tuần (thứ Hai đầu hàng) từ tuần này tới hết khoảng days ngày, để nhìn nhanh ngày nào có sự kiện."""
    marked = {group["day"]: group for group in groups}
    start = today - timedelta(days=today.weekday())
    last = today + timedelta(days=days)
    end = last + timedelta(days=6 - last.weekday())
    weeks, week = [], []
    day = start
    while day <= end:
        group = marked.get(day)
        week.append({
            "day": day, "iso": day.isoformat(), "number": day.day, "in_range": today <= day <= last,
            "today": day == today,
            "month": f"Th{day.month}" if day.day == 1 or day == start else "",
            "count": len(group["events"]) if group else 0,
            "groups": list(dict.fromkeys(item["group"] for item in group["events"]))[:3] if group else [],
            "label": f"{day:%d/%m}: {len(group['events'])} sự kiện" if group else "",
            "moon": am_lich.moon_mark(day),  # Mùng 1, rằm (lịch âm, /lich-am).
        })
        if len(week) == 7:
            weeks.append(week)
            week = []
        day += timedelta(days=1)
    return weeks


def brief_lines(groups, corporate_ok, site_url, limit=BRIEF_ITEMS):
    """Mục ngắn cho bản tin 7 giờ sáng."""
    items = [(group["day"], item) for group in groups for item in group["events"]]
    missing = "" if corporate_ok else " (chưa lấy được lịch doanh nghiệp từ VNDirect)"
    if not items:
        return [f"Lịch {BRIEF_DAYS} ngày tới{missing}: không có sự kiện nào."]
    lines = [f"Lịch {BRIEF_DAYS} ngày tới{missing}:"]
    for day, item in items[:limit]:
        lines.append(f"- {WEEKDAYS_SHORT[day.weekday()]} {day:%d/%m}: {item['brief']}")
    if len(items) > limit:
        lines.append(f"- và {len(items) - limit} sự kiện khác: {site_url}/lich")
    return lines


# --- Mốc vĩ mô: sắp tới (trang Thị trường, Bảng vĩ mô), vừa qua kèm bài phân tích, file lịch .ics ---

UPCOMING_SHOWN = 3
UPCOMING_DAYS = 400
RECENT_DAYS = 30
# Bài phân tích viết về một mốc thường ra trong tuần sau đó (bài cập nhật nhanh ngay hôm sau, bài tuần cuối tuần).
POST_AFTER_DAYS = 7
POSTS_PER_EVENT = 2
# Mốc nào nhận bài nào: chữ trong tên mốc -> (khoá ở /lich/phan-ung, chữ cần có trong tên, tóm tắt hay thẻ của bài).
TOPICS = (("FOMC", "fomc", ("fed", "fomc")), ("Fed", "fomc", ("fed", "fomc")), ("CPI", "cpi", ("cpi", "lạm phát")))
ICS_PAST_DAYS = 60
ICS_AHEAD_DAYS = 800


def _topic(title):
    return next(((key, words) for mark, key, words in TOPICS if mark in title), ("", ()))


def countdown(starts, ends, today):
    if starts <= today <= (ends or starts):
        return "Đang diễn ra" if ends and ends != starts else "Hôm nay"
    delta = (starts - today).days
    return "Ngày mai" if delta == 1 else f"Còn {delta} ngày"


def upcoming(db, today, count=UPCOMING_SHOWN):
    """Vài mốc vĩ mô gần nhất từ hôm nay (kể cả mốc đang diễn ra), cho dải "Mốc vĩ mô sắp tới"."""
    found = []
    for row in macro_rows(db, today, today + timedelta(days=UPCOMING_DAYS))[:count]:
        starts, ends = date.fromisoformat(row["starts_on"]), _day(row["ends_on"])
        found.append({"title": row["title"], "iso": row["starts_on"], "when": span_text(starts, ends) or f"{starts:%d/%m/%Y}",
                      "left": countdown(starts, ends, today), "soon": (starts - today).days <= 7,
                      "topic": _topic(row["title"])[0]})
    return found


def _mentions(post, words):
    text = " ".join([post.get("title", ""), post.get("summary", ""), " ".join(post.get("tags") or [])]).lower()
    return any(word in text for word in words)


def recent(db, today, posts, days=RECENT_DAYS):
    """Mốc vĩ mô đã xong trong days ngày qua, mới trước, kèm bài phân tích viết ngay sau đó (cùng chủ đề)."""
    rows = db.execute(
        "SELECT * FROM macro_events WHERE (CASE WHEN ends_on != '' THEN ends_on ELSE starts_on END) BETWEEN ? AND ? "
        "ORDER BY starts_on DESC, id DESC", ((today - timedelta(days=days)).isoformat(), (today - timedelta(days=1)).isoformat()),
    ).fetchall()
    found = []
    for row in rows:
        starts, ends = date.fromisoformat(row["starts_on"]), _day(row["ends_on"])
        last = ends or starts
        topic, words = _topic(row["title"])
        linked = [post for post in posts if words and last <= post["date"] <= last + timedelta(days=POST_AFTER_DAYS)
                  and _mentions(post, words)]
        linked.sort(key=lambda post: (post["date"], post["slug"]))
        found.append({"title": row["title"], "when": span_text(starts, ends) or f"{starts:%d/%m/%Y}",
                      "ago": "Hôm qua" if (today - last).days == 1 else f"{(today - last).days} ngày trước",
                      "topic": topic, "posts": linked[:POSTS_PER_EVENT], "source": row["source"], "link": row["link"]})
    return found


def _ics_text(text):
    text = str(text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _fold(line):
    """Dòng iCalendar tối đa 75 byte (RFC 5545 mục 3.1); dòng nối bắt đầu bằng một dấu cách. Không cắt giữa chữ UTF-8."""
    out, current = [], ""
    for char in line:
        limit = 75 if not out else 74
        if len((current + char).encode("utf-8")) > limit:
            out.append(current)
            current = char
        else:
            current += char
    out.append(current)
    return "\r\n ".join(out)


def ics(db, today, site_url, stamp):
    """File lịch .ics (cả ngày) các mốc vĩ mô từ ICS_PAST_DAYS ngày trước tới ICS_AHEAD_DAYS ngày sau.
    Thêm vào Google Calendar, Apple Calendar bằng địa chỉ này thì lịch tự cập nhật khi chủ trang sửa ở /admin/lich."""
    rows = macro_rows(db, today - timedelta(days=ICS_PAST_DAYS), today + timedelta(days=ICS_AHEAD_DAYS))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//hoangphucle.com//Lich vi mo//VI", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:Lịch vĩ mô · hoangphucle.com", "X-WR-TIMEZONE:Asia/Ho_Chi_Minh",
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    for row in rows:
        starts, ends = date.fromisoformat(row["starts_on"]), _day(row["ends_on"]) or date.fromisoformat(row["starts_on"])
        about = " ".join(part for part in (row["note"], f"Nguồn: {row['source']}." if row["source"] else "") if part)
        lines += ["BEGIN:VEVENT", f"UID:vi-mo-{row['id']}@hoangphucle.com", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{starts:%Y%m%d}", f"DTEND;VALUE=DATE:{ends + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{_ics_text(row['title'])}", "TRANSP:TRANSPARENT"]
        if about:
            lines.append(f"DESCRIPTION:{_ics_text(about + ' Xem thêm: ' + site_url + '/lich')}")
        if row["link"]:
            lines.append(f"URL:{_ics_text(row['link'])}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
