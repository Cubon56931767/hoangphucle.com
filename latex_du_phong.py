"""LaTeX Editor khi cả hai máy đều tắt: người dùng vẫn tải được dự án của mình (zip và PDF mới nhất) từ Cloudflare.

Mac Mini đều đặn đẩy bản xuất của từng dự án lên bucket dự phòng (R2_BUCKET_DU_PHONG, cùng bucket với trang dự phòng).
Worker trong cloudflare/trang-du-phong/worker.js hiện ô đăng nhập ở /latex khi máy ở nhà không trả lời, kiểm mật khẩu
rồi cho tải. Bucket dự phòng không công khai: chỉ Worker (qua binding) và token R2 của trang đọc được.

Mật khẩu: trang không giữ mật khẩu thật. Mật khẩu đăng nhập vẫn băm bằng werkzeug (scrypt) như cũ. Worker không chạy
được scrypt, nên mỗi lần đăng nhập, đăng ký hay đổi mật khẩu, trang tính thêm một bản kiểm PBKDF2-SHA256
(cột latex_nguoi.mat_khau_du_phong). Bản kiểm chỉ nằm trong cơ sở dữ liệu và trong bucket riêng.
Người chưa đăng nhập lại từ khi có tính năng này thì chưa có bản kiểm, Worker báo họ như vậy.

Trên R2 (bucket dự phòng):
    latex/du-an/<số>.zip           toàn bộ file của dự án, giống nút "Tải zip" trên trang
    latex/du-an/<số>.pdf           PDF dịch gần nhất (nếu có)
    latex/tham-khao/<số>.json      danh mục Tài liệu tham khảo lưu trên máy chủ (CSL-JSON, nhập được vào Zotero)
    latex/nguoi/<sha256 tên>.json  tên hiện, bản kiểm mật khẩu, mã tải ngẫu nhiên, danh sách dự án được xem
"""
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import unicodedata
import zipfile
from pathlib import Path

PREFIX = "latex/"
# Worker gói miễn phí chỉ có khoảng 10 ms CPU mỗi lượt, nên không đặt cao hơn. Bản kiểm nằm trong bucket riêng.
VONG_LAP = 10000
TRANG_THAI = "latex-xuat"


def tao_xac_minh(mat_khau, muoi=None, vong=VONG_LAP):
    muoi = muoi or secrets.token_bytes(16)
    bam = hashlib.pbkdf2_hmac("sha256", mat_khau.encode("utf-8"), muoi, vong)
    return f"pbkdf2_sha256${vong}${base64.b64encode(muoi).decode()}${base64.b64encode(bam).decode()}"


def kiem_xac_minh(xac_minh, mat_khau):
    try:
        ten, vong, muoi, bam = xac_minh.split("$")
        if ten != "pbkdf2_sha256":
            return False
        thu = hashlib.pbkdf2_hmac("sha256", mat_khau.encode("utf-8"), base64.b64decode(muoi), int(vong))
        return hmac.compare_digest(thu, base64.b64decode(bam))
    except (ValueError, TypeError):
        return False


def ma_nguoi(ten_dang_nhap):
    """Tên file của một người trên R2: không để lộ tên đăng nhập trong danh sách file."""
    return hashlib.sha256(ten_dang_nhap.strip().lower().encode("utf-8")).hexdigest()


# Giống trang/latex.py (_ten_tep, LATEXMKRC, _zip_du_an), để file tải ở Cloudflare mở được ở Overleaf như file tải ở trang.
LATEXMKRC = {"xelatex": "$pdf_mode = 5;  # XeLaTeX\n", "lualatex": "$pdf_mode = 4;  # LuaLaTeX\n"}


def ten_tep(ten, mac_dinh="du-an"):
    khong_dau = unicodedata.normalize("NFD", ten.replace("đ", "d").replace("Đ", "D"))
    khong_dau = "".join(c for c in khong_dau if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w.-]+", "-", khong_dau, flags=re.ASCII).strip("-") or mac_dinh


def zip_du_an(db, du_an_id, thu_muc_tep, trinh="pdflatex"):
    """Zip giống nút Tải zip trên trang: mọi file, kèm latexmkrc khi dịch bằng XeLaTeX hay LuaLaTeX."""
    bo_nho = io.BytesIO()
    with zipfile.ZipFile(bo_nho, "w", zipfile.ZIP_DEFLATED) as zf:
        co = set()
        for r in db.execute("SELECT id, duong_dan, la_chu, noi_dung FROM latex_tep WHERE du_an = ? ORDER BY duong_dan",
                            (du_an_id,)):
            if r[2]:
                zf.writestr(r[1], r[3].encode("utf-8"))
            else:
                duong = Path(thu_muc_tep) / str(r[0])
                zf.writestr(r[1], duong.read_bytes() if duong.is_file() else b"")
            co.add(r[1].lower())
        if trinh in LATEXMKRC and not {"latexmkrc", ".latexmkrc"} & co:
            zf.writestr("latexmkrc", LATEXMKRC[trinh])
    return bo_nho.getvalue()


def _co_bang(db, ten):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (ten,)).fetchone() is not None


