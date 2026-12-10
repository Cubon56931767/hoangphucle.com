"""Lịch âm Việt Nam (/lich-am): đổi ngày dương sang âm và ngược lại, Can Chi, 24 tiết khí, ngày lễ.

Chỉ dùng Python thuần, không gọi mạng, không cần thư viện ngoài.

Cách tính theo thuật toán Hồ Ngọc Đức công bố (amlich, "Thuật toán tính âm lịch"), dùng các công thức thiên văn
rút gọn trong sách "Astronomical Algorithms" của Jean Meeus:
- Giờ tính là giờ Việt Nam, UTC+7. Ngày đầu tháng âm là ngày (theo giờ UTC+7) có điểm Sóc, tức lúc trăng mới.
- Tháng 11 âm lịch là tháng chứa ngày Đông chí.
- Từ tháng 11 năm trước tới tháng 11 năm nay mà có 13 lần trăng mới thì năm đó có tháng nhuận: tháng nhuận là
  tháng đầu tiên sau tháng 11 không chứa trung khí nào (trung khí là 12 tiết khí ở kinh độ mặt trời chia hết cho 30°).
  Tháng nhuận mang số của tháng liền trước, ví dụ "tháng 6 nhuận" đứng sau tháng 6.

Vì Việt Nam dùng UTC+7 còn Trung Quốc dùng UTC+8, có năm hai lịch lệch nhau một ngày hay cả một tháng
(Tết Ất Sửu 1985: Việt Nam 21/1, Trung Quốc 20/2). Miền Bắc dùng UTC+7 từ 8/8/1967, miền Nam từ 1975. Module này
tính mọi năm theo UTC+7, như lịch Việt Nam hiện nay, nên trước 1975 có thể lệch với lịch miền Nam thời đó
(Tết Mậu Thân 1968: miền Bắc 29/1, miền Nam 30/1).

Năm âm dùng được: FIRST_YEAR tới LAST_YEAR. Mọi ngày trong khoảng đó đã được kiểm tra đổi đi đổi lại khớp nhau
(tests/test_am_lich.py). Kết quả được nhớ theo từng năm, nên đổi cả nghìn ngày vẫn nhanh.
"""
import math
from datetime import date, timedelta
from functools import lru_cache

TIME_ZONE = 7.0
FIRST_YEAR, LAST_YEAR = 1900, 2100
CAN = ("Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý")
CHI = ("Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi")
# 24 tiết khí, bắt đầu từ Xuân phân (kinh độ mặt trời 0°), mỗi tiết cách nhau 15°.
TIET_KHI = (
    "Xuân phân", "Thanh minh", "Cốc vũ", "Lập hạ", "Tiểu mãn", "Mang chủng",
    "Hạ chí", "Tiểu thử", "Đại thử", "Lập thu", "Xử thử", "Bạch lộ",
    "Thu phân", "Hàn lộ", "Sương giáng", "Lập đông", "Tiểu tuyết", "Đại tuyết",
    "Đông chí", "Tiểu hàn", "Đại hàn", "Lập xuân", "Vũ thủy", "Kinh trập",
)
MONTH_NAMES = {1: "tháng Giêng", 12: "tháng Chạp"}
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
WEEKDAYS_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")

# Ngày lễ theo lịch âm, chỉ tính tháng thường (tháng nhuận không lặp lại ngày lễ). Giao thừa tính riêng.
LUNAR_HOLIDAYS = {
    (1, 1): "Tết Nguyên Đán (mùng 1 Tết)",
    (2, 1): "Mùng 2 Tết",
    (3, 1): "Mùng 3 Tết",
    (15, 1): "Rằm tháng Giêng (Tết Nguyên tiêu)",
    (10, 3): "Giỗ Tổ Hùng Vương",
    (15, 4): "Lễ Phật đản",
    (5, 5): "Tết Đoan ngọ",
    (15, 7): "Lễ Vu Lan (Rằm tháng Bảy)",
    (15, 8): "Tết Trung thu",
    (23, 12): "Ông Công Ông Táo về trời",
}
SOLAR_HOLIDAYS = {
    (1, 1): "Tết Dương lịch",
    (14, 2): "Lễ Tình nhân (Valentine)",
    (8, 3): "Ngày Quốc tế Phụ nữ",
    (30, 4): "Ngày Giải phóng miền Nam, thống nhất đất nước",
    (1, 5): "Ngày Quốc tế Lao động",
    (1, 6): "Ngày Quốc tế Thiếu nhi",
    (2, 9): "Quốc khánh",
    (20, 10): "Ngày Phụ nữ Việt Nam",
    (20, 11): "Ngày Nhà giáo Việt Nam",
    (22, 12): "Ngày thành lập Quân đội nhân dân Việt Nam",
    (24, 12): "Đêm Giáng sinh",
    (25, 12): "Lễ Giáng sinh",
}
GIAO_THUA = "Giao thừa"


