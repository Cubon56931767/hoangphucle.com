"""Sàn ảo (/choi/san-ao, san_ao.py): giao dịch giả định bằng giá thật của VPS, có bảng xếp hạng."""
import re
import threading
import time
from collections import deque
from datetime import datetime

from flask import render_template, request

import dich_vu
import ip_nguon
import loc_bot
import market
import san_ao
from app import (
    COOKIE_SECURE, SECRET_KEY, TIMEZONE, app, game_json, game_name, get_db, remember_name, take_slot, transaction, visitor_id,
    visitor_ip, vn30_codes,
)


# --- Sàn ảo (/choi/san-ao, san_ao.py): giao dịch giả định bằng giá thật của VPS, có bảng xếp hạng. ---
# Tài khoản nằm trong cookie san_ao (đã ký, chỉ gửi ở /choi/san-ao), mã tài khoản cũng là mã khôi phục trên máy khác.

SAN_AO_COOKIE = "san_ao"
SAN_AO_OPEN_LIMITS = ((3, 86400), (8, 30 * 86400))
SAN_AO_RESTORE_LIMITS = ((10, 3600), (30, 86400))
SAN_AO_ORDER_LIMITS = ((300, 3600), (1500, 86400))
SAN_AO_POLL_MAX = 90  # Lượt hỏi giá và tài khoản mỗi phút của một khách (bảng giá tự làm mới vài giây một lần).
SAN_AO_POLL = {}
SAN_AO_POLL_LOCK = threading.Lock()


def san_ao_signer():
    from itsdangerous import URLSafeSerializer

    return URLSafeSerializer(SECRET_KEY, salt="san-ao")


def san_ao_account():
    raw = request.cookies.get(SAN_AO_COOKIE, "")
    if not raw:
        return None
    try:
        code = san_ao.clean_code(san_ao_signer().loads(raw))
    except Exception:
        return None
    return san_ao.account_row(get_db(), code) if code else None


def san_ao_remember(response, code):
    response.set_cookie(SAN_AO_COOKIE, san_ao_signer().dumps(code), max_age=400 * 86400, path="/choi/san-ao",
                        secure=COOKIE_SECURE, httponly=True, samesite="Lax")
    return response


def san_ao_poll_ok():
    """Giới hạn trong bộ nhớ cho các lượt hỏi JSON (không ghi cơ sở dữ liệu mỗi lượt như take_slot)."""
    now = time.time()
    visitor = visitor_id()
    with SAN_AO_POLL_LOCK:
        if len(SAN_AO_POLL) > 5000:
            SAN_AO_POLL.clear()
        times = SAN_AO_POLL.setdefault(visitor, deque(maxlen=SAN_AO_POLL_MAX))
        if len(times) == SAN_AO_POLL_MAX and now - times[0] < 60:
            return False
        times.append(now)
    return True


def san_ao_slow():
    return game_json({"loi": "Bạn làm mới nhanh quá. Chờ chút rồi thử lại nhé."}, 429)


def san_ao_view(row):
    """Tài khoản, vị thế, sổ lệnh và hạng của khách, cho trang tự làm mới."""
    db = get_db()
    now = datetime.now(TIMEZONE)
    quote_of = san_ao.quotes(san_ao.codes_for(db, row["id"]))
    value = san_ao.valuation(db, row["id"], now.date(), quote_of)
    try:
        stale = not row["nav_luc"] or (now - datetime.fromisoformat(row["nav_luc"])).total_seconds() > 60
    except ValueError:
        stale = True
    if stale:
        san_ao.save_nav(db, row["id"], value["nav"], now)
    _, mine, count = san_ao.leaderboard(db, row["id"], limit=0)
    is_open, status = san_ao.market_status(now)
    return {"account": {"name": row["ten"], "code": san_ao.show_code(row["id"])}, "money": value,
            "orders": san_ao.orders(db, row["id"]), "rank": mine["rank"] if mine else None, "players": count,
            "open": is_open, "status": status}


def san_ao_board_rows(board):
    for row in board:
        row["gain_text"] = ("+" if row["gain"] > 0 else "") + market.vn_number(row["gain"], 2) + "%"
        row["nav_text"] = market.vn_number(row["nav"] / 1e6, 1)
        row["score_text"] = f"{row['gain_text']} · {row['nav_text']} triệu"
    return board


