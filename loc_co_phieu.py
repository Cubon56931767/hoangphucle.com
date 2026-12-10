"""Bộ lọc cổ phiếu (/thi-truong/loc): lọc mọi mã có khớp lệnh theo P/E, P/B, ROE, tỷ suất cổ tức và vốn hoá.

Giá, sàn và phần trăm thay đổi lấy từ phiên mới nhất co_phieu.market_raw() đã có sẵn cho bản đồ nhiệt.
Chỉ số lấy từ VNDirect (api-finfo, ratios/latest), cùng mã số co_phieu.RATIOS đã đối chiếu với báo cáo của FPT.
Mỗi lần hỏi CHUNK mã, cả ba sàn khoảng 14 lần (đo ngày 10/12/2026: 120 mã HOSE trả về 718 dòng, không chia trang),
chạy ở nền, giữ 12 tiếng. Trang không bao giờ chờ: chưa có số thì báo đang lấy, khách tải lại sau ít phút.

Mọi ô lọc là số khách gõ. Ô trống là không lọc. Số lạ thì bỏ qua ô đó và báo. Trang chỉ đọc số đã có trong bộ nhớ.
"""
import math

import co_phieu
from market import vn_number

CHUNK = 20  # Nguồn trả chậm dần theo số mã (khoảng 0,11 giây mỗi mã); 120 mã quá 10 giây chờ.
ITEMS = {"51003": "cap", "51006": "pe", "51012": "pb", "52002": "roe", "52001": "roa", "51033": "yield"}
FLOORS = {"": "Cả ba sàn", "HOSE": "HOSE", "HNX": "HNX", "UPCOM": "UPCOM", "VN30": "Rổ VN30"}
DEFAULT_FLOOR = "HOSE"
ROWS_MAX = 100
# Ô lọc: (tên trong địa chỉ, nhãn, khoá chỉ số, "min" hay "max", đơn vị, giới hạn hợp lý).
FIELDS = (
    ("pe", "P/E tối đa", "pe", "max", "lần", (0, 1000)),
    ("pb", "P/B tối đa", "pb", "max", "lần", (0, 100)),
    ("roe", "ROE tối thiểu", "roe", "min", "%", (-100, 200)),
    ("co_tuc", "Cổ tức tối thiểu", "yield", "min", "%", (0, 100)),
    ("von_hoa", "Vốn hoá tối thiểu", "cap", "min", "tỷ đồng", (0, 10_000_000)),
)
PERCENT_KEYS = ("roe", "yield")
SORTS = {
    "von_hoa": ("cap", "Vốn hoá"), "pe": ("pe", "P/E"), "pb": ("pb", "P/B"), "roe": ("roe", "ROE"),
    "co_tuc": ("yield", "Cổ tức"), "tang_giam": ("pct", "% trong phiên"), "ma": ("code", "Mã"),
}
DEFAULT_SORT = "von_hoa"
# Bộ lọc mẫu: chỉ là gợi ý để bắt đầu, không phải lời khuyên mua bán.
PRESETS = (
    ("Rẻ theo P/E và P/B", {"pe": "10", "pb": "1,5", "von_hoa": "1000", "sap": "pe"}),
    ("ROE cao", {"roe": "20", "von_hoa": "1000", "sap": "roe"}),
    ("Cổ tức cao", {"co_tuc": "6", "von_hoa": "1000", "sap": "co_tuc"}),
    ("Vốn hoá lớn", {"von_hoa": "50000", "sap": "von_hoa"}),
)


def parse_ratios(data):
    """{mã: {cap, pe, pb, roe, roa, yield}} từ ratios/latest. Dòng lạ, số không hữu hạn thì bỏ."""
    found = {}
    for row in co_phieu._rows(data):
        code, name = co_phieu._code(row), ITEMS.get(str(row.get("itemCode")))
        value = co_phieu._number(row.get("value"))
        if code and name and value is not None and math.isfinite(value):
            found.setdefault(code, {})[name] = value
    return found


def _fetch(codes):
    ratios = {}
    for start in range(0, len(codes), CHUNK):
        part = codes[start:start + CHUNK]
        ratios.update(parse_ratios(co_phieu._finfo(
            "ratios/latest", filter="itemCode:" + ",".join(ITEMS), where="code:" + ",".join(part),
            order="reportDate", fields="code,itemCode,value", size=len(part) * len(ITEMS) + 20)))
    # Thiếu quá nửa số mã thì coi như nguồn đã đổi: giữ số cũ (co_phieu._load) và thử lại sau.
    return ratios if codes and len(ratios) * 2 >= len(codes) else None


def ratios_soft(market):
    """Chỉ số mọi mã trong phiên, lấy ở nền mỗi 12 tiếng. Chưa có thì None (trang báo đang lấy)."""
    codes = sorted(code for code in (market or {}).get("prices", {}) if co_phieu.CODE.fullmatch(code))
    if not codes:
        return None
    return co_phieu._soft(("loc",), lambda: _fetch(codes))


