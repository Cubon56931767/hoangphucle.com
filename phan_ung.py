"""Thị trường phản ứng thế nào sau sự kiện (/lich/phan-ung): nghiên cứu sự kiện tự động trên giá đóng cửa.

Với mỗi lần Fed công bố lãi suất (FOMC) và mỗi lần Việt Nam công bố CPI đã qua (danh sách đã đối chiếu nguồn
trong phan_ung_su_kien.py), lấy giá đóng cửa VN-Index và VN30 từ phiên -5 tới phiên +5 quanh phiên phản ứng (phiên 0),
tính lãi lỗ cộng dồn so với giá đóng cửa phiên -1 (phiên ngay trước khi có tin). Rồi gộp các lần lại: trung bình,
trung vị, khoảng giữa 50% số lần (phân vị 25 tới 75), tỷ lệ số lần tăng, và so với một khoảng bất kỳ cùng độ dài.

Phiên phản ứng (phiên 0):
- Fed: thông cáo ra 14 giờ giờ Washington, tức 1 hay 2 giờ sáng hôm sau ở Việt Nam (hai kỳ bất thường 3/2020 cũng
  ra sau giờ đóng cửa ở Việt Nam). Nên phiên 0 là phiên đầu tiên SAU ngày công bố ở Mỹ.
- CPI: phiên 0 là ngày Cục Thống kê đăng số liệu nếu hôm đó có phiên và số liệu lên trước 14:30 (lúc khớp lệnh liên
  tục đóng). Đăng vào ngày nghỉ hay từ 14:30 trở đi thì phiên 0 là phiên kế tiếp.

Giá: dchart của VNDirect (co_phieu.HISTORY_URL, cùng nguồn trang cổ phiếu dùng), lấy từ 2017, khoảng 9 năm.
Chỉ máy chủ gọi, giữ trong bộ nhớ, mỗi ngày (giờ Việt Nam) lấy lại và tính lại một lần. MARKET_ENABLED=0 thì không
gọi mạng. Tỷ giá USD/VND: dchart không có chuỗi này (đã thử USDVND và vài tên khác ngày 16/11/2026), nên chưa tính.

Đây là thống kê mô tả. Cùng tuần còn nhiều tin khác, nên không nói được sự kiện gây ra biến động.
"""
import logging
import math
import os
import threading
import time
from bisect import bisect_left, bisect_right
from datetime import date, datetime, timezone

from markupsafe import Markup, escape

import co_phieu
import phan_ung_su_kien as su_kien
from bieu_do import number_text, ticks

log = logging.getLogger("site.phan_ung")

BEFORE = 5
AFTER = 5
DAYS = tuple(range(-BEFORE, AFTER + 1))
CLOSE_CUTOFF = "14:30"  # Sau giờ này, khớp lệnh liên tục ở HOSE đã đóng.
INDICES = (("VNINDEX", "VN-Index"), ("VN30", "VN30"))
MAIN = "VNINDEX"
PRICES_FROM = date(2017, 1, 1)
RECENT = 10
FAIL_RETRY = 5 * 60
MIN_SESSIONS = 300  # Ít hơn chừng này phiên thì coi như dữ liệu hỏng.
STRONG_T = 2.0
MINUS = "−"

KINDS = {
    "fomc": {"title": "Fed công bố lãi suất (FOMC)", "short": "Fed họp", "anchor": "fomc",
             "plural": "Các lần Fed họp trước"},
    "cpi": {"title": "Việt Nam công bố CPI", "short": "Công bố CPI", "anchor": "cpi",
            "plural": "Các lần công bố CPI trước"},
}
OUTCOMES = (("tang", "Fed tăng lãi suất"), ("giu", "Fed giữ nguyên"), ("giam", "Fed giảm lãi suất"))
SOURCES = {"fed": su_kien.FED_CALENDAR, "fed_rates": su_kien.FED_RATES, "nso": su_kien.NSO,
           "nso_rule": su_kien.NSO_RULE_2024}


# --- Sự kiện ---


