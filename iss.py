"""Trạm vũ trụ quốc tế (ISS) bay qua bầu trời TP.HCM: tính ngay trên máy từ quỹ đạo do CelesTrak công bố.

- Quỹ đạo (bộ hai dòng TLE của ISS, mã NORAD 25544) lấy từ CelesTrak, 12 giờ một lần (CelesTrak xin đừng hỏi cùng
  một số quá 2 giờ một lần). Bản gần nhất lưu ở data/ngoai/iss.json.
- Vị trí ISS tính bằng thư viện sgp4 (mô hình chuẩn cho vệ tinh). Đổi sang toạ độ quanh Trái Đất bằng góc giờ sao
  Greenwich (bỏ qua chuyển động cực, sai lệch nhỏ hơn 0,1 độ, không đáng kể khi nhìn bằng mắt).
- Nhìn thấy được khi: ISS cao trên 10 độ, ISS còn được nắng chiếu (chưa vào bóng Trái Đất), và chỗ người xem trời
  đã tối (Mặt Trời thấp hơn 6 độ dưới chân trời). Vị trí Mặt Trời tính theo công thức gần đúng của Niên giám
  Thiên văn (sai dưới 0,01 độ).
"""
import math
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

import nguon_ngoai

try:
    from sgp4.api import Satrec, jday
except ImportError:  # Thiếu thư viện thì phần ISS tự ẩn, trang vẫn chạy.
    Satrec = jday = None

URL = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"
VN = timezone(timedelta(hours=7))
HOME = (10.7769, 106.7009, 0.01)  # TP.HCM (Quận 1): vĩ độ, kinh độ, độ cao (km).
EARTH_R = 6378.137
FLATTEN = 1 / 298.257223563
MIN_ELEV = 10.0
DARK_SUN = -6.0
STEP = 30  # Giây giữa hai lần tính khi dò lượt bay.
DAYS = 30  # ISS có những tuần liền chỉ bay qua lúc trời sáng, nên tìm xa để luôn có lượt sắp tới.
MEMO_SECONDS = 1800
COMPASS = ("Bắc", "Đông Bắc", "Đông", "Đông Nam", "Nam", "Tây Nam", "Tây", "Tây Bắc")
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")


