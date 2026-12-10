"""Tên sân bay, thành phố và hãng bay bằng tiếng Việt cho phần săn vé máy bay (san_ve.py).

Travelpayouts có file dữ liệu api.travelpayouts.com/data/vi/airports.json, nhưng ngày 16/11/2026 mọi ô "name" trong
bản tiếng Việt đều trống (chỉ có tên tiếng Anh), nên trang tự giữ tên tiếng Việt ở đây. Không gọi mạng.

Danh sách sân bay Việt Nam: 22 cảng hàng không đang có chuyến thương mại, đối chiếu với airports.json
(flightable = true, country_code = VN) ngày 16/11/2026. Long Thành dự kiến khai thác thương mại từ 1/12/2026 và chưa
có trong dữ liệu Travelpayouts, nên chưa thêm: khi có mã IATA chính thức thì thêm vào VIET_NAM và _SAN_BAY.

Mã thành phố khác mã sân bay: Travelpayouts trả về cả hai (origin là mã thành phố, origin_airport là mã sân bay).
Ví dụ Cam Ranh là CXR nhưng thành phố Nha Trang là NHA; Tokyo là TYO gồm NRT và HND. Hàm nào ở đây cũng nhận cả hai.
"""
import re
import unicodedata

# Sân bay Việt Nam có chuyến thương mại (22 sân bay).
VIET_NAM = [
    "HAN", "SGN", "DAD", "CXR", "PQC", "HPH", "VII", "HUI", "DLI", "UIH", "VCA",
    "VCS", "THD", "VDH", "BMV", "PXU", "TBB", "VKG", "CAH", "DIN", "VCL", "VDO",
]

