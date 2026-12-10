"""Trang quản trị: đăng nhập, duyệt lời nhắn, Đang làm gì, Ghi chép, Vườn ghi chú, vĩ mô, lịch sự kiện và thống kê."""
import hashlib
import hmac
import ipaddress
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone

from flask import abort, flash, redirect, render_template, request, session, url_for

import garden
import ip_nguon
import lich
import loc_bot
import sao_luu
import vi_mo
from app import (
    ADMIN_PASSWORD, APPROVED_SHOWN, BASE_DIR, COOKIE_SECURE, NOW_FIELDS, NOW_VALUE_MAX, OWNER_COOKIE, PRIVATE_KEPT_MAX,
    TIMEZONE, VISITS_KEEP_DAYS, absolute_url, admin_required, app, bars, clean_line, clean_text, get_db, get_setting, is_admin,
    latest, link_text, load_books, load_now_fields, load_now_history, load_predictions, password_tag, save_now_fields,
    set_setting, take_slot, today_vn, too_long, transaction, utc_now, visitor_id,
)


LOGIN_LIMITS = ((5, 900),)
BOOK_TITLE_MAX = 200
BOOK_AUTHOR_MAX = 120
BOOK_NOTE_MAX = 500
CLAIM_MAX = 300
REVIEW_MAX = 500
CONFIDENCE_MIN = 50
CONFIDENCE_MAX = 99
QUESTION_MAX = 300
QUESTION_NOTE_MAX = 600
BOOK_SCORE_MAX = 10
NOTE_TITLE_MAX = 120
NOTE_BODY_MAX = 20000
VISITS_SHOWN = 200
VISITS_TOP = 10


def clear_attempts(scope):
    get_db().execute(
        "DELETE FROM attempts WHERE scope = ? AND visitor = ?", (scope, visitor_id())
    )


def password_matches(candidate):
    return hmac.compare_digest(
        hashlib.sha256(candidate.encode()).digest(),
        hashlib.sha256(ADMIN_PASSWORD.encode()).digest(),
    )


@app.get("/admin")
def admin():
    if not is_admin():
        return render_template("admin_login.html", error=None)
    db = get_db()
    pending = db.execute(
        "SELECT * FROM messages WHERE status = 'pending' ORDER BY created_at, id"
    ).fetchall()
    approved = db.execute(
        "SELECT * FROM messages WHERE status = 'approved' "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        (APPROVED_SHOWN,),
    ).fetchall()
    private = db.execute(
        "SELECT * FROM private_messages ORDER BY created_at DESC, id DESC LIMIT ?", (PRIVATE_KEPT_MAX,)
    ).fetchall()
    fields, updated_at = load_now_fields()
    return render_template(
        "admin.html", pending=pending, approved=approved, private=private, fields=fields, updated_at=updated_at,
        now_log=load_now_history(db),
        backup_last=get_setting("backup_last"), backup_dir=str(sao_luu.default_target(BASE_DIR)),
    )


@app.post("/admin/login")
def admin_login():
    if not take_slot("login", LOGIN_LIMITS):
        error = "Sai mật khẩu quá nhiều lần. Bạn thử lại sau 15 phút nhé."
        return render_template("admin_login.html", error=error), 429
    if not password_matches(request.form.get("password", "")):
        return render_template("admin_login.html", error="Mật khẩu không đúng."), 401
    clear_attempts("login")
    session.clear()
    session.permanent = True
    session["admin"] = password_tag()
    session["admin_since"] = time.time()
    response = redirect(url_for("admin"))
    # Máy này của chủ trang: từ nay không đếm vào lượt xem, kể cả khi đã đăng xuất (loc_bot.py).
    response.set_cookie(OWNER_COOKIE, "1", max_age=400 * 86400, secure=COOKIE_SECURE, httponly=True, samesite="Lax")
    return response