class LunarDate(tuple):
    """Ngày âm: (ngày, tháng, năm, nhuận). So sánh và băm được như tuple."""

    __slots__ = ()

    def __new__(cls, day, month, year, leap=False):
        return super().__new__(cls, (day, month, year, bool(leap)))

    day = property(lambda self: self[0])
    month = property(lambda self: self[1])
    year = property(lambda self: self[2])
    leap = property(lambda self: self[3])

    def __repr__(self):
        return f"LunarDate({self.day}, {self.month}, {self.year}{', leap=True' if self.leap else ''})"


# --- Ngày Julius ---


def jd_from_date(day):
    """Số ngày Julius (JDN) của một ngày dương (lịch Gregory)."""
    a = (14 - day.month) // 12
    y = day.year + 4800 - a
    m = day.month + 12 * a - 3
    return day.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


def date_from_jd(jd):
    return date.fromordinal(jd - 1721425)


# --- Thiên văn (Meeus, bản rút gọn mà Hồ Ngọc Đức dùng) ---


def _new_moon(k):
    """Thời điểm điểm Sóc thứ k (tính từ Sóc ngày 1/1/1900), theo ngày Julius, giờ UT."""
    t = k / 1236.85
    t2, t3 = t * t, t * t * t
    dr = math.pi / 180
    jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3
    jd1 += 0.00033 * math.sin((166.56 + 132.87 * t - 0.009173 * t2) * dr)
    m = 359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3  # Độ dị thường trung bình của mặt trời
    mpr = 306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3  # của mặt trăng
    f = 21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3  # Đối số vĩ độ của mặt trăng
    c1 = (0.1734 - 0.000393 * t) * math.sin(m * dr) + 0.0021 * math.sin(2 * dr * m)
    c1 = c1 - 0.4068 * math.sin(mpr * dr) + 0.0161 * math.sin(dr * 2 * mpr)
    c1 = c1 - 0.0004 * math.sin(dr * 3 * mpr)
    c1 = c1 + 0.0104 * math.sin(dr * 2 * f) - 0.0051 * math.sin(dr * (m + mpr))
    c1 = c1 - 0.0074 * math.sin(dr * (m - mpr)) + 0.0004 * math.sin(dr * (2 * f + m))
    c1 = c1 - 0.0004 * math.sin(dr * (2 * f - m)) - 0.0006 * math.sin(dr * (2 * f + mpr))
    c1 = c1 + 0.0010 * math.sin(dr * (2 * f - mpr)) + 0.0005 * math.sin(dr * (2 * mpr + m))
    if t < -11:
        delta_t = 0.001 + 0.000839 * t + 0.0002261 * t2 - 0.00000845 * t3 - 0.000000081 * t * t3
    else:
        delta_t = -0.000278 + 0.000265 * t + 0.000262 * t2
    return jd1 + c1 - delta_t


