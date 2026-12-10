"""Ảnh số liệu của bài phân tích: tấm thẻ để chia sẻ một bài lên mạng xã hội.

Hai khổ: dọc 1080x1350 (Facebook, Instagram, Zalo) và ngang 1200x675 (Telegram, X, ô xem trước og:image).
Hai giao diện: tối kiểu Terminal như trang (mặc định) và sáng.
Mỗi tấm có loại bài, tiêu đề, ngày, 4 đến 6 con số lấy từ bảng số liệu đầu tiên của bài (cột Chỉ tiêu và cột Mức,
kèm cột thứ ba nếu có), một câu tóm ý lấy từ tom_tat, tên trang và địa chỉ bài. Số mở đầu bằng dấu + tô xanh,
dấu - tô đỏ, như bảng trong bài.

Chữ vẽ bằng Pillow với font JetBrains Mono trong fonts/ (giống og_image.py), đủ chữ tiếng Việt có dấu. Chữ luôn
được chuẩn hoá NFC trước khi vẽ: Pillow không tự ghép dấu rời. Số dài quá ô thì thu nhỏ; nhỏ tới mức tối thiểu
vẫn không vừa thì bỏ ô đó. Ô không đủ chỗ theo chiều dọc thì bỏ bớt ô cuối. Không chữ nào được tràn ra ngoài.

Mỗi phiên bản bài chỉ vẽ một lần. Khoá là mã băm nội dung file bài (đổi mỗi lần sửa bài, như giờ sửa file, nhưng
không lệch khi file vừa đổi giữa lúc đọc bài và lúc vẽ) cùng khổ và giao diện. Ảnh nằm trong bộ nhớ (LRU) và trong
content/phan-tich-the/<slug>/ (không vào git; lệnh rsync đưa code lên phải --exclude thư mục này), nên khởi động
lại trang không phải vẽ lại. Bản cũ của cùng khổ và giao diện bị thay khi có bản mới.

Dùng ở: /phan-tich/<slug>/the.png?kieu=doc|ngang&giao-dien=toi|sang (app.py), og:image của trang bài (khổ ngang),
và kenh.py (đăng khổ ngang kèm tin lên kênh Telegram).
"""
import hashlib
import io
import logging
import os
import re
import threading
import unicodedata
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

try:
    from markdown_it import MarkdownIt
except ImportError:  # Chưa cài thì không có ảnh số liệu, trang vẫn chạy.
    MarkdownIt = None

import og_image
import phan_tich

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

log = logging.getLogger("site.the_so_lieu")

BASE_DIR = Path(__file__).resolve().parent
FONTS = og_image.FONTS
REGULAR, BOLD = "JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf"
# Đổi số này khi đổi cách vẽ: ảnh cũ trong bộ nhớ, trên đĩa và trên Cloudflare (nhờ ?v=) tự thành bản mới.
DESIGN = "1"
KIEU = {"doc": (1080, 1350), "ngang": (1200, 675)}
GIAO_DIEN = ("toi", "sang")
NUMBERS_MAX = 6
CACHE_MAX = 32
DOMAIN = "hoangphucle.com"
SITE_NAME = "Hoàng Phúc"

# Chữ trên ảnh và trên trang bài, theo ngôn ngữ của bài.
UI = {
    "vi": {"data_until": "Số liệu tính đến", "note": "Để tự học, không phải khuyến nghị đầu tư.",
           "heading": "Tải ảnh số liệu", "doc": "Khổ dọc", "ngang": "Khổ ngang", "light": "Nền sáng",
           "doc_short": "dọc", "ngang_short": "ngang"},
    "en": {"data_until": "Data as of", "note": "For self-study, not investment advice.",
           "heading": "Download data card", "doc": "Portrait", "ngang": "Wide", "light": "Light background",
           "doc_short": "portrait", "ngang_short": "wide"},
}
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")

