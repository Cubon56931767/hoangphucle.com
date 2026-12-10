"""Thị trường dự đoán đang cược gì cho các kỳ họp tới của Fed, lấy từ Polymarket (API đọc công khai, không cần mã).

Mỗi kỳ họp là một nhóm câu hỏi có/không ("Fed giảm 0,25 điểm % sau kỳ họp tháng 12?"). Giá của cửa "Có" (0 tới 1)
là tỉ lệ người cược đang nghĩ. Các câu trong một kỳ được cược riêng nên cộng lại có thể lệch 100% vài điểm.
Polymarket là sàn cược bằng tiền mã hoá: trang chỉ hiện con số, không dẫn link mời cược. Đây là điều đám đông
đang nghĩ, không phải dự báo của mình và không phải lời khuyên đầu tư.
"""
import json
import re
from datetime import datetime, timezone

import nguon_ngoai

SEARCH_URL = "https://gamma-api.polymarket.com/public-search?q=fed%20decision&limit_per_type=20&events_status=active"
MAX_MEETINGS = 4
MONTHS = {name: index for index, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"), start=1)}
_TITLE = re.compile(r"^fed decision in ([a-z]+)\??$", re.IGNORECASE)
_QUESTION = re.compile(r"after the ([A-Za-z]+) (\d{4}) meeting", re.IGNORECASE)
_OPTION = re.compile(r"^(\d+)(\+?) ?bps (decrease|increase)$", re.IGNORECASE)

# Thứ tự từ nới mạnh tới thắt mạnh, để thanh màu đọc từ trái (giảm) sang phải (tăng).
ORDER = ("giam-50", "giam-25", "giu", "tang-25", "tang-50")
NAMES = {"giam-50": "Giảm từ 0,5 điểm %", "giam-25": "Giảm 0,25 điểm %", "giu": "Giữ nguyên",
         "tang-25": "Tăng 0,25 điểm %", "tang-50": "Tăng từ 0,5 điểm %"}


def option_key(title):
    """Khoá kịch bản từ nhãn của Polymarket: "25 bps decrease" thành giam-25, "No change" thành giu."""
    text = str(title or "").strip()
    if text.lower() in ("no change", "hold", "pause"):
        return "giu"
    match = _OPTION.match(text)
    if not match:
        return None
    bps, plus, way = int(match.group(1)), match.group(2), match.group(3).lower()
    size = 50 if bps >= 50 or (plus and bps > 25) else 25
    return f"{'giam' if way == 'decrease' else 'tang'}-{size}"


def _price(value):
    try:
        prices = json.loads(value) if isinstance(value, str) else value
        price = float(prices[0])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return price if 0 <= price <= 1 else None


def parse(data, now=None):
    """Các kỳ họp sắp tới, mỗi kỳ có tỉ lệ từng kịch bản (0 tới 100) và thay đổi so với tuần trước."""
    now = now or datetime.now(timezone.utc)
    meetings = []
    for event in (data or {}).get("events") or []:
        if not isinstance(event, dict) or event.get("closed") or not _TITLE.match(str(event.get("title") or "")):
            continue
        try:
            end = datetime.fromisoformat(str(event.get("endDate")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if end < now:
            continue
        options, month, year = {}, None, None
        for market in event.get("markets") or []:
            if not isinstance(market, dict) or market.get("closed"):
                continue
            key = option_key(market.get("groupItemTitle"))
            price = _price(market.get("outcomePrices"))
            if key is None or price is None:
                continue
            found = _QUESTION.search(str(market.get("question") or ""))
            if found and found.group(1).lower() in MONTHS:
                month, year = MONTHS[found.group(1).lower()], int(found.group(2))
            week = market.get("oneWeekPriceChange")
            options[key] = {"key": key, "name": NAMES[key], "pct": round(price * 100, 1),
                            "week": round(float(week) * 100, 1) if isinstance(week, (int, float)) else None}
        if len(options) < 2:
            continue
        if month is None:
            month, year = end.month, end.year
        volume = event.get("volume")
        meetings.append({"month": month, "year": year, "end": end.isoformat(),
                         "volume": round(float(volume)) if isinstance(volume, (int, float)) else None,
                         "options": [options[key] for key in ORDER if key in options]})
    meetings.sort(key=lambda meeting: meeting["end"])
    unique = []
    for meeting in meetings:
        if not any(m["month"] == meeting["month"] and m["year"] == meeting["year"] for m in unique):
            unique.append(meeting)
    return unique[:MAX_MEETINGS]


def fetch():
    data = nguon_ngoai.get_json(SEARCH_URL, timeout=20, limit=5_000_000)
    meetings = parse(data)
    return {"meetings": meetings} if meetings else None


SOURCE = nguon_ngoai.Source("cuoc-fed", lambda: fetch(), ttl=1800, retry=600, keep=3 * 86400)


def view():
    """Phần "Thị trường dự đoán đang cược gì" ở trang Vĩ mô: mỗi kỳ họp một thanh 100%, kịch bản dẫn đầu ghi chữ."""
    data = SOURCE.get()
    meetings = []
    for meeting in (data or {}).get("meetings") or []:
        total = sum(option["pct"] for option in meeting["options"]) or 1
        left, parts = 0.0, []
        for option in meeting["options"]:
            width = option["pct"] / total * 100
            parts.append({**option, "x": round(left, 2), "w": round(width, 2), "show": width >= 9})
            left += width
        lead = max(meeting["options"], key=lambda option: option["pct"])
        meetings.append({**meeting, "label": f"Tháng {meeting['month']}/{meeting['year']}", "parts": parts,
                         "lead": lead, "sum": round(total)})
    return {"meetings": meetings, "updated": SOURCE.updated(), "names": [(key, NAMES[key]) for key in ORDER]}
