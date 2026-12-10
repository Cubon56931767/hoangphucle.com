"""Đầu trang Thị trường: thẻ bốn chỉ số có biểu đồ 30 phiên, và bản đồ nhiệt cả thị trường (treemap).

Bản đồ nhiệt
- Số liệu: giá mọi mã trong phiên (co_phieu.parse_market), nhóm ngành cấp 2 của VNDirect (co_phieu.parse_sectors)
  và vốn hoá từng mã (co_phieu.market_caps, VNDirect ratios/latest chỉ số 51003, lấy mỗi ngày một lần, không cần khoá).
- Diện tích ô theo vốn hoá. Chưa có vốn hoá (vừa khởi động máy chủ, hay VNDirect đổi định dạng) thì theo giá trị
  khớp lệnh trong phiên, và trang nói rõ đang chia theo gì. Chỉ tính mã có khớp lệnh trong phiên, như mục Độ rộng.
- Màu theo % tăng giảm, quy ước bảng giá Việt Nam: trần tím, sàn xanh lơ, đứng giá vàng, tăng xanh và giảm đỏ
  đậm dần theo ba bậc (dưới 1%, 1 đến 3%, từ 3% trở lên). Màu nằm ở các biến --s-heat-* của từng giao diện.
- Toạ độ tính sẵn ở máy chủ bằng thuật toán treemap "squarified" (Bruls, Huizing, van Wijk 2000), vẽ thành SVG:
  không cần JavaScript, không có style viết trong thẻ. Hai bản vẽ: rộng cho máy tính, hẹp cho điện thoại (ít ô hơn,
  mã nhỏ trong mỗi ngành gom thành ô "Khác"). CSS chọn bản theo bề ngang màn hình.

Thẻ chỉ số
- VN-Index, VN30, HNX-Index, UPCoM-Index từ dchart của VNDirect (prices.Board). Biểu đồ nhỏ là giá đóng cửa
  30 phiên gần nhất: đường xanh nếu phiên cuối cao hơn phiên đầu, đỏ nếu thấp hơn, nét đứt là mức phiên đầu.
"""
from datetime import datetime

from gio import TIMEZONE
from market import vn_number
from prices import INDICES


# --- Bộ lọc ---

FILTERS = (("hose", "HOSE"), ("hnx", "HNX"), ("upcom", "UPCoM"), ("vn30", "VN30"))
FLOOR_OF = {"hose": "HOSE", "hnx": "HNX", "upcom": "UPCOM"}
DEFAULT = "hose"
UNSORTED = "Chưa xếp ngành"
OTHER = "Khác"
# Có vốn hoá cho ít nhất chừng này phần các mã thì chia ô theo vốn hoá; ít hơn thì theo giá trị khớp lệnh.
CAP_COVERAGE = 0.9

# Hai bản vẽ, đơn vị là điểm ảnh ở bề ngang thiết kế (cột nội dung 960 trên máy tính, 360 trên điện thoại).
# per_sector: số ô riêng tối đa mỗi ngành. min_area: ô nhỏ hơn chừng này thì gom vào "Khác".
LAYOUTS = {
    "rong": {"width": 960, "height": 560, "per_sector": 30, "min_area": 320, "min_font": 11, "max_font": 26,
             "header": 16, "header_font": 11},
    "hep": {"width": 340, "height": 600, "per_sector": 10, "min_area": 800, "min_font": 11, "max_font": 18,
            "header": 15, "header_font": 10},
}
SECTOR_GAP = 4  # Khoảng trống giữa hai ngành.
TILE_GAP = 2  # Khoảng trống giữa hai ô (màu nền trang, không vẽ viền).
LABEL_PAD = 3
MONO_CHAR = 0.62  # Bề ngang một ký tự phông đơn cách, tính theo cỡ chữ. Hơi dư để chữ không chạm mép ô.
SANS_CHAR = 0.58
TEXT_TOP = 5  # Mỗi ngành, phần chữ chỉ liệt kê chừng này mã tăng và giảm mạnh nhất.
TEXT_WIDTH = 78  # Như ban_chu.WIDTH.