# Mã sân bay: (thành phố, tên sân bay).
_SAN_BAY = {
    # Việt Nam
    "HAN": ("Hà Nội", "Nội Bài"),
    "SGN": ("TP. Hồ Chí Minh", "Tân Sơn Nhất"),
    "DAD": ("Đà Nẵng", "Đà Nẵng"),
    "CXR": ("Nha Trang", "Cam Ranh"),
    "PQC": ("Phú Quốc", "Phú Quốc"),
    "HPH": ("Hải Phòng", "Cát Bi"),
    "VII": ("Vinh", "Vinh"),
    "HUI": ("Huế", "Phú Bài"),
    "DLI": ("Đà Lạt", "Liên Khương"),
    "UIH": ("Quy Nhơn", "Phù Cát"),
    "VCA": ("Cần Thơ", "Cần Thơ"),
    "VCS": ("Côn Đảo", "Côn Đảo"),
    "THD": ("Thanh Hóa", "Thọ Xuân"),
    "VDH": ("Đồng Hới", "Đồng Hới"),
    "BMV": ("Buôn Ma Thuột", "Buôn Ma Thuột"),
    "PXU": ("Pleiku", "Pleiku"),
    "TBB": ("Tuy Hòa", "Tuy Hòa"),
    "VKG": ("Rạch Giá", "Rạch Giá"),
    "CAH": ("Cà Mau", "Cà Mau"),
    "DIN": ("Điện Biên", "Điện Biên Phủ"),
    "VCL": ("Chu Lai", "Chu Lai"),
    "VDO": ("Vân Đồn", "Vân Đồn"),
    # Đông Nam Á
    "BKK": ("Bangkok", "Suvarnabhumi"),
    "DMK": ("Bangkok", "Don Mueang"),
    "HKT": ("Phuket", "Phuket"),
    "CNX": ("Chiang Mai", "Chiang Mai"),
    "USM": ("Koh Samui", "Samui"),
    "SIN": ("Singapore", "Changi"),
    "KUL": ("Kuala Lumpur", "Kuala Lumpur"),
    "PEN": ("Penang", "Penang"),
    "BKI": ("Kota Kinabalu", "Kota Kinabalu"),
    "CGK": ("Jakarta", "Soekarno-Hatta"),
    "DPS": ("Bali", "Ngurah Rai"),
    "MNL": ("Manila", "Ninoy Aquino"),
    "CEB": ("Cebu", "Mactan-Cebu"),
    "KTI": ("Phnom Penh", "Techo"),
    "PNH": ("Phnom Penh", "Phnom Penh"),
    "SAI": ("Siem Reap", "Siem Reap-Angkor"),
    "REP": ("Siem Reap", "Siem Reap"),
    "VTE": ("Viêng Chăn", "Wattay"),
    "LPQ": ("Luang Prabang", "Luang Prabang"),
    "RGN": ("Yangon", "Yangon"),
    # Đông Bắc Á
    "ICN": ("Seoul", "Incheon"),
    "GMP": ("Seoul", "Gimpo"),
    "PUS": ("Busan", "Gimhae"),
    "CJU": ("Jeju", "Jeju"),
    "NRT": ("Tokyo", "Narita"),
    "HND": ("Tokyo", "Haneda"),
    "KIX": ("Osaka", "Kansai"),
    "NGO": ("Nagoya", "Chubu"),
    "FUK": ("Fukuoka", "Fukuoka"),
    "TPE": ("Đài Bắc", "Đào Viên"),
    "TSA": ("Đài Bắc", "Tùng Sơn"),
    "KHH": ("Cao Hùng", "Cao Hùng"),
    "RMQ": ("Đài Trung", "Đài Trung"),
    "HKG": ("Hồng Kông", "Hồng Kông"),
    "MFM": ("Ma Cao", "Ma Cao"),
    "CAN": ("Quảng Châu", "Bạch Vân"),
    "SZX": ("Thâm Quyến", "Bảo An"),
    "PVG": ("Thượng Hải", "Phố Đông"),
    "PEK": ("Bắc Kinh", "Thủ Đô"),
    "PKX": ("Bắc Kinh", "Đại Hưng"),
    "CTU": ("Thành Đô", "Song Lưu"),
    "TFU": ("Thành Đô", "Thiên Phủ"),
    "KMG": ("Côn Minh", "Trường Thủy"),
    "NNG": ("Nam Ninh", "Ngô Khư"),
    "HGH": ("Hàng Châu", "Tiêu Sơn"),
    "XMN": ("Hạ Môn", "Cao Khi"),
    "CKG": ("Trùng Khánh", "Giang Bắc"),
    # Úc, New Zealand
    "SYD": ("Sydney", "Sydney"),
    "MEL": ("Melbourne", "Tullamarine"),
    "BNE": ("Brisbane", "Brisbane"),
    "PER": ("Perth", "Perth"),
    "AKL": ("Auckland", "Auckland"),
    # Nam Á, Trung Đông
    "DEL": ("New Delhi", "Indira Gandhi"),
    "BOM": ("Mumbai", "Chhatrapati Shivaji"),
    "DXB": ("Dubai", "Dubai"),
    "DOH": ("Doha", "Hamad"),
    "AUH": ("Abu Dhabi", "Abu Dhabi"),
    "IST": ("Istanbul", "Istanbul"),
    # Châu Âu
    "CDG": ("Paris", "Charles de Gaulle"),
    "ORY": ("Paris", "Orly"),
    "LHR": ("London", "Heathrow"),
    "LGW": ("London", "Gatwick"),
    "FRA": ("Frankfurt", "Frankfurt"),
    "MUC": ("Munich", "Munich"),
    "BER": ("Berlin", "Brandenburg"),
    "AMS": ("Amsterdam", "Schiphol"),
    "FCO": ("Roma", "Fiumicino"),
    "MXP": ("Milano", "Malpensa"),
    "ZRH": ("Zurich", "Zurich"),
    "VIE": ("Vienna", "Vienna"),
    "PRG": ("Praha", "Václav Havel"),
    "MAD": ("Madrid", "Barajas"),
    "BCN": ("Barcelona", "El Prat"),
    "HEL": ("Helsinki", "Helsinki"),
    "SVO": ("Moskva", "Sheremetyevo"),
    # Bắc Mỹ
    "LAX": ("Los Angeles", "Los Angeles"),
    "SFO": ("San Francisco", "San Francisco"),
    "SEA": ("Seattle", "Seattle-Tacoma"),
    "JFK": ("New York", "John F. Kennedy"),
    "EWR": ("New York", "Newark"),
    "IAH": ("Houston", "George Bush"),
    "DFW": ("Dallas", "Dallas/Fort Worth"),
    "ORD": ("Chicago", "O'Hare"),
    "YVR": ("Vancouver", "Vancouver"),
    "YYZ": ("Toronto", "Pearson"),
}