def _day(text):
    return date.fromisoformat(text)


def outcome(change):
    return "tang" if change > 0 else "giam" if change < 0 else "giu"


def decision_text(change):
    if change == 0:
        return "Giữ nguyên lãi suất"
    size = number_text(abs(change) / 100, 2)
    return f"{'Tăng' if change > 0 else 'Giảm'} {size} điểm %"


def fomc_events():
    """Mỗi lần Fed công bố một dòng. after=True: phiên 0 là phiên đầu tiên sau ngày công bố ở Mỹ."""
    return [{"kind": "fomc", "key": text, "when": _day(text), "after": True, "change": change,
             "outcome": outcome(change), "unscheduled": text in su_kien.BAT_THUONG,
             "label": f"{_day(text):%d/%m/%Y}", "detail": decision_text(change)}
            for text, change in su_kien.FOMC]


def cpi_events():
    """Mỗi lần công bố CPI một dòng. Đăng từ 14:30 trở đi thì phiên 0 là phiên kế tiếp."""
    events = []
    for month, posted, clock in su_kien.CPI:
        year, number = month.split("-")
        events.append({"kind": "cpi", "key": month, "when": _day(posted), "after": clock >= CLOSE_CUTOFF,
                       "clock": clock, "change": None, "outcome": "", "unscheduled": False,
                       "label": f"CPI tháng {int(number)}/{year}",
                       "detail": f"Đăng {_day(posted):%d/%m/%Y} lúc {int(clock[:2])} giờ {clock[3:]}"})
    return events


def events_of(kind):
    return fomc_events() if kind == "fomc" else cpi_events()


# --- Tính toán (hàm thuần, kiểm thử bằng chuỗi giá giả) ---


def day0_index(days, when, after):
    """Chỉ số phiên phản ứng trong danh sách ngày giao dịch (đã sắp xếp). Không có (tin chưa có phiên) thì None."""
    index = bisect_right(days, when) if after else bisect_left(days, when)
    return index if index < len(days) else None


def event_path(closes, index):
    """Lãi lỗ cộng dồn từ phiên -5 tới +5 so với giá đóng cửa phiên -1. Phiên chưa có thì None.
    Thiếu phiên trước sự kiện (đầu chuỗi giá) thì trả None cả đường."""
    if index is None or index - BEFORE < 0:
        return None
    base = closes[index - 1]
    return [closes[index + day] / base - 1 if index + day < len(closes) else None for day in DAYS]


def at(path, day):
    return path[DAYS.index(day)] if path is not None else None


def percentile(values, share):
    """Phân vị kiểu nội suy tuyến tính (như numpy mặc định). share từ 0 tới 1."""
    ordered = sorted(values)
    if not ordered:
        return None
    spot = (len(ordered) - 1) * share
    low = math.floor(spot)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (spot - low)


def mean(values):
    return sum(values) / len(values) if values else None


def stdev(values):
    if len(values) < 2:
        return None
    middle = mean(values)
    return math.sqrt(sum((value - middle) ** 2 for value in values) / (len(values) - 1))


def window_stats(values):
    """Trung bình, trung vị, số lần tăng của một khoảng (ví dụ phiên 0 đến +5) qua các lần."""
    if not values:
        return None
    ups = sum(1 for value in values if value > 0)
    return {"n": len(values), "mean": mean(values), "median": percentile(values, 0.5), "ups": ups,
            "hit": ups / len(values), "sd": stdev(values)}


def baseline(closes):
    """Mọi phiên t trong lịch sử, coi như phiên 0: đường trung bình và các khoảng 0 đến +1, 0 đến +5."""
    starts = range(BEFORE, len(closes) - AFTER)
    if not starts:
        return None
    path = [mean([closes[t + day] / closes[t - 1] - 1 for t in starts]) for day in DAYS]
    return {"path": path,
            "r1": window_stats([closes[t + 1] / closes[t - 1] - 1 for t in starts]),
            "r5": window_stats([closes[t + AFTER] / closes[t - 1] - 1 for t in starts])}


