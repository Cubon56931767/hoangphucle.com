"""Bản đồ: khách ghé thăm và nơi mình đã đến (trang công khai và trang quản trị)."""
from datetime import date, datetime, timezone

from flask import abort, flash, g, redirect, render_template, request, url_for

import ban_do
import khach_ghe_tham
import noi_da_di
import ve_re
from app import (
    admin_required, app, clean_line, clean_text, get_db, has_places, is_terminal_client, terminal_pen, terminal_text, today_vn,
    transaction, utc_now,
)


def map_views(dots, highlight=()):
    """Hai khung bản đồ (thế giới, Việt Nam) vẽ sẵn bằng SVG ở máy chủ, không cần JavaScript."""
    return [ban_do.map_view(name, dots, highlight) for name in ban_do.VIEWS]


@app.get("/khach-ghe-tham")
def visitor_map():
    """Khách 24 giờ và 7 ngày qua theo thành phố (khach_ghe_tham.py). Không có IP, số nhỏ chỉ ghi theo nhóm."""
    view = khach_ghe_tham.snapshot(get_db(), datetime.now(timezone.utc))
    if is_terminal_client():
        return terminal_text(khach_ghe_tham.text(terminal_pen(), view, places=has_places()))
    return render_template("khach_ghe_tham.html", view=view, maps=map_views(view["dots"]), places_shown=has_places(),
                           chu_quyen=noi_da_di.CHU_QUYEN)


def ve_re_link(row):
    """Link nhỏ tới /ve-re cho thành phố Việt Nam có sân bay mà san_bay.py biết. Ba nơi đi của trang thì xem vé từ đó."""
    if row["country"] != "VN":
        return None
    _, san_bay = ve_re.engine()
    try:
        code = san_bay.ma_san_bay(row["city"]) if san_bay else None
        known = code and san_bay.biet(code) and code in ve_re.viet_nam(san_bay)
    except Exception:
        return None
    if not known:
        return None
    if code in ve_re.CITY_NAMES:
        return {"href": url_for("ve_re_page", tu=code), "text": "Vé rẻ từ đây"}
    return {"href": url_for("ve_re_page", den=code), "text": "Vé rẻ tới đây"}


@app.get("/noi-da-di")
def places_page():
    """Nơi mình đã đến (noi_da_di.py): chỉ năm, không gì trong 30 ngày gần nhất, toạ độ là trung tâm thành phố."""
    rows = noi_da_di.public_rows(get_db(), today_vn())
    view = noi_da_di.page_view(rows, ve_re_link if ve_re.available() else None)
    if not rows:
        g.noindex = True
    if is_terminal_client():
        return terminal_text(noi_da_di.text(terminal_pen(), view))
    return render_template("noi_da_di.html", view=view, maps=map_views(view["dots"], view["highlight"]),
                           chu_quyen=noi_da_di.CHU_QUYEN)


# --- Nơi mình đã đến: trang quản trị (noi_da_di.py) ---


@app.get("/admin/noi-da-di")
@admin_required
def admin_places():
    db = get_db()
    today = today_vn()
    query = clean_line(request.args.get("tim", ""))[:80]
    found = ban_do.search(query) if query else []
    places = []
    for row in db.execute("SELECT * FROM noi_da_di").fetchall():
        shown = noi_da_di.public_years(row, today)
        waiting = [year for year in noi_da_di.nam_list(row["years"]) if year not in shown]
        places.append({**dict(row), "label": ban_do.place_label(row["city"], row["region"]),
                       "country_name": ban_do.country_name(row["country"]), "waiting": noi_da_di.nam_text(waiting),
                       "show_from": date.fromisoformat(row["show_from"]) if waiting and row["show_from"] else None})
    places.sort(key=lambda place: (place["country"] != "VN", ban_do.fold(place["country_name"]),
                                   ban_do.fold(place["label"])))
    return render_template("admin_noi_da_di.html", query=query, found=found, places=places, today=today,
                           delay_days=noi_da_di.DELAY_DAYS, note_max=noi_da_di.NOTE_MAX)


def place_form(today):
    """(năm, ghi chú, lỗi) từ form thêm hay sửa một nơi."""
    years, error = noi_da_di.check_years(request.form.get("nam", ""), today)
    note, note_error = noi_da_di.check_note(clean_text(request.form.get("ghi_chu", "")))
    return years, note, error or note_error


@app.post("/admin/noi-da-di/them")
@admin_required
def admin_place_add():
    today = today_vn()
    city = ban_do.city_by_id(request.form.get("ma", "").strip()[:20])
    if city is None:
        flash("Chọn một thành phố trong kết quả tìm trước đã.", "error")
        return redirect(url_for("admin_places"))
    years, note, error = place_form(today)
    if error:
        flash(error, "error")
        return redirect(url_for("admin_places", tim=city.name))
    with transaction() as db:
        what, _ = noi_da_di.ghi_noi(db, noi_da_di.city_item(city, years), today, "tay",
                                    delay=not request.form.get("da_lau"), note=note)
    label = ban_do.place_label(city.name, city.region)
    flash(f"Đã thêm {label}." if what == "them" else f"{label} đã có, đã gộp thêm năm.", "ok")
    return redirect(url_for("admin_places"))


@app.post("/admin/noi-da-di/<int:place_id>/sua")
@admin_required
def admin_place_edit(place_id):
    today = today_vn()
    years, note, error = place_form(today)
    if error:
        flash(error, "error")
        return redirect(url_for("admin_places", _anchor=f"noi-{place_id}"))
    with transaction() as db:
        row = db.execute("SELECT * FROM noi_da_di WHERE id = ?", (place_id,)).fetchone()
        if row is None:
            abort(404)
        if request.form.get("da_lau"):
            pending, show_from = "", ""
        else:
            pending, show_from = noi_da_di.cho_hien(row["years"], years, row["pending_years"], row["show_from"],
                                                    today, True)
        db.execute("UPDATE noi_da_di SET years = ?, note = ?, visible = ?, pending_years = ?, show_from = ?, "
                   "updated_at = ? WHERE id = ?",
                   (noi_da_di.nam_text(years), note, 1 if request.form.get("hien") else 0, pending, show_from,
                    utc_now(), place_id))
    flash(f"Đã lưu {ban_do.place_label(row['city'], row['region'])}.", "ok")
    return redirect(url_for("admin_places", _anchor=f"noi-{place_id}"))


@app.post("/admin/noi-da-di/<int:place_id>/an")
@admin_required
def admin_place_toggle(place_id):
    get_db().execute("UPDATE noi_da_di SET visible = 1 - visible, updated_at = ? WHERE id = ?", (utc_now(), place_id))
    return redirect(url_for("admin_places", _anchor=f"noi-{place_id}"))


@app.post("/admin/noi-da-di/<int:place_id>/xoa")
@admin_required
def admin_place_delete(place_id):
    removed = get_db().execute("DELETE FROM noi_da_di WHERE id = ?", (place_id,)).rowcount
    flash("Đã xoá nơi này." if removed else "Không tìm thấy nơi này.", "ok" if removed else "error")
    return redirect(url_for("admin_places"))
