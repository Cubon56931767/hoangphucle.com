"""Nước theo dõi và bản tin tuần của Bảng tin thế giới (nút Follow, trang/the_gioi.py).

Người đăng nhập bấm Follow ở bảng chi tiết một nước thì nước đó vào the_gioi_theo_doi (gắn tài khoản LaTeX). Mỗi tuần,
từ 8 giờ sáng thứ Hai (giờ Việt Nam), việc nền lấy Bản tin quốc gia mà bảng tin đã có (get-country-intel-brief, qua cổng nội
bộ kèm khoá vận hành THE_GIOI_KHOA_VAN_HANH, tiếng Việt) rồi gửi:
1. qua email (Resend) nếu .env bật Resend và tài khoản có email đã xác nhận;
2. không thì qua bot Telegram nếu tài khoản đã nối Telegram;
3. không có kênh nào thì không gửi gì (nút Follow ghi rõ "sẽ gửi khi bật email"); có kênh sau đó trong cùng tuần thì gửi bù.
Mỗi người một dòng mỗi tuần ở the_gioi_tin_tuan, nên khởi động lại trang không gửi hai lần; gửi lỗi thì thử lại tối đa
LAN_TOI_DA lần (mỗi lần cách CACH_LAN_THU). Tài khoản tạm tắt thông báo (tb_tat) hay bị khoá thì bỏ qua.
"""
import http.client
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime
from urllib.parse import quote, urlsplit

import dich_vu
import thong_bao
from app import THE_GIOI_URL
from gio import TIMEZONE

log = logging.getLogger("site.the_gioi_tuan")

THEO_TOI_DA = 10  # Số nước một người theo dõi, để bản tin tuần không quá dài và không tốn lượt AI.
GIO_GUI = 8
LAN_TOI_DA = 3
CACH_LAN_THU = 6 * 3600  # Giây giữa hai lần thử lại khi gửi chưa được (bảng tin bận, chưa có bản tin).
KIEM_GIAY = 900
MA_NUOC = re.compile(r"[A-Z]{2}")
TIMEOUT_BAN_TIN = 120


def ma_hop_le(ma):
    return isinstance(ma, str) and bool(MA_NUOC.fullmatch(ma))


def co_telegram():
    tg = dich_vu.telegram_client
    return tg is not None and bool(getattr(tg, "token", ""))


def kenh_cua(nguoi):
    """Kênh gửi bản tin tuần cho một dòng latex_nguoi: "email", "telegram", "tat" (đang tắt thông báo), hay "cho-bat-email"
    (chưa có kênh nào dùng được; email chưa bật ở trang nên khách ghi nhận theo dõi, tin sẽ tới khi bật)."""
    if nguoi["tb_tat"]:
        return "tat"
    if thong_bao.email_bat() and nguoi["tb_email"]:
        return "email"
    if nguoi["tb_telegram"] and co_telegram():
        return "telegram"
    return "cho-bat-email"


def danh_sach(db, nguoi_id):
    return [r[0] for r in db.execute("SELECT nuoc FROM the_gioi_theo_doi WHERE nguoi = ? ORDER BY tao, nuoc", (nguoi_id,))]


def tuan_cua(bay_gio):
    nam, tuan, _ = bay_gio.isocalendar()
    return f"{nam}-W{tuan:02d}"


def den_gio(bay_gio):
    """Từ 8 giờ sáng thứ Hai tới hết Chủ nhật của tuần đó (gửi bù khi trang tắt đúng sáng thứ Hai)."""
    return bay_gio.weekday() > 0 or bay_gio.hour >= GIO_GUI


def lay_ban_tin(ma_nuoc, lang="vi"):
    """Bản tin quốc gia có sẵn ở bảng tin: (tên nước, nội dung), hay None khi bảng tin chưa trả được."""
    khoa = os.environ.get("THE_GIOI_KHOA_VAN_HANH", "").strip()
    if not khoa or not ma_hop_le(ma_nuoc):
        return None
    goc = urlsplit(os.environ.get("THE_GIOI_WM_GOC", "http://127.0.0.1:3000"))
    host = urlsplit(THE_GIOI_URL).hostname or "the-gioi.hoangphucle.com"
    duong = f"/api/intelligence/v1/get-country-intel-brief?country_code={quote(ma_nuoc)}&lang={quote(lang)}"
    ket_noi = None
    try:
        ket_noi = http.client.HTTPConnection(goc.hostname, goc.port or 80, timeout=TIMEOUT_BAN_TIN)
        ket_noi.request("GET", duong, headers={"Host": host, "X-Forwarded-Proto": "https", "X-WorldMonitor-Key": khoa,
                                               "Accept": "application/json", "User-Agent": "hoangphucle.com/the-gioi-tuan"})
        tra = ket_noi.getresponse()
        than = tra.read(512 * 1024)
        if tra.status != 200:
            return None
        du_lieu = json.loads(than)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        if ket_noi:
            ket_noi.close()
    noi_dung = str(du_lieu.get("brief") or "").strip()
    if not noi_dung:
        return None
    return str(du_lieu.get("countryName") or du_lieu.get("country_name") or ma_nuoc), noi_dung