# Thang màu, từ sàn tới trần, cho chú giải.
SCALE = (("f", "Giá sàn"), ("d3", "Giảm từ 3% trở lên"), ("d2", "Giảm từ 1% tới dưới 3%"), ("d1", "Giảm dưới 1%"),
         ("0", "Đứng giá tham chiếu"), ("u1", "Tăng dưới 1%"), ("u2", "Tăng từ 1% tới dưới 3%"),
         ("u3", "Tăng từ 3% trở lên"), ("c", "Giá trần"))


def choice_of(text):
    """?san= của địa chỉ. Lạ thì về HOSE."""
    text = (text or "").strip().lower()
    return text if text in dict(FILTERS) else DEFAULT


# --- Thuật toán ---


def _worst(row, side):
    """Tỷ lệ dài/rộng xấu nhất của một hàng ô đặt dọc theo cạnh dài `side`."""
    total = sum(row)
    return max(max(side * side * area / (total * total), total * total / (side * side * area)) for area in row)


def squarify(values, x, y, width, height, keep_order=False):
    """Chia hình chữ nhật (x, y, width, height) thành các ô có diện tích tỷ lệ với values, ô gần vuông nhất có thể.

    Trả về [(x, y, w, h)] theo đúng thứ tự của values. Giá trị không dương được ô rỗng (w = h = 0) ở góc.
    Ô lớn được xếp trước (góc trên bên trái), mỗi hàng thêm ô cho tới khi thêm nữa làm ô xấu đi.
    keep_order=True: xếp theo đúng thứ tự đưa vào (ô "Khác" luôn nằm cuối, góc dưới bên phải).
    """
    rects = [(x, y, 0.0, 0.0)] * len(values)
    order = [index for index, value in enumerate(values) if value > 0]
    if not keep_order:
        order.sort(key=lambda index: -values[index])
    total = sum(values[index] for index in order)
    if not order or width <= 0 or height <= 0:
        return rects
    scale = width * height / total
    areas = [values[index] * scale for index in order]
    start = 0
    while start < len(areas):
        side = min(width, height)
        end = start + 1
        while end < len(areas) and _worst(areas[start:end + 1], side) <= _worst(areas[start:end], side):
            end += 1
        row = areas[start:end]
        last = end == len(areas)
        filled = sum(row)
        if width >= height:
            # Hàng là một cột sát mép trái, cao hết khung.
            column = width if last else filled / height
            top = y
            for number, area in enumerate(row):
                tall = (y + height - top) if number == len(row) - 1 else area / column
                rects[order[start + number]] = (x, top, column, tall)
                top += tall
            x, width = x + column, width - column
        else:
            # Hàng là một dải sát mép trên, rộng hết khung.
            band = height if last else filled / width
            left = x
            for number, area in enumerate(row):
                wide = (x + width - left) if number == len(row) - 1 else area / band
                rects[order[start + number]] = (left, y, wide, band)
                left += wide
            y, height = y + band, height - band
        start = end
    return rects


# --- Màu ---


def bucket(pct, close=None, ceiling=None, floor=None):
    """Lớp màu của một mã: c trần, f sàn, 0 đứng giá, u1..u3 tăng, d1..d3 giảm (bậc 1: dưới 1%, 2: 1 đến dưới 3%,
    3: từ 3% trở lên). % làm tròn 2 chữ số trước khi so, để ô ghi +0,00% không bị tô xanh."""
    if ceiling and close is not None and pct > 0 and close >= ceiling - 1e-9:
        return "c"
    if floor and close is not None and pct < 0 and close <= floor + 1e-9:
        return "f"
    value = round(pct, 2)
    if value == 0:
        return "0"
    size = abs(value)
    return ("u" if value > 0 else "d") + ("3" if size >= 3 else "2" if size >= 1 else "1")


def signed_pct(value):
    return ("+" if round(value, 2) > 0 else "") + vn_number(value, 2) + "%"


def billions(value):
    """Đồng ra tỷ đồng: 93.155 tỷ, 12,4 tỷ, 0,8 tỷ."""
    amount = value / 1e9
    return vn_number(amount, 0 if abs(amount) >= 100 else 1) + " tỷ"


# --- Gom mã theo ngành ---


