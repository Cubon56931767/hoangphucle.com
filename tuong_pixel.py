"""Tường pixel (/tuong-pixel): tấm tường 48 x 48 ô mà mọi khách cùng tô, mỗi người một ô mỗi phút.

Ba bảng trong cơ sở dữ liệu của trang:
- pixel_cells: màu hiện tại của từng ô đã từng được tô (color = -1 là ô trống lại, sau khi quản trị xoá hay hoàn tác)
  và số phiên (version) của lần đổi gần nhất. Bản tin thay đổi (?tu=<phiên>) chỉ cần đọc bảng này.
- pixel_log: nhật ký chỉ thêm, không sửa: mỗi lần một ô đổi màu là một dòng, kể cả khi quản trị hoàn tác hay xoá
  trắng, nên dựng lại được tường ở bất kỳ lúc nào trong 90 ngày. Mã dòng chính là số phiên.
  Dòng của khách giữ hai mã không đọc ngược được: visitor (từ chuỗi ngẫu nhiên trong cookie phiên site_session) và
  ip (mã IP, chính là app.visitor_id()). Không bao giờ lưu IP thật. Dòng cũ hơn 90 ngày bị xoá; riêng dòng cuối cùng
  của mỗi ô (để còn biết màu ô lúc đó) được giữ lại nhưng xoá trắng hai mã.
- pixel_days: ngày nào đã dựng đoạn tua nhanh, có bao nhiêu lượt tô và bao nhiêu người tô.

Ảnh tua nhanh (GIF và ảnh tĩnh khung cuối) nằm ngoài mã nguồn, ở content/tuong-pixel/ (đổi bằng TUONG_PIXEL_DIR),
do loop() trong serve.py dựng sau nửa đêm giờ Việt Nam. Thư mục này không vào git, và dua-len-that.sh phải --exclude nó.

Biến trong .env (đều không bắt buộc): TUONG_PIXEL_GIAY (giây chờ giữa hai lần tô, mặc định 60),
TUONG_PIXEL_CUNG_IP (số lần tô tối đa của một mã IP trong khoảng chờ đó, mặc định 4, vì nhiều người dùng chung IP
của nhà mạng), TUONG_PIXEL_BAO (số lượt tô trong 10 phút thì báo Telegram, mặc định 120).
"""
import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path

import ban_chu
from gio import TIMEZONE
from terminal_card import SITE_URL, wrap

BASE_DIR = Path(__file__).resolve().parent
SIZE = 48
CELLS = SIZE * SIZE
BLANK = -1
BLANK_CHAR = "."
DIGITS = "0123456789abcdef"
# 16 màu, định nghĩa một lần ở đây. Trang, JSON, ảnh PNG, GIF và bản chữ đều lấy từ bảng này.
# Độ sáng vừa phải nên đứng được trên cả nền tối (Terminal) lẫn nền sáng (Studio).
PALETTE = (
    ("#f5f2eb", "Trắng"),
    ("#a8a29e", "Xám nhạt"),
    ("#57534e", "Xám đậm"),
    ("#0c0a09", "Đen"),
    ("#e5484d", "Đỏ"),
    ("#f76b15", "Cam"),
    ("#ffc53d", "Vàng"),
    ("#a3e635", "Xanh nõn chuối"),
    ("#30a46c", "Xanh lá"),
    ("#12a594", "Xanh ngọc"),
    ("#3ea8f5", "Xanh da trời"),
    ("#3e63dd", "Xanh dương"),
    ("#8e4ec6", "Tím"),
    ("#e93d82", "Hồng"),
    ("#9a5b2f", "Nâu"),
    ("#ffc8a8", "Hồng đào"),
)
# Ô trống: cùng một màu tối ở mọi nơi (trang ở cả giao diện sáng lẫn tối, PNG, GIF), để tranh ai vẽ cũng hiện giống
# nhau với mọi người xem. Trên trang, ô trống còn có đường kẻ, nên ô tô màu Đen vẫn phân biệt được. Trùng --tp-trong
# trong frontend/styles/pages/tuong-pixel.css.
IMAGE_BLANK = "#1b2420"
BAR_BACK = "#0b100d"
BAR_FRONT = "#3dff7a"
COOLDOWN_SECONDS = 60
SAME_IP_MAX = 4
KEEP_DAYS = 90
# Nhiều thay đổi hơn chừng này thì gửi lại cả tường, gọn hơn danh sách.
FEED_MAX = 600
SPIKE_WINDOW = 600
SPIKE_PAINTS = 120
NOTICE_GAP = 3600
NOTICE_KEY = "tuong_pixel_bao_luc"
PNG_SCALE = 10
GIF_SCALE = 6
GIF_BAR = 6
GIF_FRAMES = 80
GIF_STEPS_MS = 3200
GIF_FIRST_MS = 700
GIF_LAST_MS = 2200
GALLERY_DAYS = 30
CATCH_UP_DAYS = 7
CHECK_SECONDS = 600
RECENT_SHOWN = 40
TOP_SHOWN = 15
KIND_PAINT = "ve"
KIND_ADMIN = "quan-tri"
NUMBER = re.compile(r"0|[1-9][0-9]?")
SINCE = re.compile(r"[0-9]{1,15}")
HASH = re.compile(r"[0-9a-f]{32}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")

