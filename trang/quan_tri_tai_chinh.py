"""Quản trị: tài chính (danh mục mô phỏng, vốn, báo giá) và chi tiêu."""
import math
import re
from datetime import date, timedelta

from flask import flash, redirect, render_template, request, url_for

import alerts
import dich_vu
import portfolio
import prices
import tro_ly
from app import (
    admin_required, app, bars, clean_line, extra_codes, get_db, load_trades, portfolio_capital, set_setting, today_vn,
    too_long, utc_now,
)


PORTFOLIO_CAPITAL_MAX = 100_000_000_000
TRADE_NOTE_MAX = 200
ALERT_NOTE_MAX = 200


def back_to_finance(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_finance"))


@app.get("/admin/tai-chinh")
@admin_required
def admin_finance():
    db = get_db()
    alert_rows = db.execute("SELECT * FROM price_alerts ORDER BY fired_at IS NOT NULL, id DESC").fetchall()
    return render_template(
        "admin_finance.html",
        trades=list(reversed(load_trades(db))),
        capital=portfolio_capital(),
        alerts=[{**dict(row), "text": alerts.describe(row)} for row in alert_rows],
        kinds=alerts.KINDS,
        coins=[symbol for _, symbol, _ in prices.COINS],
        today=today_vn().isoformat(),
        telegram_on=dich_vu.telegram_client.enabled,
        limits={"trade_note": TRADE_NOTE_MAX, "alert_note": ALERT_NOTE_MAX},
    )


def positive_number(text, integer=False):
    text = (text or "").strip().replace(" ", "")
    # Nhận cả "24,5" lẫn "24.5". Số nguyên thì bỏ dấu chấm ngăn hàng nghìn như "1.000".
    text = text.replace(".", "").replace(",", "") if integer else text.replace(",", ".")
    try:
        value = int(text) if integer else float(text)
    except ValueError:
        return None
    return value if value > 0 and math.isfinite(value) else None


@app.post("/admin/danh-muc/lenh")
@admin_required
def admin_add_trade():
    code = request.form.get("code", "").strip().upper()
    side = request.form.get("side")
    qty = positive_number(request.form.get("qty"), integer=True)
    price = positive_number(request.form.get("price"))
    note = clean_line(request.form.get("note", ""))
    try:
        traded_on = date.fromisoformat(request.form.get("traded_on", "").strip())
    except ValueError:
        return back_to_finance("Ngày chưa đúng. Chưa lưu gì cả.", "error")
    if not prices.STOCK_CODE.fullmatch(code) or side not in ("buy", "sell") or not qty or not price:
        return back_to_finance("Cần mã 3 ký tự, mua hoặc bán, số lượng và giá lớn hơn 0. Chưa lưu gì cả.", "error")
    if traded_on > today_vn() or qty > 10_000_000 or price > 10_000 or too_long((note, TRADE_NOTE_MAX)):
        return back_to_finance("Ngày không được sau hôm nay, và số lượng, giá phải hợp lý. Chưa lưu gì cả.", "error")
    db = get_db()
    trade = {"traded_on": traded_on.isoformat(), "code": code, "side": side, "qty": qty, "price": price}
    # Thử chạy lại toàn bộ lệnh kèm lệnh mới, để không bao giờ bán quá số đang có hay mua quá tiền đang có.
    trial = sorted(load_trades(db) + [{**trade, "id": float("inf")}], key=lambda item: (item["traded_on"], item["id"]))
    try:
        portfolio.replay(trial, portfolio_capital())
    except portfolio.TradeError as error:
        return back_to_finance(f"{error} Chưa lưu gì cả.", "error")
    db.execute(
        "INSERT INTO paper_trades (traded_on, code, side, qty, price, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (trade["traded_on"], code, side, qty, price, note, utc_now()),
    )
    return back_to_finance(f"Đã ghi lệnh {'mua' if side == 'buy' else 'bán'} {qty} {code}.")


@app.post("/admin/danh-muc/lenh/<int:trade_id>/xoa")
@admin_required
def admin_delete_trade(trade_id):
    db = get_db()
    rest = [trade for trade in load_trades(db) if trade["id"] != trade_id]
    try:
        portfolio.replay(rest, portfolio_capital())
    except portfolio.TradeError as error:
        return back_to_finance(f"Xoá lệnh này thì các lệnh sau không còn đúng: {error} Xoá các lệnh bán sau trước.", "error")
    db.execute("DELETE FROM paper_trades WHERE id = ?", (trade_id,))
    return back_to_finance("Đã xoá lệnh.")


@app.post("/admin/danh-muc/von")
@admin_required
def admin_set_capital():
    millions = positive_number(request.form.get("capital"))
    if not millions:
        return back_to_finance("Vốn phải là số triệu đồng lớn hơn 0.", "error")
    capital = int(round(millions * 1_000_000))
    if capital > PORTFOLIO_CAPITAL_MAX:
        return back_to_finance("Vốn lớn quá.", "error")
    try:
        portfolio.replay(load_trades(get_db()), capital)
    except portfolio.TradeError as error:
        return back_to_finance(f"Với số vốn này các lệnh cũ không còn đúng: {error}", "error")
    set_setting("portfolio_capital", str(capital))
    return back_to_finance("Đã đổi vốn ban đầu.")


@app.post("/admin/bao-gia")
@admin_required
def admin_add_alert():
    kind = request.form.get("kind")
    symbol = request.form.get("symbol", "").strip().upper()
    op = request.form.get("op")
    threshold = positive_number(request.form.get("threshold"))
    note = clean_line(request.form.get("note", ""))
    if kind not in alerts.KINDS or op not in ("above", "below") or not threshold or too_long((note, ALERT_NOTE_MAX)):
        return back_to_finance("Cần chọn loại, lên hay xuống, và ngưỡng lớn hơn 0. Chưa lưu gì cả.", "error")
    if kind == "stock" and not prices.STOCK_CODE.fullmatch(symbol):
        return back_to_finance("Mã cổ phiếu gồm 3 chữ hoặc số. Chưa lưu gì cả.", "error")
    if kind == "fx" and not re.fullmatch(r"[A-Z]{3}", symbol):
        return back_to_finance("Mã ngoại tệ gồm 3 chữ, ví dụ USD. Chưa lưu gì cả.", "error")
    if kind == "crypto" and symbol not in {sym for _, sym, _ in prices.COINS}:
        return back_to_finance("Chỉ báo giá được các đồng có trên trang Thị trường. Chưa lưu gì cả.", "error")
    if kind in ("index", "gold"):
        symbol = ""
    db = get_db()
    if db.execute("SELECT COUNT(*) FROM price_alerts").fetchone()[0] >= alerts.ALERTS_MAX:
        return back_to_finance(f"Đã có {alerts.ALERTS_MAX} báo giá. Xoá bớt rồi thêm.", "error")
    db.execute(
        "INSERT INTO price_alerts (kind, symbol, op, threshold, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (kind, symbol, op, threshold, note, utc_now()),
    )
    dich_vu.price_board.set_extra(extra_codes(db))
    return back_to_finance("Đã đặt báo giá. Giá chạm ngưỡng là bot nhắn cho bạn một lần.")


@app.post("/admin/bao-gia/<int:alert_id>/bat-lai")
@admin_required
def admin_rearm_alert(alert_id):
    get_db().execute("UPDATE price_alerts SET fired_at = NULL, fired_value = NULL WHERE id = ?", (alert_id,))
    return back_to_finance("Đã bật lại báo giá.")


@app.get("/admin/chi-tieu")
@admin_required
def admin_expenses():
    db = get_db()
    month = request.args.get("thang", "")
    try:
        day = date.fromisoformat(month + "-01") if re.fullmatch(r"\d{4}-\d{2}", month) else today_vn()
    except ValueError:
        day = today_vn()
    start, end = tro_ly.month_range(day)
    summary = tro_ly.month_summary(db, day)
    previous = (day.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    following = (day.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    return render_template(
        "admin_expenses.html", summary=summary, month=day, previous=previous, following=following,
        rows=db.execute("SELECT * FROM expenses WHERE spent_on >= ? AND spent_on < ? ORDER BY spent_on DESC, id DESC",
                        (start, end)).fetchall(),
        bars=bars([item["total"] for item in summary["categories"]], width=400, height=16 * max(1, len(summary["categories"]))),
        money=tro_ly.money, today=today_vn().isoformat(), categories=[name for name, _ in tro_ly.CATEGORIES] + ["Khác"],
    )


def back_to_expenses(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_expenses", thang=request.form.get("thang", "")))


@app.post("/admin/chi-tieu")
@admin_required
def admin_add_expense():
    kind = "thu" if request.form.get("kind") == "thu" else "chi"
    amount = tro_ly.parse_amount(request.form.get("amount", ""))
    note = clean_line(request.form.get("note", ""))[:tro_ly.NOTE_MAX]
    category = request.form.get("category", "")
    try:
        day = date.fromisoformat(request.form.get("day", ""))
    except ValueError:
        return back_to_expenses("Ngày chưa đúng. Chưa lưu gì cả.", "error")
    if not amount or day > today_vn():
        return back_to_expenses("Số tiền phải lớn hơn 0 (ví dụ 45k, 1,2tr), ngày không sau hôm nay.", "error")
    allowed = [name for name, _ in tro_ly.CATEGORIES] + ["Khác"]
    category = "Thu nhập" if kind == "thu" else (category if category in allowed else tro_ly.guess_category(note))
    get_db().execute(
        "INSERT INTO expenses (spent_on, amount, kind, category, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (day.isoformat(), amount, kind, category, note, utc_now()),
    )
    return back_to_expenses(f"Đã ghi {tro_ly.money(amount)}.")
