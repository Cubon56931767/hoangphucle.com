"""Bảng tin thế giới (the-gioi.hoangphucle.com): đăng nhập bằng tài khoản hoangphucle.com và mở tính năng Pro theo hạng.

Bảng tin là bản tự chạy của World Monitor (thư mục the-gioi/), nghe ở 127.0.0.1:3000. Tunnel đưa /hpl/*, /api/selfhost-key
và các API Pro của bảng tin vào Flask (cổng 8090), còn lại vẫn tới bảng tin (xem the-gioi/tunnel-ingress-mau.yml).
Module này chỉ trả lời khi Host là the-gioi.hoangphucle.com, trừ /the-gioi/cap-ve nằm trên hoangphucle.com.

Luồng đăng nhập:
1. Nút Sign in trên bảng tin mở /hpl/dang-nhap: đặt cookie trạng thái hpl_tg_st (10 phút) rồi chuyển sang
   https://hoangphucle.com/the-gioi/cap-ve?st=<trạng thái>.
2. /the-gioi/cap-ve: chưa đăng nhập thì qua trang đăng nhập chung /dang-nhap?sau=... (trang/tai_khoan.py). Đã đăng nhập thì
   tạo mã một lần ký HMAC (người, hạn 60 giây, dấu ngẫu nhiên, băm trạng thái), chuyển về
   https://the-gioi.hoangphucle.com/hpl/nhan?ma=<mã>.
3. /hpl/nhan: kiểm chữ ký, hạn, trạng thái khớp cookie (chống ép đăng nhập vào tài khoản người khác), dấu chưa dùng (lưu ở
   the_gioi_ve). Đúng thì tạo phiên trong the_gioi_phien và đặt cookie hpl_tg (ký, HttpOnly, Secure, SameSite=Lax, 30 ngày).
   Xoá dòng phiên là thu hồi. Phiên gắn với phiên hoangphucle.com đã cấp vé (cột phien_chinh): đăng xuất ở hoangphucle.com
   hay ở bảng tin đều xoá cả hai; phiên chính hết hạn (đổi mật khẩu, khoá tài khoản) thì phiên bảng tin cũng hết. Thêm cookie hpl_tg_dn (không bí mật, script đọc được) chỉ để giao diện biết vẽ gì ngay lúc tải.

Kiểm quyền ở máy chủ: mỗi lượt gọi API Pro đọc lại phiên, tài khoản (bị khoá thì mất quyền) và hạng hiện tại (muc_cua của
LaTeX, gồm mã nhãn của trợ lý). Thân thiết và chủ trang dùng mọi API Pro; WM Analyst theo hạn mức mỗi ngày (HAN_MUC, bảng
the_gioi_luot, ngày theo giờ Việt Nam). Qua được thì chuyển tiếp tới bảng tin kèm khoá vận hành (một khoá trong
WORLDMONITOR_VALID_KEYS của bảng tin), giữ nguyên luồng SSE.

Biến môi trường: THE_GIOI_KHOA_VAN_HANH (bắt buộc để mở Pro; thiếu thì API Pro trả 503), THE_GIOI_WM_GOC (mặc định
http://127.0.0.1:3000).
"""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from flask import Response, jsonify, redirect, request

from app import COOKIE_SECURE, SECRET_KEY, SITE_URL, THE_GIOI_URL, app, get_db, take_slot, transaction, utc_now, visitor_ip
from gio import TIMEZONE
import the_gioi_tuan
import trang.latex as lx

HOST = (urlsplit(THE_GIOI_URL).hostname or "the-gioi.hoangphucle.com").lower()
COOKIE = "hpl_tg"
COOKIE_DN = "hpl_tg_dn"
COOKIE_ST = "hpl_tg_st"
PHIEN_NGAY = 30
VE_GIAY = 60
# Lượt hỏi WM Analyst mỗi ngày theo hạng; None là không giới hạn.
HAN_MUC = {"co-ban": 5, "ban": 20, "than-thiet": 50, "chu": None}
HANG_PRO = ("than-thiet", "chu")
# Lượt mỗi ngày cho các API Pro gọi mô hình AI (gộp chung, tách khỏi lượt WM Analyst). Hạng dưới Thân thiết không vào được
# API Pro nên là 0; None là không giới hạn.
HAN_MUC_PRO = {"co-ban": 0, "ban": 0, "than-thiet": 50, "chu": None}
# Cột đếm trong the_gioi_luot: so là lượt WM Analyst, pro là lượt các API Pro gọi AI.
COT_LUOT = ("so", "pro")
TEN_HANG = {"co-ban": "Cơ bản", "ban": "Bạn bè", "than-thiet": "Thân thiết", "chu": "Chủ trang"}
TEN_KHONG_GIOI_HAN = "Không giới hạn"

