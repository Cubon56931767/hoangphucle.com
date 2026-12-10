"""Bản đồ dùng chung cho hai trang /khach-ghe-tham và /noi-da-di.

Hai phần:
1. Nền bản đồ: hình các nước từ Natural Earth (phạm vi công cộng), qua gói world-atlas 2.0.2 (giấy phép ISC).
   Lệnh `dung` bên dưới tự giải mã TopoJSON (cung, mã hoá chênh lệch, phép biến đổi), chiếu bằng phép chiếu
   Equal Earth (Šavrič, Patterson, Jenny 2018), làm gọn đường viền (Douglas-Peucker) rồi ghi một file nhỏ
   static/ban-do/nen.json. Trang chỉ đọc file đó, không tải gì từ mạng lúc chạy.
   Hai khung nhìn: cả thế giới (bỏ châu Nam Cực) và Việt Nam cùng Biển Đông. Quần đảo Hoàng Sa và Trường Sa
   được vẽ và ghi tên là của Việt Nam; đảo ở hai quần đảo này trong dữ liệu gốc (nếu có) bị bỏ khỏi nước khác.
2. Bảng thành phố: từ GeoNames cities15000 (giấy phép CC BY 4.0), lọc gọn thành static/ban-do/thanh-pho.tsv.
   Dùng để tìm thành phố trong trang quản trị và để đổi toạ độ ra thành phố ngay trên máy (noi_da_di.py),
   không gửi toạ độ đi đâu. Tên tỉnh ở Việt Nam theo 34 đơn vị hành chính cấp tỉnh từ ngày 1/7/2025
   (Nghị quyết 202/2025/QH15), GeoNames đã dùng sẵn mã tỉnh mới; tên có dấu do file này tự giữ.

File này chỉ dùng thư viện chuẩn của Python, để chạy được cả trên laptop lẫn Mac Mini.

Dựng lại hai file (chỉ cần khi muốn đổi độ chi tiết hay bảng thành phố):
    1. Tải một lần vào tmp/ban-do/ (thư mục không vào git):
       https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-50m.json
       https://download.geonames.org/export/dump/cities15000.zip
       https://download.geonames.org/export/dump/admin1CodesASCII.txt
       https://download.geonames.org/export/dump/countryInfo.txt
    2. .venv/bin/python ban_do.py dung
"""
import json
import math
import re
import sys
import unicodedata
import zipfile
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "static" / "ban-do"
NEN_FILE = OUT_DIR / "nen.json"
CITY_FILE = OUT_DIR / "thanh-pho.tsv"
SRC_DIR = BASE_DIR / "tmp" / "ban-do"

EARTH_KM = 6371.0
# Equal Earth (Šavrič, Patterson, Jenny 2018).
A1, A2, A3, A4 = 1.340264, -0.081106, 0.000893, 0.003796
EE_M = math.sqrt(3) / 2

# Hai khung nhìn. Toạ độ trong file nền là số nguyên theo khung (viewBox) của từng bản đồ.
VIEWS = {
    "the-gioi": {"lon0": 0.0, "width": 1000, "lon": (-180.0, 180.0), "lat": (-57.0, 84.0),
                 "tolerance": 0.75, "min_area": 3.0},
    "viet-nam": {"lon0": 108.0, "width": 600, "lon": (100.2, 117.2), "lat": (7.2, 23.8),
                 "tolerance": 0.55, "min_area": 0.6},
}
VIEW_NAMES = {"the-gioi": "Thế giới", "viet-nam": "Việt Nam"}
VIEW_MARGIN = 8  # Cắt hình rộng hơn khung một chút, để nét cắt không lộ ra ở mép.
ANTARCTICA = "AQ"

# Hai quần đảo của Việt Nam. Vài đảo, đá tiêu biểu (vĩ độ, kinh độ), vẽ thành chấm nhỏ cùng màu đất liền Việt Nam.
HOANG_SA = ((16.834, 112.338), (16.534, 111.609), (15.784, 111.201), (16.668, 112.728), (16.450, 111.712),
            (16.950, 112.260))
TRUONG_SA = ((8.644, 111.920), (11.429, 114.333), (10.377, 114.365), (10.182, 114.364), (9.885, 114.330),
             (7.867, 112.917), (11.055, 114.284), (10.680, 114.425), (8.950, 113.680), (8.850, 112.200),
             (9.430, 112.900))
# Vùng quanh hai quần đảo (vĩ độ, kinh độ): hình đảo nước khác nằm trong đây thì bỏ khỏi nước đó.
ISLAND_BOXES = (((15.4, 17.4), (110.9, 113.0)), ((7.2, 12.0), (111.2, 116.2)))
# Nhãn trên bản đồ Việt Nam: (chữ, vĩ độ, kinh độ, lớp CSS).
VN_LABELS = (
    ("Việt Nam", 14.2, 108.05, "bd-nhan-vn"),
    ("Biển Đông", 13.6, 114.6, "bd-nhan-bien"),
    ("Quần đảo Hoàng Sa", 17.75, 112.1, "bd-nhan-dao"),
    ("(Việt Nam)", 17.35, 112.1, "bd-nhan-dao-phu"),
    ("Quần đảo Trường Sa", 12.45, 113.9, "bd-nhan-dao"),
    ("(Việt Nam)", 12.05, 113.9, "bd-nhan-dao-phu"),
    ("Trung Quốc", 23.35, 111.6, "bd-nhan-nuoc"),
    ("Lào", 19.6, 102.45, "bd-nhan-nuoc"),
    ("Thái Lan", 15.6, 101.75, "bd-nhan-nuoc"),
    ("Campuchia", 12.8, 104.8, "bd-nhan-nuoc"),
)

