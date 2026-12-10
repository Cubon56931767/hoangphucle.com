"""Bài phân tích tự chấm điểm chính nó.

Mỗi bài tuần hay cập nhật nhanh có một ô "Từ lúc đăng tới nay": VN-Index đã đi bao xa kể từ ngày đăng.
Bài nào khai trường kiem_chung (ví dụ "VNINDEX >= 1750 den 2026-11-30") thì tới hạn trang tự ghi đúng hay sai,
không ai sửa tay được. Số lấy từ lịch sử giá của VNDirect (co_phieu.history_soft), chưa có thì ô tự ẩn.
"""
import market

INDEX = "VNINDEX"
NAMES = {INDEX: "VN-Index"}
OPS = {">=": lambda value, level: value >= level, "<=": lambda value, level: value <= level,
       ">": lambda value, level: value > level, "<": lambda value, level: value < level}
OP_TEXT = {">=": "từ", "<=": "không quá", ">": "trên", "<": "dưới"}


def name_of(code):
    return NAMES.get(code, code)


def _last_on_or_before(rows, day):
    found = None
    for row in rows:
        if row[0] > day:
            break
        found = row
    return found


def since(post_day, rows, code=INDEX):
    """Mã đã đổi bao nhiêu từ phiên đóng cửa gần nhất tính tới ngày đăng. Chưa có phiên nào sau đó thì None."""
    if not rows:
        return None
    base = _last_on_or_before(rows, post_day)
    latest = rows[-1]
    if base is None or latest[0] <= base[0]:
        return None
    sessions = sum(1 for row in rows if row[0] > base[0])
    change = (latest[1] - base[1]) / base[1] * 100
    return {
        "name": name_of(code), "base": market.vn_number(base[1]), "base_day": base[0],
        "now": market.vn_number(latest[1]), "now_day": latest[0], "sessions": sessions,
        "change": ("+" if change > 0 else "") + market.vn_number(change) + "%",
        "direction": "tang" if change > 0 else "giam" if change < 0 else "",
    }


def judge(claim, rows):
    """Chấm một nhận định. state: "cho" (chưa tới hạn), "dung" hoặc "sai". Không có số thì None."""
    if not claim or not rows:
        return None
    text = f"{name_of(claim['code'])} {OP_TEXT[claim['op']]} {market.vn_number(claim['level'])}"
    latest = rows[-1]
    if latest[0] < claim["due"]:
        return {"state": "cho", "text": text, "due": claim["due"], "value": market.vn_number(latest[1]), "day": latest[0]}
    final = _last_on_or_before(rows, claim["due"])
    if final is None:
        return None
    right = OPS[claim["op"]](final[1], claim["level"])
    return {"state": "dung" if right else "sai", "text": text, "due": claim["due"],
            "value": market.vn_number(final[1]), "day": final[0]}


def box(post, history_of):
    """Dữ liệu cho ô tự chấm của một bài. Bài kiến thức và bài chưa có số thì None."""
    if post["kind"] == "kien-thuc" and not post.get("claim"):
        return None
    moved = since(post["date"], history_of(INDEX)) if post["kind"] != "kien-thuc" else None
    claim = post.get("claim")
    verdict = judge(claim, history_of(claim["code"])) if claim else None
    if not moved and not verdict:
        return None
    return {"moved": moved, "verdict": verdict}
