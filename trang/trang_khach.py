"""Trang khách: trang HTML lễ tân AI (~/tro-ly/le-tan-sdk) làm theo ý người thân của Phúc, khi họ chọn đăng công khai.

Lễ tân ghi file vào data/trang-khach/<mã>.html (mã 8 chữ thường và số). Trang này chỉ phát lại file đó, không có trang
danh sách công khai, không vào sitemap. Chủ trang xem, ẩn hay xoá các trang này ở /admin/trang-khach
(trang/quan_tri_trang_khach.py); trang đã ẩn nằm trong data/trang-khach/da-an/ nên ở đây trả 404.

Nội dung do mô hình viết theo yêu cầu của người ngoài, nên bị khoá chặt:
- sandbox không có allow-same-origin: trang chạy ở nguồn gốc rỗng, không đọc được cookie hay gọi được /admin;
- default-src 'none': chỉ CSS, JS viết trong file và ảnh/font dạng data: chạy được; không tải hay gửi gì ra ngoài;
- form-action 'none', noindex, không lưu bộ nhớ đệm chung.

Trang nhiều file (chủ trang đặt, ví dụ Retirement lab): thư mục data/trang-khach/<mã>/ có index.html, CSS, JS, font,
JSON. Tên thư mục là mã 8 ký tự hoặc tên dễ nhớ (chữ thường, số, gạch nối). Phát ở /trang-khach/<tên>/ với CSP_THU_MUC: script, style, font, connect chỉ từ chính trang này ('self'), vẫn
sandbox không có allow-same-origin. Vì trang chạy ở nguồn gốc rỗng nên font và fetch() bị coi là xin khác nguồn; các
file tĩnh trong thư mục gắn Access-Control-Allow-Origin: * (không kèm cookie) để trang tải được font và vn30.json.
Chỉ phát file có đuôi trong LOAI, không phát file ẩn hay liên kết tượng trưng, không cho thoát ra ngoài thư mục.

Trang nhiều file có khoá: thư mục có file ẩn .chi-cho (mỗi dòng một tên đăng nhập của tài khoản chung, dòng "chu" là
tài khoản hạng Chủ; dòng trống và dòng bắt đầu bằng # bỏ qua). Khi đó chỉ người đăng nhập đúng tài khoản (hoặc phiên
admin) mở được index.html; chưa đăng nhập thì được đưa tới /dang-nhap rồi quay lại. Trang chạy ở nguồn gốc rỗng nên
trình duyệt không gửi cookie (SameSite=Lax) khi tải script; vì vậy index.html được viết lại để mỗi file .js, .json, .html
mà nó trỏ tới mang vé ?ve=<hạn>.<chữ ký HMAC> sống VE_SONG giây. File .js, .json, .html khác trong thư mục chỉ phát khi có
vé đúng hoặc người xem được phép; CSS, font, ảnh vẫn phát tự do (không chứa nội dung riêng).
"""
import hashlib
import hmac
import re
import time
from pathlib import PurePosixPath
from urllib.parse import quote

from flask import Response, abort, g, redirect, request, send_from_directory

from app import SECRET_KEY, TRANG_KHACH_DIR, app, is_admin

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; "
    "media-src data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; sandbox allow-scripts allow-popups"
)
CSP_THU_MUC = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self' data:; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'none'; sandbox allow-scripts allow-popups"
)
MA = re.compile(r"^[a-z0-9]{8}$")
# Trang nhiều file do chủ trang đặt thì được tên dễ nhớ (ví dụ retirement-lab), chữ thường, số và gạch nối.
TEN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
PHAN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
LOAI = {
    ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json",
    ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp",
    ".txt": "text/plain",
}
CHI_CHO = ".chi-cho"
CAN_VE = {".js", ".json", ".html"}
VE_SONG = 12 * 3600
TRO_TOI = re.compile(r'((?:src|href)=")([A-Za-z0-9][A-Za-z0-9._/-]*\.(?:js|json|html))(")')


