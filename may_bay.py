"""Máy bay đang bay quanh sân bay Tân Sơn Nhất, lấy từ adsb.lol (dữ liệu mở, giấy phép ODbL 1.0).

adsb.lol gom tín hiệu ADS-B mà máy bay tự phát ra (số hiệu chuyến, độ cao, tốc độ, vị trí), do người tình nguyện đặt
máy thu khắp nơi. Không cần mã: mỗi IP được hỏi 500 lần một ngày, nên trang chỉ hỏi khi có người xem và giữ số
3 phút (tối đa 480 lần một ngày). Có ADSB_LOL_KEY trong .env (xin miễn phí ở adsb.lol) thì gửi kèm, được hỏi nhiều hơn.
Vùng phủ phụ thuộc máy thu gần đó: có lúc thiếu chuyến, nhất là máy bay đang ở dưới đất.

Vẽ thành mặt radar SVG ở máy chủ: Tân Sơn Nhất ở giữa, hướng Bắc lên trên, vòng 10, 20, 30, 40 km.

Theo vị trí của khách (nút "Theo vị trí của tôi" ở /bau-troi): radar lấy tâm ở chỗ khách. Toạ độ gửi cho adsb.lol
được làm tròn 1 chữ số thập phân (khoảng 11 km), bản số chỉ giữ trong bộ nhớ, không ghi xuống đĩa. Để không vượt
500 lượt một ngày, cả trang chỉ hỏi adsb.lol tối đa DAILY_CALLS lần, trong đó tối đa NEAR_CALLS lần cho vị trí khách.
"""
import math
import os
import re
import threading
from collections import OrderedDict
from datetime import datetime, timezone

import nguon_ngoai

TSN = (10.8188, 106.6519)  # Tân Sơn Nhất.
RADIUS_NM = 25  # Bán kính hỏi adsb.lol (hải lý), khoảng 46 km.
RADIUS_KM = RADIUS_NM * 1.852
RINGS_KM = (10, 20, 30, 40)
URL = "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}"
FT = 0.3048
KT = 1.852
KEEP_SECONDS = 1800  # Số máy bay cũ hơn 30 phút thì không hiện nữa.
DAILY_CALLS = 450
NEAR_CALLS = 150
NEAR_MAX = 24  # Số vị trí khách giữ trong bộ nhớ cùng lúc.
_calls = {"day": None, "all": 0, "near": 0}
_calls_lock = threading.Lock()
_near = OrderedDict()

# Mặt radar: toạ độ trong viewBox 360 x 360, tâm ở giữa, bán kính vẽ ứng với RADIUS_KM.
SIZE = 360
CENTER = SIZE / 2
PLOT_R = 160

AIRLINES = {
    "HVN": "Vietnam Airlines", "VJC": "Vietjet Air", "BAV": "Bamboo Airways", "PIC": "Pacific Airlines",
    "VAG": "Vietravel Airlines", "SUN": "Sun PhuQuoc Airways", "VAP": "Vietnam Airlines (VASCO)",
    "SIA": "Singapore Airlines", "TGW": "Scoot", "JSA": "Jetstar Asia", "AXM": "AirAsia", "AIQ": "Thai AirAsia",
    "THA": "Thai Airways", "TLM": "Thai Lion Air", "BKP": "Bangkok Airways", "MAS": "Malaysia Airlines",
    "MXD": "Batik Air Malaysia", "CPA": "Cathay Pacific", "HKE": "HK Express", "CAL": "China Airlines",
    "EVA": "EVA Air", "SJX": "Starlux", "KAL": "Korean Air", "AAR": "Asiana Airlines", "JNA": "Jin Air",
    "JJA": "Jeju Air", "TWB": "T'way Air", "ABL": "Air Busan", "JAL": "Japan Airlines", "ANA": "All Nippon Airways",
    "CES": "China Eastern", "CSN": "China Southern", "CCA": "Air China", "CXA": "Xiamen Airlines",
    "CHH": "Hainan Airlines", "PAL": "Philippine Airlines", "CEB": "Cebu Pacific", "GIA": "Garuda Indonesia",
    "QTR": "Qatar Airways", "UAE": "Emirates", "ETD": "Etihad", "THY": "Turkish Airlines", "AFR": "Air France",
    "DLH": "Lufthansa", "BAW": "British Airways", "QFA": "Qantas", "JST": "Jetstar", "AIC": "Air India",
    "UAL": "United Airlines", "KZR": "Air Astana", "LAO": "Lao Airlines", "KHV": "Cambodia Angkor Air",
    "AMU": "Air Macau", "FDX": "FedEx", "UPS": "UPS", "CKS": "Kalitta Air",
}

