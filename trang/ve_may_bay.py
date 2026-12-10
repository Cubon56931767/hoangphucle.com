"""Vé máy bay: trang quản trị săn vé (riêng tư) và trang công khai tìm chuyến bay, nơi bán, gợi ý chặng (SerpApi)."""
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

from flask import abort, flash, g, redirect, render_template, request, url_for

import google_ve
import ip_nguon
import loc_bot
import san_ve_theo_doi
import tim_ve
import ve_re
from app import (
    admin_required, app, get_db, is_admin, is_terminal_client, take_slot, terminal_pen, terminal_text, today_vn, visitor_ip,
)


@app.get("/ve-re")
def ve_re_page():
    """Vé máy bay rẻ (ve_re.py): giá chung từ Travelpayouts mà san_ve.py đã giữ sẵn, trang không chờ mạng.
    Chưa bật thì vẫn mở được, hiện "đang được chuẩn bị", và không cho máy tìm kiếm lưu."""
    view = ve_re.page(request.args, today_vn(), datetime.now(timezone.utc))
    if not view["ready"]:
        g.noindex = True
    if is_terminal_client():
        return terminal_text(ve_re.text(terminal_pen(), view))
    return render_template("ve_re.html", view=view)


# --- Quản trị: săn vé máy bay (riêng tư: chỉ ở đây và bot Telegram, không trang công khai nào đọc) ---


def flight_form_context():
    return {"airports": san_ve_theo_doi.vn_airports(), "transfer_choices": san_ve_theo_doi.TRANSFER_CHOICES,
            "today": today_vn().isoformat(), "note_max": san_ve_theo_doi.NOTE_MAX}


def render_flight_list(values=None, error=None, status=200):
    db = get_db()
    module = san_ve_theo_doi.engine()
    today = today_vn()
    watches = [san_ve_theo_doi.watch_view(db, row, today, module) for row in san_ve_theo_doi.all_watches(db)]
    for item in watches:
        # Link "Tìm trên Google": chặng và ngày đi của vé rẻ nhất (chiều đi), để xem giá trọn gói và nơi bán.
        try:
            day = date.fromisoformat(item["best"]["depart_iso"]) if item["best"] else None
        except ValueError:
            day = None
        item["google_href"] = (tim_ve.search_href(tim_ve.airport(item["row"]["origin"]), tim_ve.airport(item["row"]["destination"]), day)
                               if day and day >= today else "")  # Điền sẵn ô tìm ở /ve-re/tim, bấm Tìm mới tốn lượt.
    return render_template(
        "admin_san_ve.html", watches=watches, values=values or san_ve_theo_doi.form_values(), error=error,
        engine_on=san_ve_theo_doi.enabled(module), watches_max=san_ve_theo_doi.WATCHES_MAX,
        running=sum(1 for item in watches if item["status"] == "chay"), **flight_form_context(),
    ), status


def render_flight_detail(watch_id, values=None, error=None, status=200):
    db = get_db()
    row = san_ve_theo_doi.get(db, watch_id)
    if row is None:
        abort(404)
    module = san_ve_theo_doi.engine()
    return render_template(
        "admin_san_ve_chi_tiet.html", item=san_ve_theo_doi.watch_view(db, row, today_vn(), module),
        chart=san_ve_theo_doi.chart(db, row, datetime.now(timezone.utc)),
        values=values or san_ve_theo_doi.form_values(row), error=error, engine_on=san_ve_theo_doi.enabled(module),
        **flight_form_context(),
    ), status


@app.get("/admin/san-ve")
@admin_required
def admin_san_ve():
    return render_flight_list()


@app.post("/admin/san-ve")
@admin_required
def admin_add_san_ve():
    watch, error, values = san_ve_theo_doi.from_form(request.form, today_vn())
    db = get_db()
    active = db.execute("SELECT COUNT(*) FROM ve_theo_doi WHERE active = 1").fetchone()[0]
    if not error and active >= san_ve_theo_doi.WATCHES_MAX:
        error = f"Đang săn {san_ve_theo_doi.WATCHES_MAX} chặng, nhiều nhất rồi. Tạm dừng hay xoá bớt trước."
    if error:
        return render_flight_list(values, error + " Chưa lưu gì cả.", 400)
    watch_id = san_ve_theo_doi.create(db, watch, datetime.now(timezone.utc))
    flash(f"Đã thêm theo dõi số {watch_id}: {san_ve_theo_doi.route_text(watch)}. Trang kiểm giá trong vài phút tới.", "ok")
    return redirect(url_for("admin_san_ve"))


@app.get("/admin/san-ve/<int:watch_id>")
@admin_required
def admin_san_ve_detail(watch_id):
    return render_flight_detail(watch_id)