ANALYST = "/api/chat-analyst"
SELFHOST = "/api/selfhost-key"
# API Pro của World Monitor (shared/selfhost-relay-paths.js của bản gốc) mà bản tự chạy trả lời được bằng khoá vận hành.
# Bỏ ra: /api/mcp-proxy (máy chủ gọi tới
# địa chỉ MCP do khách nhập), và investigations (gắn với tài khoản Clerk từng người; khoá vận hành sẽ dùng chung một người).
API_PRO = {
    "market": ("analyze-stock", "get-stock-analysis-history", "get-insider-transactions", "backtest-stock",
               "list-stored-stock-backtests", "get-physical-premiums", "get-physical-divergence-index"),
    "intelligence": ("classify-event", "compute-energy-shock", "deduct-situation", "get-country-coverage",
                     "list-market-implications", "list-wsb-tickers", "get-regional-snapshot", "get-regime-history",
                     "get-regional-brief", "get-country-intel-brief", "search-intel-history", "get-intel-timeline", "get-similar-events"),
    "orbital": ("get-point-passes", "get-country-imagery-evidence"),
    "resilience": ("get-resilience-score", "get-resilience-indicators", "get-resilience-ranking", "get-food-stocks",
                   "get-demographics-capability"),
    "supply-chain": ("get-country-chokepoint-index", "get-bypass-options", "get-country-cost-shock",
                     "get-route-explorer-lane", "get-route-impact", "get-country-products", "get-multi-sector-cost-shock",
                     "get-sector-dependency", "get-mineral-production", "get-country-vulnerabilities",
                     "get-chokepoint-dependencies", "list-vulnerability-rankings"),
    "economic": ("list-global-tenders",),
    "news": ("list-media-perspective", "list-news-pool", "search-headline-archive", "list-sent-alerts", "summarize-article"),
    "trade": ("list-comtrade-flows", "get-tariff-trends", "get-bilateral-tariff", "get-monthly-sitc-trade",
              "get-us-import-duty"),
    "scenario": ("run-scenario", "get-scenario-status"),
    "forecast": ("trigger-simulation",),
    "military": ("get-aircraft-details", "get-defense-industrial-base"),
    "aviation": ("list-airport-flights", "get-carrier-ops", "get-flight-status", "search-flight-prices"),
}
DUONG_PRO = frozenset(f"/api/{nhom}/v1/{ten}" for nhom, cac in API_PRO.items() for ten in cac)
# Trong API_PRO, những API tốn lượt gọi mô hình AI (kiểm trong mã bản gốc: callLlm ở analyze-stock, classify-event,
# deduct-situation, summarize-article; run-scenario và trigger-simulation xếp việc cho worker chạy mô phỏng bằng AI). Mỗi lượt tính 1.
DUONG_PRO_AI = frozenset(f"/api/{n}/v1/{t}" for n, t in (
    ("market", "analyze-stock"), ("intelligence", "classify-event"), ("intelligence", "deduct-situation"),
    ("intelligence", "get-country-intel-brief"), ("scenario", "run-scenario"), ("forecast", "trigger-simulation"),
    ("news", "summarize-article")))
