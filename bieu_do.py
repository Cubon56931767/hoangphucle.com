"""Biểu đồ vẽ từ số liệu ngay trong bài phân tích: khối ```bieu-do ... ``` thành SVG dựng sẵn trên máy chủ.

Khối gồm vài dòng thông tin dạng khoa: gia_tri, rồi bảng CSV (dòng đầu là tên cột):

    loai: duong                      (duong = biểu đồ đường, cot = biểu đồ cột)
    tieu_de: Lãi suất liên ngân hàng
    don_vi: %                        (không bắt buộc)
    nguon: NHNN
    Ngày;Qua đêm;1 tuần
    3/11;3,70;4,10
    4/11;4,20;4,30

Cách viết số do dấu ngăn cột quyết định, để không bao giờ phải đoán "1.740" là bao nhiêu:
- Ngăn cột bằng dấu chấm phẩy (;): số viết kiểu Việt Nam, 1.740,73 và 3,70 (dấu chấm ngăn hàng nghìn).
- Ngăn cột bằng dấu phẩy (,): số viết kiểu máy tính, 1740.73 và 3.70 (dấu chấm thập phân, không ngăn hàng nghìn).
Ô trống là thiếu số: đường bị ngắt ở đó, cột không vẽ.

Mỗi biểu đồ vẽ hai lần: bản rộng cho máy tính và bản hẹp cho điện thoại (CSS chỉ hiện một bản), để chữ trên trục
luôn đọc được. Màu theo lớp CSS pt-bd-s1 đến pt-bd-s4 (biến --bd-1 đến --bd-4, mỗi giao diện một bộ, xem
frontend/styles/pages/phan-tich-them.css). Thuộc tính stroke/fill viết sẵn trong SVG chỉ là màu dự phòng cho app
đọc tin không có CSS; CSS của trang luôn đè lên. Bảng màu lấy từ skill dataviz, đã chạy kiểm tra mù màu cho cả
nền sáng (#ffffff) và nền tối (#050805).
"""
import math
import re
from decimal import Decimal

from markupsafe import Markup, escape