def _sun_longitude(jdn):
    """Kinh độ mặt trời (radian, từ 0 tới 2π) lúc jdn, ngày Julius giờ UT."""
    t = (jdn - 2451545.0) / 36525
    t2 = t * t
    dr = math.pi / 180
    m = 357.52910 + 35999.05030 * t - 0.0001559 * t2 - 0.00000048 * t * t2
    l0 = 280.46645 + 36000.76983 * t + 0.0003032 * t2
    dl = (1.914600 - 0.004817 * t - 0.000014 * t2) * math.sin(dr * m)
    dl += (0.019993 - 0.000101 * t) * math.sin(dr * 2 * m) + 0.000290 * math.sin(dr * 3 * m)
    longitude = (l0 + dl) * dr
    return longitude - math.pi * 2 * math.floor(longitude / (math.pi * 2))


@lru_cache(maxsize=None)
def _new_moon_day(k):
    """Ngày (JDN, giờ Việt Nam) có điểm Sóc thứ k."""
    return math.floor(_new_moon(k) + 0.5 + TIME_ZONE / 24)


def _major_term(jdn):
    """Trung khí đang hiệu lực lúc 0 giờ (giờ Việt Nam) ngày jdn: 0 tới 11, mỗi số là 30° kinh độ mặt trời."""
    return math.floor(_sun_longitude(jdn - 0.5 - TIME_ZONE / 24) / math.pi * 6)


@lru_cache(maxsize=None)
def _month_11(year):
    """Ngày đầu tháng 11 âm lịch (JDN) của năm dương year, tức tháng chứa Đông chí."""
    off = jd_from_date(date(year, 12, 31)) - 2415021
    k = math.floor(off / 29.530588853)
    start = _new_moon_day(k)
    if _major_term(start) >= 9:  # Sóc này đã sau Đông chí: tháng 11 bắt đầu từ Sóc trước đó.
        start = _new_moon_day(k - 1)
    return start


def _leap_offset(a11):
    """Vị trí tháng nhuận tính từ tháng 11 (tháng 11 là 0): tháng đầu tiên không chứa trung khí."""
    k = math.floor((a11 - 2415021.076998695) / 29.530588853 + 0.5)
    i = 1
    arc = _major_term(_new_moon_day(k + i))
    while True:
        last = arc
        i += 1
        arc = _major_term(_new_moon_day(k + i))
        if arc == last or i >= 14:
            return i - 1


@lru_cache(maxsize=None)
def _months(year):
    """Các tháng âm từ tháng 11 năm âm year-1 tới trước tháng 11 năm âm year.

    Trả về tuple các (JDN ngày mùng 1, tháng, nhuận, năm âm), đủ 12 hoặc 13 tháng, rồi JDN mùng 1 tháng 11 kế tiếp.
    """
    a11, b11 = _month_11(year - 1), _month_11(year)
    k = math.floor((a11 - 2415021.076998695) / 29.530588853 + 0.5)
    count = 13 if b11 - a11 > 365 else 12
    leap_at = _leap_offset(a11) if count == 13 else None
    rows = []
    for offset in range(count):
        if leap_at is not None and offset >= leap_at:
            month, leap = offset + 10, offset == leap_at
        else:
            month, leap = offset + 11, False
        month = month - 12 if month > 12 else month
        lunar_year = year - 1 if month >= 11 and offset < 4 else year
        rows.append((_new_moon_day(k + offset), month, leap, lunar_year))
    return tuple(rows), b11


def _check_year(year, lunar=False):
    """Năm dương FIRST_YEAR tới LAST_YEAR. Năm âm được lùi thêm một năm, vì tháng 1/1900 còn thuộc năm Kỷ Hợi 1899."""
    if not FIRST_YEAR - (1 if lunar else 0) <= year <= LAST_YEAR:
        raise ValueError(f"Chỉ tính được năm {FIRST_YEAR} tới {LAST_YEAR}.")


# --- Đổi ngày ---


def solar_to_lunar(day):
    """Ngày dương (datetime.date) sang ngày âm (LunarDate)."""
    _check_year(day.year)
    jd = jd_from_date(day)
    year = day.year + 1 if jd >= _month_11(day.year) else day.year
    rows, _ = _months(year)
    for start, month, leap, lunar_year in reversed(rows):
        if start <= jd:
            return LunarDate(jd - start + 1, month, lunar_year, leap)
    raise ValueError("Ngày nằm ngoài bảng tháng âm.")  # Không xảy ra: tháng đầu bảng luôn bắt đầu trước jd.


