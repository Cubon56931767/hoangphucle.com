"""Tiền điện của Mac Mini (dien-nang): máy ăn bao nhiêu điện, tốn bao nhiêu tiền, thải bao nhiêu CO2.

Không có đồng hồ đo điện riêng, cũng không dùng được powermetrics (cần sudo), nên mọi con số ở đây là ƯỚC TÍNH:

    công suất (W) = LUON_BAT_W + IDLE_W + (MAX_W - IDLE_W) × độ bận / 100
                  = 1 + 4 + 61 × độ bận / 100        (5 W lúc rảnh, 66 W lúc chạy hết sức)

- IDLE_W, MAX_W: số Apple công bố cho Mac mini (2024) M4, 16 GB, 256 GB: 4 W lúc nghỉ (chỉ mở Finder, chế độ điện
  mặc định), 65 W lúc tối đa. Đo ở ổ cắm, đã gồm hao hụt của bộ nguồn. Nguồn: support.apple.com/en-us/103253
  "Mac mini power consumption and thermal output" (xem ngày 16/11/2026).
- LUON_BAT_W = 1 W: phần luôn bật mà lúc Apple đo có thể chưa có: cổng mạng cắm dây, máy chủ không bao giờ ngủ.
- Độ bận: cùng cách trang tính "Đang bận" ở /may-chu (tải trung bình chia số nhân, tối đa 100%), nhưng lấy tải trung
  bình 5 phút, vì mỗi lần ghi đứng cho 5 phút. Tải trung bình của macOS thường cao hơn phần trăm CPU thật sự làm việc,
  và 65 W của Apple là lúc cả CPU lẫn GPU chạy hết, nên số ước tính nghiêng về phía cao.

Tích phân theo thời gian: heartbeat_loop gọi record() 5 phút một lần, ghi độ bận vào bảng dien_nang_mau, mỗi ô 5 phút
một dòng (đánh số ô giống bảng heartbeats). Mỗi dòng là 5 phút máy chạy ở công suất đó. Ô không có dòng (mất điện,
tắt máy, trang không chạy) thì không tính gì: không coi là bận, cũng không đoán. Giữ GIU_NGAY ngày, đủ vẽ 12 tháng.
Không ghi bù quá khứ. Vì công suất là hàm bậc nhất của độ bận, tổng điện của một khoảng chỉ cần số dòng và tổng độ bận
(energy_wh), nên SQLite cộng giúp, không phải đọc từng dòng.

Tiền điện: biểu giá bán lẻ điện sinh hoạt đang áp dụng (BIEU_GIA, chọn theo ngày) cộng thuế GTGT đang áp dụng (THUE).
Mac Mini cắm chung đồng hồ với cả nhà, nên mỗi kWh nó dùng thêm rơi vào bậc cao nhất mà nhà đã chạm tới trong tháng.
Bậc đó đặt bằng DIEN_BAC trong .env (1 là bậc rẻ nhất). Mặc định bậc 3 (201 tới 400 kWh một tháng), mức thường gặp
của một hộ ở thành phố có máy lạnh. Trang ghi thêm khoảng từ bậc rẻ nhất tới bậc đắt nhất. Mọi con số, kể cả tháng cũ,
đều tính theo giá đang áp dụng hôm nay, để các tháng so được với nhau.

CO2: hệ số phát thải của lưới điện Việt Nam (CO2_KG_MOI_KWH).

Chạy `.venv/bin/python dien_nang.py` để in số ước tính hiện tại (chỉ đọc cơ sở dữ liệu, không ghi gì).
"""
import math
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gio import TIMEZONE
from market import vn_number

BASE_DIR = Path(__file__).resolve().parent
VN_OFFSET = 7 * 3600
SLOT_SECONDS = 300  # Bằng HEARTBEAT_SECONDS của app.py: mỗi ô 5 phút.
SLOT_HOURS = SLOT_SECONDS / 3600
GIU_NGAY = 400  # Bằng VIEWS_KEEP_DAYS: đủ cho 12 tháng và tháng đang chạy.

IDLE_W = 4.0
MAX_W = 65.0
LUON_BAT_W = 1.0
NGUON_APPLE = "support.apple.com/en-us/103253 (Mac mini power consumption and thermal output)"