KINDS = ("duong", "cot")
KEYS = ("loai", "tieu_de", "don_vi", "nguon")
REQUIRED = ("loai", "tieu_de", "nguon")
SERIES_MAX = 4
ROWS_MAX = {"duong": 80, "cot": 24}
BARS_MAX = 48  # Biểu đồ cột: số dòng nhân số chuỗi, để cột không mảnh như sợi chỉ trên điện thoại.
BLOCK_MAX = 8000
TITLE_MAX = 140
SOURCE_MAX = 200
UNIT_MAX = 24
LABEL_MAX = 24
NAME_MAX = 32
VALUE_MAX = 1e15
KEY_LINE = re.compile(r"([a-z_]+)\s*:(.*)")
NUMBER_DOT = re.compile(r"[+-]?\d+(?:\.\d+)?")
NUMBER_VN = re.compile(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
MINUS = "−"
# Màu dự phòng (bảng màu sáng). Trên trang, lớp CSS quyết định màu theo giao diện.
FALLBACK = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")

# Hai bản vẽ: rộng (máy tính, khung khoảng 700 điểm ảnh) và hẹp (điện thoại 390 điểm ảnh).
LAYOUTS = {
    "rong": {"width": 640, "height": 300, "font": 12, "ticks": 5, "markers": 24, "cap_labels": 12, "end_labels": True},
    "hep": {"width": 340, "height": 250, "font": 12, "ticks": 4, "markers": 12, "cap_labels": 6, "end_labels": False},
}
BAR_MAX = 24
BAR_GAP = 2
CHAR_WIDTH = 0.6  # Bề ngang trung bình một ký tự, tính theo cỡ chữ, để ước chừng chữ có chồng nhau không.

UI = {
    "vi": {"unit": "Đơn vị", "source": "Nguồn", "table": "Xem bảng số liệu", "legend": "Chú giải",
           "region": "Bảng số liệu của biểu đồ, cuộn ngang được", "duong": "Biểu đồ đường", "cot": "Biểu đồ cột",
           "rows": "mốc", "from": "từ", "to": "đến", "first": "đầu kỳ", "last": "cuối kỳ", "low": "thấp nhất",
           "high": "cao nhất", "error": "Biểu đồ chưa vẽ được."},
    "en": {"unit": "Unit", "source": "Source", "table": "Show data table", "legend": "Legend",
           "region": "Chart data table, scrolls sideways", "duong": "Line chart", "cot": "Bar chart",
           "rows": "points", "from": "from", "to": "to", "first": "first", "last": "last", "low": "low",
           "high": "high", "error": "Chart could not be drawn."},
}


class ChartError(ValueError):
    """Lỗi của một khối bieu-do, viết bằng tiếng Việt để agent đọc trong loi.txt là sửa được."""


# --- Đọc khối ---


def _number(cell, separator):
    """(giá trị, số chữ số thập phân) của một ô; ô không phải số thì (None, 0)."""
    text = cell.replace(MINUS, "-")
    if separator == ",":
        if not NUMBER_DOT.fullmatch(text):
            return None, 0
        places = len(text.split(".")[1]) if "." in text else 0
        value = float(text)
    else:
        if not NUMBER_VN.fullmatch(text):
            return None, 0
        places = len(text.split(",")[1]) if "," in text else 0
        value = float(text.replace(".", "").replace(",", "."))
    if not math.isfinite(value) or abs(value) > VALUE_MAX:
        return None, 0
    return value, places


def _rule(separator):
    if separator == ",":
        return ("Ngăn cột bằng dấu phẩy thì số viết dấu chấm thập phân, không có dấu ngăn hàng nghìn (ví dụ 1740.73). "
                "Muốn viết số kiểu Việt Nam (1.740,73) thì ngăn cột bằng dấu chấm phẩy (;).")
    return "Ngăn cột bằng dấu chấm phẩy thì số viết kiểu Việt Nam (ví dụ 1.740,73 hay 3,70)."


def parse(text):
    """Đọc và kiểm tra một khối. Trả dict thông tin biểu đồ; sai thì ném ChartError."""
    if len(text) > BLOCK_MAX:
        raise ChartError(f"Khối dài quá {BLOCK_MAX} ký tự.")
    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
    info, index = {}, 0
    while index < len(lines):
        line = lines[index]
        match = KEY_LINE.fullmatch(line) if line else None
        if line and not match:
            break
        index += 1
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key not in KEYS:
            raise ChartError(f'Dòng thông tin lạ "{key}". Chỉ dùng loai, tieu_de, don_vi và nguon.')
        if key in info:
            raise ChartError(f"Dòng {key} xuất hiện hai lần.")
        info[key] = value
    for key in REQUIRED:
        if not info.get(key):
            raise ChartError(f"Thiếu dòng {key}: ... ở đầu khối.")
    kind = info["loai"]
    if kind not in KINDS:
        raise ChartError("loai chỉ nhận duong (biểu đồ đường) hoặc cot (biểu đồ cột).")
    for key, limit in (("tieu_de", TITLE_MAX), ("nguon", SOURCE_MAX), ("don_vi", UNIT_MAX)):
        if len(info.get(key, "")) > limit:
            raise ChartError(f"{key} dài quá {limit} ký tự.")
    rows = [line for line in lines[index:] if line]
    if not rows:
        raise ChartError("Thiếu bảng số liệu: một dòng tên cột rồi các dòng số.")
    header = rows[0]
    separator = ";" if ";" in header else ","
    names = [cell.strip() for cell in header.split(separator)]
    series = names[1:]
    if not series:
        raise ChartError("Dòng tên cột cần ít nhất hai cột: cột nhãn (ví dụ Ngày) và một cột số.")
    if len(series) > SERIES_MAX:
        raise ChartError(f"Có {len(series)} chuỗi số, tối đa {SERIES_MAX}. Tách thành hai biểu đồ.")
    if any(not name for name in names):
        raise ChartError("Dòng tên cột có cột chưa đặt tên.")
    if len(set(series)) != len(series):
        raise ChartError("Hai cột số trùng tên.")
    if any(len(name) > NAME_MAX for name in names):
        raise ChartError(f"Tên cột tối đa {NAME_MAX} ký tự.")
    data = rows[1:]
    if not data:
        raise ChartError("Chưa có dòng số liệu nào dưới dòng tên cột.")
    if kind == "duong" and len(data) < 2:
        raise ChartError("Biểu đồ đường cần ít nhất 2 dòng số liệu. Một con số thì viết thẳng trong bài.")
    if len(data) > ROWS_MAX[kind]:
        raise ChartError(f"Có {len(data)} dòng số liệu, biểu đồ {'đường' if kind == 'duong' else 'cột'} "
                         f"tối đa {ROWS_MAX[kind]} dòng.")
    if kind == "cot" and len(data) * len(series) > BARS_MAX:
        raise ChartError(f"Biểu đồ cột có {len(data) * len(series)} cột, tối đa {BARS_MAX} "
                         "(số dòng nhân số chuỗi). Bớt dòng hay bớt chuỗi.")
    parsed, places = [], [0] * len(series)
    for number, row in enumerate(data, start=1):
        cells = [cell.strip() for cell in row.split(separator)]
        if len(cells) != len(names):
            hint = " Số có dấu phẩy thập phân (3,70) thì ngăn cột bằng dấu chấm phẩy (;)." if separator == "," else ""
            raise ChartError(f'Dòng số liệu {number} ("{row[:40]}") có {len(cells)} cột, '
                             f"dòng tên cột có {len(names)} cột.{hint}")
        label = cells[0]
        if not label:
            raise ChartError(f"Dòng số liệu {number} thiếu nhãn ở cột đầu.")
        if len(label) > LABEL_MAX:
            raise ChartError(f"Nhãn ở dòng số liệu {number} dài quá {LABEL_MAX} ký tự.")
        values = []
        for column, cell in enumerate(cells[1:]):
            if not cell:
                values.append(None)
                continue
            value, digits = _number(cell, separator)
            if value is None:
                raise ChartError(f'Dòng số liệu {number}, cột "{series[column]}": "{cell[:20]}" không phải số. '
                                 f"Chỉ ghi số, đơn vị để ở dòng don_vi. {_rule(separator)}")
            values.append(value)
            places[column] = max(places[column], digits)
        parsed.append((label, values))
    for column, name in enumerate(series):
        if all(values[column] is None for _, values in parsed):
            raise ChartError(f'Cột "{name}" không có số nào.')
    return {"kind": kind, "title": info["tieu_de"], "unit": info.get("don_vi", ""), "source": info["nguon"],
            "x_name": names[0], "series": series, "rows": parsed, "places": places}


# --- Số và thang đo ---


def number_text(value, places, lang="vi"):
    """1740.73 thành "1.740,73" (tiếng Việt) hay "1,740.73" (tiếng Anh). Số âm dùng dấu trừ thật (U+2212)."""
    text = f"{abs(value):,.{places}f}"
    if lang != "en":
        text = text.replace(",", " ").replace(".", ",").replace(" ", ".")
    negative = value < 0 and round(abs(value), places) != 0
    return (MINUS if negative else "") + text


def ticks(low, high, count):
    """Các vạch tròn số phủ hết [low, high], khoảng 1, 2, 2,5 hay 5 nhân lũy thừa của 10. Trả (vạch, số thập phân)."""
    if low == high:
        pad = abs(low) * 0.1 or 1
        low, high = low - pad, high + pad
    raw = (high - low) / count
    power = 10 ** math.floor(math.log10(raw))
    step = next(factor * power for factor in (1, 2, 2.5, 5, 10) if raw <= factor * power * (1 + 1e-9))
    start = math.floor(low / step + 1e-9) * step
    end = math.ceil(high / step - 1e-9) * step
    values = [round(start + index * step, 10) for index in range(int(round((end - start) / step)) + 1)]
    places = max(0, -Decimal(str(round(step, 10))).normalize().as_tuple().exponent)
    return values, places


def _width(text, font):
    return len(text) * font * CHAR_WIDTH


def _shown_labels(labels, spacing, font):
    """Chỉ số các nhãn trục ngang được in, cách đều nhau, không chồng lên nhau; luôn giữ nhãn đầu, cố giữ nhãn cuối."""
    count = len(labels)
    if count <= 1:
        return list(range(count))
    widest = max(_width(label, font) for label in labels) + 8
    step = max(1, math.ceil(widest / spacing)) if spacing > 0 else count
    shown = list(range(0, count, step))
    if shown[-1] != count - 1:
        if (count - 1 - shown[-1]) * spacing >= widest:
            shown.append(count - 1)
        elif len(shown) > 1:
            shown[-1] = count - 1
    return shown


# --- Vẽ SVG ---


def _f(value):
    """Toạ độ gọn: một chữ số thập phân là đủ mịn."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _bar_path(x, width, top, bottom, down):
    """Cột bo 4 điểm ảnh ở đầu số liệu, vuông ở đường gốc. down: cột âm, bo ở dưới."""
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


def _unit(chart):
    """Đơn vị viết sau số: "%" và "‰" đi liền số (4,50%), đơn vị khác cách một khoảng (412,5 tỷ đồng)."""
    unit = chart["unit"]
    return "" if not unit else unit if unit[0] in "%‰" else f" {unit}"


def _tooltip(chart, row, lang):
    label, values = chart["rows"][row]
    unit = _unit(chart)
    parts = [f"{name}: {number_text(value, chart['places'][column], lang)}{unit}"
             for column, (name, value) in enumerate(zip(chart["series"], values)) if value is not None]
    return f"{label} · " + "; ".join(parts)


def describe(chart, lang="vi"):
    """Một đoạn chữ tóm tắt biểu đồ cho trình đọc màn hình."""
    ui = UI[lang]
    rows = chart["rows"]
    unit = _unit(chart)
    parts = [f"{ui[chart['kind']]}, {len(rows)} {ui['rows']} {ui['from']} {rows[0][0]} {ui['to']} {rows[-1][0]}."]
    for column, name in enumerate(chart["series"]):
        present = [values[column] for _, values in rows if values[column] is not None]
        places = chart["places"][column]
        say = lambda value: number_text(value, places, lang) + unit  # noqa: E731
        parts.append(f"{name}: {ui['first']} {say(present[0])}, {ui['last']} {say(present[-1])}, "
                     f"{ui['low']} {say(min(present))}, {ui['high']} {say(max(present))}.")
    return " ".join(parts)


def svg(chart, layout, ident, lang="vi"):
    """Một bản vẽ (rộng hay hẹp) của biểu đồ, dạng chuỗi SVG đã thoát ký tự."""
    spec = LAYOUTS[layout]
    width, height, font = spec["width"], spec["height"], spec["font"]
    kind, rows, series = chart["kind"], chart["rows"], chart["series"]
    count = len(rows)
    present = [value for _, values in rows for value in values if value is not None]
    low, high = min(present), max(present)
    if kind == "cot":
        low, high = min(low, 0), max(high, 0)
    tick_values, tick_places = ticks(low, high, spec["ticks"])
    low, high = tick_values[0], tick_values[-1]
    tick_text = [number_text(value, tick_places, lang) for value in tick_values]

    left = max(_width(text, font) for text in tick_text) + 10
    top = font + 14
    bottom = font * 2 + 18
    right = 14.0
    labels = [label for label, _ in rows]
    if kind == "duong":
        right = max(right, _width(labels[-1], font) / 2 + 4)
    plot_bottom = height - bottom

    def y_of(value):
        return plot_bottom - (value - low) / (high - low) * (plot_bottom - top)

    # Nhãn số ở cuối mỗi đường (chỉ bản rộng). Hai nhãn sát nhau thì bỏ hết, để chú giải và bảng số gánh phần đó.
    end_labels = []
    if kind == "duong" and spec["end_labels"] and all(value is not None for value in rows[-1][1]):
        end_labels = [(y_of(rows[-1][1][column]), number_text(rows[-1][1][column], chart["places"][column], lang))
                      for column in range(len(series))]
        spots = sorted(y for y, _ in end_labels)
        if any(later - earlier < font + 2 for earlier, later in zip(spots, spots[1:])):
            end_labels = []
        else:
            right = max(right, max(_width(text, font) for _, text in end_labels) + 16)
    plot_right = width - right
    plot_width = plot_right - left

    if kind == "duong":
        spacing = plot_width / (count - 1) if count > 1 else plot_width
        xs = [left + index * spacing for index in range(count)] if count > 1 else [left + plot_width / 2]
    else:
        spacing = plot_width / count
        xs = [left + spacing * (index + 0.5) for index in range(count)]

    out = [f'<svg class="pt-bd-svg pt-bd-{layout}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
           f'role="img" aria-labelledby="{ident}-t {ident}-d" font-size="{font}">',
           f'<title id="{ident}-t">{escape(chart["title"])}</title>',
           f'<desc id="{ident}-d">{escape(describe(chart, lang))}</desc>']
    # Lưới ngang mảnh, chữ số trục dọc canh phải sát lưới.
    for value, text in zip(tick_values, tick_text):
        y = _f(y_of(value))
        name = "pt-bd-goc" if value == 0 or (value == low and low > 0) else "pt-bd-luoi"
        out.append(f'<line class="{name}" x1="{_f(left)}" x2="{_f(plot_right)}" y1="{y}" y2="{y}" stroke="#e1e0d9"/>')
        out.append(f'<text class="pt-bd-truc" x="{_f(left - 8)}" y="{_f(y_of(value) + font * 0.35)}" '
                   f'text-anchor="end">{escape(text)}</text>')
    if chart["unit"]:
        out.append(f'<text class="pt-bd-truc pt-bd-ten-truc" x="0" y="{font}">{escape(chart["unit"])}</text>')
    # Nhãn trục ngang: in cách quãng cho khỏi chồng nhau; tên cột nhãn (ví dụ "Ngày") ở góc dưới bên phải.
    label_y = plot_bottom + font + 8
    for index in _shown_labels(labels, spacing, font):
        out.append(f'<text class="pt-bd-truc" x="{_f(xs[index])}" y="{_f(label_y)}" '
                   f'text-anchor="middle">{escape(labels[index])}</text>')
    out.append(f'<text class="pt-bd-truc pt-bd-ten-truc" x="{_f(plot_right)}" y="{_f(height - 4)}" '
               f'text-anchor="end">{escape(chart["x_name"])}</text>')

    if kind == "duong":
        for column in range(len(series)):
            path, pen = [], "M"
            for index, (_, values) in enumerate(rows):
                if values[column] is None:
                    pen = "M"
                    continue
                path.append(f"{pen}{_f(xs[index])},{_f(y_of(values[column]))}")
                pen = "L"
            out.append(f'<path class="pt-bd-duong pt-bd-s{column + 1}" d="{"".join(path)}" fill="none" '
                       f'stroke="{FALLBACK[column]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
        for column in range(len(series)):
            points = [index for index, (_, values) in enumerate(rows) if values[column] is not None]
            # Ít điểm thì chấm mọi điểm; nhiều điểm thì chỉ chấm điểm cuối, cho đường khỏi rối.
            for index in points if count <= spec["markers"] else points[-1:]:
                out.append(f'<circle class="pt-bd-diem pt-bd-s{column + 1}" cx="{_f(xs[index])}" '
                           f'cy="{_f(y_of(rows[index][1][column]))}" r="4" fill="{FALLBACK[column]}"/>')
        for y, text in end_labels:
            out.append(f'<text class="pt-bd-nhan" x="{_f(plot_right + 9)}" y="{_f(y + font * 0.35)}">{escape(text)}</text>')
    else:
        zero = y_of(0)
        group = min(spacing * 0.72, len(series) * BAR_MAX + (len(series) - 1) * BAR_GAP)
        bar = min(BAR_MAX, (group - (len(series) - 1) * BAR_GAP) / len(series))
        group = bar * len(series) + (len(series) - 1) * BAR_GAP
        caps = len(series) == 1 and count <= spec["cap_labels"]
        for index, (_, values) in enumerate(rows):
            for column, value in enumerate(values):
                if value is None:
                    continue
                x = xs[index] - group / 2 + column * (bar + BAR_GAP)
                y = y_of(value)
                down = value < 0
                top_edge, bottom_edge = (zero, y) if down else (y, zero)
                if bottom_edge - top_edge < 0.5:
                    continue  # Giá trị 0: không vẽ cột.
                out.append(f'<path class="pt-bd-cot pt-bd-s{column + 1}" '
                           f'd="{_bar_path(x, bar, top_edge, bottom_edge, down)}" fill="{FALLBACK[column]}"/>')
                if caps:
                    text_y = y + font + 4 if down else y - 6
                    out.append(f'<text class="pt-bd-nhan" x="{_f(x + bar / 2)}" y="{_f(text_y)}" text-anchor="middle">'
                               f'{escape(number_text(value, chart["places"][column], lang))}</text>')

    # Vùng rê chuột: mỗi mốc một dải dọc trong suốt, có title là mọi số của mốc đó (trình duyệt tự hiện khi rê).
    band = spacing if count > 1 or kind == "cot" else plot_width
    for index in range(count):
        x0 = max(left, xs[index] - band / 2)
        x1 = min(plot_right, xs[index] + band / 2)
        out.append(f'<g class="pt-bd-vung"><title>{escape(_tooltip(chart, index, lang))}</title>'
                   f'<rect x="{_f(x0)}" y="{_f(top)}" width="{_f(x1 - x0)}" height="{_f(plot_bottom - top)}" '
                   f'fill="transparent"/>'
                   + (f'<line x1="{_f(xs[index])}" x2="{_f(xs[index])}" y1="{_f(top)}" y2="{_f(plot_bottom)}"/>'
                      if kind == "duong" else "")
                   + "</g>")
    out.append("</svg>")
    return "".join(out)


def table(chart, lang="vi"):
    ui = UI[lang]
    unit = f" ({chart['unit']})" if chart["unit"] else ""
    head = "".join(f'<th class="so">{escape(name)}</th>' for name in chart["series"])
    body = "".join(
        f"<tr><td>{escape(label)}</td>"
        + "".join(f'<td class="so">{"" if value is None else escape(number_text(value, chart["places"][column], lang))}</td>'
                  for column, value in enumerate(values))
        + "</tr>"
        for label, values in chart["rows"]
    )
    return (f'<details class="pt-bd-so-lieu"><summary>{ui["table"]}</summary>'
            f'<div class="bang-cuon" tabindex="0" role="region" aria-label="{ui["region"]}"><table>'
            f'<thead><tr><th>{escape(chart["x_name"])}</th>{head}</tr></thead><tbody>{body}</tbody></table></div></details>')


def figure(chart, number, lang="vi"):
    """Khung hình hoàn chỉnh: tiêu đề và nguồn, chú giải (từ 2 chuỗi), hai bản vẽ, bảng số liệu gập lại."""
    ui = UI[lang if lang in UI else "vi"]
    lang = lang if lang in UI else "vi"
    meta = []
    if chart["unit"]:
        meta.append(f"{ui['unit']}: {chart['unit']}.")
    meta.append(f"{ui['source']}: {chart['source']}.")
    legend = ""
    if len(chart["series"]) > 1:
        items = "".join(f'<li><span class="pt-bd-mau pt-bd-s{column + 1}" aria-hidden="true"></span>{escape(name)}</li>'
                        for column, name in enumerate(chart["series"]))
        legend = f'<ul class="pt-bd-chu-giai" aria-label="{ui["legend"]}">{items}</ul>'
    drawings = "".join(svg(chart, layout, f"pt-bd-{number}-{layout}", lang) for layout in LAYOUTS)
    return Markup(
        f'<figure class="pt-hinh pt-bieu-do pt-bd-loai-{chart["kind"]}">'
        f'<figcaption><span class="pt-bd-tieu-de">{escape(chart["title"])}</span> '
        f'<span class="pt-bd-phu">{escape(" ".join(meta))}</span></figcaption>'
        f'<div class="pt-bd-khung">{legend}{drawings}</div>{table(chart, lang)}</figure>\n'
    )


def error_box(message, source, lang="vi"):
    """Khối sai trong bản nháp: hộp báo lỗi đỏ (chỉ chủ trang thấy) và nguyên văn khối bên dưới."""
    return Markup(f'<div class="pt-bd-loi" role="alert"><p><strong>{UI[lang if lang in UI else "vi"]["error"]}</strong> '
                  f'{escape(message)}</p><pre><code>{escape(source)}</code></pre></div>\n')