def link_nuoc(ma_nuoc):
    return f"{THE_GIOI_URL.rstrip('/')}/?country={ma_nuoc}"


def soan_email(cac):
    """cac: [(mã, tên, nội dung)]. Trả (tiêu đề, nội dung chữ, link chung)."""
    ten = ", ".join(t for _, t, _ in cac)
    chu = "\n\n".join(f"{t}\n{n}\n{link_nuoc(m)}" for m, t, n in cac)
    return f"Bản tin tuần: {ten}", chu, link_nuoc(cac[0][0])


def gui_tuan(db, nguoi, tuan, lay=lay_ban_tin, gui_email=thong_bao.gui_email, gui_telegram=thong_bao.gui_telegram):
    """Gửi bản tin tuần cho một người. Trả về tên kênh đã gửi, hay None nếu chưa gửi (không kênh, chưa có bản tin, lỗi)."""
    kenh = kenh_cua(nguoi)
    if kenh not in ("email", "telegram"):
        return None
    cac = []
    for ma in danh_sach(db, nguoi["id"]):
        kq = lay(ma)
        if kq:
            cac.append((ma, kq[0], kq[1]))
    if not cac:
        return None
    if kenh == "email":
        tieu_de, chu, link = soan_email(cac)
        gui_email(nguoi["tb_email"], tieu_de, chu, link)
    else:
        for ma, ten, noi_dung in cac:
            gui_telegram(nguoi["tb_telegram"], f"Bản tin tuần: {ten}\n\n{noi_dung}\n{link_nuoc(ma)}")
    return kenh


def chay_tuan(db, bay_gio=None, **kw):
    """Một vòng kiểm: tới giờ thì gửi cho người chưa nhận trong tuần này. Trả về số người đã gửi."""
    bay_gio = bay_gio or datetime.now(TIMEZONE)
    if not den_gio(bay_gio):
        return 0
    tuan, da_gui = tuan_cua(bay_gio), 0
    db.execute("DELETE FROM the_gioi_tin_tuan WHERE luc < ?", (time.time() - 60 * 86400,))
    for nguoi in db.execute("SELECT * FROM latex_nguoi WHERE khoa = 0 AND id IN (SELECT nguoi FROM the_gioi_theo_doi)").fetchall():
        dong = db.execute("SELECT ok, lan, luc FROM the_gioi_tin_tuan WHERE nguoi = ? AND tuan = ?", (nguoi["id"], tuan)).fetchone()
        if dong and (dong["ok"] or dong["lan"] >= LAN_TOI_DA or time.time() - dong["luc"] < CACH_LAN_THU):
            continue
        if kenh_cua(nguoi) not in ("email", "telegram"):
            continue
        try:
            kenh = gui_tuan(db, nguoi, tuan, **kw)
        except ValueError as loi:
            log.warning("Bản tin tuần chưa gửi được: %s", loi)
            kenh = None
        lan = (dong["lan"] if dong else 0) + 1
        db.execute("INSERT INTO the_gioi_tin_tuan (nguoi, tuan, kenh, ok, lan, luc) VALUES (?, ?, ?, ?, ?, ?) "
                   "ON CONFLICT(nguoi, tuan) DO UPDATE SET kenh = excluded.kenh, ok = excluded.ok, lan = excluded.lan, "
                   "luc = excluded.luc", (nguoi["id"], tuan, kenh or "", 1 if kenh else 0, lan, time.time()))
        da_gui += 1 if kenh else 0
    return da_gui


def loop(db_path):
    """Chạy trong serve.py (qua viec_nen.the_gioi_tuan_loop): 15 phút xem một lần."""
    while True:
        try:
            db = sqlite3.connect(db_path, timeout=10, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                n = chay_tuan(db)
                if n:
                    log.info("Đã gửi bản tin tuần Bảng tin thế giới cho %d người", n)
            finally:
                db.close()
        except Exception as loi:  # Lỗi lạ không được làm chết luồng.
            log.warning("Bản tin tuần Bảng tin thế giới lỗi: %s", type(loi).__name__)
        time.sleep(KIEM_GIAY)