def xuat(client, db_path, latex_dir, state):
    """Đẩy bản xuất của dự án vừa đổi và danh sách của từng người lên R2. state là dict, người gọi tự lưu.
    Trả câu tóm tắt, hay chuỗi rỗng nếu không có gì mới."""
    latex_dir = Path(latex_dir)
    da_gui = state.setdefault(TRANG_THAI, {})
    du_an_gui = da_gui.setdefault("du-an", {})
    nguoi_gui = da_gui.setdefault("nguoi", {})
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    try:
        cac_du_an = db.execute(
            "SELECT d.id, d.ten, d.sua, d.trinh, (SELECT COALESCE(MAX(t.sua), '') || ':' || COUNT(*) || ':' || "
            "COALESCE(SUM(t.phien_ban), 0) FROM latex_tep t WHERE t.du_an = d.id) FROM latex_du_an d "
            "WHERE d.xoa_luc = ''").fetchall()
        so_du_an = 0
        con = {}
        for du_an_id, ten, sua, trinh, dau_tep in cac_du_an:
            pdf = latex_dir / "ra" / f"{du_an_id}.pdf"
            co_pdf = pdf.is_file()
            dau = f"{sua}|{dau_tep}|{pdf.stat().st_mtime_ns if co_pdf else 0}"
            con[du_an_id] = {"id": du_an_id, "ten": ten, "sua": sua[:16].replace("T", " "), "pdf": co_pdf,
                             "tep": ten_tep(ten)}
            if du_an_gui.get(str(du_an_id)) == dau:
                continue
            client.put(f"{PREFIX}du-an/{du_an_id}.zip", zip_du_an(db, du_an_id, latex_dir / "tep", trinh),
                       "application/zip")
            if co_pdf:
                client.put(f"{PREFIX}du-an/{du_an_id}.pdf", pdf.read_bytes(), "application/pdf")
            du_an_gui[str(du_an_id)] = dau
            so_du_an += 1
        tk_gui = da_gui.setdefault("tham-khao", {})
        tk, so_tk = {}, 0
        if _co_bang(db, "tk_du_an"):
            for tk_id, ten, sua, dau_nguon in db.execute(
                    "SELECT d.id, d.ten, d.sua, (SELECT COUNT(*) || ':' || COALESCE(MAX(n.sua), '') FROM tk_nguon n "
                    "WHERE n.du_an = d.id) FROM tk_du_an d"):
                so = int(dau_nguon.split(":")[0])
                tk[tk_id] = {"id": tk_id, "ten": ten, "sua": sua[:16].replace("T", " "), "so": so,
                             "tep": ten_tep(ten, "tham-khao")}
                dau = f"{sua}|{dau_nguon}"
                if tk_gui.get(str(tk_id)) == dau:
                    continue
                nguon = []
                for (du_lieu,) in db.execute("SELECT du_lieu FROM tk_nguon WHERE du_an = ? ORDER BY id", (tk_id,)):
                    try:
                        nguon.append(json.loads(du_lieu))
                    except ValueError:
                        continue
                client.put(f"{PREFIX}tham-khao/{tk_id}.json", json.dumps(nguon, ensure_ascii=False, indent=1).encode(),
                           "application/json")
                tk_gui[str(tk_id)] = dau
                so_tk += 1
        so_nguoi = 0
        for nguoi_id, ten_dn, ten_hien, xac_minh, khoa in db.execute(
                "SELECT id, ten_dang_nhap, ten_hien, mat_khau_du_phong, khoa FROM latex_nguoi"):
            ma = ma_nguoi(ten_dn)
            if khoa or not xac_minh:
                if ma in nguoi_gui:  # Bị khoá, hay mất bản kiểm: ghi đè bản cũ để Worker không cho tải nữa.
                    client.put(f"{PREFIX}nguoi/{ma}.json", b'{"khoa": true}', "application/json")
                    del nguoi_gui[ma]
                continue
            ids = [r[0] for r in db.execute(
                "SELECT id FROM latex_du_an WHERE chu = ? UNION SELECT du_an FROM latex_thanh_vien WHERE nguoi = ?",
                (nguoi_id, nguoi_id))]
            danh_sach = sorted((con[i] for i in ids if i in con), key=lambda d: d["sua"], reverse=True)
            tk_cua = []
            if tk:
                tk_ids = [r[0] for r in db.execute(
                    "SELECT id FROM tk_du_an WHERE chu = ? UNION SELECT du_an FROM tk_thanh_vien WHERE nguoi = ?",
                    (nguoi_id, nguoi_id))]
                tk_cua = sorted((tk[i] for i in tk_ids if i in tk), key=lambda d: d["sua"], reverse=True)
            ban = json.dumps({"ten_hien": ten_hien, "xac_minh": xac_minh, "du_an": danh_sach, "tham_khao": tk_cua},
                             ensure_ascii=False, sort_keys=True)
            dau = hashlib.sha256(ban.encode()).hexdigest()
            if nguoi_gui.get(ma, {}).get("dau") == dau:
                continue
            # Mã tải mới mỗi lần đổi: Worker chỉ cho tải khi mã khớp, mã chỉ nằm trong file riêng này.
            noi_dung = json.loads(ban)
            noi_dung["ma"] = secrets.token_urlsafe(24)
            client.put(f"{PREFIX}nguoi/{ma}.json", json.dumps(noi_dung, ensure_ascii=False).encode("utf-8"),
                       "application/json")
            nguoi_gui[ma] = {"dau": dau}
            so_nguoi += 1
    finally:
        db.close()
    if not so_du_an and not so_nguoi and not so_tk:
        return ""
    return f"LaTeX dự phòng: {so_du_an} dự án, {so_tk} danh mục tham khảo, {so_nguoi} người."
