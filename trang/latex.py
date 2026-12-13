"""LaTeX Editor (/latex): soạn LaTeX chung với bạn bè, xem PDF ngay bên cạnh, giống các trình soạn LaTeX trên mạng.

Ai cũng tự tạo tài khoản được (tên đăng nhập và mật khẩu, không cần email). Tài khoản mới ở mức Cơ bản (giới hạn ở
latex_du_lieu.MUC). Người Phúc đã gắn nhãn trong danh bạ trợ lý (than, tin-cay, gia-dinh) nhắn lễ tân xin "mã nhãn",
nhập ở trang Tài khoản để lên mức Bạn bè hay Thân thiết. Lễ tân xin mã qua đường nội bộ /noi-bo/ma-nhan.

Phần chính:
- Trang /latex: giới thiệu, đăng nhập, đăng ký; khi đã vào là danh sách dự án (tạo từ mẫu, nhập file zip, thùng rác).
- Trang soạn /latex/du-an/<id>: cây file, trình soạn có tô màu, gợi ý lệnh, nhiều người cùng gõ, khung PDF, nhật ký
  lỗi bấm vào là nhảy tới dòng, bình luận, trò chuyện, lịch sử từng file. Mã JS ở frontend/src/latex/.
- Các đường /latex/api/<id>/...: trình soạn gọi để lấy, gửi bước sửa, dịch, đọc PDF. Trả về JSON.
- Dịch: latex_dich.py (vùng cách ly, giới hạn thời gian). Mỗi lúc chỉ dịch TEX_SONG_SONG (mặc định 1) tài liệu.

File chữ nằm trong bảng latex_tep. Ảnh, PDF, phông chữ nằm ở data/latex/tep/<id>. Thư mục dịch của mỗi dự án ở
data/latex/dich/<id>/ (giữ file .aux để lần dịch sau nhanh hơn), PDF gần nhất ở data/latex/ra/<id>.pdf.
"""
import difflib
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import zipfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import abort, flash, g, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import latex_dich
import latex_du_phong
import latex_du_lieu as du_lieu
import nguon_ngoai
import thong_bao
from app import (COOKIE_SECURE, CSP, DB_PATH, LATEX_DIR, SECRET_KEY, SITE_URL, app, clean_text, game_json, get_db, is_admin, take_slot,
                 transaction, utc_now)
from trang.hoi_tro_ly import noi_bo_hop_le

TEN = "LaTeX Editor"
COOKIE = "latex_phien"
PHIEN_NGAY = 30
TEN_DANG_NHAP = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,29}$")
DANG_KY_NGAY_TOI_DA = 60
MA_NHAN_NGAY = 7
# Dịch liên tục được gấp mấy lần số lần dịch mỗi giờ của mức (xem latex_api_dich).
DICH_LIEN_TUC = 6
BUOC_GIU = 600
BUOC_MOT_LAN = 300
LICH_SU_PHUT = 5
LICH_SU_GIU = 300
TIN_TOI_DA = 2000
MAU_NGUOI = ("#e4572e", "#17bebb", "#7c5cff", "#ffc914", "#2e86ab", "#76b041", "#d7263d", "#f29e4c", "#3bceac",
             "#ee6c4d")
# Trang soạn dùng pdf.js: vẽ PDF lên canvas, giải mã ảnh bằng wasm. Ngoài ra vẫn khoá như mọi trang khác.
CSP_SOAN = (CSP.replace("img-src 'self'", "img-src 'self' blob: data:")
            .replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval'")
            .replace("font-src 'self'", "font-src 'self' data: blob:"))
CSP_TEP = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"

THU_MUC_TEP = LATEX_DIR / "tep"
THU_MUC_DICH = LATEX_DIR / "dich"
THU_MUC_RA = LATEX_DIR / "ra"


# --- Tài khoản ---


def _bam(ma):
    return hashlib.sha256(ma.encode()).hexdigest()


def _bay_gio():
    return time.time()


def nguoi_hien_tai():
    """Dòng latex_nguoi của người đang dùng, hay None. Phúc đã đăng nhập quản trị thì dùng tài khoản chủ trang."""
    if "latex_nguoi" in g:
        return g.latex_nguoi
    nguoi = None
    db = get_db()
    ma = request.cookies.get(COOKIE, "")
    if ma and len(ma) < 100:
        row = db.execute(
            "SELECT n.* FROM latex_phien p JOIN latex_nguoi n ON n.id = p.nguoi WHERE p.ma_bam = ? AND p.het_han > ?",
            (_bam(ma), _bay_gio())).fetchone()
        if row and not row["khoa"]:
            nguoi = row
    if nguoi is None and is_admin():
        nguoi = tai_khoan_chu(db)
    if nguoi is not None and nguoi["lan_cuoi"][:13] != utc_now()[:13]:
        db.execute("UPDATE latex_nguoi SET lan_cuoi = ? WHERE id = ?", (utc_now(), nguoi["id"]))
    g.latex_nguoi = nguoi
    return nguoi


def phien_chinh_hien_tai():
    """Mã băm phiên latex_phien của người đang dùng ('' nếu đang dùng tài khoản chủ trang qua phiên quản trị). Bảng tin
    thế giới gắn phiên của nó vào mã này để đăng xuất một bên là đăng xuất bên kia."""
    ma = request.cookies.get(COOKIE, "")
    if not ma or len(ma) >= 100:
        return ""
    row = get_db().execute("SELECT 1 FROM latex_phien WHERE ma_bam = ? AND het_han > ?", (_bam(ma), _bay_gio())).fetchone()
    return _bam(ma) if row else ""


def tai_khoan_chu(db):
    row = db.execute("SELECT * FROM latex_nguoi WHERE muc = 'chu' ORDER BY id LIMIT 1").fetchone()
    if row:
        return row
    ten = "phuc"
    if db.execute("SELECT 1 FROM latex_nguoi WHERE ten_dang_nhap = ?", (ten,)).fetchone():
        ten = "phuc-" + secrets.token_hex(2)
    db.execute("INSERT INTO latex_nguoi (ten_dang_nhap, ten_hien, mat_khau, muc, tao) VALUES (?, ?, ?, 'chu', ?)",
               (ten, "Hoàng Phúc", "!", utc_now()))
    return db.execute("SELECT * FROM latex_nguoi WHERE muc = 'chu' ORDER BY id LIMIT 1").fetchone()


def muc_cua(nguoi):
    """Mức giới hạn thật: mức ghi trong tài khoản, nâng lên theo mã nhãn còn hiệu lực."""
    muc = nguoi["muc"] if nguoi["muc"] in du_lieu.MUC else "co-ban"
    if nguoi["ma_nhan"]:
        row = get_db().execute("SELECT nhan, thu_hoi FROM ma_nhan WHERE ma_bam = ?", (nguoi["ma_nhan"],)).fetchone()
        if row and not row["thu_hoi"]:
            theo_nhan = du_lieu.muc_cua_ma(row["nhan"])
            if du_lieu.muc_cao_hon(theo_nhan, muc):
                muc = theo_nhan
    return muc


def gioi_han(nguoi):
    return du_lieu.MUC[muc_cua(nguoi)]


# Đường quay về sau khi đăng nhập (trang /dang-nhap chung, trang/tai_khoan.py): chỉ đường trong hoangphucle.com, bắt đầu
# bằng một dấu "/", không có "//" hay "\\" ở đầu (trình duyệt hiểu là trang khác), không ký tự lạ. Bảng tin thế giới đi
# qua /the-gioi/cap-ve?st=... nên cũng hợp lệ ở đây.
SAU_AN_TOAN = re.compile(r"/(?![/\\])[A-Za-z0-9/_.~%?=&#+,;:@!-]{0,300}")
# Không quay về các đường chỉ để gửi form hay thoát ra.
SAU_KHONG = ("/latex/dang-nhap", "/latex/dang-ky", "/latex/dang-xuat", "/dang-xuat", "/latex/kiem-phien")


def sau_an_toan(sau):
    """Trả lại sau nếu là đường trong trang đi tới được, không thì None."""
    sau = (sau or "").strip()
    if not SAU_AN_TOAN.fullmatch(sau) or "\\" in sau or sau.split("?")[0].split("#")[0] in SAU_KHONG:
        return None
    return sau


def _sau_hop_le(default="latex_trang_chu"):
    """Trang quay về sau khi đăng nhập, đăng ký, đăng xuất (ô sau của form)."""
    return sau_an_toan(request.form.get("sau", "")) or url_for(default)


def _ve_form(anchor=""):
    """Đăng nhập, đăng ký không được: về lại trang có form đó (trang chung /dang-nhap hay /latex), giữ đường quay về."""
    sau = sau_an_toan(request.form.get("sau", ""))
    if request.form.get("tu") == "chung":
        return redirect(url_for("dang_nhap_chung", sau=sau) + anchor if sau else url_for("dang_nhap_chung") + anchor)
    return redirect(url_for("latex_trang_chu", sau=sau) + anchor if sau else url_for("latex_trang_chu") + anchor)


def can_dang_nhap(view):
    @wraps(view)
    def boc(*args, **kwargs):
        if nguoi_hien_tai() is None:
            if request.path.startswith("/latex/api/"):
                return game_json({"loi": "Bạn cần đăng nhập lại."}, 401)
            return redirect(url_for("latex_trang_chu"))
        return view(*args, **kwargs)
    return boc


def _dat_phien(response, nguoi_id):
    ma = secrets.token_urlsafe(32)
    with transaction() as db:
        db.execute("DELETE FROM latex_phien WHERE het_han < ?", (_bay_gio(),))
        db.execute("INSERT INTO latex_phien (ma_bam, nguoi, tao, het_han) VALUES (?, ?, ?, ?)",
                   (_bam(ma), nguoi_id, utc_now(), _bay_gio() + PHIEN_NGAY * 86400))
    return _ghi_cookie(response, ma)


def _ghi_cookie(response, ma, max_age=PHIEN_NGAY * 86400):
    # path="/": cả trang dùng chung tài khoản này (/dang-nhap, /tham-khao, Bảng tin thế giới...). Phiên cũ trước 10/12/2026
    # đặt ở path /latex: xoá đi, kẻo trình duyệt chỉ gửi nó trong /latex và các trang khác tưởng chưa đăng nhập.
    response.delete_cookie(COOKIE, path="/latex")
    response.set_cookie(COOKIE, ma, max_age=max_age, path="/", httponly=True, secure=COOKIE_SECURE, samesite="Lax")
    return response


@app.get("/latex/kiem-phien")
def latex_kiem_phien():
    """Trang /dang-nhap chuyển qua đây khi không thấy cookie phiên: cookie cũ đặt ở path /latex chỉ đọc được ở đây.
    Có phiên thì chép cookie ra path "/" rồi đi tiếp tới trang cần tới; không có thì về form đăng nhập chung.
    Bỏ được sau 10/01/2027 (cookie cũ sống 30 ngày)."""
    sau = sau_an_toan(request.args.get("sau", ""))
    ma = request.cookies.get(COOKIE, "")
    if ma and len(ma) < 100 and nguoi_hien_tai() is not None:
        row = get_db().execute("SELECT het_han FROM latex_phien WHERE ma_bam = ?", (_bam(ma),)).fetchone()
        if row:
            return _ghi_cookie(redirect(sau or "/tai-khoan"), ma, max(60, int(row["het_han"] - _bay_gio())))
    return redirect(url_for("dang_nhap_chung", sau=sau, da_kiem=1) if sau else url_for("dang_nhap_chung", da_kiem=1))


@app.before_request
def _latex_truoc():
    """Chạy trước kiểm tra CSRF: cho phép gửi file lớn tới các đường của LaTeX Editor, chỉ khi đã đăng nhập.
    Kiểm tra đăng nhập trước khi đọc nội dung gửi lên, để người lạ không đẩy được file lớn vào máy."""
    if request.method != "POST" or not request.path.startswith("/latex/"):
        return None
    if request.path.endswith(("/tai-len", "/nhap-zip")):
        if nguoi_hien_tai() is not None:
            request.max_content_length = 60 * 1024 * 1024
    elif request.path.startswith("/latex/api/") and nguoi_hien_tai() is not None:
        request.max_content_length = du_lieu.TEP_CHU_TOI_DA * 4 + 64 * 1024
    return None


# Chạy trước mọi kiểm tra khác (CSRF đọc nội dung form, nên giới hạn cỡ phải đặt trước đó).
app.before_request_funcs[None].remove(_latex_truoc)
app.before_request_funcs[None].insert(0, _latex_truoc)


