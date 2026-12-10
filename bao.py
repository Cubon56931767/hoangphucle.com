"""Bão và áp thấp nhiệt đới gần Việt Nam, lấy từ GDACS (Hệ thống Cảnh báo và Điều phối Thiên tai Toàn cầu, của
Liên Hợp Quốc và Ủy ban châu Âu). Không cần mã. Số bão của GDACS lấy từ JTWC (Trung tâm Cảnh báo Bão Liên hợp
của Mỹ): sức gió là gió mạnh nhất duy trì trong 1 phút, Việt Nam đo trung bình 2 phút nên số của mình có thể
nhỉnh hơn bản tin của Trung tâm Dự báo Khí tượng Thủy văn quốc gia một chút. Tin chính thức vẫn là nchmf.gov.vn.

- Cứ 30 phút hỏi danh sách bão đang hoạt động (vòng lặp nền ở bau_troi.py), giữ cơn nào ở Biển Đông và Tây Thái
  Bình Dương, rồi hỏi hình học của từng cơn: đường đã đi (chia đoạn theo cấp), các mốc giờ, vùng gió mạnh từ
  60, 90, 120 km/h, và vị trí dự báo.
- Chỉ hiện tên bão, cấp gió, khoảng cách tới thành phố ven biển và hai quần đảo Hoàng Sa, Trường Sa của Việt Nam.
  Không hiện chữ mô tả hay tên nước do nguồn ngoài ghi (vì nguồn có thể ghi sai chủ quyền).
"""
import json
import math
import re
from datetime import datetime, timedelta, timezone

import ban_do
import nguon_ngoai

# Phải ghi rõ cả ba mức cảnh báo: từ 20/11/2026 GDACS mặc định bỏ mức Xanh, mà áp thấp và bão vừa gần Việt Nam
# thường ở mức Xanh. Khoảng ngày không có cơn nào thì GDACS trả 204, thân rỗng.
LIST_URL = ("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?eventlist=TC&alertlevel=Green;Orange;Red"
            "&fromDate={start}&toDate={end}")
GEOMETRY_URL = "https://www.gdacs.org/gdacsapi/api/polygons/getgeometry?eventtype=TC&eventid={event}&episodeid={episode}"
VN = timezone(timedelta(hours=7))
# Vùng theo dõi: Biển Đông và Tây Thái Bình Dương (bão từ phía Philippines hay vào Biển Đông).
WATCH = {"lon": (95.0, 150.0), "lat": (-5.0, 35.0)}
MAX_STORMS = 4
MAX_RING = 160  # Số điểm tối đa của một vòng vùng gió sau khi làm gọn.

# Mốc so khoảng cách: thành phố ven biển và hai quần đảo của Việt Nam.
COAST = (("Hà Nội", 21.03, 105.85), ("Hải Phòng", 20.86, 106.68), ("Vinh", 18.67, 105.69), ("Huế", 16.46, 107.59),
         ("Đà Nẵng", 16.05, 108.21), ("Quy Nhơn", 13.78, 109.22), ("Nha Trang", 12.24, 109.19),
         ("TP.HCM", 10.78, 106.70), ("Cà Mau", 9.18, 105.15))
ISLANDS = (("quần đảo Hoàng Sa", 16.50, 111.90), ("quần đảo Trường Sa", 10.00, 114.20))

# Cấp gió Beaufort (km/h, mốc dưới của từng cấp 0 tới 17), cách Việt Nam gọi tên bão theo cấp.
BEAUFORT = (0, 1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118, 134, 150, 167, 184, 202, 221)  # 18: trên cấp 17.
KINDS = ((6, "ap-thap", "Áp thấp nhiệt đới"), (8, "bao", "Bão"), (10, "bao-manh", "Bão mạnh"),
         (12, "bao-rat-manh", "Bão rất mạnh"), (16, "sieu-bao", "Siêu bão"))