@app.get("/choi/san-ao")
def san_ao_page():
    row = san_ao_account()
    board, mine, count = san_ao.leaderboard(get_db(), row["id"] if row else None)
    is_open, status = san_ao.market_status(datetime.now(TIMEZONE))
    return render_template("san_ao.html", account=row, board=san_ao_board_rows(board), mine=mine, players=count,
                           is_open=is_open, status=status, name=game_name(), start_cash=san_ao.START_CASH,
                           code=san_ao.show_code(row["id"]) if row else "")


@app.get("/choi/san-ao/bang.json")
def san_ao_board():
    if not san_ao_poll_ok():
        return san_ao_slow()
    group = str(request.args.get("nhom", "vn30"))[:8]
    if group == "ma":
        found = (san_ao.find_code(text) for text in str(request.args.get("ma", ""))[:600].split(",")[:san_ao.BOARD_MAX])
        codes = list(dict.fromkeys(code for code in found if code))
    else:
        codes = san_ao.group_codes(group, vn30_codes(), re.sub(r"[^A-Z0-9]", "", str(request.args.get("cs", "")).upper())[:6])
    quote_of = san_ao.quotes(codes)
    now = datetime.now(TIMEZONE)
    codes = [code for code in codes if code in quote_of and (group == "ma" or san_ao.still_trading(quote_of[code], now.date()))]
    shown = {code: quote_of[code] for code in codes}
    bases = san_ao.quotes(san_ao.underlyings(shown))
    index = san_ao_vn30(now) if any(quote["kind"] == "D" for quote in shown.values()) else None
    is_open, status = san_ao.market_status(now)
    data = {"rows": [san_ao.enrich(san_ao.board_row(quote), bases.get(quote.get("underlying", "")),
                                   index and index["value"], now.date()) for quote in shown.values()],
            "open": is_open, "status": status, "at": now.strftime("%H:%M:%S")}
    if index:
        data["index"] = index
    if group == "cw":
        data["bases"] = san_ao.warrant_bases()
    return game_json(data)


def san_ao_vn30(now):
    """Chỉ số VN30 mới nhất của trang Thị trường (làm mới 15 giây một lần trong giờ), để tính độ lệch của phái sinh.
    Số của phiên trước thì ghi rõ ngày, để khách không tưởng đó là chỉ số lúc này."""
    feed = dich_vu.price_board.index.current()
    closes = feed["data"].get("closes") if feed else None
    if not closes:
        return None
    day = feed["data"].get("date", "")
    same_day = day == now.strftime("%d/%m/%Y")
    return {"value": closes[-1], "note": f"lấy lúc {feed['fetched_at'].strftime('%H:%M')}" if same_day else
            f"đóng cửa phiên {day[:5]}"}


@app.get("/choi/san-ao/tim.json")
def san_ao_search():
    if not san_ao_poll_ok():
        return san_ao_slow()
    return game_json({"items": [{"code": item["code"], "label": item["label"], "name": item["name"],
                                 "kind": san_ao.KINDS[item["kind"]], "exchange": item["exchange"]}
                                for item in san_ao.search(request.args.get("q", ""))]})


@app.get("/choi/san-ao/tai-khoan.json")
def san_ao_me():
    if not san_ao_poll_ok():
        return san_ao_slow()
    row = san_ao_account()
    return game_json(san_ao_view(row) if row else {"account": None})


@app.post("/choi/san-ao/mo-tai-khoan")
def san_ao_open():
    if loc_bot.reason(request.headers.get("User-Agent", ""), request.headers, ip_nguon.lookup(str(visitor_ip())),
                      request.path):
        return game_json({"loi": "Trang không mở tài khoản cho máy tự động."}, 403)
    if not take_slot("san-ao-mo", SAN_AO_OPEN_LIMITS):
        return game_json({"loi": "Máy này đã mở nhiều tài khoản quá. Dùng mã khôi phục để vào lại tài khoản cũ nhé."}, 429)
    name = remember_name(request.form.get("ten", ""))
    with transaction() as db:
        code = san_ao.new_account(db, name, visitor_id(), datetime.now(TIMEZONE))
    return san_ao_remember(game_json({"code": san_ao.show_code(code)}), code)


