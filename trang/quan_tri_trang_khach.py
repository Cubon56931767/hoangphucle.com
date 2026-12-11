"""Quản trị: Trang khách. Xem mọi trang lễ tân AI đã đăng ở /trang-khach/<mã>, ẩn, hiện lại hay xoá hẳn.

Lễ tân (~/tro-ly/le-tan-sdk) ghi data/trang-khach/<mã>.html và, từ bản có trang này, <mã>.json cạnh nó
(tiêu đề, tên người nhờ, nhãn, kênh, giờ đăng). Trang công khai chỉ phát file .html nằm thẳng trong thư mục đó,
nên:
- ẩn = chuyển hai file vào data/trang-khach/da-an/: link công khai trả 404 ngay, hiện lại được;
- xoá = xoá hẳn hai file, không lấy lại được.
Xem trước dùng đúng CSP sandbox của trang công khai: trang chạy ở nguồn gốc rỗng, không đọc được phiên quản trị.

Trang nhiều file (thư mục data/trang-khach/<tên>/ có index.html, ví dụ retirement-lab) cũng hiện ở đây: tiêu đề lấy
từ thẻ <title>, giờ là giờ sửa index.html. Ẩn và đăng lại chuyển cả thư mục; xoá hẳn xoá cả thư mục. Trang đã ẩn
không có nút xem trước: trang sandbox không gửi cookie khi tải CSS, JS, nên không thể phát các file đó sau lớp đăng nhập.
"""
import html
import json
import os
import re
import shutil
from datetime import datetime, timezone

from flask import abort, flash, g, redirect, render_template, send_from_directory, url_for

from app import TRANG_KHACH_DIR, admin_required, app
from trang.trang_khach import CSP, MA, TEN

AN_DIR_TEN = "da-an"
THONG_TIN_TOI_DA = 4096
CHU_TOI_DA = 200
KENH = {"imessage": "iMessage", "telegram": "Telegram", "email": "Email", "discord": "Discord"}
NHAN = {"than": "Thân", "tin-cay": "Tin cậy", "gia-dinh": "Gia đình", "khach": "Khách"}


def an_dir():
    return TRANG_KHACH_DIR / AN_DIR_TEN


def tep_that(thu_muc, ten):
    """Đường dẫn file nếu là file thường (không phải liên kết tượng trưng), không thì None."""
    tep = thu_muc / ten
    if tep.is_symlink() or not tep.is_file():
        return None
    return tep


def chu(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:CHU_TOI_DA]