# Cấp của từng đoạn đường đi theo GDACS (Saffir-Simpson rút gọn).
TRACK_CLASS = {"TD": ("ap-thap", "Áp thấp nhiệt đới"), "TS": ("bao", "Bão"), "HU": ("bao-manh", "Bão mạnh trở lên")}
WIND_ZONES = (("Poly_Green", 60), ("Poly_Orange", 90), ("Poly_Red", 120))
_FORECAST_LABEL = re.compile(r"^(\d{2})/(\d{2}) (\d{2}):(\d{2})$")
_TRACK_LABEL = re.compile(r"^(\d{2})/(\d{2}) (\d{2}):(\d{2}) UTC$")


def beaufort(kmh):
    """Cấp gió Beaufort của một sức gió (km/h)."""
    level = 0
    for index, low in enumerate(BEAUFORT):
        if kmh >= low:
            level = index
    return level


def kind(level):
    """(khoá, tên) theo cách gọi ở Việt Nam, hay ("vung-thap", ...) nếu chưa tới áp thấp nhiệt đới."""
    found = ("vung-thap", "Vùng áp thấp")
    for low, key, name in KINDS:
        if level >= low:
            found = (key, name)
    return found


def storm_name(event_name):
    """AKVAN-26 thành Akvan."""
    base = re.sub(r"-\d+$", "", str(event_name or "").strip())
    return base[:1].upper() + base[1:].lower() if base else "Chưa đặt tên"


def km_text(km):
    """1.230 km (dấu chấm ngăn hàng nghìn như cách viết ở Việt Nam)."""
    return f"{int(km):,} km".replace(",", ".")


def nearest(lat, lon, places):
    best = min(places, key=lambda place: ban_do.distance_km(lat, lon, place[1], place[2]))
    return best[0], round(ban_do.distance_km(lat, lon, best[1], best[2]), -1)


def _centroid(ring):
    """Tâm diện tích của một vòng (kinh độ, vĩ độ), đủ chính xác cho vòng nhỏ."""
    area = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        cross = x1 * y2 - x2 * y1
        area += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(area) < 1e-12:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return cx / (3 * area), cy / (3 * area)


def _rings(geometry):
    kind_ = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if kind_ == "Polygon":
        return [coords[0]] if coords else []
    if kind_ == "MultiPolygon":
        return [polygon[0] for polygon in coords if polygon]
    return []


def _thin(ring):
    """Giữ tối đa MAX_RING điểm, làm tròn 2 chữ số (khoảng 1 km)."""
    points = [(round(float(p[0]), 2), round(float(p[1]), 2)) for p in ring if len(p) >= 2]
    step = max(1, math.ceil(len(points) / MAX_RING))
    return points[::step]


def _label_time(label, pattern, year_hint):
    """Mốc giờ UTC từ nhãn kiểu 25/10 18:00 (năm lấy theo thời điểm hỏi, qua năm mới thì tự lùi)."""
    match = pattern.match(str(label or "").strip())
    if not match:
        return None
    day, month, hour, minute = (int(part) for part in match.groups())
    try:
        moment = datetime(year_hint.year, month, day, hour, minute, tzinfo=timezone.utc)
    except ValueError:
        return None
    if moment - year_hint > timedelta(days=180):
        moment = moment.replace(year=moment.year - 1)
    return moment