# Tên nước tiếng Việt theo mã ISO 3166-1. Nước không có ở đây thì dùng tên tiếng Anh trong bảng của GeoNames.
COUNTRY_VI = {
    "VN": "Việt Nam", "LA": "Lào", "KH": "Campuchia", "TH": "Thái Lan", "MM": "Myanmar", "MY": "Malaysia",
    "SG": "Singapore", "ID": "Indonesia", "PH": "Philippines", "BN": "Brunei", "TL": "Đông Timor",
    "CN": "Trung Quốc", "TW": "Đài Loan", "HK": "Hồng Kông", "MO": "Ma Cao", "JP": "Nhật Bản", "KR": "Hàn Quốc",
    "KP": "Triều Tiên", "MN": "Mông Cổ", "IN": "Ấn Độ", "PK": "Pakistan", "BD": "Bangladesh", "LK": "Sri Lanka",
    "NP": "Nepal", "BT": "Bhutan", "MV": "Maldives", "AF": "Afghanistan", "IR": "Iran", "IQ": "Iraq",
    "SA": "Ả Rập Xê Út", "AE": "UAE", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "YE": "Yemen",
    "BH": "Bahrain", "JO": "Jordan", "IL": "Israel", "PS": "Palestine", "LB": "Liban", "SY": "Syria",
    "TR": "Thổ Nhĩ Kỳ", "CY": "Síp", "GE": "Gruzia", "AM": "Armenia", "AZ": "Azerbaijan", "KZ": "Kazakhstan",
    "UZ": "Uzbekistan", "TM": "Turkmenistan", "KG": "Kyrgyzstan", "TJ": "Tajikistan", "RU": "Nga",
    "UA": "Ukraina", "BY": "Belarus", "PL": "Ba Lan", "CZ": "Séc", "SK": "Slovakia", "HU": "Hungary",
    "RO": "Romania", "BG": "Bulgaria", "MD": "Moldova", "RS": "Serbia", "HR": "Croatia", "SI": "Slovenia",
    "BA": "Bosnia và Herzegovina", "ME": "Montenegro", "MK": "Bắc Macedonia", "AL": "Albania", "XK": "Kosovo",
    "GR": "Hy Lạp", "IT": "Ý", "ES": "Tây Ban Nha", "PT": "Bồ Đào Nha", "FR": "Pháp", "DE": "Đức", "AT": "Áo",
    "CH": "Thụy Sĩ", "BE": "Bỉ", "NL": "Hà Lan", "LU": "Luxembourg", "GB": "Anh", "IE": "Ireland",
    "IS": "Iceland", "NO": "Na Uy", "SE": "Thụy Điển", "FI": "Phần Lan", "DK": "Đan Mạch", "EE": "Estonia",
    "LV": "Latvia", "LT": "Litva", "MT": "Malta", "MC": "Monaco", "LI": "Liechtenstein", "AD": "Andorra",
    "SM": "San Marino", "VA": "Vatican", "US": "Mỹ", "CA": "Canada", "MX": "Mexico", "GT": "Guatemala",
    "BZ": "Belize", "HN": "Honduras", "SV": "El Salvador", "NI": "Nicaragua", "CR": "Costa Rica",
    "PA": "Panama", "CU": "Cuba", "JM": "Jamaica", "HT": "Haiti", "DO": "Cộng hòa Dominica", "BS": "Bahamas",
    "PR": "Puerto Rico", "TT": "Trinidad và Tobago", "CO": "Colombia", "VE": "Venezuela", "EC": "Ecuador",
    "PE": "Peru", "BO": "Bolivia", "BR": "Brazil", "CL": "Chile", "AR": "Argentina", "UY": "Uruguay",
    "PY": "Paraguay", "GY": "Guyana", "SR": "Suriname", "EG": "Ai Cập", "LY": "Libya", "TN": "Tunisia",
    "DZ": "Algeria", "MA": "Maroc", "SD": "Sudan", "SS": "Nam Sudan", "ET": "Ethiopia", "KE": "Kenya",
    "TZ": "Tanzania", "UG": "Uganda", "RW": "Rwanda", "NG": "Nigeria", "GH": "Ghana", "SN": "Senegal",
    "CI": "Bờ Biển Ngà", "CM": "Cameroon", "ZA": "Nam Phi", "NA": "Namibia", "BW": "Botswana",
    "ZW": "Zimbabwe", "ZM": "Zambia", "MZ": "Mozambique", "MG": "Madagascar", "AO": "Angola",
    "CD": "CHDC Congo", "CG": "Congo", "SO": "Somalia", "ML": "Mali", "NE": "Niger", "TD": "Tchad",
    "MU": "Mauritius", "SC": "Seychelles", "AU": "Úc", "NZ": "New Zealand", "PG": "Papua New Guinea",
    "FJ": "Fiji", "GL": "Greenland", "GU": "Guam", "NC": "Nouvelle-Calédonie", "PF": "Polynésie thuộc Pháp",
}

