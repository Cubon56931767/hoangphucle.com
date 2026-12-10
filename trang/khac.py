"""Các trang nhỏ khác: tìm kiếm, máy chủ, nhật ký máy và từng ngày, hộp thư thời gian (cả trang quản trị), khách cùng
hiện diện, trò đoán thị trường, Bầu trời, lịch âm và Góc ôn thi."""
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import unquote

from flask import abort, flash, g, get_template_attribute, redirect, render_template, request, send_file, url_for

import am_lich
import anh_trai_dat
import ban_chu
import bau_troi
import co_phieu
import dich_vu
import dien_nang
import hien_dien
import hop_thu
import loc_bot
import market
import may_bay
import nhat_ky
import noi_da_di
import radar_vn
import search
import server_status
import tro_doan
from app import (
    CHANGELOG, HEARTBEATS_PER_DAY, HEARTBEAT_SECONDS, OWNER_COOKIE, SECRET_KEY, SITE_LAUNCH, SITE_URL, TIMEZONE, UPTIME_DAYS,
    absolute_url, admin_required, app, clean_line, clean_text, days_online_text, get_db, has_link, is_admin,
    is_terminal_client, json_response, load_reading, public_posts, take_slot, terminal_pen, terminal_text, today_vn,
    transaction, utc_now, visitor_id, visitor_ip, vn30_codes,
)


# TP.HCM không đổi giờ theo mùa, nên tính ngày bằng phép cộng này được, kể cả ngay trong câu SQL.
VN_OFFSET_SECONDS = 7 * 3600
BOT_AGENT = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|httpx|headless", re.IGNORECASE)
# Trò đoán thị trường và phiếu đoán của khách ở trang Dự đoán.
GAME_LIMITS = ((60, 600), (400, 86400))
# Trang Bầu trời theo vị trí của khách: mỗi lần có thể là một lượt hỏi adsb.lol (500 lượt một ngày cho cả trang).
BAU_TROI_LIMITS = ((12, 600), (40, 86400))
DIARY_DAYS = 30


@app.get("/may-chu")
def server_page():
    db = get_db()
    items, _ = load_reading()
    return render_template(
        "server.html",
        status=server_status.snapshot(),
        days_online=days_online_text(today_vn()),
        history=uptime_history(db),
        power=dien_nang.card(db),
        radar=radar_vn.view(),
        news_count=len(items),
        message_count=db.execute("SELECT COUNT(*) FROM messages WHERE status = 'approved' AND open_on <= ?",
                                 (today_vn().isoformat(),)).fetchone()[0],
        changelog=CHANGELOG,
    )