# Mã thành phố (gồm nhiều sân bay, hoặc khác mã sân bay chính) mà Travelpayouts dùng trong trường origin/destination.
_THANH_PHO = {
    "NHA": "Nha Trang",
    "TYO": "Tokyo",
    "SEL": "Seoul",
    "OSA": "Osaka",
    "BJS": "Bắc Kinh",
    "SHA": "Thượng Hải",
    "JKT": "Jakarta",
    "LON": "London",
    "PAR": "Paris",
    "ROM": "Roma",
    "MIL": "Milano",
    "NYC": "New York",
    "YTO": "Toronto",
    "CHI": "Chicago",
    "MOW": "Moskva",
}

_HANG_BAY = {
    # Việt Nam
    "VN": "Vietnam Airlines",
    "VJ": "Vietjet Air",
    "QH": "Bamboo Airways",
    "VU": "Vietravel Airlines",
    "BL": "Pacific Airlines",
    "9G": "Sun PhuQuoc Airways",
    "0V": "VASCO",
    # Đông Nam Á
    "VZ": "Thai Vietjet Air",
    "FD": "Thai AirAsia",
    "AK": "AirAsia",
    "D7": "AirAsia X",
    "Z2": "Philippines AirAsia",
    "QZ": "Indonesia AirAsia",
    "OD": "Batik Air Malaysia",
    "ID": "Batik Air",
    "SL": "Thai Lion Air",
    "DD": "Nok Air",
    "PG": "Bangkok Airways",
    "TG": "Thai Airways",
    "SQ": "Singapore Airlines",
    "TR": "Scoot",
    "3K": "Jetstar Asia",
    "MH": "Malaysia Airlines",
    "GA": "Garuda Indonesia",
    "PR": "Philippine Airlines",
    "5J": "Cebu Pacific",
    "K6": "Cambodia Angkor Air",
    "QV": "Lao Airlines",
    "8M": "Myanmar Airways International",
    "BI": "Royal Brunei Airlines",
    # Đông Bắc Á
    "KE": "Korean Air",
    "OZ": "Asiana Airlines",
    "7C": "Jeju Air",
    "LJ": "Jin Air",
    "TW": "T'way Air",
    "BX": "Air Busan",
    "RS": "Air Seoul",
    "ZE": "Eastar Jet",
    "JL": "Japan Airlines",
    "NH": "All Nippon Airways",
    "MM": "Peach",
    "GK": "Jetstar Japan",
    "ZG": "ZIPAIR",
    "CI": "China Airlines",
    "BR": "EVA Air",
    "JX": "Starlux Airlines",
    "IT": "Tigerair Taiwan",
    "CX": "Cathay Pacific",
    "HX": "Hong Kong Airlines",
    "UO": "HK Express",
    "NX": "Air Macau",
    "CZ": "China Southern Airlines",
    "MU": "China Eastern Airlines",
    "CA": "Air China",
    "HO": "Juneyao Airlines",
    "ZH": "Shenzhen Airlines",
    "3U": "Sichuan Airlines",
    "MF": "Xiamen Airlines",
    "9C": "Spring Airlines",
    # Úc, New Zealand
    "QF": "Qantas",
    "JQ": "Jetstar",
    "VA": "Virgin Australia",
    "NZ": "Air New Zealand",
    # Nam Á, Trung Đông
    "AI": "Air India",
    "6E": "IndiGo",
    "EK": "Emirates",
    "QR": "Qatar Airways",
    "EY": "Etihad Airways",
    "FZ": "flydubai",
    "TK": "Turkish Airlines",
    # Châu Âu
    "AF": "Air France",
    "KL": "KLM",
    "BA": "British Airways",
    "LH": "Lufthansa",
    "LX": "Swiss",
    "OS": "Austrian Airlines",
    "AY": "Finnair",
    "SU": "Aeroflot",
    # Bắc Mỹ
    "UA": "United Airlines",
    "AA": "American Airlines",
    "DL": "Delta Air Lines",
    "AC": "Air Canada",
}