@app.post("/admin/san-ve/<int:watch_id>")
@admin_required
def admin_save_san_ve(watch_id):
    db = get_db()
    row = san_ve_theo_doi.get(db, watch_id)
    if row is None:
        flash("Không còn theo dõi đó.", "error")
        return redirect(url_for("admin_san_ve"))
    watch, error, values = san_ve_theo_doi.from_form(request.form, today_vn())
    if error:
        return render_flight_detail(watch_id, values, error + " Chưa lưu gì cả.", 400)
    san_ve_theo_doi.update(db, watch_id, watch)
    note = "" if row["active"] else " Theo dõi đang tạm dừng: bấm Chạy lại để trang kiểm giá."
    flash(f"Đã lưu theo dõi số {watch_id}.{note}", "ok")
    return redirect(url_for("admin_san_ve_detail", watch_id=watch_id))


@app.post("/admin/san-ve/<int:watch_id>/trang-thai")
@admin_required
def admin_toggle_san_ve(watch_id):
    """Tạm dừng (active=0) hay chạy lại (active=1). Quay về trang chi tiết nếu bấm từ đó."""
    db = get_db()
    row = san_ve_theo_doi.get(db, watch_id)
    back = (redirect(url_for("admin_san_ve_detail", watch_id=watch_id)) if row and request.form.get("back") == "chi-tiet"
            else redirect(url_for("admin_san_ve")))
    if row is None:
        flash("Không còn theo dõi đó.", "error")
        return back
    if request.form.get("active") == "1":
        if row["date_to"] < today_vn().isoformat():
            flash(f"Theo dõi số {watch_id} đã qua hết ngày đi. Sửa ngày trước rồi chạy lại.", "error")
            return back
        san_ve_theo_doi.set_active(db, watch_id, True)
        flash(f"Đã chạy lại theo dõi số {watch_id}. Trang kiểm giá trong vài phút tới.", "ok")
    else:
        san_ve_theo_doi.set_active(db, watch_id, False)
        flash(f"Đã tạm dừng theo dõi số {watch_id}.", "ok")
    return back


@app.post("/admin/san-ve/<int:watch_id>/xoa")
@admin_required
def admin_delete_san_ve(watch_id):
    removed = san_ve_theo_doi.delete(get_db(), watch_id)
    flash(f"Đã xoá theo dõi số {watch_id} và lịch sử giá của nó." if removed else "Không còn theo dõi đó.",
          "ok" if removed else "error")
    return redirect(url_for("admin_san_ve"))


# --- Tìm chuyến bay, nơi bán, gợi ý chặng (/ve-re/tim, tim_ve.py, Google Flights qua SerpApi) ---
# Gói SerpApi miễn phí có 250 lượt một tháng, nên lượt tìm trực tiếp được chia: mỗi ngày google_ve.PUBLIC_DAILY lượt
# cho mọi khách, mỗi khách TIM_VE_LIMITS, máy (loc_bot) không được tìm trực tiếp. Kết quả giữ chung cho mọi khách.
# Mở trang (GET) không bao giờ tốn lượt: chỉ bấm nút (POST, có mã CSRF) mới tìm. Hết lượt thì hiện giá lưu sẵn.

TIM_VE_LIMITS = ((3, 600), (4, 86400))


def flight_route(origin, dest, day):
    return {"origin": origin, "dest": dest, "day_iso": day.isoformat(),
            "title": f"{san_ve_theo_doi.city(origin)} → {san_ve_theo_doi.city(dest)}", "day": tim_ve.day_text(day),
            "back_href": "?" + urlencode({"tu": dest, "den": origin}), "google": google_ve.link(origin, dest, day)}


def price_history_chart(found, route, number):
    """Biểu đồ lịch sử giá Google cho chuyến đang xem (bieu_do.py), ít hơn 2 điểm thì None."""
    history = found["history"] if found else []
    if len(history) < 2:
        return None
    import bieu_do

    figure = {"kind": "duong", "title": f"Giá rẻ nhất {route['title']}, {route['day']}, qua từng ngày",
              "unit": "nghìn đồng", "source": "Google Flights, giá đã gồm thuế và phí", "x_name": "Ngày xem",
              "series": ["Giá rẻ nhất"], "rows": [(f"{day:%d/%m}", [round(price / 1000)]) for day, price in history],
              "places": [0]}
    return bieu_do.figure(figure, number)


def live_flight_turn():
    """(được tìm trực tiếp không, lý do nếu không). Chủ trang luôn được (trong số lượt của tháng)."""
    if is_admin():
        return True, ""
    if not google_ve.enabled():
        return False, "tat"
    agent = request.headers.get("User-Agent", "") or ""
    if loc_bot.reason(agent, request.headers, ip_nguon.lookup(str(visitor_ip())), request.path):
        return False, "may"
    if google_ve.public_left() <= 0:
        return False, "het"
    if not take_slot("tim-ve", TIM_VE_LIMITS):
        return False, "nhieu"
    return True, ""