# Màu lấy từ trang: giao diện tối (legacy.css, tokens.css) và giao diện sáng "Studio" (viền mực, bóng đổ lệch).
THEMES = {
    "toi": {
        "bg": (5, 8, 5), "dot": (17, 31, 21), "bar": (10, 22, 14), "bar_line": (29, 58, 38),
        "bar_text": (143, 181, 154),
        "panel": (9, 17, 12), "panel_line": (34, 70, 46), "shadow": None, "rule": (29, 58, 38),
        "ink": (234, 255, 240), "soft": (185, 220, 195), "dim": (143, 181, 154), "accent": (61, 255, 122),
        "up": (61, 255, 122), "down": (255, 107, 107),
        "kinds": {"tuan": (61, 255, 122), "cap-nhat": (251, 191, 36), "kien-thuc": (125, 211, 252)},
        "strong": {"tuan": (61, 255, 122), "cap-nhat": (251, 191, 36), "kien-thuc": (125, 211, 252)},
    },
    "sang": {
        "bg": (251, 250, 247), "dot": (225, 222, 213), "bar": (238, 236, 229), "bar_line": (20, 20, 20),
        "bar_text": (74, 74, 85), "panel": (255, 255, 255), "panel_line": (20, 20, 20), "shadow": (20, 20, 20),
        "rule": (20, 20, 20), "ink": (22, 22, 26), "soft": (60, 60, 70), "dim": (96, 96, 110),
        "accent": (14, 140, 98), "up": (26, 127, 55), "down": (207, 34, 46),
        "kinds": {"tuan": (116, 232, 189), "cap-nhat": (255, 212, 59), "kien-thuc": (207, 232, 255)},
        "strong": {"tuan": (14, 159, 110), "cap-nhat": (194, 106, 0), "kien-thuc": (29, 111, 184)},
    },
}

# --- Lấy số từ bảng ---

SIGNS = "+-−–"
LEADING_NUMBER = re.compile(r"[+\-−–]?\s?\d[\d.,]*")
_UNIT_WORDS = (
    "điểm phần trăm", "điểm cơ bản", "điểm %", "điểm", "nghìn tỷ đồng", "nghìn tỷ USD", "nghìn tỷ", "tỷ đồng", "tỷ USD",
    "triệu đồng", "triệu USD", "triệu tấn", "triệu", "tỷ", "nghìn", "đồng", "đ", "USD", "VND", "EUR", "lần", "phiên",
    "ngày", "tháng", "năm", "bps", "bp", "%", "percentage points", "basis points", "points", "pts", "pt", "ppt", "pp",
    "trillion VND", "billion VND", "billion USD", "million USD", "bn VND", "bn USD", "tn VND", "trillion", "billion",
    "million", "bn", "tn", "times", "x",
)
# Đơn vị ngay sau số, có thể kèm "/USD", "/năm", "/thùng". Sau đơn vị phải là hết chữ, khoảng trắng hay dấu câu.
UNIT = re.compile(r"\s?(?:" + "|".join(re.escape(word) for word in _UNIT_WORDS) + r")(?:/[^\s,;()]+)?(?=$|[\s,;()])",
                  re.IGNORECASE)
# Tên cột chứa con số chính. Không thấy thì lấy cột thứ hai.
VALUE_HEADER = re.compile(r"(mức|giá trị|số liệu|con số|giá|chỉ số|level|value|reading|latest|figure)", re.IGNORECASE)
SHORT_VALUE = 24
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def available():
    return Image is not None and MarkdownIt is not None and og_image.available()


def _clean(text):
    """Chuẩn hoá NFC, bỏ ký tự điều khiển, gom khoảng trắng."""
    text = unicodedata.normalize("NFC", str(text or ""))
    kept = "".join(" " if char.isspace() else char for char in text
                   if char.isspace() or unicodedata.category(char)[0] != "C")
    return " ".join(kept.split())


@lru_cache(maxsize=1)
def _markdown():
    return MarkdownIt("commonmark", {"html": False}).enable("table")


def _tables(body):
    """Mọi bảng trong bài, mỗi bảng là danh sách dòng, mỗi dòng là danh sách ô (chữ trơn, đã bỏ định dạng)."""
    tables, rows, row = [], None, None
    for token in _markdown().parse(body or ""):
        if token.type == "table_open":
            rows = []
        elif token.type == "tr_open":
            row = []
        elif token.type in ("th_open", "td_open") and row is not None:
            row.append("")
        elif token.type == "inline" and row:
            row[-1] = _clean("".join(child.content for child in token.children or ()
                                     if child.type in ("text", "code_inline")))
        elif token.type == "tr_close" and rows is not None and row is not None:
            rows.append(row)
            row = None
        elif token.type == "table_close" and rows is not None:
            tables.append(rows)
            rows = None
    return tables


def _tone(text):
    """Màu của số: "tang" khi chữ mở đầu bằng số có dấu +, "giam" khi có dấu -, còn lại chuỗi rỗng."""
    match = LEADING_NUMBER.match(text or "")
    if not match or match.group()[0] not in SIGNS:
        return ""
    return "tang" if match.group()[0] == "+" else "giam"