def groups_for(market, sectors, caps, choice, vn30=()):
    """Các mã của bộ lọc, gom theo ngành. Trả về (nhóm, chia theo gì) với nhóm là [(tên ngành, [mã])] xếp ngành lớn
    trước, mã lớn trước; "chia theo gì" là "cap" (vốn hoá) hay "value" (giá trị khớp lệnh). Không có mã nào thì ([], ...)."""
    prices = (market or {}).get("prices") or {}
    if choice == "vn30":
        codes = [code for code in dict.fromkeys(vn30) if code in prices]
    else:
        codes = [code for code, row in prices.items() if row["floor"] == FLOOR_OF[choice]]
    traded = [code for code in codes if prices[code]["value"] > 0]
    caps = caps or {}
    by = "cap" if traded and sum(1 for code in traded if caps.get(code)) >= CAP_COVERAGE * len(traded) else "value"
    sector_of = {}
    for name, members in sectors or ():
        for code in members:
            sector_of.setdefault(code, name)
    grouped = {}
    for code in traded:
        row = prices[code]
        size = caps.get(code) if by == "cap" else row["value"]
        if not size or size <= 0:
            continue  # Thiếu vốn hoá của vài mã lẻ: bỏ ô đó, không đoán.
        grouped.setdefault(sector_of.get(code, UNSORTED), []).append({
            "code": code, "pct": row["pct"], "close": row["close"], "value": row["value"], "cap": caps.get(code),
            "size": size, "cls": bucket(row["pct"], row["close"], row.get("ceil"), row.get("floor_price")),
        })
    groups = [(name, sorted(items, key=lambda item: -item["size"])) for name, items in grouped.items()]
    groups.sort(key=lambda group: -sum(item["size"] for item in group[1]))
    return groups, by


def weighted_pct(items):
    total = sum(item["size"] for item in items)
    return sum(item["pct"] * item["size"] for item in items) / total if total else 0.0


def split_small(items, area, spec):
    """(ô riêng, ô gom) cho một ngành có diện tích `area`. Mã lớn nhất luôn có ô riêng; mã sau có ô riêng khi còn
    chỗ (tối đa per_sector ô) và ô đủ lớn (min_area). Chỉ còn một mã nhỏ thì cho nó ô riêng luôn, không gom."""
    total = sum(item["size"] for item in items)
    scale = area / total if total else 0
    kept = []
    for item in items:
        if kept and (len(kept) >= spec["per_sector"] or item["size"] * scale < spec["min_area"]):
            break
        kept.append(item)
    rest = items[len(kept):]
    if len(rest) == 1:
        return kept + rest, []
    return kept, rest


# --- Chữ trong ô ---


def fit_label(code, pct_text, width, height, spec):
    """Cỡ chữ cho mã và % trong ô (w, h). Ô đủ chỗ thì hai dòng, ít chỗ hơn thì chỉ mã, ô nhỏ thì không chữ.
    Trả về (cỡ chữ mã, cỡ chữ %) hay (cỡ chữ mã, 0) hay None."""
    room_w, room_h = width - 2 * LABEL_PAD, height - 2 * LABEL_PAD
    if room_w <= 0 or room_h <= 0:
        return None
    ratio = 0.8
    widest = max(len(code), len(pct_text) * ratio)
    size = min(spec["max_font"], room_h / (1 + ratio * 1.2), room_w / (MONO_CHAR * widest))
    # Dòng % nhỏ hơn dòng mã, nhưng không nhỏ hơn min_font - 1.
    if size >= max(spec["min_font"], (spec["min_font"] - 1) / ratio):
        return round(size, 1), round(size * ratio, 1)
    size = min(spec["max_font"], room_h / 1.15, room_w / (MONO_CHAR * len(code)))
    if size >= spec["min_font"]:
        return round(size, 1), 0
    return None


def clip_text(text, width, size):
    """Tên ngành vừa bề ngang `width` ở cỡ chữ `size`; dài quá thì cắt và thêm dấu …; không đủ chỗ cho 3 ký tự thì rỗng."""
    room = int(width / (SANS_CHAR * size))
    if len(text) <= room:
        return text
    return text[:room - 1].rstrip() + "…" if room >= 4 else ""