# Hệ số phát thải lưới điện Việt Nam năm 2024: 0,6187 tCO2/MWh, tức 0,6187 kg CO2 mỗi kWh.
# Bộ Nông nghiệp và Môi trường công bố ở Công văn 11232/BNNMT-BĐKH ngày 30/9/2026 (năm 2023 là 0,6592).
CO2_KG_MOI_KWH = 0.6187
NGUON_CO2 = "Công văn 11232/BNNMT-BĐKH ngày 30/9/2026 của Bộ Nông nghiệp và Môi trường"

# Biểu giá bán lẻ điện sinh hoạt, giá chưa có thuế GTGT (đồng/kWh). Mỗi bậc: (tới bao nhiêu kWh trong tháng, giá),
# bậc cuối không có trần. Có biểu giá mới thì thêm một mục ở cuối, trang tự đổi theo ngày "tu".
BIEU_GIA = (
    {
        "tu": date(2025, 5, 10),
        "van_ban": "Quyết định 1279/QĐ-BCT ngày 9/5/2025 của Bộ Công Thương",
        "bac": ((50, 1984), (100, 2050), (200, 2380), (300, 2998), (400, 3350), (None, 3460)),
    },
    {
        # Biểu 5 bậc theo Quyết định 14/2025/QĐ-TTg; giá bình quân giảm 2% (Quyết định 1305/QĐ-EVN ngày 30/10/2026).
        "tu": date(2026, 11, 1),
        "van_ban": "Quyết định 2892/QĐ-BCT ngày 31/10/2026 của Bộ Công Thương",
        "bac": ((100, 1901), (200, 2289), (400, 2894), (700, 3456), (None, 3844)),
    },
)
BAC_MAC_DINH = 3

# Thuế GTGT của điện là 10% (Luật Thuế GTGT số 48/2024/QH15). Đang giảm còn 8% theo Nghị quyết 204/2025/QH15 và
# Nghị định 174/2025/NĐ-CP, từ 1/7/2025 tới hết 31/12/2026. Qua mốc đó trang tự về 10%; có gia hạn thì sửa ở đây.
THUE = ((date(2025, 7, 1), date(2026, 12, 31), 8, "Nghị quyết 204/2025/QH15, áp dụng tới hết 31/12/2026"),)
THUE_THUONG = (10, "Luật Thuế GTGT số 48/2024/QH15")

SCHEMA = """
CREATE TABLE IF NOT EXISTS dien_nang_mau (
    slot INTEGER PRIMARY KEY,
    busy INTEGER NOT NULL
);
"""

DU_KIEN_NGAY = 7  # Dự kiến cả tháng: kéo mức dùng trung bình của ngần này ngày gần nhất cho tới cuối tháng.
XEM_NGAY = 30  # "Mỗi 1.000 lượt xem": điện và lượt xem của ngần này ngày gần nhất.
SO_THANG = 12
# Biểu đồ 12 tháng (SVG, toạ độ theo viewBox).
CHART_W, CHART_H = 360, 150
CHART_TOP, CHART_BASE = 20, 124
COT_W = 18


# --- Công suất và điện năng ---


def _clamp(busy):
    return min(max(float(busy), 0.0), 100.0)


def watts(busy):
    """Công suất ước tính (W) khi máy bận chừng đó phần trăm."""
    return LUON_BAT_W + IDLE_W + (MAX_W - IDLE_W) * _clamp(busy) / 100


def energy_wh(count, busy_sum):
    """Điện năng (Wh) của count ô 5 phút có tổng độ bận busy_sum. Bằng cộng watts() từng ô nhân 5 phút."""
    return (count * (LUON_BAT_W + IDLE_W) + (MAX_W - IDLE_W) * busy_sum / 100) * SLOT_HOURS


def busy_now():
    """Độ bận lúc này theo cách của trang (server_status.snapshot), nhưng với tải trung bình 5 phút."""
    cores = os.cpu_count() or 1
    return int(min(max(round(os.getloadavg()[1] / cores * 100), 0), 100))