SCHEMA = """
CREATE TABLE IF NOT EXISTS pixel_cells (
    x INTEGER NOT NULL CHECK (x BETWEEN 0 AND 47),
    y INTEGER NOT NULL CHECK (y BETWEEN 0 AND 47),
    color INTEGER NOT NULL CHECK (color BETWEEN -1 AND 15),
    version INTEGER NOT NULL,
    PRIMARY KEY (x, y)
);
CREATE INDEX IF NOT EXISTS pixel_cells_version ON pixel_cells (version);
CREATE TABLE IF NOT EXISTS pixel_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x INTEGER NOT NULL CHECK (x BETWEEN 0 AND 47),
    y INTEGER NOT NULL CHECK (y BETWEEN 0 AND 47),
    color INTEGER NOT NULL CHECK (color BETWEEN -1 AND 15),
    at REAL NOT NULL,
    visitor TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 've' CHECK (kind IN ('ve', 'quan-tri'))
);
CREATE INDEX IF NOT EXISTS pixel_log_at ON pixel_log (at);
CREATE INDEX IF NOT EXISTS pixel_log_cell ON pixel_log (x, y);
CREATE INDEX IF NOT EXISTS pixel_log_visitor ON pixel_log (visitor, at);
CREATE INDEX IF NOT EXISTS pixel_log_ip ON pixel_log (ip, at);
CREATE TABLE IF NOT EXISTS pixel_days (
    day TEXT PRIMARY KEY,
    paints INTEGER NOT NULL,
    painters INTEGER NOT NULL,
    made_at REAL NOT NULL
);
"""

log = logging.getLogger("site.tuong_pixel")


# --- Cấu hình ---