# --- Bản vẽ ---


def _r(value):
    return round(value, 1)


def _tile(item, rect, sector, names):
    x, y, w, h = rect
    code = item["code"]
    name = (names or {}).get(code) or {}
    short = name.get("short") or name.get("name") or ""
    state = {"c": ", giá trần", "f": ", giá sàn"}.get(item["cls"], "")
    lines = [f"{code} {signed_pct(item['pct'])}{state}", f"{short + ', ngành ' if short else 'Ngành '}{sector}",
             f"Giá {vn_number(item['close'], 2)} nghìn đồng"]
    if item.get("cap"):
        lines.append(f"Vốn hoá {billions(item['cap'])} đồng")
    lines.append(f"Khớp lệnh {billions(item['value'])} đồng")
    return {"code": code, "href": f"/thi-truong/{code}", "cls": item["cls"], "x": _r(x), "y": _r(y),
            "w": _r(w), "h": _r(h), "title": "\n".join(lines), "pct": signed_pct(item["pct"]), "other": False}


def _group_tile(rest, rect, sector, whole_sector):
    x, y, w, h = rect
    pct = weighted_pct(rest)
    codes = ", ".join(item["code"] for item in rest[:8]) + (", ..." if len(rest) > 8 else "")
    head = f"Ngành {sector}: {len(rest)} mã" if whole_sector else f"{OTHER}: {len(rest)} mã nhỏ hơn của ngành {sector}"
    # Ô gom cả ngành ghi số mã và % bình quân (tên ngành đã ở dải tên phía trên); ô "Khác" ghi chữ Khác và số mã.
    label, second = (f"{len(rest)} mã", signed_pct(pct)) if whole_sector else (OTHER, f"{len(rest)} mã")
    return {"code": label, "href": None, "cls": bucket(pct), "x": _r(x), "y": _r(y), "w": _r(w), "h": _r(h),
            "title": f"{head}\nBình quân {signed_pct(pct)} (mã lớn nặng ký hơn)\n{codes}",
            "pct": second, "other": True}


def layout(groups, spec, names=None):
    """Toạ độ SVG của mọi ngành và ô cho một bản vẽ (LAYOUTS). Ô có chữ khi đủ chỗ (fit_label)."""
    width, height = spec["width"], spec["height"]
    sector_rects = squarify([sum(item["size"] for item in items) for _, items in groups], 0, 0, width, height)
    sectors, tiles = [], []
    half = SECTOR_GAP / 2
    for (name, items), (x, y, w, h) in zip(groups, sector_rects):
        x, y, w, h = x + half, y + half, w - SECTOR_GAP, h - SECTOR_GAP
        if w <= 1 or h <= 1:
            continue
        label = ""
        if h >= spec["header"] * 3 and w >= 48:
            label = clip_text(f"{name} {signed_pct(weighted_pct(items))}", w - 4, spec["header_font"])
            if not label.endswith("%"):
                label = clip_text(name, w - 4, spec["header_font"])
        if label:
            sectors.append({"name": name, "label": label, "x": _r(x + 2), "y": _r(y + spec["header"] - 4),
                            "w": _r(w)})
            y, h = y + spec["header"], h - spec["header"]
        kept, rest = split_small(items, w * h, spec)
        if len(kept) == 1 and rest and kept[0]["size"] * w * h / sum(i["size"] for i in items) < spec["min_area"]:
            # Ngành quá nhỏ cho cả ô lớn nhất: cả ngành thành một ô.
            kept, rest = [], items
        sizes = [item["size"] for item in kept] + ([sum(item["size"] for item in rest)] if rest else [])
        rects = squarify(sizes, x, y, w, h, keep_order=True)
        gap = TILE_GAP / 2
        for index, (tx, ty, tw, th) in enumerate(rects):
            inner = (tx + gap, ty + gap, max(tw - TILE_GAP, 0), max(th - TILE_GAP, 0))
            if index < len(kept):
                tile = _tile(kept[index], inner, name, names)
            else:
                tile = _group_tile(rest, inner, name, whole_sector=not kept)
            if tile["w"] <= 0 or tile["h"] <= 0:
                continue
            fit = fit_label(tile["code"], tile["pct"], inner[2], inner[3], spec)
            if fit:
                code_size, pct_size = fit
                cx, cy = inner[0] + inner[2] / 2, inner[1] + inner[3] / 2
                block = code_size + (pct_size * 1.2 if pct_size else 0)
                top = cy - block / 2
                tile["label"] = {"x": _r(cx), "code_y": _r(top + code_size * 0.82), "code_size": code_size,
                                 "pct_y": _r(top + code_size + pct_size * 1.02) if pct_size else None,
                                 "pct_size": pct_size}
            tiles.append(tile)
    return {"width": width, "height": height, "sectors": sectors, "tiles": tiles}


