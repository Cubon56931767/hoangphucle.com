"""Nhật ký của chiếc Mac Mini, và cỗ máy thời gian (/nhat-ky-may, /ngay/<ngày>).

Mỗi ngày máy tự viết vài dòng về ngày của nó, ghép từ số liệu trang đã có sẵn: nhịp máy chạy (bảng heartbeats),
lượt xem theo ngày (page_views), lời nhắn đã duyệt, bài phân tích đăng hôm đó, VN-Index và thời tiết.
Câu chữ ghép theo mẫu, không dùng AI và không bịa: thiếu số nào thì bỏ câu đó.

Những số chỉ biết được ngay lúc đó (VN-Index, thời tiết, độ bận) thì heartbeat_loop ghi vào bảng daily_log,
mỗi ngày một dòng JSON. Ngày trước khi có bảng này vẫn xem được phần còn lại.
Không có tên bài hát, không có IP, không có gì về từng khách.
"""
import json
from datetime import datetime, timedelta, timezone

import market

SLOT_SECONDS = 300
SLOTS_PER_DAY = 86400 // SLOT_SECONDS
VN_OFFSET = 7 * 3600
NAP_MIN_SLOTS = 2  # Vắng từ 10 phút trở lên mới tính là một giấc ngủ.
SCHEMA = "CREATE TABLE IF NOT EXISTS daily_log (day TEXT PRIMARY KEY, data TEXT NOT NULL)"


def _day_start(day):
    """Giây (UTC) của 0 giờ ngày đó theo giờ Việt Nam."""
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()) - VN_OFFSET