@app.get("/latex")
def latex_trang_chu():
    nguoi = nguoi_hien_tai()
    sau = sau_an_toan(request.args.get("sau", ""))
    if nguoi is None:
        trinh, _ = latex_dich.trinh_dang_co()
        return render_template("latex/gioi_thieu.html", ten=TEN, co_trinh=bool(trinh), mau=du_lieu.MAU, sau=sau)
    if sau and sau.split("?")[0] != "/latex":
        # Trang khác (Bảng tin thế giới, /tham-khao...) gửi người qua đây để đăng nhập mà người đã vào sẵn: đi tiếp luôn,
        # đừng giữ lại ở danh sách dự án.
        return redirect(sau)
    g.noindex = True
    db = get_db()
    rows = db.execute(
        "SELECT d.*, n.ten_hien AS chu_ten, COALESCE(tv.quyen, 'chu') AS quyen FROM latex_du_an d "
        "JOIN latex_nguoi n ON n.id = d.chu "
        "LEFT JOIN latex_thanh_vien tv ON tv.du_an = d.id AND tv.nguoi = ? "
        "WHERE d.chu = ? OR tv.nguoi IS NOT NULL ORDER BY d.sua DESC",
        (nguoi["id"], nguoi["id"])).fetchall()
    dang_dung = [r for r in rows if not r["xoa_luc"]]
    thung_rac = [r for r in rows if r["xoa_luc"] and r["chu"] == nguoi["id"]]
    return render_template("latex/du_an.html", ten=TEN, nguoi=nguoi, du_an=dang_dung, thung_rac=thung_rac,
                           mau=du_lieu.MAU, nhom=du_lieu.NHOM, gioi_han=gioi_han(nguoi), muc=muc_cua(nguoi),
                           dung_mb=round(dung_luong(nguoi["id"]) / 1048576, 1))


@app.post("/latex/dang-ky")
def latex_dang_ky():
    if request.form.get("website"):
        return _ve_form()
    ten = request.form.get("ten_dang_nhap", "").strip().lower()
    ten_hien = clean_text(request.form.get("ten_hien", "")).strip()[:40]
    mat_khau = request.form.get("mat_khau", "")
    if not TEN_DANG_NHAP.fullmatch(ten):
        flash("Tên đăng nhập 3 đến 30 ký tự: chữ thường không dấu, số, dấu chấm, gạch.")
        return _ve_form("#dang-ky")
    if len(mat_khau) < 8 or len(mat_khau) > 200:
        flash("Mật khẩu cần ít nhất 8 ký tự.")
        return _ve_form("#dang-ky")
    if not ten_hien:
        ten_hien = ten
    if not take_slot("latex-dang-ky", ((3, 86400),)):
        flash("Máy này đã tạo đủ tài khoản hôm nay. Mai thử lại nhé.")
        return _ve_form("#dang-ky")
    hom_qua = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    with transaction() as db:
        if db.execute("SELECT COUNT(*) FROM latex_nguoi WHERE tao > ?", (hom_qua,)).fetchone()[0] >= DANG_KY_NGAY_TOI_DA:
            flash("Hôm nay trang đã nhận đủ tài khoản mới. Mai thử lại nhé.")
            return _ve_form("#dang-ky")
        if db.execute("SELECT 1 FROM latex_nguoi WHERE ten_dang_nhap = ?", (ten,)).fetchone():
            flash("Tên đăng nhập này đã có người dùng.")
            return _ve_form("#dang-ky")
        cur = db.execute("INSERT INTO latex_nguoi (ten_dang_nhap, ten_hien, mat_khau, mat_khau_du_phong, tao, lan_cuoi) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (ten, ten_hien, generate_password_hash(mat_khau), latex_du_phong.tao_xac_minh(mat_khau),
                          utc_now(), utc_now()))
        nguoi_id = cur.lastrowid
    return _dat_phien(redirect(_sau_hop_le()), nguoi_id)


@app.post("/latex/dang-nhap")
def latex_dang_nhap():
    ten = request.form.get("ten_dang_nhap", "").strip().lower()
    mat_khau = request.form.get("mat_khau", "")
    if not take_slot("latex-dang-nhap", ((10, 600), (40, 86400))):
        flash("Thử sai nhiều quá. Đợi một lát rồi thử lại nhé.")
        return _ve_form()
    row = get_db().execute("SELECT * FROM latex_nguoi WHERE ten_dang_nhap = ?", (ten,)).fetchone()
    if not row or row["mat_khau"] == "!" or not check_password_hash(row["mat_khau"], mat_khau[:200]):
        flash("Sai tên đăng nhập hoặc mật khẩu.")
        return _ve_form()
    if row["khoa"]:
        flash("Tài khoản này đang bị khoá.")
        return _ve_form()
    if not latex_du_phong.kiem_xac_minh(row["mat_khau_du_phong"], mat_khau[:200]):
        # Bản kiểm cho trang dự phòng trên Cloudflare (latex_du_phong.py), để tải file khi máy ở nhà tắt.
        with transaction() as db:
            db.execute("UPDATE latex_nguoi SET mat_khau_du_phong = ? WHERE id = ?",
                       (latex_du_phong.tao_xac_minh(mat_khau[:200]), row["id"]))
    return _dat_phien(redirect(_sau_hop_le()), row["id"])


@app.post("/latex/dang-xuat")
def latex_dang_xuat():
    ma = request.cookies.get(COOKIE, "")
    if ma:
        with transaction() as db:
            db.execute("DELETE FROM latex_phien WHERE ma_bam = ?", (_bam(ma),))
            # Đăng xuất chung: các phiên Bảng tin thế giới cấp từ phiên này cũng hết (trang/the_gioi.py).
            db.execute("DELETE FROM the_gioi_phien WHERE phien_chinh = ?", (_bam(ma),))
    response = redirect(_sau_hop_le())
    response.delete_cookie(COOKIE, path="/latex")
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/latex/tai-khoan")
@can_dang_nhap
def latex_tai_khoan():
    g.noindex = True
    nguoi = nguoi_hien_tai()
    noi_tg = None
    if request.args.get("noi") == "telegram" and nguoi["tb_ma_tg"] and nguoi["tb_ma_tg_han"] > time.time():
        bot = thong_bao.ten_bot()
        noi_tg = f"https://t.me/{bot}?start={nguoi['tb_ma_tg']}" if bot else None
    return render_template("latex/tai_khoan.html", ten=TEN, nguoi=nguoi, muc=muc_cua(nguoi), cac_muc=du_lieu.MUC,
                           dung_mb=round(dung_luong(nguoi["id"]) / 1048576, 1),
                           co_telegram=bool(thong_bao.ten_bot()), co_email=thong_bao.email_bat(), noi_tg=noi_tg)


@app.post("/latex/tai-khoan")
@can_dang_nhap
def latex_tai_khoan_luu():
    nguoi = nguoi_hien_tai()
    viec = request.form.get("viec", "")
    db = get_db()
    if viec == "ten":
        ten_hien = clean_text(request.form.get("ten_hien", "")).strip()[:40]
        if ten_hien:
            db.execute("UPDATE latex_nguoi SET ten_hien = ? WHERE id = ?", (ten_hien, nguoi["id"]))
            flash("Đã đổi tên hiển thị.")
    elif viec == "mat-khau":
        cu, moi = request.form.get("cu", ""), request.form.get("moi", "")
        if nguoi["mat_khau"] != "!" and not check_password_hash(nguoi["mat_khau"], cu[:200]):
            flash("Mật khẩu cũ chưa đúng.")
        elif len(moi) < 8 or len(moi) > 200:
            flash("Mật khẩu mới cần ít nhất 8 ký tự.")
        else:
            ma = request.cookies.get(COOKIE, "")
            with transaction() as db:
                db.execute("UPDATE latex_nguoi SET mat_khau = ?, mat_khau_du_phong = ? WHERE id = ?",
                           (generate_password_hash(moi), latex_du_phong.tao_xac_minh(moi), nguoi["id"]))
                # Đổi mật khẩu thì các máy khác phải đăng nhập lại.
                db.execute("DELETE FROM latex_phien WHERE nguoi = ? AND ma_bam != ?", (nguoi["id"], _bam(ma)))
            flash("Đã đổi mật khẩu. Các máy khác sẽ phải đăng nhập lại.")
    elif viec == "ma-nhan":
        flash(dung_ma_nhan(nguoi, request.form.get("ma", "")))
    elif viec.startswith("tb-"):
        return _cai_thong_bao(db, nguoi, viec)
    return redirect(url_for("latex_tai_khoan"))


def _cai_thong_bao(db, nguoi, viec):
    """Cài kênh nhận thông báo khi được nhắc (@tên). Xem thong_bao.py."""
    ve = redirect(url_for("latex_tai_khoan") + "#thong-bao")
    if viec == "tb-discord":
        url = request.form.get("url", "").strip()
        if not thong_bao.DISCORD.fullmatch(url):
            flash("Địa chỉ webhook chưa đúng. Nó bắt đầu bằng https://discord.com/api/webhooks/...")
            return ve
        db.execute("UPDATE latex_nguoi SET tb_discord = ? WHERE id = ?", (url, nguoi["id"]))
        flash("Đã lưu webhook Discord. Bấm Gửi thử để chắc nó chạy.")
    elif viec == "tb-discord-go":
        db.execute("UPDATE latex_nguoi SET tb_discord = '' WHERE id = ?", (nguoi["id"],))
        flash("Đã gỡ Discord.")
    elif viec == "tb-telegram":
        if not thong_bao.ten_bot():
            flash("Bot Telegram của trang chưa bật.")
            return ve
        thong_bao.ma_noi_telegram(db, nguoi["id"])
        return redirect(url_for("latex_tai_khoan", noi="telegram") + "#thong-bao")
    elif viec == "tb-telegram-go":
        db.execute("UPDATE latex_nguoi SET tb_telegram = '', tb_ma_tg = '' WHERE id = ?", (nguoi["id"],))
        flash("Đã gỡ Telegram.")
    elif viec == "tb-email":
        dia_chi = nhan_bai_email(request.form.get("email", ""))
        if not thong_bao.email_bat():
            flash("Email chưa bật trên trang này.")
        elif not dia_chi:
            flash("Email chưa đúng dạng.")
        elif not take_slot("latex-tb-email", [(3, 3600), (6, 86400)]):
            flash("Bạn đã gửi nhiều thư xác nhận quá, thử lại sau nhé.")
        else:
            ma = secrets.token_urlsafe(24)
            db.execute("UPDATE latex_nguoi SET tb_email_cho = ?, tb_email_ma = ? WHERE id = ?", (dia_chi, ma, nguoi["id"]))
            link = SITE_URL + url_for("latex_xac_nhan_email", ma=ma)
            loi = thong_bao._thu(thong_bao.gui_email, dia_chi, "Xác nhận email nhận thông báo LaTeX Editor",
                                 f"Bấm link dưới để nhận thông báo của tài khoản @{nguoi['ten_dang_nhap']} qua email này. "
                                 "Không phải bạn thì cứ bỏ qua thư.", link)
            flash(f"Chưa gửi được thư ({loi})." if loi else "Đã gửi thư xác nhận. Mở thư và bấm link nhé.")
    elif viec == "tb-email-go":
        db.execute("UPDATE latex_nguoi SET tb_email = '', tb_email_cho = '', tb_email_ma = '' WHERE id = ?", (nguoi["id"],))
        flash("Đã gỡ email.")
    elif viec == "tb-tat":
        db.execute("UPDATE latex_nguoi SET tb_tat = ? WHERE id = ?", (0 if nguoi["tb_tat"] else 1, nguoi["id"]))
        flash("Đã bật lại thông báo." if nguoi["tb_tat"] else "Đã tạm tắt mọi thông báo.")
    elif viec == "tb-thu":
        if not take_slot("latex-tb-thu", [(5, 600)]):
            flash("Bạn gửi thử nhiều quá, chờ vài phút nhé.")
            return ve
        moi = db.execute("SELECT * FROM latex_nguoi WHERE id = ?", (nguoi["id"],)).fetchone()
        kq = thong_bao.gui_cho(moi, "Thử thông báo LaTeX Editor", "Thử thông báo từ LaTeX Editor: kênh này đã chạy.",
                               SITE_URL + url_for("latex_tai_khoan"))
        if not kq:
            flash("Bạn chưa cài kênh nào.")
        else:
            flash(" ".join(f"{k}: {'đã gửi' if not loi else 'lỗi, ' + loi}." for k, loi in kq))
    return ve


def nhan_bai_email(text):
    import nhan_bai
    return nhan_bai.clean_email(text)


@app.get("/latex/thong-bao/email/<ma>")
def latex_xac_nhan_email(ma):
    g.noindex = True
    if len(ma) < 20 or len(ma) > 64:
        abort(404)
    with transaction() as db:
        r = db.execute("SELECT id, tb_email_cho FROM latex_nguoi WHERE tb_email_ma = ?", (ma,)).fetchone()
        if r is None or not r["tb_email_cho"]:
            flash("Link xác nhận đã dùng rồi hoặc hết hạn.")
        else:
            db.execute("UPDATE latex_nguoi SET tb_email = tb_email_cho, tb_email_cho = '', tb_email_ma = '' WHERE id = ?",
                       (r["id"],))
            flash("Đã xác nhận email. Từ giờ bạn nhận thông báo qua email này.")
    return redirect(url_for("latex_trang_chu"))


