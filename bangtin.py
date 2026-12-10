"""Bảng tin: bạn nhắn cho bot Telegram, tin hiện lên trang chủ gần như ngay, rồi tự xoá sau thời gian bạn chọn.

Cách nhắn cho bot (chỉ tài khoản Telegram của bạn, tức TELEGRAM_CHAT_ID, mới dùng được):
    Đang ôn thi, tối nay không online              hiện 24 giờ rồi tự xoá
    30p Đang họp, lát nữa gọi lại                  hiện 30 phút
    2g Đang ở thư viện trường                      hiện 2 giờ (h cũng được)
    3n Đi Đà Lạt, về trả lời tin sau               hiện 3 ngày (d cũng được)
    mãi Chào mừng bạn ghé trang                    hiện tới khi bạn xoá
    /ds        xem các tin đang hiện
    /xoa       xoá tin mới nhất,   /xoa 5   xoá tin số 5
    /xoahet    xoá hết

Mac Mini hỏi Telegram liên tục (long polling), nên không cần mở thêm cổng hay webhook nào.
Tin từ người khác bị bỏ qua, không trả lời, không lưu.
"""
import logging
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import telegram

log = logging.getLogger("site.bangtin")

BODY_MAX = 1000
DEFAULT_TTL = timedelta(hours=24)
TTL_MAX = timedelta(days=30)
ACTIVE_MAX = 20
POLL_TIMEOUT = 25
RETRY_SECONDS = 30
FAILURE_LOG_EVERY = 20
MESSAGE_MAX_AGE = 10 * 60
DURATION = re.compile(r"(\d{1,4})\s*(p|ph|phút|phut|m|min|g|giờ|gio|h|n|ngày|ngay|d)", re.IGNORECASE)
UNITS = {
    "p": "minutes", "ph": "minutes", "phút": "minutes", "phut": "minutes", "m": "minutes", "min": "minutes",
    "g": "hours", "giờ": "hours", "gio": "hours", "h": "hours",
    "n": "days", "ngày": "days", "ngay": "days", "d": "days",
}
FOREVER = ("mãi", "mai", "luon", "luôn", "∞")

HELP = (
    "Nhắn chữ bình thường: hiện trên trang chủ 24 giờ.\n"
    "Thêm thời gian ở đầu: 30p, 2g, 3n (phút, giờ, ngày). Ví dụ: 2g Đang ở thư viện\n"
    "mãi ... : hiện tới khi bạn xoá.\n"
    "/ds xem tin đang hiện, /xoa xoá tin mới nhất, /xoa 5 xoá tin số 5, /xoahet xoá hết.\n"
    "/nhan 5 hoặc /tuchoi 5: trả lời yêu cầu hẹn số 5 (thêm lời nhắn cho khách phía sau).\n"
    "/phantich: 5 bài phân tích mới nhất và tình trạng hộp chờ. Có bài mới đăng, bot tự báo.\n"
    "/kenh @tenkenh: tự đăng bài phân tích mới lên kênh Telegram công khai. /kenh xem kênh đang nối, /kenh tat để thôi.\n"
    "/sanve: các chặng bay đang săn vé và giá rẻ nhất. Thêm: /sanve HAN SGN 12/2026 1tr5 hoặc "
    "/sanve ha noi - phu quoc 20/12-31/12 2tr (khứ hồi thêm ve 2/1-5/1). /sanve 3 xem vé và link đặt của số 3.\n"
    "/dungsan 3, /chaylai 3, /bove 3: tạm dừng, chạy lại, bỏ theo dõi vé số 3. /vere HAN: bay đâu rẻ từ Hà Nội hôm nay."
)
PICK_TITLE_MAX = 300


def utc_now():
    return datetime.now(timezone.utc)


def split_command(text):
    """ "/xoa@tenbot 5" thành ("xoa", "5"). Lệnh có thể cách phần sau bằng dấu cách hay xuống dòng."""
    parts = text[1:].split(None, 1)
    command = parts[0].split("@", 1)[0].lower() if parts else ""
    return command, parts[1].strip() if len(parts) > 1 else ""