def _typed_number(text):
    """Số khách gõ, nhận cả "1,5" lẫn "1.5" và "50.000". Trống thì None, lạ thì ValueError."""
    text = str(text or "").strip().replace(" ", "").replace("%", "")
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") > 1 or (text.count(".") == 1 and len(text.split(".")[1]) == 3):
        text = text.replace(".", "")  # 50.000 là năm mươi nghìn, kiểu Việt Nam.
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def read_filters(args):
    """(bộ lọc, sàn, cách xếp, chiều, các lỗi, các ô để điền lại) từ địa chỉ trang."""
    filters, errors, typed = [], [], {}
    for name, label, key, side, unit, (low, high) in FIELDS:
        raw = str(args.get(name, ""))[:20]
        typed[name] = raw
        try:
            value = _typed_number(raw)
        except ValueError:
            errors.append(f"Ô {label} chưa phải là số, trang bỏ qua ô này.")
            continue
        if value is None:
            continue
        if not low <= value <= high:
            errors.append(f"Ô {label} nằm ngoài khoảng {vn_number(low, 0)} đến {vn_number(high, 0)}, trang bỏ qua ô này.")
            continue
        if key in PERCENT_KEYS:
            value /= 100
        elif key == "cap":
            value *= 1e9
        filters.append((key, side, value))
    floor = args.get("san", DEFAULT_FLOOR)
    floor = floor if floor in FLOORS else DEFAULT_FLOOR
    sort = args.get("sap", DEFAULT_SORT)
    sort = sort if sort in SORTS else DEFAULT_SORT
    order = args.get("chieu") if args.get("chieu") in ("tang", "giam") else ("tang" if sort == "ma" else "giam")
    return filters, floor, sort, order, errors, typed


def _passes(row, filters):
    for key, side, value in filters:
        have = row.get(key)
        if have is None:
            return False
        if key == "pe" and have <= 0:
            return False  # P/E âm (đang lỗ) không bao giờ là "rẻ".
        if (side == "max" and have > value) or (side == "min" and have < value):
            return False
    return True


def cell_text(key, value):
    if value is None:
        return ""
    if key in PERCENT_KEYS or key == "roa":
        return vn_number(value * 100, 1) + "%"
    if key == "cap":
        return co_phieu.billions(value)
    if key == "pct":
        return ("+" if value > 0 else "") + vn_number(value, 2) + "%"
    if key == "close":
        return vn_number(value, 2)  # Nguồn giá đã tính bằng nghìn đồng (như bản đồ nhiệt).
    return vn_number(value, 2)


def view(market, ratios, args, vn30=(), names=None):
    """Mọi thứ trang cần. market: co_phieu.market_raw()[0]; ratios: ratios_soft(); names: co_phieu.listing_soft()."""
    filters, floor, sort, order, errors, typed = read_filters(args)
    page = {"floor": floor, "sort": sort, "order": order, "errors": errors, "typed": typed, "rows": [], "count": 0,
            "ready": bool(market and ratios), "day": "", "floors": FLOORS, "sorts": SORTS, "fields": FIELDS,
            "presets": PRESETS, "rows_max": ROWS_MAX, "active": len(filters)}
    if not page["ready"]:
        return page
    page["day"] = "/".join(reversed(str(market.get("day", "")).split("-")))
    vn30 = set(vn30)
    found = []
    for code, price in market["prices"].items():
        if floor == "VN30" and code not in vn30:
            continue
        if floor and floor != "VN30" and price.get("floor") != floor:
            continue
        row = {"code": code, "floor": price.get("floor", ""), "close": price.get("close"), "pct": price.get("pct"),
               **ratios.get(code, {})}
        if _passes(row, filters):
            found.append(row)
    key = SORTS[sort][0]
    present = [row for row in found if row.get(key) is not None]
    missing = [row for row in found if row.get(key) is None]
    present.sort(key=lambda row: (row[key], row["code"]), reverse=order == "giam")
    rows = present + sorted(missing, key=lambda row: row["code"])
    page["count"] = len(rows)
    names = names or {}
    for row in rows[:ROWS_MAX]:
        page["rows"].append({
            "code": row["code"], "floor": row["floor"], "name": (names.get(row["code"]) or {}).get("short", ""),
            "direction": "up" if (row.get("pct") or 0) > 0 else "down" if (row.get("pct") or 0) < 0 else "ref",
            **{name: cell_text(name, row.get(name)) for name in ("close", "pct", "cap", "pe", "pb", "roe", "yield")},
        })
    return page


def sort_link(args, sort):
    """Tham số địa chỉ khi bấm tiêu đề cột: bấm lần nữa vào cột đang xếp thì đổi chiều."""
    kept = {name: str(args.get(name, ""))[:20] for name, *_ in FIELDS if args.get(name)}
    kept["san"] = args.get("san", DEFAULT_FLOOR) if args.get("san", DEFAULT_FLOOR) in FLOORS else DEFAULT_FLOOR
    _, _, current, order, _, _ = read_filters(args)
    first = "tang" if sort == "ma" else "giam"
    kept["chieu"] = ("giam" if order == "tang" else "tang") if current == sort else first
    kept["sap"] = sort
    return kept