def _danh_sach_cho(thu_muc):
    """Tập tên được xem (chữ thường) nếu trang có khoá, None nếu trang mở."""
    tep = thu_muc / CHI_CHO
    if tep.is_symlink() or not tep.is_file():
        return None
    ten = set()
    for dong in tep.read_text(encoding="utf-8").splitlines():
        dong = dong.strip()
        if dong and not dong.startswith("#"):
            ten.add(dong.lower())
    return ten


def _nguoi_xem():
    import trang.latex as lx  # muộn để tránh vòng nhập

    return lx.nguoi_hien_tai()


def _duoc_xem(ds):
    if is_admin():
        return True
    nguoi = _nguoi_xem()
    if nguoi is None or nguoi["khoa"]:
        return False
    if "chu" in ds:
        import trang.latex as lx

        if lx.muc_cua(nguoi) == "chu":
            return True
    return nguoi["ten_dang_nhap"].lower() in ds


def _ky(ma, het):
    return hmac.new(SECRET_KEY.encode(), f"trang-khach:{ma}:{het}".encode(), hashlib.sha256).hexdigest()[:32]


def _ve_moi(ma):
    het = int(time.time()) + VE_SONG
    return f"{het}.{_ky(ma, het)}"


def _ve_dung(ma, ve):
    het, _, ky = (ve or "").partition(".")
    if not het.isdigit() or int(het) < time.time():
        return False
    return hmac.compare_digest(ky, _ky(ma, int(het)))


@app.get("/trang-khach/<ma>")
def trang_khach(ma):
    thu_muc = TRANG_KHACH_DIR / ma
    if TEN.fullmatch(ma) and ma != "da-an" and thu_muc.is_dir() and not thu_muc.is_symlink():
        return redirect(f"/trang-khach/{ma}/", 301)  # Trang nhiều file: cần dấu / để đường dẫn tương đối đúng.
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


def _thu_muc(ma):
    if not TEN.fullmatch(ma) or ma == "da-an":
        abort(404)
    thu_muc = TRANG_KHACH_DIR / ma
    if thu_muc.is_symlink() or not thu_muc.is_dir():
        abort(404)
    return thu_muc


@app.get("/trang-khach/<ma>/")
def trang_khach_thu_muc(ma):
    return trang_khach_tep(ma, "index.html")


@app.get("/trang-khach/<ma>/<path:duong>")
def trang_khach_tep(ma, duong):
    thu_muc = _thu_muc(ma)
    phan = PurePosixPath(duong).parts
    if not phan or len(phan) > 3 or not all(PHAN.fullmatch(p) and ".." not in p for p in phan):
        abort(404)
    loai = LOAI.get(PurePosixPath(duong).suffix.lower())
    tep = thu_muc.joinpath(*phan)
    if loai is None or any(p.is_symlink() for p in [tep, *tep.parents][:len(phan)]) or not tep.is_file():
        abort(404)
    g.noindex = True
    g.csp_rieng = CSP_THU_MUC
    g.cache_control = "private, no-cache"
    ds = _danh_sach_cho(thu_muc)
    if ds is not None and PurePosixPath(duong).suffix.lower() in CAN_VE:
        if "/".join(phan) == "index.html":
            if not _duoc_xem(ds):
                if _nguoi_xem() is None and not is_admin():
                    return redirect("/dang-nhap?sau=" + quote(f"/trang-khach/{ma}/", safe="/"))
                return Response("Trang này chỉ dành cho người được mời. Hỏi chủ trang nếu bạn cần xem.", 403,
                                mimetype="text/plain")
            ve = _ve_moi(ma)
            html = tep.read_text(encoding="utf-8")
            html = TRO_TOI.sub(lambda m: f"{m.group(1)}{m.group(2)}?ve={ve}{m.group(3)}", html)
            return Response(html, mimetype="text/html")
        if not (_ve_dung(ma, request.args.get("ve")) or _duoc_xem(ds)):
            abort(404)
    tra = send_from_directory(thu_muc, "/".join(phan), mimetype=loai, max_age=0, conditional=True)
    if loai != "text/html":
        tra.headers["Access-Control-Allow-Origin"] = "*"
    return tra
