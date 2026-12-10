"""Phòng mô hình (/mo-hinh): bốn mô hình tài chính nhỏ, điền sẵn bằng số trang đã lưu, khách sửa được hết.

1. Ngang giá lãi suất có phòng ngừa (CIP): tỷ giá kỳ hạn hợp lý F = S × (1 + i_VND × d/365) / (1 + i_USD × d/360).
   Lãi đồng tính ACT/365, lãi USD tính ACT/360 (SOFR, EFFR đều vậy). Lợi suất tín phiếu của Bộ Tài chính Mỹ là lợi
   suất kiểu trái phiếu (tính theo 365 ngày) nên được nhân 360/365 trước khi dùng. d là số ngày thật từ hôm nay tới
   cùng ngày đó sau n tháng (thị trường thật tính từ ngày giá trị giao ngay, thường sau hai ngày làm việc).
2. Lãi suất thực (Fisher): r = (1 + i) / (1 + π) - 1, và cách tính nhanh i - π.
3. Định giá trái phiếu: giá có lãi dồn (giá bẩn) chiết khấu từng dòng tiền theo lợi suất mỗi kỳ y/f, kỳ đang chạy
   tính theo phần kỳ còn lại (cách của thị trường), lãi dồn chia đều theo phần kỳ đã qua. Duration Macaulay, duration
   sửa đổi, độ lồi (tính theo năm), giá đổi khi lợi suất lên xuống 1 điểm % (tính lại thật so với ước bằng duration).
4. Ngang giá lãi suất không phòng ngừa (UIP): mốc tham khảo trong sách, tỷ giá kỳ vọng S × ((1 + i_VND) / (1 + i_USD))^n.

Hàm tính (cip, so_voi_thi_truong, fisher, trai_phieu, uip, lich_su_lai_thuc) là hàm thuần, chỉ nhận số và trả số.
nguon() đọc số đã lưu (bảng macro_auto, macro_manual, macro_manual_log của vi_mo.py) cộng tỷ giá Vietcombank trong bộ
nhớ của prices.py. trang() gộp số khách gõ (tham số GET) với số đã lưu và viết sẵn mọi chữ cho templates/mo_hinh.html.
Khách gõ gì cũng không làm trang lỗi: số sai thì dùng số mặc định và báo cạnh ô.

Ô nào có nguồn thì đi kèm một ô ẩn <tên>_goc giữ số trang đã điền. Khách gửi lại đúng số đó thì trang hiểu là khách
không sửa và lấy số theo nguồn đang chọn (đổi kỳ hạn hay đổi nguồn thì số đổi theo). Khác đi là số khách tự nhập.
"""
import calendar
import math
import re
import sqlite3
import unicodedata
from datetime import date

from markupsafe import Markup

import bieu_do
import market
import phan_tich_them
import vi_mo

TEXT_MAX = 32
TENORS = (1, 3, 6, 12)
FREQUENCIES = {1: "Mỗi năm một lần", 2: "Nửa năm một lần", 4: "Mỗi quý một lần", 12: "Mỗi tháng một lần"}
BASE_VND = 365
BASE_USD = 360
TBILL_TO_MONEY_MARKET = 360 / 365
UIP_YEARS_MAX = 10
SHOCK = 0.01  # 1 điểm %, tức 100 điểm cơ bản
NEAR_PARITY = 0.05  # %/năm: chênh lệch nhỏ hơn mức này coi như khớp ngang giá
HISTORY_MIN = 3
HISTORY_MAX = 60
STALE_DAYS = vi_mo.STALE_DAYS
CPI_STALE_DAYS = 45  # CPI công bố mỗi tháng một lần
MINUS = "−"

# Số mặc định khi trang chưa lưu được số nào. Đi kèm câu ghi chú nói rõ là số để thử.
FALLBACK = {"s": 25000.0, "i_vnd": 4.5, "i_usd": 4.0, "dn": 5.0, "cpi": 3.5, "ls": 5.0}
BOND_DEFAULTS = {"mg": 100.0, "cp": 4.0, "tan_suat": 2, "nam": 10.0}
UIP_DEFAULT_YEARS = 3

# Giới hạn từng ô: (thấp nhất, cao nhất). Lãi suất tính bằng %/năm.
LIMITS = {
    "s": (0.0001, 10_000_000.0), "i_vnd": (-10.0, 100.0), "i_usd": (-10.0, 100.0), "f": (0.0001, 10_000_000.0),
    "dn": (-10.0, 100.0), "cpi": (-20.0, 100.0),
    "mg": (0.01, 1e12), "cp": (0.0, 50.0), "nam": (0.01, 100.0), "ls": (-5.0, 50.0),
    "uip_nam": (1, UIP_YEARS_MAX),
}
# Ô có số lớn: "25.600" là hai mươi lăm nghìn sáu trăm, không phải 25,6.
THOUSANDS = {"s", "f", "mg"}

