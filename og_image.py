"""Ảnh xem trước riêng cho từng trang khi chia sẻ lên Facebook, Zalo, X (học từ Vercel, GitHub).

Vẽ bằng Pillow, kiểu Terminal: nền đen, dòng lệnh xanh, tiêu đề lớn, tên miền ở dưới.
Thiếu Pillow thì available() trả về False và trang dùng ảnh chung static/og.png, không hỏng gì.
Font JetBrains Mono (giấy phép Apache 2.0) nằm trong thư mục fonts/, kèm file giấy phép.
"""
import hashlib
import io
from math import cos, radians, sin
import random
import threading
from collections import OrderedDict
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
WIDTH, HEIGHT = 1200, 630
CACHE_MAX = 64
TITLE_MAX = 140

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow chưa cài: dùng ảnh chung.
    Image = None

_cache = OrderedDict()
_lock = threading.Lock()


def available():
    return Image is not None and (FONTS / "JetBrainsMono-Bold.ttf").is_file()


def _font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def _pieces(draw, word, font, width):
    """Một chữ dài hơn cả dòng (tên file, link, tên nối bằng gạch ngang) thì cắt thành nhiều mảnh vừa dòng."""
    pieces = []
    while len(word) > 1 and draw.textlength(word, font=font) > width:
        cut = len(word) - 1
        while cut > 1 and draw.textlength(word[:cut], font=font) > width:
            cut -= 1
        pieces.append(word[:cut])
        word = word[cut:]
    return pieces + [word]


def _wrap(draw, text, font, width, lines_max):
    """Ngắt dòng theo chữ, không vượt quá chiều ngang. Dài quá thì cắt và thêm dấu …"""
    words = [piece for word in text.split() for piece in _pieces(draw, word, font, width)]
    lines, line = [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
        if len(lines) == lines_max:
            break
    if line and len(lines) < lines_max:
        lines.append(line)
    if len(lines) == lines_max and " ".join(lines) != " ".join(words):
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines


SECTION_ACCENTS = (
    (("thi-truong", "thị trường", "vn30", "quote"), (16, 219, 139)),
    (("doc-tin", "đọc tin", "rss", "news"), (34, 211, 238)),
    (("vuon", "vườn", "til", "garden"), (45, 212, 191)),
    (("sach", "sách", "books"), (251, 191, 36)),
    (("luu-but", "lưu bút", "guestbook"), (251, 113, 133)),
    (("tinh", "công cụ", "calc"), (167, 139, 250)),
)


def _accent_for(command, eyebrow):
    probe = f"{command} {eyebrow}".lower()
    for keys, rgb in SECTION_ACCENTS:
        if any(k in probe for k in keys):
            return rgb
    return (61, 255, 122)


def render(title, command="cat README.txt", subtitle="", eyebrow=""):
    """Trả về bytes của ảnh PNG 1200x630. Cùng nội dung thì lấy lại từ bộ nhớ, không vẽ lại."""
    title = " ".join((title or "hoangphucle.com").split())[:TITLE_MAX]
    key = hashlib.sha256("\0".join((title, command, subtitle, eyebrow)).encode()).hexdigest()
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]

    accent = _accent_for(command, eyebrow)
    image = Image.new("RGB", (WIDTH, HEIGHT), (5, 8, 5))
    draw = ImageDraw.Draw(image)
    # Mưa ký tự mờ ở nền, cố định theo tiêu đề để cùng trang luôn ra cùng ảnh.
    rain = random.Random(key)
    small = _font("JetBrainsMono-Regular.ttf", 18)
    for column in range(0, WIDTH, 30):
        top = rain.randint(-400, HEIGHT)
        for row in range(rain.randint(4, 14)):
            shade = max(20, 90 - row * 7)
            draw.text((column, top + row * 24), rain.choice("01{}[]<>/\\|=+-*#$%&;:?!~^ABCDEF"),
                      font=small, fill=(10, shade, 30))
    # Khung cửa sổ dòng lệnh.
    draw.rectangle((60, 60, WIDTH - 60, HEIGHT - 60), fill=(4, 10, 6), outline=(42, 90, 58), width=2)
    draw.rectangle((60, 60, WIDTH - 60, 104), fill=(10, 22, 14))
    for index, color in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        draw.ellipse((84 + index * 26, 74, 100 + index * 26, 90), fill=color)
    draw.text((180, 71), "visitor@hoangphucle.com: ~", font=_font("JetBrainsMono-Regular.ttf", 20), fill=(143, 181, 154))

    prompt = _font("JetBrainsMono-Regular.ttf", 28)
    draw.text((100, 140), "$ ", font=prompt, fill=accent)
    draw.text((100 + draw.textlength("$ ", font=prompt), 140), command[:60], font=prompt, fill=(215, 245, 223))

    y = 200
    if eyebrow:
        draw.text((100, y), eyebrow.upper()[:50], font=_font("JetBrainsMono-Bold.ttf", 24), fill=accent)
        y += 44
    for size, lines_max in ((68, 3), (56, 3), (46, 4)):
        font = _font("JetBrainsMono-Bold.ttf", size)
        lines = _wrap(draw, title, font, WIDTH - 200, lines_max)
        if len(lines) < lines_max or size == 46:
            break
    for line in lines:
        draw.text((100, y), line, font=font, fill=(234, 255, 240))
        y += int(size * 1.18)
    if subtitle:
        y += 18
        sub_font = _font("JetBrainsMono-Regular.ttf", 26)
        for line in _wrap(draw, subtitle, sub_font, WIDTH - 200, 2):
            if y > HEIGHT - 150:
                break
            draw.text((100, y + 10), line, font=sub_font, fill=(185, 220, 195))
            y += 36
    # Tên miền và một ô sáng như con trỏ dòng lệnh.
    footer = _font("JetBrainsMono-Bold.ttf", 30)
    draw.text((100, HEIGHT - 120), "hoangphucle.com", font=footer, fill=accent)
    cursor_x = 100 + draw.textlength("hoangphucle.com", font=footer) + 10
    draw.rectangle((cursor_x, HEIGHT - 116, cursor_x + 16, HEIGHT - 86), fill=accent)

    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    data = buffer.getvalue()
    with _lock:
        _cache[key] = data
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return data