def bao_nguoi_duoc_nhac(du_an_id, nguoi, noi_dung, noi, neo):
    """Tìm @tên trong noi_dung, báo cho thành viên dự án được nhắc (trừ người viết). Trả về tên đăng nhập đã báo."""
    db = get_db()
    da = db.execute("SELECT id, ten, chu FROM latex_du_an WHERE id = ?", (du_an_id,)).fetchone()
    if da is None or "@" not in noi_dung:
        return []
    rows = db.execute("SELECT id, ten_dang_nhap FROM latex_nguoi WHERE id = ? OR id IN "
                      "(SELECT nguoi FROM latex_thanh_vien WHERE du_an = ?)", (da["chu"], du_an_id)).fetchall()
    ung_vien = {r["ten_dang_nhap"].lower(): (r["id"], r["ten_dang_nhap"]) for r in rows if r["id"] != nguoi["id"]}
    duoc = thong_bao.tim_nhac(noi_dung, ung_vien)
    if duoc:
        thong_bao.bao_nhac(DB_PATH, [i for i, _ in duoc], f"{nguoi['ten_hien']} nhắc tới bạn ở LaTeX Editor",
                           thong_bao.doan_nhac(nguoi["ten_hien"], noi, da["ten"], noi_dung),
                           f"{SITE_URL}/latex/du-an/{du_an_id}#{neo}")
    return [t for _, t in duoc]


def _chuan_ma(ma):
    return re.sub(r"[^A-Z0-9]", "", (ma or "").upper())


def dung_ma_nhan(nguoi, ma):
    ma = _chuan_ma(ma)
    if not take_slot("latex-ma-nhan", ((8, 3600),)):
        return "Bạn thử mã nhiều quá. Đợi một lát nhé."
    if len(ma) < 8:
        return "Mã chưa đúng."
    with transaction() as db:
        row = db.execute("SELECT * FROM ma_nhan WHERE ma_bam = ?", (_bam(ma),)).fetchone()
        if not row or row["thu_hoi"] or row["het_han"] < _bay_gio():
            return "Mã chưa đúng hoặc đã hết hạn. Nhắn trợ lý xin mã mới nhé."
        if row["dung_cho"] and row["dung_cho"] != f"latex:{nguoi['id']}":
            return "Mã này đã được dùng rồi. Mỗi mã chỉ dùng một lần."
        db.execute("UPDATE ma_nhan SET dung_cho = ?, dung_luc = ? WHERE ma_bam = ?",
                   (f"latex:{nguoi['id']}", utc_now(), row["ma_bam"]))
        db.execute("UPDATE latex_nguoi SET ma_nhan = ? WHERE id = ?", (row["ma_bam"], nguoi["id"]))
    muc = du_lieu.muc_cua_ma(row["nhan"])
    return f"Đã mở khoá mức {du_lieu.MUC[muc]['ten']}."