SPOT_SOURCES = (
    ("nhnn", "s_nhnn", "Tỷ giá trung tâm NHNN"),
    ("vcb", "s_vcb", "Vietcombank bán ra"),
    ("thi-truong", "s_thi_truong", "USD/VND thị trường"),
)
USD_SOURCES = (
    ("tin-phieu", None, "Tín phiếu Mỹ"),
    ("sofr", "sofr", "SOFR"),
    ("effr", "effr", "EFFR"),
)
NOMINAL_SOURCES = (
    ("huy-dong", "huy_dong_12t", "Lãi suất huy động 12 tháng"),
    ("omo", "omo_ls", "Lãi suất OMO"),
    ("lnh-on", "lnh_on", "Liên ngân hàng qua đêm"),
    ("lnh-1m", "lnh_1m", "Liên ngân hàng 1 tháng"),
)
TBILL_KEYS = {1: "1 Mo", 3: "3 Mo", 6: "6 Mo", 12: "1 Yr"}
FORWARD_KINDS = (("ty-gia", "Tỷ giá kỳ hạn (đồng/USD)"), ("diem", "Điểm kỳ hạn F − S (đồng)"))
MANUAL_KEYS = ("lnh_on", "lnh_1w", "lnh_1m", "omo_ls", "huy_dong_12t", "cpi")
# Lãi suất "gần chính sách" cho biểu đồ lãi suất thực: OMO nếu có, không thì liên ngân hàng qua đêm.
POLICY_KEYS = ("omo_ls", "lnh_on")
POLICY_NAMES = {"omo_ls": ("Lãi suất OMO", "lãi suất OMO"), "lnh_on": ("Liên ngân hàng qua đêm", "lãi liên ngân hàng qua đêm")}

# Tên thuật ngữ thử khớp với trang /thuat-ngu, theo từng mô hình: (tên của chính mô hình, thuật ngữ liên quan).
GLOSSARY_NAMES = {
    "cip": (("Ngang giá lãi suất có phòng ngừa", "Covered interest parity", "CIP", "Ngang giá lãi suất"),
            ("Điểm kỳ hạn", "Swap points", "Forward points", "Điểm swap", "Tỷ giá kỳ hạn", "Hoán đổi ngoại tệ",
             "FX swap", "Tỷ giá trung tâm", "SOFR")),
    "fisher": (("Lãi suất thực", "Real interest rate", "Phương trình Fisher", "Hiệu ứng Fisher"),
               ("Lãi suất danh nghĩa", "Lạm phát", "CPI", "OMO", "Lãi suất liên ngân hàng")),
    "trai_phieu": (("Định giá trái phiếu", "Trái phiếu", "Bond"),
                   ("Lợi suất đáo hạn", "Yield to maturity", "YTM", "Duration sửa đổi", "Modified duration", "Duration",
                    "Thời lượng", "Độ lồi", "Convexity", "Lãi dồn tích", "Accrued interest", "Coupon",
                    "Điểm cơ bản", "Basis point")),
    "uip": (("Ngang giá lãi suất không phòng ngừa", "Uncovered interest parity", "UIP"),
            ("Carry trade", "Kinh doanh chênh lệch lãi suất", "Phần bù rủi ro")),
}


# --- Đọc số khách gõ ---


def doc_so(text, thousands=False):
    """Chữ thành số, hoặc None. Nhận 4.5 và 4,5 (dấu phẩy là dấu thập phân), 1.234.567 và 1.234,5 (dấu chấm ngăn
    hàng nghìn), dấu % ở cuối. thousands=True: "25.600" đọc là 25600 (ô tỷ giá, mệnh giá)."""
    if not isinstance(text, str) or len(text) > 4 * TEXT_MAX:
        return None
    text = unicodedata.normalize("NFKC", text).replace(MINUS, "-").replace(" ", "").strip().rstrip("%")
    if not text or len(text) > TEXT_MAX:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")  # 1.234,5
        else:
            text = text.replace(",", "")  # 1,234.5
    elif "," in text:
        if text.count(",") > 1:
            return None
        text = text.replace(",", ".")
    elif re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3}){2,}", text) or (thousands and re.fullmatch(r"[+-]?\d{1,3}\.\d{3}", text)):
        text = text.replace(".", "")
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?|[+-]?\.\d+", text):
        return None
    value = float(text)
    return value if math.isfinite(value) else None


def so_trong_chu(text):
    """Số đầu tiên trong một số nhập tay như "4,50%" hay "3,2% (tháng 10)". Không có thì None."""
    if not isinstance(text, str):
        return None
    match = re.search(r"[+\-−]?\d+(?:[.,]\d+)*", text)
    return doc_so(match.group(0)) if match else None


# --- Cách viết số ---


def so(value, decimals=2):
    text = market.vn_number(value, decimals)
    return text[1:] if text.startswith("-") and not text.strip("-0,.") else text  # không viết "-0,00"


def gon(value, decimals=6):
    """Số viết gọn, bỏ số 0 thừa sau dấu phẩy: 0,0001 và 100 và -10."""
    text = so(value, decimals)
    return text.rstrip("0").rstrip(",") if "," in text else text


def phan_tram(value, decimals=2):
    """Giá trị đã là % (4.5 thành "4,50%")."""
    return so(value, decimals) + "%"


def lai(value):
    """Lãi suất: ít nhất 2, nhiều nhất 4 chữ số lẻ (4,50% và 4,2411%)."""
    text = so(value, 4)
    while text.endswith("0") and len(text.split(",")[-1]) > 2:
        text = text[:-1]
    return text + "%"


def co_dau(value, decimals=2, suffix=""):
    text = so(value, decimals)
    return ("+" + text if value > 0 and text.strip("0,.") else text) + suffix


def tho(value, decimals=6):
    """Số cho thuộc tính value của ô nhập type=number: dấu chấm thập phân, không ngăn hàng nghìn, bỏ số 0 thừa."""
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def ngay(day):
    return day.strftime("%d/%m/%Y")


def chu_so_le(value):
    """Số chữ số sau dấu phẩy hợp với độ lớn: tỷ giá 25.600 không cần lẻ, tỷ giá 1,08 cần 4 chữ số."""
    return 0 if abs(value) >= 1000 else 2 if abs(value) >= 10 else 4


# --- Ngày ---


def ngay_dao_han(today, months):
    """Cùng ngày đó sau months tháng; tháng đích ngắn hơn thì lấy ngày cuối tháng (31/1 + 1 tháng = 28/2)."""
    index = today.month - 1 + months
    year, month = today.year + index // 12, index % 12 + 1
    return date(year, month, min(today.day, calendar.monthrange(year, month)[1]))


