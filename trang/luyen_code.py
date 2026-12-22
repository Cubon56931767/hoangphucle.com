"""Luyện code dữ liệu (/trang-khach/luyen-code/): bài tập Python cho môn khoa học dữ liệu, chạy và chấm ngay trên máy
người xem. Máy chủ chỉ phát file tĩnh, không bao giờ nhận hay chạy code của khách.

Ba lớp, lớp sau tin ít hơn lớp trước:
1. Trang chính (CSP_TRANG): giao diện, bài tập, tiến độ trong localStorage. Tải bộ Python (Pyodide) rồi chuyển vào khung.
2. Khung hộp cát (/hop-cat, CSP_HOP_CAT): sandbox không có allow-same-origin nên ở nguồn gốc rỗng, không đọc được cookie,
   localStorage hay trang chính; connect-src không có gì nên không gửi nhận mạng được.
3. Worker trong khung: nơi code Python thật sự chạy. Nó thừa hưởng CSP của khung; bấm Dừng hoặc chạy quá giờ thì trang
   chính cho khung tắt worker và mở worker mới, nên vòng lặp vô hạn không làm treo trang.

Trang chính tải file rồi chuyển vào khung (thay vì khung tự tải) vì hai lý do: khung không cần mạng, và trình duyệt không
giữ bộ nhớ đệm cho nguồn gốc rỗng nên nếu khung tự tải thì lần nào cũng phải tải lại hơn 20 MB.
Bộ Python nằm ở data/pyodide/<bản>/, do lay_pyodide.py tải về. Thiếu nó thì trang vẫn mở, chỉ báo chưa chạy được.
"""
import re
import secrets

from flask import abort, g, render_template, send_from_directory

from app import DB_PATH, app
from lay_pyodide import BAN

PYODIDE_DIR = DB_PATH.parent / "pyodide"
CSP_TRANG = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self' data:; "
    "frame-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)
CSP_HOP_CAT = (
    "default-src 'none'; script-src 'nonce-{nonce}' blob: 'wasm-unsafe-eval'; worker-src blob:; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'self'; sandbox allow-scripts"
)
TEP_PYODIDE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(?:bin|json)$")


@app.get("/trang-khach/luyen-code/")
def luyen_code():
    g.noindex = True
    g.csp_rieng = CSP_TRANG
    g.cache_control = "private, no-cache"
    return render_template("luyen_code.html", ban=BAN)


@app.get("/trang-khach/luyen-code/hop-cat")
def luyen_code_hop_cat():
    nonce = secrets.token_urlsafe(16)
    g.noindex = True
    g.csp_rieng = CSP_HOP_CAT.format(nonce=nonce)
    g.khung_cung_nguon = True
    g.cache_control = "no-store"
    return render_template("luyen_code_hop_cat.html", nonce=nonce)


@app.get("/trang-khach/luyen-code/py/<ban>/<tep>")
def luyen_code_pyodide(ban, tep):
    if ban != BAN or not TEP_PYODIDE.fullmatch(tep):
        abort(404)
    duong = PYODIDE_DIR / ban / tep
    if duong.is_symlink() or not duong.is_file():
        abort(404)
    g.noindex = True
    # Tên thư mục là số bản, nội dung không đổi: trình duyệt và Cloudflare giữ một năm. goi.json thì hỏi lại mỗi lần.
    g.cache_control = "no-cache" if tep == "goi.json" else "public, max-age=31536000, immutable"
    loai = "application/json" if tep.endswith(".json") else "application/octet-stream"
    return send_from_directory(PYODIDE_DIR / ban, tep, mimetype=loai, conditional=True)
