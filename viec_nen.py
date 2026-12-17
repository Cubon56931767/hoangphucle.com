"""Các việc chạy nền (serve.py mở mỗi việc một luồng): nhịp tim, vĩ mô, đăng bài phân tích, bản tin sáng, báo vé,
hộp thư bot Telegram, sao lưu và báo giá. Nhập sau app, vì dùng các hàm của app.py."""
import json
import logging
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone

import alerts
import bangtin
import dich_vu
import dien_nang
import hop_thu
import kenh
import library
import lich
import nhat_ky
import phan_tich
import portfolio
import prices
import san_ve_theo_doi
import sao_luu
import sao_luu_r2
import server_status
import telegram
import the_gioi_tuan
import thong_bao
import tro_ly
import vi_mo
import weather
from app import (
    BASE_DIR, DB_PATH, HEARTBEATS_PER_DAY, HEARTBEAT_SECONDS, LIBRARY_DIR, NOW_VALUE_MAX, PORTFOLIO_CAPITAL, SITE_URL,
    TIMEZONE, UPTIME_DAYS, VISITS_KEEP_DAYS, WEEKDAYS, calendar_groups, clean_line, decide_meeting, extra_codes,
    followed_codes, load_reading, pick_varied_news, raw_setting, save_now_fields, today_vn, utc_now,
)


DISK_WARN_PERCENT = 90
VIEWS_KEEP_DAYS = 400
MACRO_CHECK_SECONDS = 600


# --- Lịch sử máy chạy ---