def _month_row(month, year, leap):
    """(JDN mùng 1, JDN mùng 1 tháng sau) của tháng âm, hoặc None nếu năm đó không có tháng này."""
    rows, end = _months(year + 1 if month >= 11 else year)
    for index, (start, number, is_leap, lunar_year) in enumerate(rows):
        if (number, is_leap, lunar_year) == (month, bool(leap), year):
            following = rows[index + 1][0] if index + 1 < len(rows) else end
            return start, following
    return None


def month_length(month, year, leap=False):
    """Số ngày của tháng âm (29 hoặc 30). Năm không có tháng nhuận đó thì ValueError."""
    _check_year(year, lunar=True)
    row = _month_row(month, year, leap)
    if not row:
        raise ValueError(f"Năm âm {year} không có tháng {month} nhuận.")
    return row[1] - row[0]


def lunar_to_solar(day, month, year, leap=False):
    """Ngày âm sang ngày dương. Ngày không có thật (30 của tháng thiếu, tháng nhuận không có) thì ValueError."""
    _check_year(year, lunar=True)
    if not (1 <= month <= 12 and 1 <= day <= 30):
        raise ValueError("Ngày hoặc tháng âm không hợp lệ.")
    row = _month_row(month, year, leap)
    if not row:
        raise ValueError(f"Năm âm {year} không có tháng {month} nhuận.")
    start, following = row
    if start + day - 1 >= following:
        raise ValueError(f"Tháng {month}{' nhuận' if leap else ''} năm {year} chỉ có {following - start} ngày.")
    solar = date_from_jd(start + day - 1)
    _check_year(solar.year)  # Tháng 5 năm Kỷ Hợi 1899 là năm dương 1899: ngoài khoảng tính.
    return solar


def leap_month(year):
    """Tháng nhuận của năm âm year (1 tới 12), 0 nếu năm đó không nhuận."""
    _check_year(year)
    for table_year in (year, year + 1):
        rows, _ = _months(table_year)
        for _, month, leap, lunar_year in rows:
            if leap and lunar_year == year:
                return month
    return 0


def tet(year):
    """Ngày dương của mùng 1 Tết năm âm year."""
    return lunar_to_solar(1, 1, year)


# --- Can Chi ---


def can_chi_year(year):
    return f"{CAN[(year + 6) % 10]} {CHI[(year + 8) % 12]}"


def can_chi_month(month, year):
    """Tháng Giêng là tháng Dần. Tháng nhuận lấy Can Chi của tháng nó lặp lại."""
    return f"{CAN[(year * 12 + month + 3) % 10]} {CHI[(month + 1) % 12]}"


def can_chi_day(day):
    jd = jd_from_date(day)
    return f"{CAN[(jd + 9) % 10]} {CHI[(jd + 1) % 12]}"