def split_word(text):
    """Chữ đầu và phần còn lại, cách nhau bằng dấu cách hay xuống dòng."""
    parts = text.split(None, 1)
    return (parts[0] if parts else ""), (parts[1] if len(parts) > 1 else "")


def small_number(text):
    """Số thứ tự gõ tay (số tin, số yêu cầu hẹn). Chỉ nhận chữ số thường, tối đa 9 chữ số; sai thì None.
    "²" cũng là chữ số với str.isdigit() nhưng int() không đọc được, nên không dùng isdigit()."""
    return int(text) if re.fullmatch(r"[0-9]{1,9}", text) else None


def parse(text, now=None):
    """Đọc tin bạn gửi. Trả về một bộ: ("dang", nội dung, giờ hết hạn hoặc None), ("ds",), ("xoa", số hoặc None),
    ("xoahet",), ("help",), hoặc ("loi", lý do)."""
    now = now or utc_now()
    text = (text or "").strip()
    if not text:
        return ("loi", "Tin trống.")
    if text.startswith("/"):
        command, rest = split_command(text)
        if command in ("start", "help", "giup"):
            return ("help",)
        if command in ("ds", "list"):
            return ("ds",)
        if command == "xoahet":
            return ("xoahet",)
        if command in ("nhan", "tuchoi"):
            number, reply = split_word(rest)
            if small_number(number) is None:
                return ("loi", f"Cách dùng: /{command} 5, có thể thêm lời nhắn cho khách phía sau.")
            return (command, small_number(number), clean(reply)[:300])
        if command == "xoa":
            if not rest:
                return ("xoa", None)
            number = small_number(rest)
            return ("xoa", number) if number is not None else ("loi", "Cách dùng: /xoa hoặc /xoa 5")
        return ("loi", "Không hiểu lệnh này. Gõ /help để xem cách dùng.")
    first, _, rest = text.partition(" ")
    expires = now + DEFAULT_TTL
    body = text
    if first.lower() in FOREVER and rest.strip():
        expires, body = None, rest
    else:
        match = DURATION.fullmatch(first)
        if match and rest.strip():
            amount = int(match.group(1))
            span = timedelta(**{UNITS[match.group(2).lower()]: amount})
            if amount == 0 or span > TTL_MAX:
                return ("loi", "Thời gian phải từ 1 phút tới 30 ngày. Muốn giữ mãi thì bắt đầu bằng chữ mãi.")
            expires, body = now + span, rest
    body = clean(body)
    if not body:
        return ("loi", "Tin trống.")
    if len(body) > BODY_MAX:
        return ("loi", f"Tin dài quá. Tối đa {BODY_MAX} ký tự.")
    return ("dang", body, expires)


def clean(text):
    """Giữ xuống dòng, bỏ ký tự điều khiển. Trang chỉ hiện chữ thường, không hiện HTML."""
    import unicodedata
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n")
    kept = "".join(char for char in text if char == "\n" or unicodedata.category(char) not in ("Cc", "Cf", "Cs", "Co"))
    return re.sub(r"\n{3,}", "\n\n", kept).strip()


def left_text(expires, now=None):
    """ "còn 25 phút", "còn 3 giờ", "còn 2 ngày"."""
    if expires is None:
        return "ghim"
    seconds = (expires - (now or utc_now())).total_seconds()
    if seconds < 60:
        return "sắp xoá"
    # Làm tròn bình thường: tin hẹn 2 giờ vừa đăng thì hiện "còn 2 giờ", không phải "còn 1 giờ".
    if seconds < 3600 - 30:
        return f"còn {max(1, round(seconds / 60))} phút"
    if seconds < 86400 - 1800:
        return f"còn {max(1, round(seconds / 3600))} giờ"
    return f"còn {max(1, round(seconds / 86400))} ngày"


# --- Cơ sở dữ liệu ---


def purge(db, now=None):
    db.execute("DELETE FROM board_messages WHERE expires_at IS NOT NULL AND expires_at <= ?",
               ((now or utc_now()).isoformat(timespec="seconds"),))


