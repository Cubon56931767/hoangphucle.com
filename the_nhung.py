"""Thẻ nhúng (/the): ảnh SVG tự cập nhật để gắn vào README trên GitHub, trang cá nhân hay blog khác.

Ba thẻ:
    /the/thi-truong.svg   VN-Index: điểm, thay đổi trong phiên, biểu đồ 30 phiên, ngày của phiên.
    /the/phan-tich.svg    Bài phân tích mới nhất: tiêu đề (tối đa 2 dòng), loại bài, ngày đăng.
    /the/tong-hop.svg     Gộp lại: VN-Index, bài mới, và mục Đang đọc, Đang làm của trang Đang diễn ra.
Tham số (sai hay thiếu thì dùng mặc định, để ảnh đã nhúng không bao giờ vỡ):
    ?giao-dien=tu-dong (mặc định, theo máy người xem) | toi | sang
    ?rong=vua (mặc định, 420px) | nho (320px) | lon (520px), hoặc viết thẳng số 320, 420, 520

Thẻ chỉ đọc số trang đã có sẵn: VN-Index market.Market giữ trong bộ nhớ, bài phân tích đọc từ đĩa, mục Đang diễn ra
trong cơ sở dữ liệu. Lúc trả lời ảnh, máy chủ không gọi nơi nào khác. Chưa có số thì thẻ ghi "Đang cập nhật" và chỉ
cho giữ 1 phút (bình thường 10 phút), để số thật hiện ra sớm.

Ô "Đang nghe" cố ý không có trong thẻ: Spotify buộc tên bài phải đi kèm logo, link về đúng bài và chữ LISTEN ON SPOTIFY
(KE-HOACH-GIAO-DIEN.md mục 3.3), mà ảnh nhúng thì không bấm được link.

Font là font hệ thống của máy người xem (ảnh SVG trong <img> không tải được font ngoài), nên máy chủ không đo được
chính xác bề ngang chữ. text_width ước lượng theo bảng độ rộng của Arial, cộng thêm một chút cho chắc, rồi mới ngắt
dòng: chữ có thể hụt vài pixel so với lề nhưng không tràn ra ngoài thẻ.
"""
import hashlib
import math
import re
import unicodedata

from flask import Response

import market

CARDS = ("thi-truong", "phan-tich", "tong-hop")
THEMES = ("tu-dong", "toi", "sang")
WIDTHS = {"nho": 320, "vua": 420, "lon": 520}
DEFAULT_THEME = "tu-dong"
DEFAULT_WIDTH = "vua"
CONTENT_TYPE = "image/svg+xml; charset=utf-8"
# GitHub (qua proxy camo), Cloudflare và trình duyệt giữ ảnh 10 phút. Thẻ "Đang cập nhật" chỉ giữ 1 phút.
CACHE_READY = "public, max-age=600"
CACHE_WAITING = "public, max-age=60"

# CSP riêng cho các ảnh /the/<tên>.svg, thay cho CSP chung của trang (app.CSP). Chỉ dùng ở đó.
#
# Vì sao cần: CSP chung có style-src 'self', nên thẻ <style> viết trong file SVG bị chặn khi mở thẳng file (bấm vào
# ảnh, GitHub mở ảnh ở tab mới): thẻ giao diện tự động khi đó luôn ra màu sáng dù máy để giao diện tối. Đã thử bằng
# Chrome 157 ngày 16/11/2026: nằm trong <img> thì <style> vẫn chạy, mở thẳng file thì bị chặn. Thẻ giao diện tự động
# cần đúng thẻ <style> đó để đổi màu theo @media (prefers-color-scheme: dark), và ảnh SVG không dùng được file CSS
# riêng (ảnh trong <img> không được tải thêm gì cả).
#
# Vì sao vẫn an toàn cho một ảnh:
# - default-src 'none': không script, không ảnh, font, CSS hay kết nối nào tới bất cứ đâu, kể cả chính trang này.
#   CSS dù có lọt vào cũng không gửi được gì đi (không url(), không @import, không font ngoài).
# - style-src 'unsafe-inline' chỉ mở cho CSS viết ngay trong file. CSS đó do trang tự viết (hằng số DARK_STYLE,
#   không chứa dữ liệu nào), và mọi chữ lấy từ dữ liệu (tiêu đề bài, mục Đang diễn ra) đều đã escape nên không thể
#   thành thẻ <style> hay thuộc tính mới. (Dùng mã băm của DARK_STYLE thay cho 'unsafe-inline' cũng được, nhưng ai
#   sửa màu mà quên sửa mã băm thì thẻ âm thầm mất giao diện tối; với default-src 'none' thì không đáng.)
# - Ảnh nằm trong <img> vốn không chạy script và không tải gì thêm. Mở thẳng file thì CSP này vẫn chặn script.
# - frame-ancestors 'none' (cùng X-Frame-Options: DENY chung): trang khác không nhét được file vào khung.
#   Không ảnh hưởng <img>, cách nhúng duy nhất trang hướng dẫn.
CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans', sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, 'Liberation Mono', 'DejaVu Sans Mono', monospace"
SHADOW = 4  # Bóng cứng lệch xuống phải, như kiểu "sticker" của giao diện sáng Studio.
PAD = 18
RADIUS = 10