def hour_branch(hour):
    """Giờ theo 12 con giáp: giờ Tý từ 23h tới 1h, giờ Sửu từ 1h tới 3h..."""
    return ((hour + 1) // 2) % 12


def can_chi_hour(day, hour):
    """Can Chi của giờ hour (0 tới 23) ngày day. Từ 23h đã sang giờ Tý của ngày hôm sau."""
    jd = jd_from_date(day) + (1 if hour >= 23 else 0)
    branch = hour_branch(hour)
    return f"{CAN[((jd - 1) * 2 + branch) % 10]} {CHI[branch]}"


def hour_span(branch):
    start = (branch * 2 - 1) % 24
    return f"{start}h-{(start + 2) % 24}h"


# --- Tiết khí ---


def _term_index(jdn):
    """Tiết khí đang hiệu lực lúc hết ngày jdn (0 giờ ngày hôm sau, giờ Việt Nam): 0 tới 23."""
    return math.floor(_sun_longitude(jdn + 0.5 - TIME_ZONE / 24) / math.pi * 12) % 24


def tiet_khi(day):
    """Tên tiết khí của ngày day (tiết bắt đầu trong ngày đó cũng tính là của ngày đó)."""
    return TIET_KHI[_term_index(jd_from_date(day))]


def terms_between(first, last):
    """Các tiết khí bắt đầu từ ngày first tới ngày last: [(ngày, tên)]."""
    found = []
    jd = jd_from_date(first)
    before = _term_index(jd - 1)
    while jd <= jd_from_date(last):
        now = _term_index(jd)
        if now != before:
            found.append((date_from_jd(jd), TIET_KHI[now]))
        before = now
        jd += 1
    return found


# --- Ngày lễ ---


def holidays(day, lunar=None):
    """Tên các ngày lễ rơi vào ngày day: lễ âm lịch trước, rồi lễ dương lịch."""
    lunar = lunar or solar_to_lunar(day)
    names = []
    if not lunar.leap and (lunar.day, lunar.month) in LUNAR_HOLIDAYS:
        names.append(LUNAR_HOLIDAYS[(lunar.day, lunar.month)])
    following = day + timedelta(days=1)
    if lunar.month == 12 and lunar.day >= 29 and following.year <= LAST_YEAR and solar_to_lunar(following)[:2] == (1, 1):
        names.append(GIAO_THUA)
    if (day.day, day.month) in SOLAR_HOLIDAYS:
        names.append(SOLAR_HOLIDAYS[(day.day, day.month)])
    return names


def is_lunar_holiday(name):
    return name == GIAO_THUA or name in LUNAR_HOLIDAYS.values()


# --- Chữ cho người đọc ---


def day_word(day):
    return f"mùng {day}" if day <= 10 else str(day)


def month_word(month, leap=False):
    return f"tháng {month}{' nhuận' if leap else ''}"


def full_text(lunar):
    """Ví dụ: "ngày mùng 8 tháng 10 năm Bính Ngọ", "ngày 15 tháng 6 nhuận năm Ất Tỵ"."""
    return f"ngày {day_word(lunar.day)} {month_word(lunar.month, lunar.leap)} năm {can_chi_year(lunar.year)}"


def short_text(lunar):
    """Ví dụ: "8/10", "15/6 nhuận"."""
    return f"{lunar.day}/{lunar.month}{' nhuận' if lunar.leap else ''}"


def tet_countdown(today):
    """(số ngày, câu dài, câu ngắn) tới Tết gần nhất. Trong ba ngày Tết thì số ngày là 0 và câu là lời chúc."""
    lunar = solar_to_lunar(today)
    if not lunar.leap and lunar.month == 1 and lunar.day <= 3:
        name = f"{day_word(lunar.day)} Tết {can_chi_year(lunar.year)}"
        return 0, f"Hôm nay là {name}, chúc bạn năm mới an khang", name[0].upper() + name[1:]
    year = lunar.year + 1
    if year > LAST_YEAR:
        return None, "", ""
    days = (tet(year) - today).days
    name = f"Tết {can_chi_year(year)}"
    if days == 1:
        return 1, f"Đêm nay giao thừa, mai là {name} rồi", "Mai là Tết"
    return days, f"Còn {days} ngày nữa là {name}", f"Tết còn {days} ngày"


def today_info(today, hour=None):
    """Khối "Hôm nay" (hay ngày khách chọn) của trang, và dòng ngắn ở trang chủ."""
    lunar = solar_to_lunar(today)
    days, countdown, countdown_short = tet_countdown(today)
    full = full_text(lunar)
    info = {
        "lunar": lunar,
        "full": full,
        "full_cap": full[0].upper() + full[1:],
        "short": short_text(lunar),
        "year_name": can_chi_year(lunar.year),
        "day_name": can_chi_day(today),
        "month_name": can_chi_month(lunar.month, lunar.year),
        "term": tiet_khi(today),
        "countdown": countdown,
        "countdown_short": countdown_short,
        "countdown_days": days,
        "tet_name": f"Tết {can_chi_year(lunar.year + 1)}" if days else "",
        "holidays": holidays(today, lunar),
        "weekday": WEEKDAYS[today.weekday()],
        "iso": today.isoformat(),
        "solar": today.strftime("%d/%m/%Y"),
        "day": today.day,
        "month_label": f"Tháng {today.month}/{today.year}",
    }
    if hour is not None:
        branch = hour_branch(hour)
        info["hour"] = {"chi": CHI[branch], "span": hour_span(branch), "name": can_chi_hour(today, hour)}
    return info


def moon_mark(day):
    """Dấu nhỏ cho lưới lịch sự kiện (/lich): mùng 1 và rằm. {"text": "1/10" hay "Rằm", "label": ...} hoặc None."""
    try:
        lunar = solar_to_lunar(day)
    except ValueError:
        return None
    if lunar.day not in (1, 15):
        return None
    month = month_word(lunar.month, lunar.leap)
    if lunar.day == 1:
        return {"text": f"1/{lunar.month}{'N' if lunar.leap else ''}", "label": f"mùng 1 {month} âm lịch"}
    return {"text": "Rằm", "label": f"rằm {month} âm lịch"}


def home_line(today):
    """Dòng ngắn cho trang chủ và /ngay-nay. Ngoài khoảng năm tính được thì None, để trang ẩn dòng này."""
    try:
        info = today_info(today)
    except ValueError:
        return None
    return {"date": f"{info['short']} {info['year_name']}", "full": info["full"], "countdown": info["countdown"],
            "countdown_short": info["countdown_short"]}


# --- Trang /lich-am ---


def _parse_month(args, today, picked):
    """?thang=2026-12, hoặc ?nam=2026&th=12 (ô chọn tháng), hoặc tháng của ?ngay=. Sai thì về tháng này."""
    value = str(args.get("thang", ""))
    if not value and "nam" in args:
        value = f"{str(args.get('nam', '')).strip()[:4]}-{str(args.get('th', '')).strip()[:2].zfill(2)}"
    if not value and picked:
        return picked.year, picked.month
    try:
        year, month = (int(part) for part in value.split("-"))
        if FIRST_YEAR <= year <= LAST_YEAR and 1 <= month <= 12 and len(value) == 7:
            return year, month
    except ValueError:
        pass
    return min(max(today.year, FIRST_YEAR), LAST_YEAR), today.month


def _shift(year, month, step):
    """Tháng trước, tháng sau: {"value": "2026-12", "label": "Tháng 12/2026"}, hoặc None nếu ra ngoài khoảng năm."""
    year, month = divmod(year * 12 + month - 1 + step, 12)
    if not FIRST_YEAR <= year <= LAST_YEAR:
        return None
    return {"value": f"{year:04d}-{month + 1:02d}", "label": f"Tháng {month + 1}/{year}"}


def _int(value, low, high):
    try:
        number = int(str(value).strip())
    except ValueError:
        return None
    return number if low <= number <= high else None


def convert_form(args):
    """Ô đổi ngày âm sang dương: ?am-ngay=15&am-thang=8&am-nam=2027&nhuan=1."""
    if "am-ngay" not in args:
        return None
    raw = {key: str(args.get(key, ""))[:6] for key in ("am-ngay", "am-thang", "am-nam")}
    form = {"day": raw["am-ngay"], "month": raw["am-thang"], "year": raw["am-nam"], "leap": args.get("nhuan") == "1"}
    day, month, year = _int(raw["am-ngay"], 1, 30), _int(raw["am-thang"], 1, 12), _int(raw["am-nam"], FIRST_YEAR, LAST_YEAR)
    if day is None or month is None or year is None:
        form["error"] = f"Bạn nhập ngày từ 1 tới 30, tháng từ 1 tới 12 và năm từ {FIRST_YEAR} tới {LAST_YEAR} nhé."
        return form
    try:
        solar = lunar_to_solar(day, month, year, form["leap"])
    except ValueError:
        if form["leap"] and leap_month(year) != month:
            leap = leap_month(year)
            form["error"] = (f"Năm {can_chi_year(year)} ({year}) không có tháng {month} nhuận. "
                             + (f"Năm đó nhuận tháng {leap}." if leap else "Năm đó không có tháng nhuận."))
        else:
            form["error"] = (f"Tháng {month}{' nhuận' if form['leap'] else ''} năm {can_chi_year(year)} chỉ có "
                             f"{month_length(month, year, form['leap'])} ngày.")
        return form
    lunar = full_text(LunarDate(day, month, year, form["leap"]))
    form["result"] = {
        "lunar": lunar[0].upper() + lunar[1:],
        "solar": f"{WEEKDAYS[solar.weekday()]}, {solar:%d/%m/%Y}",
        "iso": solar.isoformat(),
        "href": f"?thang={solar:%Y-%m}&ngay={solar.isoformat()}#ngay-chon",
    }
    return form


def _picked(args):
    """?ngay=2026-12-05: ngày khách bấm trong lưới."""
    raw = str(args.get("ngay", ""))
    try:
        day = date.fromisoformat(raw) if len(raw) == 10 else None
    except ValueError:
        return None
    return day if day and FIRST_YEAR <= day.year <= LAST_YEAR else None


def _cell(day, today, picked, href_month, term):
    lunar = solar_to_lunar(day)
    names = holidays(day, lunar)
    label = f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}, âm lịch {full_text(lunar)}"
    label += "".join(f", {name}" for name in names) + (f", bắt đầu tiết {term}" if term else "")
    return {
        "day": day, "number": day.day, "iso": day.isoformat(), "lunar": lunar, "lunar_day": lunar.day,
        # Ngày mùng 1 và ngày đầu lưới ghi cả tháng âm, để biết đang ở tháng âm nào. Chữ N: tháng nhuận.
        "lunar_mark": f"{lunar.day}/{lunar.month}{'N' if lunar.leap else ''}" if lunar.day == 1 or day.day == 1
                      else str(lunar.day),
        "moon": "moi" if lunar.day == 1 else "ram" if lunar.day == 15 else "",
        "today": day == today, "picked": day == picked, "past": day < today, "weekend": day.weekday() >= 5,
        "holidays": names, "lunar_holiday": any(is_lunar_holiday(name) for name in names), "term": term,
        "href": f"?thang={href_month}&ngay={day.isoformat()}#{'hom-nay' if day == today else 'ngay-chon'}",
        "label": label,
    }


