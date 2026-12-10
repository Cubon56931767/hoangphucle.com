"""Đặt lịch gặp: khách tự chọn ngày giờ trên tờ lịch, chủ trang duyệt qua Telegram, và trang quản trị Lịch hẹn."""
import re
from datetime import date, datetime, timedelta

from flask import abort, flash, g, redirect, render_template, request, url_for

import dich_vu
import library
from app import (
    NAME_MAX, REPLY_TO_MAX, TIMEZONE, WEEKDAYS, WEEKDAYS_SHORT, admin_required, app, clean_line, clean_text, decide_meeting,
    get_db, has_link, send_owner, set_setting, slot_label, slot_time, take_slot, too_long, transaction, utc_now,
)


MEETING_LIMITS = ((3, 3600), (6, 86400))
MEETING_PENDING_MAX = 50
MEETING_TOPIC_MAX = 1000
MEETING_PLACE_MAX = 100
MEETING_REPLY_MAX = 300
MEETING_DURATIONS = (15, 30, 45, 60)
MEETING_DEFAULTS = {"from": 8, "to": 21, "days": 30, "notice": 12, "place": "Online (Google Meet)"}


def meeting_settings(db=None):
    """Giờ nhận hẹn, số ngày cho đặt trước, báo trước ít nhất bao nhiêu giờ, nơi gặp. Đổi ở /admin/lich-hen."""
    db = db or get_db()
    values = dict(MEETING_DEFAULTS)
    for key in MEETING_DEFAULTS:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (f"meeting_{key}",)).fetchone()
        if row:
            values[key] = row[0] if key == "place" else int(row[0])
    return values


def busy_meetings(db, now=None):
    """Lịch đã có (chờ duyệt hoặc đã nhận) từ hôm nay trở đi."""
    today = (now or datetime.now(TIMEZONE)).strftime("%Y-%m-%d")
    return db.execute(
        "SELECT * FROM meeting_requests WHERE status IN ('pending', 'accepted') AND starts_at >= ? ORDER BY starts_at",
        (today,),
    ).fetchall()


def meeting_times(settings):
    """Các giờ bắt đầu khách chọn được, 30 phút một mốc."""
    times = []
    minute = settings["from"] * 60
    while minute + 15 <= settings["to"] * 60:
        times.append(f"{minute // 60:02d}:{minute % 60:02d}")
        minute += 30
    return times


def meeting_calendar(settings, busy, now=None):
    """Tờ lịch từ thứ Hai tuần này tới hết số ngày cho đặt. Mỗi ô: ngày, chọn được không, đã có mấy hẹn."""
    now = now or datetime.now(TIMEZONE)
    first = now.date() + timedelta(days=1 if now.hour * 60 + now.minute + settings["notice"] * 60 > settings["to"] * 60 else 0)
    last = now.date() + timedelta(days=settings["days"])
    counts = {}
    for row in busy:
        counts[row["starts_at"][:10]] = counts.get(row["starts_at"][:10], 0) + 1
    day = now.date() - timedelta(days=now.weekday())
    weeks = []
    while day <= last:
        week = []
        for _ in range(7):
            week.append({
                "iso": day.isoformat(), "day": day.day, "month": day.month,
                "label": f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}",
                "open": first <= day <= last, "busy": counts.get(day.isoformat(), 0),
            })
            day += timedelta(days=1)
        weeks.append(week)
    return weeks


def check_meeting_time(db, day_text, time_text, minutes, settings, now=None):
    """Trả về (giờ bắt đầu, lỗi). Không cho chọn quá khứ, ngoài giờ nhận hẹn, hay trùng lịch đã có."""
    now = now or datetime.now(TIMEZONE)
    try:
        day = date.fromisoformat(day_text)
        hour, minute = (int(part) for part in time_text.split(":"))
        start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TIMEZONE)
    except (ValueError, TypeError):
        return None, "Bạn chọn một ngày trên lịch và một giờ nhé."
    if minutes not in MEETING_DURATIONS:
        return None, "Thời lượng chưa đúng."
    end = start + timedelta(minutes=minutes)
    if start < now + timedelta(hours=settings["notice"]):
        return None, f"Bạn đặt trước ít nhất {settings['notice']} giờ nhé."
    if day > now.date() + timedelta(days=settings["days"]):
        return None, f"Chỉ đặt được trong {settings['days']} ngày tới."
    if start.hour * 60 + start.minute < settings["from"] * 60 or end.hour * 60 + end.minute > settings["to"] * 60 or end.date() != day:
        return None, f"Mình nhận hẹn từ {settings['from']}:00 tới {settings['to']}:00. Bạn chọn giờ khác nhé."
    for row in busy_meetings(db, now):
        other = slot_time(row["starts_at"])
        if other < end and other + timedelta(minutes=row["minutes"]) > start:
            return None, f"Giờ này trùng một lịch đã có ({slot_label(row)}). Bạn chọn giờ khác nhé."
    return start, None


