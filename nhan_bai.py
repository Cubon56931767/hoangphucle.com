"""Nhận bài phân tích qua email: khách để lại email, bấm nút xác nhận trong thư, rồi mỗi sáng Chủ nhật nhận một thư
tóm tắt các bài mới trong tuần, có link huỷ một chạm.

Gửi thư qua Resend (https://resend.com, gói miễn phí 100 thư mỗi ngày, 3.000 thư mỗi tháng, 10 lần gọi mỗi giây).
Tắt hẳn khi .env chưa có NHAN_BAI_RESEND_KEY và NHAN_BAI_GUI_TU (địa chỉ gửi, ví dụ bai@hoangphucle.com;
tên hiện là SENDER_NAME): ô đăng ký
không hiện, việc nền không gửi gì. Chỉ gửi tới Resend địa chỉ người nhận và nội dung thư, không gì khác.

Bảng nhan_bai giữ email, mã bí mật (link xác nhận, link huỷ), trạng thái và lần gửi gần nhất. Huỷ thì xoá email luôn,
chỉ giữ một dòng trống đã huỷ để thư cũ bấm lại vẫn báo "đã huỷ". Không lưu IP, không đếm mở thư, không gắn mã theo dõi.
"""
import html
import json
import logging
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from gio import TIMEZONE
from spotify import tls_context

log = logging.getLogger("site.nhan_bai")

API_URL = "https://api.resend.com/emails"
SENDER_NAME = "Hoàng Phúc"
TIMEOUT_SECONDS = 15
EMAIL_MAX = 254
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                   r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+")
TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
# Thư xác nhận: mỗi ngày gửi tối đa ngần này (giữ phần lớn hạn mức 100 thư/ngày cho thư tuần), mỗi email một thư mỗi giờ.
CONFIRM_PER_DAY = 30
CONFIRM_GAP_SECONDS = 3600
PENDING_DAYS = 7  # Không xác nhận sau 7 ngày thì xoá.
# Thư tuần: sáng Chủ nhật từ 9 giờ (sau bài tuần 7:43), giờ Việt Nam. Bài trong 7 ngày qua chưa gửi lần nào.
WEEKDAY = 6
HOUR = 9
SEND_GAP_SECONDS = 0.25  # Dưới hạn 10 lần gọi mỗi giây của Resend.
DAILY_LIMIT = 95  # Gói miễn phí 100 thư/ngày (tính theo ngày UTC). Hết lượt thì phần còn lại đi vào giờ sau, ngày sau.
CHECK_SECONDS = 15 * 60
POSTS_MAX = 8
LAST_WEEK = "nhan_bai_tuan"  # settings: ngày Chủ nhật (YYYY-MM-DD) của đợt thư tuần gần nhất.
SENT_TODAY = "nhan_bai_hom_nay"  # settings: "YYYY-MM-DD số" thư đã gửi trong ngày UTC.

SCHEMA = """
CREATE TABLE IF NOT EXISTS nhan_bai (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL DEFAULT '',
    token TEXT NOT NULL UNIQUE,
    trang_thai TEXT NOT NULL DEFAULT 'cho' CHECK (trang_thai IN ('cho', 'co', 'huy')),
    tao_luc TEXT NOT NULL,
    xac_nhan_luc TEXT NOT NULL DEFAULT '',
    thu_xac_nhan_luc REAL NOT NULL DEFAULT 0,
    gui_tuan TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS nhan_bai_email ON nhan_bai (email) WHERE email != '';
"""


class SendError(Exception):
    """Resend từ chối hay không trả lời. quota=True khi hết lượt (429), để dừng đợt gửi và thử lại sau."""

    def __init__(self, message, quota=False):
        super().__init__(message)
        self.quota = quota


def enabled():
    return bool(os.environ.get("NHAN_BAI_RESEND_KEY", "").strip() and os.environ.get("NHAN_BAI_GUI_TU", "").strip())


def clean_email(text):
    """Email đã chuẩn hoá (chữ thường), hay None khi không giống email."""
    text = str(text or "").strip().lower()
    if len(text) > EMAIL_MAX or not EMAIL.fullmatch(text) or ".." in text:
        return None
    return text