def record_heartbeat(now=None):
    """Ghi nhận máy đang chạy. Mỗi 5 phút có một ô, ghi hai lần vào cùng ô cũng không sao."""
    slot = int((time.time() if now is None else now) // HEARTBEAT_SECONDS)
    db = sqlite3.connect(DB_PATH, timeout=5)
    try:
        with db:
            db.execute("INSERT OR IGNORE INTO heartbeats (slot) VALUES (?)", (slot,))
            db.execute(
                "DELETE FROM heartbeats WHERE slot < ?", (slot - (UPTIME_DAYS + 1) * HEARTBEATS_PER_DAY,)
            )
    finally:
        db.close()


def record_portfolio_day(now=None, board=None):
    """Sau giờ đóng cửa mỗi ngày giao dịch, ghi tổng tài sản và chỉ số VN30 một lần, để vẽ biểu đồ.
    Chỉ ghi khi đã có giá của mọi mã đang giữ và có chỉ số. Chưa đủ thì 5 phút sau thử lại."""
    now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    board = board or dich_vu.price_board
    if now.weekday() >= 5 or (now.hour, now.minute) < (15, 5):
        return False
    db = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        day = now.date().isoformat()
        if db.execute("SELECT 1 FROM portfolio_daily WHERE day = ?", (day,)).fetchone():
            return False
        trades = [dict(row) for row in db.execute("SELECT * FROM paper_trades ORDER BY traded_on, id")]
        if not trades:
            return False
        board.set_extra(extra_codes(db))
        index = board.index.current()
        quotes = board.quotes()
        capital_row = db.execute("SELECT value FROM settings WHERE key = 'portfolio_capital'").fetchone()
        capital = int(capital_row[0]) if capital_row and capital_row[0].isdigit() else PORTFOLIO_CAPITAL
        result = portfolio.summary(trades, capital, quotes)
        vn30 = alerts.index_number(index["data"]["value"]) if index else None
        if result["unpriced"] or not vn30:
            return False
        db.execute("INSERT INTO portfolio_daily (day, total, vn30) VALUES (?, ?, ?)", (day, result["total"], vn30))
        return True
    finally:
        db.close()


def heartbeat_loop():
    """Chạy suốt trong serve.py. Lỗi một lần không được làm dừng cả vòng lặp."""
    while True:
        try:
            record_heartbeat()
        except Exception as error:
            logging.getLogger("site.uptime").warning("Không ghi được nhịp: %s", type(error).__name__)
        try:
            dien_nang.record(DB_PATH)  # Độ bận của 5 phút này, để ước tính tiền điện (dien_nang.py).
        except Exception as error:
            logging.getLogger("site.uptime").warning("Không ghi được độ bận để tính điện: %s", type(error).__name__)
        try:
            record_portfolio_day()
        except Exception as error:
            logging.getLogger("site.portfolio").warning("Không ghi được danh mục: %s", type(error).__name__)
        try:
            record_diary()
        except Exception as error:
            logging.getLogger("site.uptime").warning("Không ghi được nhật ký ngày: %s", type(error).__name__)
        try:
            check_disk()
        except Exception as error:
            logging.getLogger("site.uptime").warning("Không kiểm tra được ổ đĩa: %s", type(error).__name__)
        # Riêng một khối: Telegram lỗi lúc báo ổ đầy không được làm số đếm và nhật ký có IP không bao giờ được xoá.
        try:
            purge_old_views()
        except Exception as error:
            logging.getLogger("site.uptime").warning("Không xoá được lượt xem cũ: %s", type(error).__name__)
        time.sleep(HEARTBEAT_SECONDS - time.time() % HEARTBEAT_SECONDS + 1)


def record_diary(now=None):
    """Ghi số liệu lúc này (VN-Index, thời tiết, độ bận) vào dòng nhật ký của hôm nay, 5 phút một lần."""
    day = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date()
    db = sqlite3.connect(DB_PATH, timeout=5)
    try:
        with db:
            nhat_ky.record_live(db, day, dich_vu.market_client.current(), weather.current(allow_network=True),
                                server_status.snapshot())
    finally:
        db.close()


def macro_loop():
    """Chạy suốt trong serve.py: 10 phút xem một lần, nguồn nào tới hạn thì lấy lại (vi_mo.refresh)."""
    while True:
        try:
            db = sqlite3.connect(DB_PATH, timeout=5)
            try:
                vi_mo.refresh(db)
            finally:
                db.close()
        except Exception as error:
            logging.getLogger("site.vi_mo").warning("Không cập nhật được bảng vĩ mô: %s", type(error).__name__)
        time.sleep(MACRO_CHECK_SECONDS)


# --- Trợ lý riêng qua Telegram: bản tin sáng, trạng thái, chi tiêu, hồ sơ du học ---


def raw_db():
    db = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def telegram_send(text):
    telegram.call(dich_vu.telegram_client.token, "sendMessage",
                  {"chat_id": dich_vu.telegram_client.chat_id, "text": text, "disable_web_page_preview": True})


def warm_prices():
    """Gọi các nguồn để bảng giá lấy số mới ở nền, trước khi soạn bản tin."""
    db = raw_db()
    try:
        dich_vu.price_board.set_extra(extra_codes(db))
        lich.corporate(followed_codes(db)[1], today_vn())  # Lịch đã quá 12 tiếng thì lấy lại ở nền, kịp cho bản tin.
    finally:
        db.close()
    for feed in (dich_vu.price_board.index, dich_vu.price_board.stocks, dich_vu.price_board.gold, dich_vu.price_board.fx, dich_vu.price_board.crypto):
        feed.current()


def compose_brief(db=None, now=None):
    """Bản tin buổi sáng. Phần nào chưa có số thì ghi rõ, không đoán."""
    own = db is None
    db = db or raw_db()
    try:
        now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
        lines = [f"Bản tin sáng {WEEKDAYS[now.weekday()]} {now:%d/%m/%Y}"]
        index = dich_vu.price_board.index.current()
        lines.append(f"VN30: {index['data']['value']} ({index['data']['change']}), phiên {index['data']['date']}"
                     if index else "VN30: chưa có số.")
        gold = alerts.current_value("gold", "", dich_vu.price_board)
        lines.append(f"Vàng miếng SJC (PNJ), giá bán: {prices.money(gold, 1)} triệu đồng một lượng" if gold
                     else "Vàng: chưa có số.")
        usd = alerts.current_value("fx", "USD", dich_vu.price_board)
        lines.append(f"USD Vietcombank bán: {prices.money(usd)} đồng" if usd else "Tỷ giá: chưa có số.")
        btc = alerts.current_value("crypto", "BTC", dich_vu.price_board)
        if btc:
            lines.append(f"Bitcoin: {prices.money(btc)} USD")
        trades = [dict(row) for row in db.execute("SELECT * FROM paper_trades ORDER BY traded_on, id")]
        if trades:
            capital = raw_setting(db, "portfolio_capital")
            try:
                result = portfolio.summary(trades, int(capital) if capital.isdigit() else PORTFOLIO_CAPITAL,
                                           dich_vu.price_board.quotes())
                lines.append(f"Danh mục mô phỏng: {prices.money(result['total'])} đồng "
                             f"({prices.signed(result['return_pct'], 2, '%')})")
            except portfolio.TradeError:
                pass
        today = now.date()
        lines.append("")
        try:
            week, corporate_ok = calendar_groups(db, today, lich.BRIEF_DAYS, private=True)
            lines += lich.brief_lines(week, corporate_ok, SITE_URL)
        except Exception as error:  # Nguồn không chính thức trả dữ liệu lạ thì bản tin vẫn phải đi.
            logging.getLogger("site.lich").warning("Không soạn được lịch cho bản tin: %s", type(error).__name__)
            lines.append(f"Lịch {lich.BRIEF_DAYS} ngày tới: chưa lấy được.")
        deadlines = tro_ly.upcoming_deadlines(db, today, 14)
        if deadlines:
            lines.append("")
            lines.append("Hạn nộp hồ sơ trong 14 ngày:")
            lines += [f"- {tro_ly.deadline_line(item)}" for item in deadlines]
        try:
            flights = san_ve_theo_doi.brief_lines(db, now)
        except Exception as error:  # Phần săn vé lỗi thì bản tin vẫn đi, chỉ thiếu mục này.
            logging.getLogger("site.san_ve").warning("Không soạn được mục vé cho bản tin: %s", type(error).__name__)
            flights = []
        if flights:
            lines.append("")
            lines += flights
        try:
            letters = hop_thu.brief_lines(db, today, SITE_URL)
        except sqlite3.Error:  # Hộp thư thời gian lỗi thì bản tin vẫn đi, chỉ thiếu dòng này.
            letters = []
        if letters:
            lines.append("")
            lines += letters
        yesterday = (today - timedelta(days=1)).isoformat()
        spent = db.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE kind = 'chi' AND spent_on = ?",
                           (yesterday,)).fetchone()[0]
        month = tro_ly.month_total(db, today, "chi")
        if spent or month:
            lines.append("")
            lines.append(f"Chi tiêu hôm qua {tro_ly.money(spent)}, tháng này {tro_ly.money(month)}.")
        news, _ = load_reading()
        if news:
            lines.append("")
            lines.append("Tin mới:")
            for item in pick_varied_news(news, 5):
                lines.append(f"- {item['title']}{' (' + item['source'] + ')' if item.get('source') else ''}")
        return "\n".join(lines)
    finally:
        if own:
            db.close()