def _env_int(name, default, low, high):
    try:
        value = int(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return min(max(value, low), high)


def cooldown():
    """Số giây mỗi khách phải chờ giữa hai lần tô."""
    return _env_int("TUONG_PIXEL_GIAY", COOLDOWN_SECONDS, 1, 86400)


def same_ip_max():
    return _env_int("TUONG_PIXEL_CUNG_IP", SAME_IP_MAX, 1, 1000)


def spike_paints():
    return _env_int("TUONG_PIXEL_BAO", SPIKE_PAINTS, 1, 1_000_000)


def folder():
    return Path(os.environ.get("TUONG_PIXEL_DIR") or BASE_DIR / "content" / "tuong-pixel")


def palette():
    return [{"ma": index, "mau": color, "ten": name} for index, (color, name) in enumerate(PALETTE)]


def color_name(color):
    return PALETTE[color][1] if 0 <= color < len(PALETTE) else "ô trống"


# --- Nhận diện khách: cookie ngẫu nhiên và mã IP, không giữ gì đọc ngược được ---


def new_token():
    return secrets.token_urlsafe(18)


def valid_token(token):
    return isinstance(token, str) and bool(TOKEN.fullmatch(token))


def visitor_hash(secret, token):
    """Mã của khách: HMAC chuỗi ngẫu nhiên trong cookie bằng SECRET_KEY, như mã IP ở app.visitor_id()."""
    return hmac.new(secret.encode(), f"tuong-pixel:{token}".encode(), hashlib.sha256).hexdigest()[:32]


# --- Đọc tường ---


@contextmanager
def _write(db):
    """Khoá ghi ngay từ đầu, để hai khách tô cùng lúc không lọt qua kiểm tra thời gian chờ."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def version(db):
    return db.execute("SELECT COALESCE(MAX(id), 0) FROM pixel_log").fetchone()[0]


def grid(db):
    """Cả tường thành chuỗi 2304 ký tự, hàng trên cùng trước: "." là ô trống, "0" tới "f" là số màu."""
    cells = [BLANK_CHAR] * CELLS
    for x, y, color in db.execute("SELECT x, y, color FROM pixel_cells WHERE color >= 0"):
        cells[y * SIZE + x] = DIGITS[color]
    return "".join(cells)


def changes(db, since, upto):
    """[[x, y, màu], ...] của các ô đổi sau phiên since (tới hết phiên upto). Nhiều quá thì None."""
    rows = db.execute(
        "SELECT x, y, color FROM pixel_cells WHERE version > ? AND version <= ? ORDER BY version LIMIT ?",
        (since, upto, FEED_MAX + 1),
    ).fetchall()
    if len(rows) > FEED_MAX:
        return None
    return [[row[0], row[1], row[2]] for row in rows]


def parse_since(value):
    return int(value) if isinstance(value, str) and SINCE.fullmatch(value) else None


def state(db, since=None, wait=0):
    """Dữ liệu cho /tuong-pixel.json. Đọc số phiên trước rồi mới đọc ô, nên khách không bao giờ bỏ sót thay đổi."""
    current = version(db)
    data = {"phien": current, "cho": wait, "nghi": cooldown()}
    if since is not None and 0 <= since <= current:
        found = changes(db, since, current)
        if found is not None:
            data["doi"] = found
            return data
    data.update({"rong": SIZE, "cao": SIZE, "luoi": grid(db), "bang_mau": palette()})
    return data


def wait_left(db, visitor, ip, now):
    """Số giây khách còn phải chờ (số nguyên, 0 là tô được ngay).
    Theo cookie: mỗi khách một ô mỗi khoảng chờ. Theo mã IP: tối đa same_ip_max() ô mỗi khoảng chờ, vì người dùng
    mạng di động hay chung một IP. Xoá cookie để tô tiếp thì vướng giới hạn theo IP."""
    window = cooldown()
    left = 0.0
    if visitor:
        last = db.execute("SELECT MAX(at) FROM pixel_log WHERE visitor = ? AND kind = ?",
                          (visitor, KIND_PAINT)).fetchone()[0]
        if last is not None:
            left = max(left, last + window - now)
    if ip:
        limit = same_ip_max()
        rows = db.execute(
            "SELECT at FROM pixel_log WHERE ip = ? AND kind = ? AND at > ? ORDER BY at DESC LIMIT ?",
            (ip, KIND_PAINT, now - window, limit),
        ).fetchall()
        if len(rows) >= limit:
            left = max(left, rows[-1][0] + window - now)
    return math.ceil(left) if left > 0 else 0


def parse_paint(form):
    """(x, y, màu) từ form, hoặc None. Chỉ nhận số viết thẳng (không dấu, không số 0 thừa ở đầu) và trong khung."""
    values = []
    for name, limit in (("x", SIZE), ("y", SIZE), ("mau", len(PALETTE))):
        raw = form.get(name, "")
        if not isinstance(raw, str) or not NUMBER.fullmatch(raw) or int(raw) >= limit:
            return None
        values.append(int(raw))
    return tuple(values)


# --- Ghi ---


def _record(db, todo, now, visitor="", ip="", kind=KIND_ADMIN):
    """Ghi từng ô vào nhật ký rồi vào bảng ô. Gọi bên trong _write()."""
    last = 0
    for x, y, color in todo:
        last = db.execute(
            "INSERT INTO pixel_log (x, y, color, at, visitor, ip, kind) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (x, y, color, now, visitor, ip, kind),
        ).lastrowid
        db.execute(
            "INSERT INTO pixel_cells (x, y, color, version) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (x, y) DO UPDATE SET color = excluded.color, version = excluded.version",
            (x, y, color, last),
        )
    return last


def _spike(db, now):
    """Tin báo Telegram khi tường bị tô dồn dập, tối đa một tin mỗi giờ (giờ báo gần nhất lưu trong bảng settings)."""
    count = db.execute("SELECT COUNT(*) FROM pixel_log WHERE at > ? AND kind = ?",
                       (now - SPIKE_WINDOW, KIND_PAINT)).fetchone()[0]
    if count < spike_paints():
        return None
    row = db.execute("SELECT value FROM settings WHERE key = ?", (NOTICE_KEY,)).fetchone()
    try:
        last = float(row[0]) if row else 0.0
    except (TypeError, ValueError):
        last = 0.0
    if 0 <= now - last < NOTICE_GAP:
        return None
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
               (NOTICE_KEY, repr(now)))
    people, ips = db.execute(
        "SELECT COUNT(DISTINCT visitor), COUNT(DISTINCT ip) FROM pixel_log WHERE at > ? AND kind = ?",
        (now - SPIKE_WINDOW, KIND_PAINT),
    ).fetchone()
    return (f"Tường pixel đang bị tô dồn dập: {count} lượt trong {SPIKE_WINDOW // 60} phút qua, từ {people} khách "
            f"({ips} mã IP). Xem và hoàn tác ở {SITE_URL}/admin/tuong-pixel")


def paint(db, x, y, color, visitor, ip, now=None):
    """Khách tô một ô. Trả về (mã HTTP, dữ liệu gửi khách, tin báo Telegram hoặc None)."""
    now = time.time() if now is None else now
    # Xem trước khi khoá ghi, để ai bấm dồn lúc đang phải chờ cũng không giữ khoá của cả cơ sở dữ liệu.
    left = wait_left(db, visitor, ip, now)
    if left:
        return 429, {"ok": False, "cho": left, "loi": f"Bạn vừa tô xong. Chờ {left} giây nữa rồi tô tiếp nhé."}, None
    with _write(db):
        left = wait_left(db, visitor, ip, now)
        if left:
            return 429, {"ok": False, "cho": left, "loi": f"Bạn vừa tô xong. Chờ {left} giây nữa rồi tô tiếp nhé."}, None
        row = db.execute("SELECT color FROM pixel_cells WHERE x = ? AND y = ?", (x, y)).fetchone()
        if row is not None and row[0] == color:
            return 409, {"ok": False, "cho": 0, "loi": "Ô này đã là màu đó rồi. Bạn chọn màu khác nhé."}, None
        _record(db, [(x, y, color)], now, visitor, ip, KIND_PAINT)
        notice = _spike(db, now)
    return 200, {"ok": True, "cho": cooldown()}, notice


def rollback_area(db, x1, y1, x2, y2, moment, now=None):
    """Đưa mọi ô trong hình chữ nhật về đúng màu lúc moment (giây Unix). Trả về số ô đã đổi."""
    now = time.time() if now is None else now
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    box = (x1, x2, y1, y2)
    with _write(db):
        past = {(row[0], row[1]): row[2] for row in db.execute(
            "SELECT x, y, color FROM pixel_log WHERE id IN (SELECT MAX(id) FROM pixel_log "
            "WHERE at <= ? AND x BETWEEN ? AND ? AND y BETWEEN ? AND ? GROUP BY x, y)", (moment, *box))}
        current = {(row[0], row[1]): row[2] for row in db.execute(
            "SELECT x, y, color FROM pixel_cells WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?", box)}
        todo = [(x, y, past.get((x, y), BLANK)) for y in range(y1, y2 + 1) for x in range(x1, x2 + 1)
                if past.get((x, y), BLANK) != current.get((x, y), BLANK)]
        _record(db, todo, now)
    return len(todo)


def rollback_visitor(db, code, now=None):
    """Bỏ mọi nét của một khách (mã cookie hay mã IP). Ô nào người khác đã tô đè lên sau đó thì giữ nguyên.
    Trả về số ô đã đổi."""
    if not isinstance(code, str) or not HASH.fullmatch(code):
        return 0
    now = time.time() if now is None else now
    mine = "kind = ? AND (visitor = ? OR ip = ?)"
    with _write(db):
        todo = []
        for x, y in db.execute(f"SELECT DISTINCT x, y FROM pixel_log WHERE {mine}", (KIND_PAINT, code, code)).fetchall():
            color, visitor, ip, kind = db.execute(
                "SELECT color, visitor, ip, kind FROM pixel_log WHERE x = ? AND y = ? ORDER BY id DESC LIMIT 1",
                (x, y)).fetchone()
            if kind != KIND_PAINT or code not in (visitor, ip):
                continue
            before = db.execute(
                f"SELECT color FROM pixel_log WHERE x = ? AND y = ? AND NOT ({mine}) ORDER BY id DESC LIMIT 1",
                (x, y, KIND_PAINT, code, code)).fetchone()
            want = before[0] if before else BLANK
            if want != color:
                todo.append((x, y, want))
        _record(db, todo, now)
    return len(todo)


def clear(db, now=None):
    """Xoá trắng cả tường. Vẫn ghi vào nhật ký, nên hoàn tác vùng về lúc trước đó là có lại tường cũ."""
    now = time.time() if now is None else now
    with _write(db):
        todo = [(row[0], row[1], BLANK) for row in db.execute("SELECT x, y FROM pixel_cells WHERE color >= 0").fetchall()]
        _record(db, todo, now)
    return len(todo)


def prune(db, now=None):
    """Xoá nhật ký cũ hơn 90 ngày. Dòng cuối của mỗi ô vẫn giữ (để dựng lại tường), nhưng xoá trắng hai mã khách."""
    now = time.time() if now is None else now
    cutoff = now - KEEP_DAYS * 86400
    with _write(db):
        removed = db.execute(
            "DELETE FROM pixel_log WHERE at < ? AND id NOT IN (SELECT MAX(id) FROM pixel_log WHERE at < ? GROUP BY x, y)",
            (cutoff, cutoff)).rowcount
        db.execute("UPDATE pixel_log SET visitor = '', ip = '' WHERE at < ? AND (visitor != '' OR ip != '')", (cutoff,))
    return removed


# --- Ảnh: PNG của tường lúc này, GIF tua nhanh từng ngày ---


def _palette_bytes():
    colors = (IMAGE_BLANK, *(color for color, _ in PALETTE), BAR_BACK, BAR_FRONT)
    data = b"".join(bytes.fromhex(color[1:]) for color in colors)
    return data + bytes(768 - len(data))


BAR_BACK_INDEX = len(PALETTE) + 1
BAR_FRONT_INDEX = len(PALETTE) + 2


def _picture(cells, scale, progress=None):
    """Ảnh chế độ P (bảng màu cố định): ô trống là màu 0, màu i là i + 1. progress (0..1): thanh giờ trong ngày ở dưới."""
    from PIL import Image, ImageDraw

    small = Image.new("P", (SIZE, SIZE))
    small.putpalette(_palette_bytes())
    small.putdata([color + 1 for color in cells])
    big = small.resize((SIZE * scale, SIZE * scale), Image.NEAREST)
    if progress is None:
        return big
    side = SIZE * scale
    framed = Image.new("P", (side, side + GIF_BAR), BAR_BACK_INDEX)
    framed.putpalette(_palette_bytes())
    framed.paste(big, (0, 0))
    filled = round(side * min(max(progress, 0.0), 1.0))
    if filled:
        ImageDraw.Draw(framed).rectangle((0, side + 1, filled - 1, side + GIF_BAR - 2), fill=BAR_FRONT_INDEX)
    return framed


def _cells_from_grid(text):
    return [BLANK if char == BLANK_CHAR else DIGITS.index(char) for char in text]


def png(text, scale=PNG_SCALE):
    out = io.BytesIO()
    _picture(_cells_from_grid(text), scale).save(out, format="PNG", optimize=True)
    return out.getvalue()


_png_cache = (None, b"")


def current_png(db):
    """(phiên, PNG của tường lúc này). Vẽ lại chỉ khi tường đã đổi. Đọc số phiên trước khi đọc ô, nên ảnh không
    bao giờ cũ hơn số phiên gắn với nó."""
    global _png_cache
    current = version(db)
    if _png_cache[0] != current:
        _png_cache = (current, png(grid(db)))
    return current, _png_cache[1]


def day_bounds(day):
    """Giây Unix lúc 0:00 và 24:00 của một ngày giờ Việt Nam (không đổi giờ theo mùa)."""
    start = datetime.combine(day, clock(0), TIMEZONE).timestamp()
    return start, start + 86400


def state_at(db, moment):
    """Tường ngay trước moment, dựng lại từ nhật ký: danh sách 2304 màu (-1 là trống)."""
    cells = [BLANK] * CELLS
    for x, y, color in db.execute(
        "SELECT x, y, color FROM pixel_log WHERE id IN (SELECT MAX(id) FROM pixel_log WHERE at < ? GROUP BY x, y)",
        (moment,),
    ):
        cells[y * SIZE + x] = color
    return cells


def timelapse(db, day, scale=GIF_SCALE, frames_max=GIF_FRAMES):
    """(GIF, PNG khung cuối, số lượt tô, số người tô) của một ngày, hoặc None nếu hôm đó không ai tô.
    Khung đầu là tường lúc 0:00, mỗi khung sau gom vài lượt; thanh dưới ảnh chạy theo giờ trong ngày."""
    start, end = day_bounds(day)
    events = db.execute("SELECT x, y, color, at, kind, visitor FROM pixel_log WHERE at >= ? AND at < ? ORDER BY id",
                        (start, end)).fetchall()
    paints = [event for event in events if event[4] == KIND_PAINT]
    if not paints:
        return None
    cells = state_at(db, start)
    steps = min(len(events), frames_max)
    pictures = [_picture(cells, scale, 0.0)]
    for step in range(steps):
        chunk = events[len(events) * step // steps:len(events) * (step + 1) // steps]
        for x, y, color, *_ in chunk:
            cells[y * SIZE + x] = color
        pictures.append(_picture(cells, scale, (chunk[-1][3] - start) / 86400))
    step_ms = max(40, GIF_STEPS_MS // steps)
    durations = [GIF_FIRST_MS] + [step_ms] * (steps - 1) + [GIF_LAST_MS]
    gif = io.BytesIO()
    pictures[0].save(gif, format="GIF", save_all=True, append_images=pictures[1:], duration=durations, loop=0,
                     optimize=False, disposal=1)
    still = io.BytesIO()
    pictures[-1].save(still, format="PNG", optimize=True)
    painters = len({event[5] for event in paints})
    return gif.getvalue(), still.getvalue(), len(paints), painters


def _save(path, data):
    temp = path.with_name(path.name + ".tam")
    temp.write_bytes(data)
    os.replace(temp, path)


def make_timelapses(db, now=None, out_dir=None):
    """Dựng tua nhanh cho những ngày gần đây chưa có (kể cả khi máy tắt qua đêm, hay file lỡ mất). Trả về các ngày đã dựng."""
    now = time.time() if now is None else now
    out_dir = out_dir or folder()
    today = datetime.fromtimestamp(now, TIMEZONE).date()
    made = []
    for back in range(CATCH_UP_DAYS, 0, -1):
        day = today - timedelta(days=back)
        row = db.execute("SELECT paints FROM pixel_days WHERE day = ?", (day.isoformat(),)).fetchone()
        if row is not None and (row[0] == 0 or (out_dir / f"{day.isoformat()}.gif").is_file()):
            continue
        result = timelapse(db, day)
        paints = painters = 0
        if result:
            gif, still, paints, painters = result
            out_dir.mkdir(parents=True, exist_ok=True)
            _save(out_dir / f"{day.isoformat()}.gif", gif)
            _save(out_dir / f"{day.isoformat()}.png", still)
            made.append(day)
        db.execute("INSERT INTO pixel_days (day, paints, painters, made_at) VALUES (?, ?, ?, ?) "
                   "ON CONFLICT (day) DO UPDATE SET paints = excluded.paints, painters = excluded.painters, "
                   "made_at = excluded.made_at", (day.isoformat(), paints, painters, now))
    return made


def day_file(day, kind, out_dir=None):
    """Đường dẫn file tua nhanh (gif hay png) của một ngày, hoặc None nếu ngày sai hay chưa có file."""
    if kind not in ("gif", "png") or not isinstance(day, str) or not DAY.fullmatch(day):
        return None
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    path = (out_dir or folder()) / f"{day}.{kind}"
    return path if path.is_file() else None


def day_label(day):
    return f"{WEEKDAYS[day.weekday()]}, {day.strftime('%d/%m/%Y')}"


def gallery(db, out_dir=None):
    out_dir = out_dir or folder()
    items = []
    for day, paints, painters in db.execute(
        "SELECT day, paints, painters FROM pixel_days WHERE paints > 0 ORDER BY day DESC LIMIT ?", (GALLERY_DAYS,)
    ).fetchall():
        if (out_dir / f"{day}.gif").is_file():
            items.append({"day": day, "label": day_label(date.fromisoformat(day)), "paints": paints,
                          "painters": painters})
    return items


def loop(db_path):
    """Chạy suốt trong serve.py: 10 phút xem một lần, xoá nhật ký quá hạn và dựng tua nhanh của hôm trước."""
    while True:
        try:
            db = sqlite3.connect(db_path, timeout=5, isolation_level=None)
            try:
                prune(db)
                for day in make_timelapses(db):
                    log.info("Đã dựng tua nhanh tường pixel ngày %s", day.isoformat())
            finally:
                db.close()
        except Exception as error:
            log.warning("Không dựng được tua nhanh tường pixel: %s", type(error).__name__)
        time.sleep(CHECK_SECONDS)


# --- Trang, trang quản trị, bản chữ ---


def stats(db, now):
    start, _ = day_bounds(datetime.fromtimestamp(now, TIMEZONE).date())
    painted = db.execute("SELECT COUNT(*) FROM pixel_cells WHERE color >= 0").fetchone()[0]
    paints, painters = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT visitor) FROM pixel_log WHERE at >= ? AND kind = ?", (start, KIND_PAINT)
    ).fetchone()
    return {"painted": painted, "today_paints": paints, "today_painters": painters, "cells": CELLS}


def page_view(db, visitor, ip, now=None):
    now = time.time() if now is None else now
    current = version(db)
    text = grid(db)
    return {
        "size": SIZE,
        "grid": text,
        "version": current,
        "palette": palette(),
        "palette_json": json.dumps(palette(), ensure_ascii=False),
        "cooldown": cooldown(),
        "wait": wait_left(db, visitor, ip, now),
        "stats": stats(db, now),
        "gallery": gallery(db),
    }


def _clock(moment):
    return datetime.fromtimestamp(moment, TIMEZONE).strftime("%H:%M:%S %d/%m")


def admin_view(db, now=None):
    now = time.time() if now is None else now
    counts = {}
    for name, seconds in (("ten_minutes", 600), ("hour", 3600), ("day", 86400)):
        counts[name] = db.execute("SELECT COUNT(*) FROM pixel_log WHERE at > ? AND kind = ?",
                                  (now - seconds, KIND_PAINT)).fetchone()[0]
    tops = {}
    for column in ("visitor", "ip"):
        tops[column] = [
            {"code": row[0], "short": row[0][:12], "paints": row[1], "last": _clock(row[2]), "cells": row[3]}
            for row in db.execute(
                f"SELECT {column}, COUNT(*), MAX(at), COUNT(DISTINCT x * 100 + y) FROM pixel_log "
                f"WHERE at > ? AND kind = ? AND {column} != '' GROUP BY {column} ORDER BY COUNT(*) DESC, MAX(at) DESC "
                "LIMIT ?", (now - 86400, KIND_PAINT, TOP_SHOWN))
        ]
    recent = [
        {"id": row[0], "x": row[1] + 1, "y": row[2] + 1, "color": row[3], "name": color_name(row[3]),
         "hex": PALETTE[row[3]][0] if row[3] >= 0 else IMAGE_BLANK, "at": _clock(row[4]),
         "visitor": row[5][:12], "ip": row[6][:12], "admin": row[7] == KIND_ADMIN}
        for row in db.execute("SELECT id, x, y, color, at, visitor, ip, kind FROM pixel_log ORDER BY id DESC LIMIT ?",
                              (RECENT_SHOWN,))
    ]
    notice = db.execute("SELECT value FROM settings WHERE key = ?", (NOTICE_KEY,)).fetchone()
    try:
        noticed = _clock(float(notice[0])) if notice else ""
    except (TypeError, ValueError):
        noticed = ""
    # Ô chọn giờ chỉ tới phút: làm tròn lên phút sau, để giờ sớm nhất cho chọn vẫn còn trong 90 ngày.
    oldest = datetime.fromtimestamp(math.ceil((now - KEEP_DAYS * 86400) / 60) * 60, TIMEZONE)
    default = datetime.fromtimestamp(now - 3600, TIMEZONE)
    return {
        "counts": counts, "tops": tops, "recent": recent, "noticed": noticed,
        "version": version(db), "stats": stats(db, now), "size": SIZE, "palette": palette(),
        "cooldown": cooldown(), "same_ip": same_ip_max(), "spike": spike_paints(), "spike_minutes": SPIKE_WINDOW // 60,
        "keep_days": KEEP_DAYS, "time_min": oldest.strftime("%Y-%m-%dT%H:%M"),
        "time_max": datetime.fromtimestamp(now, TIMEZONE).strftime("%Y-%m-%dT%H:%M"),
        "time_default": default.strftime("%Y-%m-%dT%H:%M"), "gallery": gallery(db),
    }


def parse_area(form, now=None):
    """(x1, y1, x2, y2, giây Unix) từ form quản trị (cột, hàng đánh số 1 tới 48; giờ Việt Nam), hoặc chữ báo lỗi."""
    now = time.time() if now is None else now
    box = []
    for name in ("x1", "y1", "x2", "y2"):
        raw = (form.get(name) or "").strip()
        if not NUMBER.fullmatch(raw) or not 1 <= int(raw) <= SIZE:
            return f"Cột và hàng phải là số từ 1 tới {SIZE}."
        box.append(int(raw) - 1)
    raw = (form.get("luc") or "").strip()
    try:
        moment = datetime.strptime(raw, "%Y-%m-%dT%H:%M").replace(tzinfo=TIMEZONE).timestamp()
    except ValueError:
        return "Giờ không hợp lệ."
    if not now - KEEP_DAYS * 86400 - 120 <= moment <= now + 60:
        return f"Chỉ hoàn tác được về một lúc trong {KEEP_DAYS} ngày qua."
    return (*box, moment)


def _xterm(color):
    """Màu gần nhất trong bảng 256 màu của Terminal (macOS Terminal chưa chắc hiện được màu 24-bit)."""
    rgb = tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
    levels = (0, 95, 135, 175, 215, 255)
    cube = [min(range(6), key=lambda index: abs(levels[index] - value)) for value in rgb]
    cube_rgb = tuple(levels[index] for index in cube)
    gray = min(23, max(0, round((sum(rgb) / 3 - 8) / 10)))

    def distance(other):
        return sum((a - b) ** 2 for a, b in zip(rgb, other))

    if distance(cube_rgb) <= distance((8 + 10 * gray,) * 3):
        return 16 + 36 * cube[0] + 6 * cube[1] + cube[2]
    return 232 + gray


# Ô trống trong Terminal là xám 236, sáng hơn màu Đen (234) một chút, để nét đen vẫn thấy được trên nền trống.
XTERM = [236] + [_xterm(color) for color, _ in PALETTE]


def _ansi_rows(text):
    """Mỗi dòng chữ là hai hàng ô: nửa trên tô bằng màu chữ, nửa dưới bằng màu nền (ký tự ▀)."""
    cells = _cells_from_grid(text)
    rows = []
    for y in range(0, SIZE, 2):
        parts, last = [], None
        for x in range(SIZE):
            pair = (XTERM[cells[y * SIZE + x] + 1], XTERM[cells[(y + 1) * SIZE + x] + 1])
            if pair != last:
                parts.append(f"\033[38;5;{pair[0]}m\033[48;5;{pair[1]}m")
                last = pair
            parts.append("▀")
        rows.append("".join(parts) + ban_chu.RESET)
    return rows


def text(pen, view):
    """curl hoangphucle.com/tuong-pixel: tường vẽ bằng chữ. Có màu thì dùng nửa ô ▀, không thì số màu 0 tới f."""
    lines = []
    if pen.on:
        lines += _ansi_rows(view["grid"])
    else:
        lines += [view["grid"][y * SIZE:(y + 1) * SIZE] for y in range(SIZE)]
        legend = ", ".join(f"{DIGITS[item['ma']]} {item['ten']}" for item in view["palette"])
        lines += ["", wrap(f"Chú giải: . ô trống, {legend}.", ban_chu.WIDTH)]
    stat = view["stats"]
    lines += [
        "",
        wrap(f"{SIZE} x {SIZE} ô, {stat['painted']} ô đã có màu, phiên {view['version']}. "
             f"Hôm nay {stat['today_painters']} người đã tô {stat['today_paints']} lượt.", ban_chu.WIDTH),
        wrap(f"Muốn tô thì mở {SITE_URL}/tuong-pixel trong trình duyệt: mỗi người một ô mỗi "
             f"{view['cooldown']} giây.", ban_chu.WIDTH),
        "",
        pen.dim(wrap("Dữ liệu thô: /tuong-pixel.json trả về luoi là chuỗi 2304 ký tự, hàng trên cùng trước, "
                     "\".\" là ô trống, 0 tới f là số màu trong bang_mau. Thêm ?tu=<phien> để chỉ lấy ô đã đổi.",
                     ban_chu.WIDTH)),
    ]
    return ban_chu.page(pen, "Tường pixel", lines, ("/tuong-pixel.json", "/"))
