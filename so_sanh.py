"""So sánh 2 đến 3 mã cổ phiếu (/thi-truong/so-sanh?ma=FPT,VNM,HPG&khung=1n).

Dùng lại nguồn và bộ nhớ đệm của co_phieu.py (cùng khoá ("history", mã), ("ratios", mã), ("nam", mã)),
nên mã nào vừa xem ở trang riêng thì so sánh không phải gọi VNDirect lại, và giới hạn số lần gọi vẫn áp dụng.
Biểu đồ giá đưa mỗi mã về 100 ở đầu khoảng thời gian, vẽ sẵn thành SVG ở máy chủ (không cần JavaScript).
"""
import math
import re
from concurrent.futures import ThreadPoolExecutor

import co_phieu
from market import vn_number

MAX_CODES = 3
RAW_MAX = 80
SPLIT = re.compile(r"[\s,;]+")

# Khung SVG (đơn vị của viewBox). Bên trái chừa chỗ ghi số trên trục, bên phải ghi tên mã ở cuối mỗi đường.
CHART_W, CHART_H = 640, 300
PLOT_LEFT, PLOT_W, PLOT_TOP, PLOT_H = 52, 508, 14, 272
# Khoảng cách tối thiểu giữa tâm hai tên mã: chữ 13 đơn vị ở màn rộng, 24 đơn vị trên điện thoại (xem CSS).
LABEL_GAP_WIDE = 17
LABEL_GAP = 27
CHART_POINTS = 260

REVENUE_CODES = dict(co_phieu.KEY_INCOME)["revenue"]
PARENT_CODES = dict(co_phieu.KEY_INCOME)["parent"]
NET_CODES = dict(co_phieu.KEY_INCOME)["net"]


def parse_codes(values):
    """Đọc ô nhập: ?ma=FPT,VNM hay ?ma=FPT&ma=VNM, chữ thường cũng được. Trả (mã hợp lệ, lỗi, ghi chú).
    Chỉ kiểm hình dạng mã ở đây, còn mã có niêm yết hay không thì app.py hỏi co_phieu.company."""
    text = ",".join(value for value in values if isinstance(value, str))[:RAW_MAX]
    codes, errors, notes = [], [], []
    for token in SPLIT.split(text.strip()):
        if not token:
            continue
        code = token.upper()
        if not co_phieu.CODE.fullmatch(code):
            errors.append(f"\"{token[:12]}\" không phải mã cổ phiếu. Mã gồm 3 đến 10 chữ cái hoặc chữ số, ví dụ FPT.")
        elif code not in codes:
            codes.append(code)
    if len(codes) > MAX_CODES:
        notes.append(f"Trang so sánh được nhiều nhất {MAX_CODES} mã một lần, nên chỉ lấy {', '.join(codes[:MAX_CODES])}.")
        codes = codes[:MAX_CODES]
    return codes, errors, notes


def typed_fields(values):
    """Ba ô nhập hiện lại đúng chữ khách gõ (in hoa, cắt ngắn), kể cả mã sai, để khách thấy chỗ cần sửa."""
    text = ",".join(value for value in values if isinstance(value, str))[:RAW_MAX]
    tokens = [token.upper()[:10] for token in SPLIT.split(text.strip()) if token]
    return (tokens + ["", "", ""])[:MAX_CODES]


def load_all(codes):
    """Giá, chỉ số và báo cáo năm của từng mã, lấy song song. Lần đầu mất khoảng một giây, các lần sau trả ngay."""
    with ThreadPoolExecutor(max_workers=len(codes) * 3) as pool:
        futures = {}
        for code in codes:
            for name in ("history", "ratios", "nam"):
                futures[(code, name)] = pool.submit(_load_one, code, name)
    data = {code: {} for code in codes}
    for (code, name), future in futures.items():
        data[code][name] = future.result()
    return data


def _load_one(code, name):
    if name == "history":
        return co_phieu._cached(("history", code), lambda: co_phieu._fetch_history(code))
    if name == "ratios":
        return co_phieu._cached(("ratios", code), lambda: co_phieu._fetch_ratios(code))
    return co_phieu._cached(("nam", code), lambda: co_phieu._fetch_statements(code, "nam"))