# --- 1. Ngang giá lãi suất có phòng ngừa ---


def cip(spot, i_vnd, i_usd, days):
    """Lãi suất tính bằng %/năm. Trả các bước tính và tỷ giá kỳ hạn hợp lý."""
    usd = 1 + i_usd / 100 * days / BASE_USD
    vnd = 1 + i_vnd / 100 * days / BASE_VND
    forward = spot * vnd / usd
    points = forward - spot
    return {"usd_growth": usd, "vnd_growth": vnd, "vnd_end": spot * vnd, "forward": forward, "points": points,
            "premium": points / spot * BASE_VND / days * 100, "differential": i_vnd - i_usd}


def so_voi_thi_truong(spot, fair, market_forward, i_usd, days):
    """So tỷ giá kỳ hạn khách thấy với mức hợp lý. gap > 0: USD kỳ hạn đắt hơn mức ngang giá."""
    usd = 1 + i_usd / 100 * days / BASE_USD
    gap = market_forward - fair
    return {
        "gap": gap,
        "gap_annual": gap / spot * BASE_VND / days * 100,
        # Lãi suất đồng mà tỷ giá kỳ hạn này ngầm định, giữ nguyên lãi USD.
        "implied_vnd": (market_forward / spot * usd - 1) * BASE_VND / days * 100,
        # Lãi chắc chắn (trước phí) ở cuối kỳ cho mỗi 1 USD gốc ở đầu kỳ, tính bằng đồng.
        "profit_per_usd": abs(gap) * usd,
    }


# --- 2. Lãi suất thực ---


def fisher(nominal, inflation):
    """Cả hai tính bằng %/năm. exact: (1 + i)/(1 + π) - 1; approx: i - π."""
    exact = ((1 + nominal / 100) / (1 + inflation / 100) - 1) * 100
    approx = nominal - inflation
    return {"exact": exact, "approx": approx, "gap": approx - exact}


def lich_su_lai_thuc(rows, policy_keys=POLICY_KEYS):
    """rows: (khoá, ngày ISO, chữ số liệu) trong bảng macro_manual_log. Trả (khoá lãi suất đã dùng, các điểm
    (ngày, lãi danh nghĩa, CPI, lãi thực)). Mỗi điểm lấy CPI mới nhất tính tới ngày đó. Ít hơn HISTORY_MIN điểm thì
    (None, [])."""
    series = {}
    for row in rows:
        try:
            key, as_of, text = row
            day = date.fromisoformat(as_of)
        except (TypeError, ValueError):
            continue
        value = so_trong_chu(text)
        if value is None or not -20 <= value <= 100:
            continue
        series.setdefault(key, {})[day] = value
    cpi = sorted(series.get("cpi", {}).items())
    for key in policy_keys:
        points = []
        for day, rate in sorted(series.get(key, {}).items()):
            known = [value for when, value in cpi if when <= day]
            if known:
                points.append((day, rate, known[-1], fisher(rate, known[-1])["exact"]))
        if len(points) >= HISTORY_MIN:
            return key, points[-HISTORY_MAX:]
    return None, []


# --- 3. Trái phiếu ---


def _dong_tien(face, coupon, freq, years):
    """Các dòng tiền còn lại: (số kỳ tính từ hôm nay, tiền), phần kỳ còn lại tới coupon gần nhất, tiền mỗi kỳ."""
    periods = round(years * freq, 9)
    count = max(1, math.ceil(periods - 1e-9))
    left = periods - (count - 1)
    left = 1.0 if left > 1 - 1e-9 else left
    payment = face * coupon / 100 / freq
    flows = [(index + left, payment + (face if index == count - 1 else 0)) for index in range(count)]
    return flows, left, payment


def gia_trai_phieu(face, coupon, freq, years, yld):
    """Giá có lãi dồn (giá bẩn) ở lợi suất yld (%/năm, ghép theo tần suất trả coupon)."""
    flows, _, _ = _dong_tien(face, coupon, freq, years)
    rate = 1 + yld / 100 / freq
    return sum(amount / rate ** time for time, amount in flows)


def trai_phieu(face, coupon, freq, years, yld):
    """Giá, lãi dồn, duration, độ lồi, và giá đổi khi lợi suất lên hay xuống SHOCK."""
    flows, left, payment = _dong_tien(face, coupon, freq, years)
    rate = 1 + yld / 100 / freq
    values = [(time, amount / rate ** time) for time, amount in flows]
    dirty = sum(value for _, value in values)
    accrued = payment * (1 - left)
    macaulay = sum(time / freq * value for time, value in values) / dirty
    modified = macaulay / rate
    convexity = sum(value * time * (time + 1) for time, value in values) / (rate ** 2 * freq ** 2) / dirty
    shocks = []
    for move in (SHOCK, -SHOCK):
        exact = gia_trai_phieu(face, coupon, freq, years, yld + move * 100) - dirty
        by_duration = -modified * move * dirty
        with_convexity = by_duration + 0.5 * convexity * move ** 2 * dirty
        shocks.append({"move": move, "yield": yld + move * 100, "price": dirty + exact, "exact": exact,
                       "exact_pct": exact / dirty * 100, "duration": by_duration, "duration_pct": by_duration / dirty * 100,
                       "convexity": with_convexity, "convexity_pct": with_convexity / dirty * 100,
                       "error_pct": (by_duration - exact) / dirty * 100})
    return {"dirty": dirty, "clean": dirty - accrued, "accrued": accrued, "payments": len(flows), "payment": payment,
            "left": left, "macaulay": macaulay, "modified": modified, "convexity": convexity,
            "dv01": modified * dirty * 0.0001, "shocks": shocks}