def phat_ma(nhan, ten, kenh, nguoi_gui_id, ngay):
    """Tạo một mã dùng một lần, lưu bản băm. Trả mã dạng XXXX-XXXX-XXXX (chỉ hiện đúng lúc này)."""
    ma = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(12))
    with transaction() as db:
        db.execute("INSERT INTO ma_nhan (ma_bam, nhan, ten, kenh, nguoi_gui_id, tao, het_han) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (_bam(ma), nhan, ten, kenh, nguoi_gui_id, utc_now(), _bay_gio() + ngay * 86400))
    return f"{ma[:4]}-{ma[4:8]}-{ma[8:]}"


@app.post("/noi-bo/ma-nhan")
def noi_bo_ma_nhan():
    """Lễ tân xin mã nhãn cho người đang nhắn. Chỉ nhãn than, tin-cay, gia-dinh. Trả mã (một lần, 7 ngày)."""
    if not noi_bo_hop_le():
        abort(404)
    data = request.get_json(silent=True) or {}
    nhan = str(data.get("nhan", ""))
    if nhan not in du_lieu.MUC_THEO_NHAN:
        return game_json({"loi": "nhãn này không được cấp mã"}, 400)
    ma = phat_ma(nhan, clean_text(str(data.get("ten", "")))[:60], str(data.get("kenh", ""))[:20],
                 str(data.get("nguoi_gui_id", ""))[:120], MA_NHAN_NGAY)
    muc = du_lieu.MUC_THEO_NHAN[nhan]
    return game_json({"ma": ma, "muc": du_lieu.MUC[muc]["ten"], "ngay": MA_NHAN_NGAY,
                      "noi_nhap": "https://hoangphucle.com/latex/tai-khoan"})


# --- Dự án ---


def dung_luong(nguoi_id):
    return get_db().execute(
        "SELECT COALESCE(SUM(t.kich_thuoc), 0) FROM latex_tep t JOIN latex_du_an d ON d.id = t.du_an WHERE d.chu = ?",
        (nguoi_id,)).fetchone()[0]


def quyen_du_an(du_an_id, can="xem"):
    """(dòng dự án, quyền) với quyền là chu, sua hay xem. Không có quyền thì 404 (không lộ dự án có tồn tại)."""
    db = get_db()
    da = db.execute("SELECT * FROM latex_du_an WHERE id = ?", (du_an_id,)).fetchone()
    if not da:
        abort(404)
    nguoi = nguoi_hien_tai()
    quyen = None
    if nguoi is not None:
        if da["chu"] == nguoi["id"]:
            quyen = "chu"
        else:
            tv = db.execute("SELECT quyen FROM latex_thanh_vien WHERE du_an = ? AND nguoi = ?",
                            (du_an_id, nguoi["id"])).fetchone()
            quyen = tv["quyen"] if tv else None
    if quyen is None and da["ma_xem"] and du_an_id in session.get("latex_xem", []):
        quyen = "xem"
    if quyen is None or (da["xoa_luc"] and quyen != "chu"):
        abort(404)
    bac = {"xem": 0, "sua": 1, "chu": 2}
    if bac[quyen] < bac[can]:
        if request.path.startswith("/latex/api/"):
            abort(game_json({"loi": "Bạn chỉ có quyền xem dự án này."}, 403))
        abort(403)
    return da, quyen


def _them_tep(db, du_an_id, duong_dan, noi_dung=None, du_lieu_nhi_phan=None, nguoi_id=None):
    if du_lieu_nhi_phan is not None:
        cur = db.execute(
            "INSERT INTO latex_tep (du_an, duong_dan, la_chu, kich_thuoc, sua, nguoi_sua) VALUES (?, ?, 0, ?, ?, ?)",
            (du_an_id, duong_dan, len(du_lieu_nhi_phan), utc_now(), nguoi_id))
        THU_MUC_TEP.mkdir(parents=True, exist_ok=True)
        (THU_MUC_TEP / str(cur.lastrowid)).write_bytes(du_lieu_nhi_phan)
        return cur.lastrowid
    noi_dung = noi_dung or ""
    cur = db.execute(
        "INSERT INTO latex_tep (du_an, duong_dan, la_chu, noi_dung, kich_thuoc, sua, nguoi_sua) VALUES (?, ?, 1, ?, ?, ?, ?)",
        (du_an_id, duong_dan, noi_dung, len(noi_dung.encode()), utc_now(), nguoi_id))
    return cur.lastrowid


def _tao_du_an(db, nguoi, ten, trinh, tep):
    cur = db.execute("INSERT INTO latex_du_an (ten, chu, trinh, tep_chinh, tao, sua) VALUES (?, ?, ?, ?, ?, ?)",
                     (ten, nguoi["id"], trinh, "main.tex", utc_now(), utc_now()))
    du_an_id = cur.lastrowid
    for duong_dan, noi_dung in tep.items():
        if isinstance(noi_dung, bytes):
            _them_tep(db, du_an_id, duong_dan, du_lieu_nhi_phan=noi_dung, nguoi_id=nguoi["id"])
        else:
            _them_tep(db, du_an_id, duong_dan, noi_dung, nguoi_id=nguoi["id"])
    chinh = "main.tex" if "main.tex" in tep else next((p for p in tep if p.endswith(".tex")), "main.tex")
    db.execute("UPDATE latex_du_an SET tep_chinh = ? WHERE id = ?", (chinh, du_an_id))
    return du_an_id


def _con_cho_du_an(db, nguoi):
    so = db.execute("SELECT COUNT(*) FROM latex_du_an WHERE chu = ?", (nguoi["id"],)).fetchone()[0]
    return so < gioi_han(nguoi)["du_an"]


def _ten_du_an(ten):
    return clean_text(ten or "").strip()[:80] or "Dự án không tên"


@app.post("/latex/du-an/tao")
@can_dang_nhap
def latex_tao_du_an():
    nguoi = nguoi_hien_tai()
    mau = du_lieu.MAU.get(request.form.get("mau", "trong"), du_lieu.MAU["trong"])
    with transaction() as db:
        if not _con_cho_du_an(db, nguoi):
            flash("Bạn đã đủ số dự án của mức hiện tại. Xoá hẳn bớt dự án trong thùng rác, hoặc xin mã nhãn để mở rộng.")
            return redirect(url_for("latex_trang_chu"))
        du_an_id = _tao_du_an(db, nguoi, _ten_du_an(request.form.get("ten")), mau["trinh"], mau["tep"])
    return redirect(url_for("latex_soan", du_an_id=du_an_id))


def _doc_zip(du_lieu_zip, gioi_han_byte):
    """Đọc file zip người dùng gửi: {đường dẫn: str hay bytes}. Bỏ thư mục gốc chung, bỏ file không hợp lệ."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(du_lieu_zip))
    except zipfile.BadZipFile:
        raise ValueError("File không phải zip.")
    cac = [i for i in zf.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
    if len(cac) > du_lieu.SO_TEP_TOI_DA:
        raise ValueError(f"Zip có quá {du_lieu.SO_TEP_TOI_DA} file.")
    if sum(i.file_size for i in cac) > gioi_han_byte:
        raise ValueError("Zip giải nén ra quá dung lượng còn lại của bạn.")
    ten = [i.filename for i in cac]
    goc = ""
    if ten and all("/" in t for t in ten):
        dau = {t.split("/", 1)[0] for t in ten}
        if len(dau) == 1:
            goc = dau.pop() + "/"
    ra = {}
    for info in cac:
        duong = du_lieu.sach_duong_dan(info.filename[len(goc):])
        if not duong or info.file_size > du_lieu.TEP_TOI_DA:
            continue
        data = zf.read(info)
        if du_lieu.la_tep_chu(duong):
            try:
                ra[duong] = data.decode("utf-8").replace("\r\n", "\n")
            except UnicodeDecodeError:
                ra[duong] = data.decode("latin-1").replace("\r\n", "\n")
        else:
            ra[duong] = data
    return ra


@app.post("/latex/du-an/nhap-zip")
@can_dang_nhap
def latex_nhap_zip():
    nguoi = nguoi_hien_tai()
    tep = request.files.get("zip")
    if not tep:
        flash("Chọn file zip trước nhé.")
        return redirect(url_for("latex_trang_chu"))
    con_lai = gioi_han(nguoi)["mb"] * 1048576 - dung_luong(nguoi["id"])
    try:
        cac_tep = _doc_zip(tep.read(60 * 1024 * 1024 + 1), con_lai)
    except ValueError as loi:
        flash(str(loi))
        return redirect(url_for("latex_trang_chu"))
    if not any(p.endswith(".tex") for p in cac_tep):
        flash("Zip không có file .tex nào.")
        return redirect(url_for("latex_trang_chu"))
    ten = _ten_du_an(Path(tep.filename or "").stem)
    with transaction() as db:
        if not _con_cho_du_an(db, nguoi):
            flash("Bạn đã đủ số dự án của mức hiện tại.")
            return redirect(url_for("latex_trang_chu"))
        trinh = "xelatex" if any("fontspec" in v for v in cac_tep.values() if isinstance(v, str)) else "pdflatex"
        du_an_id = _tao_du_an(db, nguoi, ten, trinh, cac_tep)
        chinh = next((p for p, v in cac_tep.items() if isinstance(v, str) and "\\documentclass" in v), None)
        if chinh:
            db.execute("UPDATE latex_du_an SET tep_chinh = ? WHERE id = ?", (chinh, du_an_id))
    return redirect(url_for("latex_soan", du_an_id=du_an_id))


@app.post("/latex/du-an/<int:du_an_id>/<viec>")
@can_dang_nhap
def latex_viec_du_an(du_an_id, viec):
    nguoi = nguoi_hien_tai()
    if viec == "roi-khoi":
        with transaction() as db:
            db.execute("DELETE FROM latex_thanh_vien WHERE du_an = ? AND nguoi = ?", (du_an_id, nguoi["id"]))
        return redirect(url_for("latex_trang_chu"))
    da, _ = quyen_du_an(du_an_id, "chu")
    with transaction() as db:
        if viec == "doi-ten":
            db.execute("UPDATE latex_du_an SET ten = ? WHERE id = ?", (_ten_du_an(request.form.get("ten")), du_an_id))
        elif viec == "thung-rac":
            db.execute("UPDATE latex_du_an SET xoa_luc = ? WHERE id = ?", (utc_now(), du_an_id))
        elif viec == "khoi-phuc":
            db.execute("UPDATE latex_du_an SET xoa_luc = '' WHERE id = ?", (du_an_id,))
        elif viec == "xoa-han":
            if not da["xoa_luc"]:
                abort(400)
            xoa_han_du_an(db, du_an_id)
        elif viec == "nhan-ban":
            if not _con_cho_du_an(db, nguoi):
                flash("Bạn đã đủ số dự án của mức hiện tại.")
                return redirect(url_for("latex_trang_chu"))
            if dung_luong(nguoi["id"]) * 2 > gioi_han(nguoi)["mb"] * 1048576 * 2 - 0 and \
                    dung_luong(nguoi["id"]) + _co_du_an(db, du_an_id) > gioi_han(nguoi)["mb"] * 1048576:
                flash("Không đủ dung lượng để nhân bản.")
                return redirect(url_for("latex_trang_chu"))
            tep = {}
            for r in db.execute("SELECT * FROM latex_tep WHERE du_an = ?", (du_an_id,)):
                tep[r["duong_dan"]] = r["noi_dung"] if r["la_chu"] else _doc_nhi_phan(r["id"])
            moi = _tao_du_an(db, nguoi, _ten_du_an(f"{da['ten']} (bản sao)"), da["trinh"], tep)
            db.execute("UPDATE latex_du_an SET tep_chinh = ? WHERE id = ?", (da["tep_chinh"], moi))
        else:
            abort(404)
    return redirect(url_for("latex_trang_chu"))


def _co_du_an(db, du_an_id):
    return db.execute("SELECT COALESCE(SUM(kich_thuoc), 0) FROM latex_tep WHERE du_an = ?", (du_an_id,)).fetchone()[0]


def _doc_nhi_phan(tep_id):
    duong = THU_MUC_TEP / str(tep_id)
    return duong.read_bytes() if duong.is_file() else b""


def xoa_han_du_an(db, du_an_id):
    ids = [r[0] for r in db.execute("SELECT id FROM latex_tep WHERE du_an = ?", (du_an_id,))]
    for tep_id in ids:
        (THU_MUC_TEP / str(tep_id)).unlink(missing_ok=True)
        db.execute("DELETE FROM latex_buoc WHERE tep = ?", (tep_id,))
    for bang in ("latex_tep", "latex_lich_su", "latex_binh_luan", "latex_tro_chuyen", "latex_thanh_vien"):
        db.execute(f"DELETE FROM {bang} WHERE du_an = ?", (du_an_id,))
    db.execute("DELETE FROM latex_du_an WHERE id = ?", (du_an_id,))
    shutil.rmtree(THU_MUC_DICH / str(du_an_id), ignore_errors=True)
    (THU_MUC_RA / f"{du_an_id}.pdf").unlink(missing_ok=True)


@app.get("/latex/du-an/<int:du_an_id>")
def latex_soan(du_an_id):
    if nguoi_hien_tai() is None and du_an_id not in session.get("latex_xem", []):
        return redirect(url_for("latex_trang_chu"))
    da, quyen = quyen_du_an(du_an_id)
    g.noindex = True
    # CodeMirror tự chèn thẻ <style>: cho đúng thẻ mang mã nonce của lượt tải này, không mở 'unsafe-inline'.
    nonce = secrets.token_urlsafe(16)
    g.csp_rieng = CSP_SOAN.replace("style-src 'self'", f"style-src 'self' 'nonce-{nonce}'")
    g.cache_control = "private, no-store"
    nguoi = nguoi_hien_tai()
    return render_template("latex/soan.html", ten=TEN, du_an=da, quyen=quyen, nguoi=nguoi, nonce=nonce,
                           trinh_bien=latex_dich.TRINH_BIEN)


@app.get("/latex/xem/<ma>")
def latex_link_xem(ma):
    row = get_db().execute("SELECT id FROM latex_du_an WHERE ma_xem = ? AND ma_xem != '' AND xoa_luc = ''",
                           (ma[:64],)).fetchone()
    if not row:
        abort(404)
    xem = list(session.get("latex_xem", []))[-20:]
    if row["id"] not in xem:
        xem.append(row["id"])
    session["latex_xem"] = xem
    return redirect(url_for("latex_soan", du_an_id=row["id"]))


@app.get("/latex/tham-gia/<ma>")
def latex_tham_gia(ma):
    row = get_db().execute("SELECT * FROM latex_du_an WHERE ma_sua = ? AND ma_sua != '' AND xoa_luc = ''",
                           (ma[:64],)).fetchone()
    if not row:
        abort(404)
    nguoi = nguoi_hien_tai()
    if nguoi is None:
        flash("Đăng nhập hoặc tạo tài khoản để cùng sửa dự án này.")
        return render_template("latex/gioi_thieu.html", ten=TEN, co_trinh=True, mau=du_lieu.MAU, sau=request.path)
    if row["chu"] != nguoi["id"]:
        with transaction() as db:
            db.execute("INSERT INTO latex_thanh_vien (du_an, nguoi, quyen, them_luc) VALUES (?, ?, 'sua', ?) "
                       "ON CONFLICT (du_an, nguoi) DO UPDATE SET quyen = 'sua'", (row["id"], nguoi["id"], utc_now()))
    return redirect(url_for("latex_soan", du_an_id=row["id"]))


LATEXMKRC = {"xelatex": "$pdf_mode = 5;  # XeLaTeX\n", "lualatex": "$pdf_mode = 4;  # LuaLaTeX\n"}
XUAT_PHUT = 15


def _ten_tep(ten, mac_dinh):
    """Tên file tải về: bỏ dấu tiếng Việt ("Bài thử" thành "Bai-thu"), chỉ giữ chữ, số, dấu chấm, gạch."""
    import unicodedata
    khong_dau = unicodedata.normalize("NFD", ten.replace("đ", "d").replace("Đ", "D"))
    khong_dau = "".join(c for c in khong_dau if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w.-]+", "-", khong_dau, flags=re.ASCII).strip("-") or mac_dinh


def _zip_du_an(da, kem_pdf=False):
    """Toàn bộ file của dự án. Dự án dịch bằng XeLaTeX hay LuaLaTeX thì kèm latexmkrc, để Overleaf và latexmk
    trên máy riêng tự chọn đúng bộ dịch. kem_pdf: kèm bản PDF dịch gần nhất."""
    bo_nho = io.BytesIO()
    with zipfile.ZipFile(bo_nho, "w", zipfile.ZIP_DEFLATED) as zf:
        co = set()
        for r in get_db().execute("SELECT * FROM latex_tep WHERE du_an = ? ORDER BY duong_dan", (da["id"],)):
            zf.writestr(r["duong_dan"], r["noi_dung"].encode() if r["la_chu"] else _doc_nhi_phan(r["id"]))
            co.add(r["duong_dan"].lower())
        if da["trinh"] in LATEXMKRC and not {"latexmkrc", ".latexmkrc"} & co:
            zf.writestr("latexmkrc", LATEXMKRC[da["trinh"]])
        pdf = THU_MUC_RA / f"{da['id']}.pdf"
        if kem_pdf and pdf.is_file():
            zf.write(pdf, f"{_ten_tep(da['ten'], 'tai-lieu')}-ban-dich.pdf")
    bo_nho.seek(0)
    return bo_nho


@app.get("/latex/du-an/<int:du_an_id>/tai-ve.zip")
def latex_tai_zip(du_an_id):
    da, _ = quyen_du_an(du_an_id)
    g.cache_control = "private, no-store"
    return send_file(_zip_du_an(da, request.args.get("pdf") == "1"), mimetype="application/zip", as_attachment=True,
                     download_name=f"{_ten_tep(da['ten'], 'du-an')}.zip")


def _ky_xuat(du_an_id, han):
    return hmac.new(SECRET_KEY.encode(), f"latex-xuat:{du_an_id}:{han}".encode(), hashlib.sha256).hexdigest()[:40]


@app.get("/latex/mo-overleaf/<int:du_an_id>")
def latex_mo_overleaf(du_an_id):
    """Mở bản sao dự án trên Overleaf: tạo link zip có chữ ký, hạn XUAT_PHUT phút, để máy chủ Overleaf tải về.
    Là link GET (không đổi gì trong cơ sở dữ liệu), vì CSP form-action 'self' chặn form chuyển hướng ra trang khác."""
    g.noindex = True
    da, _ = quyen_du_an(du_an_id)
    if not take_slot("latex-overleaf", [(10, 3600)]):
        flash("Bạn mở trên Overleaf nhiều quá, thử lại sau nhé.")
        return redirect(url_for("latex_soan", du_an_id=du_an_id))
    han = int(time.time()) + XUAT_PHUT * 60
    link = SITE_URL + url_for("latex_xuat_ky", du_an_id=du_an_id, han=han, ky=_ky_xuat(du_an_id, han))
    from urllib.parse import urlencode
    tham_so = {"snip_uri": link, "main_document": da["tep_chinh"]}
    if da["trinh"] in ("pdflatex", "xelatex", "lualatex"):
        tham_so["engine"] = da["trinh"]
    return redirect("https://www.overleaf.com/docs?" + urlencode(tham_so))


@app.get("/latex/xuat/<int:du_an_id>/<int:han>/<ky>.zip")
def latex_xuat_ky(du_an_id, han, ky):
    g.noindex = True
    if han < time.time() or han > time.time() + XUAT_PHUT * 60 + 60 or not hmac.compare_digest(ky, _ky_xuat(du_an_id, han)):
        abort(404)
    da = get_db().execute("SELECT * FROM latex_du_an WHERE id = ? AND (xoa_luc IS NULL OR xoa_luc = '')", (du_an_id,)).fetchone()
    if da is None:
        abort(404)
    g.cache_control = "private, no-store"
    return send_file(_zip_du_an(da), mimetype="application/zip", as_attachment=True,
                     download_name=f"{_ten_tep(da['ten'], 'du-an')}.zip")


# --- API của trình soạn ---


def _json_tep(r):
    return {"id": r["id"], "duong_dan": r["duong_dan"], "la_chu": bool(r["la_chu"]), "kich_thuoc": r["kich_thuoc"],
            "phien_ban": r["phien_ban"]}


_CAY = {}  # du_an -> số tăng mỗi lần thêm, đổi tên, xoá file, để trình soạn biết mà tải lại cây.
_CAY_KHOA = threading.Lock()


def _cay_doi(du_an_id):
    with _CAY_KHOA:
        _CAY[du_an_id] = _CAY.get(du_an_id, 0) + 1


@app.get("/latex/api/<int:du_an_id>/cay")
def latex_api_cay(du_an_id):
    da, quyen = quyen_du_an(du_an_id)
    db = get_db()
    tep = [_json_tep(r) for r in db.execute("SELECT * FROM latex_tep WHERE du_an = ? ORDER BY duong_dan", (du_an_id,))]
    thanh_vien = [
        {"id": r["id"], "ten": r["ten_hien"], "ten_dang_nhap": r["ten_dang_nhap"], "quyen": r["quyen"]}
        for r in db.execute(
            "SELECT n.id, n.ten_hien, n.ten_dang_nhap, tv.quyen FROM latex_thanh_vien tv JOIN latex_nguoi n "
            "ON n.id = tv.nguoi WHERE tv.du_an = ? ORDER BY tv.them_luc", (du_an_id,))
    ]
    chu = db.execute("SELECT id, ten_hien, ten_dang_nhap FROM latex_nguoi WHERE id = ?", (da["chu"],)).fetchone()
    nguoi = nguoi_hien_tai()
    gh = gioi_han(nguoi) if nguoi is not None else du_lieu.MUC["co-ban"]
    return game_json({
        "du_an": {"id": da["id"], "ten": da["ten"], "trinh": da["trinh"], "tep_chinh": da["tep_chinh"],
                  "quyen": quyen, "chu": {"id": chu["id"], "ten": chu["ten_hien"], "ten_dang_nhap": chu["ten_dang_nhap"]},
                  "ma_xem": da["ma_xem"] if quyen == "chu" else "", "ma_sua": da["ma_sua"] if quyen == "chu" else ""},
        "tep": tep,
        "cay_phien": _CAY.get(du_an_id, 0),
        "thanh_vien": thanh_vien,
        "toi": {"id": nguoi["id"], "ten": nguoi["ten_hien"]} if nguoi is not None else None,
        "gioi_han": gh,
        "trinh_may": latex_dich.trinh_dang_co()[0],
    })


def _tep_cua(db, du_an_id, tep_id):
    row = db.execute("SELECT * FROM latex_tep WHERE id = ? AND du_an = ?", (tep_id, du_an_id)).fetchone()
    if not row:
        abort(game_json({"loi": "Không còn file này."}, 404))
    return row


@app.get("/latex/api/<int:du_an_id>/tep/<int:tep_id>")
def latex_api_tep(du_an_id, tep_id):
    quyen_du_an(du_an_id)
    r = _tep_cua(get_db(), du_an_id, tep_id)
    return game_json({**_json_tep(r), "noi_dung": r["noi_dung"] if r["la_chu"] else ""})


@app.get("/latex/api/<int:du_an_id>/tep/<int:tep_id>/tho")
def latex_api_tep_tho(du_an_id, tep_id):
    quyen_du_an(du_an_id)
    r = _tep_cua(get_db(), du_an_id, tep_id)
    g.csp_rieng = CSP_TEP
    g.cache_control = "private, no-cache"
    ten = Path(r["duong_dan"]).name
    if r["la_chu"]:
        return send_file(io.BytesIO(r["noi_dung"].encode()), mimetype="text/plain", as_attachment=True,
                         download_name=ten)
    kieu = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "pdf": "application/pdf",
            "bmp": "image/bmp"}.get(du_lieu.duoi(ten), "application/octet-stream")
    duong = THU_MUC_TEP / str(r["id"])
    if not duong.is_file():
        abort(404)
    return send_file(duong, mimetype=kieu, as_attachment=kieu == "application/octet-stream", download_name=ten,
                     conditional=True, max_age=0)


@app.get("/latex/api/<int:du_an_id>/tep/<int:tep_id>/buoc")
def latex_api_lay_buoc(du_an_id, tep_id):
    quyen_du_an(du_an_id)
    db = get_db()
    r = _tep_cua(db, du_an_id, tep_id)
    try:
        tu = int(request.args.get("tu", ""))
    except ValueError:
        return game_json({"tai_lai": True, "phien_ban": r["phien_ban"]})
    if tu == r["phien_ban"]:
        return game_json({"buoc": [], "phien_ban": r["phien_ban"]})
    if tu > r["phien_ban"] or tu < 0:
        return game_json({"tai_lai": True, "phien_ban": r["phien_ban"]})
    rows = db.execute("SELECT phien_ban, ma_may, buoc FROM latex_buoc WHERE tep = ? AND phien_ban > ? ORDER BY phien_ban",
                      (tep_id, tu)).fetchall()
    if len(rows) != r["phien_ban"] - tu:
        return game_json({"tai_lai": True, "phien_ban": r["phien_ban"]})
    return game_json({"buoc": [{"ma_may": x["ma_may"], "buoc": json.loads(x["buoc"])} for x in rows],
                      "phien_ban": r["phien_ban"]})


def _doi_binh_luan(db, tep_id, cac_buoc):
    rows = db.execute("SELECT id, tu, den FROM latex_binh_luan WHERE tep = ? AND cha IS NULL", (tep_id,)).fetchall()
    for row in rows:
        tu, den = row["tu"], row["den"]
        for buoc in cac_buoc:
            tu = du_lieu.doi_vi_tri(buoc, tu, 1)
            den = max(tu, du_lieu.doi_vi_tri(buoc, den, -1))
        if (tu, den) != (row["tu"], row["den"]):
            db.execute("UPDATE latex_binh_luan SET tu = ?, den = ? WHERE id = ?", (tu, den, row["id"]))


def _ghi_lich_su(db, r, noi_dung, nguoi_id, bat_buoc=False, nhan=""):
    if not bat_buoc:
        cuoi = db.execute("SELECT id, luc, nguoi, nhan FROM latex_lich_su WHERE tep = ? ORDER BY id DESC LIMIT 1",
                          (r["id"],)).fetchone()
        moi_day = (datetime.now(timezone.utc) - timedelta(minutes=LICH_SU_PHUT)).isoformat(timespec="seconds")
        # Cùng một người gõ liên tục: gộp vào bản gần nhất (trừ bản đã đặt tên), để lịch sử không dày đặc.
        if cuoi and cuoi["luc"] > moi_day and cuoi["nguoi"] == nguoi_id and not cuoi["nhan"]:
            db.execute("UPDATE latex_lich_su SET noi_dung = ?, luc = ? WHERE id = ?", (noi_dung, utc_now(), cuoi["id"]))
            return
    db.execute("INSERT INTO latex_lich_su (du_an, tep, duong_dan, noi_dung, nguoi, luc, nhan) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (r["du_an"], r["id"], r["duong_dan"], noi_dung, nguoi_id, utc_now(), nhan))
    so = db.execute("SELECT COUNT(*) FROM latex_lich_su WHERE tep = ?", (r["id"],)).fetchone()[0]
    if so > LICH_SU_GIU:
        db.execute("DELETE FROM latex_lich_su WHERE id IN (SELECT id FROM latex_lich_su WHERE tep = ? AND nhan = '' "
                   "ORDER BY id LIMIT ?)", (r["id"], so - LICH_SU_GIU))


def ap_vao_tep(db, r, cac_buoc, ma_may, nguoi_id):
    """Áp các bước vào file r (đã khoá bằng transaction), ghi bước, dời bình luận, ghi lịch sử. Trả phiên bản mới."""
    chu = r["noi_dung"]
    for buoc in cac_buoc:
        chu = du_lieu.ap_buoc(chu, buoc)
    if len(chu.encode()) > du_lieu.TEP_CHU_TOI_DA:
        raise du_lieu.BuocLoi("file quá lớn")
    pb = r["phien_ban"]
    for buoc in cac_buoc:
        pb += 1
        db.execute("INSERT INTO latex_buoc (tep, phien_ban, ma_may, buoc) VALUES (?, ?, ?, ?)",
                   (r["id"], pb, ma_may, json.dumps(buoc, ensure_ascii=False, separators=(",", ":"))))
    db.execute("DELETE FROM latex_buoc WHERE tep = ? AND phien_ban <= ?", (r["id"], pb - BUOC_GIU))
    db.execute("UPDATE latex_tep SET noi_dung = ?, phien_ban = ?, kich_thuoc = ?, sua = ?, nguoi_sua = ? WHERE id = ?",
               (chu, pb, len(chu.encode()), utc_now(), nguoi_id, r["id"]))
    db.execute("UPDATE latex_du_an SET sua = ? WHERE id = ?", (utc_now(), r["du_an"]))
    _doi_binh_luan(db, r["id"], cac_buoc)
    _ghi_lich_su(db, r, chu, nguoi_id)
    return pb


@app.post("/latex/api/<int:du_an_id>/tep/<int:tep_id>/day")
def latex_api_day_buoc(du_an_id, tep_id):
    quyen_du_an(du_an_id, "sua")
    nguoi = nguoi_hien_tai()
    try:
        phien_ban = int(request.form.get("phien_ban", ""))
        cac = json.loads(request.form.get("buoc", "[]"))
        assert isinstance(cac, list) and 0 < len(cac) <= BUOC_MOT_LAN
        ma_may = str(cac[0].get("ma_may", ""))[:40]
        cac_buoc = [x["buoc"] for x in cac]
    except (ValueError, AssertionError, KeyError, TypeError, AttributeError):
        return game_json({"loi": "Bước sửa không hợp lệ."}, 400)
    with transaction() as db:
        r = _tep_cua(db, du_an_id, tep_id)
        if not r["la_chu"]:
            return game_json({"loi": "File này không sửa được bằng chữ."}, 400)
        if r["phien_ban"] != phien_ban:
            return game_json({"lech": True, "phien_ban": r["phien_ban"]}, 409)
        try:
            pb = ap_vao_tep(db, r, cac_buoc, ma_may, nguoi["id"])
        except du_lieu.BuocLoi as loi:
            return game_json({"loi": f"Bước sửa không khớp ({loi}). Trình soạn sẽ tải lại file.", "tai_lai": True}, 400)
    return game_json({"ok": True, "phien_ban": pb})


def _kiem_dung_luong(db, da, them_byte):
    chu = db.execute("SELECT * FROM latex_nguoi WHERE id = ?", (da["chu"],)).fetchone()
    tong = db.execute("SELECT COALESCE(SUM(t.kich_thuoc), 0) FROM latex_tep t JOIN latex_du_an d ON d.id = t.du_an "
                      "WHERE d.chu = ?", (da["chu"],)).fetchone()[0]
    if tong + them_byte > gioi_han(chu)["mb"] * 1048576:
        return f"Đã hết dung lượng của chủ dự án ({gioi_han(chu)['mb']} MB)."
    if db.execute("SELECT COUNT(*) FROM latex_tep WHERE du_an = ?", (da["id"],)).fetchone()[0] >= du_lieu.SO_TEP_TOI_DA:
        return f"Mỗi dự án tối đa {du_lieu.SO_TEP_TOI_DA} file."
    return ""


@app.post("/latex/api/<int:du_an_id>/tep/moi")
def latex_api_tep_moi(du_an_id):
    da, _ = quyen_du_an(du_an_id, "sua")
    duong = du_lieu.sach_duong_dan(request.form.get("duong_dan", ""))
    if not duong or not du_lieu.la_tep_chu(duong):
        return game_json({"loi": "Tên file chưa hợp lệ. Dùng chữ, số, dấu gạch, và đuôi như .tex, .bib."}, 400)
    with transaction() as db:
        if db.execute("SELECT 1 FROM latex_tep WHERE du_an = ? AND duong_dan = ?", (du_an_id, duong)).fetchone():
            return game_json({"loi": "Đã có file cùng tên."}, 400)
        loi = _kiem_dung_luong(db, da, 0)
        if loi:
            return game_json({"loi": loi}, 400)
        tep_id = _them_tep(db, du_an_id, duong, "", nguoi_id=nguoi_hien_tai()["id"])
    _cay_doi(du_an_id)
    return game_json({"ok": True, "id": tep_id})


DOI_DANG = re.compile(r"10\.\d{4,9}/\S{1,180}")
DOI_NGUON = ("https://api.crossref.org/works/{doi}/transform/application/x-bibtex",
             "https://data.crosscite.org/application/x-bibtex/{doi}")
BIB_TOI_DA = 20_000


def lay_bibtex(doi):
    """Hỏi Crossref, rồi DataCite (qua crosscite), lấy mục BibTeX của một DOI. Chỉ gọi hai địa chỉ cố định này."""
    from urllib.parse import quote
    for mau in DOI_NGUON:
        try:
            body, _ = nguon_ngoai.get_raw(mau.format(doi=quote(doi, safe="/")),
                                          {"Accept": "application/x-bibtex"}, timeout=8, limit=BIB_TOI_DA)
        except Exception:
            continue
        chu = body.decode("utf-8", "replace").strip()
        if re.match(r"@\w+\s*\{\s*[^,\s{}]+\s*,", chu):
            return chu
    return ""


def _chuan_doi(vao):
    vao = (vao or "").strip()
    vao = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", vao, flags=re.IGNORECASE)
    return vao if DOI_DANG.fullmatch(vao) else ""


def tim_bai_crossref(cau):
    """Tìm bài theo tên, tác giả trên Crossref (hơn 150 triệu bài có DOI thật). Trả tối đa 8 bài gọn."""
    from urllib.parse import urlencode
    url = "https://api.crossref.org/works?" + urlencode({
        "query.bibliographic": cau, "rows": 8, "select": "DOI,title,author,issued,container-title,type"})
    try:
        body, _ = nguon_ngoai.get_raw(url, {"Accept": "application/json"}, timeout=8, limit=400_000)
        cac = json.loads(body)["message"]["items"]
    except Exception:
        return None
    ra = []
    for x in cac:
        doi = str(x.get("DOI") or "")
        if not DOI_DANG.fullmatch(doi):
            continue
        tac_gia = [" ".join(filter(None, [a.get("family") or a.get("name") or ""])) for a in (x.get("author") or [])[:3]]
        nam = ((x.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        ra.append({"doi": doi, "ten": clean_text(" ".join(x.get("title") or ["(không tên)"]))[:300],
                   "tac_gia": ", ".join(t for t in tac_gia if t)[:200] + (" và cộng sự" if len(x.get("author") or []) > 3 else ""),
                   "nam": nam if isinstance(nam, int) else None,
                   "noi": clean_text(" ".join(x.get("container-title") or []))[:200]})
    return ra


@app.post("/latex/api/<int:du_an_id>/tim-bai")
def latex_api_tim_bai(du_an_id):
    quyen_du_an(du_an_id, "sua")
    cau = clean_text(request.form.get("q", ""))[:200].strip()
    if len(cau) < 3:
        return game_json({"loi": "Gõ ít nhất 3 chữ của tên bài hay tác giả."}, 400)
    if not take_slot("latex-tim-bai", [(30, 3600), (100, 86400)]):
        return game_json({"loi": "Bạn đã tìm nhiều quá, thử lại sau nhé."}, 429)
    ra = tim_bai_crossref(cau)
    if ra is None:
        return game_json({"loi": "Chưa hỏi được Crossref, thử lại sau nhé."}, 502)
    return game_json({"bai": ra})


@app.post("/latex/api/<int:du_an_id>/doi")
def latex_api_doi(du_an_id):
    """Thêm tài liệu tham khảo từ DOI vào file .bib của dự án (tạo tai-lieu.bib nếu chưa có)."""
    da, _ = quyen_du_an(du_an_id, "sua")
    doi = _chuan_doi(request.form.get("doi", ""))
    if not doi:
        return game_json({"loi": "DOI chưa đúng dạng, ví dụ 10.2307/2325486."}, 400)
    if not take_slot("latex-doi", [(20, 3600), (60, 86400)]):
        return game_json({"loi": "Bạn đã thêm nhiều DOI quá, thử lại sau nhé."}, 429)
    bib = lay_bibtex(doi)
    if not bib:
        return game_json({"loi": "Không tìm được thông tin cho DOI này. Kiểm tra lại số DOI nhé."}, 404)
    khoa = re.match(r"@\w+\s*\{\s*([^,\s{}]+)", bib).group(1)
    nguoi = nguoi_hien_tai()
    with transaction() as db:
        r = db.execute("SELECT * FROM latex_tep WHERE du_an = ? AND la_chu = 1 AND lower(duong_dan) LIKE '%.bib' "
                       "ORDER BY duong_dan LIMIT 1", (du_an_id,)).fetchone()
        if r is None:
            loi = _kiem_dung_luong(db, da, len(bib.encode()))
            if loi:
                return game_json({"loi": loi}, 400)
            tep_id = _them_tep(db, du_an_id, "tai-lieu.bib", "", nguoi_id=nguoi["id"])
            r = db.execute("SELECT * FROM latex_tep WHERE id = ?", (tep_id,)).fetchone()
        if re.search(r"@\w+\s*\{\s*" + re.escape(khoa) + r"\s*,", r["noi_dung"]):
            return game_json({"ok": True, "da_co": True, "khoa": khoa, "tep": r["duong_dan"], "tep_id": r["id"]})
        loi = _kiem_dung_luong(db, da, len(bib.encode()))
        if loi:
            return game_json({"loi": loi}, 400)
        cu = r["noi_dung"]
        them = ("" if not cu or cu.endswith("\n\n") else ("\n" if cu.endswith("\n") else "\n\n")) + bib + "\n"
        do_dai = du_lieu.do_dai(cu)
        buoc = ([do_dai] if do_dai else []) + [[0, *them.split("\n")]]
        try:
            ap_vao_tep(db, r, [buoc], "may-chu-doi", nguoi["id"])
        except du_lieu.BuocLoi as loi:
            return game_json({"loi": f"Không ghi được vào {r['duong_dan']} ({loi})."}, 400)
    _cay_doi(du_an_id)
    return game_json({"ok": True, "da_co": False, "khoa": khoa, "tep": r["duong_dan"], "tep_id": r["id"]})


@app.post("/latex/api/<int:du_an_id>/tep/<int:tep_id>/doi-ten")
def latex_api_doi_ten(du_an_id, tep_id):
    da, _ = quyen_du_an(du_an_id, "sua")
    duong = du_lieu.sach_duong_dan(request.form.get("duong_dan", ""))
    with transaction() as db:
        r = _tep_cua(db, du_an_id, tep_id)
        if not duong or du_lieu.la_tep_chu(duong) != bool(r["la_chu"]):
            return game_json({"loi": "Tên mới chưa hợp lệ (giữ đúng loại file)."}, 400)
        if duong != r["duong_dan"] and db.execute("SELECT 1 FROM latex_tep WHERE du_an = ? AND duong_dan = ?",
                                                  (du_an_id, duong)).fetchone():
            return game_json({"loi": "Đã có file cùng tên."}, 400)
        db.execute("UPDATE latex_tep SET duong_dan = ? WHERE id = ?", (duong, tep_id))
        if da["tep_chinh"] == r["duong_dan"]:
            db.execute("UPDATE latex_du_an SET tep_chinh = ? WHERE id = ?", (duong, du_an_id))
    _cay_doi(du_an_id)
    return game_json({"ok": True})


@app.post("/latex/api/<int:du_an_id>/thu-muc/doi-ten")
def latex_api_doi_ten_thu_muc(du_an_id):
    da, _ = quyen_du_an(du_an_id, "sua")
    cu = du_lieu.sach_duong_dan(request.form.get("cu", "") + "/x.tex")
    moi = du_lieu.sach_duong_dan(request.form.get("moi", "") + "/x.tex")
    if not cu or not moi:
        return game_json({"loi": "Tên thư mục chưa hợp lệ."}, 400)
    cu, moi = cu[:-6], moi[:-6]
    with transaction() as db:
        rows = db.execute("SELECT id, duong_dan FROM latex_tep WHERE du_an = ? AND duong_dan LIKE ? ESCAPE '\\'",
                          (du_an_id, cu.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%")).fetchall()
        for r in rows:
            moi_duong = moi + r["duong_dan"][len(cu):]
            if db.execute("SELECT 1 FROM latex_tep WHERE du_an = ? AND duong_dan = ?", (du_an_id, moi_duong)).fetchone():
                return game_json({"loi": "Thư mục mới trùng file đã có."}, 400)
            db.execute("UPDATE latex_tep SET duong_dan = ? WHERE id = ?", (moi_duong, r["id"]))
            if da["tep_chinh"] == r["duong_dan"]:
                db.execute("UPDATE latex_du_an SET tep_chinh = ? WHERE id = ?", (moi_duong, du_an_id))
    _cay_doi(du_an_id)
    return game_json({"ok": True})


@app.post("/latex/api/<int:du_an_id>/tep/<int:tep_id>/xoa")
def latex_api_xoa_tep(du_an_id, tep_id):
    quyen_du_an(du_an_id, "sua")
    with transaction() as db:
        r = _tep_cua(db, du_an_id, tep_id)
        db.execute("DELETE FROM latex_tep WHERE id = ?", (tep_id,))
        db.execute("DELETE FROM latex_buoc WHERE tep = ?", (tep_id,))
        db.execute("DELETE FROM latex_binh_luan WHERE tep = ?", (tep_id,))
        if r["la_chu"]:
            # Giữ một bản trong lịch sử, lỡ tay xoá thì còn lấy lại được.
            _ghi_lich_su(db, r, r["noi_dung"], nguoi_hien_tai()["id"], bat_buoc=True, nhan="Trước khi xoá file")
        (THU_MUC_TEP / str(tep_id)).unlink(missing_ok=True)
    _cay_doi(du_an_id)
    return game_json({"ok": True})


@app.post("/latex/api/<int:du_an_id>/tai-len")
def latex_api_tai_len(du_an_id):
    da, _ = quyen_du_an(du_an_id, "sua")
    nguoi = nguoi_hien_tai()
    thu_muc = request.form.get("thu_muc", "").strip("/")
    da_them, duong_them = [], []
    for tep in request.files.getlist("tep")[:50]:
        ten = (tep.filename or "").replace("\\", "/").split("/")[-1]
        duong = du_lieu.sach_duong_dan(f"{thu_muc}/{ten}" if thu_muc else ten)
        if not duong:
            return game_json({"loi": f"Tên file {ten[:60]} chưa hợp lệ hoặc loại file không được nhận."}, 400)
        data = tep.read(du_lieu.TEP_TOI_DA + 1)
        if len(data) > du_lieu.TEP_TOI_DA:
            return game_json({"loi": f"{ten[:60]} lớn quá {du_lieu.TEP_TOI_DA // 1048576} MB."}, 400)
        la_chu = du_lieu.la_tep_chu(duong)
        if la_chu:
            if len(data) > du_lieu.TEP_CHU_TOI_DA:
                return game_json({"loi": f"File chữ {ten[:60]} lớn quá 2 MB."}, 400)
            try:
                chu = data.decode("utf-8")
            except UnicodeDecodeError:
                chu = data.decode("latin-1")
            chu = chu.replace("\r\n", "\n").replace("\r", "\n")
        with transaction() as db:
            cu = db.execute("SELECT * FROM latex_tep WHERE du_an = ? AND duong_dan = ?", (du_an_id, duong)).fetchone()
            loi = _kiem_dung_luong(db, da, len(data) - (cu["kich_thuoc"] if cu else 0) if cu else len(data))
            if loi and not (cu and loi.startswith("Mỗi dự án")):
                return game_json({"loi": loi}, 400)
            if cu and cu["la_chu"] and la_chu:
                ap_vao_tep(db, cu, [du_lieu.buoc_thay_het(cu["noi_dung"], chu)], "tai-len", nguoi["id"])
                tep_id = cu["id"]
            elif cu and not cu["la_chu"] and not la_chu:
                (THU_MUC_TEP / str(cu["id"])).write_bytes(data)
                db.execute("UPDATE latex_tep SET kich_thuoc = ?, sua = ?, nguoi_sua = ? WHERE id = ?",
                           (len(data), utc_now(), nguoi["id"], cu["id"]))
                tep_id = cu["id"]
            elif cu:
                return game_json({"loi": f"Đã có {duong} khác loại. Đổi tên rồi tải lên lại."}, 400)
            else:
                tep_id = _them_tep(db, du_an_id, duong, chu if la_chu else None, None if la_chu else data, nguoi["id"])
        da_them.append(tep_id)
        duong_them.append(duong)
    _cay_doi(du_an_id)
    return game_json({"ok": True, "id": da_them, "duong": duong_them})


@app.post("/latex/api/<int:du_an_id>/cai-dat")
def latex_api_cai_dat(du_an_id):
    da, quyen = quyen_du_an(du_an_id, "sua")
    trinh = request.form.get("trinh", da["trinh"])
    chinh = du_lieu.sach_duong_dan(request.form.get("tep_chinh", da["tep_chinh"]))
    if trinh not in latex_dich.TRINH_BIEN:
        return game_json({"loi": "Bộ dịch không hợp lệ."}, 400)
    if trinh == "lualatex" and trinh != da["trinh"] and not latex_dich.cho_lua():
        return game_json({"loi": "LuaLaTeX đang tạm tắt trên máy chủ vì lý do an toàn. Dùng XeLaTeX nhé."}, 400)
    with transaction() as db:
        if not chinh or not chinh.endswith(".tex") or not db.execute(
                "SELECT 1 FROM latex_tep WHERE du_an = ? AND duong_dan = ?", (du_an_id, chinh)).fetchone():
            return game_json({"loi": "File chính phải là một file .tex trong dự án."}, 400)
        db.execute("UPDATE latex_du_an SET trinh = ?, tep_chinh = ? WHERE id = ?", (trinh, chinh, du_an_id))
        if quyen == "chu" and request.form.get("ten"):
            db.execute("UPDATE latex_du_an SET ten = ? WHERE id = ?", (_ten_du_an(request.form.get("ten")), du_an_id))
    _cay_doi(du_an_id)
    return game_json({"ok": True})


@app.post("/latex/api/<int:du_an_id>/chia-se")
def latex_api_chia_se(du_an_id):
    quyen_du_an(du_an_id, "chu")
    viec = request.form.get("viec", "")
    with transaction() as db:
        if viec == "them":
            ten = request.form.get("ten_dang_nhap", "").strip().lower().lstrip("@")
            quyen = request.form.get("quyen", "sua")
            if quyen not in ("sua", "xem"):
                abort(400)
            ai = db.execute("SELECT id, muc FROM latex_nguoi WHERE ten_dang_nhap = ?", (ten,)).fetchone()
            if not ai:
                return game_json({"loi": "Không có ai dùng tên đăng nhập này. Bạn của bạn cần tạo tài khoản trước."}, 400)
            if ai["id"] == nguoi_hien_tai()["id"]:
                return game_json({"loi": "Đó là chính bạn."}, 400)
            if db.execute("SELECT COUNT(*) FROM latex_thanh_vien WHERE du_an = ?", (du_an_id,)).fetchone()[0] >= 30:
                return game_json({"loi": "Mỗi dự án tối đa 30 người."}, 400)
            db.execute("INSERT INTO latex_thanh_vien (du_an, nguoi, quyen, them_luc) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT (du_an, nguoi) DO UPDATE SET quyen = excluded.quyen",
                       (du_an_id, ai["id"], quyen, utc_now()))
        elif viec == "xoa":
            db.execute("DELETE FROM latex_thanh_vien WHERE du_an = ? AND nguoi = ?",
                       (du_an_id, request.form.get("nguoi", type=int)))
        elif viec in ("link-xem", "link-sua"):
            cot = "ma_xem" if viec == "link-xem" else "ma_sua"
            ma = secrets.token_urlsafe(18) if request.form.get("bat") == "1" else ""
            db.execute(f"UPDATE latex_du_an SET {cot} = ? WHERE id = ?", (ma, du_an_id))
        else:
            abort(400)
    _cay_doi(du_an_id)
    return game_json({"ok": True})


# --- Có mặt, trò chuyện, bình luận ---

_CO_MAT = {}  # du_an -> {ma_may: {...}}
_CO_MAT_KHOA = threading.Lock()


def _mau(nguoi_id):
    return MAU_NGUOI[(nguoi_id or 0) % len(MAU_NGUOI)]


@app.post("/latex/api/<int:du_an_id>/nhip")
def latex_api_nhip(du_an_id):
    """Trình soạn gọi vài giây một lần: báo mình đang ở file nào, con trỏ ở đâu; nhận lại ai đang mở, có gì mới."""
    _, quyen = quyen_du_an(du_an_id)
    nguoi = nguoi_hien_tai()
    ma_may = request.form.get("ma_may", "")[:40]
    bay_gio = _bay_gio()
    with _CO_MAT_KHOA:
        phong = _CO_MAT.setdefault(du_an_id, {})
        for k in [k for k, v in phong.items() if bay_gio - v["luc"] > 20]:
            del phong[k]
        if ma_may and nguoi is not None:
            try:
                chon = [int(x) for x in request.form.get("chon", "").split(",")[:2]]
            except ValueError:
                chon = []
            phong[ma_may] = {"ma_may": ma_may, "nguoi": nguoi["id"], "ten": nguoi["ten_hien"], "mau": _mau(nguoi["id"]),
                             "tep": request.form.get("tep", type=int), "chon": chon, "luc": bay_gio}
        khac = [{k: v for k, v in x.items() if k != "luc"} for m, x in phong.items() if m != ma_may]
    db = get_db()
    tin_cuoi = db.execute("SELECT COALESCE(MAX(id), 0) FROM latex_tro_chuyen WHERE du_an = ?", (du_an_id,)).fetchone()[0]
    bl_cuoi = db.execute("SELECT COALESCE(MAX(id), 0) || ':' || COUNT(*) || ':' || COALESCE(SUM(xong), 0) || ':' || "
                         "COALESCE(SUM(tu + den), 0) FROM latex_binh_luan WHERE du_an = ?", (du_an_id,)).fetchone()[0]
    viec = _VIEC.get(du_an_id) or {}
    return game_json({"nguoi": khac, "tin_cuoi": tin_cuoi, "binh_luan": bl_cuoi, "cay_phien": _CAY.get(du_an_id, 0),
                      "dich_so": viec.get("so", 0), "dang_dich": viec.get("trang_thai") in ("cho", "chay"),
                      "quyen": quyen})


@app.route("/latex/api/<int:du_an_id>/tro-chuyen", methods=["GET", "POST"])
def latex_api_tro_chuyen(du_an_id):
    quyen_du_an(du_an_id, "sua" if request.method == "POST" else "xem")
    db = get_db()
    if request.method == "POST":
        noi_dung = clean_text(request.form.get("noi_dung", "")).strip()
        if not noi_dung or len(noi_dung) > TIN_TOI_DA:
            return game_json({"loi": "Tin trống hoặc dài quá."}, 400)
        if not take_slot("latex-tro-chuyen", ((20, 60), (300, 3600))):
            return game_json({"loi": "Bạn nhắn hơi nhanh."}, 429)
        with transaction() as db:
            db.execute("INSERT INTO latex_tro_chuyen (du_an, nguoi, noi_dung, luc) VALUES (?, ?, ?, ?)",
                       (du_an_id, nguoi_hien_tai()["id"], noi_dung, utc_now()))
            db.execute("DELETE FROM latex_tro_chuyen WHERE du_an = ? AND id <= (SELECT MAX(id) - 1000 FROM "
                       "latex_tro_chuyen WHERE du_an = ?)", (du_an_id, du_an_id))
        da_bao = bao_nguoi_duoc_nhac(du_an_id, nguoi_hien_tai(), noi_dung, "trò chuyện", "tro-chuyen")
    sau = request.args.get("sau", "0")
    sau = int(sau) if sau.isdigit() else 0
    rows = db.execute("SELECT t.id, t.noi_dung, t.luc, n.id AS nguoi, n.ten_hien FROM latex_tro_chuyen t JOIN latex_nguoi n "
                      "ON n.id = t.nguoi WHERE t.du_an = ? AND t.id > ? ORDER BY t.id DESC LIMIT 200",
                      (du_an_id, sau)).fetchall()
    return game_json({"tin": [{"id": r["id"], "noi_dung": r["noi_dung"], "luc": r["luc"], "nguoi": r["nguoi"],
                               "ten": r["ten_hien"], "mau": _mau(r["nguoi"])} for r in reversed(rows)],
                      **({"da_bao": da_bao} if request.method == "POST" else {})})


@app.route("/latex/api/<int:du_an_id>/binh-luan", methods=["GET", "POST"])
def latex_api_binh_luan(du_an_id):
    quyen_du_an(du_an_id, "sua" if request.method == "POST" else "xem")
    db = get_db()
    if request.method == "POST":
        nguoi = nguoi_hien_tai()
        noi_dung = clean_text(request.form.get("noi_dung", "")).strip()
        if not noi_dung or len(noi_dung) > TIN_TOI_DA:
            return game_json({"loi": "Bình luận trống hoặc dài quá."}, 400)
        if not take_slot("latex-binh-luan", ((20, 60), (300, 3600))):
            return game_json({"loi": "Bạn gửi hơi nhanh."}, 429)
        cha = request.form.get("cha", type=int)
        with transaction() as db:
            if cha:
                goc = db.execute("SELECT * FROM latex_binh_luan WHERE id = ? AND du_an = ? AND cha IS NULL",
                                 (cha, du_an_id)).fetchone()
                if not goc:
                    return game_json({"loi": "Không còn bình luận này."}, 404)
                db.execute("INSERT INTO latex_binh_luan (du_an, tep, tu, den, nguoi, noi_dung, luc, cha) "
                           "VALUES (?, ?, 0, 0, ?, ?, ?, ?)", (du_an_id, goc["tep"], nguoi["id"], noi_dung, utc_now(), cha))
            else:
                r = _tep_cua(db, du_an_id, request.form.get("tep", type=int) or 0)
                tu, den = request.form.get("tu", type=int) or 0, request.form.get("den", type=int) or 0
                dai = du_lieu.do_dai(r["noi_dung"])
                if not 0 <= tu <= den <= dai:
                    return game_json({"loi": "Vùng chọn không hợp lệ."}, 400)
                trich = clean_text(request.form.get("trich", ""))[:300]
                db.execute("INSERT INTO latex_binh_luan (du_an, tep, tu, den, trich, nguoi, noi_dung, luc) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (du_an_id, r["id"], tu, den, trich, nguoi["id"], noi_dung,
                                                                utc_now()))
        da_bao = bao_nguoi_duoc_nhac(du_an_id, nguoi, noi_dung, "bình luận", "binh-luan")
    rows = db.execute("SELECT b.*, n.ten_hien FROM latex_binh_luan b JOIN latex_nguoi n ON n.id = b.nguoi "
                      "WHERE b.du_an = ? ORDER BY b.id", (du_an_id,)).fetchall()
    return game_json({"binh_luan": [{"id": r["id"], "tep": r["tep"], "tu": r["tu"], "den": r["den"], "trich": r["trich"],
                                     "nguoi": r["nguoi"], "ten": r["ten_hien"], "mau": _mau(r["nguoi"]),
                                     "noi_dung": r["noi_dung"], "luc": r["luc"], "cha": r["cha"], "xong": bool(r["xong"])}
                                    for r in rows], **({"da_bao": da_bao} if request.method == "POST" else {})})


@app.post("/latex/api/<int:du_an_id>/binh-luan/<int:bl_id>/<viec>")
def latex_api_binh_luan_viec(du_an_id, bl_id, viec):
    _, quyen = quyen_du_an(du_an_id, "sua")
    nguoi = nguoi_hien_tai()
    with transaction() as db:
        r = db.execute("SELECT * FROM latex_binh_luan WHERE id = ? AND du_an = ?", (bl_id, du_an_id)).fetchone()
        if not r:
            return game_json({"loi": "Không còn bình luận này."}, 404)
        if viec == "xong":
            db.execute("UPDATE latex_binh_luan SET xong = 1 - xong WHERE id = ?", (bl_id,))
        elif viec == "xoa":
            if r["nguoi"] != nguoi["id"] and quyen != "chu":
                return game_json({"loi": "Chỉ người viết hoặc chủ dự án được xoá."}, 403)
            db.execute("DELETE FROM latex_binh_luan WHERE id = ? OR cha = ?", (bl_id, bl_id))
        else:
            abort(404)
    return game_json({"ok": True})


# --- Lịch sử ---


@app.get("/latex/api/<int:du_an_id>/lich-su")
def latex_api_lich_su(du_an_id):
    quyen_du_an(du_an_id)
    tep_id = request.args.get("tep", type=int)
    db = get_db()
    sql = ("SELECT l.id, l.tep, l.duong_dan, l.luc, l.nhan, length(l.noi_dung) AS dai, n.ten_hien, l.nguoi "
           "FROM latex_lich_su l LEFT JOIN latex_nguoi n ON n.id = l.nguoi WHERE l.du_an = ?")
    gia_tri = [du_an_id]
    if tep_id:
        sql += " AND l.tep = ?"
        gia_tri.append(tep_id)
    rows = db.execute(sql + " ORDER BY l.id DESC LIMIT 300", gia_tri).fetchall()
    return game_json({"lich_su": [{"id": r["id"], "tep": r["tep"], "duong_dan": r["duong_dan"], "luc": r["luc"],
                                   "nhan": r["nhan"], "dai": r["dai"], "ten": r["ten_hien"] or "", "mau": _mau(r["nguoi"])}
                                  for r in rows]})


def so_sanh(cu, moi):
    """Danh sách dòng [loai, chữ] với loai: " " giống, "-" chỉ có ở cũ, "+" chỉ có ở mới. Bỏ bớt đoạn giống dài."""
    a, b = cu.split("\n"), moi.split("\n")
    ra = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            khuc = a[i1:i2]
            if len(khuc) > 6:
                ra += [[" ", x] for x in khuc[:3]] + [["~", f"{len(khuc) - 6} dòng giống nhau"]] + [[" ", x] for x in khuc[-3:]]
            else:
                ra += [[" ", x] for x in khuc]
        else:
            ra += [["-", x] for x in a[i1:i2]] + [["+", x] for x in b[j1:j2]]
    return ra[:5000]


@app.get("/latex/api/<int:du_an_id>/lich-su/<int:ls_id>")
def latex_api_mot_lich_su(du_an_id, ls_id):
    quyen_du_an(du_an_id)
    db = get_db()
    r = db.execute("SELECT * FROM latex_lich_su WHERE id = ? AND du_an = ?", (ls_id, du_an_id)).fetchone()
    if not r:
        return game_json({"loi": "Không còn bản này."}, 404)
    truoc = db.execute("SELECT noi_dung FROM latex_lich_su WHERE tep = ? AND id < ? ORDER BY id DESC LIMIT 1",
                       (r["tep"], ls_id)).fetchone()
    return game_json({"id": r["id"], "tep": r["tep"], "duong_dan": r["duong_dan"], "luc": r["luc"],
                      "noi_dung": r["noi_dung"], "khac": so_sanh(truoc["noi_dung"] if truoc else "", r["noi_dung"])})


@app.post("/latex/api/<int:du_an_id>/lich-su/<int:ls_id>/khoi-phuc")
def latex_api_khoi_phuc(du_an_id, ls_id):
    da, _ = quyen_du_an(du_an_id, "sua")
    nguoi = nguoi_hien_tai()
    with transaction() as db:
        r = db.execute("SELECT * FROM latex_lich_su WHERE id = ? AND du_an = ?", (ls_id, du_an_id)).fetchone()
        if not r:
            return game_json({"loi": "Không còn bản này."}, 404)
        tep = db.execute("SELECT * FROM latex_tep WHERE id = ? AND du_an = ?", (r["tep"], du_an_id)).fetchone()
        if tep is None:
            duong = r["duong_dan"]
            if db.execute("SELECT 1 FROM latex_tep WHERE du_an = ? AND duong_dan = ?", (du_an_id, duong)).fetchone():
                duong = du_lieu.sach_duong_dan(duong.rsplit(".", 1)[0] + "-khoi-phuc." + du_lieu.duoi(duong)) or duong
            tep_id = _them_tep(db, du_an_id, duong, r["noi_dung"], nguoi_id=nguoi["id"])
            db.execute("UPDATE latex_lich_su SET tep = ? WHERE tep = ?", (tep_id, r["tep"]))
            _cay_doi(du_an_id)
            return game_json({"ok": True, "tep": tep_id})
        _ghi_lich_su(db, tep, tep["noi_dung"], nguoi["id"], bat_buoc=True, nhan="Trước khi khôi phục")
        ap_vao_tep(db, tep, [du_lieu.buoc_thay_het(tep["noi_dung"], r["noi_dung"])], "khoi-phuc", nguoi["id"])
    return game_json({"ok": True, "tep": r["tep"]})


@app.post("/latex/api/<int:du_an_id>/lich-su/dat-ten")
def latex_api_dat_ten(du_an_id):
    quyen_du_an(du_an_id, "sua")
    nhan = clean_text(request.form.get("nhan", "")).strip()[:80]
    if not nhan:
        return game_json({"loi": "Đặt tên cho phiên bản này nhé."}, 400)
    with transaction() as db:
        for r in db.execute("SELECT * FROM latex_tep WHERE du_an = ? AND la_chu = 1", (du_an_id,)).fetchall():
            _ghi_lich_su(db, r, r["noi_dung"], nguoi_hien_tai()["id"], bat_buoc=True, nhan=nhan)
    return game_json({"ok": True})


# --- Dịch ---

_VIEC = {}  # du_an -> {trang_thai: cho|chay|xong, so, ket_qua, tien_trinh, bat_dau}
_VIEC_KHOA = threading.Lock()
_CHO_DICH = threading.BoundedSemaphore(max(1, int(os.environ.get("TEX_SONG_SONG", "1") or 1)))


def _ghi_moi(duong, du_lieu_ghi):
    """Ghi file mới, không đi theo liên kết: xoá tên cũ (dù là liên kết tượng trưng hay liên kết cứng) rồi tạo lại."""
    if isinstance(du_lieu_ghi, str):
        du_lieu_ghi = du_lieu_ghi.encode("utf-8")
    try:
        os.unlink(duong)
    except FileNotFoundError:
        pass
    fd = os.open(duong, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(du_lieu_ghi)


def _doc_an_toan(duong):
    """Đọc file thường trong thư mục dịch; liên kết hay file có liên kết cứng thì coi như không có."""
    if not latex_dich.la_tep_thuong(duong):
        return ""
    try:
        fd = os.open(duong, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return ""
    with os.fdopen(fd, "rb") as f:
        if os.fstat(f.fileno()).st_nlink != 1:
            return ""
        return f.read(latex_dich.LOG_TOI_DA).decode("utf-8", "replace")


def _ghi_thu_muc_dich(thu_muc, cac_tep):
    """Đặt các file của dự án vào thư mục dịch: chỉ ghi file đổi, xoá file nguồn cũ không còn trong dự án.
    Giữ lại .aux, .toc, .bbl... của lần trước để dịch nhanh hơn."""
    thu_muc.mkdir(parents=True, exist_ok=True)
    latex_dich.don_lien_ket(thu_muc)
    so_tay = thu_muc / ".nguon.json"
    try:
        cu = json.loads(_doc_an_toan(so_tay) or "{}")
    except (OSError, ValueError):
        cu = {}
    goc = thu_muc.resolve()
    moi = {}
    for duong_dan, noi_dung in cac_tep.items():
        dich = (thu_muc / duong_dan)
        if goc not in dich.resolve().parents:
            continue
        dau = hashlib.sha256(noi_dung if isinstance(noi_dung, bytes) else noi_dung.encode()).hexdigest()
        moi[duong_dan] = dau
        if cu.get(duong_dan) == dau and latex_dich.la_tep_thuong(dich):
            continue
        dich.parent.mkdir(parents=True, exist_ok=True)
        if dich.is_symlink() or dich.is_dir():
            if dich.is_dir() and not dich.is_symlink():
                shutil.rmtree(dich)
            else:
                dich.unlink()
        _ghi_moi(dich, noi_dung)
    for duong_dan in set(cu) - set(moi):
        dich = thu_muc / duong_dan
        if goc in dich.resolve().parents and (dich.is_file() or dich.is_symlink()):
            dich.unlink()
    _ghi_moi(so_tay, json.dumps(moi))


def _chay_dich(du_an_id, nguoi_id, cac_tep, tep_chinh, trinh, giay, so, tu_dong=0):
    thu_muc = THU_MUC_DICH / str(du_an_id)
    ket_qua = {"ok": False, "loi": [], "giay": 0, "so": so}
    bat_dau = time.time()
    try:
        with _CHO_DICH:
            with _VIEC_KHOA:
                _VIEC[du_an_id]["trang_thai"] = "chay"
            _ghi_thu_muc_dich(thu_muc, cac_tep)

            def khi_bat_dau(tt):
                with _VIEC_KHOA:
                    _VIEC[du_an_id]["tien_trinh"] = tt

            kq = latex_dich.dich(thu_muc, tep_chinh, trinh, giay=giay, khi_bat_dau=khi_bat_dau)
            dung = _VIEC.get(du_an_id, {}).get("dung")
            ket_qua["giay"] = kq["giay"]
            ket_qua["het_gio"] = kq["het_gio"] and not dung
            ket_qua["da_dung"] = bool(dung)
            ket_qua["loi"] = latex_dich.doc_log(kq["log"], set(cac_tep), tep_chinh)
            if kq["pdf"]:
                THU_MUC_RA.mkdir(parents=True, exist_ok=True)
                tam = THU_MUC_RA / f".{du_an_id}.pdf.tam"
                shutil.copyfile(kq["pdf"], tam)
                os.replace(tam, THU_MUC_RA / f"{du_an_id}.pdf")
                ket_qua["ok"] = True
            if ket_qua["het_gio"]:
                ket_qua["loi"].insert(0, {"loai": "loi", "tep": tep_chinh, "dong": 0, "chi_tiet": "",
                                          "tin": f"Dịch quá {giay} giây nên đã dừng.",
                                          "goi_y": "Tài liệu nặng (nhiều hình TikZ, vòng lặp) hoặc có lỗi lặp vô tận."})
            _ghi_moi(thu_muc / ".log-gan-nhat.txt", kq["log"])
    except latex_dich.LoiDich as loi:
        ket_qua["loi"] = [{"loai": "loi", "tep": "", "dong": 0, "tin": str(loi), "chi_tiet": "", "goi_y": ""}]
    except Exception as loi:  # noqa: BLE001  (lỗi bất ngờ: báo gọn cho người dùng, ghi nhật ký cho Phúc)
        app.logger.exception("latex: dịch lỗi")
        ket_qua["loi"] = [{"loai": "loi", "tep": "", "dong": 0, "tin": f"Máy chủ gặp lỗi khi dịch ({type(loi).__name__}).",
                           "chi_tiet": "", "goi_y": ""}]
    finally:
        try:
            with closing(sqlite3.connect(DB_PATH, timeout=10)) as db:
                db.execute("INSERT INTO latex_dich (du_an, nguoi, luc, giay, ok, tu_dong) VALUES (?, ?, ?, ?, ?, ?)",
                           (du_an_id, nguoi_id, bat_dau, ket_qua["giay"], int(ket_qua["ok"]), tu_dong))
                db.execute("DELETE FROM latex_dich WHERE luc < ?", (time.time() - 30 * 86400,))
                db.commit()
        except sqlite3.Error:
            pass
        with _VIEC_KHOA:
            _VIEC[du_an_id] = {"trang_thai": "xong", "so": so, "ket_qua": ket_qua, "xong_luc": time.time()}


@app.route("/latex/api/<int:du_an_id>/dich", methods=["GET", "POST"])
def latex_api_dich(du_an_id):
    da, quyen = quyen_du_an(du_an_id, "sua" if request.method == "POST" else "xem")
    if request.method == "GET":
        viec = _VIEC.get(du_an_id) or {}
        co_pdf = (THU_MUC_RA / f"{du_an_id}.pdf").is_file()
        return game_json({"trang_thai": viec.get("trang_thai", "chua"), "so": viec.get("so", 0),
                          "ket_qua": viec.get("ket_qua"), "co_pdf": co_pdf,
                          "pdf_phien": int((THU_MUC_RA / f"{du_an_id}.pdf").stat().st_mtime) if co_pdf else 0})
    nguoi = nguoi_hien_tai()
    gh = gioi_han(nguoi)
    with _VIEC_KHOA:
        viec = _VIEC.get(du_an_id)
        if viec and viec.get("trang_thai") in ("cho", "chay"):
            return game_json({"trang_thai": viec["trang_thai"], "so": viec["so"]})
    gio_truoc = time.time() - 3600
    db = get_db()
    # Dịch liên tục (tu_dong=1): trình soạn tự dịch mỗi lần ngừng gõ. Tính riêng, hạn mức gấp DICH_LIEN_TUC lần,
    # để bấm Dịch bằng tay vẫn còn lượt. Mỗi dự án chỉ một lần dịch chạy một lúc (ở trên), nên không dồn việc.
    tu_dong = 1 if request.form.get("tu_dong") == "1" else 0
    da_dich = db.execute("SELECT COUNT(*) FROM latex_dich WHERE nguoi = ? AND luc > ? AND tu_dong = ?",
                         (nguoi["id"], gio_truoc, tu_dong)).fetchone()[0]
    tran = gh["dich_gio"] * (DICH_LIEN_TUC if tu_dong else 1)
    if da_dich >= tran:
        if tu_dong:
            return game_json({"loi": "Đã dịch liên tục nhiều quá trong một giờ qua. Tạm tắt, bấm Dịch khi cần nhé."}, 429)
        return game_json({"loi": f"Bạn đã dịch {gh['dich_gio']} lần trong một giờ qua. Nghỉ một lát nhé."}, 429)
    if not latex_dich.trinh_dang_co()[0]:
        return game_json({"loi": "Máy chủ chưa cài bộ dịch LaTeX. Phúc sẽ sớm cài."}, 503)
    cac_tep = {}
    for r in db.execute("SELECT * FROM latex_tep WHERE du_an = ?", (du_an_id,)):
        cac_tep[r["duong_dan"]] = r["noi_dung"] if r["la_chu"] else _doc_nhi_phan(r["id"])
    if da["tep_chinh"] not in cac_tep:
        return game_json({"loi": f"Không thấy file chính {da['tep_chinh']}. Chọn lại trong Cài đặt."}, 400)
    # Thời gian dịch theo mức của chủ dự án (người cùng sửa không làm dự án nặng hơn mức chủ đã có).
    chu = db.execute("SELECT * FROM latex_nguoi WHERE id = ?", (da["chu"],)).fetchone()
    giay = min(max(gh["giay"], gioi_han(chu)["giay"]), latex_dich.so_giay() if os.environ.get("TEX_GIAY") else 10**6)
    with _VIEC_KHOA:
        so = (_VIEC.get(du_an_id) or {}).get("so", 0) + 1
        _VIEC[du_an_id] = {"trang_thai": "cho", "so": so, "bat_dau": time.time()}
    threading.Thread(target=_chay_dich, args=(du_an_id, nguoi["id"], cac_tep, da["tep_chinh"], da["trinh"], giay, so,
                                              tu_dong), daemon=True).start()
    return game_json({"trang_thai": "cho", "so": so})


@app.post("/latex/api/<int:du_an_id>/dich/dung")
def latex_api_dung_dich(du_an_id):
    quyen_du_an(du_an_id, "sua")
    with _VIEC_KHOA:
        viec = _VIEC.get(du_an_id) or {}
        tt = viec.get("tien_trinh")
        viec["dung"] = True
    if tt is not None:
        latex_dich.giet(tt)
    return game_json({"ok": True})


@app.post("/latex/api/<int:du_an_id>/dich/xoa-tam")
def latex_api_xoa_tam(du_an_id):
    quyen_du_an(du_an_id, "sua")
    with _VIEC_KHOA:
        if (_VIEC.get(du_an_id) or {}).get("trang_thai") in ("cho", "chay"):
            return game_json({"loi": "Đang dịch, đợi xong đã."}, 409)
    shutil.rmtree(THU_MUC_DICH / str(du_an_id), ignore_errors=True)
    return game_json({"ok": True})


@app.get("/latex/api/<int:du_an_id>/pdf")
def latex_api_pdf(du_an_id):
    da, _ = quyen_du_an(du_an_id)
    duong = THU_MUC_RA / f"{du_an_id}.pdf"
    if not duong.is_file():
        abort(404)
    g.cache_control = "private, no-cache"
    g.csp_rieng = CSP_TEP
    tai = request.args.get("tai") == "1"
    ten = _ten_tep(da["ten"], "tai-lieu")
    return send_file(duong, mimetype="application/pdf", as_attachment=tai, download_name=f"{ten}.pdf",
                     conditional=True, max_age=0)


@app.get("/latex/api/<int:du_an_id>/nhat-ky")
def latex_api_nhat_ky(du_an_id):
    quyen_du_an(du_an_id)
    duong = THU_MUC_DICH / str(du_an_id) / ".log-gan-nhat.txt"
    chu = _doc_an_toan(duong)
    return game_json({"nhat_ky": chu})


def _synctex(du_an_id):
    da = get_db().execute("SELECT tep_chinh FROM latex_du_an WHERE id = ?", (du_an_id,)).fetchone()
    thu_muc = THU_MUC_DICH / str(du_an_id)
    goc = Path(da["tep_chinh"]).stem
    thu_muc_ra = latex_dich.noi_ra(thu_muc, da["tep_chinh"])
    for ten in (f"{goc}.synctex.gz", f"{goc}.synctex"):
        duong = thu_muc_ra / ten
        if latex_dich.la_tep_thuong(duong):
            return latex_dich.SyncTex(duong, thu_muc)
    return None


@app.get("/latex/api/<int:du_an_id>/synctex/nguoc")
def latex_api_synctex_nguoc(du_an_id):
    quyen_du_an(du_an_id)
    st = _synctex(du_an_id)
    if st is None:
        return game_json({"loi": "Chưa có dữ liệu để nhảy. Dịch lại một lần nhé."}, 404)
    kq = st.nguoc(request.args.get("trang", type=int) or 1, request.args.get("x", type=float) or 0,
                  request.args.get("y", type=float) or 0)
    if not kq:
        return game_json({"loi": "Không tìm thấy dòng tương ứng."}, 404)
    return game_json({"tep": kq[0], "dong": kq[1]})


@app.get("/latex/api/<int:du_an_id>/synctex/xuoi")
def latex_api_synctex_xuoi(du_an_id):
    quyen_du_an(du_an_id)
    st = _synctex(du_an_id)
    if st is None:
        return game_json({"loi": "Chưa có dữ liệu để nhảy. Dịch lại một lần nhé."}, 404)
    kq = st.xuoi(request.args.get("tep", ""), request.args.get("dong", type=int) or 1)
    if not kq:
        return game_json({"loi": "Dòng này không có trong PDF."}, 404)
    return game_json(kq)