@app.post("/admin/logout")
def admin_logout():
    if is_admin():
        set_setting("admin_logout_at", str(time.time()))
    session.clear()
    return redirect(url_for("admin"))


@app.post("/admin/messages/<int:message_id>/approve")
@admin_required
def admin_approve(message_id):
    get_db().execute(
        "UPDATE messages SET status = 'approved' WHERE id = ? AND status = 'pending'",
        (message_id,),
    )
    flash("Đã duyệt lời nhắn.", "ok")
    return redirect(url_for("admin"))


@app.post("/admin/messages/<int:message_id>/delete")
@admin_required
def admin_delete(message_id):
    get_db().execute("DELETE FROM messages WHERE id = ?", (message_id,))
    flash("Đã xoá lời nhắn.", "ok")
    return redirect(url_for("admin"))


@app.post("/admin/now")
@admin_required
def admin_now():
    values = {key: clean_line(request.form.get(key, "")) for key in NOW_FIELDS}
    if any(len(value) > NOW_VALUE_MAX for value in values.values()):
        flash(f"Mỗi ô dài tối đa {NOW_VALUE_MAX} ký tự. Chưa lưu gì cả.", "error")
        return redirect(url_for("admin"))
    stamp = utc_now()
    with transaction() as db:
        save_now_fields(db, values, stamp)
    flash("Đã lưu trang Đang diễn ra.", "ok")
    return redirect(url_for("admin"))


# --- Quản trị: Ghi chép ---


@app.get("/admin/ghi-chep")
@admin_required
def admin_notebook():
    db = get_db()
    open_items, done, _ = load_predictions(db)
    reading_now, finished = load_books(db)
    return render_template(
        "admin_notebook.html",
        books=reading_now + finished,
        open_items=open_items,
        done=done,
        today=datetime.now(TIMEZONE).date().isoformat(),
        limits={
            "book_score": BOOK_SCORE_MAX, "book_title": BOOK_TITLE_MAX, "book_author": BOOK_AUTHOR_MAX, "book_note": BOOK_NOTE_MAX,
            "claim": CLAIM_MAX, "review": REVIEW_MAX, "confidence_min": CONFIDENCE_MIN, "confidence_max": CONFIDENCE_MAX,
            "question": QUESTION_MAX, "question_note": QUESTION_NOTE_MAX,
        },
        questions=latest(db, "questions", APPROVED_SHOWN),
    )