assert DUONG_PRO_AI <= DUONG_PRO
# Ô "Bản tin tình báo" của bảng quốc gia (CountryDeepDivePanel). Khách chưa đăng nhập vẫn được chuyển tiếp không kèm khoá
# như trước (bản gốc trả 401 "API key required", client hiện nút đăng nhập, nút đó dẫn tới /hpl/dang-nhap).
DUONG_BAN_TIN = "/api/intelligence/v1/get-country-intel-brief"
# Nút \u2728 "Tóm tắt bảng này". Nhiều nơi khác trong bảng tin cũng tự gọi đường này (tóm tắt từng thẻ tin, bản tin thị trường hằng
# ngày), nên chỉ lời gọi do người bấm nút (tuy_bien.py gắn header DAU_NUT) mới đi tới mô hình và tính lượt; lời gọi khác của hạng Pro
# được trả "bỏ qua" (client coi như không có nhà cung cấp, như trước đây), không tốn lượt, không tốn tiền.
DUONG_TOM_TAT = "/api/news/v1/summarize-article"
DAU_NUT = "X-HPL-Tom-Tat"
# Header của trình duyệt được chuyển tiếp. Cookie (cả hpl_tg) và Authorization không bao giờ đi tiếp.
HEADER_DI = ("Content-Type", "Accept", "Accept-Language", "User-Agent")
HEADER_VE = ("Content-Type", "Cache-Control", "Retry-After", "X-Billing-Verification", "Content-Language")
THAN_TOI_DA = 256 * 1024


def duong_ingress():
    """Biểu thức đường dẫn cho luật ingress của cloudflared (the-gioi/tunnel-ingress-mau.yml), lập từ cùng danh sách."""
    nhom = "|".join(f"{n}/v1/({'|'.join(c)})" for n, c in API_PRO.items())
    return rf"^/(hpl/.*|api/selfhost-key|api/chat-analyst|api/({nhom}))$"


# --- Khoá, mã một lần, cookie ---


def _khoa(muc_dich):
    """Khoá riêng cho từng việc, lấy từ SECRET_KEY của trang (không khoá cứng nào trong mã)."""
    return hmac.new(SECRET_KEY.encode(), f"the-gioi:{muc_dich}".encode(), hashlib.sha256).digest()


def _ky(muc_dich, chu):
    return hmac.new(_khoa(muc_dich), chu.encode(), hashlib.sha256).hexdigest()


def _bam(chu):
    return hashlib.sha256(chu.encode()).hexdigest()


def tao_ve(nguoi_id, trang_thai, bay_gio=None, phien_chinh=""):
    """phien_chinh: mã băm phiên latex_phien đã cấp vé ('' nếu chủ trang vào bằng phiên quản trị). Phiên bảng tin sinh ra
    từ vé gắn với phiên đó, để đăng xuất một bên là đăng xuất cả hai."""
    bay_gio = time.time() if bay_gio is None else bay_gio
    than = (f"{int(nguoi_id)}.{int(bay_gio) + VE_GIAY}.{secrets.token_urlsafe(16)}.{_bam(trang_thai)[:24]}."
            f"{phien_chinh or '-'}")
    return f"{than}.{_ky('ve', than)}"


def doc_ve(ma, trang_thai):
    """Trả về (id người, mã băm phiên chính) nếu mã hợp lệ, đúng trạng thái, còn hạn và chưa dùng (đánh dấu đã dùng luôn);
    sai thì None."""
    phan = (ma or "").split(".")
    if len(ma or "") > 300 or len(phan) != 6:
        return None
    than, chu_ky = ".".join(phan[:5]), phan[5]
    if not hmac.compare_digest(chu_ky.encode(), _ky("ve", than).encode()):
        return None
    nguoi, het_han, dau, bam_st, phien_chinh = phan[:5]
    if not (nguoi.isdigit() and het_han.isdigit()) or int(het_han) < time.time():
        return None
    if not trang_thai or not hmac.compare_digest(bam_st.encode(), _bam(trang_thai)[:24].encode()):
        return None
    try:
        with transaction() as db:
            db.execute("DELETE FROM the_gioi_ve WHERE het_han < ?", (time.time() - 3600,))
            db.execute("INSERT INTO the_gioi_ve (dau, het_han) VALUES (?, ?)", (dau, int(het_han)))
    except sqlite3.IntegrityError:
        return None
    return int(nguoi), "" if phien_chinh == "-" else phien_chinh


def _cookie_phien(ma):
    return f"{ma}.{_ky('cookie', ma)[:32]}"


def _ma_tu_cookie():
    gia_tri = request.cookies.get(COOKIE, "")
    ma, _, chu_ky = gia_tri.rpartition(".")
    if not ma or len(gia_tri) > 200 or not hmac.compare_digest(chu_ky.encode(), _ky("cookie", ma)[:32].encode()):
        return None
    return ma