def compare(event, normal):
    """Chênh lệch trung bình giữa các lần có tin và mọi phiên, kèm t thô: chênh lệch chia sai số chuẩn của
    trung bình các lần có tin (độ lệch chuẩn chia căn số lần)."""
    if not event or not normal:
        return None
    difference = event["mean"] - normal["mean"]
    error = event["sd"] / math.sqrt(event["n"]) if event["sd"] else None
    return {"diff": difference, "t": difference / error if error else None}


def study(rows, events):
    """Nghiên cứu sự kiện trên một chuỗi giá [(ngày, giá đóng cửa, ...)] đã sắp xếp theo ngày."""
    days = [row[0] for row in rows]
    closes = [row[1] for row in rows]
    found = []
    for event in events:
        index = day0_index(days, event["when"], event["after"])
        path = event_path(closes, index)
        if path is None:
            continue
        found.append({**event, "day0": days[index], "path": path, "complete": path[-1] is not None,
                      "r0": at(path, 0), "r1": at(path, 1), "r5": at(path, AFTER)})
    used = [item for item in found if item["complete"]]
    paths = [item["path"] for item in used]
    normal = baseline(closes)
    result = {"n": len(used), "events": found, "normal": normal, "first": used[0]["day0"] if used else None,
              "last": used[-1]["day0"] if used else None, "prices_to": days[-1] if days else None}
    if not paths:
        return result
    columns = list(zip(*paths))
    result.update({
        "mean": [mean(column) for column in columns],
        "median": [percentile(column, 0.5) for column in columns],
        "p25": [percentile(column, 0.25) for column in columns],
        "p75": [percentile(column, 0.75) for column in columns],
        "r0": window_stats([item["r0"] for item in used]),
        "r1": window_stats([item["r1"] for item in used]),
        "r5": window_stats([item["r5"] for item in used]),
    })
    result["vs1"] = compare(result["r1"], normal and normal["r1"])
    result["vs5"] = compare(result["r5"], normal and normal["r5"])
    return result


def split_by_outcome(found):
    """FOMC theo kết quả (tăng, giữ, giảm), chỉ các kỳ họp theo lịch, có đủ phiên."""
    groups = []
    for key, name in OUTCOMES:
        chosen = [item for item in found if item["complete"] and not item["unscheduled"] and item["outcome"] == key]
        groups.append({"key": key, "name": name, "r1": window_stats([item["r1"] for item in chosen]),
                       "r5": window_stats([item["r5"] for item in chosen])})
    return groups


def analyse(series):
    """series: {mã chỉ số: [(ngày, giá đóng cửa, ...)]}. Trả kết quả cho từng loại sự kiện, từng chỉ số."""
    result = {}
    for kind in KINDS:
        events = events_of(kind)
        if kind == "fomc":
            scheduled = [event for event in events if not event["unscheduled"]]
        else:
            scheduled = events
        per_index = {}
        for code, _ in INDICES:
            rows = series.get(code)
            if not rows:
                continue
            main = study(rows, scheduled)
            main["all"] = study(rows, events)["events"]  # Kể cả kỳ bất thường, cho bảng các lần gần nhất.
            if kind == "fomc":
                main["split"] = split_by_outcome(main["all"])
            per_index[code] = main
        result[kind] = per_index
    return result


# --- Chữ và số cho trang ---


def pct(value, places=1):
    """0,0123 thành "+1,2%"; số âm dùng dấu trừ thật."""
    if value is None:
        return ""
    shown = round(value * 100, places)
    return ("+" if shown > 0 else "") + number_text(value * 100, places) + "%"


def direction(value):
    return "" if value is None else "pu-tang" if round(value * 100, 1) > 0 else "pu-giam" if round(value * 100, 1) < 0 else ""


def day_label(day):
    return "0" if day == 0 else f"+{day}" if day > 0 else f"{MINUS}{-day}"


