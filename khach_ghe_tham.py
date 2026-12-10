"""Bản đồ khách ghé thăm (/khach-ghe-tham): khách trong 24 giờ và 7 ngày qua, gộp tới cấp thành phố.

Đọc bảng visits mà app.py ghi (lúc nào, IP, trang). Bảng đó đã bỏ máy tìm kiếm và lượt xem của chủ trang khi đã
đăng nhập; ở đây bỏ thêm mọi đường dẫn /admin. Mỗi IP là một khách, tra ra thành phố bằng ip_nguon.lookup
(file DB-IP City Lite đặt ngay trên máy, không gửi IP đi đâu), rồi chỉ giữ số khách theo thành phố và theo nước.

Quy tắc riêng tư:
- Trang không bao giờ hiện IP, không có gì nhỏ hơn thành phố, toạ độ là toạ độ của thành phố.
- Số khách nhỏ chỉ ghi theo nhóm: 1-2, 3-9, 10 trở lên. Số đúng chỉ hiện khi từ 10 trở lên (theo nước, tổng).
- Kết quả tính sẵn, giữ 10 phút, nên tải lại trang liên tục cũng không đoán được ai vừa vào.
Vị trí theo IP chỉ gần đúng: thường là nơi đặt máy của nhà mạng, không phải nhà của khách.
"""
import threading
import time
from datetime import timedelta
from functools import lru_cache

import ban_chu
import ban_do
import ip_nguon
from terminal_card import SITE_URL, plain, wrap

CACHE_SECONDS = 600
WINDOW_DAYS = 7
IPS_MAX = 50_000
TODAY_NAMES = 5
# (từ bao nhiêu khách, nhãn, mức chấm). Xét từ trên xuống.
BUCKETS = ((10, "10+", 3), (3, "3-9", 2), (1, "1-2", 1))
SKIP_PATHS = ("/admin",)
NAME_MAX = 60
DB_IP_LINK = "https://db-ip.com"
DB_IP_CREDIT = "IP Geolocation by DB-IP"

_lock = threading.Lock()
_cache = {"at": 0.0, "view": None}


def clear():
    """Bỏ kết quả đã tính (kiểm thử, hay sau khi xoá dữ liệu một IP)."""
    with _lock:
        _cache.update(at=0.0, view=None)


def bucket(count):
    """{"label": "3-9", "level": 2} cho 5 khách. 0 khách thì None."""
    for floor, label, level in BUCKETS:
        if count >= floor:
            return {"label": label, "level": level}
    return None


def count_text(count):
    """Số khách để in ra: từ 10 trở lên ghi số đúng, dưới 10 chỉ ghi nhóm, 0 thì "0"."""
    if count >= 10:
        return f"{count:,}".replace(",", ".")
    found = bucket(count)
    return found["label"] if found else "0"


@lru_cache(maxsize=4096)
def resolve(country, city, region, lat, lon):
    """Thành phố DB-IP thành nơi trên bản đồ: tên tiếng Việt và toạ độ trong bảng thành phố nếu khớp,
    không thì giữ tên DB-IP và toạ độ làm tròn 1 chữ số (khoảng 10 km). Trả None nếu không đủ để vẽ chấm."""
    found = ban_do.find_named(city, country, lat, lon) if city else None
    if found is None and lat is not None and lon is not None:
        near, _ = ban_do.nearest(lat, lon, max_km=25, country=country)
        found = near
    if found is not None:
        return {"key": f"{found.country}:{found.gid}", "name": found.name, "region": found.region,
                "lat": found.lat, "lon": found.lon}
    if not city or lat is None or lon is None:
        return None
    return {"key": f"{country}:{ban_do.squash(city)}:{ban_do.squash(region)}", "name": plain(city)[:NAME_MAX],
            "region": plain(region)[:NAME_MAX], "lat": round(lat, 1), "lon": round(lon, 1)}


def aggregate(rows, lookup, now):
    """rows: [(ip, lần cuối thấy, ISO giờ UTC)] mỗi IP một dòng. Trả số khách theo thành phố và theo nước.
    Kết quả không chứa IP."""
    day_start = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    cities, countries = {}, {}
    totals = {"day": 0, "week": 0, "unknown_day": 0, "unknown_week": 0}
    for ip, last_seen in rows:
        today = last_seen >= day_start
        info = lookup(ip) or {}
        if info.get("private"):
            continue  # Mạng trong nhà (chính Mac Mini, máy trong nhà): không phải khách.
        totals["week"] += 1
        totals["day"] += today
        code = (info.get("country_code") or "").upper()
        if not ban_do.known_country(code):
            totals["unknown_week"] += 1
            totals["unknown_day"] += today
            continue
        country = countries.setdefault(code, {"code": code, "name": ban_do.country_name(code, info.get("country", "")),
                                              "day": 0, "week": 0})
        country["week"] += 1
        country["day"] += today
        lat, lon = info.get("lat"), info.get("lon")
        place = resolve(code, info.get("city") or "", info.get("region") or "",
                        lat if isinstance(lat, (int, float)) else None, lon if isinstance(lon, (int, float)) else None)
        if place is None:
            continue
        item = cities.setdefault(place["key"], {**place, "country_code": code, "country": country["name"],
                                                "day": 0, "week": 0})
        item["week"] += 1
        item["day"] += today
    return cities, countries, totals


def _join(names):
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " và " + names[-1]