def status_text(db, rest=None, now=None):
    status = server_status.snapshot()
    feeds = {
        "chỉ số VN30": dich_vu.price_board.index, "giá cổ phiếu": dich_vu.price_board.stocks, "vàng": dich_vu.price_board.gold,
        "tỷ giá": dich_vu.price_board.fx, "tiền điện tử": dich_vu.price_board.crypto,
    }
    broken = [name for name, feed in feeds.items() if feed.enabled and feed.current() is None]
    pending = db.execute("SELECT COUNT(*) FROM messages WHERE status = 'pending'").fetchone()[0]
    private = db.execute("SELECT COUNT(*) FROM private_messages").fetchone()[0]
    meetings = db.execute("SELECT COUNT(*) FROM meeting_requests WHERE status = 'pending'").fetchone()[0]
    files = db.execute("SELECT COUNT(*), COALESCE(SUM(size), 0) FROM library_files").fetchone()
    lines = [
        f"Máy: {status['hardware']}, đã chạy {status['uptime']}",
        f"Đang bận {status['busy']}%, ổ đĩa đã dùng {status['disk']}%",
        f"Sao lưu: {raw_setting(db, 'backup_last') or 'chưa có lần nào'}",
        f"Nguồn giá: {'đều chạy' if not broken else 'chưa có số: ' + ', '.join(broken)}",
        f"Lời nhắn chờ duyệt: {pending}, lời nhắn riêng: {private}, yêu cầu hẹn chờ: {meetings}",
        f"Thư viện: {files[0]} file, {library.human_size(files[1])}",
    ]
    return "\n".join(lines)