TYPES = {
    "A319": "Airbus A319", "A320": "Airbus A320", "A20N": "Airbus A320neo", "A321": "Airbus A321",
    "A21N": "Airbus A321neo", "A332": "Airbus A330-200", "A333": "Airbus A330-300", "A339": "Airbus A330-900",
    "A359": "Airbus A350-900", "A35K": "Airbus A350-1000", "A388": "Airbus A380", "B737": "Boeing 737-700",
    "B738": "Boeing 737-800", "B38M": "Boeing 737 MAX 8", "B39M": "Boeing 737 MAX 9", "B744": "Boeing 747-400",
    "B748": "Boeing 747-8", "B763": "Boeing 767-300", "B772": "Boeing 777-200", "B77W": "Boeing 777-300ER",
    "B77L": "Boeing 777-200LR", "B788": "Boeing 787-8", "B789": "Boeing 787-9", "B78X": "Boeing 787-10",
    "AT72": "ATR 72", "AT76": "ATR 72-600", "E190": "Embraer 190", "A306": "Airbus A300",
    "C68A": "Cessna Citation Latitude", "GLF6": "Gulfstream G650", "EC55": "Airbus H155",
}

COMPASS = ("Bắc", "Đông Bắc", "Đông", "Đông Nam", "Nam", "Tây Nam", "Tây", "Tây Bắc")
_CALLSIGN = re.compile(r"^([A-Z]{3})(\d[0-9A-Z]{0,4})$")


def compass(degrees):
    return COMPASS[int((degrees % 360) / 45 + 0.5) % 8]