def hang_cua(nguoi):
    """Hạng ở bảng tin: mức LaTeX hiện tại, đã là mức cao nhất giữa hạng ghi trong tài khoản và mã (nhãn trợ lý hay mã
    chủ phát) còn hiệu lực. "Không giới hạn" của LaTeX và Chủ trang đều ra "chu" (không giới hạn lượt, mở mọi Pro)."""
    muc = lx.muc_cua(nguoi)
    return "chu" if muc == "khong-gioi-han" else muc if muc in HAN_MUC else "co-ban"


def ten_hang(nguoi, hang):
    """Tên hạng hiển thị: mức "Không giới hạn" của LaTeX giữ tên của nó thay vì "Chủ trang"."""
    return TEN_KHONG_GIOI_HAN if hang == "chu" and lx.muc_cua(nguoi) == "khong-gioi-han" else TEN_HANG[hang]


def phien_hien_tai():
    """(mã băm phiên, dòng người, hạng) của người đang dùng bảng tin, hay None."""
    ma = _ma_tu_cookie()
    if not ma:
        return None
    db = get_db()
    bay_gio = time.time()
    # Phiên chính (hoangphucle.com) đã đăng xuất, hết hạn hay bị xoá khi đổi mật khẩu thì phiên bảng tin cũng hết.
    row = db.execute(
        "SELECT n.* FROM the_gioi_phien p JOIN latex_nguoi n ON n.id = p.nguoi WHERE p.ma_bam = ? AND p.het_han > ? "
        "AND p.phien_chinh IS NOT NULL AND (p.phien_chinh = '' OR EXISTS (SELECT 1 FROM latex_phien c "
        "WHERE c.ma_bam = p.phien_chinh AND c.het_han > ?))",
        (_bam(ma), bay_gio, bay_gio)).fetchone()
    if not row or row["khoa"]:
        return None
    return _bam(ma), row, hang_cua(row)


def dang_xuat_moi_noi(phien_chinh=None, phien_tg=None):
    """Đăng xuất chung: xoá phiên chính và mọi phiên bảng tin gắn với nó. Gọi từ đăng xuất ở hoangphucle.com
    (phien_chinh) hay ở bảng tin (phien_tg, tìm ra phiên chính của nó)."""
    with transaction() as db:
        if phien_tg:
            row = db.execute("SELECT phien_chinh FROM the_gioi_phien WHERE ma_bam = ?", (phien_tg,)).fetchone()
            db.execute("DELETE FROM the_gioi_phien WHERE ma_bam = ?", (phien_tg,))
            if row and row["phien_chinh"]:
                phien_chinh = row["phien_chinh"]
        if phien_chinh:
            db.execute("DELETE FROM the_gioi_phien WHERE phien_chinh = ?", (phien_chinh,))
            db.execute("DELETE FROM latex_phien WHERE ma_bam = ?", (phien_chinh,))


def _ngay():
    return datetime.now(TIMEZONE).date().isoformat()


def _giay_toi_mai():
    bay_gio = datetime.now(TIMEZONE)
    mai = (bay_gio + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((mai - bay_gio).total_seconds()))


def da_dung(nguoi_id, cot="so"):
    assert cot in COT_LUOT
    row = get_db().execute(f"SELECT {cot} FROM the_gioi_luot WHERE nguoi = ? AND ngay = ?", (nguoi_id, _ngay())).fetchone()
    return row[0] if row else 0


def con_luot(nguoi_id, hang, cot="so"):
    gioi_han = (HAN_MUC if cot == "so" else HAN_MUC_PRO)[hang]
    return None if gioi_han is None else max(0, gioi_han - da_dung(nguoi_id, cot))


def lay_luot(nguoi_id, hang, cot="so"):
    """Giữ một lượt (cot so: WM Analyst, cot pro: API Pro gọi AI). False nếu hết lượt hôm nay."""
    assert cot in COT_LUOT
    gioi_han, ngay = (HAN_MUC if cot == "so" else HAN_MUC_PRO)[hang], _ngay()
    with transaction() as db:
        row = db.execute(f"SELECT {cot} FROM the_gioi_luot WHERE nguoi = ? AND ngay = ?", (nguoi_id, ngay)).fetchone()
        da = row[0] if row else 0
        if gioi_han is not None and da >= gioi_han:
            return False
        db.execute(f"INSERT INTO the_gioi_luot (nguoi, ngay, {cot}) VALUES (?, ?, 1) "
                   f"ON CONFLICT(nguoi, ngay) DO UPDATE SET {cot} = {cot} + 1", (nguoi_id, ngay))
        cu = (datetime.now(TIMEZONE) - timedelta(days=40)).date().isoformat()
        db.execute("DELETE FROM the_gioi_luot WHERE ngay < ?", (cu,))
    return True