def split_value(value):
    """'+5,09% so với cùng kỳ' thành ('+5,09%', 'so với cùng kỳ'): phần số kèm đơn vị in to, phần chữ sau in nhỏ.
    Ô không mở đầu bằng số thì giữ nguyên cả ô."""
    value = _clean(value)
    match = LEADING_NUMBER.match(value)
    if not match:
        return value, ""
    end = match.start() + len(match.group().rstrip(".,"))
    unit = UNIT.match(value, end)
    if unit:
        end = unit.end()
    return value[:end].strip(), value[end:].strip(" ,;")


def _numeric(value):
    return bool(LEADING_NUMBER.match(value)) or (len(value) <= SHORT_VALUE and any(char.isdigit() for char in value))


def numbers(post, limit=NUMBERS_MAX):
    """Các con số của bảng số liệu đầu tiên trong bài: [{label, value, head, tail, tone, extra, extra_tone}].
    Bảng số liệu là bảng đầu tiên có ít nhất một nửa số dòng mang con số ở cột Mức (bảng kịch bản, bảng khái niệm
    toàn chữ dài nên bị bỏ qua). Không có bảng như vậy thì trả về danh sách rỗng."""
    _, body, _ = phan_tich.split_front_matter(post.get("source") or "")
    for rows in _tables(body):
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        header = rows[0]
        column = next((index for index, name in enumerate(header) if index and VALUE_HEADER.match(name)), 1)
        found = []
        for cells in rows[1:]:
            label = cells[0] if cells else ""
            value = cells[column] if column < len(cells) else ""
            if not label or not value:
                continue
            extra = cells[column + 1] if column + 1 < len(cells) else ""
            head, tail = split_value(value)
            found.append({"label": label, "value": value, "head": head, "tail": tail, "tone": _tone(head),
                          "extra": extra, "extra_tone": _tone(extra), "numeric": _numeric(value)})
        numeric = [item for item in found if item.pop("numeric")]
        if numeric and len(numeric) * 2 >= len(found):
            return numeric[:limit]
    return []


# --- Đo chữ ---