def back_to_notebook(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_notebook"))


def book_score(value):
    """None khi để trống, False khi sai, còn lại là điểm từ 0 đến 10."""
    value = value.strip()
    if not value:
        return None
    if not re.fullmatch(r"[0-9]{1,2}", value) or int(value) > BOOK_SCORE_MAX:
        return False
    return int(value)


@app.post("/admin/tu-sach")
@admin_required
def admin_add_book():
    title = clean_line(request.form.get("title", ""))
    author = clean_line(request.form.get("author", ""))
    note = clean_text(request.form.get("note", ""))
    status = "reading" if request.form.get("status") == "reading" else "read"
    favorite = 1 if request.form.get("favorite") else 0
    score = book_score(request.form.get("score", ""))
    if score is False:
        return back_to_notebook(f"Điểm khuyên đọc là số nguyên từ 0 đến {BOOK_SCORE_MAX}, hoặc để trống. Chưa lưu gì cả.", "error")
    if not title or too_long((title, BOOK_TITLE_MAX), (author, BOOK_AUTHOR_MAX), (note, BOOK_NOTE_MAX)):
        return back_to_notebook("Cần có tên sách, và không ô nào quá dài. Chưa lưu gì cả.", "error")
    get_db().execute(
        "INSERT INTO books (title, author, note, status, favorite, score, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (title, author, note, status, favorite, score, utc_now()),
    )
    return back_to_notebook("Đã thêm vào tủ sách.")


@app.post("/admin/tu-sach/<int:book_id>/sua")
@admin_required
def admin_change_book(book_id):
    change = request.form.get("doi")
    if change == "da-doc":
        get_db().execute("UPDATE books SET status = 'read' WHERE id = ?", (book_id,))
    elif change == "rat-hay":
        get_db().execute("UPDATE books SET favorite = 1 - favorite WHERE id = ?", (book_id,))
    elif change == "diem":
        score = book_score(request.form.get("score", ""))
        if score is False:
            return back_to_notebook(f"Điểm khuyên đọc là số nguyên từ 0 đến {BOOK_SCORE_MAX}, hoặc để trống.", "error")
        get_db().execute("UPDATE books SET score = ? WHERE id = ?", (score, book_id))
    else:
        abort(400)
    return back_to_notebook("Đã cập nhật sách.")


@app.post("/admin/du-doan")
@admin_required
def admin_add_prediction():
    claim = clean_line(request.form.get("claim", ""))
    due_on = request.form.get("due_on", "").strip()
    try:
        confidence = int(request.form.get("confidence", ""))
        due = date.fromisoformat(due_on)
    except ValueError:
        return back_to_notebook("Độ tin hoặc ngày hạn chưa đúng. Chưa lưu gì cả.", "error")
    today = datetime.now(TIMEZONE).date()
    if not claim or too_long((claim, CLAIM_MAX)) or not CONFIDENCE_MIN <= confidence <= CONFIDENCE_MAX or due <= today:
        return back_to_notebook(
            f"Cần có nội dung, độ tin từ {CONFIDENCE_MIN} đến {CONFIDENCE_MAX}, và ngày hạn sau hôm nay. Chưa lưu gì cả.",
            "error",
        )
    get_db().execute(
        "INSERT INTO predictions (claim, confidence, due_on, created_at) VALUES (?, ?, ?, ?)",
        (claim, confidence, due.isoformat(), utc_now()),
    )
    return back_to_notebook("Đã đăng dự đoán. Từ giờ không sửa được nội dung nữa, chỉ chấm hoặc xoá.")


@app.post("/admin/du-doan/<int:prediction_id>/cham")
@admin_required
def admin_resolve_prediction(prediction_id):
    outcome = {"dung": 1, "sai": 0}.get(request.form.get("outcome"))
    review = clean_text(request.form.get("review", ""))
    if outcome is None or too_long((review, REVIEW_MAX)):
        return back_to_notebook("Hãy chọn đúng hay sai, và nhận xét đừng quá dài.", "error")
    get_db().execute(
        "UPDATE predictions SET outcome = ?, review = ?, resolved_at = ? WHERE id = ? AND outcome IS NULL",
        (outcome, review, utc_now(), prediction_id),
    )
    return back_to_notebook("Đã chấm dự đoán.")


@app.post("/admin/cau-hoi")
@admin_required
def admin_add_question():
    body = clean_line(request.form.get("body", ""))
    note = clean_text(request.form.get("note", ""))
    if not body or too_long((body, QUESTION_MAX), (note, QUESTION_NOTE_MAX)):
        return back_to_notebook("Cần có câu hỏi, và không ô nào quá dài. Chưa lưu gì cả.", "error")
    get_db().execute("INSERT INTO questions (body, note, created_at) VALUES (?, ?, ?)", (body, note, utc_now()))
    return back_to_notebook("Đã đăng câu hỏi.")


# --- Quản trị: Vườn ghi chú ---


@app.get("/admin/vuon")
@admin_required
def admin_garden():
    db = get_db()
    return render_template(
        "admin_garden.html",
        notes=db.execute("SELECT * FROM garden_notes ORDER BY updated_at DESC, id DESC").fetchall(),
        mentions=db.execute(
            "SELECT webmentions.*, garden_notes.title AS note_title, garden_notes.slug AS note_slug "
            "FROM webmentions JOIN garden_notes ON garden_notes.id = webmentions.note_id "
            "ORDER BY webmentions.status = 'approved', webmentions.created_at DESC LIMIT ?",
            (APPROVED_SHOWN,),
        ).fetchall(),
        stages=garden.STAGES,
        hints=garden.STAGE_HINTS,
        editing=None,
        limits={"title": NOTE_TITLE_MAX, "body": NOTE_BODY_MAX},
    )


@app.get("/admin/vuon/<int:note_id>")
@admin_required
def admin_edit_garden(note_id):
    note = get_db().execute("SELECT * FROM garden_notes WHERE id = ?", (note_id,)).fetchone()
    if not note:
        abort(404)
    return render_template(
        "admin_garden.html", notes=[], mentions=[], stages=garden.STAGES, hints=garden.STAGE_HINTS,
        editing=note, limits={"title": NOTE_TITLE_MAX, "body": NOTE_BODY_MAX},
    )


def back_to_garden(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_garden"))


@app.post("/admin/vuon")
@admin_required
def admin_save_garden():
    title = clean_line(request.form.get("title", ""))
    body = re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("body", "")))
    stage = request.form.get("stage", "seed")
    note_id = request.form.get("note_id", "").strip()
    slug = garden.slugify(title)
    if not title or not body or not slug or stage not in garden.STAGES:
        return back_to_garden("Cần có tiêu đề (có ít nhất một chữ hoặc số), nội dung và độ chín. Chưa lưu gì cả.", "error")
    if too_long((title, NOTE_TITLE_MAX), (body, NOTE_BODY_MAX)):
        return back_to_garden("Tiêu đề hoặc nội dung dài quá. Chưa lưu gì cả.", "error")
    db = get_db()
    now = utc_now()
    try:
        if note_id:
            # Đổi tiêu đề thì địa chỉ bài cũng đổi theo. Link [[...]] trong bài khác cần sửa theo tên mới.
            changed = db.execute(
                "UPDATE garden_notes SET title = ?, slug = ?, body = ?, stage = ?, updated_at = ? WHERE id = ?",
                (title, slug, body, stage, now, int(note_id)),
            ).rowcount
            if not changed:
                abort(404)
        else:
            db.execute(
                "INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (slug, title, body, stage, now, now),
            )
    except sqlite3.IntegrityError:
        return back_to_garden("Đã có ghi chú khác cùng tên (không tính dấu). Đặt tên khác nhé.", "error")
    flash("Đã lưu ghi chú.", "ok")
    return redirect(url_for("garden_note", slug=slug))