# Ngày đã báo ổ đầy, nhớ cả trong bộ nhớ: ổ đầy hẳn thì không ghi được vào cơ sở dữ liệu, và nếu chỉ dựa vào đó
# thì 5 phút sau lại báo, cả ngày báo liên tục.
_disk_warned_on = None


def check_disk(now=None):
    """Ổ đĩa quá DISK_WARN_PERCENT thì nhắn bạn, mỗi ngày tối đa một lần."""
    global _disk_warned_on
    used = server_status.snapshot()["disk"]
    if used < DISK_WARN_PERCENT or not dich_vu.telegram_client.enabled:
        return False
    day = (now or datetime.now(TIMEZONE)).date().isoformat()
    if _disk_warned_on == day:
        return False
    db = raw_db()
    try:
        if raw_setting(db, "disk_warned") == day:
            return False
        telegram_send(f"Ổ đĩa Mac Mini đã dùng {used}%. Nên xoá bớt file trong Thư viện hoặc bản sao lưu cũ.")
        _disk_warned_on = day
        db.execute("INSERT INTO settings (key, value) VALUES ('disk_warned', ?) "
                   "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (day,))
        return True
    finally:
        db.close()


def purge_old_views(now=None):
    """Chạy 5 phút một lần trong heartbeat_loop: số đếm giữ VIEWS_KEEP_DAYS ngày, nhật ký có IP giữ VISITS_KEEP_DAYS ngày."""
    cutoff = ((now or datetime.now(TIMEZONE)).date() - timedelta(days=VIEWS_KEEP_DAYS)).isoformat()
    db = raw_db()
    try:
        db.execute("DELETE FROM page_views WHERE day < ?", (cutoff,))
        moment = (now or datetime.now(TIMEZONE)).astimezone(timezone.utc)
        visits_cutoff = (moment - timedelta(days=VISITS_KEEP_DAYS)).isoformat(timespec="seconds")
        db.execute("DELETE FROM visits WHERE at < ?", (visits_cutoff,))
        # Dự đoán đã xoá thì phiếu đoán của khách cho câu đó cũng bỏ.
        db.execute("DELETE FROM prediction_votes WHERE prediction_id NOT IN (SELECT id FROM predictions)")
    finally:
        db.close()


def update_now_telegram(db, field_key, label, raw_text, now=None):
    """Cập nhật ô Đang đọc hoặc Đang làm ngay từ Telegram và ghi vào nhật ký."""
    value = clean_line(raw_text)
    cmd = "dangdoc" if field_key == "reading" else "danglam"
    if not value:
        row = db.execute("SELECT value FROM now_fields WHERE key = ?", (field_key,)).fetchone()
        shown = row["value"] if row and row["value"] else "chưa cập nhật"
        return f"{label} hiện tại: {shown}\nGõ /{cmd} <nội dung> để đổi."
    if len(value) > NOW_VALUE_MAX:
        return f"Mỗi ô dài tối đa {NOW_VALUE_MAX} ký tự."
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    values = {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM now_fields")}
    values[field_key] = value
    save_now_fields(db, values, stamp)
    return f"Đã cập nhật {label}: {value}"


def owner_commands():
    """Lệnh Telegram thêm cho bot (bangtin.handle). Mỗi hàm nhận (db, phần sau lệnh, giờ)."""
    return {
        "chi": lambda db, rest, now: tro_ly.add_entry(db, "chi", rest, now),
        "thu": lambda db, rest, now: tro_ly.add_entry(db, "thu", rest, now),
        "chitieu": tro_ly.summary_text,
        "xoachi": tro_ly.delete_last,
        "hoso": tro_ly.applications_text,
        "trangthai": status_text,
        "bantin": lambda db, rest, now: compose_brief(db),
        "dangdoc": lambda db, rest, now: update_now_telegram(db, "reading", "Đang đọc", rest, now),
        "danglam": lambda db, rest, now: update_now_telegram(db, "working_on", "Đang làm", rest, now),
        "phantich": analysis_text,
        "kenh": lambda db, rest, now: kenh.command(db, rest, telegram_api),
        # Săn vé máy bay: /sanve, /bove, /dungsan, /chaylai, /vere (san_ve_theo_doi.py).
        **san_ve_theo_doi.commands(),
    }


def telegram_api(method, params):
    """Gọi Telegram bằng mã của bot (lệnh /kenh dùng để kiểm tra kênh). Mã bot không bao giờ vào log."""
    return telegram.call(dich_vu.telegram_client.token, method, params)


def channel_send(chat_id, text):
    """Đăng lên kênh công khai. Để Telegram hiện ô xem trước của link bài."""
    telegram.call(dich_vu.telegram_client.token, "sendMessage", {"chat_id": chat_id, "text": text})


def channel_photo(chat_id, png, caption):
    """Đăng ảnh số liệu (the_so_lieu.py) kèm chú thích lên kênh công khai."""
    telegram.send_photo(dich_vu.telegram_client.token, chat_id, png, caption)


# --- Phân tích: tự đăng bài từ hộp chờ và báo Telegram ---

ANALYSIS_NOTIFIED = "phan_tich_da_bao"
# Tin "Đã cập nhật" và tin báo bài lỗi chờ gửi. Mất mạng thì để lại, vòng sau gửi tiếp, không mất tin.
ANALYSIS_OUTBOX = "phan_tich_cho_gui"
ANALYSIS_OUTBOX_MAX = 20
ANALYSIS_CHECK_SECONDS = 10
ANALYSIS_LIST_MAX = 5


def analysis_message(post):
    return (
        f"📊 Phân tích mới · {post['kind_name']}\n{post['title']}\n\n{post['summary']}\n\n"
        + (f"Số liệu tính đến {post['data_until']} · " if post["data_until"] else "")
        + f"Đọc khoảng {post['minutes']} phút\n"
        f"{SITE_URL}/phan-tich/{post['slug']}"
    )


def analysis_text(db, rest, now):
    """Lệnh /phantich: vài bài mới nhất, và hộp chờ còn gì."""
    items = phan_tich.posts()[:ANALYSIS_LIST_MAX]
    lines = [f"{len(items)} bài phân tích mới nhất:" if items else "Chưa có bài phân tích nào."]
    for post in items:
        lines.append(f"- {post['date'].strftime('%d/%m')} · {post['kind_name']}: {post['title']}\n  {SITE_URL}/phan-tich/{post['slug']}")
    inbox, failed = phan_tich.cho_dir(), phan_tich.loi_dir()
    waiting = [path.name for path in inbox.iterdir() if path.is_dir()] if inbox.is_dir() else []
    broken = [path.name for path in failed.iterdir() if path.is_dir()] if failed.is_dir() else []
    if waiting:
        lines.append(f"Hộp chờ còn {len(waiting)} thư mục chưa có file XONG: {', '.join(waiting[:5])}")
    if broken:
        lines.append(f"Có {len(broken)} bài lỗi trong content/phan-tich-loi (xem loi.txt): {', '.join(broken[:5])}")
    return "\n".join(lines)


def _outbox(db):
    try:
        pending = json.loads(raw_setting(db, ANALYSIS_OUTBOX) or "[]")
    except (TypeError, ValueError):
        pending = []
    return [text for text in pending if isinstance(text, str)]


def _save_outbox(db, pending):
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
               (ANALYSIS_OUTBOX, json.dumps(pending[-ANALYSIS_OUTBOX_MAX:], ensure_ascii=False)))


def queue_analysis_notice(db, text):
    _save_outbox(db, _outbox(db) + [text])


def flush_analysis_notices(db, send):
    """Gửi lần lượt các tin đang chờ. Gửi được tin nào thì bỏ tin đó khỏi hàng; lỗi thì dừng, vòng sau thử lại."""
    pending, sent = _outbox(db), 0
    while pending:
        try:
            send(pending[0])
        except telegram.TelegramError as error:
            logging.getLogger("site.phan_tich").warning("Chưa gửi được tin Telegram, còn %d tin chờ: %s", len(pending), error)
            break
        pending.pop(0)
        sent += 1
        _save_outbox(db, pending)
    return sent


def already_announced(db, slug):
    """Bài này đã được báo là bài mới chưa. Chưa ghi nhớ bài nào (lần chạy đầu) thì coi như đã báo."""
    raw = raw_setting(db, ANALYSIS_NOTIFIED)
    try:
        return not raw or slug in json.loads(raw)
    except (TypeError, ValueError):
        return True


def announce_new_analysis(db, send):
    """Báo mỗi bài công khai chưa báo, bài cũ trước. Lần đầu chạy chỉ ghi nhớ các bài đang có, không báo lại.
    send là None khi chưa cấu hình Telegram: khi đó chỉ ghi nhớ, để lúc bật Telegram không bị báo dồn bài cũ."""
    public = phan_tich.posts()
    raw = raw_setting(db, ANALYSIS_NOTIFIED)
    try:
        known = set(json.loads(raw)) if raw else None
    except (TypeError, ValueError):
        known = None

    def save():
        db.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                   (ANALYSIS_NOTIFIED, json.dumps(sorted(known), ensure_ascii=False)))

    if known is None:
        known = {post["slug"] for post in public}
        save()
        return []
    sent = []
    for post in reversed(public):
        if post["slug"] in known:
            continue
        if send is not None:
            try:
                send(analysis_message(post))
            except telegram.TelegramError as error:
                logging.getLogger("site.phan_tich").warning("Không báo được bài mới qua Telegram: %s", error)
                break  # Lần sau thử lại.
            sent.append(post["slug"])
            logging.getLogger("site.phan_tich").info("Đã báo Telegram bài mới %s", post["slug"])
            # Cùng lúc với tin báo riêng: xếp bài vào hàng đăng lên kênh công khai (nếu đã nối kênh bằng /kenh).
            kenh.queue_post(db, post, SITE_URL)
        known.add(post["slug"])
        save()
    return sent