def duong_gia(face, coupon, freq, years, yld, step=0.5, side=6):
    """Các điểm (lợi suất, giá tính lại, giá ước theo duration) quanh lợi suất đang chọn, cho biểu đồ."""
    base = trai_phieu(face, coupon, freq, years, yld)
    points = []
    for index in range(-side, side + 1):
        level = yld + index * step
        if level < LIMITS["ls"][0] - 1e-9:
            continue
        estimate = base["dirty"] * (1 - base["modified"] * (level - yld) / 100)
        points.append((level, gia_trai_phieu(face, coupon, freq, years, level), estimate))
    return points


# --- 4. Ngang giá lãi suất không phòng ngừa ---


def uip(spot, i_vnd, i_usd, years):
    """Mốc tham khảo: tỷ giá kỳ vọng sau mỗi năm nếu UIP đúng, lãi suất ghép năm."""
    ratio = (1 + i_vnd / 100) / (1 + i_usd / 100)
    path = [(year, spot * ratio ** year) for year in range(1, years + 1)]
    return {"exact": (ratio - 1) * 100, "approx": i_vnd - i_usd, "ratio": ratio, "path": path, "end": path[-1][1]}


# --- Số đã lưu trên trang ---


def _fact(value, day, source, what, link="", when=None, stale_days=STALE_DAYS):
    return {"value": value, "day": day, "source": source, "what": what, "link": link, "when": when or ngay(day),
            "stale_days": stale_days}


def du_kien(auto, manual, vcb=None):
    """Số đã lưu thành {tên: {value, day, source, what, link, when}}. Số nào thiếu hay lạ thì bỏ qua.
    auto: vi_mo.load_auto(); manual: {khoá: (chữ, ngày ISO, nguồn, link)}; vcb: prices.Board.fx.current()."""
    facts = {}

    def add(name, value, day_text, source, what, link="", low=None, high=None, **extra):
        try:
            day = date.fromisoformat(day_text)
            value = float(value)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value) or (low is not None and value < low) or (high is not None and value > high):
            return
        facts[name] = _fact(value, day, source, what, link, **extra)

    auto = auto if isinstance(auto, dict) else {}
    try:
        sbv = auto.get("sbv") or {}
        add("s_nhnn", sbv.get("central"), sbv.get("day"), "NHNN", "tỷ giá trung tâm", vi_mo.SBV_PAGE, 1000, 100000)
        fx = auto.get("fx") or {}
        add("s_thi_truong", fx.get("close"), fx.get("day"), "VNDirect", "USD/VND thị trường", "", 1000, 100000)
        fed = auto.get("fed") or {}
        for name in ("sofr", "effr"):
            row = fed.get(name) or {}
            add(name, row.get("rate"), row.get("day"), "Fed New York", name.upper(), vi_mo.FED_PAGE, -5, 30)
        ust = auto.get("ust") or {}
        bills = dict(ust.get("bills") or {})
        if "3 Mo" not in bills and "3 Mo" in (ust.get("rates") or {}):
            bills["3 Mo"] = ust["rates"]["3 Mo"]
        for months, key in TBILL_KEYS.items():
            if key in bills:
                label = "lợi suất tín phiếu Mỹ 1 năm" if months == 12 else f"lợi suất tín phiếu Mỹ {months} tháng"
                add(f"tbill_{months}", bills[key], ust.get("day"), "Bộ Tài chính Mỹ", label, vi_mo.UST_PAGE, 0, 30)
        if "10 Yr" in (ust.get("rates") or {}):
            add("ust_10", ust["rates"]["10 Yr"], ust.get("day"), "Bộ Tài chính Mỹ", "lợi suất trái phiếu Mỹ 10 năm",
                vi_mo.UST_PAGE, 0, 30)
    except (AttributeError, TypeError):
        pass  # Dữ liệu lưu có dạng lạ: bỏ phần đó, trang vẫn chạy với số mặc định.
    for key, row in (manual or {}).items():
        try:
            text, as_of, source, link = row
        except (TypeError, ValueError):
            continue
        value = so_trong_chu(text) if key in MANUAL_KEYS else None
        if value is not None:
            what = "CPI so với cùng kỳ" if key == "cpi" else vi_mo.MANUAL[key].lower()
            add(key, value, as_of, source, what, link, -20, 100,
                stale_days=CPI_STALE_DAYS if key == "cpi" else STALE_DAYS)
    try:
        usd = next((rate for rate in vcb["data"]["rates"] if rate["code"] == "USD"), None) if vcb else None
        if usd and usd.get("sell") and 1000 <= usd["sell"] <= 100000:
            moment = vcb["fetched_at"]
            facts["s_vcb"] = _fact(float(usd["sell"]), moment.date(), "Vietcombank", "USD bán ra", "",
                                   moment.strftime("%H:%M %d/%m/%Y"))
    except (KeyError, TypeError, AttributeError, ValueError):
        pass
    return facts


def nguon(db, vcb=None):
    """Đọc số đã lưu trong cơ sở dữ liệu (chỉ đọc). Trả (du_kien(...), các dòng lịch sử nhập tay)."""
    auto = vi_mo.load_auto(db)
    manual = {row[0]: tuple(row[1:]) for row in db.execute("SELECT key, value, as_of, source, link FROM macro_manual")}
    try:
        log = db.execute("SELECT key, as_of, value FROM macro_manual_log WHERE key IN (?, ?, ?) ORDER BY as_of",
                         ("cpi", *POLICY_KEYS)).fetchall()
    except sqlite3.OperationalError:
        log = []  # Cơ sở dữ liệu cũ chưa có bảng lịch sử.
    return du_kien(auto, manual, vcb), [tuple(row) for row in log]


# --- Dựng trang ---