def today_line(cities):
    """"Hôm nay có khách từ Hà Nội, TP.HCM, Tokyo và 3 nơi khác." Xếp nơi đông khách trước."""
    shown = sorted((item for item in cities if item["day"]), key=lambda item: (-item["day"], ban_do.fold(item["name"])))
    if not shown:
        return "Hôm nay chưa thấy khách nào mà máy biết ở thành phố nào."
    names = [ban_do.short_name(item["name"]) for item in shown[:TODAY_NAMES]]
    rest = len(shown) - len(names)
    if rest:
        return f"Hôm nay có khách từ {', '.join(names)} và {rest} nơi khác."
    return f"Hôm nay có khách từ {_join(names)}."


def build(rows, lookup, now, ready):
    """Mọi thứ trang cần, chỉ có nhóm số và tên thành phố, nước."""
    cities, countries, totals = aggregate(rows, lookup, now)
    places = []
    for item in cities.values():
        shown = bucket(item["day"] or item["week"])
        label = ban_do.place_label(item["name"], item["region"])
        when = (f"{bucket(item['day'])['label']} khách trong 24 giờ qua" if item["day"]
                else f"{bucket(item['week'])['label']} khách trong 7 ngày qua")
        places.append({
            "name": item["name"], "label": label, "country": item["country"], "country_code": item["country_code"],
            "lat": item["lat"], "lon": item["lon"], "level": shown["level"], "today": bool(item["day"]),
            "kind": "bd-cham-hom-nay" if item["day"] else "bd-cham-tuan",
            "tip": f"{label} ({item['country']}): {when}", "day": item["day"], "week": item["week"],
        })
    order = sorted(countries.values(), key=lambda item: (-item["week"], -item["day"], ban_do.fold(item["name"])))
    view = {
        "ready": ready,
        "today_line": today_line(places),
        "countries": [{"code": item["code"], "name": item["name"], "day": count_text(item["day"]),
                       "week": count_text(item["week"])} for item in order],
        "total_day": count_text(totals["day"]), "total_week": count_text(totals["week"]),
        "unknown_week": count_text(totals["unknown_week"]) if totals["unknown_week"] else "",
        "city_count": len(places), "today_count": sum(1 for item in places if item["today"]),
        "dots": [{"lat": item["lat"], "lon": item["lon"], "level": item["level"], "kind": item["kind"],
                  "label": item["tip"]} for item in places],
        "made_at": now,
    }
    # Số đúng của từng thành phố chỉ dùng để xếp thứ tự ở trên, không đưa ra trang.
    view["places_today"] = [{"label": item["label"], "country": item["country"],
                             "group": bucket(item["day"])["label"]}
                            for item in sorted((p for p in places if p["today"]),
                                               key=lambda p: (-p["day"], ban_do.fold(p["label"])))]
    return view


def geo_ready():
    try:
        status = ip_nguon.status()
    except Exception:
        return False
    return bool(status.get("library") and status.get("city"))


def visitor_rows(db, now):
    since = (now - timedelta(days=WINDOW_DAYS)).isoformat(timespec="seconds")
    clauses = " AND ".join("path NOT LIKE ?" for _ in SKIP_PATHS)
    return db.execute(
        f"SELECT ip, MAX(at) FROM visits WHERE at >= ? AND ly_do = '' AND nguoi = 1 AND {clauses} "
        "GROUP BY ip ORDER BY MAX(at) DESC LIMIT ?",
        (since, *[prefix + "%" for prefix in SKIP_PATHS], IPS_MAX),
    ).fetchall()


def snapshot(db, now):
    """Kết quả đã tính, tính lại sau CACHE_SECONDS giây. Chưa có file tra IP thì bản đồ trống, kèm ghi chú."""
    with _lock:
        if _cache["view"] is not None and time.monotonic() - _cache["at"] < CACHE_SECONDS:
            return _cache["view"]
    ready = geo_ready()
    rows = [tuple(row) for row in visitor_rows(db, now)] if ready else []
    view = build(rows, ip_nguon.lookup, now, ready)
    with _lock:
        _cache.update(at=time.monotonic(), view=view)
    return view


def text(pen, view, places=False):
    """curl hoangphucle.com/khach-ghe-tham"""
    import noi_da_di
    lines = [pen.bold(noi_da_di.CHU_QUYEN), ""]
    if not view["ready"]:
        lines.append(wrap("Bản đồ đang trống: máy chủ chưa có file tra IP của DB-IP, nên chưa biết khách ở đâu.",
                          ban_chu.WIDTH))
    else:
        lines += [wrap(view["today_line"], ban_chu.WIDTH), "",
                  f"Khách 24 giờ qua: {view['total_day']}. Khách 7 ngày qua: {view['total_week']}.", ""]
        if view["places_today"]:
            rows = [["Thành phố hôm nay", "Nước", "Khách"]]
            rows += [[plain(item["label"]), plain(item["country"]), item["group"]] for item in view["places_today"]]
            lines += ban_chu.table(rows, pen, numeric_from=2) + [""]
        if view["countries"]:
            rows = [["Nước", "24 giờ qua", "7 ngày qua"]]
            rows += [[plain(item["name"]), item["day"], item["week"]] for item in view["countries"]]
            lines += ban_chu.table(rows, pen, numeric_from=1) + [""]
    notes = ("Mỗi địa chỉ IP tính là một khách. Số nhỏ chỉ ghi theo nhóm 1-2, 3-9, 10+, không có gì nhỏ hơn thành phố "
             "và trang không bao giờ hiện IP. Vị trí theo IP chỉ gần đúng, thường là nơi đặt máy của nhà mạng. "
             f"Cập nhật khoảng 10 phút một lần. {DB_IP_CREDIT} ({DB_IP_LINK}).")
    lines += [pen.dim(wrap(notes, ban_chu.WIDTH)), "", f"Xem bản đồ: {SITE_URL}/khach-ghe-tham"]
    return ban_chu.page(pen, "Khách ghé thăm", lines, hints=("/noi-da-di",) if places else ())