def analysis_loop():
    """Chạy suốt trong serve.py: khoảng 10 giây xem hộp chờ một lần, đăng bài đã có file XONG, báo Telegram bài mới."""
    log = logging.getLogger("site.phan_tich")
    while True:
        try:
            events = phan_tich.xu_ly_hop_cho()
            db = raw_db()
            try:
                for kind, slug, errors in events:
                    if kind == "dang":
                        log.info("Đã đăng bài phân tích %s", slug)
                    elif kind == "cap-nhat":
                        log.info("Đã cập nhật bài phân tích %s", slug)
                        post = phan_tich.find(slug, include_drafts=True)
                        # Bài nháp vừa bỏ nhap thì announce_new_analysis sẽ báo "Phân tích mới". Chỉ báo "Đã cập nhật"
                        # cho bài khách đã thấy, để không nhận hai tin cho cùng một lần sửa.
                        if dich_vu.telegram_client.enabled and post and not post["draft"] and already_announced(db, slug):
                            queue_analysis_notice(db, f"✏️ Đã cập nhật: {post['title']}\n{SITE_URL}/phan-tich/{slug}")
                    else:
                        log.warning("Bài phân tích %s chưa đăng được: %s", slug, " ".join(errors))
                        if dich_vu.telegram_client.enabled:
                            queue_analysis_notice(db, f"⚠️ Bài {slug} chưa đăng được. Thư mục đã chuyển sang "
                                                      "content/phan-tich-loi/, lý do ghi trong loi.txt:\n"
                                                      + "\n".join(f"- {error}" for error in errors[:8]))
                # Số vĩ mô agent gửi kèm (vi-mo.json trong hộp chờ): dòng đúng thì ghi, dòng sai thì báo.
                feed = vi_mo.take_feed(phan_tich.cho_dir(), db, today_vn(), utc_now())
                if feed:
                    saved, problems = feed
                    log.info("Đã nhận %d số vĩ mô từ hộp chờ, %d lỗi", saved, len(problems))
                    if problems and dich_vu.telegram_client.enabled:
                        queue_analysis_notice(db, "⚠️ File vi-mo.json có dòng chưa nhận được:\n"
                                              + "\n".join(f"- {problem}" for problem in problems[:8]))
                if dich_vu.telegram_client.enabled:
                    flush_analysis_notices(db, telegram_send)
                announce_new_analysis(db, telegram_send if dich_vu.telegram_client.enabled else None)
                if dich_vu.telegram_client.enabled:
                    kenh.flush(db, channel_send, warn=lambda text: queue_analysis_notice(db, text),
                               send_photo=channel_photo)
            finally:
                db.close()
        except Exception as error:
            log.warning("Hộp chờ phân tích lỗi: %s", type(error).__name__)
        time.sleep(ANALYSIS_CHECK_SECONDS)