@app.post("/admin/webmention/<int:mention_id>")
@admin_required
def admin_check_webmention(mention_id):
    db = get_db()
    mention = db.execute(
        "SELECT webmentions.*, garden_notes.slug FROM webmentions "
        "JOIN garden_notes ON garden_notes.id = webmentions.note_id WHERE webmentions.id = ?",
        (mention_id,),
    ).fetchone()
    if not mention:
        abort(404)
    if request.form.get("doi") == "an":
        db.execute("UPDATE webmentions SET status = 'pending' WHERE id = ?", (mention_id,))
        return back_to_garden("Đã ẩn lời nhắc này khỏi trang.")
    target = absolute_url("garden_note", slug=mention["slug"])
    try:
        page = garden.fetch(mention["source"])
    except garden.FetchError as error:
        return back_to_garden(f"Chưa duyệt. {error}", "error")
    if not garden.links_to(page, target):
        return back_to_garden("Chưa duyệt. Trang nguồn không có link tới bài của bạn.", "error")
    title = clean_line(garden.page_title(page, link_text(mention["source"])))
    db.execute("UPDATE webmentions SET status = 'approved', title = ? WHERE id = ?", (title, mention_id))
    return back_to_garden("Trang nguồn có link tới bài. Đã hiện lời nhắc dưới bài.")


# --- Quản trị: bảng vĩ mô, lịch sự kiện, thống kê ---