# 34 tỉnh, thành phố từ ngày 1/7/2025, theo mã của GeoNames (cũng là mã tỉnh mới của Việt Nam).
VN_PROVINCES = {
    "01": "Hà Nội", "04": "Cao Bằng", "08": "Tuyên Quang", "11": "Điện Biên", "12": "Lai Châu", "14": "Sơn La",
    "15": "Lào Cai", "19": "Thái Nguyên", "20": "Lạng Sơn", "22": "Quảng Ninh", "24": "Bắc Ninh", "25": "Phú Thọ",
    "31": "Hải Phòng", "33": "Hưng Yên", "37": "Ninh Bình", "38": "Thanh Hóa", "40": "Nghệ An", "42": "Hà Tĩnh",
    "44": "Quảng Trị", "46": "Huế", "48": "Đà Nẵng", "51": "Quảng Ngãi", "52": "Gia Lai", "56": "Khánh Hòa",
    "66": "Đắk Lắk", "68": "Lâm Đồng", "75": "Đồng Nai", "79": "TP. Hồ Chí Minh", "80": "Tây Ninh",
    "82": "Đồng Tháp", "86": "Vĩnh Long", "91": "An Giang", "92": "Cần Thơ", "96": "Cà Mau",
}
# Tên thành phố Việt Nam mà GeoNames viết không dấu hay viết khác cách người Việt quen gọi.
VN_CITY_NAMES = {
    "Hanoi": "Hà Nội", "Ho Chi Minh City": "TP. Hồ Chí Minh", "Haiphong": "Hải Phòng", "Da Nang": "Đà Nẵng",
    "Qui Nhon": "Quy Nhơn", "Hoi An": "Hội An", "Mui Ne": "Mũi Né", "Phu Quoc": "Phú Quốc",
    "Long Bien": "Long Biên", "Sa Dec": "Sa Đéc", "Dien Bien Phu": "Điện Biên Phủ", "Ba Dinh": "Ba Đình",
    "Hoang Cau": "Hoàng Cầu", "Huế": "Huế", "Nha Trang": "Nha Trang", "Vinh": "Vinh",
    "Đưc Trọng": "Đức Trọng",
}
# Cách gõ khác khi tìm (không dấu, viết liền), thêm vào tên khác của thành phố.
VN_ALIASES = {
    "TP. Hồ Chí Minh": ("Sài Gòn", "Saigon", "TPHCM", "TP.HCM", "HCM", "Ho Chi Minh"),
    "Hà Nội": ("Hanoi", "HN"), "Đà Nẵng": ("Danang",), "Huế": ("Hue",),
}
# Vài nơi du lịch quen thuộc ở Việt Nam mà bảng GeoNames (từ 15.000 dân) không có: (tên, mã tỉnh, vĩ độ, kinh độ).
VN_EXTRA = (
    ("Sa Pa", "15", 22.34, 103.84), ("Côn Đảo", "79", 8.68, 106.61), ("Mộc Châu", "14", 20.85, 104.64),
    ("Mai Châu", "25", 20.66, 105.08), ("Cát Bà", "31", 20.73, 107.05), ("Tam Đảo", "25", 21.46, 105.65),
    ("Đồng Văn", "08", 23.28, 105.36), ("Lý Sơn", "51", 15.38, 109.12), ("Cù Lao Chàm", "48", 15.95, 108.51),
    ("Phong Nha", "44", 17.59, 106.28), ("Bà Nà", "48", 15.99, 107.99), ("Tam Cốc", "37", 20.22, 105.92),
)
# Tên tiếng Việt quen dùng cho một số thành phố nước ngoài (theo cách gọi trên báo chí, giống san_bay.py).
FOREIGN_VI = {
    "Beijing": "Bắc Kinh", "Shanghai": "Thượng Hải", "Guangzhou": "Quảng Châu", "Shenzhen": "Thâm Quyến",
    "Chengdu": "Thành Đô", "Kunming": "Côn Minh", "Nanning": "Nam Ninh", "Hangzhou": "Hàng Châu",
    "Xiamen": "Hạ Môn", "Chongqing": "Trùng Khánh", "Taipei": "Đài Bắc", "Kaohsiung": "Cao Hùng",
    "Taichung": "Đài Trung", "Vientiane": "Viêng Chăn", "Phnom Penh": "Phnôm Pênh", "Moscow": "Moskva",
    "Rome": "Roma", "Milan": "Milano", "Prague": "Praha", "Hong Kong": "Hồng Kông", "Macau": "Ma Cao",
    "Nanjing": "Nam Kinh", "Wuhan": "Vũ Hán", "Xi'an": "Tây An", "Tianjin": "Thiên Tân", "Guilin": "Quế Lâm",
    "Suzhou": "Tô Châu", "Harbin": "Cáp Nhĩ Tân", "Dalian": "Đại Liên", "Qingdao": "Thanh Đảo",
    "Fuzhou": "Phúc Châu", "Changsha": "Trường Sa (Hồ Nam)", "Pyongyang": "Bình Nhưỡng",
}
# Nơi có nhiều thành phố cấp quận nằm sát nhau (Hà Nội, Tokyo...): thành phố nhỏ nằm trong bán kính này của
# một thành phố lớn gấp 3 lần trở lên thì gộp vào thành phố lớn.
MERGE_RATIO = 3
SKIP_CODES = {"PPLX", "PPLL", "PPLH", "PPLQ", "PPLW", "PPLR", "STLMT", "PPLF", "PPLCH"}
# Ngưỡng dân số theo nước, để bảng đủ gọn (dưới 300 KB cả nền bản đồ).
NEAR = {"LA", "KH", "TH"}
REGION = {"MY", "SG", "ID", "PH", "BN", "MM", "TL", "JP", "KR", "TW", "HK", "MO"}
STUDY = {"GB", "IE"}
EUROPE = {"FR", "DE", "IT", "ES", "PT", "NL", "BE", "LU", "CH", "AT", "CZ", "PL", "SE", "NO", "DK", "FI",
          "IS", "GR", "HU", "SK", "SI", "HR", "EE", "LV", "LT", "MT", "CY"}


def population_floor(country):
    if country == "VN":
        return 0
    if country in NEAR:
        return 40_000
    if country in REGION or country in STUDY:
        return 70_000
    if country in EUROPE or country in ("AU", "NZ", "SG", "US", "CA"):
        return 100_000
    return 200_000


# --- Chữ ---