def _list_view(groups):
    """Bản danh sách (không cần nhìn màu, đọc được bằng máy đọc màn hình): mỗi ngành các mã, mã lớn trước."""
    return [{"name": name, "pct": signed_pct(weighted_pct(items)), "cls": bucket(weighted_pct(items)),
             "items": [{"code": item["code"], "pct": signed_pct(item["pct"]), "raw": item["pct"], "cls": item["cls"]}
                       for item in items]}
            for name, items in groups]


def page(market, sectors, caps, choice, vn30=(), names=None, now=None):
    """Mọi thứ phần Bản đồ nhiệt thị trường cần. Thiếu số liệu cả thị trường thì None (trang ẩn phần này)."""
    if not market or not market.get("prices"):
        return None
    choice = choice_of(choice)
    groups, by = groups_for(market, sectors, caps, choice, vn30)
    day = datetime.strptime(market["day"], "%Y-%m-%d")
    fetched = market.get("fetched")
    age = f"Dữ liệu phiên {day.strftime('%d/%m')}"
    if isinstance(fetched, (int, float)):
        age += f", cập nhật {datetime.fromtimestamp(fetched, TIMEZONE).strftime('%H:%M')}"
    count = sum(len(items) for _, items in groups)
    return {
        "choice": choice, "label": dict(FILTERS)[choice], "filters": FILTERS, "by": by, "age": age,
        "count": count, "sectors": len(groups),
        "maps": {name: layout(groups, spec, names) for name, spec in LAYOUTS.items()} if groups else {},
        "list": _list_view(groups), "scale": SCALE,
    }


def _wrap_items(head, pieces, width):
    """Xếp các mục (chữ trơn, chữ đã tô màu) thành dòng không quá `width` ký tự (đếm chữ trơn), thụt lề như head."""
    lines, plain, painted = [], head, head
    for text, shown in pieces:
        if plain != head and len(plain) + 2 + len(text) > width:
            lines.append(painted)
            plain = painted = " " * len(head)
        gap = "" if plain.strip() == "" or plain == head else "  "
        plain, painted = plain + gap + text, painted + gap + shown
    lines.append(painted)
    return lines


def text_lines(heat, pen=None, width=TEXT_WIDTH):
    """Bản chữ cho curl: mỗi ngành vài mã tăng và giảm mạnh nhất (trần, sàn ghi rõ). pen là ban_chu.Pen hay None."""
    if not heat:
        return []
    paint = pen.signed if pen else (lambda text: text)
    by = "vốn hoá" if heat["by"] == "cap" else "giá trị khớp lệnh"
    others = [f"?san={key}" for key, _ in FILTERS if key != heat["choice"]]
    lines = [f"Bản đồ nhiệt {heat['label']}. {heat['age']}.",
             f"{heat['count']} mã có khớp lệnh, ngành lớn (theo {by}) trước.",
             f"Sàn khác: thêm {', '.join(others[:-1])} hay {others[-1]} vào cuối địa chỉ."]
    if not heat["list"]:
        return lines + ["Chưa có mã nào khớp lệnh trong phiên."]
    mark = {"c": " trần", "f": " sàn"}
    for group in heat["list"]:
        items = group["items"]
        ranked = sorted(items, key=lambda item: -item["raw"])
        up = [item for item in ranked if item["cls"] in ("u1", "u2", "u3", "c")][:TEXT_TOP]
        down = [item for item in reversed(ranked) if item["cls"] in ("d1", "d2", "d3", "f")][:TEXT_TOP]
        lines.append("")
        lines.append(f"{group['name']} ({len(items)} mã, bình quân {paint(group['pct'])})")
        for head, chosen in (("  Tăng: ", up), ("  Giảm: ", down)):
            if chosen:
                pieces = [(f"{item['code']} {item['pct']}{mark.get(item['cls'], '')}",
                           f"{item['code']} {paint(item['pct'] + mark.get(item['cls'], ''))}") for item in chosen]
                lines += _wrap_items(head, pieces, width)
        if not up and not down:
            lines.append("  Mọi mã đứng giá.")
    return lines