@app.get("/admin/vi-mo")
@admin_required
def admin_macro():
    return render_template("admin_macro.html", items=vi_mo.manual_form(get_db()), today=today_vn().isoformat(),
                           limits={"value": vi_mo.VALUE_MAX, "source": vi_mo.SOURCE_MAX, "link": vi_mo.LINK_MAX})


@app.post("/admin/vi-mo")
@admin_required
def admin_save_macro():
    """Ghi một số nhập tay của bảng vĩ mô. Bỏ trống ô Mức là gỡ số đó khỏi trang."""
    key = request.form.get("key", "")
    back = redirect(url_for("admin_macro", _anchor=key if key in vi_mo.MANUAL else None))
    if key in vi_mo.MANUAL and not request.form.get("value", "").strip():
        get_db().execute("DELETE FROM macro_manual WHERE key = ?", (key,))
        flash(f"Đã gỡ: {vi_mo.MANUAL[key]}.", "ok")
        return back
    row, error = vi_mo.check_manual(key, request.form.get("value", ""), request.form.get("as_of", ""),
                                    request.form.get("source", ""), request.form.get("link", ""), today_vn())
    if error:
        flash(error + " Chưa lưu gì cả.", "error")
        return back
    vi_mo.save_manual(get_db(), row, utc_now())
    flash(f"Đã lưu: {vi_mo.MANUAL[key]}.", "ok")
    return back


@app.get("/admin/lich-su-kien")
@admin_required
def admin_lich():
    """Lịch vĩ mô cho trang /lich: Fed họp, ngày công bố CPI... Sự kiện doanh nghiệp thì trang tự lấy, không nhập ở đây."""
    today = today_vn()
    rows = get_db().execute("SELECT * FROM macro_events ORDER BY starts_on, id").fetchall()
    cutoff = today.isoformat()
    upcoming = [row for row in rows if (row["ends_on"] or row["starts_on"]) >= cutoff]
    past = [row for row in rows if (row["ends_on"] or row["starts_on"]) < cutoff]
    return render_template("admin_lich.html", upcoming=upcoming, past=list(reversed(past)), today=cutoff,
                           limits={"title": lich.TITLE_MAX, "note": lich.MACRO_NOTE_MAX, "source": lich.SOURCE_MAX,
                                   "link": lich.LINK_MAX}, span_max=lich.SPAN_MAX_DAYS)


@app.post("/admin/lich-su-kien")
@admin_required
def admin_save_lich():
    """Thêm (ô số trống) hoặc sửa một dòng lịch vĩ mô."""
    row, error = lich.check_event(request.form, today_vn())
    event_id = request.form.get("id", "")
    if error:
        flash(error + " Chưa lưu gì cả.", "error")
        return redirect(url_for("admin_lich", _anchor=f"su-kien-{event_id}" if event_id.isdigit() else "them"))
    db = get_db()
    if event_id.isdigit():
        changed = db.execute(
            "UPDATE macro_events SET starts_on = ?, ends_on = ?, title = ?, note = ?, source = ?, link = ? WHERE id = ?",
            (row["starts_on"], row["ends_on"], row["title"], row["note"], row["source"], row["link"], int(event_id)),
        ).rowcount
        flash(f"Đã sửa: {row['title']}." if changed else "Không còn sự kiện đó.", "ok" if changed else "error")
    else:
        db.execute(
            "INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["starts_on"], row["ends_on"], row["title"], row["note"], row["source"], row["link"], utc_now()),
        )
        flash(f"Đã thêm: {row['title']}.", "ok")
    return redirect(url_for("admin_lich"))


@app.post("/admin/lich-su-kien/<int:event_id>/xoa")
@admin_required
def admin_delete_lich(event_id):
    removed = get_db().execute("DELETE FROM macro_events WHERE id = ?", (event_id,)).rowcount
    flash("Đã xoá sự kiện khỏi lịch." if removed else "Không còn sự kiện đó.", "ok" if removed else "error")
    return redirect(url_for("admin_lich"))