def doc_thong_tin(thu_muc, ma):
    """Đọc <mã>.json lễ tân ghi. File hỏng, quá lớn hay thiếu thì trả về rỗng: trang vẫn hiện, chỉ thiếu thông tin."""
    tep = tep_that(thu_muc, f"{ma}.json")
    if tep is None:
        return {}
    try:
        if tep.stat().st_size > THONG_TIN_TOI_DA:
            return {}
        data = json.loads(tep.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def gio_dang(thong_tin, tep):
    """Giờ đăng (UTC): lấy từ thông tin lễ tân ghi, thiếu thì lấy giờ sửa file."""
    luc = thong_tin.get("luc")
    if isinstance(luc, str):
        try:
            ket_qua = datetime.fromisoformat(luc.replace("Z", "+00:00"))
            if ket_qua.tzinfo is None:
                ket_qua = ket_qua.replace(tzinfo=timezone.utc)
            return ket_qua.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.fromtimestamp(tep.stat().st_mtime, timezone.utc)


def liet_ke(thu_muc, da_an):
    if not thu_muc.is_dir():
        return []
    ds = []
    for tep in thu_muc.iterdir():
        ma = tep.name[:-5] if tep.name.endswith(".html") else ""
        if not MA.fullmatch(ma) or tep_that(thu_muc, tep.name) is None:
            continue
        thong_tin = doc_thong_tin(thu_muc, ma)
        nhan = chu(thong_tin.get("nhan"))
        kenh = chu(thong_tin.get("kenh"))
        luc = gio_dang(thong_tin, tep)
        ds.append({
            "ma": ma,
            "tieu_de": chu(thong_tin.get("tieu_de")),
            "nguoi": chu(thong_tin.get("nguoi")),
            "nhan": NHAN.get(nhan, nhan),
            "kenh": KENH.get(kenh, kenh),
            "luc": luc.isoformat(),
            "sap_xep": luc.timestamp(),
            "kb": max(1, round(tep.stat().st_size / 1024)),
            "da_an": da_an,
        })
    return ds


TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def thu_muc_that(goc, ten):
    """Thư mục trang nhiều file nếu có index.html thật, không thì None."""
    if not TEN.fullmatch(ten) or ten == AN_DIR_TEN:
        return None
    thu_muc = goc / ten
    if thu_muc.is_symlink() or not thu_muc.is_dir() or tep_that(thu_muc, "index.html") is None:
        return None
    return thu_muc


def liet_ke_thu_muc(goc, da_an):
    if not goc.is_dir():
        return []
    ds = []
    for muc in goc.iterdir():
        thu_muc = thu_muc_that(goc, muc.name)
        if thu_muc is None:
            continue
        index = thu_muc / "index.html"
        try:
            dau = index.read_text("utf-8", errors="replace")[:20000]
        except OSError:
            dau = ""
        tim = TITLE.search(dau)
        tong = sum(f.stat().st_size for f in thu_muc.rglob("*") if f.is_file() and not f.is_symlink())
        luc = datetime.fromtimestamp(index.stat().st_mtime, timezone.utc)
        ds.append({
            "ma": muc.name, "tieu_de": chu(html.unescape(tim.group(1))) if tim else "", "nguoi": "", "nhan": "",
            "kenh": "", "luc": luc.isoformat(), "sap_xep": luc.timestamp(), "kb": max(1, round(tong / 1024)),
            "da_an": da_an, "nhieu_file": True,
        })
    return ds


def kiem_ma(ma):
    if not MA.fullmatch(ma) and not TEN.fullmatch(ma):
        abort(404)


def chuyen(ma, tu, toi):
    """Chuyển <mã>.html (và <mã>.json nếu có), hay thư mục trang nhiều file, từ tu sang toi.
    Trả về False nếu không có trang hay đích đã có."""
    if MA.fullmatch(ma) is None or tep_that(tu, f"{ma}.html") is None:
        thu_muc = thu_muc_that(tu, ma)
        if thu_muc is None or (toi / ma).exists():
            return False
        toi.mkdir(mode=0o755, exist_ok=True)
        os.replace(thu_muc, toi / ma)
        return True
    if (toi / f"{ma}.html").exists():
        return False
    toi.mkdir(mode=0o755, exist_ok=True)
    # Chuyển .json trước: lỡ dừng giữa chừng thì trang vẫn ở chỗ cũ, chỉ thiếu thông tin.
    if tep_that(tu, f"{ma}.json") is not None:
        os.replace(tu / f"{ma}.json", toi / f"{ma}.json")
    os.replace(tu / f"{ma}.html", toi / f"{ma}.html")
    return True


@app.get("/admin/trang-khach")
@admin_required
def admin_trang_khach():
    ds = (liet_ke(TRANG_KHACH_DIR, False) + liet_ke(an_dir(), True)
          + liet_ke_thu_muc(TRANG_KHACH_DIR, False) + liet_ke_thu_muc(an_dir(), True))
    ds.sort(key=lambda item: item["sap_xep"], reverse=True)
    dang = sum(1 for item in ds if not item["da_an"])
    return render_template("admin_trang_khach.html", pages=ds, live_count=dang, hidden_count=len(ds) - dang)


@app.get("/admin/trang-khach/<ma>/xem")
@admin_required
def admin_xem_trang_khach(ma):
    kiem_ma(ma)
    if thu_muc_that(TRANG_KHACH_DIR, ma) is not None:
        return redirect(url_for("trang_khach_thu_muc", ma=ma))
    ten = f"{ma}.html"
    for thu_muc in (TRANG_KHACH_DIR, an_dir()):
        if tep_that(thu_muc, ten) is not None:
            g.noindex = True
            g.csp_rieng = CSP
            g.cache_control = "private, no-store"
            return send_from_directory(thu_muc, ten, mimetype="text/html", max_age=0)
    abort(404)


@app.post("/admin/trang-khach/<ma>/an")
@admin_required
def admin_an_trang_khach(ma):
    kiem_ma(ma)
    if chuyen(ma, TRANG_KHACH_DIR, an_dir()):
        flash(f"Đã ẩn trang {ma}. Link công khai giờ báo không tìm thấy.", "ok")
    else:
        flash(f"Không ẩn được trang {ma}: trang không còn ở mục đang đăng.", "error")
    return redirect(url_for("admin_trang_khach"))


@app.post("/admin/trang-khach/<ma>/hien")
@admin_required
def admin_hien_trang_khach(ma):
    kiem_ma(ma)
    if chuyen(ma, an_dir(), TRANG_KHACH_DIR):
        flash(f"Đã đăng lại trang {ma}.", "ok")
    else:
        flash(f"Không đăng lại được trang {ma}: trang không còn trong mục đã ẩn, hoặc đã có trang khác cùng mã.", "error")
    return redirect(url_for("admin_trang_khach"))


@app.post("/admin/trang-khach/<ma>/xoa")
@admin_required
def admin_xoa_trang_khach(ma):
    kiem_ma(ma)
    xoa = False
    for goc in (TRANG_KHACH_DIR, an_dir()):
        thu_muc = goc / ma
        if TEN.fullmatch(ma) and ma != AN_DIR_TEN and thu_muc.is_symlink():
            thu_muc.unlink()
            xoa = True
        elif thu_muc_that(goc, ma) is not None:
            shutil.rmtree(thu_muc)
            xoa = True
    for thu_muc in (TRANG_KHACH_DIR, an_dir()):
        if not MA.fullmatch(ma):
            break
        for duoi in (".html", ".json"):
            tep = thu_muc / f"{ma}{duoi}"
            # Liên kết tượng trưng cũng xoá được (chỉ xoá chính liên kết, không đụng file nó trỏ tới).
            if tep.is_symlink() or tep.is_file():
                tep.unlink()
                xoa = xoa or duoi == ".html"
    if xoa:
        flash(f"Đã xoá hẳn trang {ma}.", "ok")
    else:
        flash(f"Không thấy trang {ma}.", "error")
    return redirect(url_for("admin_trang_khach"))