def distance_bearing(lat1, lon1, lat2, lon2):
    """Khoảng cách (km) và hướng (độ, 0 là Bắc) từ điểm 1 tới điểm 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))
    bearing = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                      math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return km, bearing % 360


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def airline(callsign):
    """Tên hãng từ số hiệu chuyến kiểu ICAO (HVN270 là Vietnam Airlines)."""
    match = _CALLSIGN.match(callsign or "")
    return AIRLINES.get(match.group(1), "") if match else ""


def flight_number(callsign):
    """Đổi số hiệu ICAO sang kiểu khách quen thấy trên vé: HVN270 thành VN270, VJC144 thành VJ144."""
    iata = {"HVN": "VN", "VJC": "VJ", "BAV": "QH", "PIC": "BL", "VAG": "VU", "SUN": "9G", "SIA": "SQ", "TGW": "TR",
            "AXM": "AK", "THA": "TG", "MAS": "MH", "CPA": "CX", "CAL": "CI", "EVA": "BR", "KAL": "KE", "AAR": "OZ",
            "JAL": "JL", "ANA": "NH", "CES": "MU", "CSN": "CZ", "CCA": "CA", "QTR": "QR", "UAE": "EK", "THY": "TK",
            "AFR": "AF", "DLH": "LH", "QFA": "QF", "PAL": "PR", "CEB": "5J", "GIA": "GA"}
    match = _CALLSIGN.match(callsign or "")
    if match and match.group(1) in iata:
        return iata[match.group(1)] + match.group(2).lstrip("0")
    return ""


def phase(alt_ft, rate, speed_kt):
    """Máy bay đang làm gì, theo độ cao và tốc độ lên xuống (ft/phút)."""
    if alt_ft is None or (alt_ft < 300 and (speed_kt or 0) < 60):
        return "dat", "Dưới đất"
    if rate is not None and rate >= 500:
        return "len", "Đang lên"
    if rate is not None and rate <= -500:
        return "ha", "Đang hạ"
    return "bay", "Đang bay bằng"


def parse(data, center=TSN):
    """Danh sách máy bay đã đọc gọn từ JSON của adsb.lol, gần tâm (sân bay hay chỗ khách) trước."""
    planes = []
    for item in (data or {}).get("ac") or []:
        if not isinstance(item, dict):
            continue
        lat, lon = _num(item.get("lat")), _num(item.get("lon"))
        if lat is None or lon is None:
            continue
        callsign = str(item.get("flight") or "").strip().upper()[:8]
        reg = str(item.get("r") or "").strip().upper()[:10]
        kind = str(item.get("t") or "").strip().upper()[:6]
        alt = item.get("alt_baro")
        alt_ft = None if alt == "ground" else _num(alt)
        speed = _num(item.get("gs"))
        rate = _num(item.get("baro_rate"))
        if rate is None:
            rate = _num(item.get("geom_rate"))
        track = _num(item.get("track"))
        if track is None:
            track = _num(item.get("true_heading"))
        km, bearing = distance_bearing(center[0], center[1], lat, lon)
        if km > RADIUS_KM * 1.05:
            continue
        key, doing = phase(alt_ft, rate, speed)
        planes.append({
            "id": str(item.get("hex") or reg or callsign)[:12],
            "callsign": callsign,
            "flight": flight_number(callsign) or callsign or reg or "Chưa rõ số hiệu",
            "airline": airline(callsign),
            "reg": reg,
            "type": TYPES.get(kind, kind),
            "alt_m": None if alt_ft is None else int(round(alt_ft * FT / 10) * 10),
            "speed_kmh": None if speed is None else int(round(speed * KT)),
            "track": None if track is None else round(track) % 360,
            "km": round(km, 1),
            "bearing": round(bearing),
            "where": compass(bearing),
            "phase": key,
            "doing": doing,
        })
    planes.sort(key=lambda plane: plane["km"])
    return planes


def take_call(near=False):
    """Còn lượt hỏi adsb.lol hôm nay không (đếm theo ngày UTC, như adsb.lol)."""
    today = datetime.now(timezone.utc).date()
    with _calls_lock:
        if _calls["day"] != today:
            _calls.update(day=today, all=0, near=0)
        if _calls["all"] >= DAILY_CALLS or (near and _calls["near"] >= NEAR_CALLS):
            return False
        _calls["all"] += 1
        _calls["near"] += 1 if near else 0
        return True


def fetch(center=TSN, near=False):
    if not take_call(near):
        return None
    key = os.environ.get("ADSB_LOL_KEY", "").strip()
    data = nguon_ngoai.get_json(URL.format(lat=center[0], lon=center[1], radius=RADIUS_NM),
                                headers={"x-api-key": key} if key else None, timeout=8)
    if not isinstance(data, dict) or "ac" not in data:
        return None
    return {"planes": parse(data, center)}


TTL = 90 if os.environ.get("ADSB_LOL_KEY") else 180
SOURCE = nguon_ngoai.Source("may-bay", lambda: fetch(), ttl=TTL, retry=180, keep=KEEP_SECONDS)


def near_source(lat, lon):
    """Nguồn số máy bay quanh một chỗ của khách (làm tròn 0,1 độ), chỉ trong bộ nhớ."""
    key = (round(lat, 1), round(lon, 1))
    with _calls_lock:
        source = _near.get(key)
        if source is None:
            source = nguon_ngoai.Source(f"may-bay-{key[0]}-{key[1]}", lambda: fetch(key, near=True), ttl=TTL,
                                        retry=180, keep=KEEP_SECONDS, persist=False)
            _near[key] = source
            while len(_near) > NEAR_MAX:
                _near.popitem(last=False)
        _near.move_to_end(key)
    return source, key


def radar_point(km, bearing):
    """Toạ độ trên mặt radar."""
    r = min(km, RADIUS_KM) / RADIUS_KM * PLOT_R
    angle = math.radians(bearing)
    return round(CENTER + r * math.sin(angle), 1), round(CENTER - r * math.cos(angle), 1)


def view(wait=0.0, place=None):
    """Mọi thứ trang Bầu trời cần cho phần máy bay. wait: chờ tối đa ngần này giây nếu chưa có số.
    place: {lat, lon, label} của khách thì radar lấy tâm ở đó, không thì ở Tân Sơn Nhất."""
    source, center = (SOURCE, TSN) if place is None else near_source(place["lat"], place["lon"])
    data = source.get(wait=wait)
    updated = source.updated()
    planes = list((data or {}).get("planes") or [])
    rings = [{"km": km, "r": round(km / RADIUS_KM * PLOT_R, 1), "label_y": round(CENTER - km / RADIUS_KM * PLOT_R + 11, 1)}
             for km in RINGS_KM]
    marks = []
    # Nhãn số hiệu chỉ cho vài chiếc gần nhất đang bay, để chữ không chồng nhau; bảng bên dưới có đủ mọi chiếc.
    labelled = {plane["id"] for plane in [p for p in planes if p["phase"] != "dat"][:6]}
    for plane in planes:
        x, y = radar_point(plane["km"], plane["bearing"])
        marks.append({**plane, "x": x, "y": y, "rotate": plane["track"] if plane["track"] is not None else 0,
                      "label": plane["id"] in labelled, "label_left": x > CENTER + 90})
    counts = {key: sum(1 for plane in planes if plane["phase"] == key) for key in ("len", "ha", "bay", "dat")}
    # Đường băng 07/25 của Tân Sơn Nhất (hướng khoảng 70 độ và 250 độ), vẽ ngắn cho dễ nhận ra tâm.
    runway = [radar_point(2.2, 70), radar_point(2.2, 250)]
    city_km, city_bearing = distance_bearing(center[0], center[1], 10.7769, 106.7009)
    center_city = radar_point(city_km, city_bearing) if city_km <= RADIUS_KM * 0.9 else None
    tsn_km, tsn_bearing = distance_bearing(center[0], center[1], TSN[0], TSN[1])
    return {
        "place": place,
        "airport": radar_point(tsn_km, tsn_bearing) if place and tsn_km <= RADIUS_KM else None,
        "has_data": data is not None,
        "quota": _quota_left(place),
        "planes": planes,
        "marks": marks,
        "counts": counts,
        "rings": rings,
        "size": SIZE,
        "center": CENTER,
        "plot_r": PLOT_R,
        "radius_km": round(RADIUS_KM),
        "runway": runway,
        "city": center_city,
        "updated": updated,
    }


def _quota_left(place):
    with _calls_lock:
        today = datetime.now(timezone.utc).date()
        if _calls["day"] != today:
            return True
        return _calls["all"] < DAILY_CALLS and (place is None or _calls["near"] < NEAR_CALLS)