def visit_start(day):
    """0 giờ (giờ Việt Nam) của một ngày, viết theo giờ UTC giống cột at của bảng visits."""
    return datetime(day.year, day.month, day.day, tzinfo=TIMEZONE).astimezone(timezone.utc).isoformat(timespec="seconds")


def visit_place(info):
    if info.get("private"):
        return "Mạng trong nhà"
    names = ", ".join(dict.fromkeys(name for name in (info.get("city"), info.get("country")) if name))
    return f"{info.get('flag', '')} {names}".strip() or "Chưa rõ"


def visit_country(info):
    if info.get("private"):
        return "Mạng trong nhà"
    return f"{info.get('flag', '')} {info.get('country', '')}".strip() or "Chưa rõ"


def visit_network(info):
    name = info.get("network", "")
    if name and info.get("asn"):
        return f"{name} (AS{info['asn']})"
    return name or "Chưa rõ"


@app.get("/admin/thong-ke")
@admin_required
def admin_stats():
    db = get_db()
    today = today_vn()
    days = [(today - timedelta(days=offset)).isoformat() for offset in range(29, -1, -1)]
    per_day = dict(db.execute("SELECT day, SUM(views) FROM page_views WHERE day >= ? GROUP BY day", (days[0],)).fetchall())
    values = [per_day.get(day, 0) for day in days]
    top = db.execute(
        "SELECT path, SUM(views) AS total FROM page_views WHERE day >= ? GROUP BY path ORDER BY total DESC LIMIT 20",
        (days[0],),
    ).fetchall()

    # Nhật ký truy cập: mỗi IP tra một lần ra nước, thành phố, nhà mạng bằng file DB-IP trên máy.
    # Số khách, nước, nhà mạng, nguồn dẫn tới, thiết bị chỉ tính người thật (loc_bot.py); máy có mục riêng.
    since = visit_start(today - timedelta(days=VISITS_KEEP_DAYS - 1))
    human = "ly_do = '' AND nguoi = 1"
    try:
        picked = str(ipaddress.ip_address(request.args.get("ip", "").strip()))
    except ValueError:
        picked = ""
    kind = request.args.get("loai", "")
    kinds = {"": "", "nguoi": " AND " + human, "chua": " AND ly_do = '' AND nguoi = 0", "may": " AND ly_do != ''"}
    if kind not in kinds:
        kind = ""
    where = "WHERE 1 = 1" + (" AND ip = ?" if picked else "") + kinds[kind]
    params = [picked] if picked else []
    found = db.execute(f"SELECT COUNT(*) FROM visits {where}", params).fetchone()[0]
    pages = max(1, -(-found // VISITS_SHOWN))
    try:
        page = min(max(1, int(request.args.get("trang", "1"))), pages)
    except ValueError:
        page = 1
    rows = db.execute(f"SELECT * FROM visits {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                      params + [VISITS_SHOWN, (page - 1) * VISITS_SHOWN])
    recent = []
    for row in rows.fetchall():
        info = ip_nguon.lookup(row["ip"])
        label = (loc_bot.REASONS.get(row["ly_do"], "Máy") if row["ly_do"]
                 else "Người" if row["nguoi"] else "Chưa chạy JavaScript")
        recent.append({**dict(row), "place": visit_place(info), "network": visit_network(info), "kind": label,
                       "bot": bool(row["ly_do"])})
    countries, networks = {}, {}
    per_ip = db.execute(f"SELECT ip FROM visits WHERE at >= ? AND {human} GROUP BY ip", (since,)).fetchall()
    for row in per_ip:
        info = ip_nguon.lookup(row["ip"])
        for counter, label in ((countries, visit_country(info)), (networks, visit_network(info))):
            counter[label] = counter.get(label, 0) + 1
    by_count = lambda counter: sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:VISITS_TOP]
    referrers = db.execute(
        f"SELECT referrer, COUNT(*) AS views FROM visits WHERE at >= ? AND {human} AND referrer != '' "
        "GROUP BY referrer ORDER BY views DESC, referrer LIMIT ?", (since, VISITS_TOP),
    ).fetchall()
    devices = db.execute(
        f"SELECT device, COUNT(DISTINCT ip) AS visitors FROM visits WHERE at >= ? AND {human} "
        "GROUP BY device ORDER BY visitors DESC, device LIMIT ?", (since, VISITS_TOP),
    ).fetchall()
    visitors_today = db.execute(
        f"SELECT COUNT(DISTINCT ip) FROM visits WHERE at >= ? AND {human}", (visit_start(today),),
    ).fetchone()[0]
    # Máy (bot): bao nhiêu lượt, vì lý do gì, đến từ mạng nào.
    bots = loc_bot.summary(db, since)
    bot_networks = {}
    for row in db.execute("SELECT ip, COUNT(*) FROM visits WHERE at >= ? AND ly_do != '' GROUP BY ip", (since,)):
        label = visit_network(ip_nguon.lookup(row[0]))
        bot_networks[label] = bot_networks.get(label, 0) + row[1]
    return render_template(
        "admin_stats.html", bars=bars(values), days=days, values=values, top=top,
        total=sum(values), today=per_day.get(days[-1], 0),
        visitors_today=visitors_today, visitors_month=len(per_ip), recent=recent, picked=picked,
        countries=by_count(countries), networks=by_count(networks), referrers=referrers, devices=devices,
        geo=ip_nguon.status(), keep_days=VISITS_KEEP_DAYS, shown_max=VISITS_SHOWN,
        bots=bots, bot_reasons=loc_bot.REASONS, bot_networks=by_count(bot_networks),
        kind=kind, page=page, pages=pages, found=found,
    )


@app.post("/admin/thong-ke/xoa-ip")
@admin_required
def admin_forget_ip():
    """Khách xin xoá dữ liệu của mình (trang Quyền riêng tư hứa làm được): xoá mọi lượt của một IP trong nhật ký."""
    try:
        ip = str(ipaddress.ip_address(request.form.get("ip", "").strip()))
    except ValueError:
        abort(400)
    removed = get_db().execute("DELETE FROM visits WHERE ip = ?", (ip,)).rowcount
    flash(f"Đã xoá {removed} lượt của IP {ip} khỏi nhật ký.", "ok")
    return redirect(url_for("admin_stats"))


# Mỗi loại: bảng dữ liệu, và trang quay về sau khi xoá.
DELETABLE = {
    "tu-sach": ("books", "admin_notebook"),
    "du-doan": ("predictions", "admin_notebook"),
    "cau-hoi": ("questions", "admin_notebook"),
    "lien-he": ("contact_links", "admin_profile"),
    "nghien-cuu": ("papers", "admin_profile"),
    "moc-doi": ("life_marks", "admin_profile"),
    "loi-nhan-rieng": ("private_messages", "admin"),
    "vuon": ("garden_notes", "admin_garden"),
    "webmention": ("webmentions", "admin_garden"),
    "dung-gi": ("uses_items", "admin_profile"),
    "bao-gia": ("price_alerts", "admin_finance"),
    "cv": ("cv_entries", "admin_cv"),
    "chi-tieu": ("expenses", "admin_expenses"),
    "nhat-ky-now": ("now_log", "admin"),
}


@app.post("/admin/<kind>/<int:item_id>/xoa")
@admin_required
def admin_delete_note(kind, item_id):
    if kind not in DELETABLE:
        abort(404)
    table, page = DELETABLE[kind]
    get_db().execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
    if table == "garden_notes":
        get_db().execute("DELETE FROM webmentions WHERE note_id = ?", (item_id,))
    flash("Đã xoá.", "ok")
    return redirect(url_for(page))