# Chữ đ, và chữ Ð (eth) mà GeoNames đôi khi dùng nhầm thay cho Đ.
_D = str.maketrans({"đ": "d", "Đ": "D", "ð": "d", "Ð": "D"})
_VN_D = str.maketrans({"ð": "đ", "Ð": "Đ"})
# Tiền tố đơn vị hành chính trong tên GeoNames ("Thị Trấn Đông Triều"): bỏ đi, chỉ giữ tên nơi.
VN_PREFIX = re.compile(r"^(?:thị trấn|thành phố|thị xã|huyện|xã|quận)\s+", re.IGNORECASE)
VN_SKIP = {"Cẩm Phả Mines"}


def fold(text):
    """"Hồ Chí Minh" -> "ho chi minh": bỏ dấu, viết thường, chỉ giữ chữ và số, cách nhau một dấu cách."""
    text = unicodedata.normalize("NFD", str(text).translate(_D))
    text = "".join(char for char in text if not unicodedata.combining(char)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def squash(text):
    return fold(text).replace(" ", "")


def country_name(code, fallback=""):
    code = (code or "").upper()
    if code in COUNTRY_VI:
        return COUNTRY_VI[code]
    names = _country_names()
    return names.get(code) or fallback or code


def known_country(code):
    """Mã nước có thật (theo bảng của GeoNames), không phải mã lạ như XX hay ZZ."""
    return isinstance(code, str) and len(code) == 2 and (code in COUNTRY_VI or code in _country_names())


@lru_cache(maxsize=1)
def _country_names():
    """Tên tiếng Anh của mọi nước, ghi kèm trong bảng thành phố (dòng bắt đầu bằng '!')."""
    names = {}
    for line in _city_lines():
        if line.startswith("!"):
            parts = line[1:].split("\t")
            if len(parts) == 2:
                names[parts[0]] = parts[1]
    return names


# --- Toán ---


def distance_km(lat1, lon1, lat2, lon2):
    """Khoảng cách theo vòng tròn lớn (công thức haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def equal_earth(lon, lat, lon0=0.0):
    """Phép chiếu Equal Earth, kết quả theo bán kính 1, trục y hướng lên."""
    delta = lon - lon0
    if delta > 180 + 1e-9:
        delta -= 360
    elif delta < -180 - 1e-9:
        delta += 360
    lam = math.radians(delta)
    theta = math.asin(EE_M * math.sin(math.radians(max(-90.0, min(90.0, lat)))))
    t2 = theta * theta
    t6 = t2 * t2 * t2
    x = lam * math.cos(theta) / (EE_M * (A1 + 3 * A2 * t2 + t6 * (7 * A3 + 9 * A4 * t2)))
    y = theta * (A1 + A2 * t2 + t6 * (A3 + A4 * t2))
    return x, y


def view_frame(name):
    """Khung của một bản đồ: lon0, hệ số phóng k, gốc x0, y0 (để đổi về toạ độ khung), rộng w, cao h."""
    spec = VIEWS[name]
    lon_min, lon_max = spec["lon"]
    lat_min, lat_max = spec["lat"]
    xs, ys = [], []
    for step in range(41):
        lon = lon_min + (lon_max - lon_min) * step / 40
        lat = lat_min + (lat_max - lat_min) * step / 40
        for point in ((lon, lat_min), (lon, lat_max), (lon_min, lat), (lon_max, lat), (lon, 0.0)
                      if lat_min < 0 < lat_max else (lon, lat_min)):
            x, y = equal_earth(point[0], point[1], spec["lon0"])
            xs.append(x)
            ys.append(y)
    if name == "viet-nam":
        # Khung chữ nhật nằm trọn trong dải kinh độ, vĩ độ đã chọn (mép cong của phép chiếu không lộ ra).
        x0 = max(equal_earth(lon_min, lat, spec["lon0"])[0] for lat in (lat_min, lat_max))
        x1 = min(equal_earth(lon_max, lat, spec["lon0"])[0] for lat in (lat_min, lat_max))
        y0, y1 = max(ys), min(ys)
    else:
        x0, x1, y0, y1 = min(xs), max(xs), max(ys), min(ys)
    k = spec["width"] / (x1 - x0)
    return {"lon0": spec["lon0"], "k": k, "x0": x0, "y0": y0, "w": spec["width"], "h": round((y0 - y1) * k)}


def project(frame, lat, lon):
    """Toạ độ trong khung (viewBox) của một điểm, cùng phép chiếu với nền bản đồ."""
    x, y = equal_earth(lon, lat, frame["lon0"])
    return round((x - frame["x0"]) * frame["k"], 1), round((frame["y0"] - y) * frame["k"], 1)


def inside(frame, x, y, margin=0):
    return -margin <= x <= frame["w"] + margin and -margin <= y <= frame["h"] + margin


# --- Giải mã TopoJSON ---


def decode_arcs(topology):
    """Các cung của TopoJSON thành danh sách điểm (kinh độ, vĩ độ).
    Có "transform" thì toạ độ đã lượng tử hoá và mã hoá chênh lệch: cộng dồn rồi nhân scale, cộng translate."""
    transform = topology.get("transform")
    arcs = []
    for arc in topology["arcs"]:
        if transform:
            (sx, sy), (tx, ty) = transform["scale"], transform["translate"]
            x = y = 0
            points = []
            for dx, dy, *_ in arc:
                x += dx
                y += dy
                points.append((x * sx + tx, y * sy + ty))
        else:
            points = [(float(point[0]), float(point[1])) for point in arc]
        arcs.append(points)
    return arcs


def ring_points(indexes, arcs):
    """Một vòng khép kín từ các số thứ tự cung. Số âm ~i là cung i đi ngược. Điểm nối giữa hai cung chỉ giữ một lần."""
    points = []
    for index in indexes:
        arc = arcs[index] if index >= 0 else arcs[~index][::-1]
        points.extend(arc if not points else arc[1:])
    return points


def geometry_polygons(geometry):
    """Polygon hay MultiPolygon thành danh sách đa giác, mỗi đa giác là danh sách vòng (số thứ tự cung)."""
    kind = geometry.get("type")
    if kind == "Polygon":
        return [geometry["arcs"]]
    if kind == "MultiPolygon":
        return list(geometry["arcs"])
    return []


# --- Làm gọn, cắt, viết đường ---


def simplify(points, tolerance):
    """Douglas-Peucker, giữ hai đầu (cung dùng chung giữa hai nước nên hai bên vẫn khớp nhau)."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    limit = tolerance * tolerance
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = points[first], points[last]
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        best, best_index = -1.0, -1
        for index in range(first + 1, last):
            px, py = points[index]
            if length:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
                qx, qy = ax + t * dx - px, ay + t * dy - py
            else:
                qx, qy = ax - px, ay - py
            gap = qx * qx + qy * qy
            if gap > best:
                best, best_index = gap, index
        if best > limit:
            keep[best_index] = True
            stack.append((first, best_index))
            stack.append((best_index, last))
    return [point for point, kept in zip(points, keep) if kept]


def clip_ring(points, x_min, y_min, x_max, y_max):
    """Cắt một vòng theo hình chữ nhật (Sutherland-Hodgman)."""
    def cut(points, inside_test, cross):
        out = []
        for index, current in enumerate(points):
            previous = points[index - 1]
            if inside_test(current):
                if not inside_test(previous):
                    out.append(cross(previous, current))
                out.append(current)
            elif inside_test(previous):
                out.append(cross(previous, current))
        return out

    def at_x(edge):
        return lambda a, b: (edge, a[1] + (b[1] - a[1]) * (edge - a[0]) / (b[0] - a[0]))

    def at_y(edge):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (edge - a[1]) / (b[1] - a[1]), edge)

    for test, cross in ((lambda p: p[0] >= x_min, at_x(x_min)), (lambda p: p[0] <= x_max, at_x(x_max)),
                        (lambda p: p[1] >= y_min, at_y(y_min)), (lambda p: p[1] <= y_max, at_y(y_max))):
        if not points:
            break
        points = cut(points, test, cross)
    return points