@lru_cache(maxsize=128)
def _load(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def _font(bold, size):
    return _load(BOLD if bold else REGULAR, int(size))


def ellipsize(text, font, width):
    """Vừa width thì giữ nguyên. Không thì cắt ở ranh giới chữ và thêm dấu …"""
    if font.getlength(text) <= width:
        return text
    words = text.split()
    for count in range(len(words) - 1, 0, -1):
        trial = " ".join(words[:count]).rstrip(" ,;:·-–(") + "…"
        if font.getlength(trial) <= width:
            return trial
    cut = words[0] if words else ""
    while cut and font.getlength(cut + "…") > width:
        cut = cut[:-1]
    return cut + "…" if cut else ""


def wrap(text, font, width, lines_max):
    """(các dòng, có phải cắt không). Ngắt theo chữ, không dòng nào dài hơn width; chữ dài hơn cả dòng thì cắt theo
    ký tự. Thừa dòng thì dòng cuối cắt ở ranh giới chữ, thêm dấu …"""
    words = []
    for word in text.split():
        while font.getlength(word) > width and len(word) > 1:
            cut = len(word) - 1
            while cut > 1 and font.getlength(word[:cut]) > width:
                cut -= 1
            words.append(word[:cut])
            word = word[cut:]
        words.append(word)
    lines, line = [], ""
    for index, word in enumerate(words):
        trial = f"{line} {word}" if line else word
        if font.getlength(trial) <= width:
            line = trial
            continue
        lines.append(line)
        line = word
        if len(lines) == lines_max:
            lines[-1] = ellipsize(" ".join([lines[-1]] + words[index:]), font, width)
            return lines, True
    if line:
        lines.append(line)
    return lines, False


def _fit_wrap(text, bold, sizes, width, lines_max):
    """Cỡ chữ lớn nhất trong sizes để chữ nằm gọn trong lines_max dòng. Cỡ nhỏ nhất vẫn dư thì cắt có dấu …"""
    for size in sizes:
        font = _font(bold, size)
        lines, cut = wrap(text, font, width, lines_max)
        if not cut:
            break
    return font, size, lines


def takeaway(summary, font, width, lines_max):
    """Câu tóm ý: cả tom_tat nếu vừa, không thì câu đầu, không nữa thì cắt ở ranh giới chữ."""
    text = _clean(summary)
    lines, cut = wrap(text, font, width, lines_max)
    if not cut:
        return lines
    first = SENTENCE_END.split(text, 1)[0]
    return wrap(first, font, width, lines_max)[0]


def _date(day, lang):
    if lang == "en":
        return f"{WEEKDAYS_EN[day.weekday()]}, {day.day} {MONTHS_EN[day.month - 1]} {day.year}"
    return f"{WEEKDAYS[day.weekday()]}, {day.strftime('%d/%m/%Y')}"


def _blend(color, base, amount):
    return tuple(round(a * amount + b * (1 - amount)) for a, b in zip(color, base))


# --- Vẽ ---


class _Canvas:
    def __init__(self, size, theme):
        self.size = size
        self.theme = THEMES[theme]
        self.light = theme == "sang"
        self.image = Image.new("RGB", size, self.theme["bg"])
        self.draw = ImageDraw.Draw(self.image)

    def text(self, xy, text, font, fill, anchor="ls"):
        self.draw.text(xy, text, font=font, fill=fill, anchor=anchor)

    def panel(self, box, radius=14):
        t = self.theme
        if t["shadow"]:
            x0, y0, x1, y1 = box
            self.draw.rounded_rectangle((x0 + 5, y0 + 5, x1 + 5, y1 + 5), radius=radius, fill=t["shadow"])
        self.draw.rounded_rectangle(box, radius=radius, fill=t["panel"], outline=t["panel_line"], width=2)

    def background(self, top):
        width, height = self.size
        for y in range(top + 18, height, 30):
            for x in range(15, width, 30):
                self.draw.rectangle((x, y, x + 1, y + 1), fill=self.theme["dot"])

    def window_bar(self, height, size):
        """Thanh cửa sổ dòng lệnh: ba chấm màu và đường dẫn, như ảnh xem trước của trang."""
        t, width = self.theme, self.size[0]
        self.draw.rectangle((0, 0, width, height), fill=t["bar"])
        self.draw.rectangle((0, height - 2, width, height), fill=t["bar_line"])
        radius = round(height * 0.14)
        for index, color in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            center = (round(height * 0.62) + index * radius * 3, (height - 2) // 2)
            self.draw.ellipse((center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius),
                              fill=color, outline=t["bar_line"] if self.light else None)
        self.text((round(height * 0.62) + radius * 9, (height - 2) // 2), f"visitor@{DOMAIN}: ~/phan-tich",
                  _font(False, size), t["bar_text"], anchor="lm")

    def badge(self, x, top, height, kind, label, size):
        """Nhãn loại bài, như nhãn trên trang. Trả về chiều ngang."""
        t = self.theme
        font = _font(True, size)
        pad, dot = round(height * 0.42), round(size * 0.38)
        width = round(pad + dot + size * 0.5 + font.getlength(label) + pad)
        color = t["kinds"].get(kind, t["accent"])
        box = (x, top, x + width, top + height)
        if self.light:
            self.draw.rounded_rectangle((x + 3, top + 3, x + width + 3, top + height + 3), radius=height // 2,
                                        fill=t["shadow"])
            self.draw.rounded_rectangle(box, radius=height // 2, fill=color, outline=t["ink"], width=2)
            ink = t["ink"]
        else:
            self.draw.rounded_rectangle(box, radius=height // 2, fill=_blend(color, t["bg"], 0.14),
                                        outline=_blend(color, t["bg"], 0.5), width=2)
            ink = color
        middle = top + height // 2
        self.draw.ellipse((x + pad, middle - dot // 2, x + pad + dot, middle - dot // 2 + dot), fill=ink)
        self.text((x + pad + dot + round(size * 0.5), middle), label, font, ink, anchor="lm")
        return width

    def link(self, x, base, slug, width, sizes):
        """Địa chỉ ngắn của bài (không có https://) và ô con trỏ dòng lệnh ở cuối. Trả về chiều ngang."""
        text = f"{DOMAIN}/phan-tich/{slug}"
        for size in sizes:
            font = _font(False, size)
            if font.getlength(text) + size * 0.9 <= width:
                break
        else:
            text = f"{DOMAIN}/phan-tich"
        length = font.getlength(text)
        accent = self.theme["accent"]
        self.text((x, base), text, font, accent)
        cursor = x + length + round(size * 0.3)
        self.draw.rectangle((cursor, base - round(size * 0.78), cursor + round(size * 0.5), base + round(size * 0.14)),
                            fill=accent)
        return length + size * 0.8

    def takeaway(self, x, top, lines, font, line_height, color_bar):
        t = self.theme
        if not lines:
            return
        bottom = top + line_height * len(lines)
        self.draw.rectangle((x, top + 2, x + 5, bottom - 6), fill=color_bar)
        for index, line in enumerate(lines):
            self.text((x + 28, top + round(line_height * 0.72) + index * line_height), line, font, t["soft"])

    def png(self):
        buffer = io.BytesIO()
        self.image.save(buffer, "PNG", optimize=True)
        return buffer.getvalue()


# Cỡ chữ của ô số theo khổ. value_max theo số ô trên một hàng; value_pref là cỡ muốn có, value_min là cỡ tối thiểu.
TILE_SPECS = {
    "doc": {"label": 21, "sub": 19, "pad_x": 24, "pad_top": 20, "pad_bottom": 20, "gap": 12, "sub_gap": 14,
            "value_max": {1: 80, 2: 62}, "value_pref": 44, "value_min": 30, "row_gap": 20, "col_gap": 20,
            "tile_min_h": 140, "tile_max_h": 220, "notes": True,
            "rows": {1: [1], 2: [2], 3: [1, 2], 4: [2, 2], 5: [1, 2, 2], 6: [2, 2, 2]}},
    "ngang": {"label": 18, "sub": 17, "pad_x": 18, "pad_top": 16, "pad_bottom": 16, "gap": 10, "sub_gap": 12,
              "value_max": {1: 72, 2: 60, 3: 52}, "value_pref": 38, "value_min": 26, "row_gap": 16, "col_gap": 16,
              "tile_min_h": 108, "tile_max_h": 200, "notes": False,
              "rows": {1: [1], 2: [2], 3: [3], 4: [2, 2], 5: [3, 2], 6: [3, 3]}},
}
# Chữ số in đậm cao chừng này phần cỡ chữ, tính cả dấu tiếng Việt của đơn vị như "điểm".
VALUE_HEIGHT = 0.92
# Chữ nhỏ đứng sau số mà phải cắt thì còn ít nhất ngần này ký tự, không thì bỏ hẳn. Ghi chú thì không cắt.
SUB_MIN_CHARS = 10


def _sub_of(item, spec):
    """(chữ nhỏ đi kèm số, màu, quan trọng không). Phần chữ sau số và cột thay đổi có dấu luôn có (quan trọng);
    ghi chú chỉ có ở khổ dọc."""
    if item["tail"]:
        return item["tail"], "", True
    if item["extra"] and item["extra_tone"]:
        return item["extra"], item["extra_tone"], True
    if item["extra"] and spec["notes"]:
        return item["extra"], "", False
    return "", "", False


def _label_bottom(spec, lines):
    return spec["pad_top"] + spec["label"] + (lines - 1) * round(spec["label"] * 1.38) + round(spec["label"] * 0.35)


def _options(items, inner, spec):
    """Các cách xếp (số dòng nhãn, chữ nhỏ có dòng riêng không), cách đầy đủ nhất trước."""
    label_font = _font(False, spec["label"])
    two = any(len(wrap(item["label"], label_font, inner, 2)[0]) > 1 for item in items)
    subs = any(_sub_of(item, spec)[0] for item in items)
    return [(lines, below) for lines in ((2, 1) if two else (1,)) for below in ((True, False) if subs else (False,))]


def _room(height, spec, lines, below):
    sub_line = round(spec["sub"] * 1.5) if below else 0
    return height - spec["pad_bottom"] - _label_bottom(spec, lines) - spec["gap"] - sub_line


def _best_size(items, width, height, spec, value_max):
    """Cỡ số lớn nhất cho một hàng ô. Ưu tiên nhãn đủ hai dòng và chữ nhỏ dòng riêng, chỉ bớt khi số sẽ nhỏ hơn cỡ
    muốn có. Trả về (cỡ, None); số của ô thứ i rộng quá ô ở cỡ tối thiểu thì (0, i); ô thấp quá thì (0, None)."""
    inner = width - 2 * spec["pad_x"]
    for index, item in enumerate(items):
        if _font(True, spec["value_min"]).getlength(item["head"]) > inner:
            return 0, index
    best = 0
    for lines, below in _options(items, inner, spec):
        top = min(value_max, int(_room(height, spec, lines, below) / VALUE_HEIGHT))
        size = next((size for size in range(top - top % 2, spec["value_min"] - 1, -2)
                     if all(_font(True, size).getlength(item["head"]) <= inner for item in items)), 0)
        if size >= spec["value_pref"]:
            return size, None
        best = max(best, size)
    return best, None


def _frame(items, width, height, spec, size):
    """Khung chung của một hàng ở cỡ số đã chọn: số dòng nhãn, chữ nhỏ dòng riêng hay không, chân chữ của số.
    Các ô trong hàng có số cùng cỡ, nằm trên cùng một đường chân chữ."""
    inner = width - 2 * spec["pad_x"]
    options = _options(items, inner, spec)
    lines, below = next(((lines, below) for lines, below in options
                         if _room(height, spec, lines, below) >= round(size * VALUE_HEIGHT)), options[-1])
    free = _room(height, spec, lines, below) - round(size * VALUE_HEIGHT)
    value_base = _label_bottom(spec, lines) + spec["gap"] + max(0, free) // 2 + round(size * VALUE_HEIGHT)
    return {"lines": lines, "below": below, "size": size, "inner": inner, "value_base": value_base,
            "sub_base": value_base + round(spec["sub"] * 1.5)}


def _rows_for(count, spec):
    return spec["rows"].get(count) or [2] * (count // 2) + [1] * (count % 2)


def _layout(items, area, spec):
    """[(ô, khung, mục)] cho các ô số trong vùng area, mọi số cùng một cỡ. Số không vừa ô thì bỏ ô đó; không đủ
    chiều dọc thì bỏ ô cuối."""
    x0, y0, x1, y1 = area
    items = list(items)
    while items:
        counts = _rows_for(len(items), spec)
        row_h = min(spec["tile_max_h"], (y1 - y0 - spec["row_gap"] * (len(counts) - 1)) // len(counts))
        if row_h < spec["tile_min_h"]:
            items.pop()
            continue
        rows, start = [], 0
        for count in counts:
            rows.append(((x1 - x0 - spec["col_gap"] * (count - 1)) // count, count, items[start:start + count]))
            start += count
        sizes, drop = [], None
        for width, count, members in rows:
            size, wide = _best_size(members, width, row_h, spec, spec["value_max"][count])
            if not size:
                drop = items.index(members[wide]) if wide is not None else len(items) - 1
                break
            sizes.append(size)
        if drop is not None:
            del items[drop]
            continue
        common = min(sizes)
        used = len(rows) * row_h + spec["row_gap"] * (len(rows) - 1)
        y = y0 + (y1 - y0 - used) // 2
        placed = []
        for width, count, members in rows:
            frame = _frame(members, width, row_h, spec, common)
            for column, item in enumerate(members):
                x = x0 + column * (width + spec["col_gap"])
                placed.append(((x, y, x + width, y + row_h), frame, item))
            y += row_h + spec["row_gap"]
        return placed
    return []


def _draw_tile(canvas, box, frame, item, spec):
    t = canvas.theme
    x0, y0 = box[0], box[1]
    canvas.panel(box)
    x, inner = x0 + spec["pad_x"], frame["inner"]
    label_font, sub_font = _font(False, spec["label"]), _font(False, spec["sub"])
    value_font = _font(True, frame["size"])
    label_lh = round(spec["label"] * 1.38)
    for index, line in enumerate(wrap(item["label"], label_font, inner, frame["lines"])[0]):
        canvas.text((x, y0 + spec["pad_top"] + spec["label"] + index * label_lh), line, label_font, t["dim"])
    tones = {"tang": t["up"], "giam": t["down"]}
    base = y0 + frame["value_base"]
    canvas.text((x, base), item["head"], value_font, tones.get(item["tone"], t["ink"]))
    sub, sub_tone, important = _sub_of(item, spec)
    if not sub:
        return
    color = tones.get(sub_tone, t["soft"] if item["tail"] else t["dim"])
    if frame["below"]:
        canvas.text((x, y0 + frame["sub_base"]), ellipsize(sub, sub_font, inner), sub_font, color)
        return
    # Không có dòng riêng: chữ nhỏ đứng sau số nếu còn chỗ. Ghi chú phải vừa trọn, chữ quan trọng được cắt bớt.
    head_width = value_font.getlength(item["head"])
    room = inner - head_width - spec["sub_gap"]
    shown = ellipsize(sub, sub_font, room) if important else (sub if sub_font.getlength(sub) <= room else "")
    if shown and len(shown) >= min(len(sub), SUB_MIN_CHARS):
        canvas.text((x + head_width + spec["sub_gap"], base), shown, sub_font, color)


def _summary_block(canvas, area, text, sizes, color_bar):
    """Bài không có bảng số (thường là bài Kiến thức): tóm tắt in to trong vùng của các ô số."""
    x0, y0, x1, y1 = area
    for size in sizes:
        font = _font(False, size)
        line_height = round(size * 1.45)
        lines_max = max(1, (y1 - y0) // line_height)
        lines, cut = wrap(_clean(text), font, x1 - x0 - 28, lines_max)
        if not cut:
            break
    used = line_height * len(lines)
    canvas.takeaway(x0, y0 + max(0, (y1 - y0 - used) // 2), lines, font, line_height, color_bar)


def _portrait(canvas, post, items, ui, lang):
    t = canvas.theme
    width, height = canvas.size
    margin = 72
    inner = width - 2 * margin
    bar = 60
    canvas.background(bar)
    canvas.window_bar(bar, 21)
    prompt_font = _font(False, 24)
    base = bar + 52
    canvas.text((margin, base), "$", prompt_font, t["accent"])
    step = prompt_font.getlength("$ ")
    canvas.text((margin + step, base), ellipsize(f"cat phan-tich/{post['slug']}.md", prompt_font, inner - step),
                prompt_font, t["soft"])
    top = base + 30
    badge = canvas.badge(margin, top, 50, post["kind"], post["kind_name"], 24)
    date_font = _font(False, 24)
    canvas.text((margin + badge + 22, top + 25), ellipsize(_date(post["date"], lang), date_font, inner - badge - 22),
                date_font, t["soft"], anchor="lm")
    y = top + 50 + 40
    font, size, lines = _fit_wrap(_clean(post["title"]), True, (64, 58, 52, 46, 42), inner, 3)
    line_height = round(size * 1.24)
    for index, line in enumerate(lines):
        canvas.text((margin, y + size + index * line_height), line, font, t["ink"])
    y += size + (len(lines) - 1) * line_height + round(size * 0.32)
    if post.get("data_until"):
        note_font = _font(False, 23)
        y += 42
        canvas.text((margin, y), ellipsize(_clean(f"{ui['data_until']} {post['data_until']}"), note_font, inner),
                    note_font, t["dim"])
        y += 8
    # Chân ảnh: tên trang và lưu ý một dòng, rồi địa chỉ bài.
    rule = height - 130
    canvas.draw.rectangle((margin, rule, width - margin, rule + 1), fill=t["rule"])
    name_font = _font(True, 30)
    canvas.text((margin, height - 78), SITE_NAME, name_font, t["ink"])
    room = inner - name_font.getlength(SITE_NAME) - 30
    note_font = _font(False, 18)
    canvas.text((width - margin, height - 79), ellipsize(ui["note"], note_font, room), note_font, t["dim"], anchor="rs")
    canvas.link(margin, height - 38, post["slug"], inner, (22, 20, 18))
    # Câu tóm ý ở trên chân ảnh; các ô số ở giữa.
    takeaway_font, takeaway_lh = _font(False, 28), 40
    lines = takeaway(post["summary"], takeaway_font, inner - 28, 2)
    takeaway_top = rule - 34 - takeaway_lh * len(lines)
    spec = TILE_SPECS["doc"]
    placed = _layout(items, (margin, y + 34, width - margin, takeaway_top - 34), spec) if items else []
    if not placed:
        _summary_block(canvas, (margin, y + 40, width - margin, rule - 40), post["summary"], (38, 34, 30, 28),
                       t["strong"].get(post["kind"], t["accent"]))
        return
    for box, plan, item in placed:
        _draw_tile(canvas, box, plan, item, spec)
    canvas.takeaway(margin, takeaway_top, lines, takeaway_font, takeaway_lh, t["strong"].get(post["kind"], t["accent"]))


def _wide(canvas, post, items, ui, lang):
    t = canvas.theme
    width, height = canvas.size
    margin = 56
    inner = width - 2 * margin
    bar = 46
    canvas.background(bar)
    canvas.window_bar(bar, 19)
    top = bar + 26
    badge = canvas.badge(margin, top, 42, post["kind"], post["kind_name"], 21)
    info_font = _font(False, 21)
    info = _date(post["date"], lang)
    if post.get("data_until"):
        info += f" · {ui['data_until']} {_clean(post['data_until'])}"
    canvas.text((margin + badge + 20, top + 21), ellipsize(info, info_font, inner - badge - 20), info_font, t["soft"],
                anchor="lm")
    y = top + 42 + 26
    font, size, lines = _fit_wrap(_clean(post["title"]), True, (46, 42, 38, 34), inner, 2)
    line_height = round(size * 1.24)
    for index, line in enumerate(lines):
        canvas.text((margin, y + size + index * line_height), line, font, t["ink"])
    y += size + (len(lines) - 1) * line_height + round(size * 0.32)
    # Chân ảnh: tên trang rồi địa chỉ bài trên cùng một dòng. Facebook, Zalo cắt ảnh còn 1,91:1 (bỏ chừng 24 điểm ảnh
    # trên và dưới), nên chữ ở chân ảnh đặt cách mép dưới hơn 30 điểm ảnh, không bị cắt.
    rule = height - 72
    canvas.draw.rectangle((margin, rule, width - margin, rule + 1), fill=t["rule"])
    name_font = _font(True, 24)
    canvas.text((margin, height - 33), SITE_NAME, name_font, t["ink"])
    step = name_font.getlength(SITE_NAME) + 26
    canvas.link(margin + step, height - 33, post["slug"], inner - step, (20, 18, 16))
    takeaway_font, takeaway_lh = _font(False, 23), 34
    lines = takeaway(post["summary"], takeaway_font, inner - 28, 1)
    takeaway_top = rule - 22 - takeaway_lh
    spec = TILE_SPECS["ngang"]
    placed = _layout(items, (margin, y + 22, width - margin, takeaway_top - 20), spec) if items else []
    if not placed:
        _summary_block(canvas, (margin, y + 22, width - margin, rule - 22), post["summary"], (32, 29, 26, 24, 22),
                       t["strong"].get(post["kind"], t["accent"]))
        return
    for box, plan, item in placed:
        _draw_tile(canvas, box, plan, item, spec)
    canvas.takeaway(margin, takeaway_top, lines, takeaway_font, takeaway_lh, t["strong"].get(post["kind"], t["accent"]))


def render(post, kieu="doc", giao_dien="toi"):
    """Bytes PNG của ảnh số liệu. Không nhớ gì: muốn nhớ thì dùng card()."""
    if kieu not in KIEU or giao_dien not in GIAO_DIEN:
        raise ValueError("kieu là doc hay ngang, giao_dien là toi hay sang")
    lang = post.get("lang") if post.get("lang") in UI else "vi"
    canvas = _Canvas(KIEU[kieu], giao_dien)
    items = numbers(post)
    (_portrait if kieu == "doc" else _wide)(canvas, post, items, UI[lang], lang)
    return canvas.png()


# --- Nhớ ảnh đã vẽ ---

_memory = OrderedDict()
_lock = threading.Lock()


def cache_dir():
    return Path(os.environ.get("PHAN_TICH_THE_DIR") or BASE_DIR / "content" / "phan-tich-the")


def version(post):
    """Mã ngắn của phiên bản bài: đổi khi nội dung file bài đổi, hay khi đổi cách vẽ (DESIGN). Dùng làm ?v= của link."""
    return hashlib.sha256(f"{DESIGN}\0{post.get('source') or ''}".encode()).hexdigest()[:12]


def _read(path):
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def _store(path, data, prefix):
    """Ghi ảnh vào thư mục nhớ (ghi file tạm rồi thay một lần) và bỏ bản cũ của cùng khổ, cùng giao diện.
    Không ghi được (ổ đầy, thiếu quyền) thì thôi: lần sau vẽ lại, trang vẫn chạy."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.tam")
        temporary.write_bytes(data)
        os.replace(temporary, path)
        for old in path.parent.glob(f"{prefix}*.png"):
            if old.name != path.name:
                old.unlink()
    except OSError as error:
        log.warning("Không lưu được ảnh số liệu %s: %s", path.name, type(error).__name__)


def card(post, kieu="doc", giao_dien="toi"):
    """Ảnh số liệu của bài, mỗi phiên bản bài chỉ vẽ một lần (bộ nhớ, rồi tới content/phan-tich-the/)."""
    if kieu not in KIEU or giao_dien not in GIAO_DIEN:
        raise ValueError("kieu là doc hay ngang, giao_dien là toi hay sang")
    stamp = version(post)
    key = (post["slug"], kieu, giao_dien, stamp)
    with _lock:
        if key in _memory:
            _memory.move_to_end(key)
            return _memory[key]
    prefix = f"{kieu}-{giao_dien}-"
    path = cache_dir() / post["slug"] / f"{prefix}{stamp}.png"
    data = _read(path)
    if data is None:
        data = render(post, kieu, giao_dien)
        _store(path, data, prefix)
    with _lock:
        _memory[key] = data
        while len(_memory) > CACHE_MAX:
            _memory.popitem(last=False)
    return data


def card_for(slug, kieu="ngang", giao_dien="toi"):
    """Ảnh của bài công khai theo slug, cho kenh.py. Bài không còn công khai hay vẽ lỗi thì None (kênh đăng chữ)."""
    if not available():
        return None
    try:
        post = phan_tich.find(slug)
        return card(post, kieu, giao_dien) if post else None
    except Exception as error:  # Ảnh chỉ là phần thêm: lỗi gì cũng không được chặn tin lên kênh.
        log.warning("Không vẽ được ảnh số liệu cho %s: %s", slug, type(error).__name__)
        return None