# Màu theo vai trò. Giao diện sáng giống Studio (giấy kem, mực đen, tím than), giao diện tối giống Terminal (nền đen,
# chữ xanh lá). Tăng xanh, giảm đỏ, đứng giá vàng như bảng giá trên trang.
SANG = {
    "nen": "#fff8ec", "vien": "#141414", "bong": "#141414", "chu": "#141414", "phu": "#2a2a2a", "mo": "#57524a",
    "nhan": "#4527d9", "nen-nhan": "#ece7ff", "ke": "#e6dcc8", "tang": "#1a7f37", "giam": "#cf222e", "dung": "#8a5c00",
}
TOI = {
    "nen": "#050805", "vien": "#2a5a3a", "bong": "#12261a", "chu": "#eafff0", "phu": "#b9dcc3", "mo": "#8fb59a",
    "nhan": "#3dff7a", "nen-nhan": "#0f2a18", "ke": "#1d3a26", "tang": "#3dff7a", "giam": "#ff6b6b", "dung": "#ffd75e",
}
# Chỉ thẻ giao diện tự động có <style>. Màu sáng nằm sẵn trong thuộc tính fill, stroke của từng hình (chỗ nào chặn
# <style> thì vẫn ra thẻ sáng đọc được); máy người xem để giao diện tối thì CSS này đè lên bằng màu tối.
DARK_STYLE = "@media (prefers-color-scheme: dark){" + "".join(
    f".f-{role}{{fill:{color}}}.s-{role}{{stroke:{color}}}" for role, color in TOI.items()) + "}"

# Ký tự XML 1.0 không cho phép (làm hỏng cả file), ký tự điều khiển, ký tự vô hình và ký tự đảo chiều chữ.
INVISIBLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff"
                       "\ufffe\uffff\ud800-\udfff]")

# Bề ngang từng ký tự, tính theo phần nghìn cỡ chữ (bảng của Arial, gần với SF Pro, Segoe UI và Roboto).
# Chữ có dấu lấy theo chữ gốc (ế theo e), chữ có móc (ơ, ư) rộng thêm một chút.
EM = {}
for _width, _chars in ((191, "'"), (222, "ijl|"), (278, " !,./:;I[]\\ft·"), (333, "-()r`{}"), (355, '"'), (389, "*"),
                       (500, "cksvxyzJ"), (556, "abdeghnopqu0123456789$#?_L–"), (584, "+<=>~^"), (611, "FTZ"),
                       (667, "ABEKPSVXY&"), (722, "CDHNRUw"), (778, "GOQ"), (833, "mM"), (889, "%"), (944, "W"),
                       (1000, "…→"), (1015, "@")):
    for _char in _chars:
        EM[_char] = _width
EM.update({"đ": EM["d"], "Đ": EM["D"]})
HORN = "\u031b"


def clean(text):
    """Chữ một dòng, đã chuẩn NFC, bỏ ký tự XML không nhận và ký tự vô hình."""
    text = INVISIBLE.sub("", unicodedata.normalize("NFC", str(text or "")))
    return " ".join(text.split())


