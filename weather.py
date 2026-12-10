"""Thời tiết hiện tại cho khung Trạng thái sống trên trang chủ.

Mặc định lấy nhiệt độ tại TP. Hồ Chí Minh (10.82, 106.63). Cùng lượt hỏi đó lấy thêm chỉ số UV (chỉ ban ngày),
khả năng mưa từng 15 phút trong 2 giờ tới, và chất lượng không khí (AQI theo chuẩn Mỹ, bụi mịn PM2.5) từ
API không khí của Open-Meteo. Số không khí là ước tính của mô hình CAMS (Copernicus) cho ô rộng khoảng 45 km,
không phải số đo của trạm. Ở Việt Nam số mưa 15 phút được nội suy từ số theo giờ, nên chỉ ghi "khoảng".
Nếu khách bấm nút cho phép định vị trên trình duyệt, toạ độ được làm tròn tới 2 chữ số thập phân
(xấp xỉ cấp quận/huyện) trước khi hỏi Open-Meteo, chỉ giữ trong bộ nhớ tối đa 15 phút và không bao giờ ghi xuống đĩa.
"""
from collections import OrderedDict
import json
import logging
import threading
import time
import urllib.parse
import urllib.request

import spotify

log = logging.getLogger("site.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
HCM_LAT = 10.82
HCM_LON = 106.63
CACHE_SECONDS = 900
ERROR_SECONDS = 120
TIMEOUT_SECONDS = 3.0
CACHE_MAX = 32
# Toạ độ khác TP.HCM: cả trang chỉ hỏi Open-Meteo tối đa ngần này lần trong mỗi FETCH_WINDOW giây,
# để người lạ gửi toạ độ liên tục không bắt máy chủ gọi ra ngoài tràn lan.
FETCH_BUDGET = 60
FETCH_WINDOW = 600

WMO_VI = {
    0: "Trời quang",
    1: "Ít mây",
    2: "Mây rải rác",
    3: "Nhiều mây",
    45: "Sương mù nhẹ",
    48: "Sương mù",
    51: "Mưa phùn nhẹ",
    53: "Mưa phùn",
    55: "Mưa phùn dày",
    61: "Mưa nhỏ",
    63: "Mưa vừa",
    65: "Mưa to",
    80: "Mưa rào nhẹ",
    81: "Mưa rào",
    82: "Mưa rào lớn",
    95: "Có dông",
    96: "Dông kèm mưa lớn",
    99: "Dông mạnh",
}

# Mã thời tiết có mưa (WMO): mưa phùn, mưa, mưa rào, dông.
RAIN_CODES = frozenset(range(51, 68)) | frozenset(range(80, 83)) | frozenset(range(95, 100))
RAIN_SLOTS = 8  # 8 ô 15 phút: 2 giờ tới.
WET_MM = 0.1  # Một ô 15 phút có từ ngần này mm nước, hay khả năng mưa từ WET_PERCENT, thì coi là có mưa.
WET_PERCENT = 60

# Mức AQI: cùng mốc với chỉ số VN_AQI của Bộ Tài nguyên và Môi trường (Quyết định 1459/QĐ-TCMT) và US AQI.
AQI_LEVELS = (
    (50, "tot", "tốt"),
    (100, "trung-binh", "trung bình"),
    (150, "kem", "kém"),
    (200, "xau", "xấu"),
    (300, "rat-xau", "rất xấu"),
    (float("inf"), "nguy-hai", "nguy hại"),
)
# Mức UV theo Tổ chức Y tế Thế giới.
UV_LEVELS = ((2, "thấp"), (5, "trung bình"), (7, "cao"), (10, "rất cao"), (float("inf"), "cực cao"))

_lock = threading.Lock()
_cache = OrderedDict()
_workers = set()
_spent = []
# Trang chỉ có vài luồng phục vụ. Mỗi lúc chỉ một lượt được đứng chờ Open-Meteo, lượt khác hỏi ở nền.
_sync_gate = threading.Semaphore(1)


def _take_budget(now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        while _spent and now - _spent[0] > FETCH_WINDOW:
            _spent.pop(0)
        if len(_spent) >= FETCH_BUDGET:
            return False
        _spent.append(now)
        return True


def describe_code(code):
    if not isinstance(code, int) or isinstance(code, bool):
        return "Thời tiết ổn định"
    return WMO_VI.get(code, "Mây thay đổi")


def normalize_coords(lat=None, lon=None):
    """Trả về (lat, lon, label). Nếu không hợp lệ hoặc bỏ trống thì dùng TP.HCM."""
    if lat is None or lon is None or lat == "" or lon == "":
        return HCM_LAT, HCM_LON, "TP.HCM"
    try:
        flat = round(float(lat), 2)
        flon = round(float(lon), 2)
    except (TypeError, ValueError):
        return HCM_LAT, HCM_LON, "TP.HCM"
    if not (-90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0):
        return HCM_LAT, HCM_LON, "TP.HCM"
    if abs(flat - HCM_LAT) < 0.15 and abs(flon - HCM_LON) < 0.15:
        return HCM_LAT, HCM_LON, "TP.HCM"
    return flat, flon, "Vị trí của bạn"


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def uv_view(cur):
    """Chỉ số UV lúc này, chỉ ban ngày (ban đêm luôn bằng 0, ghi ra chỉ chiếm chỗ)."""
    value = cur.get("uv_index")
    if cur.get("is_day") != 1 or not _number(value) or value < 0:
        return None
    level = next(name for top, name in UV_LEVELS if value <= top)
    return {"value": round(value), "level": level}


def rain_view(block, code):
    """Câu ngắn về mưa trong 2 giờ tới từ khối minutely_15 của Open-Meteo, hay None nếu thiếu số."""
    if not isinstance(block, dict):
        return None
    times = block.get("time") or []
    amounts = block.get("precipitation") or []
    chances = block.get("precipitation_probability") or []
    slots = []
    for index, stamp in enumerate(times[:RAIN_SLOTS]):
        amount = amounts[index] if index < len(amounts) and _number(amounts[index]) else 0
        chance = chances[index] if index < len(chances) and _number(chances[index]) else None
        if not isinstance(stamp, str) or len(stamp) < 16:
            return None
        slots.append({"at": stamp[11:16], "wet": amount >= WET_MM or (chance or 0) >= WET_PERCENT, "chance": chance})
    if not slots:
        return None
    raining = slots[0]["wet"] or (isinstance(code, int) and code in RAIN_CODES)
    if raining:
        dry = next((slot for slot in slots[1:] if not slot["wet"]), None)
        text = f"Đang mưa, có thể tạnh khoảng {dry['at']}" if dry else "Đang mưa, 2 giờ tới vẫn còn mưa"
    else:
        wet = next((slot for slot in slots[1:] if slot["wet"]), None)
        if wet:
            text = f"Có thể mưa từ khoảng {wet['at']}"
            if wet["chance"]:
                text += f" ({round(wet['chance'])}%)"
        else:
            text = "2 giờ tới không mưa"
    return {"text": text, "wet": bool(raining)}


def parse_air(body):
    """Đọc JSON của API không khí Open-Meteo: {aqi, key, level, pm25, text} hay None."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    cur = data.get("current") if isinstance(data, dict) else None
    if not isinstance(cur, dict) or not _number(cur.get("us_aqi")) or cur["us_aqi"] < 0:
        return None
    aqi = round(cur["us_aqi"])
    key, level = next((key, name) for top, key, name in AQI_LEVELS if aqi <= top)
    pm25 = round(float(cur["pm2_5"]), 1) if _number(cur.get("pm2_5")) else None
    return {"aqi": aqi, "key": key, "level": level, "pm25": pm25, "text": f"Không khí {level} (AQI {aqi})"}


def detail_text(info):
    """Dòng phụ dưới nhiệt độ: không khí, thêm UV khi trời còn nắng."""
    parts = []
    if info.get("air"):
        parts.append(info["air"]["text"])
    if info.get("uv"):
        parts.append(f"UV {info['uv']['value']}, {info['uv']['level']}")
    return " · ".join(parts)


def parse_open_meteo(body, label="TP.HCM"):
    """Đọc JSON trả về từ Open-Meteo."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    cur = data.get("current")
    if not isinstance(cur, dict):
        return None
    temp = cur.get("temperature_2m")
    code = cur.get("weather_code", 0)
    if not isinstance(temp, (int, float)) or isinstance(temp, bool):
        return None
    out = {
        "city": label,
        "temp_c": round(float(temp), 1),
        "code": code if isinstance(code, int) and not isinstance(code, bool) else 0,
        "desc": describe_code(code),
        "live": True,
    }
    uv = uv_view(cur)
    if uv:
        out["uv"] = uv
    rain = rain_view(data.get("minutely_15"), out["code"])
    if rain:
        out["rain"] = rain
    return out


def fetch_open_meteo(lat=HCM_LAT, lon=HCM_LON, label="TP.HCM"):
    """Gọi Open-Meteo qua HTTPS có kiểm tra chứng chỉ."""
    params = urllib.parse.urlencode({
        "latitude": f"{lat:.2f}",
        "longitude": f"{lon:.2f}",
        "current": "temperature_2m,weather_code,is_day,uv_index",
        "minutely_15": "precipitation,precipitation_probability",
        "forecast_minutely_15": RAIN_SLOTS,
        "timezone": "auto",
    })
    parsed = parse_open_meteo(_get(f"{OPEN_METEO_URL}?{params}"), label=label)
    if parsed:
        # Không khí là phần thêm: hỏi lỗi thì vẫn có nhiệt độ.
        try:
            air = parse_air(_get(AIR_URL + "?" + urllib.parse.urlencode({
                "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}", "current": "us_aqi,pm2_5", "timezone": "auto",
            })))
        except Exception as error:
            log.warning("Không lấy được chất lượng không khí Open-Meteo: %s", type(error).__name__)
            air = None
        if air:
            parsed["air"] = air
        detail = detail_text(parsed)
        if detail:
            parsed["detail"] = detail
    return parsed


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "hoangphucle.com/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS, context=spotify.tls_context()) as resp:
        return resp.read(65536).decode("utf-8", errors="replace")


def _refresh_key(key, lat, lon, label):
    try:
        parsed = fetch_open_meteo(lat, lon, label)
        ttl = CACHE_SECONDS if parsed else ERROR_SECONDS
    except Exception as error:
        log.warning("Không lấy được thời tiết Open-Meteo: %s", type(error).__name__)
        parsed = None
        ttl = ERROR_SECONDS
    with _lock:
        if parsed:
            _cache[key] = (time.monotonic() + ttl, parsed)
            _cache.move_to_end(key)
            while len(_cache) > CACHE_MAX:
                _cache.popitem(last=False)
        elif key not in _cache:
            _cache[key] = (
                time.monotonic() + ttl,
                {"city": label, "temp_c": None, "code": 0, "desc": "Múi giờ UTC+7", "live": False},
            )
        _workers.discard(key)


def current(lat=None, lon=None, allow_network=False):
    """Trả về thông tin thời tiết từ bộ nhớ đệm. Nếu allow_network=True thì cập nhật khi hết hạn."""
    flat, flon, label = normalize_coords(lat, lon)
    key = (flat, flon)
    now = time.monotonic()
    with _lock:
        entry = _cache.get(key)
        if entry and now < entry[0]:
            return dict(entry[1])
        cached = dict(entry[1]) if entry else None
        busy = key in _workers
    if allow_network and not busy and key != (HCM_LAT, HCM_LON) and not _take_budget():
        allow_network = False
    if allow_network and not busy:
        # Nếu khách vừa truyền toạ độ mới thì chờ ngắn để trả kết quả ngay, nhưng chỉ một lượt mỗi lúc.
        if lat is not None and lon is not None and _sync_gate.acquire(blocking=False):
            try:
                with _lock:
                    _workers.add(key)
                _refresh_key(key, flat, flon, label)
            finally:
                _sync_gate.release()
            with _lock:
                entry = _cache.get(key)
                if entry:
                    return dict(entry[1])
        else:
            with _lock:
                if key not in _workers:
                    _workers.add(key)
                    t = threading.Thread(target=_refresh_key, args=(key, flat, flon, label), daemon=True)
                    t.start()
    if cached:
        return cached
    return {"city": label, "temp_c": None, "code": 0, "desc": "Múi giờ UTC+7", "live": False}

