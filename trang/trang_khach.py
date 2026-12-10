"""Trang khách: trang HTML lễ tân AI (~/tro-ly/le-tan-sdk) làm theo ý người thân của Phúc, khi họ chọn đăng công khai.

Lễ tân ghi file vào data/trang-khach/<mã>.html (mã 8 chữ thường và số). Trang này chỉ phát lại file đó, không có trang
danh sách công khai, không vào sitemap. Chủ trang xem, ẩn hay xoá các trang này ở /admin/trang-khach
(trang/quan_tri_trang_khach.py); trang đã ẩn nằm trong data/trang-khach/da-an/ nên ở đây trả 404.

Nội dung do mô hình viết theo yêu cầu của người ngoài, nên bị khoá chặt:
- sandbox không có allow-same-origin: trang chạy ở nguồn gốc rỗng, không đọc được cookie hay gọi được /admin;
- default-src 'none': chỉ CSS, JS viết trong file và ảnh/font dạng data: chạy được; không tải hay gửi gì ra ngoài;
- form-action 'none', noindex, không lưu bộ nhớ đệm chung.
"""
import re

from flask import abort, g, send_from_directory

from app import TRANG_KHACH_DIR, app

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; "
    "media-src data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; sandbox allow-scripts allow-popups"
)
MA = re.compile(r"^[a-z0-9]{8}$")


@app.get("/trang-khach/<ma>")
def trang_khach(ma):
    if not MA.fullmatch(ma):
        abort(404)
    ten = f"{ma}.html"
    tep = TRANG_KHACH_DIR / ten
    if not tep.is_file() or tep.is_symlink():
        abort(404)
    g.noindex = True
    g.csp_rieng = CSP
    g.cache_control = "private, no-cache"
    return send_from_directory(TRANG_KHACH_DIR, ten, mimetype="text/html", max_age=0, conditional=True)