def note(kind, data):
    """Câu ngắn cho trang Lịch, cạnh sự kiện sắp tới."""
    main = (data or {}).get(kind, {}).get(MAIN)
    if not main or not main.get("r5"):
        return ""
    stats = main["r5"]
    return (f"{KINDS[kind]['plural']}, 5 phiên sau đó VN-Index trung bình {pct(stats['mean'])} "
            f"(tăng {stats['ups']}/{stats['n']} lần).")


def verdict(comparison):
    if not comparison or comparison["t"] is None:
        return ""
    if abs(comparison["t"]) >= STRONG_T:
        return ("Chênh lệch khá lớn so với độ dao động thường ngày (t từ 2 trở lên), nhưng vẫn chỉ là chuyện đã qua "
                "và có thể do tin khác trong cùng tuần.")
    return ("Chênh lệch nhỏ so với độ dao động thường ngày (t dưới 2): khó nói những lần có tin khác một tuần "
            "bất kỳ.")


def stats_table(kind, data):
    """Bảng số: mỗi dòng một chỉ tiêu, mỗi cột một chỉ số (VN-Index, VN30)."""
    columns = [(code, name, data[kind][code]) for code, name in INDICES if code in data.get(kind, {})]
    if not columns:
        return None

    def cells(pick):
        return [pick(study_) for _, _, study_ in columns]

    def hit(stats):
        return f"{stats['ups']}/{stats['n']} ({number_text(stats['hit'] * 100, 0)}%)" if stats else ""

    def t_text(comparison):
        return number_text(comparison["t"], 1) if comparison and comparison["t"] is not None else ""

    rows = [
        ("Số lần có đủ 11 phiên", cells(lambda s: str(s["n"])), ""),
        ("Phiên 0, trung bình", cells(lambda s: pct(s.get("r0") and s["r0"]["mean"], 2)), ""),
        ("Phiên 0 đến +1, trung bình", cells(lambda s: pct(s.get("r1") and s["r1"]["mean"], 2)), ""),
        ("Phiên 0 đến +1, trung vị", cells(lambda s: pct(s.get("r1") and s["r1"]["median"], 2)), ""),
        ("Phiên 0 đến +1, số lần tăng", cells(lambda s: hit(s.get("r1"))), ""),
        ("Phiên 0 đến +5, trung bình", cells(lambda s: pct(s.get("r5") and s["r5"]["mean"], 2)), "pu-dam"),
        ("Phiên 0 đến +5, trung vị", cells(lambda s: pct(s.get("r5") and s["r5"]["median"], 2)), ""),
        ("Phiên 0 đến +5, số lần tăng", cells(lambda s: hit(s.get("r5"))), ""),
        ("Mọi khoảng 6 phiên, trung bình", cells(lambda s: pct(s["normal"] and s["normal"]["r5"]["mean"], 2)), ""),
        ("Mọi khoảng 6 phiên, số lần tăng",
         cells(lambda s: f"{number_text(s['normal']['r5']['hit'] * 100, 0)}%" if s["normal"] else ""), ""),
        ("Chênh lệch 0 đến +5 so với mọi khoảng", cells(lambda s: pct(s.get("vs5") and s["vs5"]["diff"], 2)), ""),
        ("t thô của chênh lệch", cells(lambda s: t_text(s.get("vs5"))), ""),
    ]
    return {"heads": [name for _, name, _ in columns], "rows": rows}


def recent_rows(found, limit=RECENT):
    rows = []
    for item in reversed(found[-limit:]):
        rows.append({
            "label": item["label"], "detail": item["detail"], "unscheduled": item["unscheduled"],
            "day0": f"{item['day0']:%d/%m/%Y}",
            "cells": [(pct(item[key], 2) if item[key] is not None else "chưa đủ phiên", direction(item[key]))
                      for key in ("r0", "r1", "r5")],
        })
    return rows


def split_rows(groups):
    rows = []
    for group in groups:
        r1, r5 = group["r1"], group["r5"]
        if not r5:
            rows.append({"name": group["name"], "n": 0, "cells": []})
            continue
        rows.append({"name": group["name"], "n": r5["n"],
                     "cells": [pct(r1["mean"], 2), pct(r5["mean"], 2), pct(r5["median"], 2), f"{r5['ups']}/{r5['n']}"]})
    return rows