def active(db, now=None):
    purge(db, now)
    return db.execute(
        "SELECT * FROM board_messages ORDER BY created_at DESC, id DESC LIMIT ?", (ACTIVE_MAX,)
    ).fetchall()


def page_title_of(link):
    """Tiêu đề bài từ link. Tải bằng cách an toàn của garden (chặn mạng nội bộ). Lỗi thì dùng tên miền."""
    import garden
    from urllib.parse import urlsplit

    host = (urlsplit(link).hostname or link).removeprefix("www.")
    try:
        return garden.page_title(garden.fetch(link), host)[:PICK_TITLE_MAX], host
    except garden.FetchError:
        return host, host


def handle(db, text, now=None, title_of=page_title_of, decide=None, commands=None):
    """Làm theo tin bạn gửi, trả về câu trả lời cho bot nhắn lại.
    commands: lệnh thêm từ app (chi tiêu, hồ sơ, trạng thái...), dạng {tên: hàm(db, phần sau lệnh, giờ)}."""
    now = now or utc_now()
    stripped = (text or "").strip()
    if stripped.startswith("/") and commands:
        name, rest = split_command(stripped)
        if name in commands:
            return commands[name](db, rest, now)
    action = parse(text, now)
    kind = action[0]
    if kind == "loi":
        return action[1]
    if kind in ("nhan", "tuchoi"):
        if decide is None:
            return "Chưa bật đặt lịch gặp."
        return decide(db, action[1], kind == "nhan", action[2])
    if kind == "help":
        return HELP
    if kind == "dang":
        _, body, expires = action
        if len(active(db, now)) >= ACTIVE_MAX:
            return f"Đang có {ACTIVE_MAX} tin. Xoá bớt bằng /xoa rồi gửi lại."
        cursor = db.execute(
            "INSERT INTO board_messages (body, created_at, expires_at) VALUES (?, ?, ?)",
            (body, now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds") if expires else None),
        )
        when = "tới khi bạn xoá" if expires is None else "tới " + vn_time(expires)
        return f"Đã đăng tin số {cursor.lastrowid}, hiện {when}. Xoá sớm: /xoa {cursor.lastrowid}"
    if kind == "ds":
        rows = active(db, now)
        if not rows:
            return "Không có tin nào đang hiện."
        return "\n".join(
            f"{row['id']}. {row['body'][:60]} ({left_text(parse_time(row['expires_at']), now)})" for row in rows
        )
    if kind == "xoahet":
        count = db.execute("DELETE FROM board_messages").rowcount
        return f"Đã xoá {count} tin."
    if kind == "xoa":
        number = action[1]
        if number is None:
            row = db.execute("SELECT id FROM board_messages ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
            number = row["id"] if row else None
        if number is None or not db.execute("DELETE FROM board_messages WHERE id = ?", (number,)).rowcount:
            return "Không có tin đó."
        return f"Đã xoá tin số {number}."
    return "Không hiểu lệnh này."


def garden_safe(link):
    import garden
    return bool(garden.public_web_url(link))


def parse_time(value):
    return datetime.fromisoformat(value) if value else None


def vn_time(moment):
    vn = moment.astimezone(timezone(timedelta(hours=7)))
    return vn.strftime("%H:%M ngày %d/%m")


# --- Vòng hỏi Telegram ở nền ---


def from_owner(message, chat_id):
    """Chỉ nhận tin nhắn riêng từ đúng tài khoản của bạn."""
    chat = message.get("chat") if isinstance(message, dict) else None
    sender = message.get("from") if isinstance(message, dict) else None
    return (
        isinstance(chat, dict) and isinstance(sender, dict)
        and chat.get("type") == "private"
        and str(chat.get("id")) == str(chat_id)
        and str(sender.get("id")) == str(chat_id)
    )


def handle_button(db, query, chat_id, decide, api, buttons=None):
    """Bạn bấm nút dưới tin báo: "Nhận"/"Từ chối" lịch hẹn (hen:...), hay nút của phần khác theo tiền tố
    (buttons, dạng {tiền tố: hàm(db, phần sau tiền tố)}, ví dụ sanve:dung:3 của săn vé).
    Chỉ nhận nút từ đúng tài khoản của bạn, trong khung chat riêng với bot."""
    sender = query.get("from") if isinstance(query, dict) else None
    message = query.get("message") if isinstance(query, dict) else None
    if not isinstance(sender, dict) or str(sender.get("id")) != str(chat_id) or not from_owner_chat(message, chat_id):
        return
    data = str(query.get("data", ""))
    match = re.fullmatch(r"hen:(nhan|tuchoi):(\d{1,9})", data)
    prefix, _, rest = data.partition(":")
    if match and decide:
        answer = decide(db, int(match.group(2)), match.group(1) == "nhan")
    elif buttons and prefix in buttons:
        answer = buttons[prefix](db, rest)
    else:
        answer = "Nút này không còn dùng được."
    if api is None:
        return
    try:
        api("answerCallbackQuery", {"callback_query_id": query.get("id"), "text": answer[:190]})
        # Sửa tin báo: bỏ các nút bấm, ghi kết quả ngay dưới, để không bấm nhầm lần nữa. Nút mở link (như "Mở trang
        # đặt vé") thì giữ lại, vì bấm lại không sao.
        edit = {"chat_id": chat_id, "message_id": message.get("message_id"),
                "text": f"{message.get('text', '')}\n\n{answer}"}
        links = link_buttons(message)
        if links:
            edit["reply_markup"] = {"inline_keyboard": links}
        api("editMessageText", edit)
    except telegram.TelegramError as error:
        log.warning("Không trả lời được nút bấm: %s", error)


def link_buttons(message):
    """Các nút mở link https trong tin (bỏ nút gửi dữ liệu về bot), giữ nguyên hàng."""
    markup = message.get("reply_markup") if isinstance(message, dict) else None
    rows = markup.get("inline_keyboard") if isinstance(markup, dict) else None
    kept = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, list):
            continue
        links = [{"text": str(item.get("text", ""))[:64], "url": item["url"]} for item in row
                 if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"].startswith("https://")]
        if links:
            kept.append(links)
    return kept


def from_owner_chat(message, chat_id):
    chat = message.get("chat") if isinstance(message, dict) else None
    return isinstance(chat, dict) and chat.get("type") == "private" and str(chat.get("id")) == str(chat_id)


def _start_link(db, message, link, api):
    """'/start lx...' từ một chat riêng bất kỳ: nối Telegram với tài khoản LaTeX Editor (thong_bao.noi_telegram).
    Đây là lệnh duy nhất bot nhận từ người khác chủ trang. Trả về True nếu đã xử lý tin."""
    if not isinstance(message, dict):
        return False
    chat, text = message.get("chat"), message.get("text")
    if not (isinstance(chat, dict) and chat.get("type") == "private" and isinstance(text, str)
            and text.startswith("/start lx")):
        return False
    answer = link(db, text[len("/start "):].strip(), chat.get("id"))
    if answer and api:
        api("sendMessage", {"chat_id": chat.get("id"), "text": answer})
    return True


def process_updates(db, updates, chat_id, reply, decide=None, commands=None, api=None, buttons=None, link=None):
    """Xử lý một loạt tin từ Telegram. Trả về offset cho lần hỏi sau.
    Một tin làm lỗi (cơ sở dữ liệu đang khoá, lệnh gõ lạ) thì báo lại cho bạn rồi làm tiếp tin sau. Không để lỗi
    thoát ra ngoài: offset không tăng thì lần hỏi sau Telegram gửi lại cả loạt, các lệnh đã làm (như /chi) bị ghi hai lần."""
    offset = None
    skipped_commands = 0
    for update in updates:
        if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
            continue
        offset = update["update_id"] + 1
        try:
            if "callback_query" in update:
                handle_button(db, update["callback_query"], chat_id, decide, api, buttons)
                continue
            message = update.get("message")
            if link and _start_link(db, message, link, api):
                continue
            if not from_owner(message, chat_id):
                continue
            # Telegram giữ tin tới 24 giờ. Tin gửi trước khi bật bot, hoặc lúc máy tắt lâu, không được tự đăng lên trang chủ.
            sent = message.get("date")
            if not isinstance(sent, int) or time.time() - sent > MESSAGE_MAX_AGE:
                if str(message.get("text", "")).startswith("/"):
                    skipped_commands += 1
                continue
            text = message.get("text")
            if not isinstance(text, str):
                reply("Bảng tin chỉ nhận chữ.")
                continue
            reply(handle(db, text, decide=decide, commands=commands))
        except Exception as error:
            log.warning("Tin Telegram số %d gặp lỗi: %s", update["update_id"], type(error).__name__)
            try:
                reply(f"Lệnh vừa rồi gặp lỗi ({type(error).__name__}) nên chưa làm được. Bạn gửi lại sau ít phút nhé.")
            except Exception:  # Không trả lời được thì thôi, tin sau vẫn phải được làm.
                pass
    if skipped_commands:
        # Lệnh như /nhan bị bỏ qua mà không báo thì bạn sẽ tưởng đã duyệt. Báo một lần cho cả loạt.
        reply(f"Bot bỏ qua {skipped_commands} lệnh gửi lúc trang chưa chạy (cũ hơn {MESSAGE_MAX_AGE // 60} phút). "
              "Gửi lại nếu vẫn cần.")
    return offset


def inbox_loop(db_path, notifier, stop=None, decide=None, commands=None, buttons=None, link=None):
    """Chạy mãi ở luồng nền. Lỗi mạng thì nghỉ một lát rồi hỏi lại."""
    if not notifier.enabled:
        return
    offset = None
    failures, down_since = 0, None
    while not (stop and stop.is_set()):
        try:
            params = {"timeout": POLL_TIMEOUT, "allowed_updates": ["message", "callback_query"]}
            if offset is not None:
                params["offset"] = offset
            updates = telegram.call(notifier.token, "getUpdates", params, timeout=POLL_TIMEOUT + 10)
            if failures:
                minutes = max(1, round((time.monotonic() - down_since) / 60))
                log.warning("Đã kết nối lại Telegram sau %d lần lỗi liên tiếp (khoảng %d phút).", failures, minutes)
                failures, down_since = 0, None
            db = sqlite3.connect(db_path, timeout=5, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                def reply(text):
                    try:
                        telegram.call(notifier.token, "sendMessage", {"chat_id": notifier.chat_id, "text": text})
                    except telegram.TelegramError as error:
                        log.warning("Không trả lời được trên Telegram: %s", error)

                def api(method, params):
                    return telegram.call(notifier.token, method, params)

                new_offset = process_updates(db, updates or [], notifier.chat_id, reply, decide, commands, api, buttons,
                                             link)
                # Ghi nhận offset ngay, trước việc dọn tin hết hạn: dọn lỗi cũng không được làm Telegram gửi lại tin đã làm.
                if new_offset is not None:
                    offset = new_offset
                try:
                    purge(db)
                except sqlite3.Error as error:  # Trang chủ cũng tự dọn khi đọc, nên lần này bỏ qua cũng được.
                    log.warning("Chưa dọn được tin hết hạn: %s", type(error).__name__)
            finally:
                db.close()
        except telegram.TelegramError as error:
            # Mất mạng một lúc thì cứ 30 giây lỗi một lần: chỉ ghi lần đầu và mỗi 20 lần, để log khỏi bị lấp kín.
            failures += 1
            down_since = down_since or time.monotonic()
            if failures == 1 or failures % FAILURE_LOG_EVERY == 0:
                log.warning("Không lấy được tin Telegram (lần %d liên tiếp): %s", failures, error)
            time.sleep(RETRY_SECONDS)
        except Exception as error:  # Vòng nền không được chết, nếu không bảng tin sẽ đứng im.
            log.warning("Bảng tin gặp lỗi: %s", type(error).__name__)
            time.sleep(RETRY_SECONDS)