def _note(fact, today, prefix="", suffix=""):
    if not fact:
        return None
    text = f"{prefix}{fact['what']}, {fact['source']}{suffix}"
    return {"text": text[:1].upper() + text[1:], "when": fact["when"], "link": fact["link"], "fallback": False,
            "stale": (today - fact["day"]).days > fact["stale_days"]}


def _fallback(text):
    return {"text": text, "when": "", "stale": False, "link": "", "fallback": True}


class _Form:
    """Gom các ô của trang: giá trị dùng để tính, ghi chú nguồn, lỗi, và mọi tham số để giữ lại khi gửi form."""

    def __init__(self, args):
        self.args = args
        self.fields = {}
        self.values = {}
        self.options = {}

    def _get(self, name):
        try:
            value = self.args.get(name, "")
        except (AttributeError, TypeError):
            return ""
        return value if isinstance(value, str) else ""

    def choice(self, name, options, default):
        """options: [(khoá, chữ hiện ra)]. Khoá lạ thì dùng default."""
        self.options[name] = list(options)
        keys = [key for key, _ in options]
        picked = self._get(name).strip()
        picked = picked if picked in keys else default
        self.values[name] = picked
        return picked

    def number(self, model, name, label, default, note=None, sourced=False, integer=False):
        low, high = LIMITS[name]
        raw = self._get(name).strip()
        value, own, error = default, False, ""
        if raw:
            typed = doc_so(raw, name in THOUSANDS)
            if typed is None:
                error = "Không đọc được số này nên trang dùng số mặc định."
            elif integer and typed != int(typed):
                error = "Ô này chỉ nhận số nguyên nên trang dùng số mặc định."
            elif not low <= typed <= high:
                error = f"Số phải từ {gon(low)} đến {gon(high)}, trang dùng số mặc định."
            else:
                original = doc_so(self._get(name + "_goc").strip()) if sourced else None
                if original is None or abs(typed - original) > 1e-9 * max(1.0, abs(original)):
                    value = typed
                    own = abs(typed - default) > 1e-9 * max(1.0, abs(default))
        value = int(value) if integer else value
        self.values[name] = tho(value)
        if sourced:
            self.values[name + "_goc"] = tho(default)
        self.fields[name] = {"name": name, "model": model, "label": label, "value": tho(value), "low": tho(low),
                             "high": tho(high), "integer": integer, "sourced": sourced, "goc": tho(default),
                             "own": own, "error": error, "note": None if own else note}
        return value

    def optional(self, model, name, label):
        """Ô không bắt buộc (tỷ giá kỳ hạn khách thấy). Trống thì None."""
        high = LIMITS[name][1]
        raw = self._get(name).strip()
        value, error = None, ""
        if raw:
            typed = doc_so(raw, name in THOUSANDS)
            if typed is None:
                error = "Không đọc được số này."
            elif not -high <= typed <= high:
                error = f"Số phải nhỏ hơn {gon(high)}."
            else:
                value = typed
        self.values[name] = tho(value) if value is not None else ""
        self.fields[name] = {"name": name, "model": model, "label": label, "value": self.values[name], "low": "",
                             "high": tho(high), "integer": False, "sourced": False, "goc": "", "own": False,
                             "error": error, "note": None}
        return value