def page(args, today, hour=None):
    """Mọi thứ trang /lich-am cần."""
    picked = _picked(args)
    year, month = _parse_month(args, today, picked)
    if picked and (picked.year, picked.month) != (year, month):
        picked = None  # Chỉ nhận ngày thuộc tháng đang xem.
    first = date(year, month, 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    href_month = f"{year:04d}-{month:02d}"
    terms = terms_between(first, last)
    term_days = dict(terms)
    cells = [_cell(first + timedelta(days=offset), today, picked, href_month, term_days.get(first + timedelta(days=offset), ""))
             for offset in range((last - first).days + 1)]
    padded = [None] * first.weekday() + cells
    padded += [None] * (-len(padded) % 7)
    weeks = [padded[index:index + 7] for index in range(0, len(padded), 7)]

    def when(cell):
        return {"iso": cell["iso"], "date": f"{cell['day']:%d/%m}", "weekday": WEEKDAYS_SHORT[cell["day"].weekday()],
                "lunar": short_text(cell["lunar"]), "past": cell["past"], "today": cell["today"]}

    events = [{**when(cell), "name": name, "lunar_kind": is_lunar_holiday(name)}
              for cell in cells for name in cell["holidays"]]
    moons = [{**when(cell), "name": "Mùng 1" if cell["moon"] == "moi" else "Rằm"} for cell in cells if cell["moon"]]
    by_day = {cell["day"]: cell for cell in cells}
    term_list = [{**when(by_day[day]), "name": name} for day, name in terms]
    lunar_months = []
    for lunar in dict.fromkeys((cell["lunar"].month, cell["lunar"].leap, cell["lunar"].year) for cell in cells):
        number, leap, lunar_year = lunar
        lunar_months.append(f"{month_word(number, leap)} năm {can_chi_year(lunar_year)} "
                            f"({month_length(number, lunar_year, leap)} ngày)")
    lunar_year = cells[-1]["lunar"].year
    leap = leap_month(lunar_year)
    return {
        "year": year, "month": month, "value": href_month, "title": f"Tháng {month}/{year}",
        "lunar_months": lunar_months, "weeks": weeks, "weekdays": WEEKDAYS_SHORT, "weekdays_long": WEEKDAYS,
        "events": events, "terms": term_list, "moons": moons,
        "prev": _shift(year, month, -1), "next": _shift(year, month, 1),
        "is_this_month": (year, month) == (today.year, today.month),
        "today": today_info(today, hour) if FIRST_YEAR <= today.year <= LAST_YEAR else None,
        "picked": today_info(picked) if picked and picked != today else None,
        "convert": convert_form(args),
        "year_note": (f"Năm {can_chi_year(lunar_year)} ({lunar_year}) nhuận tháng {leap}, có 13 tháng âm."
                      if leap else f"Năm {can_chi_year(lunar_year)} ({lunar_year}) không có tháng nhuận."),
        "first_year": FIRST_YEAR, "last_year": LAST_YEAR, "month_numbers": range(1, 13),
    }


# --- Bản chữ cho curl ---


def text(pen, view):
    """curl hoangphucle.com/lich-am: khối Hôm nay, lưới tháng (số nhỏ là ngày âm), ngày lễ và tiết khí."""
    import ban_chu  # Chỉ bản chữ cần, để phần đổi ngày ở trên không phụ thuộc gì.

    lines = []
    info = view["today"]
    if info:
        lines += [pen.bold("Hôm nay"),
                  f"  {info['weekday']}, {info['solar']}",
                  f"  Âm lịch: {info['full']}",
                  f"  Ngày {info['day_name']}, tháng {info['month_name']}, năm {info['year_name']}",
                  f"  Tiết khí: {info['term']}"]
        if info.get("hour"):
            lines.append(f"  Giờ {info['hour']['chi']} ({info['hour']['span']}): {info['hour']['name']}")
        if info["countdown"]:
            lines.append(f"  {info['countdown']}.")
        lines.append("")
    lines.append(pen.bold(f"{view['title']}"))
    lines.append(ban_chu.wrap(f"Âm lịch: {', '.join(view['lunar_months'])}. {view['year_note']}", ban_chu.WIDTH))
    lines.append("")
    lines.append("  " + "".join(f"{name:<10}" for name in view["weekdays"]).rstrip())
    for week in view["weeks"]:
        row = ""
        for cell in week:
            if not cell:
                row += " " * 10
                continue
            piece = f"{cell['number']:>2} {cell['lunar_mark']}" + ("*" if cell["today"] else "")
            piece = f"{piece:<10}"
            row += pen.green(piece) if cell["today"] else piece
        lines.append(("  " + row).rstrip())
    lines.append(pen.dim("  Số bên phải là ngày âm, mùng 1 ghi cả tháng (N: tháng nhuận), * là hôm nay."))
    lines.append("")
    for title, items in (("Ngày lễ", view["events"]), ("Mùng 1 và rằm", view["moons"]),
                         ("Tiết khí bắt đầu", view["terms"])):
        if items:
            lines.append(pen.bold(title))
            lines += [f"  {item['weekday']} {item['date']} (âm {item['lunar']}): {item['name']}" for item in items]
            lines.append("")
    lines.append(pen.dim(ban_chu.wrap("Lịch tính theo giờ Việt Nam (UTC+7) bằng thuật toán thiên văn của "
                                      "Hồ Ngọc Đức, nên có năm lệch với lịch Trung Quốc (UTC+8).", ban_chu.WIDTH)))
    lines.append(f"Xem lưới lịch đầy đủ: {ban_chu.SITE_URL}/lich-am?thang={view['value']}")
    host = ban_chu.SITE_URL.removeprefix("https://")
    hints = [f"curl '{host}/lich-am?thang={item['value']}'" for item in (view["prev"], view["next"]) if item]
    lines += ["", pen.dim("Gõ tiếp:")] + [pen.dim(f"  {hint}") for hint in hints]
    return ban_chu.page(pen, f"Lịch âm {view['title'].lower()}", lines)