def uptime_history(db, now=None):
    """Mỗi ngày một ô, theo giờ Việt Nam. Ngày trước khi bắt đầu ghi thì để trống, không tính là tắt máy."""
    now = time.time() if now is None else now
    first = db.execute("SELECT MIN(slot) FROM heartbeats").fetchone()[0]
    if first is None:
        return None
    beats_by_day = dict(db.execute(
        "SELECT (slot * ? + ?) / 86400 AS day, COUNT(*) FROM heartbeats GROUP BY day",
        (HEARTBEAT_SECONDS, VN_OFFSET_SECONDS),
    ).fetchall())
    now_slot = int(now // HEARTBEAT_SECONDS)
    today = int((now + VN_OFFSET_SECONDS) // 86400)
    days, total_beats, total_expected = [], 0, 0
    for day in range(today - UPTIME_DAYS + 1, today + 1):
        start = (day * 86400 - VN_OFFSET_SECONDS) // HEARTBEAT_SECONDS
        beats = beats_by_day.get(day, 0)
        # Không tính ô đang chạy dở, vì nhịp của ô đó có thể chưa kịp ghi.
        expected = max(min(start + HEARTBEATS_PER_DAY, now_slot) - max(start, first), beats)
        label = f"{datetime.fromtimestamp(day * 86400, timezone.utc):%d/%m/%Y}"
        if expected <= 0:
            days.append({"kind": "none", "title": f"{label}: chưa ghi"})
            continue
        percent = beats / expected * 100
        kind = "full" if percent >= 99 else "part" if percent >= 50 else "down"
        days.append({"kind": kind, "title": f"{label}: {market.vn_number(percent, 1)}%"})
        total_beats += beats
        total_expected += expected
    return {
        "days": days,
        "percent": market.vn_number(total_beats / total_expected * 100, 1) if total_expected else None,
        "since": f"{datetime.fromtimestamp(first * HEARTBEAT_SECONDS, TIMEZONE):%d/%m/%Y}",
    }


@app.get("/lich-am")
def lich_am_page():
    """Lịch âm (am_lich.py): lưới tháng có ngày âm, Can Chi, tiết khí, ngày lễ. Tính hết trong máy, không gọi mạng."""
    view = am_lich.page(request.args, today_vn(), datetime.now(TIMEZONE).hour)
    if is_terminal_client():
        return terminal_text(am_lich.text(terminal_pen(), view))
    return render_template("lich_am.html", view=view)


@app.get("/bau-troi")
def bau_troi_page():
    """Bầu trời Sài Gòn (bau_troi.py): máy bay, bão, ISS, ảnh Trái Đất. Số do máy chủ hỏi các nguồn công khai rồi giữ lại.
    ?dang=json: chỉ khối máy bay (static/bau-troi.js làm mới 3 phút một lần), JSON nên không đếm lượt xem."""
    if request.args.get("dang") == "json":
        # Theo vị trí của khách: toạ độ làm tròn, chỉ giữ trong bộ nhớ; mỗi khách hỏi vừa phải (BAU_TROI_LIMITS).
        place = None
        if request.args.get("lat") and request.args.get("lon") and take_slot("bau-troi", BAU_TROI_LIMITS):
            place = bau_troi.locate(request.args.get("lat"), request.args.get("lon"))
        view = bau_troi.page(place) if place else None
        parts = {"may-bay": str(get_template_attribute("_bau_troi.html", "may_bay_khoi")(
            view["planes"] if view else may_bay.view()))}
        if view:
            parts["iss"] = str(get_template_attribute("_bau_troi.html", "iss_khoi")(view["iss"])) if view["iss"] else ""
            parts["bao"] = str(get_template_attribute("_bau_troi.html", "bao_ds")(view["storms"]))
            parts["noi"] = place["label"]
            parts["tieu-de"] = {"may-bay": f"Máy bay quanh {place['label']}", "iss": f"Trạm vũ trụ ISS bay qua {place['label']}"}
        elif request.args.get("lat"):
            parts["gioi-han"] = True
        return json_response(parts)
    return render_template("bau_troi.html", page=bau_troi.page(), chu_quyen=noi_da_di.CHU_QUYEN)


@app.get("/bau-troi/trai-dat/<name>.jpg")
def earth_image(name):
    """Ảnh Trái Đất của camera EPIC (NASA, phạm vi công cộng), máy chủ đã tải về và thu nhỏ (anh_trai_dat.py)."""
    path = anh_trai_dat.file_for(name)
    if path is None:
        abort(404)
    return send_file(path, mimetype="image/jpeg", max_age=7 * 86400, conditional=True)


# --- Tìm kiếm toàn trang ---


@app.get("/tim")
def search_page():
    query = clean_line(request.args.get("q", ""))[:search.QUERY_MAX]
    results = search.run(get_db(), query) if query else []
    return render_template("search.html", query=query, results=results)


# --- Trò đoán thị trường (tro_doan.py), lệnh doan trong cửa sổ dòng lệnh ---


def game_totals(db):
    row = db.execute("SELECT COALESCE(SUM(plays), 0), COALESCE(SUM(hits), 0) FROM game_days").fetchone()
    return {"plays": row[0], "hits": row[1], "rate": round(row[1] / row[0] * 100) if row[0] else None}


@app.route("/tro-doan.json", methods=["GET", "POST"])
def guess_game():
    """GET: một ván mới (120 phiên giá đã giấu tên mã). POST: chấm ván đó, rồi mới cho biết mã nào."""
    if not take_slot("tro-doan", GAME_LIMITS):
        return json_response({"error": "Bạn chơi hơi nhanh. Nghỉ một lát rồi thử lại nhé."}, 429)
    if request.method == "GET":
        game = tro_doan.new_round(vn30_codes(), co_phieu.history, SECRET_KEY)
        if not game:
            return json_response({"error": "Chưa lấy được giá để ra đề. Bạn thử lại sau một lát nhé."}, 503)
        return json_response({**game, "ahead": tro_doan.AHEAD, "totals": game_totals(get_db())})
    result = tro_doan.answer(request.form.get("token", ""), request.form.get("guess", ""), co_phieu.history, SECRET_KEY)
    if not result:
        return json_response({"error": "Ván này không chấm được. Gõ doan để chơi ván mới."}, 400)
    info = co_phieu.company(result["code"], fallback_codes=set(vn30_codes())) or {}
    with transaction() as db:
        db.execute(
            "INSERT INTO game_days (day, plays, hits) VALUES (?, 1, ?) "
            "ON CONFLICT (day) DO UPDATE SET plays = plays + 1, hits = hits + excluded.hits",
            (today_vn().isoformat(), int(result["right"])),
        )
        totals = game_totals(db)
    change = result["change"]
    return json_response({
        "right": result["right"], "went": result["went"], "code": result["code"], "name": info.get("name", ""),
        "from": result["from"].strftime("%d/%m/%Y"), "cut": result["cut"].strftime("%d/%m/%Y"),
        "end": result["end"].strftime("%d/%m/%Y"), "change": ("+" if change > 0 else "") + market.vn_number(change) + "%",
        "after": result["after"], "url": url_for("stock_page", code=result["code"]), "totals": totals,
    })


# --- Khách cùng hiện diện (hien_dien.py): chỉ trong bộ nhớ, không ghi xuống đĩa ---


@app.get("/hien-dien.json")
def presence_live():
    """Trang đang mở báo về đây khoảng 20 giây một lần. Trả về số người đang xem và họ đang ở mục nào."""
    agent = request.headers.get("User-Agent", "") or "bot"
    if not BOT_AGENT.search(agent) and not is_admin():
        hien_dien.touch(visitor_id(), request.args.get("o", "/")[:200])
        if not request.cookies.get(OWNER_COOKIE):
            # Trang đã chạy JavaScript: lượt mở trang này là người thật, giờ mới cộng vào số lượt xem (loc_bot.py).
            try:
                # location.pathname giữ chữ có dấu ở dạng %C3%A1, còn nhật ký ghi request.path đã giải mã.
                loc_bot.confirm(get_db(), str(visitor_ip()), unquote(request.args.get("o", "/")),
                                request.args.get("m", "")[:32])
            except sqlite3.Error:
                pass
    return json_response(hien_dien.snapshot())


# --- Nhật ký của Mac Mini và cỗ máy thời gian (nhat_ky.py) ---


def diary_first_day(db):
    """Ngày xa nhất còn số liệu: ngày mở trang, hoặc ngày đầu còn lượt xem."""
    first = db.execute("SELECT MIN(day) FROM page_views").fetchone()[0]
    try:
        return max(SITE_LAUNCH, date.fromisoformat(first)) if first else SITE_LAUNCH
    except ValueError:
        return SITE_LAUNCH


def diary_day(db, day, today):
    posts = [post for post in public_posts() if post["date"] == day]
    now = time.time()
    # Câu tiền điện (dien_nang.py) chèn sau câu độ bận, nên bản chữ cho curl cũng có.
    return dien_nang.add_to_diary(nhat_ky.day_view(db, day, posts, today, now), db, now)


@app.get("/nhat-ky-may")
def diary_page():
    db = get_db()
    today = today_vn()
    first = min(diary_first_day(db), today)
    days = [diary_day(db, day, today) for day in nhat_ky.days_between(first, today)[:DIARY_DAYS]]
    if is_terminal_client():
        return terminal_text(ban_chu.diary_page(terminal_pen(), days))
    return render_template("diary.html", days=days, first=first, today=today)


@app.get("/ngay/<day_text>")
def time_machine(day_text):
    """Cỗ máy thời gian: trang của một ngày bất kỳ từ lúc mở trang tới hôm nay."""
    db = get_db()
    today = today_vn()
    first = min(diary_first_day(db), today)
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        abort(404)
    if day_text != day.isoformat() or not first <= day <= today:
        abort(404)
    return render_template(
        "time_machine.html", item=diary_day(db, day, today), first=first, today=today,
        total=(today - first).days, position=(day - first).days,
        older=day - timedelta(days=1) if day > first else None, newer=day + timedelta(days=1) if day < today else None,
    )


# --- Hộp thư thời gian (hop_thu.py): thư niêm lại, tới ngày hẹn mới mở ---


def hop_thu_form(form, errors, status):
    """Trang /hop-thu-thoi-gian bằng HTML. Chủ trang đã đăng nhập thấy cả nội dung thư (owner=True)."""
    today = today_vn()
    return render_template(
        "hop_thu.html", view=hop_thu.board(get_db(), today, owner=is_admin()), form=form, errors=errors,
        options=hop_thu.form_options(today, form["choice"]), anonymous=hop_thu.ANONYMOUS,
        limits={"name": hop_thu.NAME_MAX, "body": hop_thu.BODY_MAX},
    ), status


@app.route("/hop-thu-thoi-gian", methods=["GET", "POST"])
def hop_thu_page():
    form = {"name": "", "body": "", "choice": hop_thu.DEFAULT_CHOICE, "custom": "", "private": False}
    if request.method == "GET":
        if is_terminal_client():
            return terminal_text(hop_thu.text(terminal_pen(), hop_thu.board(get_db(), today_vn())))
        return hop_thu_form(form, [], 200)
    form = {
        "name": clean_line(request.form.get("name", "")),
        "body": re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("body", ""))),
        "choice": request.form.get("mo_sau", "")[:20],
        "custom": request.form.get("ngay_mo", "").strip()[:10],
        "private": request.form.get("rieng") == "1",
    }
    if not take_slot("hop-thu", hop_thu.LIMITS):
        return hop_thu_form(form, ["Bạn gửi hơi nhiều rồi. Nghỉ một lát rồi quay lại nhé."], 429)
    if request.form.get("website"):
        # Ô bẫy có chữ thì đó là robot. Vẫn báo thành công để nó không thử cách khác, nhưng không lưu gì.
        flash(hop_thu.BOT_THANKS, "ok")
        return redirect(url_for("hop_thu_page"))
    today = today_vn()
    opens, errors = hop_thu.check(form["name"], form["body"], form["choice"], form["custom"], today, has_link)
    if errors:
        return hop_thu_form(form, errors, 400)
    with transaction() as db:
        token = hop_thu.add(db, form["name"], form["body"], form["private"], today, opens, utc_now())
    if not token:
        return hop_thu_form(form, ["Hộp thư đang có nhiều thư chờ duyệt quá. Bạn quay lại sau nhé."], 400)
    # Cùng đường báo với Sổ lưu bút: chỉ có số thư chờ, không kèm tên hay nội dung, tối đa một tin mỗi phút.
    if dich_vu.telegram_client.enabled:
        dich_vu.telegram_client.notify(hop_thu.notify_text(get_db(), SITE_URL))
    flash(hop_thu.THANKS, "ok")
    return redirect(url_for("hop_thu_letter", token=token))