def yearly(report):
    """Tăng trưởng doanh thu, lợi nhuận công ty mẹ và biên lợi nhuận ròng của năm gần nhất có số.
    Năm trước lỗ hoặc bằng 0 thì không tính tăng trưởng (phần trăm khi đó không có nghĩa)."""
    if not report:
        return {}
    model, values = report["income"], report["values"]

    def series(codes):
        for item in codes:
            found = values.get((model, item))
            if found:
                return found
        return {}

    revenue, parent, net = series(REVENUE_CODES), series(PARENT_CODES), series(NET_CODES) or series(PARENT_CODES)
    years = [when for when in report["dates"] if revenue.get(when) is not None or parent.get(when) is not None]
    if not years:
        return {}
    latest = years[-1]
    previous = next((when for when in years if when.year == latest.year - 1), None)

    def growth(numbers):
        now, before = numbers.get(latest), numbers.get(previous) if previous else None
        return now / before - 1 if now is not None and before and before > 0 else None

    sales = revenue.get(latest)
    margin = net.get(latest) / sales if net.get(latest) is not None and sales and sales > 0 else None
    return {"year": latest.year, "revenue_growth": growth(revenue), "profit_growth": growth(parent), "net_margin": margin}


def _place_labels(lines, key, gap):
    """Tâm chữ của tên mã: ngay ngang điểm cuối đường, xếp từ trên xuống, cách nhau ít nhất gap để không đè nhau,
    và không lọt khỏi khung vẽ."""
    order = sorted(lines, key=lambda line: line["end"][1])
    position = PLOT_TOP
    for line in order:
        position = max(line["end"][1], position)
        line[key] = position
        position += gap
    overflow = order[-1][key] - (PLOT_TOP + PLOT_H)
    for line in order:
        line[key] = round(line[key] - max(overflow, 0), 1)


def _nice_step(span):
    """Bước chia trục tròn trịa (1, 2, 2,5, 5 nhân 10^k) để có khoảng 3 đến 6 vạch."""
    raw = span / 6 or 1
    power = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 2.5, 5, 10):
        if factor * power >= raw:
            return factor * power
    return 10 * power


def chart(series, span):
    """series: [(mã, lịch sử giá)]. Mỗi mã đưa về 100 ở phiên đầu tiên mà cả nhóm đều có giá trong khung.
    Trả toạ độ SVG đã tính sẵn, hoặc None nếu chưa đủ hai mã có giá."""
    sessions = co_phieu.SPANS[span][1]
    # slot là vị trí của mã trong ô nhập: màu và kiểu nét theo mã, mã khác thiếu giá cũng không làm đổi màu.
    windows = [(slot, code, rows[-sessions:]) for slot, (code, rows) in enumerate(series, start=1)
               if rows and len(rows) >= 2]
    if len(windows) < 2:
        return None
    start = max(rows[0][0] for _, _, rows in windows)
    end = max(rows[-1][0] for _, _, rows in windows)
    days = max((end - start).days, 1)
    lines = []
    for slot, code, rows in windows:
        rows = [row for row in rows if row[0] >= start]
        if len(rows) < 2:
            continue
        base = rows[0][1]
        step = max(1, math.ceil(len(rows) / CHART_POINTS))
        picked = rows[::step] if rows[::step][-1] is rows[-1] else rows[::step] + [rows[-1]]
        lines.append({"code": code, "slot": slot, "last": rows[-1][1] / base * 100,
                      "points": [((row[0] - start).days, row[1] / base * 100) for row in picked]})
    if len(lines) < 2:
        return None
    values = [value for line in lines for _, value in line["points"]] + [100]
    low, high = min(values), max(values)
    pad = (high - low) * 0.06 or 2
    low, high = low - pad, high + pad

    def x_of(day):
        return round(PLOT_LEFT + day / days * PLOT_W, 1)

    def y_of(value):
        return round(PLOT_TOP + (high - value) / (high - low) * PLOT_H, 1)

    step = _nice_step(high - low)
    decimals = 0 if step >= 1 and float(step).is_integer() else 1
    ticks = []
    tick = math.ceil(low / step) * step
    while tick <= high:
        ticks.append({"y": y_of(tick), "label": vn_number(tick, decimals), "base": abs(tick - 100) < 1e-9})
        tick += step
    for line in lines:
        line["path"] = "M" + " L".join(f"{x_of(day)},{y_of(value)}" for day, value in line["points"])
        line["end"] = (x_of(line["points"][-1][0]), y_of(line["points"][-1][1]))
        change = line["last"] / 100 - 1
        line["change"] = ("+" if change > 0 else "") + co_phieu.percent(change)
        line["direction"] = "up" if change > 0 else "down" if change < 0 else "flat"
    # Tên mã ở cuối đường, hai bản: màn rộng (chữ nhỏ trong viewBox) và điện thoại (chữ to hơn, cần cách xa hơn).
    # CSS chỉ hiện một bản tuỳ chiều rộng màn hình.
    for key, gap in (("label_y", LABEL_GAP_WIDE), ("label_y_narrow", LABEL_GAP)):
        _place_labels(lines, key, gap)
    return {
        "lines": lines, "ticks": ticks, "base_y": y_of(100),
        "width": CHART_W, "height": CHART_H, "plot_left": PLOT_LEFT, "plot_right": PLOT_LEFT + PLOT_W,
        "tick_x": PLOT_LEFT - 8, "label_x": PLOT_LEFT + PLOT_W + 10,
        "first": start.strftime("%d/%m/%Y"), "last": end.strftime("%d/%m/%Y"),
        "changes": {line["code"]: line["last"] / 100 - 1 for line in lines},
    }