# Ngày đã gửi bản tin sáng (YYYY-MM-DD), để khởi động lại trang không gửi hai lần và biết khi nào cần gửi bù.
BRIEF_SENT = "ban_tin_da_gui"


def morning_loop():
    """7 giờ sáng mỗi ngày gửi bản tin, kèm nhắc hạn nộp hồ sơ. Chạy trong serve.py."""
    if not dich_vu.telegram_client.enabled:
        return

    def send(text):
        db = raw_db()
        try:
            nudges = tro_ly.reminders(db, datetime.now(TIMEZONE).date())
        finally:
            db.close()
        if nudges:
            text += "\n\nNhắc hạn nộp:\n" + "\n".join(f"- {line}" for line in nudges)
        telegram_send(text)

    def last_sent():
        db = raw_db()
        try:
            value = raw_setting(db, BRIEF_SENT)
        finally:
            db.close()
        return date.fromisoformat(value) if value else None

    def remember(day):
        db = raw_db()
        try:
            db.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                       "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (BRIEF_SENT, day.isoformat()))
        finally:
            db.close()

    tro_ly.morning_loop(send, compose_brief, warm_prices, last_sent=last_sent, remember=remember)


def flight_alert(text, keyboard):
    """Tin báo vé rẻ, kèm nút mở trang đặt vé và nút tạm dừng, bỏ theo dõi. Gửi ngay (vòng nền đang chờ kết quả):
    lỗi thì ném TelegramError để san_ve_theo_doi biết là chưa báo được."""
    telegram.call(dich_vu.telegram_client.token, "sendMessage", {
        "chat_id": dich_vu.telegram_client.chat_id, "text": text, "disable_web_page_preview": True,
        "reply_markup": {"inline_keyboard": keyboard},
    })