@app.get("/hop-thu-thoi-gian/thu/<token>")
def hop_thu_letter(token):
    """Link riêng của người gửi: tình trạng thư. Nội dung chỉ hiện từ ngày mở, và không bao giờ với thư riêng."""
    row = hop_thu.find(get_db(), token)
    if not row:
        abort(404)
    g.noindex = True
    if is_terminal_client():
        return terminal_text(hop_thu.status_text(terminal_pen(), hop_thu.card(row, today_vn())))
    item = hop_thu.card(row, today_vn(), owner=is_admin())
    return render_template("hop_thu_thu.html", item=item, state=hop_thu.status(item),
                           link=absolute_url("hop_thu_letter", token=row["token"]))


@app.get("/hop-thu-thoi-gian.json")
def hop_thu_json():
    """Phần khách được xem, kể cả khi chủ trang đang đăng nhập: thư đang niêm không bao giờ có nội dung."""
    return json_response(hop_thu.as_json(hop_thu.board(get_db(), today_vn())))


@app.get("/admin/hop-thu")
@admin_required
def admin_hop_thu():
    return render_template("admin_hop_thu.html", lists=hop_thu.admin_lists(get_db(), today_vn()),
                           telegram_on=dich_vu.telegram_client.enabled)


@app.post("/admin/hop-thu/<int:letter_id>/<action>")
@admin_required
def admin_hop_thu_decide(letter_id, action):
    if action not in hop_thu.ACTIONS:
        abort(404)
    if hop_thu.decide(get_db(), letter_id, action, utc_now()):
        flash(hop_thu.ACTIONS[action], "ok")
    else:
        flash("Lá thư này đã được xử lý hoặc không còn nữa.", "error")
    return redirect(url_for("admin_hop_thu"))


# --- Góc ôn thi (/on-thi): hai app chuyển từ artifact của chủ trang (tmp/on-thi/port.py), chạy hẳn trong trình duyệt ---
# Tiến độ, điểm, lỗi sai của khách lưu ở localStorage của chính họ; máy chủ chỉ trả trang, không nhận dữ liệu nào.

IELTS_DATE = date(2026, 12, 14)
CFA_DATE = date(2027, 2, 25)


@app.get("/on-thi")
def on_thi_page():
    today = today_vn()
    return render_template("on_thi.html", ielts_days=max(0, (IELTS_DATE - today).days), ielts_date=f"{IELTS_DATE:%d/%m/%Y}",
                           cfa_days=max(0, (CFA_DATE - today).days), cfa_date=f"{CFA_DATE:%d/%m/%Y}")


@app.get("/on-thi/ielts")
def on_thi_ielts():
    return render_template("on_thi_ielts.html")


@app.get("/on-thi/cfa")
def on_thi_cfa():
    return render_template("on_thi_cfa.html")
