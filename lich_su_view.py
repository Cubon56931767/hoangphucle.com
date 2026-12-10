"""Trang Thị trường theo ngày (/thi-truong/lich-su): biểu đồ và bảng từ số liệu toàn thị trường lưu cuối mỗi phiên.

Chỉ đọc bảng thi_truong_ngay (một dòng một phiên, cột data là JSON: breadth, sectors, foreign, index). Việc ghi bảng
là của phần khác; ở đây bảng chưa có, hỏng, hay trống đều coi là "chưa có dữ liệu". Dòng cũ có thể thiếu bất kỳ
khoá nào, nên mọi hàm đều chịu được số thiếu.

Hàm thuần: [(ngày, dict)] từ cũ tới mới vào, chữ và toạ độ đã tính sẵn ra. Biểu đồ là SVG dựng ở máy chủ (không cần
JavaScript), mỗi biểu đồ hai bản vẽ: rộng cho máy tính, hẹp cho điện thoại (CSS chỉ hiện một bản, xem
frontend/styles/pages/lich-su.css). Vạch chia trục và cách viết số lấy từ bieu_do.py để giống biểu đồ trong bài
phân tích. Màu do lớp CSS quyết định theo giao diện; thuộc tính fill/stroke viết sẵn chỉ là màu dự phòng.
"""
import json
import math
import re
import sqlite3
from datetime import date

from markupsafe import Markup, escape

import ban_chu
import bieu_do
from terminal_card import plain, wrap

TABLE = "thi_truong_ngay"
WINDOWS = (20, 60)
DEFAULT_WINDOW = 20
WEEK = 5
MONTH = 20
LOAD_MAX = max(WINDOWS) + WEEK
FLOORS = ("HOSE", "HNX", "UPCOM")
TOP_CODES = 10
BREADTH_ROWS = 10
# Ngành "đang mạnh lên"/"đang yếu đi": lên hay xuống ít nhất ngần này bậc so với tuần trước, lấy tối đa ngần này ngành.
MOVE_MIN = 3
MOVERS = 3
CODE = re.compile(r"[A-Z0-9]{3,10}")
# Chỉ đọc dòng có ngày đúng dạng YYYY-MM-DD, để dòng lạ không chiếm chỗ trong LIMIT.
DAY_GLOB = "'[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'"
NAME_MAX = 80
BILLION = 1e9
SOURCE = "VNDirect"

FONT = 12
CHAR_WIDTH = 0.6
BAR_MAX = 24
BAR_GAP = 2
LAYOUTS = {"rong": {"width": 720, "ticks": 5}, "hep": {"width": 340, "ticks": 4}}
# Màu dự phòng cho app đọc tin không có CSS. Trên trang, lớp CSS đè lên theo giao diện.
FALLBACK = {"tang": "#1a7f37", "giam": "#cf222e", "duong": "#2a78d6", "moc": "#9a6700", "luoi": "#d2d2d7"}


# --- Đọc bảng ---


def window_of(raw):
    """?phien=60 thì 60 phiên, còn lại (thiếu, sai, số khác) là 20."""
    return int(raw) if str(raw) in {str(size) for size in WINDOWS} else DEFAULT_WINDOW


def load(db, limit=LOAD_MAX):
    """[(ngày, dict)] từ cũ tới mới, tối đa limit phiên gần nhất. Bảng chưa có hay hỏng thì []; dòng hỏng thì bỏ."""
    try:
        rows = db.execute(f"SELECT day, data FROM {TABLE} WHERE day GLOB {DAY_GLOB} ORDER BY day DESC LIMIT ?",
                          (limit,)).fetchall()
    except sqlite3.Error:
        return []
    days = []
    for row in rows:
        try:
            day = date.fromisoformat(str(row[0]))
            data = json.loads(row[1])
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            days.append((day, data))
    days.sort(key=lambda item: item[0])
    return days


def latest_info(db):
    """Số phiên đã lưu và phiên gần nhất, cho ô dẫn sang trang này ở /thi-truong. Chưa có gì thì None."""
    try:
        row = db.execute(f"SELECT COUNT(*), MAX(day) FROM {TABLE} WHERE day GLOB {DAY_GLOB}").fetchone()
        last = date.fromisoformat(str(row[1])) if row and row[0] else None
    except (sqlite3.Error, TypeError, ValueError):
        return None
    return {"count": row[0], "last": last} if last else None


# --- Số ---