def create_meeting(db, form, start, minutes, settings, source=""):
    """Ghi một yêu cầu hẹn rồi báo bạn qua Telegram kèm nút Nhận, Từ chối. Trả về (số, mã link, lỗi).
    form có name, contact, topic, day, time. source: ghi thêm vào tin báo (vd. đặt qua trợ lý AI), khách không thấy."""
    token = library.new_token()
    request_id = None
    with transaction() as tx:
        pending = tx.execute("SELECT COUNT(*) FROM meeting_requests WHERE status = 'pending'").fetchone()[0]
        # Kiểm tra trùng lần nữa ngay trong lúc ghi, để hai người gửi cùng lúc không lấy trùng giờ.
        _, clash = check_meeting_time(tx, form["day"], form["time"], minutes, settings)
        if pending >= MEETING_PENDING_MAX:
            clash = "Mình đang có nhiều yêu cầu chờ. Bạn thử lại sau, hoặc gửi lời nhắn riêng nhé."
        if not clash:
            cursor = tx.execute(
                "INSERT INTO meeting_requests (slot_id, token, name, contact, topic, created_at, starts_at, "
                "minutes, place) VALUES (0, ?, ?, ?, ?, ?, ?, ?, ?)",
                (token, form["name"], form["contact"], form["topic"], utc_now(),
                 start.strftime("%Y-%m-%dT%H:%M"), minutes, settings["place"]),
            )
            request_id = cursor.lastrowid
    if clash:
        return None, None, clash
    row = db.execute("SELECT * FROM meeting_requests WHERE id = ?", (request_id,)).fetchone()
    # Kèm tên và nội dung để bạn quyết định ngay trên Telegram. Cách liên lạc của khách thì không gửi.
    send_owner(
        f"Yêu cầu hẹn số {request_id}: {slot_label(row)}\n"
        f"Tên: {row['name']}\n"
        + (f"{source}\n" if source else "")
        + f"Nội dung: {row['topic']}\n\n"
        f"Bấm nút bên dưới, hoặc gõ /nhan {request_id}, /tuchoi {request_id}, có thể thêm lời nhắn phía sau. "
        f"Cách liên lạc của khách ở /admin/lich-hen.",
        buttons=[("Nhận", f"hen:nhan:{request_id}"), ("Từ chối", f"hen:tuchoi:{request_id}")],
    )
    return request_id, token, None


def free_times(db, first_day, days, minutes, settings, now=None):
    """Giờ bắt đầu còn trống mỗi ngày (theo cùng luật với form /hen): [(ngày, [giờ, ...]), ...]. Ngày không còn giờ nào thì bỏ."""
    result = []
    for offset in range(days):
        day = (first_day + timedelta(days=offset)).isoformat()
        times = [t for t in meeting_times(settings)
                 if not check_meeting_time(db, day, t, minutes, settings, now)[1]]
        if times:
            result.append((day, times))
    return result