def esc(text):
    """Escape cho cả nội dung thẻ lẫn giá trị thuộc tính."""
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def _char_em(char):
    if char in EM:
        return EM[char]
    if unicodedata.category(char).startswith("M"):
        return 0  # Dấu rời (chữ chưa chuẩn NFC) nằm chồng lên chữ trước.
    parts = unicodedata.normalize("NFD", char)
    if parts[0] in EM:
        return EM[parts[0]] + (70 if HORN in parts else 0)
    return 1000 if unicodedata.east_asian_width(char) in "WF" else 620


def text_width(text, size, bold=False, mono=False):
    """Bề ngang ước lượng (px) của một dòng chữ. Hơi dư so với thật, để ngắt dòng không tràn lề."""
    if mono:
        return sum(0 if unicodedata.category(char).startswith("M") else 0.62 for char in text) * size
    return sum(_char_em(char) for char in text) / 1000 * size * (1.12 if bold else 1.06)


def ellipsize(text, size, width, bold=False, mono=False):
    """Một dòng. Dài hơn width thì cắt bớt và thêm dấu …"""
    if text_width(text, size, bold, mono) <= width:
        return text
    room = width - text_width("…", size, bold, mono)
    used, cut = 0.0, 0
    for index, char in enumerate(text):
        used += text_width(char, size, bold, mono)
        if used > room:
            break
        cut = index + 1
    return text[:cut].rstrip(" ,.;:-") + "…"


def _lines(text, size, width, bold):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if text_width(trial, size, bold) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        # Một chữ dài hơn cả dòng (link, chuỗi nối bằng dấu gạch): cắt theo ký tự.
        while len(word) > 1 and text_width(word, size, bold) > width:
            used, cut = 0.0, 1
            for index, char in enumerate(word):
                used += text_width(char, size, bold)
                if used > width:
                    break
                cut = index + 1
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if line:
        lines.append(line)
    return lines


def wrap(text, size, width, lines_max, bold=False):
    """Ngắt dòng theo chữ, tối đa lines_max dòng. Còn thừa thì dòng cuối kết thúc bằng dấu …"""
    lines = _lines(clean(text), size, width, bold)
    if len(lines) <= lines_max:
        return lines
    return lines[:lines_max - 1] + [ellipsize(" ".join(lines[lines_max - 1:]), size, width, bold)]