def _cip_section(form, facts, today):
    spots = [(key, label, facts[name]) for key, name, label in SPOT_SOURCES if name in facts]
    choice = form.choice("s_nguon", [(key, f"{label} ({so(fact['value'], 0)})") for key, label, fact in spots],
                         spots[0][0] if spots else "")
    spot_fact = next((fact for key, _, fact in spots if key == choice), None)
    spot = form.number("cip", "s", "Tỷ giá giao ngay S (đồng/USD)", spot_fact["value"] if spot_fact else FALLBACK["s"],
                       _note(spot_fact, today) or _fallback("Số để thử: trang chưa lưu được tỷ giá nào."), sourced=True)
    months = int(form.choice("ky_han", [(str(item), f"{item} tháng") for item in TENORS], "3"))
    maturity = ngay_dao_han(today, months)
    days = (maturity - today).days

    # Lãi suất đồng: liên ngân hàng cùng kỳ hạn nếu có; không thì số gần nhất, ghi rõ là tạm dùng.
    vnd_fact, prefix = None, ""
    if months == 1 and "lnh_1m" in facts:
        vnd_fact = facts["lnh_1m"]
    elif months == 12 and "huy_dong_12t" in facts:
        vnd_fact, prefix = facts["huy_dong_12t"], "chưa có liên ngân hàng 12 tháng, tạm dùng "
    elif "lnh_1m" in facts:
        vnd_fact, prefix = facts["lnh_1m"], f"chưa có liên ngân hàng {months} tháng, tạm dùng "
    i_vnd = form.number("cip", "i_vnd", f"Lãi suất đồng i_VND {months} tháng (%/năm, ACT/365)",
                        vnd_fact["value"] if vnd_fact else FALLBACK["i_vnd"],
                        _note(vnd_fact, today, prefix) or _fallback(
                            "Số để thử: trang chưa có lãi suất liên ngân hàng kỳ hạn này, bạn sửa cho đúng."),
                        sourced=True)

    tbill = facts.get(f"tbill_{months}")
    usd_options = []
    for key, name, label in USD_SOURCES:
        fact = tbill if key == "tin-phieu" else facts.get(name)
        if fact:
            usd_options.append((key, f"{label} {months} tháng ({lai(fact['value'])})" if key == "tin-phieu"
                                else f"{label}, lãi qua đêm ({lai(fact['value'])})"))
    usd_choice = form.choice("usd_nguon", usd_options, usd_options[0][0] if usd_options else "")
    if usd_choice == "tin-phieu":
        usd_default = round(tbill["value"] * TBILL_TO_MONEY_MARKET, 4)
        usd_note = _note(tbill, today, suffix=f" ({lai(tbill['value'])}, đã nhân 360/365 để đổi sang ACT/360)")
    elif usd_choice in ("sofr", "effr"):
        usd_default = facts[usd_choice]["value"]
        usd_note = _note(facts[usd_choice], today,
                         suffix=", là lãi qua đêm nên chỉ gần đúng cho kỳ hạn dài" if months > 1 else "")
    else:
        usd_default, usd_note = FALLBACK["i_usd"], _fallback("Số để thử: trang chưa lưu được lãi suất USD nào.")
    i_usd = form.number("cip", "i_usd", "Lãi suất USD i_USD (%/năm, ACT/360)", usd_default, usd_note, sourced=True)

    kind = form.choice("f_kieu", FORWARD_KINDS, "ty-gia")
    typed = form.optional("cip", "f", "Giá kỳ hạn bạn thấy (không bắt buộc)")
    result = cip(spot, i_vnd, i_usd, days)
    places = chu_so_le(spot)
    steps = [
        f"Kỳ hạn {months} tháng tính từ hôm nay ({ngay(today)}) tới {ngay(maturity)} là {days} ngày.",
        f"Gửi 1 USD với lãi {lai(i_usd)}/năm tính ACT/360 thì cuối kỳ có "
        f"1 + {lai(i_usd)} × {days}/360 = {so(result['usd_growth'], 6)} USD.",
        f"Đổi 1 USD lấy {so(spot, places)} đồng rồi gửi với lãi {lai(i_vnd)}/năm tính ACT/365 thì cuối kỳ có "
        f"{so(spot, places)} × (1 + {lai(i_vnd)} × {days}/365) = {so(result['vnd_end'], places + 2)} đồng.",
        "Hai cách đều không rủi ro nên phải cho cùng kết quả, vì vậy tỷ giá kỳ hạn hợp lý là "
        f"F = {so(result['vnd_end'], places + 2)} / {so(result['usd_growth'], 6)} = {so(result['forward'], places + 2)} đồng/USD.",
        f"Điểm kỳ hạn F − S = {co_dau(result['points'], places + 2)} đồng, tức mua USD kỳ hạn "
        + (f"đắt hơn giao ngay {phan_tram(result['premium'])}/năm" if result["points"] >= 0
           else f"rẻ hơn giao ngay {phan_tram(-result['premium'])}/năm")
        + f", gần bằng chênh lệch lãi suất hai đồng tiền ({co_dau(result['differential'])} điểm %).",
    ]
    view = {"spot": so(spot, places), "forward": so(result["forward"], places), "points": co_dau(result["points"], places),
            "premium": co_dau(result["premium"], 2, "%"), "days": days, "months": months, "maturity": ngay(maturity),
            "steps": steps, "compare": None, "i_vnd": lai(i_vnd), "i_usd": lai(i_usd),
            "say": f"Tỷ giá kỳ hạn hợp lý {so(result['forward'], places)} đồng/USD, "
                   f"điểm kỳ hạn {co_dau(result['points'], places)} đồng."}

    if typed is not None:
        market_forward = spot + typed if kind == "diem" else typed
        if market_forward <= 0:
            form.fields["f"]["error"] = "Tỷ giá kỳ hạn sau khi cộng điểm phải lớn hơn 0."
        else:
            gap = so_voi_thi_truong(spot, result["forward"], market_forward, i_usd, days)
            above = gap["gap"] > 0
            near = abs(gap["gap_annual"]) < NEAR_PARITY
            lines = [
                f"Tỷ giá kỳ hạn {gon(market_forward, places + 2)} {'cao' if above else 'thấp'} hơn mức hợp lý "
                f"{so(abs(gap['gap']), places + 2)} đồng, tính ra {phan_tram(abs(gap['gap_annual']), 3)}/năm.",
                f"Giữ nguyên lãi USD thì tỷ giá này ngầm định lãi suất đồng {lai(gap['implied_vnd'])}/năm, "
                f"so với {lai(i_vnd)} đang dùng ở trên.",
            ]
            if near:
                lines.append(f"Chênh dưới {so(NEAR_PARITY)}%/năm, coi như khớp ngang giá: phí giao dịch là đủ nuốt hết.")
            elif above:
                lines.append("Trên giấy, vay đồng, mua USD giao ngay, gửi USD rồi bán USD kỳ hạn ở giá này thì cuối kỳ dư "
                             f"khoảng {so(gap['profit_per_usd'], 1)} triệu đồng cho mỗi 1 triệu USD, chưa trừ phí.")
            else:
                lines.append("Trên giấy, vay USD, bán lấy đồng, gửi đồng rồi mua lại USD kỳ hạn ở giá này thì cuối kỳ dư "
                             f"khoảng {so(gap['profit_per_usd'], 1)} triệu đồng cho mỗi 1 triệu USD, chưa trừ phí.")
            view["compare"] = {"forward": so(market_forward, places), "gap": co_dau(gap["gap"], places + 2),
                               "gap_annual": co_dau(gap["gap_annual"], 3, "%"), "implied": lai(gap["implied_vnd"]),
                               "state": "khop" if near else "cao" if above else "thap", "lines": lines}
            view["say"] += f" Giá bạn nhập lệch {co_dau(gap['gap'], places + 2)} đồng."
    return view, {"spot": spot, "i_vnd": i_vnd, "i_usd": i_usd, "days": days}