# --- Thẻ chỉ số ---

CHART_W, CHART_H, CHART_PAD = 300, 60, 5


def mini_chart(name, data):
    """Đường giá đóng cửa các phiên trong data["closes"] (tối đa 30), toạ độ SVG trong khung CHART_W x CHART_H.
    Số cũ chưa có "days" (bản trước khi có thẻ chỉ số) hay ít hơn 2 phiên thì None."""
    closes, days = data.get("closes") or [], data.get("days") or []
    if len(closes) < 2 or len(days) != len(closes):
        return None
    low, high = min(closes), max(closes)
    span = (high - low) or 1.0
    step = CHART_W / (len(closes) - 1)

    def y_of(value):
        return CHART_H - CHART_PAD - (value - low) / span * (CHART_H - 2 * CHART_PAD)

    points = [(index * step, y_of(value)) for index, value in enumerate(closes)]
    line = " ".join(f"{_r(x)},{_r(y)}" for x, y in points)
    area = f"M0,{CHART_H} L" + " L".join(f"{_r(x)},{_r(y)}" for x, y in points) + f" L{CHART_W},{CHART_H} Z"
    first, last = closes[0], closes[-1]
    direction = "up" if last > first else "down" if last < first else "flat"
    change = (last - first) / first * 100
    short = [day[:5] for day in days]
    title = (f"{name}, giá đóng cửa {len(closes)} phiên gần nhất, từ {days[0]} đến {days[-1]}: "
             f"phiên đầu {vn_number(first)}, phiên cuối {vn_number(last)} ({signed_pct(change)}). "
             f"Thấp nhất {vn_number(low)}, cao nhất {vn_number(high)}.")
    return {
        "w": CHART_W, "h": CHART_H, "line": line, "area": area, "base": _r(y_of(first)), "dir": direction,
        "first": short[0], "last": short[-1], "title": title, "count": len(closes),
        # Cho static/ban-do-nhiet.js (chú thích từng phiên khi rê chuột hay chạm): ngày và giá, cách nhau bởi |.
        "days": "|".join(days), "closes": "|".join(f"{value:.2f}" for value in closes),
        "before": f"{data['before']:.2f}" if isinstance(data.get("before"), (int, float)) else "",
    }


def index_cards(board, view):
    """Bốn thẻ chỉ số theo thứ tự prices.INDICES, chỉ thẻ nào đang có số. Chữ lấy từ view["cells"] (prices.view),
    nên trang và bản JSON tự cập nhật không bao giờ lệch nhau."""
    feeds = {**(board.get("indices") or {}), "VN30": board.get("index")}
    cards = []
    for symbol, name in INDICES:
        feed = feeds.get(symbol)
        if not feed or f"x:{symbol}:value" not in view["cells"]:
            continue
        cards.append({"symbol": symbol, "name": name, "key": f"x:{symbol}", "date": feed["data"].get("date", ""),
                      "chart": mini_chart(name, feed["data"])})
    return cards


def index_text(view, pen=None):
    """Các dòng chỉ số cho curl: tên, giá trị, điểm và % so với phiên trước."""
    cells, lines = view["cells"], []
    paint = pen.signed if pen else (lambda text: text)
    bold = pen.bold if pen else (lambda text: text)
    width = max(len(name) for _, name in INDICES)
    for symbol, name in INDICES:
        key = f"x:{symbol}"
        if f"{key}:value" in cells:
            lines.append(f"{name.ljust(width)}  {bold(cells[key + ':value'].rjust(9))}  "
                         f"{paint(cells[key + ':change'])}  {paint(cells[key + ':pct'])}")
    return lines