def parse_geometry(data, now):
    """Đường đã đi, các mốc giờ, vùng gió và vị trí dự báo của một cơn bão từ hình học GDACS."""
    segments, points, zones, forecast = [], [], {speed: [] for _, speed in WIND_ZONES}, {}
    for feature in (data or {}).get("features") or []:
        props = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        cls, label = str(props.get("Class") or ""), str(props.get("polygonlabel") or "")
        if geometry.get("type") == "LineString" and cls.startswith("Line_Line"):
            coords = geometry.get("coordinates") or []
            if len(coords) >= 2:
                key, name = TRACK_CLASS.get(label, ("bao", "Bão"))
                segments.append({"points": [(float(c[0]), float(c[1])) for c in coords[:2]], "key": key, "name": name})
        elif cls.startswith("Point_Polygon"):
            when = _label_time(label, _TRACK_LABEL, now)
            for ring in _rings(geometry):
                lon, lat = _centroid(_thin(ring))
                points.append({"lon": round(lon, 2), "lat": round(lat, 2), "at": when.isoformat() if when else None})
        elif cls in dict(WIND_ZONES):
            speed = dict(WIND_ZONES)[cls]
            when = _label_time(label, _FORECAST_LABEL, now)
            rings = [_thin(ring) for ring in _rings(geometry)]
            if when is None and label.endswith("km/h"):
                zones[speed].extend(rings)
            elif when is not None and rings:
                # Vùng gió quanh một mốc dự báo: tâm của vùng rộng nhất là vị trí dự báo lúc đó.
                biggest = max(rings, key=len)
                lon, lat = _centroid(biggest)
                if speed == 60 or when.isoformat() not in forecast:
                    forecast[when.isoformat()] = {"lon": round(lon, 2), "lat": round(lat, 2), "at": when.isoformat()}
    points.sort(key=lambda point: point["at"] or "")
    return {"segments": segments, "points": points, "zones": {str(k): v for k, v in zones.items()},
            "forecast": [forecast[key] for key in sorted(forecast)]}


def in_watch(lon, lat):
    return WATCH["lon"][0] <= lon <= WATCH["lon"][1] and WATCH["lat"][0] <= lat <= WATCH["lat"][1]


def parse_list(data):
    """Các cơn đang hoạt động trong vùng theo dõi, từ danh sách sự kiện GDACS."""
    out = []
    for feature in (data or {}).get("features") or []:
        props = feature.get("properties") or {}
        coords = (feature.get("geometry") or {}).get("coordinates") or []
        if str(props.get("iscurrent")).lower() != "true" or len(coords) < 2:
            continue
        lon, lat = float(coords[0]), float(coords[1])
        if not in_watch(lon, lat):
            continue
        severity = (props.get("severitydata") or {}).get("severity")
        wind = round(float(severity)) if isinstance(severity, (int, float)) else None
        out.append({"event": int(props.get("eventid")), "episode": int(props.get("episodeid")),
                    "name": storm_name(props.get("eventname")), "lon": lon, "lat": lat, "wind": wind,
                    "alert": str(props.get("alertlevel") or "").lower(), "until": str(props.get("todate") or "")[:16]})
    return out[:MAX_STORMS]


def fetch(now=None):
    now = now or datetime.now(timezone.utc)
    url = LIST_URL.format(start=(now - timedelta(days=10)).strftime("%Y-%m-%d"),
                          end=(now + timedelta(days=1)).strftime("%Y-%m-%d"))
    body, _ = nguon_ngoai.get_raw(url, {"Accept": "application/json"}, timeout=45, limit=5_000_000)
    if not body.strip():
        return {"storms": []}  # 204: không có cơn nào trong khoảng ngày này.
    data = json.loads(body)
    if not isinstance(data, dict) or "features" not in data:
        return None
    storms = []
    for storm in parse_list(data):
        try:
            shape = nguon_ngoai.get_json(GEOMETRY_URL.format(**storm), timeout=45, limit=8_000_000)
            storm.update(parse_geometry(shape, now))
        except Exception:
            storm.update({"segments": [], "points": [], "zones": {}, "forecast": []})
        storms.append(storm)
    return {"storms": storms}


SOURCE = nguon_ngoai.Source("bao", lambda: fetch(), ttl=1800, retry=600, keep=6 * 3600)


# --- Cho trang đọc ---