def _fisher_section(form, facts, today, history):
    options = [(key, f"{label} ({lai(facts[name]['value'])})", facts[name])
               for key, name, label in NOMINAL_SOURCES if name in facts]
    choice = form.choice("dn_nguon", [(key, label) for key, label, _ in options], options[0][0] if options else "")
    fact = next((fact for key, _, fact in options if key == choice), None)
    nominal = form.number("fisher", "dn", "Lãi suất danh nghĩa i (%/năm)", fact["value"] if fact else FALLBACK["dn"],
                          _note(fact, today) or _fallback("Số để thử: trang chưa lưu lãi suất trong nước nào."),
                          sourced=True)
    cpi_fact = facts.get("cpi")
    inflation = form.number("fisher", "cpi", "Lạm phát π, CPI so với cùng kỳ (%)",
                            cpi_fact["value"] if cpi_fact else FALLBACK["cpi"],
                            _note(cpi_fact, today) or _fallback("Số để thử: trang chưa lưu CPI."), sourced=True)
    result = fisher(nominal, inflation)
    grow, prices = 1 + nominal / 100, 1 + inflation / 100
    steps = [
        f"Gửi 1 đồng trong một năm với lãi {lai(nominal)} thì cuối năm có {so(grow, 4)} đồng.",
        f"Giá cả tăng {lai(inflation)} nên giỏ hàng giá 1 đồng hôm nay thì cuối năm giá {so(prices, 4)} đồng.",
        f"Số tiền cuối năm mua được {so(grow, 4)} / {so(prices, 4)} = {so(grow / prices, 4)} giỏ hàng, tức lãi suất thực "
        f"{phan_tram(result['exact'])}/năm.",
        f"Cách tính nhanh i − π = {phan_tram(result['approx'])} lệch {so(abs(result['gap']))} điểm % vì bỏ qua phần lãi "
        "trên phần trượt giá; lạm phát càng cao thì càng lệch.",
    ]
    chart, key, points = None, *history
    if points:
        label, phrase = POLICY_NAMES[key]
        chart = bieu_do.figure({
            "kind": "duong", "title": f"Lãi suất thực theo thời gian: {phrase} so với CPI", "unit": "%",
            "source": "số nhập tay ở Bảng vĩ mô, lãi suất thực tự tính theo Fisher", "x_name": "Ngày",
            "series": [label, "CPI so với cùng kỳ", "Lãi suất thực"],
            "rows": [(day.strftime("%d/%m/%y"), [rate, cpi_value, real]) for day, rate, cpi_value, real in points],
            "places": [2, 2, 2]}, "mh-fisher")
    return {"exact": co_dau(result["exact"], 2, "%"), "approx": co_dau(result["approx"], 2, "%"),
            "gap": so(abs(result["gap"])), "steps": steps, "chart": chart, "negative": result["exact"] < 0,
            "history_min": HISTORY_MIN,
            "say": f"Lãi suất thực {co_dau(result['exact'], 2, '%')} một năm."}


def _bond_section(form, facts, today):
    ust = facts.get("ust_10")
    face = form.number("trai_phieu", "mg", "Mệnh giá", BOND_DEFAULTS["mg"])
    coupon = form.number("trai_phieu", "cp", "Lãi coupon (%/năm)", BOND_DEFAULTS["cp"])
    freq = int(form.choice("tan_suat", [(str(key), label) for key, label in FREQUENCIES.items()],
                           str(BOND_DEFAULTS["tan_suat"])))
    years = form.number("trai_phieu", "nam", "Số năm tới đáo hạn", BOND_DEFAULTS["nam"])
    yld = form.number("trai_phieu", "ls", "Lợi suất đáo hạn y (%/năm)", ust["value"] if ust else FALLBACK["ls"],
                      _note(ust, today, "theo ") or _fallback("Số để thử: trang chưa lưu lợi suất trái phiếu nào."),
                      sourced=True)
    result = trai_phieu(face, coupon, freq, years, yld)
    places = 3 if face < 1000 else 2 if face < 100000 else 0
    rate = 1 + yld / 100 / freq
    steps = [
        f"Mỗi kỳ trái phiếu trả {gon(face, places)} × {lai(coupon)} / {freq} = {so(result['payment'], places)}, "
        f"còn {result['payments']} kỳ, kỳ cuối trả thêm mệnh giá.",
        f"Mỗi khoản được chiết khấu về hôm nay theo lợi suất một kỳ {lai(yld)} / {freq} = {lai(yld / freq)}; "
        f"cộng lại được giá {so(result['dirty'], places)}.",
    ]
    if result["accrued"] > 0:
        steps.append(f"Kỳ đang chạy đã qua {phan_tram((1 - result['left']) * 100, 1)} nên người bán được hưởng phần lãi dồn "
                     f"{so(result['accrued'], places)}; giá yết (giá sạch) là {so(result['dirty'], places)} − "
                     f"{so(result['accrued'], places)} = {so(result['clean'], places)}.")
    steps += [
        "Duration Macaulay là thời gian trung bình để nhận lại tiền, mỗi khoản tính theo giá trị hôm nay của nó: "
        f"{so(result['macaulay'], 4)} năm.",
        f"Chia cho 1 + y/{freq} = {so(rate, 6)} được duration sửa đổi {so(result['modified'], 4)}: lợi suất lên 1 điểm % "
        f"thì giá giảm chừng {so(result['modified'])}%.",
        f"Độ lồi {so(result['convexity'])} cho biết đường giá cong lên nên ước bằng duration luôn hơi bi quan; "
        "cộng thêm phần độ lồi thì sát hơn.",
    ]
    shocks = [{
        "label": f"{'Lên' if shock['move'] > 0 else 'Xuống'} 1 điểm %, còn {lai(shock['yield'])}",
        "price": so(shock["price"], places), "exact": co_dau(shock["exact_pct"], 3, "%"),
        "duration": co_dau(shock["duration_pct"], 3, "%"), "convexity": co_dau(shock["convexity_pct"], 3, "%"),
        "error": co_dau(shock["error_pct"], 3),
    } for shock in result["shocks"]]
    curve = duong_gia(face, coupon, freq, years, yld)
    label_places = 2 if any(round(level, 2) != round(level, 1) for level, _, _ in curve) else 1
    chart = bieu_do.figure({
        "kind": "duong", "title": "Giá trái phiếu theo lợi suất", "unit": "",
        "source": f"tự tính, điểm giữa là lợi suất {lai(yld)} đang chọn", "x_name": "Lợi suất",
        "series": ["Giá tính lại", "Ước theo duration"],
        "rows": [(phan_tram(level, label_places), [price, estimate]) for level, price, estimate in curve],
        "places": [min(places, 2)] * 2}, "mh-tp")
    return {"dirty": so(result["dirty"], places), "clean": so(result["clean"], places), "accrued": so(result["accrued"], places),
            "has_accrued": result["accrued"] > 0, "percent": phan_tram(result["clean"] / face * 100, 3),
            "macaulay": so(result["macaulay"], 4), "modified": so(result["modified"], 4),
            "convexity": so(result["convexity"]), "dv01": so(result["dv01"], places + 2),
            "steps": steps, "shocks": shocks, "chart": chart,
            "say": f"Giá {so(result['dirty'], places)}, duration sửa đổi {so(result['modified'], 2)}."}