def tra_luot(nguoi_id, cot="so"):
    assert cot in COT_LUOT
    with transaction() as db:
        db.execute(f"UPDATE the_gioi_luot SET {cot} = MAX(0, {cot} - 1) WHERE nguoi = ? AND ngay = ?", (nguoi_id, _ngay()))


def csrf_dang_xuat(ma_bam):
    return _ky("dang-xuat", ma_bam)[:32]


def _dau_giao_dien(hang):
    """Giá trị cookie hpl_tg_dn: p là mở Pro, a là chỉ mở WM Analyst. Chỉ để vẽ giao diện, máy chủ không tin nó."""
    return "p" if hang in HANG_PRO else "a"


def _dat_cookie(response, ten, gia_tri, max_age, httponly=True, path="/"):
    response.set_cookie(ten, gia_tri, max_age=max_age, path=path, httponly=httponly, secure=COOKIE_SECURE,
                        samesite="Lax")


def _json(data, status=200):
    response = jsonify(data)
    response.status_code = status
    return response


# --- Các đường trên the-gioi.hoangphucle.com ---


def dang_nhap():
    trang_thai = secrets.token_urlsafe(24)
    response = redirect(f"{SITE_URL}/the-gioi/cap-ve?st={trang_thai}")
    _dat_cookie(response, COOKIE_ST, trang_thai, 600, path="/hpl/")
    return response


def nhan():
    if not take_slot("the-gioi-nhan", ((30, 600),)):
        return Response("Thử nhiều quá. Đợi vài phút rồi đăng nhập lại.", 429, mimetype="text/plain")
    ve = doc_ve(request.args.get("ma", ""), request.cookies.get(COOKIE_ST, ""))
    nguoi_id, phien_chinh = ve if ve else (None, "")
    row = get_db().execute("SELECT * FROM latex_nguoi WHERE id = ?", (nguoi_id,)).fetchone() if nguoi_id else None
    if not row or row["khoa"]:
        response = Response(
            '<!doctype html><html lang="vi"><meta charset="utf-8"><title>Chưa đăng nhập được</title>'
            '<p>Mã đăng nhập đã hết hạn hoặc đã dùng. <a href="/hpl/dang-nhap">Đăng nhập lại</a> hay '
            '<a href="/">về bảng tin</a>.</p></html>', 400, mimetype="text/html")
        return response
    ma = secrets.token_urlsafe(32)
    with transaction() as db:
        db.execute("DELETE FROM the_gioi_phien WHERE het_han < ?", (time.time(),))
        db.execute("INSERT INTO the_gioi_phien (ma_bam, nguoi, tao, het_han, phien_chinh) VALUES (?, ?, ?, ?, ?)",
                   (_bam(ma), row["id"], utc_now(), time.time() + PHIEN_NGAY * 86400, phien_chinh))
    response = redirect("/")
    _dat_cookie(response, COOKIE, _cookie_phien(ma), PHIEN_NGAY * 86400)
    _dat_cookie(response, COOKIE_DN, _dau_giao_dien(hang_cua(row)), PHIEN_NGAY * 86400, httponly=False)
    response.delete_cookie(COOKIE_ST, path="/hpl/")
    return response


def toi():
    phien = phien_hien_tai()
    if not phien:
        response = _json({"dang_nhap": False})
        if request.cookies.get(COOKIE_DN) or request.cookies.get(COOKIE):
            response.delete_cookie(COOKIE_DN, path="/")
            response.delete_cookie(COOKIE, path="/")
        return response
    ma_bam, nguoi, hang = phien
    response = _json({
        "theo_doi": the_gioi_tuan.danh_sach(get_db(), nguoi["id"]), "kenh_tin": the_gioi_tuan.kenh_cua(nguoi),
        "dang_nhap": True, "ten": nguoi["ten_hien"] or nguoi["ten_dang_nhap"], "hang": hang,
        "ten_hang": ten_hang(nguoi, hang), "pro": hang in HANG_PRO, "luot_ngay": HAN_MUC[hang],
        "con_luot": con_luot(nguoi["id"], hang), "luot_pro_ngay": HAN_MUC_PRO[hang],
        "con_luot_pro": con_luot(nguoi["id"], hang, "pro"), "csrf": csrf_dang_xuat(ma_bam),
    })
    dau = _dau_giao_dien(hang)
    if request.cookies.get(COOKIE_DN) != dau:
        _dat_cookie(response, COOKIE_DN, dau, PHIEN_NGAY * 86400, httponly=False)
    return response