def valid_token(token):
    return bool(token) and bool(TOKEN.fullmatch(token))


def send(to, subject, html_body, text_body, headers=None):
    """Gửi một thư qua Resend. Lỗi thì ném SendError (không ghi email người nhận vào log)."""
    sender = os.environ["NHAN_BAI_GUI_TU"].strip()
    if "<" not in sender:
        sender = f"{SENDER_NAME} <{sender}>"  # .env chỉ giữ địa chỉ (nhap_env.py không nhận dấu cách, chữ có dấu).
    payload = {"from": sender, "to": [to], "subject": subject,
               "html": html_body, "text": text_body}
    reply = os.environ.get("NHAN_BAI_TRA_LOI", "").strip()
    if reply:
        payload["reply_to"] = reply
    if headers:
        payload["headers"] = headers
    request = urllib.request.Request(
        API_URL, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + os.environ["NHAN_BAI_RESEND_KEY"].strip(),
                 "Content-Type": "application/json", "User-Agent": "hoangphucle.com"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
            response.read(4096)
    except urllib.error.HTTPError as error:
        raise SendError(f"Resend trả lỗi {error.code}", quota=error.code == 429) from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SendError(f"Không gọi được Resend: {type(error).__name__}") from None


# --- Đăng ký, xác nhận, huỷ ---


def subscribe(db, email, now=None):
    """Ghi email (chưa xác nhận). Trả về (token cần gửi thư xác nhận, hay None khi không gửi lần này).
    Email đã nhận bài thì không gửi gì, và trang vẫn trả lời như mọi lần, để không ai dò được email nào đã đăng ký."""
    now = now or time.time()
    stamp = datetime.fromtimestamp(now, TIMEZONE).isoformat(timespec="seconds")
    db.execute("DELETE FROM nhan_bai WHERE trang_thai = 'cho' AND tao_luc < ?",
               (datetime.fromtimestamp(now - PENDING_DAYS * 86400, TIMEZONE).isoformat(timespec="seconds"),))
    row = db.execute("SELECT * FROM nhan_bai WHERE email = ?", (email,)).fetchone()
    if row and row["trang_thai"] == "co":
        return None
    if row and now - row["thu_xac_nhan_luc"] < CONFIRM_GAP_SECONDS:
        return None
    day_start = now - 86400
    sent = db.execute("SELECT COUNT(*) FROM nhan_bai WHERE thu_xac_nhan_luc > ?", (day_start,)).fetchone()[0]
    if sent >= CONFIRM_PER_DAY:
        return None
    if row:
        db.execute("UPDATE nhan_bai SET thu_xac_nhan_luc = ? WHERE id = ?", (now, row["id"]))
        return row["token"]
    token = secrets.token_urlsafe(24)
    db.execute("INSERT INTO nhan_bai (email, token, tao_luc, thu_xac_nhan_luc) VALUES (?, ?, ?, ?)",
               (email, token, stamp, now))
    return token


def find(db, token):
    if not valid_token(token):
        return None
    return db.execute("SELECT * FROM nhan_bai WHERE token = ?", (token,)).fetchone()


def confirm(db, token, now=None):
    """Xác nhận. Trả về dòng sau khi xác nhận, hay None khi mã không có (hoặc đã huỷ)."""
    row = find(db, token)
    if row is None or row["trang_thai"] == "huy":
        return None
    if row["trang_thai"] == "cho":
        stamp = datetime.fromtimestamp(now or time.time(), TIMEZONE).isoformat(timespec="seconds")
        db.execute("UPDATE nhan_bai SET trang_thai = 'co', xac_nhan_luc = ? WHERE id = ?", (stamp, row["id"]))
    return find(db, token)


def unsubscribe(db, token):
    """Huỷ: xoá email, giữ dòng trống đã huỷ để link cũ vẫn báo đã huỷ. Trả về True khi mã có thật."""
    row = find(db, token)
    if row is None:
        return False
    db.execute("UPDATE nhan_bai SET trang_thai = 'huy', email = '' WHERE id = ?", (row["id"],))
    return True


def counts(db):
    rows = db.execute("SELECT trang_thai, COUNT(*) FROM nhan_bai GROUP BY trang_thai").fetchall()
    found = {"cho": 0, "co": 0, "huy": 0}
    found.update({row[0]: row[1] for row in rows})
    return found


# --- Nội dung thư ---


def _wrap(body_html, footer_html):
    return ("<!DOCTYPE html><html lang=\"vi\"><body style=\"margin:0;padding:24px;background:#f6f6f4;"
            "font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#1a1a1a;line-height:1.55\">"
            "<div style=\"max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e3e3df;"
            f"border-radius:10px;padding:24px\">{body_html}</div>"
            f"<p style=\"max-width:560px;margin:16px auto 0;font-size:12px;color:#6b6b66\">{footer_html}</p>"
            "</body></html>")


def confirm_mail(site_url, token):
    link = f"{site_url}/nhan-bai/xac-nhan/{token}"
    subject = "Xác nhận nhận bài phân tích từ hoangphucle.com"
    body = ("<p>Chào bạn,</p><p>Ai đó (chắc là bạn) vừa để lại email này ở hoangphucle.com để nhận bài phân tích "
            "vĩ mô và chứng khoán mỗi sáng Chủ nhật.</p>"
            f"<p><a href=\"{html.escape(link)}\" style=\"display:inline-block;padding:10px 18px;background:#1a1a1a;"
            "color:#ffffff;border-radius:6px;text-decoration:none\">Xác nhận nhận bài</a></p>"
            "<p>Nếu không phải bạn, cứ bỏ qua thư này. Không bấm thì sau 7 ngày email tự bị xoá.</p>"
            "<p>Hoàng Phúc</p>")
    text = ("Chào bạn,\n\nAi đó (chắc là bạn) vừa để lại email này ở hoangphucle.com để nhận bài phân tích "
            f"mỗi sáng Chủ nhật.\n\nXác nhận: {link}\n\nNếu không phải bạn, cứ bỏ qua thư này. "
            "Không bấm thì sau 7 ngày email tự bị xoá.\n\nHoàng Phúc\n")
    return subject, _wrap(body, "Thư này gửi một lần, vì có người để lại email ở hoangphucle.com."), text


def week_posts(posts, sunday):
    """Bài công khai (tiếng Việt) ra từ thứ Hai tới hết Chủ nhật này, mới trước."""
    start = sunday - timedelta(days=6)
    return [post for post in posts if post.get("lang", "vi") == "vi" and start <= post["date"] <= sunday][:POSTS_MAX]


def week_mail(site_url, token, posts, sunday):
    start = sunday - timedelta(days=6)
    span = f"{start.day}/{start.month} đến {sunday.day}/{sunday.month}/{sunday.year}"
    subject = (f"Bài phân tích tuần {span}: {posts[0]['title']}" if len(posts) == 1
               else f"{len(posts)} bài phân tích tuần {span}")
    stop = f"{site_url}/nhan-bai/huy/{token}"
    items_html, items_text = [], []
    for post in posts:
        link = f"{site_url}/phan-tich/{post['slug']}"
        meta = f"{post['kind_name']} · {post['date']:%d/%m/%Y} · đọc khoảng {post['minutes']} phút"
        items_html.append(
            f"<div style=\"margin:0 0 20px\"><p style=\"margin:0;font-size:12px;color:#6b6b66\">{html.escape(meta)}</p>"
            f"<p style=\"margin:4px 0;font-size:17px;font-weight:700\"><a href=\"{html.escape(link)}\" "
            f"style=\"color:#1a1a1a\">{html.escape(post['title'])}</a></p>"
            f"<p style=\"margin:0\">{html.escape(post['summary'])}</p></div>")
        items_text.append(f"{post['title']}\n{meta}\n{post['summary']}\n{link}\n")
    body = (f"<p style=\"margin:0 0 18px\">Chào bạn, đây là bài mình viết tuần {html.escape(span)}.</p>"
            + "".join(items_html)
            + f"<p style=\"margin:0\">Mọi bài: <a href=\"{site_url}/phan-tich\">hoangphucle.com/phan-tich</a></p>"
            "<p>Hoàng Phúc</p>")
    footer = (f"Bạn nhận thư này vì đã đăng ký ở hoangphucle.com. <a href=\"{html.escape(stop)}\" "
              "style=\"color:#6b6b66\">Huỷ nhận bài</a> (một chạm, email được xoá ngay). "
              "Bài viết để tìm hiểu, không phải lời khuyên đầu tư.")
    text = (f"Chào bạn, đây là bài mình viết tuần {span}.\n\n" + "\n".join(items_text)
            + f"\nMọi bài: {site_url}/phan-tich\n\nHoàng Phúc\n\n"
            f"Huỷ nhận bài (email được xoá ngay): {stop}\nBài viết để tìm hiểu, không phải lời khuyên đầu tư.\n")
    headers = {"List-Unsubscribe": f"<{stop}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return subject, _wrap(body, footer), text, headers


# --- Đợt thư tuần ---


def this_sunday(now):
    """Ngày Chủ nhật của đợt thư gần nhất đã tới giờ gửi, tính lúc now (giờ Việt Nam)."""
    local = datetime.fromtimestamp(now, TIMEZONE)
    sunday = local.date() - timedelta(days=(local.weekday() - WEEKDAY) % 7)
    if sunday == local.date() and local.hour < HOUR:
        sunday -= timedelta(days=7)
    return sunday


def _setting(db, key):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else ""


def _set(db, key, value):
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
               (key, value))


def _left_today(db, now):
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()  # Resend tính hạn mức theo ngày UTC.
    saved = _setting(db, SENT_TODAY).split()
    used = int(saved[1]) if len(saved) == 2 and saved[0] == day and saved[1].isdigit() else 0
    return day, DAILY_LIMIT - used, used


def note_sent(db, now, count=1):
    day, _, used = _left_today(db, now)
    _set(db, SENT_TODAY, f"{day} {used + count}")


def run_week(db, posts, site_url, now=None, sender=send, pause=SEND_GAP_SECONDS):
    """Gửi thư tuần cho người đã xác nhận mà chưa nhận đợt này. Gửi được bao nhiêu thì ghi bấy nhiêu, nên dừng giữa
    chừng (hết lượt, mất mạng, khởi động lại) thì lần sau gửi tiếp phần còn lại. Trả về số thư đã gửi.
    Tuần không có bài mới thì không gửi."""
    now = now or time.time()
    sunday = this_sunday(now)
    if (datetime.fromtimestamp(now, TIMEZONE).date() - sunday).days > 2:
        return 0  # Quá thứ Ba thì bỏ đợt đó, không gửi thư tuần cũ.
    chosen = week_posts(posts, sunday)
    if not chosen:
        return 0
    week = sunday.isoformat()
    _set(db, LAST_WEEK, week)
    sent = 0
    for row in db.execute("SELECT id, email, token FROM nhan_bai WHERE trang_thai = 'co' AND email != '' "
                          "AND gui_tuan != ? ORDER BY id", (week,)).fetchall():
        _, left, _ = _left_today(db, now)
        if left <= 0:
            break
        subject, body, text, headers = week_mail(site_url, row["token"], chosen, sunday)
        try:
            sender(row["email"], subject, body, text, headers)
        except SendError as error:
            log.warning("Thư tuần dừng: %s", error)
            break
        db.execute("UPDATE nhan_bai SET gui_tuan = ? WHERE id = ?", (week, row["id"]))
        note_sent(db, now)
        sent += 1
        time.sleep(pause)
    if sent:
        log.info("Đã gửi %d thư tuần %s", sent, week)
    return sent


def loop(db_path, posts, site_url):
    """Chạy trong serve.py: 15 phút xem một lần, tới sáng Chủ nhật thì gửi thư tuần. Tắt khi chưa có khoá Resend."""
    if not enabled():
        return
    while True:
        try:
            db = sqlite3.connect(db_path, timeout=5, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                run_week(db, posts(), site_url)
            finally:
                db.close()
        except Exception as error:  # Lỗi lạ không được làm chết luồng: thử lại lần sau.
            log.warning("Thư tuần lỗi: %s", type(error).__name__)
        time.sleep(CHECK_SECONDS)
