"""Nhận bài phân tích qua email (nhan_bai.py): ô đăng ký, xác nhận, huỷ một chạm, và trang quản trị /admin/nhan-bai.

Mọi thứ tắt khi .env chưa có khoá Resend (nhan_bai.enabled()): ô đăng ký không hiện, /nhan-bai báo chưa mở.
Link xác nhận và link huỷ trong thư mở một trang có nút bấm (POST), để máy quét link của hộp thư không tự xác nhận hay
tự huỷ thay khách. Riêng nút "Huỷ đăng ký" của Gmail, Apple Mail gửi POST thẳng (RFC 8058) nên không cần mã CSRF.
"""
import logging
import threading

from flask import abort, flash, redirect, render_template, request, url_for

import nhan_bai
from app import SITE_URL, admin_required, app, get_db, send_owner, take_slot, transaction

log = logging.getLogger("site.nhan_bai")
LIMITS = ((3, 3600), (10, 86400))


def _send_confirm(email, token):
    subject, body, text = nhan_bai.confirm_mail(SITE_URL, token)
    try:
        nhan_bai.send(email, subject, body, text)
    except nhan_bai.SendError as error:
        log.warning("Không gửi được thư xác nhận: %s", error)


@app.get("/nhan-bai")
def nhan_bai_page():
    return render_template("nhan_bai.html", state="mo" if nhan_bai.enabled() else "tat")


@app.post("/nhan-bai")
def nhan_bai_dang_ky():
    if not nhan_bai.enabled():
        return render_template("nhan_bai.html", state="tat"), 503
    if request.form.get("web"):  # Ô bẫy máy: người thật không thấy ô này.
        return render_template("nhan_bai.html", state="kiem-tra")
    email = nhan_bai.clean_email(request.form.get("email"))
    if email is None:
        return render_template("nhan_bai.html", state="mo", error="Email này chưa đúng dạng, bạn xem lại giúp mình.",
                               typed=(request.form.get("email") or "")[:nhan_bai.EMAIL_MAX]), 400
    if not take_slot("nhan-bai", LIMITS):
        return render_template("nhan_bai.html", state="mo", error="Bạn gửi hơi nhiều lần. Thử lại sau một giờ nhé."), 429
    with transaction() as db:
        token = nhan_bai.subscribe(db, email)
    if token:
        threading.Thread(target=_send_confirm, args=(email, token), daemon=True).start()
    # Trả lời giống nhau dù email đã có hay chưa, để không ai dò được.
    return render_template("nhan_bai.html", state="kiem-tra")


@app.route("/nhan-bai/xac-nhan/<token>", methods=["GET", "POST"])
def nhan_bai_xac_nhan(token):
    db = get_db()
    row = nhan_bai.find(db, token)
    if row is None or row["trang_thai"] == "huy":
        abort(404)
    if request.method == "GET":
        return render_template("nhan_bai.html", state="xac-nhan" if row["trang_thai"] == "cho" else "da-nhan", token=token)
    with transaction() as db:
        was_new = nhan_bai.find(db, token)["trang_thai"] == "cho"
        nhan_bai.confirm(db, token)
        total = nhan_bai.counts(db)["co"]
    if was_new:
        send_owner(f"Có thêm một người nhận bài qua email. Tổng: {total} người.")
    return render_template("nhan_bai.html", state="da-nhan", token=token)


@app.route("/nhan-bai/huy/<token>", methods=["GET", "POST"])
def nhan_bai_huy(token):
    if not nhan_bai.valid_token(token):
        abort(404)
    if request.method == "GET":
        row = nhan_bai.find(get_db(), token)
        if row is None:
            abort(404)
        return render_template("nhan_bai.html", state="huy" if row["trang_thai"] != "huy" else "da-huy", token=token)
    with transaction() as db:
        found = nhan_bai.unsubscribe(db, token)
    if not found:
        abort(404)
    if request.form.get("List-Unsubscribe") == "One-Click":
        return "", 200
    return render_template("nhan_bai.html", state="da-huy")


# --- Quản trị ---


@app.get("/admin/nhan-bai")
@admin_required
def admin_nhan_bai():
    db = get_db()
    rows = db.execute("SELECT id, email, trang_thai, tao_luc, xac_nhan_luc, gui_tuan FROM nhan_bai "
                      "WHERE trang_thai != 'huy' ORDER BY trang_thai, id DESC").fetchall()
    return render_template("admin_nhan_bai.html", rows=rows, counts=nhan_bai.counts(db), on=nhan_bai.enabled(),
                           last_week=db.execute("SELECT value FROM settings WHERE key = ?", (nhan_bai.LAST_WEEK,)).fetchone())


@app.post("/admin/nhan-bai/<int:row_id>/xoa")
@admin_required
def admin_nhan_bai_xoa(row_id):
    with transaction() as db:
        db.execute("DELETE FROM nhan_bai WHERE id = ?", (row_id,))
    flash("Đã xoá email này khỏi danh sách.", "ok")
    return redirect(url_for("admin_nhan_bai"))


@app.post("/admin/nhan-bai/thu")
@admin_required
def admin_nhan_bai_thu():
    """Gửi thử thư tuần (các bài của tuần gần nhất) tới một email bạn gõ. Không đánh dấu ai đã nhận."""
    import phan_tich
    from gio import TIMEZONE
    from datetime import datetime
    email = nhan_bai.clean_email(request.form.get("email"))
    if not nhan_bai.enabled() or email is None:
        flash("Chưa bật gửi thư, hoặc email chưa đúng dạng.", "error")
        return redirect(url_for("admin_nhan_bai"))
    sunday = nhan_bai.this_sunday(datetime.now(TIMEZONE).timestamp())
    posts = nhan_bai.week_posts(phan_tich.listed(), sunday) or phan_tich.listed()[:3]
    if not posts:
        flash("Chưa có bài nào để gửi thử.", "error")
        return redirect(url_for("admin_nhan_bai"))
    subject, body, text, headers = nhan_bai.week_mail(SITE_URL, "thu-chua-co-ma-that-0000", posts, sunday)
    try:
        nhan_bai.send(email, "[Thử] " + subject, body, text, headers)
        flash("Đã gửi thư thử. Link huỷ trong thư thử không dùng được.", "ok")
    except nhan_bai.SendError as error:
        flash(f"Không gửi được: {error}", "error")
    return redirect(url_for("admin_nhan_bai"))


@app.template_global()
def nhan_bai_mo():
    """Ô "Nhận bài qua email" ở cuối bài phân tích và trang /phan-tich chỉ hiện khi đã bật gửi thư."""
    return nhan_bai.enabled()