# --- Biểu đồ SVG dựng sẵn ---

LAYOUTS = {
    "rong": {"width": 640, "height": 300, "font": 12, "ticks": 5, "end_label": True, "axis": "Phiên, so với lúc có tin"},
    "hep": {"width": 340, "height": 260, "font": 12, "ticks": 4, "end_label": False, "axis": "Phiên"},
}
CHAR_WIDTH = 0.6
FALLBACK_LINE = "#2a78d6"


def _f(value):
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _points(xs, values, y_of):
    return " ".join(f"{_f(x)},{_f(y_of(value))}" for x, value in zip(xs, values))


def describe(name, kind, study_):
    mean_ = study_["mean"]
    return (f"Biểu đồ đường: {name} quanh {study_['n']} lần {KINDS[kind]['short'].lower()}, từ phiên {MINUS}5 tới +5, "
            f"so với giá đóng cửa phiên {MINUS}1. Trung bình ở phiên 0 là {pct(mean_[DAYS.index(0)], 2)}, "
            f"ở phiên +5 là {pct(mean_[-1], 2)}. Một nửa số lần, phiên +5 nằm trong khoảng "
            f"{pct(study_['p25'][-1], 1)} đến {pct(study_['p75'][-1], 1)}.")


def svg(kind, study_, layout, name="VN-Index"):
    spec = LAYOUTS[layout]
    width, height, font = spec["width"], spec["height"], spec["font"]
    normal = study_["normal"]["path"] if study_.get("normal") else None
    shown = study_["mean"] + study_["p25"] + study_["p75"] + (normal or []) + [0.0]
    tick_values, places = ticks(min(shown) * 100, max(shown) * 100, spec["ticks"])
    low, high = tick_values[0], tick_values[-1]
    tick_text = [(("+" if value > 0 else "") + number_text(value, places) + "%") for value in tick_values]
    left = max(len(text) for text in tick_text) * font * CHAR_WIDTH + 12
    top, bottom = font + 14, font * 2 + 20
    end_text = pct(study_["mean"][-1], 1)
    right = 16 + (len(end_text) * font * CHAR_WIDTH + 10 if spec["end_label"] else 0)
    plot_right, plot_bottom = width - right, height - bottom
    step = (plot_right - left) / (len(DAYS) - 1)
    xs = [left + index * step for index in range(len(DAYS))]

    def y_of(value):
        return plot_bottom - (value * 100 - low) / (high - low) * (plot_bottom - top)

    ident = f"pu-{kind}-{layout}"
    out = [f'<svg class="pu-svg pu-{layout}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
           f'role="img" aria-labelledby="{ident}-t {ident}-d" font-size="{font}">',
           f'<title id="{ident}-t">{escape(name)} quanh các lần {escape(KINDS[kind]["short"].lower())}</title>',
           f'<desc id="{ident}-d">{escape(describe(name, kind, study_))}</desc>']
    for value, text in zip(tick_values, tick_text):
        y = _f(y_of(value / 100))
        out.append(f'<line class="{"pu-goc" if value == 0 else "pu-luoi"}" x1="{_f(left)}" x2="{_f(plot_right)}" '
                   f'y1="{y}" y2="{y}" stroke="#a9a8a0"/>')
        out.append(f'<text class="pu-truc" x="{_f(left - 8)}" y="{_f(y_of(value / 100) + font * 0.35)}" '
                   f'text-anchor="end">{escape(text)}</text>')
    # Tin ra giữa giá đóng cửa phiên -1 và phiên 0: một vạch đứt, chữ nhỏ ở trên.
    news_x = (xs[DAYS.index(-1)] + xs[DAYS.index(0)]) / 2
    out.append(f'<line class="pu-moc" x1="{_f(news_x)}" x2="{_f(news_x)}" y1="{_f(top - 4)}" y2="{_f(plot_bottom)}" '
               f'stroke="#a9a8a0" stroke-dasharray="3 3"/>')
    out.append(f'<text class="pu-truc pu-moc-chu" x="{_f(news_x)}" y="{_f(top - 8)}" text-anchor="middle">Có tin</text>')
    label_y = plot_bottom + font + 8
    for x, day in zip(xs, DAYS):
        out.append(f'<text class="pu-truc{" pu-truc-0" if day == 0 else ""}" x="{_f(x)}" y="{_f(label_y)}" '
                   f'text-anchor="middle">{day_label(day)}</text>')
    out.append(f'<text class="pu-truc pu-ten-truc" x="{_f(plot_right)}" y="{_f(height - 4)}" '
               f'text-anchor="end">{escape(spec["axis"])}</text>')
    band = (" ".join(f"{_f(x)},{_f(y_of(value))}" for x, value in zip(xs, study_["p75"])) + " "
            + " ".join(f"{_f(x)},{_f(y_of(value))}" for x, value in reversed(list(zip(xs, study_["p25"])))))
    out.append(f'<polygon class="pu-dai" points="{band}" fill="{FALLBACK_LINE}" fill-opacity="0.16"/>')
    if normal:
        out.append(f'<polyline class="pu-thuong" points="{_points(xs, normal, y_of)}" fill="none" stroke="#6c665d" '
                   f'stroke-width="1.5" stroke-dasharray="2 4" stroke-linecap="round"/>')
    out.append(f'<polyline class="pu-tb" points="{_points(xs, study_["mean"], y_of)}" fill="none" '
               f'stroke="{FALLBACK_LINE}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
    for x, value in zip(xs, study_["mean"]):
        out.append(f'<circle class="pu-diem" cx="{_f(x)}" cy="{_f(y_of(value))}" r="4" fill="{FALLBACK_LINE}"/>')
    if spec["end_label"]:
        out.append(f'<text class="pu-nhan" x="{_f(xs[-1] + 9)}" y="{_f(y_of(study_["mean"][-1]) + font * 0.35)}">'
                   f'{escape(end_text)}</text>')
    # Rê chuột: mỗi phiên một dải dọc trong suốt, title có đủ số của phiên đó.
    for index, (x, day) in enumerate(zip(xs, DAYS)):
        x0, x1 = max(left, x - step / 2), min(plot_right, x + step / 2)
        tip = (f"Phiên {day_label(day)}: trung bình {pct(study_['mean'][index], 2)}, trung vị "
               f"{pct(study_['median'][index], 2)}, một nửa số lần trong khoảng {pct(study_['p25'][index], 2)} đến "
               f"{pct(study_['p75'][index], 2)}" + (f"; mọi phiên {pct(normal[index], 2)}" if normal else ""))
        out.append(f'<g class="pu-vung"><title>{escape(tip)}</title><rect x="{_f(x0)}" y="{_f(top)}" '
                   f'width="{_f(x1 - x0)}" height="{_f(plot_bottom - top)}" fill="transparent"/>'
                   f'<line x1="{_f(x)}" x2="{_f(x)}" y1="{_f(top)}" y2="{_f(plot_bottom)}"/></g>')
    out.append("</svg>")
    return "".join(out)


def chart(kind, study_, name="VN-Index"):
    return Markup("".join(svg(kind, study_, layout, name) for layout in LAYOUTS))


def path_table(study_):
    normal = study_["normal"]["path"] if study_.get("normal") else [None] * len(DAYS)
    return [{"day": day_label(day), "cells": [pct(study_[key][index], 2) for key in ("mean", "median", "p25", "p75")]
             + [pct(normal[index], 2)]} for index, day in enumerate(DAYS)]


def view(data):
    """Mọi thứ trang cần, đã viết thành chữ. data là kết quả analyse() (None nếu chưa có giá)."""
    if not data:
        return None
    sections = []
    for kind, info in KINDS.items():
        main = data.get(kind, {}).get(MAIN)
        if not main or not main.get("n"):
            continue
        section = {
            "key": kind, "anchor": info["anchor"], "title": info["title"], "n": main["n"],
            "first": f"{main['first']:%m/%Y}", "last": f"{main['last']:%d/%m/%Y}",
            "chart": chart(kind, main), "paths": path_table(main), "stats": stats_table(kind, data),
            "verdict": verdict(main.get("vs5")), "recent": recent_rows(main["all"]),
            "note": note(kind, data),
        }
        if kind == "fomc":
            section["split"] = split_rows(main["split"])
            section["unscheduled"] = [{"label": item["label"], "detail": item["detail"], "r5": pct(item["r5"], 2),
                                       "direction": direction(item["r5"])}
                                      for item in main["all"] if item["unscheduled"] and item["complete"]]
        sections.append(section)
    if not sections:
        return None
    main = data["fomc"].get(MAIN) or data["cpi"].get(MAIN)
    return {"sections": sections, "prices_to": f"{main['prices_to']:%d/%m/%Y}",
            "notes": {section["key"]: section["note"] for section in sections}}


def text_lines(page):
    """Bản chữ cho curl."""
    lines = ["Thị trường phản ứng với sự kiện · hoangphucle.com/lich/phan-ung", ""]
    if not page:
        return lines + ["Chưa lấy được giá VN-Index từ VNDirect. Thử lại sau ít phút."]
    for section in page["sections"]:
        lines += [f"{section['title']} ({section['n']} lần, từ {section['first']})", section["note"]]
        for label, cells, _ in section["stats"]["rows"]:
            lines.append(f"  {label}: " + " | ".join(f"{head} {cell}" for head, cell in zip(section["stats"]["heads"], cells)))
        lines.append("")
    lines.append(f"Giá đóng cửa tới {page['prices_to']}, nguồn VNDirect. Thống kê mô tả, không phải lời khuyên đầu tư.")
    return lines


# --- Lấy giá, giữ kết quả trong bộ nhớ, mỗi ngày tính lại một lần ---

_lock = threading.Lock()
_state = {"day": None, "page": None, "busy": False, "failed": 0.0}


def _fetch(code):
    end = int(time.time())
    start = int(datetime(PRICES_FROM.year, PRICES_FROM.month, PRICES_FROM.day, tzinfo=timezone.utc).timestamp())
    rows = co_phieu.parse_history(co_phieu._get_json(co_phieu.HISTORY_URL.format(code=code, start=start, end=end)))
    return rows if rows and len(rows) >= MIN_SESSIONS else None


def _refresh(today):
    page = None
    try:
        series = {}
        for code, _ in INDICES:
            if not co_phieu._take_budget():
                break
            rows = _fetch(code)
            if rows:
                series[code] = rows
        if series.get(MAIN):
            page = view(analyse(series))
    except Exception as error:  # Nguồn không chính thức: lỗi kiểu gì cũng chỉ làm trang báo chưa có số.
        log.warning("Không tính được phản ứng thị trường: %s", type(error).__name__)
    with _lock:
        _state["busy"] = False
        if page:
            _state.update(day=today, page=page, failed=0.0)
        else:
            _state["failed"] = time.time()
    return page


def load(today, wait=True):
    """Kết quả đã tính (view). Có sẵn của hôm nay thì trả ngay; của hôm trước thì trả số cũ và tính lại ở nền.
    Chưa có gì: wait=True thì lấy luôn (vài giây), wait=False thì lấy ở nền và trả None lần này."""
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return None
    with _lock:
        page, fresh = _state["page"], _state["day"] == today
        can_start = not _state["busy"] and time.time() - _state["failed"] >= FAIL_RETRY
        if fresh or not can_start:
            return page
        _state["busy"] = True
    if page or not wait:
        threading.Thread(target=_refresh, args=(today,), daemon=True).start()
        return page
    return _refresh(today)


def reset():
    """Xoá kết quả trong bộ nhớ (kiểm thử)."""
    with _lock:
        _state.update(day=None, page=None, busy=False, failed=0.0)