def split_antimeridian(points):
    """Vòng (kinh độ, vĩ độ) vắt qua kinh tuyến 180: dời phần kinh độ âm sang +360 cho liền, cắt ở 180,
    rồi dời nửa bên kia về lại. Trả về các nửa còn đủ điểm."""
    unwrapped = [(lon + 360 if lon < 0 else lon, lat) for lon, lat in points]
    east = clip_ring(unwrapped, -1e9, -1e9, 180.0, 1e9)
    west = [(lon - 360, lat) for lon, lat in clip_ring(unwrapped, 180.0, -1e9, 1e9, 1e9)]
    return [half for half in (east, west) if len(half) >= 3]


def ring_area(points):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]))) / 2


def _numbers(values):
    """Dãy số cho thuộc tính d, bỏ dấu cách trước số âm cho gọn."""
    out = []
    for value in values:
        text = str(value)
        if out and not text.startswith("-"):
            out.append(" ")
        out.append(text)
    return "".join(out)


def ring_path(points):
    """Vòng đã làm tròn thành "M x y l dx dy ... z". Ít hơn 3 điểm khác nhau thì bỏ."""
    rounded = []
    for x, y in points:
        point = (round(x), round(y))
        if not rounded or rounded[-1] != point:
            rounded.append(point)
    if len(rounded) > 1 and rounded[0] == rounded[-1]:
        rounded.pop()
    if len(set(rounded)) < 3:
        return ""
    moves = []
    for (px, py), (x, y) in zip(rounded, rounded[1:]):
        moves += [x - px, y - py]
    return f"M{rounded[0][0]} {rounded[0][1]}l{_numbers(moves)}z"


# --- Dựng file nền ---


def _in_island_box(points):
    lat = sum(point[1] for point in points) / len(points)
    lon = sum(point[0] for point in points) / len(points)
    return any(a <= lat <= b and c <= lon <= d for (a, b), (c, d) in ISLAND_BOXES)