def _uip_section(form, cip_inputs):
    years = form.number("uip", "uip_nam", "Nhìn xa bao nhiêu năm", UIP_DEFAULT_YEARS, integer=True)
    spot, i_vnd, i_usd = cip_inputs["spot"], cip_inputs["i_vnd"], cip_inputs["i_usd"]
    result = uip(spot, i_vnd, i_usd, years)
    places = chu_so_le(spot)
    falls = result["exact"] >= 0
    word = "mất giá" if falls else "lên giá"
    steps = [
        f"Giữ tiền đồng được lãi {lai(i_vnd)}, giữ USD được {lai(i_usd)}; UIP nói hai cách chỉ ngang nhau khi đồng được "
        f"kỳ vọng {word} đúng bằng phần chênh lãi suất.",
        f"Mỗi năm tỷ giá kỳ vọng nhân thêm (1 + {lai(i_vnd)}) / (1 + {lai(i_usd)}) = {so(result['ratio'], 6)}, tức đồng "
        f"{word} {phan_tram(abs(result['exact']))}/năm (tính nhanh i_VND − i_USD = {co_dau(result['approx'])} điểm %).",
        f"Sau {years} năm, tỷ giá kỳ vọng là {so(spot, places)} × {so(result['ratio'], 6)}^{years} = "
        f"{so(result['end'], places)} đồng/USD.",
    ]
    return {"exact": phan_tram(abs(result["exact"])), "approx": co_dau(result["approx"], 2, " điểm %"), "word": word,
            "end": so(result["end"], places), "years": years, "steps": steps, "spot": so(spot, places),
            "i_vnd": lai(i_vnd), "i_usd": lai(i_usd),
            "path": [{"year": year, "rate": so(value, places), "change": co_dau((value / spot - 1) * 100, 2, "%")}
                     for year, value in result["path"]],
            "say": f"Theo UIP, tỷ giá kỳ vọng sau {years} năm là {so(result['end'], places)} đồng/USD."}


def thuat_ngu(entries):
    """{mô hình: {"title": mục khớp tên mô hình hay None, "related": [mục]}} theo các thuật ngữ đang có ở /thuat-ngu.
    Mỗi mục: term, anchor, short."""
    found = {model: {"title": None, "related": []} for model in GLOSSARY_NAMES}
    if not entries:
        return found
    matcher = phan_tich_them.Matcher(entries)
    for model, (titles, related) in GLOSSARY_NAMES.items():
        seen = set()
        for group, names in (("title", titles), ("related", related)):
            for name in names:
                entry = matcher.entry(name)
                if not entry or entry["anchor"] in seen:
                    continue
                seen.add(entry["anchor"])
                item = {"term": entry["term"], "anchor": entry["anchor"], "short": entry["short"]}
                if group == "title":
                    if found[model]["title"] is None:
                        found[model]["title"] = item
                else:
                    found[model]["related"].append(item)
    return found


MODEL_OF = {"s_nguon": "cip", "ky_han": "cip", "usd_nguon": "cip", "f_kieu": "cip", "dn_nguon": "fisher",
            "tan_suat": "trai_phieu"}


def trang(args, facts, today, history=(), glossary=()):
    """Mọi thứ trang /mo-hinh cần. args: tham số GET (dict hay MultiDict); facts: du_kien(); history: các dòng
    lịch sử nhập tay (khoá, ngày ISO, chữ); glossary: các mục thuật ngữ tiếng Việt (phan_tich.glossary()["vi"])."""
    form = _Form(args if args is not None else {})
    cip_view, cip_inputs = _cip_section(form, facts, today)
    fisher_view = _fisher_section(form, facts, today, lich_su_lai_thuc(list(history)))
    bond_view = _bond_section(form, facts, today)
    uip_view = _uip_section(form, cip_inputs)
    owner = {name: field["model"] for name, field in form.fields.items()}
    owner.update(MODEL_OF)
    params = [{"name": name, "value": value, "model": owner[name[:-4] if name.endswith("_goc") else name],
               "hidden": name.endswith("_goc")} for name, value in form.values.items()]
    return {
        "fields": form.fields, "values": form.values, "options": form.options, "params": params,
        "cip": cip_view, "fisher": fisher_view, "trai_phieu": bond_view, "uip": uip_view,
        "glossary": thuat_ngu(list(glossary)), "today": ngay(today),
    }