def record(db_path, now=None, busy=None):
    """Ghi độ bận của ô 5 phút đang chạy. Ghi hai lần vào cùng ô thì giữ lần đầu. Xoá dòng cũ hơn GIU_NGAY ngày."""
    now = time.time() if now is None else now
    slot = int(now // SLOT_SECONDS)
    busy = busy_now() if busy is None else int(round(_clamp(busy)))
    db = sqlite3.connect(db_path, timeout=5)
    try:
        with db:
            db.execute("INSERT OR IGNORE INTO dien_nang_mau (slot, busy) VALUES (?, ?)", (slot, busy))
            db.execute("DELETE FROM dien_nang_mau WHERE slot < ?", (slot - GIU_NGAY * 86400 // SLOT_SECONDS,))
    finally:
        db.close()


def _slot_at(moment):
    """Ô đầu tiên bắt đầu từ giây moment trở đi."""
    return -(-int(math.ceil(moment)) // SLOT_SECONDS)


def totals(db, start, end):
    """(số ô, tổng độ bận) của các ô bắt đầu trong [start, end), tính bằng giây UTC."""
    row = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(MIN(MAX(busy, 0), 100)), 0) FROM dien_nang_mau WHERE slot >= ? AND slot < ?",
        (_slot_at(start), _slot_at(end)),
    ).fetchone()
    return row[0], row[1]


def wh_between(db, start, end):
    return energy_wh(*totals(db, start, end))


def by_day(db, start, end):
    """{ngày (giờ Việt Nam): (số ô, tổng độ bận)} của các ô trong [start, end)."""
    rows = db.execute(
        "SELECT (slot * ? + ?) / 86400 AS d, COUNT(*), SUM(MIN(MAX(busy, 0), 100)) FROM dien_nang_mau "
        "WHERE slot >= ? AND slot < ? GROUP BY d",
        (SLOT_SECONDS, VN_OFFSET, _slot_at(start), _slot_at(end)),
    ).fetchall()
    return {date(1970, 1, 1) + timedelta(days=d): (count, total) for d, count, total in rows}


def first_moment(db):
    """Giây (UTC) bắt đầu ô đầu tiên còn giữ, hoặc None khi chưa ghi gì."""
    first = db.execute("SELECT MIN(slot) FROM dien_nang_mau").fetchone()[0]
    return None if first is None else first * SLOT_SECONDS


def day_start(day):
    """Giây (UTC) của 0 giờ ngày đó theo giờ Việt Nam."""
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()) - VN_OFFSET


def month_start(year, month):
    return day_start(date(year, month, 1))


def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def previous_month(year, month):
    return (year - 1, 12) if month == 1 else (year, month - 1)


# --- Giá điện ---


def tariff_on(day):
    """Biểu giá đang áp dụng ngày đó (mục cuối có "tu" không sau ngày đó)."""
    found = BIEU_GIA[0]
    for item in BIEU_GIA:
        if item["tu"] <= day:
            found = item
    return found


def vat_on(day):
    """(thuế suất %, căn cứ) đang áp dụng ngày đó."""
    for start, end, rate, basis in THUE:
        if start <= day <= end:
            return rate, basis
    return THUE_THUONG


def tier_label(tiers, index):
    """"201 tới 400 kWh" cho bậc thứ index (đếm từ 1)."""
    low = tiers[index - 2][0] + 1 if index > 1 else 0
    high = tiers[index - 1][0]
    if high is None:
        return f"từ {vn_number(low, 0)} kWh"
    return f"tới {vn_number(high, 0)} kWh" if low == 0 else f"{vn_number(low, 0)} tới {vn_number(high, 0)} kWh"


def chosen_tier(tiers, env=None):
    """Bậc tính tiền (đếm từ 1) theo DIEN_BAC. Trống hay sai thì lấy BAC_MAC_DINH. Lớn hơn số bậc thì lấy bậc cuối."""
    raw = str((os.environ if env is None else env).get("DIEN_BAC", "")).strip()
    tier = int(raw) if raw.isdigit() and int(raw) >= 1 else BAC_MAC_DINH
    return min(tier, len(tiers))


def price(day, env=None):
    """Mọi thứ về giá của ngày đó: bậc chọn, giá trước và sau thuế (đồng/kWh), bậc rẻ nhất, bậc đắt nhất."""
    tariff = tariff_on(day)
    tiers = tariff["bac"]
    tier = chosen_tier(tiers, env)
    vat, vat_basis = vat_on(day)
    factor = 1 + vat / 100
    prices = [cost for _, cost in tiers]
    return {
        "tier": tier, "tiers": len(tiers), "tier_label": tier_label(tiers, tier),
        "before_vat": prices[tier - 1], "vat": vat, "vat_basis": vat_basis,
        "per_kwh": prices[tier - 1] * factor, "low": min(prices) * factor, "high": max(prices) * factor,
        "decision": tariff["van_ban"], "since": tariff["tu"],
    }


def cost(kwh, per_kwh):
    """Tiền (đồng) của kwh với giá per_kwh đồng/kWh."""
    return kwh * per_kwh


# --- Viết số kiểu Việt Nam ---


def kwh_text(kwh):
    """"0,12 kWh", "12,3 kWh", "1.234 kWh". Rất nhỏ thì "chưa tới 0,01 kWh"."""
    if kwh <= 0:
        return "0 kWh"
    if kwh < 0.005:
        return "chưa tới 0,01 kWh"
    decimals = 2 if kwh < 10 else 1 if kwh < 100 else 0
    return f"{vn_number(kwh, decimals)} kWh"


def round_money(dong):
    """Làm tròn còn hai chữ số đầu (15.634 thành 16.000, 384 thành 380). Dưới 100 đồng thì làm tròn tới đồng."""
    if dong < 1:
        return 0
    step = 10 ** max(len(str(int(dong))) - 2, 0)
    return int(math.floor(dong / step + 0.5)) * step


def money_text(dong):
    """"16.000 đồng". Dưới một đồng thì "chưa tới 1 đồng"."""
    value = round_money(dong)
    return f"{vn_number(value, 0)} đồng" if value else "chưa tới 1 đồng"


def about(text):
    """Thêm "khoảng" trước số, trừ khi số đã là "chưa tới ..."."""
    return text if text.startswith("chưa tới") else f"khoảng {text}"


def co2_text(kg):
    """"740 g", "3,1 kg", "42 kg"."""
    if kg < 1:
        return f"{vn_number(max(round(kg * 1000), 0), 0)} g"
    return f"{vn_number(kg, 1 if kg < 10 else 0)} kg"


def unit_price_text(dong):
    return f"{vn_number(round(dong), 0)} đồng/kWh"


def short_kwh(kwh):
    """Số ngắn trên đầu cột biểu đồ: "4,9", "12", "0,3"."""
    return vn_number(kwh, 1 if kwh < 10 else 0)


# --- Thẻ "Tiền điện" ở /may-chu ---


def _amount(kwh, per_kwh):
    return {"kwh": kwh_text(kwh), "cost": about(money_text(cost(kwh, per_kwh))), "raw_kwh": kwh}


def _views(db, since, today):
    """Lượt xem trang (bảng page_views của app.py) từ ngày since tới hôm nay."""
    try:
        return db.execute("SELECT COALESCE(SUM(views), 0) FROM page_views WHERE day >= ? AND day <= ?",
                          (since.isoformat(), today.isoformat())).fetchone()[0]
    except sqlite3.OperationalError:  # CLI chạy trên cơ sở dữ liệu cũ chưa có bảng page_views.
        return 0


def chart(months, projected_kwh):
    """Cột cho 12 tháng. months: [(năm, tháng, kWh hoặc None nếu chưa ghi, có phải tháng này)]."""
    values = [kwh for _, _, kwh, _ in months if kwh] + ([projected_kwh] if projected_kwh else [])
    top = max(values) if values else 0
    step = CHART_W / len(months)
    span = CHART_BASE - CHART_TOP

    def height(kwh):
        return max(kwh / top * span, 1.5) if top and kwh else 0

    bars = []
    for index, (year, month, kwh, current) in enumerate(months):
        x = index * step + (step - COT_W) / 2
        bar = {
            "x": f"{x:.1f}", "w": COT_W, "mid": f"{x + COT_W / 2:.1f}", "label": f"T{month}",
            "current": current, "empty": kwh is None, "base": CHART_BASE,
            "title": f"Tháng {month}/{year}: " + ("chưa ghi" if kwh is None else kwh_text(kwh)
                                                  + (" (tới hôm nay)" if current else "")),
        }
        if kwh is not None:
            bar_h = height(kwh)
            bar.update(y=f"{CHART_BASE - bar_h:.1f}", h=f"{bar_h:.1f}", value=short_kwh(kwh),
                       value_y=f"{CHART_BASE - bar_h - 5:.1f}")
        if current and projected_kwh:
            ghost_h = height(projected_kwh)
            bar.update(ghost_y=f"{CHART_BASE - ghost_h:.1f}", ghost_h=f"{ghost_h:.1f}",
                       value_y=f"{CHART_BASE - max(ghost_h, height(kwh or 0)) - 5:.1f}")
        bars.append(bar)
    return {"width": CHART_W, "height": CHART_H, "base": CHART_BASE, "label_y": CHART_BASE + 16, "bars": bars,
            "summary": "; ".join(bar["title"] for bar in bars) + "."}


def card(db, now=None, env=None):
    """Mọi thứ thẻ "Tiền điện" cần. None khi chưa ghi được ô nào."""
    now = time.time() if now is None else now
    first = first_moment(db)
    if first is None:
        return None
    today = datetime.fromtimestamp(now, TIMEZONE).date()
    rate = price(today, env)
    per_kwh = rate["per_kwh"]

    # 12 tháng, tính theo ngày giờ Việt Nam.
    year, month = today.year, today.month
    months = [(year, month)]
    for _ in range(SO_THANG - 1):
        months.insert(0, previous_month(*months[0]))
    days = by_day(db, month_start(*months[0]), now)
    kwh_by_month = {}
    for day, (count, total) in days.items():
        key = (day.year, day.month)
        kwh_by_month[key] = kwh_by_month.get(key, 0) + energy_wh(count, total) / 1000
    today_kwh = energy_wh(*days.get(today, (0, 0))) / 1000
    month_kwh = kwh_by_month.get((year, month), 0)

    # Dự kiến cả tháng: mức dùng trung bình DU_KIEN_NGAY ngày gần nhất (kể từ lúc bắt đầu ghi), kéo cho phần còn lại
    # của tháng, và cho phần đầu tháng trước khi bắt đầu ghi (nếu mới bắt đầu ghi trong tháng này).
    start = month_start(year, month)
    end = month_start(*next_month(year, month))
    window_from = max(now - DU_KIEN_NGAY * 86400, first)
    window = now - window_from
    projected_kwh = None
    if window >= SLOT_SECONDS:
        per_second = wh_between(db, window_from, now) / window
        projected_kwh = (month_kwh * 1000 + per_second * (max(end - now, 0) + max(first - start, 0))) / 1000

    # Công suất trung bình lúc máy chạy, 24 giờ qua.
    count, total = totals(db, now - 86400, now)
    avg_watts = energy_wh(count, total) / (count * SLOT_HOURS) if count else None

    # Điện và lượt xem cùng một khoảng: XEM_NGAY ngày gần nhất (tính cả hôm nay), hoặc từ ngày bắt đầu ghi nếu chưa đủ.
    recent_from = max(day_start(today - timedelta(days=XEM_NGAY - 1)), first)
    recent_day = datetime.fromtimestamp(recent_from, TIMEZONE).date()
    views = _views(db, recent_day, today)
    recent_kwh = wh_between(db, recent_from, now) / 1000
    per_views = about(money_text(cost(recent_kwh, per_kwh) / views * 1000)) if views and recent_kwh else None

    # Tháng hết trước khi bắt đầu ghi là "chưa ghi". Tháng sau đó mà không có ô nào (máy tắt cả tháng) là 0 kWh.
    bars = [(y, m, kwh_by_month.get((y, m), 0) if month_start(*next_month(y, m)) > first else None,
             (y, m) == (year, month)) for y, m in months]
    projected = None
    if projected_kwh is not None:
        projected = {**_amount(projected_kwh, per_kwh),
                     "low": money_text(cost(projected_kwh, rate["low"])),
                     "high": money_text(cost(projected_kwh, rate["high"])),
                     "co2": co2_text(projected_kwh * CO2_KG_MOI_KWH)}
    return {
        "today": _amount(today_kwh, per_kwh),
        "month": {**_amount(month_kwh, per_kwh), "name": f"Tháng {month}"},
        "projected": projected,
        "avg_watts": f"{vn_number(avg_watts, 1)} W" if avg_watts is not None else None,
        "per_views": per_views, "views_days": (today - recent_day).days + 1,
        "chart": chart(bars, projected_kwh),
        "since": datetime.fromtimestamp(first, TIMEZONE).strftime("%d/%m/%Y"),
        "price": {**rate, "before_vat_text": unit_price_text(rate["before_vat"]),
                  "per_kwh_text": unit_price_text(per_kwh), "low_text": unit_price_text(rate["low"]),
                  "high_text": unit_price_text(rate["high"]), "since_text": f"{rate['since'].day}/{rate['since'].month}/{rate['since'].year}"},
        "model": {"idle": vn_number(IDLE_W + LUON_BAT_W, 0), "range": vn_number(MAX_W - IDLE_W, 0),
                  "apple_idle": vn_number(IDLE_W, 0), "apple_max": vn_number(MAX_W, 0),
                  "extra": vn_number(LUON_BAT_W, 0), "source": NGUON_APPLE},
        "co2": {"factor": vn_number(CO2_KG_MOI_KWH, 4), "source": NGUON_CO2},
        "default_tier": BAC_MAC_DINH, "projection_days": DU_KIEN_NGAY,
    }


# --- Một câu trong Nhật ký máy (/nhat-ky-may, /ngay/<ngày>) ---


def diary_sentence(db, day, now, is_today, env=None):
    """"Hôm nay mình tốn khoảng 0,12 kWh, chừng 380 đồng tiền điện." None khi ngày đó chưa ghi ô nào."""
    count, total = totals(db, day_start(day), min(day_start(day) + 86400, now))
    if not count:
        return None
    kwh = energy_wh(count, total) / 1000
    today = datetime.fromtimestamp(now, TIMEZONE).date()
    money = money_text(cost(kwh, price(today, env)["per_kwh"]))
    amount = kwh_text(kwh)
    amount = amount if amount.startswith("chưa tới") else f"khoảng {amount}"
    money = money if money.startswith("chưa tới") else f"chừng {money}"
    return f"{'Hôm nay mình' if is_today else 'Mình'} tốn {amount}, {money} tiền điện."


def add_to_diary(view, db, now, env=None):
    """Chèn câu tiền điện vào ngay sau câu "Lúc bận nhất..." của nhat_ky.diary (không có thì thêm vào cuối)."""
    sentence = diary_sentence(db, view["day"], now, view["is_today"], env)
    if not sentence:
        return view
    lines = view["lines"]
    busy = view.get("live", {}).get("busy_max")
    after = f"Lúc bận nhất mình dùng {busy}% sức."
    lines.insert(lines.index(after) + 1 if busy and after in lines else len(lines), sentence)
    return view


# --- Dòng lệnh: .venv/bin/python dien_nang.py ---


def text(view):
    """Bản chữ của thẻ, cho dòng lệnh."""
    if view is None:
        return "Chưa có số liệu: trang chưa ghi độ bận lần nào (heartbeat_loop ghi 5 phút một lần).\n"
    rate = view["price"]
    lines = [
        "Tiền điện của Mac Mini (ước tính)",
        f"  Hôm nay tới giờ:   {view['today']['kwh']}, {view['today']['cost']}",
        f"  {view['month']['name']} tới giờ:  {view['month']['kwh']}, {view['month']['cost']}",
    ]
    if view["projected"]:
        projected = view["projected"]
        lines.append(f"  Dự kiến cả tháng:  {projected['kwh']}, {projected['cost']} "
                     f"(từ {projected['low']} tới {projected['high']} tuỳ bậc), {projected['co2']} CO2")
    if view["avg_watts"]:
        lines.append(f"  Công suất trung bình 24 giờ qua: {view['avg_watts']}")
    if view["per_views"]:
        lines.append(f"  Mỗi 1.000 lượt xem ({view['views_days']} ngày qua): {view['per_views']}")
    lines.append("  12 tháng (kWh): " + ", ".join(
        f"{bar['label']} {'chưa ghi' if bar['empty'] else bar['value']}" for bar in view["chart"]["bars"]))
    lines += [
        "",
        f"Công suất = {view['model']['idle']} W + {view['model']['range']} W × độ bận (Apple: "
        f"{view['model']['apple_idle']} W nghỉ, {view['model']['apple_max']} W tối đa; cộng {view['model']['extra']} W luôn bật)",
        f"Giá: bậc {rate['tier']}/{rate['tiers']} ({rate['tier_label']}) {rate['before_vat_text']}, cộng thuế GTGT "
        f"{rate['vat']}% thành {rate['per_kwh_text']}. {rate['decision']}, áp dụng từ {rate['since_text']}.",
        f"Đổi bậc bằng DIEN_BAC trong .env (mặc định {view['default_tier']}).",
        f"CO2: {view['co2']['factor']} kg/kWh (lưới điện Việt Nam năm 2024), {view['co2']['source']}.",
        f"Bắt đầu ghi từ {view['since']}.",
    ]
    return "\n".join(lines) + "\n"


def main():
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
    path = Path(os.environ.get("SITE_DB_PATH", BASE_DIR / "data" / "site.db"))
    if not path.exists():
        sys.stdout.write(f"Không thấy cơ sở dữ liệu ở {path}.\n")
        return 1
    # Chỉ đọc: mở ở chế độ ro để lệnh này không bao giờ ghi hay khoá cơ sở dữ liệu của trang.
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        try:
            view = card(db)
        except sqlite3.OperationalError:
            view = None  # Trang chưa chạy bản có bảng dien_nang_mau.
    finally:
        db.close()
    sys.stdout.write(text(view))
    return 0


if __name__ == "__main__":
    sys.exit(main())
