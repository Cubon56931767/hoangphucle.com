"""Trò đoán thị trường (lệnh `doan` trong cửa sổ dòng lệnh ở trang chủ).

Máy chủ chọn ngẫu nhiên một mã trong rổ VN30 và một ngày trong quá khứ, đưa 120 phiên giá đã quy về 100 ở
phiên đầu (giấu tên mã và mức giá thật). Khách đoán 20 phiên sau giá lên hay xuống, rồi mới biết đó là mã nào.
Vé của mỗi ván là "mã.ngày" kèm chữ ký, nên khách không đọc được mã và không tự bịa được ván.
"""
import hashlib
import hmac
import secrets
from datetime import date

LOOK = 120
AHEAD = 20
TRIES = 8
TOKEN = r"[A-Z0-9]{3,10}\.\d{4}-\d{2}-\d{2}\.[0-9a-f]{20}"


def _sign(secret, code, day):
    return hmac.new(secret.encode(), f"tro-doan|{code}|{day}".encode(), hashlib.sha256).hexdigest()[:20]


def _scaled(closes, base):
    return [round(value / base * 100, 1) for value in closes]


def new_round(codes, history_of, secret, rng=None):
    """Một ván mới: {"token", "points"}. Không lấy được giá của mã nào thì None."""
    rng = rng or secrets.SystemRandom()
    pool = list(codes)
    rng.shuffle(pool)
    for code in pool[:TRIES]:
        rows = history_of(code)
        if not rows or len(rows) < LOOK + AHEAD + 1:
            continue
        cut = rng.randrange(LOOK - 1, len(rows) - AHEAD)
        shown = [row[1] for row in rows[cut - LOOK + 1:cut + 1]]
        day = rows[cut][0].isoformat()
        return {"token": f"{code}.{day}.{_sign(secret, code, day)}", "points": _scaled(shown, shown[0])}
    return None


def answer(token, guess, history_of, secret):
    """Chấm một ván. Vé sai, hay không còn lấy được giá, thì None."""
    parts = (token or "").split(".")
    if len(parts) != 3 or guess not in ("len", "xuong"):
        return None
    code, day_text, signature = parts
    if not hmac.compare_digest(signature, _sign(secret, code, day_text)):
        return None
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        return None
    rows = history_of(code)
    cut = next((index for index, row in enumerate(rows or ()) if row[0] == day), None)
    if cut is None or cut + AHEAD >= len(rows) or cut < LOOK - 1:
        return None
    base = rows[cut - LOOK + 1][1]
    start, end = rows[cut][1], rows[cut + AHEAD][1]
    change = (end - start) / start * 100
    went = "len" if change > 0 else "xuong"
    return {
        "code": code, "from": rows[cut - LOOK + 1][0], "cut": day, "end": rows[cut + AHEAD][0],
        "change": change, "went": went, "right": guess == went,
        "after": _scaled([row[1] for row in rows[cut + 1:cut + AHEAD + 1]], base),
    }