def find_naps(slots, start_slot, end_slot):
    """Các quãng máy không ghi nhịp trong [start_slot, end_slot): [(phút kể từ 0 giờ, số phút)]."""
    naps, run = [], None
    have = set(slots)
    for slot in range(start_slot, end_slot + 1):
        missing = slot < end_slot and slot not in have
        if missing and run is None:
            run = slot
        elif not missing and run is not None:
            if slot - run >= NAP_MIN_SLOTS:
                naps.append(((run - start_slot) * SLOT_SECONDS // 60, (slot - run) * SLOT_SECONDS // 60))
            run = None
    return naps


def facts(db, day, now):
    """Số liệu của một ngày lấy từ các bảng có sẵn. now là giây hiện tại (để không tính phần chưa tới của hôm nay)."""
    start = _day_start(day)
    start_slot = start // SLOT_SECONDS
    first = db.execute("SELECT MIN(slot) FROM heartbeats").fetchone()[0]
    end_slot = min(start_slot + SLOTS_PER_DAY, int(now // SLOT_SECONDS))
    begin_slot = max(start_slot, first) if first is not None else end_slot
    slots = [row[0] for row in db.execute(
        "SELECT slot FROM heartbeats WHERE slot >= ? AND slot < ?", (begin_slot, max(end_slot, begin_slot)))]
    expected = max(end_slot - begin_slot, 0)
    naps = [(minute + (begin_slot - start_slot) * SLOT_SECONDS // 60, length)
            for minute, length in find_naps(slots, begin_slot, end_slot)] if expected else []
    key = day.isoformat()
    views = db.execute("SELECT COALESCE(SUM(views), 0) FROM page_views WHERE day = ?", (key,)).fetchone()[0]
    top = db.execute("SELECT path, views FROM page_views WHERE day = ? ORDER BY views DESC, path LIMIT 1", (key,)).fetchone()
    low = datetime.fromtimestamp(start, timezone.utc).isoformat(timespec="seconds")
    high = datetime.fromtimestamp(start + 86400, timezone.utc).isoformat(timespec="seconds")
    notes = db.execute(
        "SELECT COUNT(*) FROM messages WHERE status = 'approved' AND created_at >= ? AND created_at < ?", (low, high)
    ).fetchone()[0]
    return {"expected": expected, "beats": len(slots), "naps": naps, "views": views,
            "top": (top[0], top[1]) if top else None, "notes": notes}


def load_live(db, day):
    row = db.execute("SELECT data FROM daily_log WHERE day = ?", (day.isoformat(),)).fetchone()
    try:
        data = json.loads(row[0]) if row else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def record_live(db, day, quote=None, weather=None, status=None):
    """Ghi thêm số liệu lúc này vào dòng của hôm nay. Gọi 5 phút một lần, ghi nhiều lần cũng không sao."""
    data = load_live(db, day)
    if quote and quote.get("date") == day.strftime("%d/%m/%Y"):
        data["index"] = {"value": quote["value"], "change": quote["change"]}
    temp = weather.get("temp_c") if weather and weather.get("live") else None
    if isinstance(temp, (int, float)):
        data["temp_min"] = min(data.get("temp_min", temp), temp)
        data["temp_max"] = max(data.get("temp_max", temp), temp)
        data["sky"] = weather.get("desc", "")
    if status:
        data["busy_max"] = max(data.get("busy_max", 0), status.get("busy", 0))
        data["disk"] = status.get("disk")
    db.execute(
        "INSERT INTO daily_log (day, data) VALUES (?, ?) ON CONFLICT (day) DO UPDATE SET data = excluded.data",
        (day.isoformat(), json.dumps(data, ensure_ascii=False)),
    )
    return data


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def span(minutes):
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} giờ {rest} phút"
    return f"{hours} giờ" if hours else f"{rest} phút"


def diary(found, live, posts, is_today):
    """Vài câu máy tự kể về một ngày. Thiếu số nào thì không có câu đó."""
    lines = []
    if found["expected"]:
        naps = found["naps"]
        if not naps:
            lines.append("Từ nửa đêm tới giờ mình chưa chợp mắt phút nào." if is_today
                         else "Mình thức trọn cả ngày, không chợp mắt phút nào.")
        else:
            longest = max(naps, key=lambda nap: nap[1])
            total = sum(length for _, length in naps)
            times = "một lần" if len(naps) == 1 else f"{len(naps)} lần, tổng cộng {span(total)}"
            detail = f"lúc {clock(longest[0])}, khoảng {span(longest[1])}"
            lines.append(f"Mình ngủ gật {times} ({'giấc dài nhất ' if len(naps) > 1 else ''}{detail}). "
                         "Chắc do mất điện, hoặc chủ khởi động lại trang.")
    elif not is_today:
        lines.append("Ngày này mình chưa ghi nhịp, nên không nhớ đã thức hay ngủ.")
    if found["views"]:
        top = found["top"]
        where = f", được ghé nhiều nhất là {top[0]} ({top[1]} lượt)" if top and found["views"] > top[1] else ""
        lines.append(f"Có {found['views']} lượt xem trang{where}.")
    elif found["expected"]:
        lines.append("Chưa ai ghé cả. Mình vẫn bật đèn chờ." if is_today else "Không ai ghé cả. Mình vẫn bật đèn chờ.")
    index = live.get("index")
    if index:
        lines.append(f"VN-Index đóng cửa ở {index['value']} ({index['change']})." if not is_today
                     else f"VN-Index đang ở {index['value']} ({index['change']}).")
    if "temp_min" in live:
        low, high = market.vn_number(live["temp_min"], 1), market.vn_number(live["temp_max"], 1)
        degrees = f"{low} độ" if low == high else f"từ {low} đến {high} độ"
        sky = f", {live['sky'].lower()}" if live.get("sky") else ""
        lines.append(f"Ngoài trời TP.HCM {degrees}{sky}.")
    if live.get("busy_max"):
        lines.append(f"Lúc bận nhất mình dùng {live['busy_max']}% sức.")
    if len(posts) == 1:
        lines.append(f"Chủ đăng bài mới: {posts[0]['title']}.")
    elif posts:
        lines.append(f"Chủ đăng {len(posts)} bài mới: " + "; ".join(post["title"] for post in posts) + ".")
    if found["notes"]:
        lines.append(f"Sổ lưu bút có thêm {found['notes']} lời nhắn.")
    return lines


def uptime_percent(found):
    if not found["expected"]:
        return None
    return market.vn_number(min(found["beats"] / found["expected"], 1) * 100, 1)


def day_view(db, day, posts, today, now):
    """Mọi thứ trang cần để vẽ một ngày."""
    found = facts(db, day, now)
    live = load_live(db, day)
    return {
        "day": day, "is_today": day == today, "facts": found, "live": live, "posts": posts,
        "lines": diary(found, live, posts, day == today), "uptime": uptime_percent(found),
        "naps": [{"at": clock(minute), "length": span(length)} for minute, length in found["naps"]],
    }


def days_between(first, last):
    """Các ngày từ last lùi về first (mới nhất trước)."""
    return [last - timedelta(days=offset) for offset in range((last - first).days + 1)]