def _num(value):
    """Số thực hữu hạn, còn lại (chuỗi, True/False, NaN, thiếu) là None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _signed(value, places):
    text = bieu_do.number_text(value, places)
    return "+" + text if value > 0 and round(value, places) != 0 else text


def billions(value, signed=True):
    """Đồng ra tỷ đồng: 1 chữ số thập phân dưới 100 tỷ, số tròn từ 100 tỷ. Số âm dùng dấu trừ thật."""
    if value is None:
        return ""
    amount = value / BILLION
    places = 0 if abs(amount) >= 100 else 1
    return _signed(amount, places) if signed else bieu_do.number_text(abs(amount), places)


def percent(value, places=2, signed=True):
    if value is None:
        return ""
    return (_signed(value, places) if signed else bieu_do.number_text(value, places)) + "%"


def direction(value):
    return "flat" if not value else "up" if value > 0 else "down"


def compound(changes):
    """Gộp các thay đổi từng phiên (đơn vị %) thành thay đổi cả kỳ: (1 + a)(1 + b)... − 1. Phiên thiếu số thì bỏ qua.
    Không có phiên nào có số thì None."""
    present = [change for change in changes if change is not None]
    if not present:
        return None
    total = 1.0
    for change in present:
        total *= 1 + change / 100
    return (total - 1) * 100


def _day(day, year=False):
    return day.strftime("%d/%m/%Y" if year else "%d/%m")


# --- Từng phần của một phiên ---


def floor_totals(data):
    """{sàn: ròng} của các sàn có số trong một phiên."""
    totals = _dict(_dict(data.get("foreign")).get("totals"))
    return {floor: _num(totals.get(floor)) for floor in FLOORS if _num(totals.get(floor)) is not None}


def foreign_total(data):
    floors = floor_totals(data)
    return sum(floors.values()) if floors else None


def foreign_codes(data):
    """{mã: ròng} hợp lệ của một phiên."""
    codes = _dict(_dict(data.get("foreign")).get("codes"))
    return {code: _num(net) for code, net in codes.items()
            if isinstance(code, str) and CODE.fullmatch(code) and _num(net) is not None}


def hose_breadth(data):
    """Độ rộng sàn HOSE của một phiên, kèm % số mã có giao dịch tăng giá. Thiếu số thì None."""
    hose = _dict(_dict(data.get("breadth")).get("HOSE"))
    up, down, flat = (_num(hose.get(key)) for key in ("up", "down", "flat"))
    total = _num(hose.get("total"))
    if not total and up is not None and down is not None:
        total = up + down + (flat or 0)
    if up is None or not total or total <= 0:
        return None
    count = lambda value: None if value is None else int(value)  # noqa: E731
    return {"up": count(up), "down": count(down), "flat": count(flat), "ceil": count(_num(hose.get("ceil"))),
            "bottom": count(_num(hose.get("bottom"))), "total": int(total), "pct": up / total * 100}


def vnindex(data):
    """(điểm đóng cửa, % thay đổi) của VN-Index, thiếu thì None ở chỗ thiếu."""
    index = _dict(_dict(data.get("index")).get("VNINDEX"))
    return _num(index.get("close")), _num(index.get("pct"))


def sectors(data):
    """{tên ngành: (thay đổi %, khối ngoại ròng)} của một phiên."""
    found = {}
    rows = data.get("sectors")
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        name = row.get("name")
        if isinstance(name, str) and name.strip() and len(name) <= NAME_MAX:
            found[name.strip()] = (_num(row.get("change")), _num(row.get("net")))
    return found


# --- Biểu đồ SVG ---


def _f(value):
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _text_width(text):
    return len(text) * FONT * CHAR_WIDTH


def _bar_path(x, width, top, bottom, down):
    """Cột bo góc ở đầu số liệu, vuông ở đường gốc (như bieu_do.py). down: cột âm, bo ở dưới."""
    height = bottom - top
    radius = min(4, width / 2, height)
    if radius <= 0.5:
        return f"M{_f(x)},{_f(top)}h{_f(width)}v{_f(height)}h{_f(-width)}z"
    right = x + width
    if not down:
        return (f"M{_f(x)},{_f(bottom)}V{_f(top + radius)}Q{_f(x)},{_f(top)} {_f(x + radius)},{_f(top)}"
                f"H{_f(right - radius)}Q{_f(right)},{_f(top)} {_f(right)},{_f(top + radius)}V{_f(bottom)}z")
    return (f"M{_f(x)},{_f(top)}V{_f(bottom - radius)}Q{_f(x)},{_f(bottom)} {_f(x + radius)},{_f(bottom)}"
            f"H{_f(right - radius)}Q{_f(right)},{_f(bottom)} {_f(right)},{_f(bottom - radius)}V{_f(top)}z")


def _shown(count, spacing, width):
    """Chỉ số các nhãn ngày được in dưới trục: cách đều, không chồng nhau, luôn có nhãn đầu và nhãn cuối."""
    if count <= 1:
        return list(range(count))
    step = max(1, math.ceil(width / spacing))
    shown = list(range(0, count, step))
    if shown[-1] != count - 1:
        if (count - 1 - shown[-1]) * spacing < width and len(shown) > 1:
            shown.pop()
        shown.append(count - 1)
    return shown


def _scale(panel, ticks):
    """Vạch chia trục dọc của một khung: (giá trị vạch, chữ của vạch)."""
    if panel.get("ticks"):
        values, places = list(panel["ticks"]), 0
    else:
        present = [value for value in panel["values"] if value is not None] or [0.0]
        low, high = min(present), max(present)
        if panel.get("zero"):
            low, high = min(low, 0), max(high, 0)
        values, places = bieu_do.ticks(low, high, ticks)
    return values, [bieu_do.number_text(value, places) + panel.get("suffix", "") for value in values]


def svg(layout, ident, title, desc, labels, panels, tips):
    """Một bản vẽ (rộng hay hẹp). Các khung xếp chồng, chung trục ngày; mỗi khung một trục dọc riêng (không chồng hai
    thang đo lên cùng một vùng vẽ). Mỗi phiên một dải dọc trong suốt có title: rê chuột là thấy mọi số của phiên đó."""
    spec = LAYOUTS[layout]
    width, count = spec["width"], len(labels)
    scales = [_scale(panel, spec["ticks"] if panel["height"][layout] >= 120 else 3) for panel in panels]
    left = max(_text_width(text) for _, texts in scales for text in texts) + 10
    right = 14.0
    plot_right = width - right
    spacing = (plot_right - left) / count
    xs = [left + spacing * (index + 0.5) for index in range(count)]

    body, y, boxes = [], 0.0, []
    for panel, (tick_values, tick_texts) in zip(panels, scales):
        body.append(f'<text class="ls-ten-khung" x="0" y="{_f(y + FONT)}">{escape(panel["name"])}</text>')
        top = y + FONT + 14
        bottom = top + panel["height"][layout]
        low, high = tick_values[0], tick_values[-1]

        def y_of(value, top=top, bottom=bottom, low=low, high=high):
            return bottom - (value - low) / (high - low) * (bottom - top)

        reference = panel.get("reference")
        for value, text in zip(tick_values, tick_texts):
            name = "ls-goc" if value == 0 and panel.get("zero") else "ls-luoi"
            if reference is not None and value == reference:
                name = "ls-moc"
            stroke = FALLBACK["moc"] if name == "ls-moc" else FALLBACK["luoi"]
            body.append(f'<line class="{name}" x1="{_f(left)}" x2="{_f(plot_right)}" y1="{_f(y_of(value))}" '
                        f'y2="{_f(y_of(value))}" stroke="{stroke}"/>')
            body.append(f'<text class="ls-truc" x="{_f(left - 8)}" y="{_f(y_of(value) + FONT * 0.35)}" '
                        f'text-anchor="end">{escape(text)}</text>')
        values = panel["values"]
        if panel["kind"] == "bars":
            bar = max(1.0, min(BAR_MAX, spacing - BAR_GAP))
            zero = y_of(0)
            for index, value in enumerate(values):
                if value is None:
                    continue
                spot = y_of(value)
                top_edge, bottom_edge = (zero, spot) if value < 0 else (spot, zero)
                if bottom_edge - top_edge < 0.5:
                    continue
                kind = "giam" if value < 0 else "tang"
                body.append(f'<path class="ls-cot ls-{kind}" d="{_bar_path(xs[index] - bar / 2, bar, top_edge, bottom_edge, value < 0)}" '
                            f'fill="{FALLBACK[kind]}"/>')
        else:
            path, pen = [], "M"
            for index, value in enumerate(values):
                if value is None:
                    pen = "M"
                    continue
                path.append(f"{pen}{_f(xs[index])},{_f(y_of(value))}")
                pen = "L"
            body.append(f'<path class="ls-duong" d="{"".join(path)}" fill="none" stroke="{FALLBACK["duong"]}" '
                        f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
            last = next((index for index in range(count - 1, -1, -1) if values[index] is not None), None)
            if last is not None:
                body.append(f'<circle class="ls-diem" cx="{_f(xs[last])}" cy="{_f(y_of(values[last]))}" r="4" '
                            f'fill="{FALLBACK["duong"]}"/>')
        boxes.append((top, bottom))
        y = bottom + FONT + 16

    plot_top, plot_bottom = boxes[0][0], boxes[-1][1]
    label_y = plot_bottom + FONT + 8
    label_width = _text_width("00/00") + 10
    for index in _shown(count, spacing, label_width):
        body.append(f'<text class="ls-truc" x="{_f(xs[index])}" y="{_f(label_y)}" text-anchor="middle">'
                    f'{escape(labels[index])}</text>')
    for index in range(count):
        x0 = max(left, xs[index] - spacing / 2)
        x1 = min(plot_right, xs[index] + spacing / 2)
        body.append(f'<g class="ls-vung"><title>{escape(tips[index])}</title>'
                    f'<rect x="{_f(x0)}" y="{_f(plot_top)}" width="{_f(x1 - x0)}" height="{_f(plot_bottom - plot_top)}" '
                    f'fill="transparent"/><line x1="{_f(xs[index])}" x2="{_f(xs[index])}" y1="{_f(plot_top)}" '
                    f'y2="{_f(plot_bottom)}"/></g>')
    height = math.ceil(label_y + 6)
    return (f'<svg class="ls-svg ls-{layout}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" aria-labelledby="{ident}-t {ident}-d" font-size="{FONT}">'
            f'<title id="{ident}-t">{escape(title)}</title><desc id="{ident}-d">{escape(desc)}</desc>'
            + "".join(body) + "</svg>")


def chart(ident, title, desc, labels, panels, tips):
    """Hai bản vẽ của một biểu đồ (rộng và hẹp), CSS chỉ hiện một bản."""
    return Markup("".join(svg(layout, f"{ident}-{layout}", title, desc, labels, panels, tips) for layout in LAYOUTS))


def sparkline(values):
    """Đường nhỏ (cao 24, rộng 80) cho bảng ngành: thay đổi cộng dồn từ đầu kỳ, có vạch 0."""
    present = [value for value in values if value is not None]
    if len(present) < 2:
        return Markup("")
    low, high = min(present + [0.0]), max(present + [0.0])
    span = (high - low) or 1.0
    width, height, pad = 80, 24, 2
    step = width / (len(values) - 1)

    def y_of(value):
        return pad + (high - value) / span * (height - pad * 2)

    points = " ".join(f"{_f(index * step)},{_f(y_of(value))}" for index, value in enumerate(values) if value is not None)
    kind = "tang" if present[-1] > 0 else "giam" if present[-1] < 0 else "dung"
    return Markup(f'<svg class="ls-spark ls-spark-{kind}" viewBox="0 0 {width} {height}" preserveAspectRatio="none" '
                  f'aria-hidden="true"><line class="ls-spark-goc" x1="0" x2="{width}" y1="{_f(y_of(0))}" y2="{_f(y_of(0))}" '
                  f'vector-effect="non-scaling-stroke"/><polyline points="{points}" fill="none" '
                  f'vector-effect="non-scaling-stroke"/></svg>')


# --- Các phần của trang ---


def foreign_flow(days):
    """Khối ngoại ròng cả ba sàn từng phiên, lũy kế, tổng cả kỳ và biểu đồ. Không phiên nào có số thì None."""
    sessions, running = [], 0.0
    for day, data in days:
        floors, total = floor_totals(data), foreign_total(data)
        if total is not None:
            running += total
        close, pct = vnindex(data)
        sessions.append({"day": day, "floors": floors, "total": total, "cumulative": running if total is not None else None,
                         "close": close, "pct": pct})
    known = [row for row in sessions if row["total"] is not None]
    if not known:
        return None
    total = sum(row["total"] for row in known)
    # Phiên chưa có số ở đầu kỳ: đường lũy kế bắt đầu từ phiên đầu tiên có số.
    labels = [_day(row["day"]) for row in sessions]
    tips = []
    for row in sessions:
        parts = [_day(row["day"], True)]
        if row["total"] is None:
            parts.append("chưa có số khối ngoại")
        else:
            floors = "; ".join(f"{floor} {billions(row['floors'][floor])}" for floor in FLOORS if floor in row["floors"])
            parts.append(f"ròng {billions(row['total'])} tỷ đồng ({floors})")
            parts.append(f"lũy kế {billions(row['cumulative'])} tỷ")
        if row["close"] is not None:
            parts.append(f"VN-Index {bieu_do.number_text(row['close'], 2)}"
                         + (f" ({percent(row['pct'])})" if row["pct"] is not None else ""))
        tips.append(" · ".join(parts))
    buy_days = sum(1 for row in known if row["total"] > 0)
    sell_days = sum(1 for row in known if row["total"] < 0)
    first, last = sessions[0]["day"], sessions[-1]["day"]
    cumulative = [row["cumulative"] for row in known]
    desc = (f"Biểu đồ cột và đường, {len(sessions)} phiên từ {_day(first)} đến {_day(last, True)}. "
            f"Cột là khối ngoại mua bán ròng mỗi phiên: {buy_days} phiên mua ròng, {sell_days} phiên bán ròng. "
            f"Đường là lũy kế từ đầu kỳ, thấp nhất {billions(min(cumulative))} tỷ, cao nhất {billions(max(cumulative))} tỷ, "
            f"cuối kỳ {billions(total)} tỷ đồng.")
    panels = [
        {"kind": "bars", "name": "Ròng mỗi phiên (tỷ đồng)", "zero": True, "height": {"rong": 150, "hep": 130},
         "values": [None if row["total"] is None else row["total"] / BILLION for row in sessions]},
        {"kind": "line", "name": "Lũy kế từ đầu kỳ (tỷ đồng)", "zero": True, "height": {"rong": 90, "hep": 80},
         "values": [None if row["cumulative"] is None else row["cumulative"] / BILLION for row in sessions]},
    ]
    floor_sums = []
    for floor in FLOORS:
        values = [row["floors"][floor] for row in known if floor in row["floors"]]
        if values:
            floor_sums.append({"floor": floor, "net": billions(sum(values)), "dir": direction(sum(values))})
    rows = [{"day": _day(row["day"], True), "total": billions(row["total"]), "dir": direction(row["total"]),
             "cumulative": billions(row["cumulative"]), "floors": [billions(row["floors"].get(floor)) for floor in FLOORS]}
            for row in reversed(sessions)]
    return {
        "chart": chart("ls-ngoai", "Khối ngoại mua bán ròng toàn thị trường", desc, labels, panels, tips),
        "total": billions(total), "total_abs": billions(total, signed=False), "dir": direction(total),
        "buy_days": buy_days, "sell_days": sell_days, "count": len(known), "floors": floor_sums, "rows": rows,
        "average": billions(total / len(known)),
    }


def breadth(days):
    """% mã tăng giá trên HOSE mỗi phiên (biểu đồ đường, vạch 50%) và bảng 10 phiên gần nhất."""
    sessions = [(day, hose_breadth(data), vnindex(data)) for day, data in days]
    known = [(day, row) for day, row, _ in sessions if row]
    if not known:
        return None
    labels = [_day(day) for day, _, _ in sessions]
    tips = []
    for day, row, (close, pct) in sessions:
        if not row:
            tips.append(f"{_day(day, True)} · chưa có số độ rộng")
            continue
        text = (f"{_day(day, True)} · {percent(row['pct'], 0, signed=False)} mã tăng giá trên HOSE "
                f"({row['up']} tăng, {row['down'] if row['down'] is not None else '?'} giảm, {row['total']} mã có giao dịch)")
        if pct is not None:
            text += f" · VN-Index {percent(pct)}"
        tips.append(text)
    pcts = [row["pct"] for _, row in known]
    average = sum(pcts) / len(pcts)
    above = sum(1 for value in pcts if value > 50)
    first, last = sessions[0][0], sessions[-1][0]
    desc = (f"Biểu đồ đường, {len(sessions)} phiên từ {_day(first)} đến {_day(last, True)}: phần trăm số mã có giao dịch "
            f"trên HOSE tăng giá mỗi phiên. Bình quân {percent(average, 0, signed=False)}, thấp nhất "
            f"{percent(min(pcts), 0, signed=False)}, cao nhất {percent(max(pcts), 0, signed=False)}. "
            f"{above} phiên trên mốc 50%.")
    panels = [{"kind": "line", "name": "% mã tăng giá trên HOSE", "values": [row["pct"] if row else None for _, row, _ in sessions],
               "ticks": (0, 25, 50, 75, 100), "suffix": "%", "reference": 50, "height": {"rong": 170, "hep": 150}}]
    table_rows = []
    for day, row, (close, pct) in reversed(sessions[-BREADTH_ROWS:]):
        if not row:
            continue
        table_rows.append({"day": _day(day, True), "up": row["up"], "down": row["down"], "flat": row["flat"],
                           "ceil": row["ceil"], "bottom": row["bottom"], "pct": percent(row["pct"], 0, signed=False),
                           "strong": row["pct"] > 50, "index": percent(pct), "index_dir": direction(pct)})
    return {
        "chart": chart("ls-do-rong", "Phần trăm mã tăng giá trên HOSE mỗi phiên", desc, labels, panels, tips),
        "average": percent(average, 0, signed=False), "above": above, "count": len(known), "rows": table_rows,
        "has_index": any(row["index"] for row in table_rows),
    }


def _ranks(scores):
    """{tên: hạng}, hạng 1 là thay đổi cao nhất. Bằng nhau thì xếp theo tên cho ổn định."""
    ordered = sorted(scores, key=lambda name: (-scores[name], name))
    return {name: place for place, name in enumerate(ordered, start=1)}


def sector_rotation(days):
    """Mỗi ngành: thay đổi 5 và 20 phiên (gộp lãi kép các thay đổi từng phiên, mỗi phiên đã là bình quân theo giá trị
    khớp lệnh), khối ngoại ròng 20 phiên, đường nhỏ, và hạng so với một tuần trước (5 phiên trước, cùng thước đo
    20 phiên). Xếp theo thay đổi 20 phiên."""
    recent = days[-MONTH:]
    previous = days[-(MONTH + WEEK):-WEEK] if len(days) >= 2 * WEEK else []
    daily = [sectors(data) for _, data in recent]
    names = list(dict.fromkeys(name for found in reversed(daily) for name in found))
    if not names:
        return None
    before = [sectors(data) for _, data in previous]
    rows = []
    for name in names:
        changes = [found[name][0] if name in found else None for found in daily]
        month = compound(changes)
        if month is None:
            continue
        nets = [found[name][1] for found in daily if name in found and found[name][1] is not None]
        path, level = [0.0], 1.0
        for change in changes:
            if change is not None:
                level *= 1 + change / 100
            path.append((level - 1) * 100)
        old = compound(found[name][0] if name in found else None for found in before) if before else None
        rows.append({"name": name, "week": compound(changes[-WEEK:]), "month": month, "old": old,
                     "net": sum(nets) if nets else None, "sessions": sum(1 for change in changes if change is not None),
                     "spark": sparkline(path)})
    if not rows:
        return None
    rows.sort(key=lambda row: (-row["month"], row["name"]))
    common = {row["name"]: row for row in rows if row["old"] is not None}
    now_rank = _ranks({name: row["month"] for name, row in common.items()})
    old_rank = _ranks({name: row["old"] for name, row in common.items()})
    for place, row in enumerate(rows, start=1):
        move = old_rank[row["name"]] - now_rank[row["name"]] if row["name"] in common and len(common) > 1 else None
        row.update(rank=place, move=move, trend=None, week_text=percent(row["week"]), week_dir=direction(row["week"]),
                   month_text=percent(row["month"]), month_dir=direction(row["month"]),
                   net_text=billions(row["net"]), net_dir=direction(row["net"]))
    rising = sorted((row for row in rows if row["move"] is not None and row["move"] >= MOVE_MIN),
                    key=lambda row: (-row["move"], row["rank"]))[:MOVERS]
    falling = sorted((row for row in rows if row["move"] is not None and row["move"] <= -MOVE_MIN),
                     key=lambda row: (row["move"], row["rank"]))[:MOVERS]
    for row in rising:
        row["trend"] = "up"
    for row in falling:
        row["trend"] = "down"
    return {"rows": rows, "rising": [row["name"] for row in rising], "falling": [row["name"] for row in falling],
            "compared": bool(common), "sessions": len(recent)}


def top_codes(days, count=TOP_CODES):
    """Mã khối ngoại mua ròng (gom) và bán ròng (xả) nhiều nhất trong kỳ, cộng ròng từng phiên, kèm số phiên mua ròng."""
    sums, buy_days, sessions = {}, {}, 0
    for _, data in days:
        codes = foreign_codes(data)
        if codes:
            sessions += 1
        for code, net in codes.items():
            sums[code] = sums.get(code, 0.0) + net
            buy_days[code] = buy_days.get(code, 0) + (net > 0)
    if not sums:
        return None
    buy = sorted((item for item in sums.items() if item[1] > 0), key=lambda item: (-item[1], item[0]))[:count]
    sell = sorted((item for item in sums.items() if item[1] < 0), key=lambda item: (item[1], item[0]))[:count]
    most = max([abs(net) for _, net in buy + sell], default=0) or 1

    def row(code, net):
        return {"code": code, "net": net, "net_text": billions(net), "dir": direction(net), "buy_days": buy_days[code],
                "w": max(round(abs(net) / most * 100, 1), 0.6)}

    return {"buy": [row(*item) for item in buy], "sell": [row(*item) for item in sell], "sessions": sessions}


def week_summary(days):
    """Tuần qua bằng số: 5 phiên gần nhất. Chữ viết sẵn để chép vào bài tuần (week_text)."""
    week = days[-WEEK:]
    if not week:
        return None
    summary = {"first": week[0][0], "last": week[-1][0], "count": len(week), "index": None, "foreign": None,
               "best": None, "worst": None, "breadth": None, "buy": None, "sell": None}
    indexes = [vnindex(data) for _, data in week]
    close = indexes[-1][0]
    change = compound(pct for _, pct in indexes) if all(pct is not None for _, pct in indexes) else None
    if change is None and close is not None and len(days) > len(week):
        before = vnindex(days[-len(week) - 1][1])[0]
        change = (close / before - 1) * 100 if before else None
    if close is not None or change is not None:
        summary["index"] = {"close": close, "change": change}
    totals = [foreign_total(data) for _, data in week]
    known = [value for value in totals if value is not None]
    if known:
        net = sum(known)
        summary["foreign"] = {"net": net, "buy_days": sum(1 for value in known if value > 0),
                              "sell_days": sum(1 for value in known if value < 0), "count": len(known)}
    daily = [sectors(data) for _, data in week]
    names = list(dict.fromkeys(name for found in daily for name in found))
    changes = {name: compound(found[name][0] if name in found else None for found in daily) for name in names}
    changes = {name: value for name, value in changes.items() if value is not None}
    if len(changes) >= 2:
        ordered = sorted(changes.items(), key=lambda item: (-item[1], item[0]))
        summary["best"], summary["worst"] = ordered[0], ordered[-1]
    pcts = [row["pct"] for row in (hose_breadth(data) for _, data in week) if row]
    if pcts:
        summary["breadth"] = {"average": sum(pcts) / len(pcts), "count": len(pcts)}
    codes = top_codes(week, 1)
    if codes:
        summary["buy"] = (codes["buy"][0]["code"], codes["buy"][0]["net"]) if codes["buy"] else None
        summary["sell"] = (codes["sell"][0]["code"], codes["sell"][0]["net"]) if codes["sell"] else None
    summary["lines"] = week_lines(summary)
    return summary


def _move_word(value):
    return "tăng" if value > 0 else "giảm" if value < 0 else "đứng yên"


def week_lines(summary):
    """Các dòng chữ của Tuần qua bằng số, không có mã màu, để chép thẳng vào bài."""
    count = summary["count"]
    lines = []
    index = summary["index"]
    if index:
        text = "VN-Index"
        if index["close"] is not None:
            text += f" đóng cửa {bieu_do.number_text(index['close'], 2)} điểm"
        if index["change"] is not None:
            word = _move_word(round(index["change"], 2))
            text += (", " if index["close"] is not None else " ") + (
                f"{word} {percent(abs(index['change']), signed=False)} sau {count} phiên" if word != "đứng yên"
                else f"đứng yên sau {count} phiên")
        lines.append(text + ".")
    foreign = summary["foreign"]
    if foreign:
        net = foreign["net"]
        verb = "mua ròng" if net > 0 else "bán ròng" if net < 0 else "mua bán cân bằng"
        amount = f" {billions(net, signed=False)} tỷ đồng" if net else ""
        lines.append(f"Khối ngoại {verb}{amount} trên cả ba sàn, {foreign['buy_days']} phiên mua ròng và "
                     f"{foreign['sell_days']} phiên bán ròng.")
    if summary["best"]:
        (best, up), (worst, down) = summary["best"], summary["worst"]
        lines.append(f"Nhóm ngành mạnh nhất: {plain(best)} ({percent(up)}). Yếu nhất: {plain(worst)} ({percent(down)}).")
    if summary["breadth"]:
        lines.append(f"Độ rộng HOSE: bình quân {percent(summary['breadth']['average'], 0, signed=False)} số mã có giao dịch "
                     "tăng giá mỗi phiên.")
    picks = []
    if summary["buy"]:
        picks.append(f"mua ròng nhiều nhất {summary['buy'][0]} ({billions(summary['buy'][1])} tỷ đồng)")
    if summary["sell"]:
        picks.append(f"bán ròng nhiều nhất {summary['sell'][0]} ({billions(summary['sell'][1])} tỷ đồng)")
    if picks:
        lines.append("Khối ngoại " + ", ".join(picks) + ".")
    return lines


def week_tiles(summary):
    """Các ô số của Tuần qua bằng số trên trang: nhãn, số chính, dòng phụ, hướng (tô màu số phụ)."""
    if not summary:
        return []
    tiles = []
    index = summary["index"]
    if index:
        tiles.append({"label": "VN-Index",
                      "value": bieu_do.number_text(index["close"], 2) if index["close"] is not None else percent(index["change"]),
                      "note": f"{percent(index['change'])} sau {summary['count']} phiên"
                      if index["close"] is not None and index["change"] is not None else "",
                      "dir": direction(index["change"])})
    foreign = summary["foreign"]
    if foreign:
        tiles.append({"label": "Khối ngoại ròng", "value": f"{billions(foreign['net'])} tỷ",
                      "note": f"{foreign['buy_days']} phiên mua ròng, {foreign['sell_days']} phiên bán ròng",
                      "dir": direction(foreign["net"]), "value_dir": True})
    if summary["best"]:
        (best, up), (worst, down) = summary["best"], summary["worst"]
        tiles.append({"label": "Nhóm ngành mạnh nhất", "value": best, "note": percent(up), "dir": direction(up), "name": True})
        tiles.append({"label": "Nhóm ngành yếu nhất", "value": worst, "note": percent(down), "dir": direction(down), "name": True})
    if summary["breadth"]:
        tiles.append({"label": "Độ rộng HOSE", "value": percent(summary["breadth"]["average"], 0, signed=False),
                      "note": "số mã tăng giá, bình quân mỗi phiên", "dir": "flat"})
    return tiles


def week_text(summary, url="hoangphucle.com/thi-truong/lich-su"):
    """Bản chữ trơn của Tuần qua bằng số (trang /thi-truong/lich-su.txt)."""
    if not summary:
        return "Chưa có dữ liệu. Máy chủ lưu số liệu toàn thị trường sau mỗi phiên, vài ngày nữa sẽ có.\n"
    first, last, count = summary["first"], summary["last"], summary["count"]
    span = _day(last, True) if first == last else f"{_day(first)} đến {_day(last, True)}"
    head = f"Tuần qua bằng số ({span}, {count} phiên)"
    body = [f"- {line}" for line in summary["lines"]] or ["- Các phiên này chưa có đủ số liệu."]
    return "\n".join([head, *body, "", f"Nguồn: {SOURCE}, số liệu lưu cuối mỗi phiên tại {url}."]) + "\n"


def view(days, window=DEFAULT_WINDOW):
    """Mọi thứ trang cần, từ các phiên đã lưu (từ cũ tới mới). Chưa có phiên nào thì None."""
    if not days:
        return None
    window = window_of(window)
    shown = days[-window:]
    week = week_summary(days)
    return {
        "window": window, "windows": WINDOWS, "count": len(shown), "short": len(shown) < window,
        "first": shown[0][0], "last": shown[-1][0], "stored": len(days),
        "foreign": foreign_flow(shown), "breadth": breadth(shown), "sectors": sector_rotation(days),
        "codes": top_codes(shown), "week": week, "week_text": week_text(week), "tiles": week_tiles(week),
    }


def text_page(pen, page):
    """Bản chữ cho curl: Tuần qua bằng số, rồi khối ngoại và độ rộng 10 phiên gần nhất."""
    if not page:
        return ban_chu.page(pen, "Thị trường theo ngày", [week_text(None).strip()], ("/thi-truong",))
    lines = week_text(page["week"]).strip().splitlines()
    lines = [pen.bold(lines[0]), *(wrap(line, ban_chu.WIDTH, "  ") for line in lines[1:-2]), ""]
    flow, width = page["foreign"], page["breadth"]
    if flow or width:
        rows = [["Phiên", "Khối ngoại (tỷ)", "Lũy kế", "% mã tăng HOSE"]]
        by_day = {row["day"]: row for row in (width["rows"] if width else [])}
        for row in (flow["rows"] if flow else [{"day": day, "total": "", "cumulative": ""} for day in by_day])[:BREADTH_ROWS]:
            rows.append([row["day"], row["total"], row["cumulative"], by_day.get(row["day"], {}).get("pct", "")])
        lines += ban_chu.table(rows, pen) + [""]
    codes = page["codes"]
    if codes:
        for title, items in (("Gom nhiều nhất", codes["buy"][:5]), ("Xả nhiều nhất", codes["sell"][:5])):
            if items:
                lines.append(f"{title} {page['count']} phiên: " + ", ".join(f"{item['code']} {item['net_text']}" for item in items))
        lines.append("")
    lines.append(pen.dim(f"Nguồn: {SOURCE}. Tỷ đồng. Số liệu để tự học, không phải lời khuyên đầu tư."))
    return ban_chu.page(pen, f"Thị trường theo ngày ({page['count']} phiên)", lines,
                        ("/thi-truong", "/thi-truong/lich-su.txt"))