def dang_xuat():
    phien = phien_hien_tai()
    nguon = request.headers.get("Origin", "")
    if nguon and nguon != f"https://{HOST}" and not (not COOKIE_SECURE and nguon == f"http://{HOST}"):
        return _json({"loi": "Yêu cầu không hợp lệ."}, 403)
    if phien:
        gui = request.headers.get("X-HPL-CSRF", "")
        if not hmac.compare_digest(gui.encode(), csrf_dang_xuat(phien[0]).encode()):
            return _json({"loi": "Yêu cầu không hợp lệ."}, 403)
        dang_xuat_moi_noi(phien_tg=phien[0])
    response = _json({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(COOKIE_DN, path="/")
    return response


def theo_doi():
    """Nút Follow ở bảng chi tiết một nước. POST JSON {nuoc: "MM", theo: true|false}, header X-HPL-CSRF như đăng xuất.
    Danh sách lưu ở the_gioi_theo_doi gắn tài khoản; bản tin tuần do the_gioi_tuan.py gửi (README, mục Bảng tin thế giới)."""
    phien = phien_hien_tai()
    nguon = request.headers.get("Origin", "")
    if nguon and nguon != f"https://{HOST}" and not (not COOKIE_SECURE and nguon == f"http://{HOST}"):
        return _json({"loi": "Yêu cầu không hợp lệ."}, 403)
    if not phien:
        return _json({"loi": "Bạn cần đăng nhập bằng tài khoản hoangphucle.com để theo dõi."}, 401)
    ma_bam, nguoi, _ = phien
    if not hmac.compare_digest(request.headers.get("X-HPL-CSRF", "").encode(), csrf_dang_xuat(ma_bam).encode()):
        return _json({"loi": "Yêu cầu không hợp lệ."}, 403)
    if not take_slot("the-gioi-theo-doi", ((60, 600),)):
        return _json({"loi": "Thao tác nhiều quá. Đợi vài phút rồi thử lại."}, 429)
    du_lieu = request.get_json(silent=True)
    if not isinstance(du_lieu, dict) or not the_gioi_tuan.ma_hop_le(du_lieu.get("nuoc")) or not isinstance(du_lieu.get("theo"), bool):
        return _json({"loi": "Mã nước không hợp lệ."}, 400)
    nuoc = du_lieu["nuoc"]
    with transaction() as db:
        if du_lieu["theo"]:
            da_co = db.execute("SELECT 1 FROM the_gioi_theo_doi WHERE nguoi = ? AND nuoc = ?", (nguoi["id"], nuoc)).fetchone()
            if not da_co:
                if len(the_gioi_tuan.danh_sach(db, nguoi["id"])) >= the_gioi_tuan.THEO_TOI_DA:
                    return _json({"loi": f"Bạn đang theo dõi tối đa {the_gioi_tuan.THEO_TOI_DA} nước. Bỏ theo dõi bớt rồi thêm."}, 409)
                db.execute("INSERT INTO the_gioi_theo_doi (nguoi, nuoc, tao) VALUES (?, ?, ?)", (nguoi["id"], nuoc, utc_now()))
        else:
            db.execute("DELETE FROM the_gioi_theo_doi WHERE nguoi = ? AND nuoc = ?", (nguoi["id"], nuoc))
        cac = the_gioi_tuan.danh_sach(db, nguoi["id"])
    return _json({"ok": True, "theo_doi": cac, "kenh_tin": the_gioi_tuan.kenh_cua(nguoi)})


def selfhost_key():
    """Bản gốc hỏi đường này để biết trình duyệt có khoá desktop đang hiệu lực không (src/services/self-host-key.ts).
    Trả "active" cho người hạng Pro thì client mở các bảng Pro theo đúng cách bản gốc dành cho bản tự chạy; còn lại báo
    tính năng khoá desktop đã tắt (trang này không nhận khoá worldmonitor.app). POST, DELETE (lưu, xoá khoá) không làm gì."""
    phien = phien_hien_tai()
    if phien and phien[2] in HANG_PRO:
        return _json({"enabled": True, "status": "active", "stale": False, "verifiedAt": int(time.time() * 1000)})
    return _json({"enabled": False, "status": "disabled", "stale": False, "verifiedAt": None})


def _loi(status, ma, loi, **them):
    response = _json({"error": ma, "loi": loi})
    response.status_code = status
    for k, v in them.items():
        response.headers[k] = v
    return response


def _than_tom_tat():
    """Thân yêu cầu tóm tắt đã đổi nhà cung cấp, hay None nếu không phải tóm tắt nhiều tin. Client bản gốc chỉ gửi ollama,
    openrouter; bản tự chạy chỉ có đường LLM "generic" (Claude, xem the-gioi/va_llm.py)."""
    du_lieu = request.get_json(force=True, silent=True)
    if not isinstance(du_lieu, dict) or du_lieu.get("mode", "brief") not in ("brief", "analysis") or not du_lieu.get("headlines"):
        return None
    du_lieu["provider"] = "generic"
    return json.dumps(du_lieu).encode()


def _co_tom_tat(than):
    """Bản gốc báo lỗi mô hình bằng HTTP 200 với summary rỗng: không có chữ thì không tính lượt."""
    try:
        return bool(json.loads(than).get("summary"))
    except (ValueError, AttributeError):
        return False


def chuyen_tiep(nguoi_id=None, cot="so", kem_khoa=True, than=None, dung_duoc=None):
    """Gửi yêu cầu tới bảng tin kèm khoá vận hành (trừ khi kem_khoa là False), trả luồng trả lời ra từng đoạn (giữ SSE).
    than thay cho thân của trình duyệt. dung_duoc(nội dung) có thì đọc trọn câu trả lời và trả lại lượt nếu nó trả False."""
    khoa = os.environ.get("THE_GIOI_KHOA_VAN_HANH", "").strip() if kem_khoa else ""
    if kem_khoa and not khoa:
        if nguoi_id:
            tra_luot(nguoi_id, cot)
        return _loi(503, "NOT_CONFIGURED", "Tính năng này chưa được bật trên máy chủ.")
    goc = urlsplit(os.environ.get("THE_GIOI_WM_GOC", "http://127.0.0.1:3000"))
    header = {k: request.headers[k] for k in HEADER_DI if k in request.headers}
    header.update({
        "Host": HOST, "X-Forwarded-For": str(visitor_ip()), "X-Forwarded-Proto": "https",
    })
    if khoa:
        header["X-WorldMonitor-Key"] = khoa
    if than is None and request.method == "POST":
        than = request.get_data()
    duong = request.full_path if request.query_string else request.path
    try:
        ket_noi = http.client.HTTPConnection(goc.hostname, goc.port or 80, timeout=120)
        ket_noi.request(request.method, duong, body=than, headers=header)
        tra = ket_noi.getresponse()
    except OSError:
        if nguoi_id:
            tra_luot(nguoi_id, cot)
        return _loi(502, "UPSTREAM", "Bảng tin đang bận. Thử lại sau ít phút.")
    if dung_duoc:
        try:
            noi_dung = tra.read()
        except (OSError, http.client.HTTPException):
            if nguoi_id:
                tra_luot(nguoi_id, cot)
            return _loi(502, "UPSTREAM", "Bảng tin đang bận. Thử lại sau ít phút.")
        finally:
            ket_noi.close()
        if nguoi_id and (tra.status >= 400 or not dung_duoc(noi_dung)):
            tra_luot(nguoi_id, cot)
    elif nguoi_id and tra.status >= 400:
        tra_luot(nguoi_id, cot)  # Lỗi thì không tính lượt.

    def tung_doan():
        try:
            while True:
                doan = tra.read1(8192)
                if not doan:
                    break
                yield doan
        finally:
            ket_noi.close()

    response = Response(noi_dung if dung_duoc else tung_doan(), status=tra.status)
    for k in HEADER_VE:
        v = tra.getheader(k)
        if v:
            response.headers[k] = v
    if "text/event-stream" in (tra.getheader("Content-Type") or ""):
        response.headers["X-Accel-Buffering"] = "no"
    return response


def api_pro():
    if request.method not in ("GET", "POST"):
        return _loi(405, "METHOD", "Không hỗ trợ.")
    phien = phien_hien_tai()
    if not phien and request.path == DUONG_BAN_TIN:
        return chuyen_tiep(kem_khoa=False)
    if not phien:
        return _loi(401, "UNAUTHENTICATED", "Bạn cần đăng nhập bằng tài khoản hoangphucle.com.")
    _, nguoi, hang = phien
    if request.path == ANALYST:
        if request.method != "POST":
            return _loi(405, "METHOD", "Không hỗ trợ.")
        if not lay_luot(nguoi["id"], hang):
            return _loi(429, "QUOTA", f"Bạn đã dùng hết {HAN_MUC[hang]} lượt hỏi WM Analyst hôm nay. "
                                      "Lượt mới mở lại lúc 0 giờ (giờ Việt Nam).", **{"Retry-After": str(_giay_toi_mai())})
        return chuyen_tiep(nguoi["id"])
    if hang not in HANG_PRO:
        return _loi(403, "Pro subscription required", "Tính năng này dành cho hạng Thân thiết trở lên.")
    them = {}
    if request.path == DUONG_TOM_TAT:
        if request.method != "POST":
            return _loi(405, "METHOD", "Không hỗ trợ.")
        than = _than_tom_tat() if request.headers.get(DAU_NUT) else None
        if than is None:
            return _json({"summary": "", "model": "", "provider": "", "tokens": 0, "fallback": True, "error": "",
                          "errorType": "", "status": "SUMMARIZE_STATUS_SKIPPED", "statusDetail": ""})
        them = {"than": than, "dung_duoc": _co_tom_tat}
    if request.path in DUONG_PRO_AI:
        if not lay_luot(nguoi["id"], hang, "pro"):
            return _loi(429, "QUOTA", f"Bạn đã dùng hết {HAN_MUC_PRO[hang]} lượt phân tích AI (tóm tắt bảng, cổ phiếu, kịch bản, suy "
                                      "luận tình huống) hôm nay. Lượt mới mở lại lúc 0 giờ (giờ Việt Nam).",
                        **{"Retry-After": str(_giay_toi_mai())})
        return chuyen_tiep(nguoi["id"], "pro", **them)
    return chuyen_tiep()


DUONG_HPL = {
    "/hpl/dang-nhap": ("GET", dang_nhap),
    "/hpl/nhan": ("GET", nhan),
    "/hpl/toi": ("GET", toi),
    "/hpl/dang-xuat": ("POST", dang_xuat),
    "/hpl/theo-doi": ("POST", theo_doi),
}


def dung_host():
    return request.host.split(":")[0].lower() == HOST


@app.before_request
def _the_gioi():
    """Mọi yêu cầu tới the-gioi.hoangphucle.com dừng ở đây: chỉ các đường của module này, không lộ trang nào khác của
    hoangphucle.com. Chạy trước kiểm tra CSRF dạng form của trang (POST của bảng tin là JSON, có cách chống riêng)."""
    if not dung_host():
        return None
    if request.path in DUONG_HPL:
        phuong_thuc, ham = DUONG_HPL[request.path]
        if request.method != phuong_thuc:
            return _loi(405, "METHOD", "Không hỗ trợ.")
        return ham()
    if request.path == SELFHOST:
        return selfhost_key()
    if request.path == ANALYST or request.path in DUONG_PRO:
        request.max_content_length = THAN_TOI_DA
        return api_pro()
    return Response("Không có trang này.", 404, mimetype="text/plain")


app.before_request_funcs[None].remove(_the_gioi)
app.before_request_funcs[None].insert(0, _the_gioi)


# --- Trên hoangphucle.com ---


@app.get("/the-gioi/cap-ve")
def the_gioi_cap_ve():
    trang_thai = request.args.get("st", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", trang_thai):
        return redirect(f"https://{HOST}/hpl/dang-nhap")
    nguoi = lx.nguoi_hien_tai()
    if nguoi is None:
        return redirect(f"/dang-nhap?sau=/the-gioi/cap-ve%3Fst%3D{trang_thai}")
    phien_chinh = lx.phien_chinh_hien_tai()
    return redirect(f"https://{HOST}/hpl/nhan?ma={tao_ve(nguoi['id'], trang_thai, phien_chinh=phien_chinh)}")