def _num(value):
    """Số cho thuộc tính SVG: tối đa 1 chữ số thập phân, không có -0."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def options(args):
    """(giao diện, bề ngang px) từ tham số ?giao-dien= và ?rong=. Giá trị lạ thì dùng mặc định."""
    theme = args.get("giao-dien", DEFAULT_THEME)
    if theme not in THEMES:
        theme = DEFAULT_THEME
    raw = args.get("rong", DEFAULT_WIDTH)
    width = WIDTHS.get(raw) or next((value for value in WIDTHS.values() if str(value) == raw), WIDTHS[DEFAULT_WIDTH])
    return theme, width


# --- Vẽ ---


class Card:
    """Một thẻ SVG. Mỗi hình mang màu sẵn trong thuộc tính, và class theo vai trò màu để CSS giao diện tối đè lên."""

    def __init__(self, width, theme):
        self.width = width
        self.theme = theme
        self.palette = TOI if theme == "toi" else SANG
        self.left = 1 + PAD
        self.right = width - SHADOW - 1 - PAD
        self.parts = []

    def paint(self, fill=None, stroke=None):
        attrs, classes = [], []
        attrs.append(f'fill="{self.palette[fill]}"' if fill else 'fill="none"')
        if fill:
            classes.append(f"f-{fill}")
        if stroke:
            attrs.append(f'stroke="{self.palette[stroke]}"')
            classes.append(f"s-{stroke}")
        if classes:
            attrs.append(f'class="{" ".join(classes)}"')
        return " ".join(attrs)

    def text(self, x, y, value, size, role, bold=False, mono=False, anchor="start", spacing=None):
        attrs = [f'x="{_num(x)}" y="{_num(y)}" font-size="{_num(size)}"', self.paint(role)]
        if bold:
            attrs.append('font-weight="700"')
        if mono:
            attrs.append(f'font-family="{MONO}"')
        if anchor != "start":
            attrs.append(f'text-anchor="{anchor}"')
        if spacing:
            attrs.append(f'letter-spacing="{spacing}"')
        self.parts.append(f'<text {" ".join(attrs)}>{esc(clean(value))}</text>')

    def rect(self, x, y, width, height, radius, fill=None, stroke=None, stroke_width=None):
        extra = f' stroke-width="{_num(stroke_width)}"' if stroke_width else ""
        self.parts.append(f'<rect x="{_num(x)}" y="{_num(y)}" width="{_num(width)}" height="{_num(height)}" '
                          f'rx="{_num(radius)}" {self.paint(fill, stroke)}{extra}/>')

    def rule(self, y):
        self.parts.append(f'<path d="M{_num(self.left)} {_num(y)}H{_num(self.right)}" {self.paint(stroke="ke")}/>')

    def arrow(self, x, baseline, size, direction, role):
        """Tam giác tăng, giảm (hay ô vuông khi đứng giá) vẽ bằng hình, không phụ thuộc font."""
        top, bottom = baseline - size * 0.9, baseline - 1
        if direction == "up":
            d = f"M{_num(x)} {_num(bottom)}H{_num(x + size)}L{_num(x + size / 2)} {_num(top)}Z"
        elif direction == "down":
            d = f"M{_num(x)} {_num(top)}H{_num(x + size)}L{_num(x + size / 2)} {_num(bottom)}Z"
        else:
            inset = size * 0.2
            d = (f"M{_num(x + inset)} {_num(top + inset)}H{_num(x + size - inset)}V{_num(bottom - inset)}"
                 f"H{_num(x + inset)}Z")
        self.parts.append(f'<path d="{d}" {self.paint(role)}/>')

    def sparkline(self, values, x, y, width, height, role):
        """Đường giá và vùng tô nhạt bên dưới. Điểm cuối có chấm tròn."""
        low, high = min(values), max(values)
        step = width / (len(values) - 1)
        points = [(x + index * step, y + height / 2 if high == low else y + height - (value - low) / (high - low) * height)
                  for index, value in enumerate(values)]
        line = " ".join(f"{_num(px)},{_num(py)}" for px, py in points)
        bottom = _num(y + height)
        self.parts.append(f'<path d="M{_num(x)} {bottom}L{line.replace(" ", "L")}L{_num(x + width)} {bottom}Z" '
                          f'{self.paint(role)} fill-opacity="0.13"/>')
        self.parts.append(f'<polyline points="{line}" {self.paint(stroke=role)} stroke-width="2" '
                          'stroke-linejoin="round" stroke-linecap="round"/>')
        last_x, last_y = points[-1]
        self.parts.append(f'<circle cx="{_num(last_x)}" cy="{_num(last_y)}" r="3" {self.paint(role)}/>')

    def svg(self, height, title, desc):
        inner_w, inner_h = self.width - SHADOW - 2, height - SHADOW - 2
        head = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{height}" '
            f'viewBox="0 0 {self.width} {height}" role="img" aria-labelledby="the-tieu-de the-mo-ta" xml:lang="vi" '
            f'font-family="{SANS}">',
            f'<title id="the-tieu-de">{esc(clean(title))}</title>',
            f'<desc id="the-mo-ta">{esc(clean(desc))}</desc>',
        ]
        if self.theme == "tu-dong":
            head.append(f"<style>{DARK_STYLE}</style>")
        frame = Card(self.width, self.theme)
        frame.rect(1 + SHADOW, 1 + SHADOW, inner_w, inner_h, RADIUS, fill="bong")
        frame.rect(1, 1, inner_w, inner_h, RADIUS, fill="nen", stroke="vien", stroke_width=2)
        return "\n".join(head + frame.parts + self.parts + ["</svg>", ""])

    def footer_y(self, height):
        return height - SHADOW - 1 - 16


# --- Số liệu cho thẻ ---


def _closes(quote):
    """Giá đóng cửa các phiên gần nhất, nếu market.parse_history có giữ lại (khoá "closes")."""
    values = quote.get("closes")
    if not isinstance(values, (list, tuple)) or len(values) < 2:
        return None
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
               for value in values):
        return None
    return list(values[-market.SPARK_POINTS:])


def market_view(quote):
    """Số cho thẻ thị trường từ market.Market.current(). None khi chưa có số."""
    if not isinstance(quote, dict) or not quote.get("value") or not quote.get("change"):
        return None
    direction = quote.get("direction") if quote.get("direction") in ("up", "down", "flat") else "flat"
    view = {"value": str(quote["value"]), "percent": str(quote["change"]), "direction": direction,
            "date": str(quote.get("date") or ""), "change": str(quote["change"]), "series": None,
            "period": None, "period_direction": "flat", "sessions": 0}
    closes = _closes(quote)
    if closes:
        diff = closes[-1] - closes[-2]
        sign = "+" if diff > 0 else ""
        view["change"] = f"{sign}{market.vn_number(diff)} ({view['percent']})"
        period = (closes[-1] - closes[0]) / closes[0] * 100
        view.update(series=closes, sessions=len(closes),
                    period=("+" if period > 0 else "") + market.vn_number(period) + "%",
                    period_direction="up" if period > 0 else "down" if period < 0 else "flat")
    else:
        # Số cũ chưa có "closes": dựng lại từ dãy vạch ▁..█ (8 mức) mà market.sparkline đã vẽ.
        levels = [market.SPARK_BARS.index(char) for char in str(quote.get("spark") or "") if char in market.SPARK_BARS]
        if len(levels) >= 2:
            view.update(series=levels, sessions=len(levels))
    return view


def _change_words(view):
    """Thay đổi viết thành chữ cho trình đọc màn hình: "tăng 0,71%", "giảm 0,80%", "không đổi"."""
    word = {"up": "tăng", "down": "giảm"}.get(view["direction"])
    return f"{word} {view['percent'].lstrip('+-')}" if word else "không đổi so với phiên trước"


ROLE = {"up": "tang", "down": "giam", "flat": "dung"}


def market_card(quote, theme=DEFAULT_THEME, width=WIDTHS[DEFAULT_WIDTH]):
    """(svg, có số chưa)."""
    card = Card(width, theme)
    view = market_view(quote)
    height = 132
    left, right, foot = card.left, card.right, card.footer_y(height)
    card.text(left, 30, "VN-Index", 13.5, "chu", bold=True)
    card.text(left, foot, "hoangphucle.com/thi-truong", 12, "nhan", bold=True)
    if view is None:
        card.text(left, 66, "Đang cập nhật", 22, "phu", bold=True)
        card.text(left, 89, ellipsize("Số sẽ hiện khi trang lấy được phiên mới.", 12.5, right - left), 12.5, "mo")
        return card.svg(height, "VN-Index: đang cập nhật",
                        "Thẻ tự cập nhật từ hoangphucle.com/thi-truong. Trang chưa có số của phiên gần nhất."), False
    card.text(right, 30, f"Phiên {view['date']}", 11.5, "mo", mono=True, anchor="end")
    card.text(right, foot, "Nguồn: VNDirect", 11, "mo", anchor="end")
    card.text(left, 68, view["value"], 30, "chu", bold=True, mono=True)
    role = ROLE[view["direction"]]
    card.arrow(left, 92, 11, view["direction"], role)
    card.text(left + 16, 92, view["change"], 14, role, bold=True, mono=True)
    if view["series"]:
        label = f"{view['sessions']} phiên" + (f" {view['period']}" if view["period"] else "")
        spark_left = left + max(text_width(view["value"], 30, mono=True), text_width(view["change"], 14, mono=True) + 16)
        spark_left = max(spark_left + 24, right - 190)
        if right - spark_left >= 60:
            spark_role = ROLE[view["period_direction"]] if view["period"] else "nhan"
            card.sparkline(view["series"], spark_left, 42, right - spark_left, 34, spark_role)
            card.text(right, 92, label, 11, "mo", mono=True, anchor="end")
    title = f"VN-Index {view['value']}, {_change_words(view)}"
    if view["date"]:
        title += f" (phiên {view['date']})"
    return card.svg(height, title, "Thẻ tự cập nhật từ hoangphucle.com/thi-truong. Nguồn số liệu: VNDirect. "
                                   "Không phải lời khuyên đầu tư."), True


def _post_date(post):
    day = post.get("date")
    return day.strftime("%d/%m/%Y") if hasattr(day, "strftime") else clean(day)


def analysis_card(post, theme=DEFAULT_THEME, width=WIDTHS[DEFAULT_WIDTH]):
    """(svg, có bài chưa)."""
    card = Card(width, theme)
    height = 150
    left, right, foot = card.left, card.right, card.footer_y(height)
    if not post or not clean(post.get("title")):
        card.text(left, foot, "hoangphucle.com/phan-tich", 12, "nhan", bold=True)
        card.text(left, 30, "Phân tích", 13.5, "chu", bold=True)
        card.text(left, 70, "Đang cập nhật", 22, "phu", bold=True)
        card.text(left, 94, ellipsize("Bài phân tích mới sẽ tự hiện ở đây.", 12.5, right - left), 12.5, "mo")
        return card.svg(height, "Phân tích: đang cập nhật",
                        "Thẻ tự cập nhật từ hoangphucle.com/phan-tich. Chưa có bài nào."), False
    kind = ellipsize(clean(post.get("kind_name")) or "Phân tích", 11.5, (right - left) / 2, bold=True)
    pill = text_width(kind, 11.5, bold=True) + 18
    card.rect(left, 15, pill, 22, 11, fill="nen-nhan")
    card.text(left + 9, 30, kind, 11.5, "nhan", bold=True)
    date = _post_date(post)
    card.text(right, 30, date, 11.5, "mo", mono=True, anchor="end")
    title = clean(post["title"])
    lines = wrap(title, 18, right - left, 2, bold=True)
    for number, line in enumerate(lines):
        card.text(left, 64 + number * 24, line, 18, "chu", bold=True)
    summary = clean(post.get("summary"))
    if len(lines) == 1 and summary:
        card.text(left, 88, ellipsize(summary, 13, right - left), 13, "mo")
    # Chân thẻ: link mục Phân tích bên trái, "Đọc bài" bên phải. Thẻ hẹp thì bỏ số phút, rồi rút link còn tên miền.
    minutes = post.get("minutes")
    hints = ([f"Đọc bài ({minutes} phút) →"] if isinstance(minutes, int) and minutes > 0 else []) + ["Đọc bài →"]
    site = "hoangphucle.com/phan-tich"
    for hint in hints:
        if text_width(site, 12, bold=True) + text_width(hint, 12.5, bold=True) + 16 <= right - left:
            break
    else:
        site = "hoangphucle.com"
    card.text(left, foot, site, 12, "nhan", bold=True)
    card.text(right, foot, hint, 12.5, "nhan", bold=True, anchor="end")
    return card.svg(height, f"Bài phân tích mới: {title}",
                    f"{clean(post.get('kind_name'))}, đăng ngày {date} trên hoangphucle.com/phan-tich."), True


def combo_card(quote, post, doing=(), theme=DEFAULT_THEME, width=WIDTHS[DEFAULT_WIDTH]):
    """(svg, đủ số chưa). doing: [(nhãn, nội dung)] của trang Đang diễn ra, mục trống thì không truyền vào."""
    card = Card(width, theme)
    left, right = card.left, card.right
    card.text(left, 30, "Hoàng Phúc", 14.5, "chu", bold=True)
    card.text(right, 30, "hoangphucle.com", 11.5, "nhan", bold=True, mono=True, anchor="end")
    card.rule(44)

    view = market_view(quote)
    session = f"phiên {view['date']}" if view and view["date"] else ""
    card.text(left, 64, "VN-Index", 12, "mo", bold=True)
    if session:
        card.text(left + text_width("VN-Index", 12, bold=True) + 6, 64, session, 11, "mo", mono=True)
    if view:
        card.text(left, 92, view["value"], 24, "chu", bold=True, mono=True)
        role = ROLE[view["direction"]]
        x = left + text_width(view["value"], 24, mono=True) + 10
        card.arrow(x, 91, 10, view["direction"], role)
        card.text(x + 14, 91, view["percent"], 13, role, bold=True, mono=True)
        spark_left = max(x + 14 + text_width(view["percent"], 13, mono=True) + 18, right - 150)
        if view["series"] and right - spark_left >= 50:
            spark_role = ROLE[view["period_direction"]] if view["period"] else "nhan"
            card.sparkline(view["series"], spark_left, 58, right - spark_left, 32, spark_role)
    else:
        card.text(left, 90, "Đang cập nhật", 16, "phu", bold=True)
    card.rule(108)

    y = 128
    title = clean(post.get("title")) if post else ""
    if title:
        label = "Phân tích mới"
        card.text(left, y, label, 12, "mo", bold=True)
        meta = f"{clean(post.get('kind_name'))} · {_post_date(post)}".strip(" ·")
        x = left + text_width(label, 12, bold=True) + 8
        card.text(x, y, ellipsize(meta, 11.5, right - x), 11.5, "mo")
        for line in wrap(title, 15.5, right - left, 2, bold=True):
            y += 22
            card.text(left, y, line, 15.5, "chu", bold=True)
    else:
        card.text(left, y, "Phân tích mới", 12, "mo", bold=True)
        y += 22
        card.text(left, y, "Đang cập nhật", 15.5, "phu", bold=True)

    items = [(clean(label), clean(value)) for label, value in doing if clean(value)]
    if items:
        y += 16
        card.rule(y)
        y += 4
        column = max(text_width(label, 12, bold=True) for label, _ in items) + 10
        for label, value in items:
            y += 22
            card.text(left, y, label, 12, "mo", bold=True)
            card.text(left + column, y, ellipsize(value, 13, right - left - column), 13, "phu")
    height = y + 20 + SHADOW + 1
    parts = [f"VN-Index {view['value']} ({view['percent']})" if view else "VN-Index đang cập nhật"]
    if title:
        parts.append(f"bài mới: {title}")
    parts += [f"{label.lower()}: {value}" for label, value in items]
    return card.svg(height, "Hoàng Phúc. " + "; ".join(parts),
                    "Thẻ tự cập nhật từ hoangphucle.com. Không phải lời khuyên đầu tư."), bool(view and title)


def draw(name, theme, width, quote=None, post=None, doing=()):
    """(svg, có đủ số chưa) cho thẻ name (một trong CARDS)."""
    if name == "thi-truong":
        return market_card(quote, theme, width)
    if name == "phan-tich":
        return analysis_card(post, theme, width)
    return combo_card(quote, post, doing, theme, width)


def svg_response(svg, request):
    """Trả ảnh kèm ETag. Trình duyệt hay proxy hỏi lại bằng If-None-Match thì nhận 304, không phải tải lại."""
    body = svg.encode("utf-8")
    response = Response(body, content_type=CONTENT_TYPE)
    response.set_etag(hashlib.sha256(body).hexdigest()[:32])
    return response.make_conditional(request)


# --- Trang /the ---

GALLERY = (
    ("thi-truong", "Thị trường", "/thi-truong", "Thị trường",
     "VN-Index phiên gần nhất: điểm, mức thay đổi, biểu đồ 30 phiên và ngày của phiên."),
    ("phan-tich", "Phân tích mới", "/phan-tich", "Phân tích mới",
     "Bài phân tích mới nhất: loại bài, ngày đăng và tiêu đề (dài thì gọn trong 2 dòng)."),
    ("tong-hop", "Tổng hợp", "/", "Hoàng Phúc",
     "Gộp VN-Index, bài phân tích mới và mục Đang đọc, Đang làm của trang Đang diễn ra."),
)


def gallery(site_url):
    """Các thẻ cho trang /the: ảnh xem thử và đoạn mã để chép."""
    cards = []
    for key, name, path, alt, about in GALLERY:
        image = f"{site_url}/the/{key}.svg"
        link = site_url + (path if path != "/" else "")
        cards.append({
            "key": key, "name": name, "about": about, "path": f"/the/{key}.svg",
            "markdown": f"[![{alt}]({image})]({link})",
            "html": f'<a href="{link}"><img src="{image}" width="{WIDTHS[DEFAULT_WIDTH]}" alt="{alt} trên hoangphucle.com"></a>',
        })
    return cards


def picture_snippet(site_url, key="tong-hop", alt="Hoàng Phúc"):
    """Đoạn <picture> cho README GitHub: theo đúng giao diện người xem chọn trên GitHub, không theo máy."""
    image = f"{site_url}/the/{key}.svg"
    return (f"<picture>\n"
            f'  <source media="(prefers-color-scheme: dark)" srcset="{image}?giao-dien=toi">\n'
            f'  <img src="{image}?giao-dien=sang" width="{WIDTHS[DEFAULT_WIDTH]}" alt="{alt} trên hoangphucle.com">\n'
            f"</picture>")