def build_views(topology, numeric_to_iso, report=None):
    """Mọi khung nhìn: {tên: {khung..., "nuoc": {mã nước: đường d}}}."""
    arcs = decode_arcs(topology)
    geometries = topology["objects"]["countries"]["geometries"]
    named = {"Kosovo": "XK", "N. Cyprus": "CY", "Somaliland": "SO"}
    result = {}
    for name, spec in VIEWS.items():
        frame = view_frame(name)
        lon_min, lon_max = spec["lon"]
        lat_min, lat_max = spec["lat"]
        cache = {}

        def projected_arc(index):
            if index not in cache:
                points = [project_raw(frame, lon, lat) for lon, lat in arcs[index]]
                cache[index] = simplify(points, spec["tolerance"])
            return cache[index]

        paths = {}
        for geometry in geometries:
            code = numeric_to_iso.get(str(geometry.get("id", "")).zfill(3)) if geometry.get("id") else None
            code = code or named.get(geometry.get("properties", {}).get("name", ""), "_")
            if code == ANTARCTICA:
                continue
            parts = []
            for polygon in geometry_polygons(geometry):
                outer = ring_points(polygon[0], arcs)
                if not outer:
                    continue
                if code != "VN" and _in_island_box(outer):
                    if report is not None:
                        report.append(f"Bỏ đảo của {code} ở Hoàng Sa/Trường Sa ({name})")
                    continue
                lons = [point[0] for point in outer]
                lats = [point[1] for point in outer]
                if name != "the-gioi" and (max(lons) < lon_min - 4 or min(lons) > lon_max + 4
                                           or max(lats) < lat_min - 4 or min(lats) > lat_max + 4):
                    continue
                for ring_index, indexes in enumerate(polygon):
                    raw = ring_points(indexes, arcs)
                    if any(abs(b[0] - a[0]) > 180 for a, b in zip(raw, raw[1:])):
                        # Vòng vắt qua kinh tuyến 180 (vùng Chukotka của Nga): tách làm hai nửa rồi mới chiếu.
                        pieces = [[project_raw(frame, lon, lat) for lon, lat in half]
                                  for half in split_antimeridian(raw)]
                        pieces = [simplify(piece, spec["tolerance"]) for piece in pieces]
                    else:
                        points = []
                        for index in indexes:
                            arc = projected_arc(index) if index >= 0 else projected_arc(~index)[::-1]
                            points.extend(arc if not points else arc[1:])
                        pieces = [points]
                    kept = False
                    for points in pieces:
                        points = clip_ring(points, -VIEW_MARGIN, -VIEW_MARGIN, frame["w"] + VIEW_MARGIN,
                                           frame["h"] + VIEW_MARGIN)
                        # Đảo quá nhỏ thì bỏ, trừ đảo của Việt Nam.
                        if len(points) < 3 or (code != "VN" and ring_area(points) < spec["min_area"]):
                            continue
                        path = ring_path(points)
                        if path:
                            parts.append(path)
                            kept = True
                    if ring_index == 0 and not kept:
                        break  # Vòng ngoài đã bỏ thì bỏ luôn các lỗ bên trong.
            if parts:
                paths[code] = paths.get(code, "") + "".join(parts)
        result[name] = {**{key: round(value, 6) if isinstance(value, float) else value
                           for key, value in frame.items()}, "nuoc": dict(sorted(paths.items()))}
    return result


def project_raw(frame, lon, lat):
    x, y = equal_earth(lon, lat, frame["lon0"])
    return (x - frame["x0"]) * frame["k"], (frame["y0"] - y) * frame["k"]


def read_country_info(path):
    """countryInfo.txt của GeoNames: {số ISO: mã hai chữ}, {mã hai chữ: tên tiếng Anh}."""
    numeric, names = {}, {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) > 4 and len(parts[0]) == 2:
            names[parts[0]] = parts[4]
            if parts[2].strip("0"):
                numeric[parts[2].zfill(3)] = parts[0]
    return numeric, names


def read_admin1(path):
    """admin1CodesASCII.txt: {"VN.79": tên}. Tỉnh Việt Nam dùng tên có dấu ở VN_PROVINCES."""
    names = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            name = re.sub(r"\s+(Province|Prefecture|Governorate|Region)$", "", parts[1].strip())
            names[parts[0]] = name
    for code, name in VN_PROVINCES.items():
        names[f"VN.{code}"] = name
    return names


VN_MARKS = set("ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")


def vn_name(row):
    """Tên có dấu cho thành phố Việt Nam: bảng tay trước, rồi tên khác của GeoNames khớp khi bỏ dấu.
    Bỏ tiền tố "Thị Trấn", "Thành phố"... và đổi chữ Ð (eth) thành Đ."""
    name = VN_PREFIX.sub("", row[1].translate(_VN_D).strip()) or row[1]
    if name in VN_CITY_NAMES:
        return VN_CITY_NAMES[name]
    if not name.isascii():
        return name
    for other in row[3].split(","):
        other = other.strip().translate(_VN_D)
        if (other and squash(other) == squash(name) and any(char in VN_MARKS for char in other.lower())
                and all(len(word) <= 7 for word in other.split())):
            return other
    return name


def read_cities(path):
    with zipfile.ZipFile(path) as archive:
        text = archive.read("cities15000.txt").decode("utf-8")
    return [line.split("\t") for line in text.splitlines() if line.count("\t") >= 18]


def select_cities(rows):
    """Lọc bảng GeoNames: theo ngưỡng dân số từng nước, bỏ khu phố, gộp quận vào thành phố lớn."""
    chosen = []
    for row in rows:
        try:
            population = int(row[14] or 0)
            lat, lon = float(row[4]), float(row[5])
        except ValueError:
            continue
        code, feature = row[8], row[7]
        if feature in SKIP_CODES or len(code) != 2:
            continue
        if population < population_floor(code) and feature != "PPLC":
            continue
        chosen.append((population, row, lat, lon))
    chosen.sort(key=lambda item: (-item[0], int(item[1][0])))
    kept, grid = [], {}
    for population, row, lat, lon in chosen:
        swallowed = False
        cell = (int(math.floor(lat)), int(math.floor(lon)))
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for big_pop, big_lat, big_lon in grid.get((cell[0] + dy, cell[1] + dx), ()):
                    radius = max(5.0, min(16.0, 5 + 4 * math.log10(max(big_pop, 1) / 100_000))) if big_pop > 100_000 else 5.0
                    if big_pop >= MERGE_RATIO * population and distance_km(lat, lon, big_lat, big_lon) <= radius:
                        swallowed = True
                        break
                if swallowed:
                    break
            if swallowed:
                break
        if swallowed:
            continue
        grid.setdefault(cell, []).append((population, lat, lon))
        kept.append((population, row, lat, lon))
    return kept