def flight_page(template, **context):
    today = today_vn()
    san_ve, san_bay = ve_re.engine()
    asked = str(request.values.get("goi-y", "")).upper()
    route = context.get("route")
    start = asked if asked in ve_re.CITY_NAMES else (
        route["origin"] if route and route["origin"] in ve_re.CITY_NAMES else ve_re.DEFAULT_CITY)
    base = {"quota_left": google_ve.public_left(), "daily": google_ve.PUBLIC_DAILY, "on": google_ve.enabled(),
            "today": today.isoformat(), "last_day": (today + timedelta(days=tim_ve.AHEAD_DAYS)).isoformat(),
            "airports": san_ve_theo_doi.vn_airports(), "start": start,
            "cities": [{"code": code, "name": name, "current": code == start} for code, name in ve_re.CITIES]}
    if template == "tim_chuyen.html":
        places = tim_ve.cheap_places(start, today, san_ve if ve_re.available() else None, san_ve_theo_doi.city,
                                     ve_re.viet_nam(san_bay) if san_bay else frozenset())
        base.update(deals=tim_ve.deals(start, today, city=san_ve_theo_doi.city), places=places,
                    tet=ve_re.tet(google_ve, start, today, san_bay))
    return render_template(template, **{**base, **context})


def flight_inputs(source):
    values = {key: str(source.get(key, ""))[:60] for key in ("tu", "den", "ngay")}
    return values, tim_ve.check(values["tu"], values["den"], values["ngay"], today_vn(), san_ve_theo_doi.resolve)


def flight_fallback(origin, dest, day):
    san_ve, san_bay = ve_re.engine()
    return tim_ve.fallback(origin, dest, day, today_vn(), datetime.now(timezone.utc),
                           san_ve if ve_re.available() else None, san_bay)


@app.get("/ve-re/tim")
def tim_ve_page():
    """Ô tìm chuyến (điền sẵn từ ?tu=&den=&ngay= nếu có) và gợi ý. Không bao giờ tìm, nên không tốn lượt."""
    values, _ = flight_inputs(request.args)
    return flight_page("tim_chuyen.html", values=values)


@app.post("/ve-re/tim")
def tim_ve_search():
    values, (origin, dest, day, error) = flight_inputs(request.form)
    if error:
        return flight_page("tim_chuyen.html", values=values, error=error), 400
    route = flight_route(origin, dest, day)
    result, cached, why = tim_ve.peek(tim_ve.search_key(origin, dest, day), tim_ve.SEARCH_SECONDS), True, ""
    if result is None:
        allowed, why = live_flight_turn()
        cached = False
        if allowed:
            result, cached = tim_ve.search(origin, dest, day, public=not is_admin())
            if result.get("out"):
                why, result = "het", None
            elif result.get("error"):
                why, result = "loi", None
    chart = None
    if result:
        chart = price_history_chart(result["insights"], route, "tv1")
        route["at"] = datetime.fromtimestamp(result["at"], ve_re.TIMEZONE).strftime("%H:%M")
    return flight_page("tim_chuyen.html", values=values, route=route, result=result, cached=cached, chart=chart,
                       why=why, spare=None if result else flight_fallback(origin, dest, day))


@app.post("/ve-re/noi-ban")
def tim_ve_sellers():
    values, (origin, dest, day, error) = flight_inputs(request.form)
    token = str(request.form.get("chuyen", ""))
    if not error and not tim_ve.TOKEN.fullmatch(token):
        error = "Thiếu chuyến bay để xem nơi bán. Quay lại trang tìm và bấm Xem nơi bán ở một chuyến."
    if error:
        return flight_page("noi_ban.html", values=values, error=error), 400
    route = flight_route(origin, dest, day)
    result, cached, why = tim_ve.peek(tim_ve.options_key(token), tim_ve.OPTIONS_SECONDS), True, ""
    if result is None:
        allowed, why = live_flight_turn()
        cached = False
        if allowed:
            result, cached = tim_ve.options(origin, dest, day, token, public=not is_admin())
            if result.get("out"):
                why, result = "het", None
            elif result.get("error"):
                why, result = "loi", None
    return flight_page("noi_ban.html", values=values, route=route, result=result, cached=cached, why=why)


@app.get("/admin/san-ve/tim")
@admin_required
def admin_tim_ve():
    """Trang tìm chuyến đã ra trang công khai (/ve-re/tim)."""
    values, _ = flight_inputs(request.args)
    return redirect(url_for("tim_ve_page", **{key: value for key, value in values.items() if value}))
