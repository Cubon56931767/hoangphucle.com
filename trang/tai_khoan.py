"""Đăng nhập chung của hoangphucle.com: một tài khoản cho LaTeX Editor, Tài liệu tham khảo, Bảng tin thế giới...

Tài khoản vẫn là bảng latex_nguoi và phiên là cookie latex_phien (path "/") của trang/latex.py; module này chỉ thêm cửa vào
chung và trang tổng quan:
- GET /dang-nhap?sau=<đường>: đã đăng nhập thì đi thẳng tới sau (mặc định /tai-khoan); chưa thì hiện form đăng nhập và
  tạo tài khoản. Form gửi tới /latex/dang-nhap, /latex/dang-ky kèm sau (sau_an_toan chỉ nhận đường trong trang) và tu=chung
  để sai mật khẩu thì quay lại đây chứ không sang LaTeX.
- GET /tai-khoan: tên, hạng, các chỗ dùng chung tài khoản, đăng xuất. Cài đặt chi tiết (mật khẩu, mã nhãn, thông báo) vẫn ở
  /latex/tai-khoan.
- Nút Đăng nhập / tên người ở thanh trên cùng (templates/base.html) dùng tai_khoan_dau().

Bảng tin thế giới nằm ở tên miền khác (the-gioi.hoangphucle.com) nên không đọc cookie này; nó nhận vé một lần qua
/the-gioi/cap-ve (trang/the_gioi.py), trang đó gửi người chưa đăng nhập tới /dang-nhap?sau=/the-gioi/cap-ve?st=...
"""
import sqlite3

from flask import g, redirect, render_template, request, url_for

import latex_du_lieu as du_lieu
from app import THE_GIOI_URL, app
import trang.latex as lx


@app.context_processor
def _tai_khoan_mau():
    return {"tai_khoan_dau": tai_khoan_dau}


def tai_khoan_dau():
    """Người đang đăng nhập (dòng latex_nguoi) cho nút ở thanh trên cùng, hay None. Không làm hỏng trang nếu lỗi."""
    try:
        return lx.nguoi_hien_tai()
    except sqlite3.Error:
        return None


@app.get("/dang-nhap")
def dang_nhap_chung():
    g.noindex = True
    sau = lx.sau_an_toan(request.args.get("sau", ""))
    nguoi = lx.nguoi_hien_tai()
    if nguoi is not None:
        return redirect(sau or url_for("tai_khoan_chung"))
    if request.cookies.get(lx.COOKIE) is None and not request.args.get("da_kiem"):
        # Có thể còn cookie cũ đặt ở path /latex: ghé /latex/kiem-phien một lần để đọc và chép nó ra cả trang.
        return redirect(url_for("latex_kiem_phien", sau=sau) if sau else url_for("latex_kiem_phien"))
    return render_template("dang_nhap.html", sau=sau, noi_den=_noi_den(sau))


def _noi_den(sau):
    """Tên chỗ người sẽ quay về, để form nói rõ "đăng nhập xong sẽ về ..."."""
    if not sau:
        return None
    if sau.startswith("/the-gioi/"):
        return "Bảng tin thế giới"
    for dau, ten in (("/latex", "LaTeX Editor"), ("/tham-khao", "Tài liệu tham khảo"), ("/tro-ly", "Trợ lý")):
        if sau.startswith(dau):
            return ten
    return "trang bạn đang xem"


@app.get("/tai-khoan")
def tai_khoan_chung():
    g.noindex = True
    nguoi = lx.nguoi_hien_tai()
    if nguoi is None:
        return redirect(url_for("dang_nhap_chung", sau="/tai-khoan"))
    muc = lx.muc_cua(nguoi)
    return render_template("tai_khoan_chung.html", nguoi=nguoi, muc=muc, ten_muc=du_lieu.MUC[muc]["ten"],
                           the_gioi_url=THE_GIOI_URL.rstrip("/") + "/hpl/dang-nhap")