@app.post("/choi/san-ao/khoi-phuc")
def san_ao_restore():
    code = san_ao.clean_code(request.form.get("ma", ""))
    if not take_slot("san-ao-khoi-phuc", SAN_AO_RESTORE_LIMITS):
        return game_json({"loi": "Bạn thử nhiều lần quá. Chờ một tiếng rồi thử lại nhé."}, 429)
    if not code or san_ao.account_row(get_db(), code) is None:
        return game_json({"loi": "Không thấy tài khoản nào với mã này. Mã có 12 chữ và số, như ABCD-EFGH-JKLM."}, 404)
    return san_ao_remember(game_json({"code": san_ao.show_code(code)}), code)


@app.post("/choi/san-ao/thoat")
def san_ao_leave():
    response = game_json({"ok": True})
    response.delete_cookie(SAN_AO_COOKIE, path="/choi/san-ao", secure=COOKIE_SECURE, httponly=True, samesite="Lax")
    return response


def san_ao_price(text, kind):
    """Giá khách gõ (nghìn đồng như trên bảng giá; phái sinh là điểm) thành đồng hay điểm."""
    raw = str(text or "").strip().replace(" ", "")
    if "," in raw:  # Kiểu Việt Nam: 1.815,5 hay 25,5.
        raw = raw.replace(".", "").replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        return None
    if not 0 < value < 1e7:
        return None
    return round(value, 1) if kind == "D" else round(value * 1000, 2)


@app.post("/choi/san-ao/dat-lenh")
def san_ao_order():
    row = san_ao_account()
    if row is None:
        return game_json({"loi": "Bạn cần mở tài khoản trước."}, 401)
    code = san_ao.find_code(request.form.get("ma", ""))
    side = request.form.get("chieu", "")
    kind_of_order = request.form.get("kieu", "LO")
    try:
        qty = int(str(request.form.get("kl", "")).replace(".", "").replace(",", "").strip())
    except ValueError:
        qty = 0
    if code is None or side not in ("mua", "ban") or kind_of_order not in ("LO", "MP"):
        return game_json({"loi": "Chọn mã, chiều mua hay bán và loại lệnh."}, 400)
    if not take_slot("san-ao-lenh", SAN_AO_ORDER_LIMITS):
        return game_json({"loi": "Bạn đặt nhiều lệnh quá. Nghỉ chút rồi đặt tiếp nhé."}, 429)
    db = get_db()
    now = datetime.now(TIMEZONE)
    quote_of = san_ao.quotes([code] + san_ao.codes_for(db, row["id"]))
    quote = quote_of.get(code)
    if quote is None:
        return game_json({"loi": "Chưa lấy được giá của mã này. Thử lại sau ít giây nhé."}, 503)
    price = san_ao_price(request.form.get("gia", ""), quote["kind"]) if kind_of_order == "LO" else None
    if kind_of_order == "LO" and price is None:
        return game_json({"loi": "Nhập giá đặt, ví dụ 25,5 (nghìn đồng)."}, 400)
    with transaction() as db:
        order_id, error = san_ao.place(db, row["id"], side, kind_of_order, price, qty, quote, now, quote_of)
    if error:
        return game_json({"loi": error}, 400)
    order = san_ao.order_by_id(get_db(), order_id)
    shown = quote["label"]
    if order["kl_khop"]:
        unit = "điểm" if quote["kind"] == "D" else "nghìn đồng"
        fill_price = order["gia_khop"] if quote["kind"] == "D" else order["gia_khop"] / 1000
        message = (f"Đã khớp {market.vn_number(order['kl_khop'], 0)}/{market.vn_number(order['kl'], 0)} {shown}, "
                   f"giá bình quân {market.vn_number(fill_price, 2)} {unit}.")
    elif order["trang_thai"] == "huy":
        message = f"Lệnh MP {shown} không khớp được vì bên kia đang trống, lệnh đã huỷ."
    else:
        message = f"Đã đặt lệnh {'mua' if side == 'mua' else 'bán'} {shown}, đang chờ khớp."
    return game_json({"message": message, **san_ao_view(san_ao.account_row(get_db(), row["id"]))})


@app.post("/choi/san-ao/huy-lenh")
def san_ao_cancel():
    row = san_ao_account()
    order_id = request.form.get("id", type=int)
    if row is None or order_id is None:
        return game_json({"loi": "Không có lệnh này."}, 400)
    with transaction() as db:
        done = san_ao.cancel(db, row["id"], order_id)
    if not done:
        return game_json({"loi": "Lệnh này đã khớp, đã huỷ hay đã hết hiệu lực."}, 400)
    return game_json({"message": "Đã huỷ lệnh.", **san_ao_view(row)})