# Cách khách hay gõ (đã bỏ dấu, viết thường) -> mã IATA. Thành phố nhiều sân bay trả mã thành phố.
_GO_TAT = {
    "HAN": ("ha noi", "hanoi", "hn", "noi bai", "thu do"),
    "SGN": ("sai gon", "saigon", "sg", "tphcm", "tp hcm", "hcm", "hcmc", "ho chi minh", "tp ho chi minh",
            "thanh pho ho chi minh", "ho chi minh city", "tan son nhat"),
    "DAD": ("da nang", "danang", "dn"),
    "CXR": ("nha trang", "cam ranh", "khanh hoa"),
    "PQC": ("phu quoc", "pq"),
    "HPH": ("hai phong", "haiphong", "hp", "cat bi"),
    "VII": ("vinh", "nghe an"),
    "HUI": ("hue", "phu bai", "thua thien hue"),
    "DLI": ("da lat", "dalat", "lien khuong", "lam dong"),
    "UIH": ("quy nhon", "qui nhon", "phu cat", "binh dinh"),
    "VCA": ("can tho", "cantho", "ct"),
    "VCS": ("con dao", "condao"),
    "THD": ("thanh hoa", "tho xuan"),
    "VDH": ("dong hoi", "quang binh"),
    "BMV": ("buon ma thuot", "buon me thuot", "bmt", "dak lak", "daklak", "dac lac"),
    "PXU": ("pleiku", "play cu", "gia lai"),
    "TBB": ("tuy hoa", "phu yen"),
    "VKG": ("rach gia", "kien giang"),
    "CAH": ("ca mau", "camau"),
    "DIN": ("dien bien", "dien bien phu"),
    "VCL": ("chu lai", "tam ky", "quang nam"),
    "VDO": ("van don", "quang ninh", "ha long", "halong"),
    "BKK": ("bangkok", "bang coc", "thai lan", "suvarnabhumi"),
    "DMK": ("don mueang", "don muang"),
    "HKT": ("phuket",),
    "CNX": ("chiang mai",),
    "SIN": ("singapore", "sing", "xinh ga po", "changi"),
    "KUL": ("kuala lumpur", "kl", "malaysia"),
    "PEN": ("penang",),
    "JKT": ("jakarta",),
    "DPS": ("bali", "denpasar"),
    "MNL": ("manila", "philippines"),
    "PNH": ("phnom penh", "nam vang", "campuchia"),
    "REP": ("siem reap", "xiem riep", "angkor"),
    "VTE": ("vientiane", "vieng chan", "lao"),
    "RGN": ("yangon",),
    "SEL": ("seoul", "han quoc", "korea"),
    "ICN": ("incheon",),
    "PUS": ("busan", "pusan"),
    "CJU": ("jeju", "dao jeju"),
    "TYO": ("tokyo", "nhat ban", "japan"),
    "NRT": ("narita",),
    "HND": ("haneda",),
    "OSA": ("osaka",),
    "KIX": ("kansai",),
    "NGO": ("nagoya",),
    "FUK": ("fukuoka",),
    "TPE": ("dai bac", "taipei", "dai loan", "taiwan", "dao vien", "taoyuan"),
    "KHH": ("cao hung", "kaohsiung"),
    "RMQ": ("dai trung", "taichung"),
    "HKG": ("hong kong", "hongkong", "hk"),
    "MFM": ("ma cao", "macau", "macao"),
    "CAN": ("quang chau", "guangzhou"),
    "SZX": ("tham quyen", "shenzhen"),
    "SHA": ("thuong hai", "shanghai"),
    "BJS": ("bac kinh", "beijing"),
    "CTU": ("thanh do", "chengdu"),
    "KMG": ("con minh", "kunming"),
    "SYD": ("sydney", "uc", "australia"),
    "MEL": ("melbourne",),
    "BNE": ("brisbane",),
    "PER": ("perth",),
    "AKL": ("auckland", "new zealand"),
    "DEL": ("new delhi", "delhi", "an do"),
    "DXB": ("dubai",),
    "DOH": ("doha", "qatar"),
    "IST": ("istanbul", "tho nhi ky"),
    "PAR": ("paris", "pa ri", "phap"),
    "LON": ("london", "luan don", "anh quoc"),
    "FRA": ("frankfurt", "duc"),
    "MUC": ("munich", "muenchen"),
    "BER": ("berlin",),
    "AMS": ("amsterdam", "ha lan"),
    "ROM": ("rome", "roma"),
    "PRG": ("praha", "prague", "cong hoa sec"),
    "MOW": ("moscow", "moskva", "nga"),
    "LAX": ("los angeles",),
    "SFO": ("san francisco", "sf"),
    "SEA": ("seattle",),
    "NYC": ("new york", "nyc"),
    "IAH": ("houston",),
    "YVR": ("vancouver",),
    "YTO": ("toronto",),
}
_TU_GO = {alias: code for code, aliases in _GO_TAT.items() for alias in aliases}
_TU_GO.update({alias.replace(" ", ""): code for code, aliases in _GO_TAT.items() for alias in aliases})
_CODE = re.compile(r"[A-Z0-9]{2}|[A-Z]{3}")
INPUT_MAX = 80


