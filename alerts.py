"""Báo giá qua Telegram: bạn đặt ngưỡng trong /admin, giá chạm ngưỡng thì bot nhắn riêng cho bạn.

Mỗi báo giá chỉ nhắn một lần. Muốn nhắn tiếp thì bấm "Bật lại" trong /admin.
Máy chủ kiểm tra ở nền (serve.py) 30 giây một lần, dùng chung bảng giá của trang Thị trường.
"""
import logging
import sqlite3
import time
from datetime import datetime, timezone

import prices
import telegram

log = logging.getLogger("site.alerts")

CHECK_SECONDS = 30
ALERTS_MAX = 50
# Loại báo giá: tên hiện ra, đơn vị của ngưỡng.
KINDS = {
    "stock": ("Cổ phiếu", "nghìn đồng"),
    "index": ("Chỉ số VN30", "điểm"),
    "gold": ("Vàng miếng SJC, giá bán (PNJ)", "triệu đồng một lượng"),
    "fx": ("Tỷ giá Vietcombank, giá bán", "đồng"),
    "crypto": ("Tiền điện tử", "USD"),
}
OPS = {"above": "từ", "below": "xuống"}


def describe(alert):
    """ "FPT lên từ 130 nghìn đồng", "Vàng ... xuống 85 triệu đồng một lượng"."""
    name, unit = KINDS[alert["kind"]]
    subject = alert["symbol"] if alert["kind"] in ("stock", "fx", "crypto") else name
    verb = "lên từ" if alert["op"] == "above" else "xuống"
    return f"{subject} {verb} {prices.money(alert['threshold'], 2).rstrip('0').rstrip(',')} {unit}"


def index_number(text):
    """Chỉ số viết kiểu "1.850,12" thành số."""
    try:
        return float(text.replace(".", "").replace(",", "."))
    except (AttributeError, ValueError):
        return None


def current_value(kind, symbol, board):
    """Giá hiện tại theo đúng đơn vị của ngưỡng. Chưa có số thì trả về None."""
    if kind == "stock":
        quote = board.quotes().get(symbol)
        return quote["price"] if quote and quote["matched"] else (quote["ref"] if quote else None)
    if kind == "index":
        feed = board.index.current()
        return index_number(feed["data"]["value"]) if feed else None
    if kind == "gold":
        feed = board.gold.current()
        if not feed:
            return None
        rows = feed["data"]["rows"]
        row = next((row for row in rows if "SJC" in row["name"].upper()), rows[0])
        return row["sell"] / 1_000_000
    if kind == "fx":
        feed = board.fx.current()
        rate = next((rate for rate in feed["data"]["rates"] if rate["code"] == symbol), None) if feed else None
        return rate["sell"] if rate else None
    if kind == "crypto":
        feed = board.crypto.current()
        coin = next((row for row in feed["data"] if row["symbol"] == symbol), None) if feed else None
        return coin["usd"] if coin else None
    return None


def reached(op, value, threshold):
    return value >= threshold if op == "above" else value <= threshold


def stock_codes(db):
    return [row[0] for row in db.execute(
        "SELECT DISTINCT symbol FROM price_alerts WHERE kind = 'stock' AND fired_at IS NULL")]


def check(db, board, send, now=None):
    """Kiểm tra mọi báo giá chưa nhắn. Trả về số báo giá vừa nhắn.
    Đánh dấu đã nhắn trước rồi mới gửi, gửi lỗi thì bỏ dấu: nếu gửi trước mà ghi sau bị lỗi (cơ sở dữ liệu đang khoá,
    ổ đầy) thì 30 giây sau bot lại nhắn cùng một báo giá, nhắn mãi."""
    fired = 0
    for alert in db.execute("SELECT * FROM price_alerts WHERE fired_at IS NULL ORDER BY id").fetchall():
        try:
            value = current_value(alert["kind"], alert["symbol"], board)
            if value is None or not reached(alert["op"], value, alert["threshold"]):
                continue
            text = f"Báo giá: {describe(alert)}. Giá lúc này: {prices.money(value, 2)}."
            if alert["note"]:
                text += f"\nGhi chú: {alert['note']}"
        except Exception as error:  # Một báo giá đọc lỗi không được chặn các báo giá khác.
            log.warning("Báo giá số %s gặp lỗi: %s", alert["id"], type(error).__name__)
            continue
        claimed = db.execute(
            "UPDATE price_alerts SET fired_at = ?, fired_value = ? WHERE id = ? AND fired_at IS NULL",
            ((now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), value, alert["id"]),
        ).rowcount
        if not claimed:
            continue
        try:
            send(text)
        except Exception as error:
            log.warning("Không gửi được báo giá: %s", error if isinstance(error, telegram.TelegramError)
                        else type(error).__name__)
            db.execute("UPDATE price_alerts SET fired_at = NULL, fired_value = NULL WHERE id = ?", (alert["id"],))
            continue
        fired += 1
    return fired


def loop(db_path, board, notifier, extra_codes, stop=None):
    """Chạy mãi ở luồng nền. Thiếu cấu hình Telegram thì không làm gì."""
    if not notifier.enabled:
        return

    def send(text):
        telegram.call(notifier.token, "sendMessage", {"chat_id": notifier.chat_id, "text": text})

    while not (stop and stop.is_set()):
        try:
            db = sqlite3.connect(db_path, timeout=5, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                board.set_extra(extra_codes(db))
                check(db, board, send)
            finally:
                db.close()
        except Exception as error:  # Vòng nền không được chết, nếu không sẽ không còn báo giá.
            log.warning("Báo giá gặp lỗi: %s", type(error).__name__)
        if stop:
            stop.wait(CHECK_SECONDS)
        else:
            time.sleep(CHECK_SECONDS)