def build_city_table(rows, admin1, country_names):
    """Nội dung file thanh-pho.tsv. Dòng xếp theo dân số giảm dần (thứ tự dòng là thứ hạng khi tìm)."""
    kept = select_cities(rows)
    lines = [
        "# Bảng thành phố cho bản đồ của hoangphucle.com, do ban_do.py dựng từ GeoNames cities15000",
        "# (https://www.geonames.org, giấy phép CC BY 4.0). Tỉnh Việt Nam theo 34 đơn vị từ 1/7/2025.",
        "# Dòng '!': mã nước và tên tiếng Anh. Dòng '@': mã vùng và tên vùng.",
        "# Dòng thành phố: mã GeoNames, tên, mã vùng, mã nước, vĩ độ, kinh độ, tên khác (cách nhau bằng |).",
    ]
    lines += [f"!{code}\t{name}" for code, name in sorted(country_names.items())]
    entries, regions, seen = [], set(), set()
    for population, row, lat, lon in kept:
        code = row[8]
        name = vn_name(row) if code == "VN" else FOREIGN_VI.get(row[1], row[1])
        if code == "VN" and (row[1] in VN_SKIP or row[10] not in VN_PROVINCES):
            continue
        if (code, row[10], squash(name)) in seen:
            continue  # Cùng tên, cùng vùng: giữ nơi đông dân hơn (đã đứng trước).
        seen.add((code, row[10], squash(name)))
        aliases = []
        for other in (row[1], row[2]) + VN_ALIASES.get(name, ()):
            if other and squash(other) != squash(name) and squash(other) not in {squash(a) for a in aliases}:
                aliases.append(other)
        region = row[10] if f"{code}.{row[10]}" in admin1 else ""
        if region:
            regions.add(f"{code}.{region}")
        entries.append((row[0], name, region, code, lat, lon, aliases))
    have = {squash(entry[1]) for entry in entries if entry[3] == "VN"}
    for index, (name, region, lat, lon) in enumerate(VN_EXTRA):
        if squash(name) not in have:
            regions.add(f"VN.{region}")
            entries.append((f"vn{index + 1}", name, region, "VN", lat, lon, []))
    lines += [f"@{key}\t{admin1[key]}" for key in sorted(regions)]
    for gid, name, region, code, lat, lon, aliases in entries:
        lines.append("\t".join((gid, name, region, code, f"{lat:.2f}", f"{lon:.2f}", "|".join(aliases))))
    return "\n".join(lines) + "\n"


def build(source=SRC_DIR, out=OUT_DIR):
    """Dựng lại nen.json và thanh-pho.tsv từ dữ liệu đã tải vào tmp/ban-do/. In cỡ file."""
    source, out = Path(source), Path(out)
    numeric, country_names = read_country_info(source / "countryInfo.txt")
    topology = json.loads((source / "countries-50m.json").read_text(encoding="utf-8"))
    report = []
    views = build_views(topology, numeric, report)
    document = {
        "nguon": "Natural Earth (phạm vi công cộng) qua world-atlas 2.0.2 (ISC). Phép chiếu Equal Earth.",
        "khung": views,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / NEN_FILE.name).write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n",
                                     encoding="utf-8")
    table = build_city_table(read_cities(source / "cities15000.zip"), read_admin1(source / "admin1CodesASCII.txt"),
                             country_names)
    (out / CITY_FILE.name).write_text(table, encoding="utf-8")
    sizes = {path.name: path.stat().st_size for path in (out / NEN_FILE.name, out / CITY_FILE.name)}
    return sizes, report


# --- Đọc lúc chạy ---


@lru_cache(maxsize=1)
def base_map():
    """Nội dung nen.json. Thiếu file thì bản đồ trống (chỉ có chấm), trang vẫn chạy."""
    try:
        data = json.loads(NEN_FILE.read_text(encoding="utf-8"))
        return data["khung"]
    except (OSError, ValueError, KeyError):
        return {name: {**view_frame(name), "nuoc": {}} for name in VIEWS}


def frame(name):
    view = base_map().get(name) or {**view_frame(name), "nuoc": {}}
    return {key: view[key] for key in ("lon0", "k", "x0", "y0", "w", "h")}


@lru_cache(maxsize=32)
def land(name, highlight=frozenset()):
    """(đường của các nước thường, đường của các nước được tô) cho một khung."""
    countries = (base_map().get(name) or {}).get("nuoc", {})
    plain = "".join(path for code, path in countries.items() if code not in highlight)
    marked = "".join(path for code, path in countries.items() if code in highlight)
    return plain, marked


def islands(name):
    """Chấm cho các đảo của Hoàng Sa, Trường Sa trong một khung: [(x, y)]."""
    box = frame(name)
    return [project(box, lat, lon) for lat, lon in HOANG_SA + TRUONG_SA]


def labels(name):
    if name != "viet-nam":
        return []
    box = frame(name)
    out = []
    for text, lat, lon, kind in VN_LABELS:
        x, y = project(box, lat, lon)
        out.append({"text": text, "x": x, "y": y, "kind": kind})
    return out


def dot_radius(name, level):
    """Bán kính chấm theo mức (1, 2, 3) và khung: bản đồ Việt Nam phóng to hơn nên chấm lớn hơn chút."""
    sizes = {"the-gioi": (4.0, 6.5, 10.0), "viet-nam": (5.0, 8.0, 12.0)}[name]
    return sizes[max(1, min(3, level)) - 1]


def map_view(name, dots=(), highlight=()):
    """Mọi thứ template _ban_do.html cần để vẽ một khung. dots: [{lat, lon, level, kind, label}]."""
    box = frame(name)
    plain, marked = land(name, frozenset(highlight))
    placed = []
    for dot in dots:
        x, y = project(box, dot["lat"], dot["lon"])
        if not inside(box, x, y, margin=-2):
            continue
        placed.append({**dot, "x": x, "y": y, "r": dot_radius(name, dot.get("level", 1))})
    # Chấm lớn vẽ trước, chấm nhỏ nằm trên để vẫn bấm được.
    placed.sort(key=lambda dot: -dot["r"])
    return {"name": name, "title": VIEW_NAMES[name], "w": box["w"], "h": box["h"], "land": plain, "marked": marked,
            "vn_marked": "VN" in highlight, "islands": islands(name), "labels": labels(name), "dots": placed,
            "outside": len(dots) - len(placed)}