def parse_tle(text):
    """Hai dòng quỹ đạo từ bản TLE của CelesTrak (có hay không có dòng tên)."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    one = next((line for line in lines if line.startswith("1 ") and len(line) >= 69), None)
    two = next((line for line in lines if line.startswith("2 ") and len(line) >= 69), None)
    if not one or not two or one[2:7] != "25544" or two[2:7] != "25544":
        return None
    return {"line1": one[:69], "line2": two[:69]}


def fetch():
    body, _ = nguon_ngoai.get_raw(URL, {"Accept": "text/plain"}, timeout=15, limit=20_000)
    return parse_tle(body.decode("ascii", errors="replace"))


SOURCE = nguon_ngoai.Source("iss", lambda: fetch(), ttl=12 * 3600, retry=2 * 3600)


# --- Toán ---


def julian(moment):
    """(ngày Julius, phần lẻ) cho sgp4."""
    moment = moment.astimezone(timezone.utc)
    return jday(moment.year, moment.month, moment.day, moment.hour, moment.minute,
                moment.second + moment.microsecond / 1e6)


def gmst(jd_full):
    """Góc giờ sao Greenwich (radian)."""
    d = jd_full - 2451545.0
    t = d / 36525
    degrees = 280.46061837 + 360.98564736629 * d + 0.000387933 * t * t - t ** 3 / 38710000
    return math.radians(degrees % 360)


def rotate_z(vector, angle):
    c, s = math.cos(angle), math.sin(angle)
    x, y, z = vector
    return (c * x + s * y, -s * x + c * y, z)


def observer_ecef(lat, lon, height):
    phi, lam = math.radians(lat), math.radians(lon)
    e2 = FLATTEN * (2 - FLATTEN)
    n = EARTH_R / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    return ((n + height) * math.cos(phi) * math.cos(lam), (n + height) * math.cos(phi) * math.sin(lam),
            (n * (1 - e2) + height) * math.sin(phi))


def look_angles(target, observer, lat, lon):
    """(độ cao, phương vị) độ, của một điểm nhìn từ người xem (cùng hệ toạ độ quanh Trái Đất)."""
    phi, lam = math.radians(lat), math.radians(lon)
    dx, dy, dz = (target[i] - observer[i] for i in range(3))
    east = -math.sin(lam) * dx + math.cos(lam) * dy
    north = -math.sin(phi) * math.cos(lam) * dx - math.sin(phi) * math.sin(lam) * dy + math.cos(phi) * dz
    up = math.cos(phi) * math.cos(lam) * dx + math.cos(phi) * math.sin(lam) * dy + math.sin(phi) * dz
    elev = math.degrees(math.atan2(up, math.hypot(east, north)))
    azim = math.degrees(math.atan2(east, north)) % 360
    return elev, azim


def sun_direction(jd_full):
    """Hướng Mặt Trời (véc tơ đơn vị, hệ xích đạo) theo công thức gần đúng của Niên giám Thiên văn."""
    n = jd_full - 2451545.0
    mean_lon = math.radians((280.460 + 0.9856474 * n) % 360)
    anomaly = math.radians((357.528 + 0.9856003 * n) % 360)
    ecliptic = mean_lon + math.radians(1.915) * math.sin(anomaly) + math.radians(0.020) * math.sin(2 * anomaly)
    tilt = math.radians(23.439 - 0.0000004 * n)
    return (math.cos(ecliptic), math.cos(tilt) * math.sin(ecliptic), math.sin(tilt) * math.sin(ecliptic))


def earth_radius(lat):
    """Bán kính Trái Đất ở một vĩ độ (Trái Đất hơi dẹt ở hai cực)."""
    b = EARTH_R * (1 - FLATTEN)
    c, s = math.cos(lat), math.sin(lat)
    return math.sqrt(((EARTH_R ** 2 * c) ** 2 + (b ** 2 * s) ** 2) / ((EARTH_R * c) ** 2 + (b * s) ** 2))


def sunlit(position, sun):
    """ISS còn được nắng chiếu không (bóng Trái Đất coi như hình trụ)."""
    along = sum(position[i] * sun[i] for i in range(3))
    if along > 0:
        return True
    across = math.sqrt(max(0.0, sum(c * c for c in position) - along * along))
    return across > EARTH_R


class Orbit:
    def __init__(self, tle, lat=HOME[0], lon=HOME[1]):
        self.sat = Satrec.twoline2rv(tle["line1"], tle["line2"])
        height = HOME[2]
        self.lat, self.lon = lat, lon
        self.observer = observer_ecef(lat, lon, height)

    def state(self, moment):
        """Mọi thứ cần biết lúc `moment`: độ cao, phương vị, có nắng chiếu, trời tối chưa, vĩ độ, kinh độ dưới chân ISS."""
        jd, fr = julian(moment)
        error, position, velocity = self.sat.sgp4(jd, fr)
        if error:
            return None
        angle = gmst(jd + fr)
        earth_fixed = rotate_z(position, angle)
        elev, azim = look_angles(earth_fixed, self.observer, self.lat, self.lon)
        sun = sun_direction(jd + fr)
        sun_fixed = rotate_z(tuple(c * 149_597_870.7 for c in sun), angle)
        sun_elev, _ = look_angles(sun_fixed, self.observer, self.lat, self.lon)
        x, y, z = earth_fixed
        return {
            "elev": elev, "azim": azim, "lit": sunlit(position, sun), "dark": sun_elev < DARK_SUN,
            "lat": math.degrees(math.atan2(z, math.hypot(x, y))), "lon": (math.degrees(math.atan2(y, x)) + 540) % 360 - 180,
            "height": math.sqrt(sum(c * c for c in position)) - earth_radius(math.atan2(z, math.hypot(x, y))),
            "speed": math.sqrt(sum(c * c for c in velocity)) * 3600,
        }


def compass(degrees):
    return COMPASS[int((degrees % 360) / 45 + 0.5) % 8]


def passes(tle, start, days=DAYS, lat=HOME[0], lon=HOME[1]):
    """Các lượt ISS lên cao hơn 10 độ trên một chỗ (mặc định TP.HCM) trong `days` ngày, kèm đoạn nhìn thấy được."""
    orbit = Orbit(tle, lat, lon)
    out, current = [], None
    moment, end = start, start + timedelta(days=days)
    while moment <= end:
        state = orbit.state(moment)
        if state is None:
            break
        if state["elev"] >= MIN_ELEV:
            if current is None:
                current = {"start": moment, "start_az": state["azim"], "max": state["elev"], "max_at": moment,
                           "max_az": state["azim"], "seen": []}
            if state["elev"] > current["max"]:
                current.update(max=state["elev"], max_at=moment, max_az=state["azim"])
            current["end"], current["end_az"] = moment, state["azim"]
            if state["lit"] and state["dark"]:
                current["seen"].append((moment, state["azim"], state["elev"]))
        elif current is not None:
            out.append(current)
            current = None
        moment += timedelta(seconds=STEP)
    return out


def pass_view(item):
    """Một lượt nhìn thấy được, viết cho khách đọc (giờ Việt Nam)."""
    seen = item["seen"]
    first, last = seen[0], seen[-1]
    start = first[0].astimezone(VN)
    highest = max(elev for _, _, elev in seen)
    minutes = max(1, round((last[0] - first[0]).total_seconds() / 60))
    if highest >= 60:
        ease = "Bay gần ngay trên đầu, rất dễ thấy"
    elif highest >= 35:
        ease = "Cao, dễ thấy"
    else:
        ease = "Khá thấp, cần chỗ nhìn thoáng về hướng đó"
    return {
        "date": f"{WEEKDAYS[start.weekday()]} {start.strftime('%d/%m')}",
        "time": start.strftime("%H:%M"),
        "iso": start.isoformat(timespec="minutes"),
        "from": compass(first[1]),
        "to": compass(last[1]),
        "max": round(highest),
        "minutes": minutes,
        "ease": ease,
        # ISS ra khỏi nắng giữa chừng thì tắt dần giữa trời, không đi hết tới chân trời.
        "fades": last[2] > MIN_ELEV + 2 and item["end"] > last[0],
    }


_memo = OrderedDict()
MEMO_MAX = 16  # TP.HCM và vài chỗ khách vừa hỏi (làm tròn 0,1 độ), chỉ trong bộ nhớ.


def visible_passes(tle, now, lat=HOME[0], lon=HOME[1]):
    """Các lượt nhìn thấy được (cao từ 20 độ khi thấy), tính lại mỗi 30 phút hay khi quỹ đạo mới về."""
    lat, lon = round(lat, 1), round(lon, 1)
    key = (tle["line1"], lat, lon)
    cached = _memo.get(key)
    if cached and 0 <= (now - cached[0]).total_seconds() < MEMO_SECONDS:
        return [item for item in cached[1] if item["at"] > now]
    found = passes(tle, now, lat=lat, lon=lon)
    keep = [{**pass_view(item), "at": item["seen"][-1][0]} for item in found
            if item["seen"] and max(elev for _, _, elev in item["seen"]) >= 20]
    _memo[key] = (now, keep)
    while len(_memo) > MEMO_MAX:
        _memo.popitem(last=False)
    return keep


def view(now=None, wait=0.0, place=None):
    """Phần ISS của trang Bầu trời: vị trí lúc này, và các lượt nhìn thấy được trong 30 ngày tới.
    place: {lat, lon, label} của khách thì tính cho chỗ đó (ngay trên máy, không gửi toạ độ đi đâu)."""
    lat, lon = (place["lat"], place["lon"]) if place else HOME[:2]
    if Satrec is None:
        return None
    tle = SOURCE.get(wait=wait)
    if not tle:
        return {"has_data": False, "visible": [], "now": None, "updated": None}
    now = now or datetime.now(timezone.utc)
    try:
        visible = visible_passes(tle, now, lat, lon)
        here = Orbit(tle, lat, lon).state(now)
    except (ValueError, KeyError, TypeError):
        return {"has_data": False, "visible": [], "now": None, "updated": None}
    soon = [item for item in visible if (item["at"] - now).total_seconds() < 10 * 86400]
    return {
        "has_data": True,
        "place": place,
        "visible": visible[:5],
        "soon": len(soon),
        "now": None if here is None else {
            "lat": round(here["lat"], 1), "lon": round(here["lon"], 1), "height": round(here["height"]),
            "speed": int(round(here["speed"], -2)), "elev": round(here["elev"]),
            "above": here["elev"] > 0,
        },
        "updated": SOURCE.updated(),
        "days": DAYS,
    }