def tet_card(name, wish):
    """Thiệp Tết Đinh Mùi 1200 x 630: nền đỏ son, hoa mai vàng, lời chúc và tên người nhận. None khi thiếu Pillow.
    Giữ trong bộ nhớ đệm như ảnh xem trước (cùng tên và lời chúc thì vẽ một lần)."""
    if not available():
        return None
    key = ("tet", name, wish)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    image = Image.new("RGB", (WIDTH, HEIGHT), (150, 18, 24))
    draw = ImageDraw.Draw(image)
    for row in range(HEIGHT):  # Nền đỏ son đậm dần xuống dưới.
        shade = int(150 - row * 50 / HEIGHT)
        draw.line([(0, row), (WIDTH, row)], fill=(shade, 14, 22))
    rng = random.Random(hashlib.sha256(f"{name}|{wish}".encode()).hexdigest())
    for _ in range(26):  # Hoa mai: năm cánh vàng quanh nhụy cam.
        top = rng.random() < 0.6
        # Hoa ở dải trên, hay ở hai góc dưới, không đè lên chữ ở giữa.
        cx = rng.randint(30, WIDTH - 30) if top else rng.choice((rng.randint(30, 300), rng.randint(900, WIDTH - 30)))
        cy, size = (rng.randint(20, 140) if top else rng.randint(470, 610)), rng.randint(10, 22)
        for petal in range(5):
            angle = petal * 72 + rng.randint(0, 20)
            px, py = cx + cos(radians(angle)) * size * 0.8, cy + sin(radians(angle)) * size * 0.8
            draw.ellipse([px - size * 0.55, py - size * 0.55, px + size * 0.55, py + size * 0.55], fill=(250, 204, 21))
        draw.ellipse([cx - size * 0.3, cy - size * 0.3, cx + size * 0.3, cy + size * 0.3], fill=(234, 88, 12))
    gold, cream = (250, 204, 21), (255, 247, 230)
    draw.rectangle([40, 40, WIDTH - 40, HEIGHT - 40], outline=gold, width=3)
    draw.text((WIDTH // 2, 200), "Chúc mừng năm mới", font=_font("JetBrainsMono-Bold.ttf", 64), fill=gold, anchor="mm")
    draw.text((WIDTH // 2, 262), "Tết Đinh Mùi 2027", font=_font("JetBrainsMono-Regular.ttf", 30), fill=cream, anchor="mm")
    draw.text((WIDTH // 2, 345), f"Gửi {name}", font=_font("JetBrainsMono-Regular.ttf", 34), fill=cream, anchor="mm")
    draw.text((WIDTH // 2, 420), wish, font=_font("JetBrainsMono-Bold.ttf", 52), fill=gold, anchor="mm")
    draw.text((WIDTH // 2, 540), "hoangphucle.com/tet", font=_font("JetBrainsMono-Regular.ttf", 22), fill=(253, 186, 116), anchor="mm")
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    data = buffer.getvalue()
    with _lock:
        _cache[key] = data
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return data
