"""Báo cho người được nhắc (@tên) trong LaTeX Editor và các trang dùng chung tài khoản LaTeX (như /tham-khao).

Mỗi tài khoản tự chọn kênh nhận ở trang Tài khoản:
- Discord: webhook của chính họ (kênh hay máy chủ riêng). Chỉ nhận địa chỉ webhook của discord.com.
- Telegram: bấm nút nối, mở bot của trang với mã dùng một lần. Bot ghi lại chat của họ.
- Email: chỉ khi trang đã bật Resend (nhan_bai.enabled()), và phải bấm link xác nhận trong thư trước.

Gửi ở luồng nền, mỗi người nhận tối đa GIO_TOI_DA tin một giờ. Không bao giờ báo cho người không thuộc dự án.
"""
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request

import dich_vu
import nhan_bai
import spotify
import telegram

log = logging.getLogger("site.thong_bao")

DISCORD = re.compile(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d{5,25}/[\w-]{20,120}")
NHAC = re.compile(r"(?<![\w.@])@([a-z0-9][a-z0-9_.-]{1,40})", re.IGNORECASE)
GIO_TOI_DA = 20
TRICH = 300
MA_TG_PHUT = 30
TIMEOUT = 8
USER_AGENT = "hoangphucle.com/1.0 (+https://hoangphucle.com)"

_ten_bot = {"ten": None, "luc": 0.0}


def tim_nhac(noi_dung, ung_vien):
    """Các người được nhắc trong noi_dung, theo thứ tự xuất hiện, không lặp.
    ung_vien: {tên đăng nhập viết thường: giá trị}. Tên dính dấu chấm cuối câu (@minh.) vẫn nhận ra."""
    ra, da = [], set()
    for m in NHAC.finditer(noi_dung or ""):
        ten = m.group(1).lower()
        for thu in (ten, ten.rstrip("._-")):
            if thu in ung_vien and thu not in da:
                da.add(thu)
                ra.append(ung_vien[thu])
                break
    return ra


def ten_bot():
    """Tên bot Telegram của trang (để làm link t.me), hỏi getMe một lần mỗi ngày. Chưa bật bot thì None."""
    tg = dich_vu.telegram_client
    if tg is None or not getattr(tg, "token", ""):
        return None
    if time.time() - _ten_bot["luc"] < (86400 if _ten_bot["ten"] else 600):
        return _ten_bot["ten"]
    _ten_bot["luc"] = time.time()  # hỏi lỗi thì 10 phút sau mới hỏi lại, để trang Tài khoản không chậm
    try:
        me = telegram.call(tg.token, "getMe", timeout=5)
        _ten_bot["ten"] = str(me.get("username") or "") or None
    except telegram.TelegramError:
        pass
    return _ten_bot["ten"]


def email_bat():
    return nhan_bai.enabled()


# --- Gửi từng kênh. Lỗi thì ném ValueError có câu dễ hiểu. ---


def gui_discord(url, chu):
    if not DISCORD.fullmatch(url or ""):
        raise ValueError("địa chỉ webhook Discord không hợp lệ")
    du_lieu = json.dumps({"content": chu[:1900], "allowed_mentions": {"parse": []},
                          "username": "LaTeX Editor"}, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=du_lieu, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=spotify.tls_context()) as r:
            r.read(2048)
    except urllib.error.HTTPError as loi:
        if loi.code in (401, 403, 404):
            raise ValueError("Discord báo webhook không còn (có thể đã bị xoá)") from None
        raise ValueError(f"Discord trả lỗi {loi.code}") from None
    except (urllib.error.URLError, OSError):
        raise ValueError("không kết nối được tới Discord") from None


def gui_telegram(chat_id, chu):
    tg = dich_vu.telegram_client
    if tg is None or not getattr(tg, "token", ""):
        raise ValueError("bot Telegram của trang chưa bật")
    try:
        telegram.call(tg.token, "sendMessage", {"chat_id": chat_id, "text": telegram.fit(chu),
                                                "disable_web_page_preview": True})
    except telegram.TelegramError as loi:
        raise ValueError(f"Telegram: {loi}") from None


def gui_email(dia_chi, tieu_de, chu, link):
    if not email_bat():
        raise ValueError("email chưa bật trên trang")
    from html import escape
    html = (f"<p>{escape(chu).replace(chr(10), '<br>')}</p>"
            f"<p><a href=\"{escape(link)}\">Mở để xem</a></p>"
            "<p style=\"color:#777;font-size:13px\">Đổi cách nhận thông báo ở trang Tài khoản của LaTeX Editor.</p>")
    try:
        nhan_bai.send(dia_chi, tieu_de, html, chu + "\n\n" + link)
    except nhan_bai.SendError as loi:
        raise ValueError(str(loi)) from None


def gui_cho(nguoi, tieu_de, chu, link):
    """Gửi một tin tới mọi kênh người này đã cài. Trả về [(kênh, None hay câu lỗi)]."""
    ket_qua = []
    day_du = f"{chu}\n{link}"
    if nguoi["tb_discord"]:
        ket_qua.append(("Discord", _thu(gui_discord, nguoi["tb_discord"], day_du)))
    if nguoi["tb_telegram"]:
        ket_qua.append(("Telegram", _thu(gui_telegram, nguoi["tb_telegram"], day_du)))
    if nguoi["tb_email"]:
        ket_qua.append(("Email", _thu(gui_email, nguoi["tb_email"], tieu_de, chu, link)))
    return ket_qua


def _thu(ham, *doi):
    try:
        ham(*doi)
        return None
    except ValueError as loi:
        return str(loi)


# --- Báo khi được nhắc ---


def bao_nhac(db_path, nguoi_nhan_ids, tieu_de, chu, link, cho=True):
    """Gửi ở luồng nền (cho=False để chạy ngay, dùng khi kiểm thử)."""
    ids = [int(x) for x in dict.fromkeys(nguoi_nhan_ids)]
    if not ids:
        return
    if cho:
        threading.Thread(target=_bao_nhac, args=(db_path, ids, tieu_de, chu, link), daemon=True).start()
    else:
        _bao_nhac(db_path, ids, tieu_de, chu, link)


def _bao_nhac(db_path, ids, tieu_de, chu, link):
    try:
        db = sqlite3.connect(db_path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
    except sqlite3.Error:
        return
    try:
        bay_gio = time.time()
        for nguoi_id in ids:
            nguoi = db.execute("SELECT * FROM latex_nguoi WHERE id = ? AND khoa = 0", (nguoi_id,)).fetchone()
            if nguoi is None or nguoi["tb_tat"] or not (nguoi["tb_discord"] or nguoi["tb_telegram"] or nguoi["tb_email"]):
                continue
            da_gui = db.execute("SELECT COUNT(*) FROM latex_thong_bao WHERE nguoi = ? AND luc > ?",
                                (nguoi_id, bay_gio - 3600)).fetchone()[0]
            if da_gui >= GIO_TOI_DA:
                continue
            for kenh, loi in gui_cho(nguoi, tieu_de, chu, link):
                db.execute("INSERT INTO latex_thong_bao (nguoi, luc, kenh, ok) VALUES (?, ?, ?, ?)",
                           (nguoi_id, bay_gio, kenh, 0 if loi else 1))
                if loi:
                    log.warning("Không báo được qua %s: %s", kenh, loi)
        db.execute("DELETE FROM latex_thong_bao WHERE luc < ?", (bay_gio - 7 * 86400,))
    except sqlite3.Error as loi:
        log.warning("Thông báo nhắc tên gặp lỗi: %s", type(loi).__name__)
    finally:
        db.close()


def doan_nhac(ten_gui, noi, ten_du_an, noi_dung):
    """Câu báo gọn: ai nhắc bạn ở đâu, kèm trích đoạn."""
    trich = noi_dung.strip()
    if len(trich) > TRICH:
        trich = trich[:TRICH - 1] + "…"
    return f"{ten_gui} nhắc tới bạn trong {noi} của “{ten_du_an}”:\n{trich}"


# --- Nối Telegram ---


def ma_noi_telegram(db, nguoi_id):
    ma = "lx" + secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:14]
    db.execute("UPDATE latex_nguoi SET tb_ma_tg = ?, tb_ma_tg_han = ? WHERE id = ?",
               (ma, time.time() + MA_TG_PHUT * 60, nguoi_id))
    return ma


def noi_telegram(db, ma, chat_id):
    """Bot nhận '/start <ma>' từ một chat riêng: nối chat đó với tài khoản. Trả câu trả lời cho người nhắn."""
    if not re.fullmatch(r"lx[A-Za-z0-9]{6,20}", ma or ""):
        return None
    nguoi = db.execute("SELECT * FROM latex_nguoi WHERE tb_ma_tg = ?", (ma,)).fetchone()
    if nguoi is None or nguoi["tb_ma_tg_han"] < time.time():
        return "Mã nối đã hết hạn. Mở lại trang Tài khoản của LaTeX Editor và bấm Nối Telegram lần nữa nhé."
    db.execute("UPDATE latex_nguoi SET tb_telegram = ?, tb_ma_tg = '', tb_ma_tg_han = 0 WHERE id = ?",
               (str(chat_id), nguoi["id"]))
    return (f"Đã nối Telegram với tài khoản LaTeX Editor @{nguoi['ten_dang_nhap']}. "
            "Khi có người nhắc tới bạn, bot sẽ nhắn ở đây. Gỡ ở trang Tài khoản bất cứ lúc nào.")