# --- Bảng thành phố ---


class City(tuple):
    """(mã, tên, mã vùng, mã nước, vĩ độ, kinh độ, thứ hạng, tên vùng, các tên khác)."""
    __slots__ = ()
    gid = property(lambda self: self[0])
    name = property(lambda self: self[1])
    region_code = property(lambda self: self[2])
    country = property(lambda self: self[3])
    lat = property(lambda self: self[4])
    lon = property(lambda self: self[5])
    rank = property(lambda self: self[6])
    region = property(lambda self: self[7])
    aliases = property(lambda self: self[8])


@lru_cache(maxsize=1)
def _city_lines():
    try:
        return tuple(CITY_FILE.read_text(encoding="utf-8").splitlines())
    except OSError:
        return ()


@lru_cache(maxsize=1)
def cities():
    regions, out = {}, []
    for line in _city_lines():
        if not line or line.startswith(("#", "!")):
            continue
        if line.startswith("@"):
            key, _, name = line[1:].partition("\t")
            regions[key] = name
            continue
        parts = line.split("\t")
        if len(parts) < 6:
            continue
        try:
            lat, lon = float(parts[4]), float(parts[5])
        except ValueError:
            continue
        aliases = tuple(name for name in (parts[6].split("|") if len(parts) > 6 else ()) if name)
        out.append(City((parts[0], parts[1], parts[2], parts[3], lat, lon, len(out),
                         regions.get(f"{parts[3]}.{parts[2]}", ""), aliases)))
    return tuple(out)


@lru_cache(maxsize=1)
def _by_id():
    return {city.gid: city for city in cities()}


def city_by_id(gid):
    return _by_id().get(str(gid or ""))


@lru_cache(maxsize=1)
def _grid():
    grid = {}
    for city in cities():
        grid.setdefault((math.floor(city.lat), math.floor(city.lon)), []).append(city)
    return grid


def nearest(lat, lon, max_km=60.0, country=None):
    """Thành phố gần nhất trong bảng, trong vòng max_km. Trả (thành phố, km) hay (None, None).
    Chỉ tính trên máy, không gửi toạ độ đi đâu."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None
    reach = max(1, int(max_km / 80) + 1)
    lon_reach = min(180, int(reach / max(0.1, math.cos(math.radians(min(abs(lat), 85))))) + 1)
    best, best_km = None, None
    grid = _grid()
    base_lat, base_lon = math.floor(lat), math.floor(lon)
    for dy in range(-reach, reach + 1):
        for dx in range(-lon_reach, lon_reach + 1):
            cell_lon = (base_lon + dx + 180) % 360 - 180
            for city in grid.get((base_lat + dy, cell_lon), ()):
                if country and city.country != country:
                    continue
                km = distance_km(lat, lon, city.lat, city.lon)
                if km <= max_km and (best_km is None or km < best_km or (km == best_km and city.rank < best.rank)):
                    best, best_km = city, km
    return best, best_km


def search(query, limit=15):
    """Tìm thành phố theo tên, không cần dấu: "da lat", "Đà Lạt", "dalat" đều ra Đà Lạt.
    Khớp từ đầu tên xếp trước, rồi theo dân số."""
    words = fold(query)
    if not words or len(words) > 80:
        return []
    joined = words.replace(" ", "")
    scored = []
    for city in cities():
        names = (city.name,) + city.aliases
        best = None
        for name in names:
            folded = fold(name)
            flat = folded.replace(" ", "")
            if folded == words or flat == joined:
                score = 0
            elif folded.startswith(words) or flat.startswith(joined):
                score = 1
            elif f" {words}" in f" {folded}":
                score = 2
            elif joined in flat and len(joined) >= 3:
                score = 3
            else:
                continue
            best = score if best is None else min(best, score)
        if best is not None:
            scored.append((best, city.rank, city))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [city for _, _, city in scored[:limit]]


def find_named(name, country, lat=None, lon=None, max_km=60.0):
    """Thành phố trong bảng có tên (hay tên khác) khớp, cùng nước. Có toạ độ thì lấy cái gần nhất trong max_km."""
    target = squash(name or "")
    if not target:
        return None
    found = []
    for city in cities():
        if city.country != country:
            continue
        if target in {squash(other) for other in (city.name,) + city.aliases}:
            km = distance_km(lat, lon, city.lat, city.lon) if lat is not None and lon is not None else 0.0
            if km <= max_km:
                found.append((km, city.rank, city))
    return min(found)[2] if found else None


def place_label(city, region):
    """"Đà Lạt, Lâm Đồng". Thành phố trùng tên tỉnh (Hà Nội, Huế, TP. Hồ Chí Minh...) chỉ ghi một lần."""
    if not region or squash(region) in squash(city) or squash(city) in squash(region):
        return city
    return f"{city}, {region}"


def short_name(name):
    """Tên ngắn cho câu "Hôm nay có khách từ...": "TP. Hồ Chí Minh" thành "TP.HCM"."""
    return "TP.HCM" if squash(name) in ("tphochiminh", "hochiminhcity", "thanhphohochiminh") else name


def main(argv):
    if len(argv) > 1 and argv[1] == "dung":
        try:
            sizes, report = build()
        except FileNotFoundError as error:
            print("Thiếu file dữ liệu:", error.filename)
            print("Tải các file ghi ở đầu ban_do.py vào", SRC_DIR)
            return 1
        for line in report:
            print(line)
        for name, size in sizes.items():
            print(f"{name}: {size / 1024:.1f} KB")
        print(f"Tổng: {sum(sizes.values()) / 1024:.1f} KB")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