def _ma(value):
    return value.strip().upper() if isinstance(value, str) else ""


def _bo_dau(text):
    """'Thành phố Hồ Chí Minh' -> 'thanh pho ho chi minh'. Bỏ dấu, viết thường, chỉ giữ chữ và số."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    text = "".join(char for char in text if not unicodedata.combining(char)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def biet(iata):
    """Mã này có trong danh sách sân bay hay thành phố của trang không."""
    code = _ma(iata)
    return code in _SAN_BAY or code in _THANH_PHO


def thanh_pho(iata):
    """'HAN' -> 'Hà Nội'. Mã lạ trả lại chính mã đó."""
    code = _ma(iata)
    if code in _SAN_BAY:
        return _SAN_BAY[code][0]
    return _THANH_PHO.get(code, code)


def ten(iata):
    """'HAN' -> 'Hà Nội (HAN)'. Mã lạ trả lại chính mã đó."""
    code = _ma(iata)
    name = thanh_pho(code)
    return f"{name} ({code})" if name != code else code


def ten_san_bay(iata):
    """'HAN' -> 'Nội Bài'. Không biết thì trả chuỗi rỗng."""
    item = _SAN_BAY.get(_ma(iata))
    return item[1] if item else ""


def hang_bay(code):
    """'VJ' -> 'Vietjet Air'. Mã lạ trả lại chính mã đó."""
    code = _ma(code)
    return _HANG_BAY.get(code, code)


def la_ma_hang(code):
    """Mã hãng IATA hợp lệ về hình thức (2 ký tự chữ hoặc số, hoặc 3 chữ cái)."""
    return bool(_CODE.fullmatch(_ma(code)))


def ma_san_bay(text):
    """Đọc chữ khách gõ ('ha noi', 'Hà Nội', 'hn', 'HAN', 'sài gòn', 'tphcm', 'đà nẵng', 'phú quốc') ra mã IATA.

    Không phân biệt dấu và hoa thường. Thành phố nhiều sân bay (Tokyo, Seoul, London...) ra mã thành phố, Travelpayouts
    nhận được cả mã này. Gõ đúng 3 chữ cái như 'LAS' cũng nhận, kể cả mã trang chưa có tên. Không hiểu thì trả None.
    """
    if not isinstance(text, str) or not text.strip() or len(text) > INPUT_MAX:
        return None
    raw = text.strip()
    if re.fullmatch(r"[A-Z]{3}", raw) and biet(raw):
        return raw
    plain = _bo_dau(raw)
    if not plain:
        return None
    if plain in _TU_GO:
        return _TU_GO[plain]
    if plain.replace(" ", "") in _TU_GO:
        return _TU_GO[plain.replace(" ", "")]
    for prefix in ("san bay ", "tp ", "thanh pho ", "tinh "):
        if plain.startswith(prefix) and plain[len(prefix):] in _TU_GO:
            return _TU_GO[plain[len(prefix):]]
    code = plain.upper()
    if re.fullmatch(r"[A-Z]{3}", code) and (biet(code) or re.fullmatch(r"[A-Z]{3}", raw)):
        return code
    # Gõ tên sân bay: "Nội Bài", "Tân Sơn Nhất", "Cam Ranh"...
    for iata, (_, airport) in _SAN_BAY.items():
        if _bo_dau(airport) == plain:
            return iata
    for iata, (city, _) in _SAN_BAY.items():
        if _bo_dau(city) == plain:
            return iata
    for iata, city in _THANH_PHO.items():
        if _bo_dau(city) == plain:
            return iata
    return None