@app.route("/hen", methods=["GET", "POST"])
def meeting_page():
    db = get_db()
    settings = meeting_settings(db)
    form = {"name": "", "contact": "", "topic": "", "day": "", "time": "", "minutes": "30"}
    errors = []
    status = 200
    if request.method == "POST":
        form = {
            "name": clean_line(request.form.get("name", "")),
            "contact": clean_line(request.form.get("contact", "")),
            "topic": re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("topic", ""))),
            "day": request.form.get("day", ""),
            "time": request.form.get("time", ""),
            "minutes": request.form.get("minutes", "30"),
        }
        if request.form.get("website"):  # Ô bẫy, người thật không thấy.
            abort(400)
        if not form["name"] or len(form["name"]) > NAME_MAX or has_link(form["name"]):
            errors.append(f"Bạn nhớ điền tên, tối đa {NAME_MAX} ký tự, không kèm link nhé.")
        if not form["contact"] or len(form["contact"]) > REPLY_TO_MAX:
            errors.append("Bạn để lại email hoặc số điện thoại để mình liên lạc lại nhé.")
        if not form["topic"] or len(form["topic"]) > MEETING_TOPIC_MAX:
            errors.append(f"Bạn viết vài dòng muốn trao đổi gì, tối đa {MEETING_TOPIC_MAX} ký tự.")
        minutes = int(form["minutes"]) if form["minutes"].isdigit() else 0
        start, problem = check_meeting_time(db, form["day"], form["time"], minutes, settings)
        if problem:
            errors.append(problem)
        if not errors and not take_slot("hen", MEETING_LIMITS):
            errors.append("Bạn đã gửi nhiều yêu cầu rồi. Đợi mình trả lời nhé.")
        if not errors:
            request_id, token, clash = create_meeting(db, form, start, minutes, settings)
            if not clash:
                return redirect(url_for("meeting_status", token=token))
            errors.append(clash)
        status = 400
    busy = busy_meetings(db)
    return render_template(
        "meeting.html", weeks=meeting_calendar(settings, busy), times=meeting_times(settings),
        durations=MEETING_DURATIONS, settings=settings, form=form, errors=errors,
        busy=[{"when": slot_label(row), "status": row["status"]} for row in busy],
        weekdays=WEEKDAYS_SHORT, topic_max=MEETING_TOPIC_MAX, contact_max=REPLY_TO_MAX,
    ), status


@app.get("/hen/<token>")
def meeting_status(token):
    row = get_db().execute("SELECT * FROM meeting_requests WHERE token = ?", (token,)).fetchone()
    if not row or not row["starts_at"]:
        abort(404)
    g.noindex = True
    return render_template("meeting_status.html", item=row, when=slot_label(row))


# --- Quản trị: Lịch hẹn ---


def back_to_meetings(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_meetings"))


@app.get("/admin/lich-hen")
@admin_required
def admin_meetings():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM meeting_requests WHERE starts_at != '' "
        "ORDER BY status != 'pending', starts_at DESC LIMIT 100"
    ).fetchall()
    return render_template(
        "admin_meetings.html", requests=[{**dict(row), "when": slot_label(row)} for row in rows],
        settings=meeting_settings(db), reply_max=MEETING_REPLY_MAX, place_max=MEETING_PLACE_MAX,
        telegram_on=dich_vu.telegram_client.enabled,
    )


@app.post("/admin/lich-hen/cai-dat")
@admin_required
def admin_meeting_settings():
    try:
        values = {key: int(request.form.get(key, "")) for key in ("from", "to", "days", "notice")}
    except ValueError:
        return back_to_meetings("Các ô giờ và ngày phải là số. Chưa lưu gì cả.", "error")
    place = clean_line(request.form.get("place", ""))
    if not (0 <= values["from"] < values["to"] <= 24 and 1 <= values["days"] <= 90 and 0 <= values["notice"] <= 168):
        return back_to_meetings("Giờ bắt đầu phải trước giờ kết thúc, đặt trước 1 tới 90 ngày, báo trước 0 tới 168 giờ.", "error")
    if too_long((place, MEETING_PLACE_MAX)):
        return back_to_meetings("Ô nơi gặp dài quá. Chưa lưu gì cả.", "error")
    for key, value in values.items():
        set_setting(f"meeting_{key}", str(value))
    set_setting("meeting_place", place or MEETING_DEFAULTS["place"])
    return back_to_meetings("Đã lưu giờ nhận hẹn.")


@app.post("/admin/lich-hen/<int:request_id>")
@admin_required
def admin_decide_meeting(request_id):
    reply = clean_line(request.form.get("reply", ""))
    if too_long((reply, MEETING_REPLY_MAX)):
        return back_to_meetings("Lời nhắn cho khách dài quá.", "error")
    return back_to_meetings(decide_meeting(get_db(), request_id, request.form.get("doi") == "nhan", reply))