def _best(values, better):
    """Chỉ số của ô tốt nhất trong hàng, hoặc None khi không so được (ít hơn hai số, hay các số bằng nhau)."""
    candidates = [(index, value) for index, value in enumerate(values)
                  if value is not None and (better != "low" or value > 0)]
    if len(candidates) < 2 or len({value for _, value in candidates}) < 2:
        return None
    pick = min if better == "low" else max
    return pick(candidates, key=lambda item: item[1])[0]


def _signed(value):
    return "" if value is None else ("+" if value > 0 else "") + co_phieu.percent(value)


def view(stocks, span, live=None):
    """stocks: [(mã, thông tin công ty)] đã kiểm. live: {mã: dòng bảng giá VPS} nếu có giá trong phiên."""
    live = live or {}
    codes = [code for code, _ in stocks]
    data = load_all(codes)
    drawn = chart([(code, data[code]["history"]) for code in codes], span)
    changes = drawn["changes"] if drawn else {}
    columns, missing = [], []
    for code, info in stocks:
        history, ratios = data[code]["history"], data[code]["ratios"] or {}
        if not history:
            missing.append(code)
        price = live[code]["price"] if code in live and live[code].get("price") else history[-1][1] if history else None
        columns.append({"code": code, "name": info.get("name", ""), "floor": info.get("floor", ""), "price": price,
                        "change": changes.get(code), "ratios": ratios, **yearly(data[code]["nam"])})

    def number(value, decimals):
        return vn_number(value, decimals) if value is not None else ""

    rows_spec = (
        ("Giá (nghìn đồng)", lambda c: c["price"], lambda v: number(v, 2), None),
        ("Thay đổi trong khung", lambda c: c["change"], _signed, "high"),
        ("Vốn hoá (tỷ đồng)", lambda c: c["ratios"].get("market_cap"), co_phieu.billions, None),
        ("P/E", lambda c: c["ratios"].get("pe"), lambda v: number(v, 2), "low"),
        ("P/B", lambda c: c["ratios"].get("pb"), lambda v: number(v, 2), "low"),
        ("ROE", lambda c: c["ratios"].get("roe"), co_phieu.percent, "high"),
        ("ROA", lambda c: c["ratios"].get("roa"), co_phieu.percent, "high"),
        ("EPS 4 quý gần nhất (đồng)", lambda c: c["ratios"].get("eps"), lambda v: number(v, 0), None),
        ("Tỷ suất cổ tức", lambda c: c["ratios"].get("dividend_yield"), co_phieu.percent, "high"),
        ("Beta", lambda c: c["ratios"].get("beta"), lambda v: number(v, 2), None),
        ("Tăng trưởng doanh thu", lambda c: c.get("revenue_growth"), _signed, "high"),
        ("Tăng trưởng lợi nhuận công ty mẹ", lambda c: c.get("profit_growth"), _signed, "high"),
        ("Biên lợi nhuận ròng", lambda c: c.get("net_margin"), co_phieu.percent, "high"),
    )
    rows = []
    for label, pick, show, better in rows_spec:
        values = [pick(column) for column in columns]
        if all(value is None for value in values):
            continue
        best = _best(values, better) if better else None
        rows.append({"label": label, "better": better, "cells": [
            {"text": show(value) if value is not None else "", "best": index == best} for index, value in enumerate(values)
        ]})
    years = [column.get("year") for column in columns]
    return {
        "codes": codes, "columns": columns, "rows": rows, "chart": drawn, "span": span,
        "spans": [(key, label) for key, (label, _) in co_phieu.SPANS.items()],
        "years": [str(year) if year else "" for year in years], "any_year": any(years),
        "missing": missing,
    }