def flight_loop():
    """Săn vé ở nền (serve.py): kiểm giá các chặng đang theo dõi khoảng 3 giờ một lần. Chưa cấu hình Telegram thì vẫn
    kiểm giá cho trang /admin/san-ve, chỉ không báo."""
    san_ve_theo_doi.loop(DB_PATH, flight_alert if dich_vu.telegram_client.enabled else None)


def board_inbox_loop():
    """Chạy ở luồng nền (serve.py). Thiếu cấu hình Telegram thì không làm gì."""
    bangtin.inbox_loop(DB_PATH, dich_vu.telegram_client, decide=decide_meeting, commands=owner_commands(),
                       buttons={"sanve": san_ve_theo_doi.button}, link=thong_bao.noi_telegram)


def backup_loop():
    """Sao lưu 2 tiếng một lần (serve.py). Kết quả lần gần nhất hiện ở /admin."""

    def record(message):
        db = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
        try:
            db.execute(
                "INSERT INTO settings (key, value) VALUES ('backup_last', ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (message,),
            )
        finally:
            db.close()

    def alert(text):
        if dich_vu.telegram_client.enabled:
            try:
                telegram.call(dich_vu.telegram_client.token, "sendMessage", {"chat_id": dich_vu.telegram_client.chat_id, "text": text})
            except telegram.TelegramError as error:
                logging.getLogger("site.backup").warning("Không báo được lỗi sao lưu: %s", error)

    target = sao_luu.default_target(BASE_DIR)
    offsite = sao_luu_r2.offsite_step(BASE_DIR, DB_PATH, LIBRARY_DIR, target)
    sao_luu.loop(DB_PATH, LIBRARY_DIR, target, record, alert, offsite=offsite)


def the_gioi_tuan_loop():
    """Chạy ở luồng nền (serve.py): bản tin tuần cho người theo dõi nước ở Bảng tin thế giới (the_gioi_tuan.py)."""
    the_gioi_tuan.loop(DB_PATH)


def alert_loop():
    """Chạy ở luồng nền (serve.py). Thiếu cấu hình Telegram thì không làm gì."""
    alerts.loop(DB_PATH, dich_vu.price_board, dich_vu.telegram_client, extra_codes)
