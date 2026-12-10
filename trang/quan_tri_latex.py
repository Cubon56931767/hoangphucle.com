"""Quản trị: LaTeX Editor. Xem tài khoản, đổi mức, khoá, đặt lại mật khẩu, thu hồi mã nhãn, xem bộ dịch đang dùng."""
import secrets
import time

from flask import abort, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

import latex_dich
import latex_du_phong
import latex_du_lieu as du_lieu
from app import admin_required, app, get_db, transaction
from trang.latex import muc_cua, phat_ma


@app.get("/admin/latex")
@admin_required
def admin_latex():
    db = get_db()
    nguoi = db.execute(
        "SELECT n.*, (SELECT COUNT(*) FROM latex_du_an d WHERE d.chu = n.id) AS so_du_an, "
        "(SELECT COALESCE(SUM(t.kich_thuoc), 0) FROM latex_tep t JOIN latex_du_an d ON d.id = t.du_an WHERE d.chu = n.id) "
        "AS dung, (SELECT COUNT(*) FROM latex_dich x WHERE x.nguoi = n.id AND x.luc > ?) AS dich_tuan, "
        "m.nhan AS nhan, m.ten AS ten_nhan, m.thu_hoi AS thu_hoi "
        "FROM latex_nguoi n LEFT JOIN ma_nhan m ON m.ma_bam = n.ma_nhan ORDER BY n.lan_cuoi DESC",
        (time.time() - 7 * 86400,)).fetchall()
    ma = db.execute("SELECT * FROM ma_nhan ORDER BY tao DESC LIMIT 100").fetchall()
    trinh, duong = latex_dich.trinh_dang_co()
    dich = db.execute("SELECT COUNT(*) AS so, COALESCE(AVG(giay), 0) AS tb, COALESCE(MAX(giay), 0) AS lau, "
                      "COALESCE(SUM(ok), 0) AS ok FROM latex_dich WHERE luc > ?", (time.time() - 86400,)).fetchone()
    return render_template("admin_latex.html", nguoi=[dict(r, muc_that=muc_cua(r)) for r in nguoi], ma=ma,
                           cac_muc=du_lieu.MUC, muc_phat=du_lieu.MUC_PHAT_TAY, muc_cua_ma=du_lieu.muc_cua_ma, trinh=trinh, duong=duong, dich=dich, now=time.time())


@app.post("/admin/latex/nguoi/<int:nguoi_id>")
@admin_required
def admin_latex_nguoi(nguoi_id):
    viec = request.form.get("viec", "")
    with transaction() as db:
        row = db.execute("SELECT * FROM latex_nguoi WHERE id = ?", (nguoi_id,)).fetchone()
        if not row or row["muc"] == "chu":
            abort(404)
        if viec == "muc":
            muc = request.form.get("muc", "")
            if muc not in du_lieu.MUC or muc == "chu":
                abort(400)
            db.execute("UPDATE latex_nguoi SET muc = ? WHERE id = ?", (muc, nguoi_id))
            flash(f"Đã đặt {row['ten_dang_nhap']} ở mức {du_lieu.MUC[muc]['ten']}.")
        elif viec == "khoa":
            db.execute("UPDATE latex_nguoi SET khoa = 1 - khoa WHERE id = ?", (nguoi_id,))
            db.execute("DELETE FROM latex_phien WHERE nguoi = ?", (nguoi_id,))
            flash(f"Đã {'mở khoá' if row['khoa'] else 'khoá'} {row['ten_dang_nhap']}.")
        elif viec == "mat-khau":
            moi = secrets.token_urlsafe(9)
            db.execute("UPDATE latex_nguoi SET mat_khau = ?, mat_khau_du_phong = ? WHERE id = ?",
                       (generate_password_hash(moi), latex_du_phong.tao_xac_minh(moi), nguoi_id))
            db.execute("DELETE FROM latex_phien WHERE nguoi = ?", (nguoi_id,))
            flash(f"Mật khẩu mới của {row['ten_dang_nhap']}: {moi} (gửi riêng cho người đó, họ nên đổi lại ngay).")
        else:
            abort(400)
    return redirect(url_for("admin_latex"))


@app.post("/admin/latex/ma/<ma_bam>/thu-hoi")
@admin_required
def admin_latex_thu_hoi(ma_bam):
    with transaction() as db:
        db.execute("UPDATE ma_nhan SET thu_hoi = 1 WHERE ma_bam = ?", (ma_bam[:64],))
    flash("Đã thu hồi mã. Người đã dùng mã này trở về mức của tài khoản.")
    return redirect(url_for("admin_latex"))


@app.post("/admin/latex/ma/tao")
@admin_required
def admin_latex_tao_ma():
    """Chủ trang tự phát mã: chọn mức (kể cả Không giới hạn), số ngày còn hạn, ghi chú cho ai."""
    muc = request.form.get("muc", "")
    if muc not in du_lieu.MUC_PHAT_TAY:
        abort(400)
    ngay = max(1, min(365, request.form.get("ngay", type=int) or 7))
    ten = " ".join((request.form.get("ten") or "").split())[:60]
    ma = phat_ma("muc:" + muc, ten, "admin", "", ngay)
    flash(f"Mã mức {du_lieu.MUC[muc]['ten']}: {ma} (dùng một lần, hạn {ngay} ngày). Chép ngay, trang không hiện lại mã này.")
    return redirect(url_for("admin_latex"))