def describe(storm, place=None):
    """Tên, cấp, khoảng cách: những gì khách cần đọc về một cơn bão. place: chỗ của khách thì ghi thêm cách bạn bao xa."""
    wind = storm.get("wind")
    level = beaufort(wind) if wind is not None else None
    key, name = kind(level) if level is not None else ("bao", "Bão")
    city, km = nearest(storm["lat"], storm["lon"], COAST)
    island, island_km = nearest(storm["lat"], storm["lon"], ISLANDS)
    frame = ban_do.frame("viet-nam")
    x, y = ban_do.project(frame, storm["lat"], storm["lon"])
    near = ban_do.inside(frame, x, y)
    title = f"{name} {storm['name']}" if key != "vung-thap" else f"Vùng áp thấp {storm['name']}"
    level_text = f"cấp {level}" if level is not None and level <= 17 else ("trên cấp 17" if level else "")
    where = f"cách {city} khoảng {km_text(km)}"
    if island_km <= 400:
        where += f", cách {island} khoảng {km_text(island_km)}"
    you = None
    if place:
        you = f"cách chỗ bạn ({place['label']}) khoảng {km_text(round(ban_do.distance_km(place['lat'], place['lon'], storm['lat'], storm['lon']), -1))}"
    return {
        "title": title, "key": key, "level": level, "level_text": level_text, "wind": wind, "where": where, "you": you,
        "near": near, "x": x, "y": y,
        "short": f"{title} ({level_text}) {where}" if level_text else f"{title} {where}",
    }


def map_layers(storm, frame):
    """Đường SVG của một cơn bão trên khung bản đồ Việt Nam: vùng gió, đường đã đi theo cấp, đường dự báo, các mốc."""
    def path(points, close=False):
        if len(points) < 2:
            return ""
        parts = []
        for index, (lon, lat) in enumerate(points):
            x, y = ban_do.project(frame, lat, lon)
            parts.append(f"{'M' if index == 0 else 'L'}{x} {y}")
        return "".join(parts) + ("Z" if close else "")

    zones = []
    for speed in ("60", "90", "120"):
        d = "".join(path(ring, close=True) for ring in (storm.get("zones") or {}).get(speed, []))
        if d:
            zones.append({"speed": speed, "d": d})
    segments = [{"key": seg["key"], "name": seg["name"], "d": path(seg["points"])} for seg in storm.get("segments") or []]
    track = storm.get("points") or []
    forecast = storm.get("forecast") or []
    last = (track[-1]["lon"], track[-1]["lat"]) if track else (storm["lon"], storm["lat"])
    ahead = [last] + [(point["lon"], point["lat"]) for point in forecast]
    marks = []
    for point in forecast:
        x, y = ban_do.project(frame, point["lat"], point["lon"])
        when = datetime.fromisoformat(point["at"]).astimezone(VN)
        marks.append({"x": x, "y": y, "label": when.strftime("%Hh %d/%m"), "inside": ban_do.inside(frame, x, y, -4)})
    return {"zones": zones, "segments": segments, "forecast": path(ahead) if forecast else "", "marks": marks}


def view(source=None, place=None):
    """Phần bão của trang Bầu trời và dòng báo ở trang chủ."""
    data = (source or SOURCE).get()
    frame = ban_do.frame("viet-nam")
    storms = []
    for storm in (data or {}).get("storms") or []:
        storms.append({**storm, **describe(storm, place), "map": map_layers(storm, frame)})
    storms.sort(key=lambda storm: (not storm["near"], storm["lon"]))
    return {"has_data": data is not None, "storms": storms, "near": [s for s in storms if s["near"]],
            "updated": (source or SOURCE).updated()}


def home_line():
    """Dòng ngắn ở thẻ thời tiết trang chủ khi có bão trong khung bản đồ Việt Nam và Biển Đông, không thì None."""
    data = SOURCE.get(network=False)
    for storm in (data or {}).get("storms") or []:
        info = describe(storm)
        if info["near"]:
            return info
    return None
