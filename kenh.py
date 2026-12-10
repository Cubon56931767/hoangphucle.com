"""Kênh Telegram công khai: có bài phân tích mới thì bot tự đăng lên kênh của bạn.

Cách bật (nhắn cho bot từ tài khoản của bạn, tức TELEGRAM_CHAT_ID):
    /kenh @tenkenh        nối kênh. Bot kiểm tra kênh có thật và bot là quản trị viên được đăng tin.
    /kenh -1001234567890  nối kênh bằng id (kênh riêng tư không có @tên thì dùng cách này)
    /kenh                 xem kênh đang nối và số bài đang chờ đăng
    /kenh tat             thôi đăng lên kênh, bỏ các bài đang chờ

Kênh lưu trong bảng settings (khoá CHANNEL), không nằm trong .env, nên đổi kênh không cần khởi động lại trang.
Chỉ bài MỚI mới được đăng (cùng lúc bot báo riêng cho bạn), bài sửa lại (cùng slug) không đăng lần nữa.
Tin chờ đăng nằm trong hàng (khoá OUTBOX, tối đa OUTBOX_MAX tin): mất mạng thì để lại, vòng sau gửi tiếp.
Slug nào đã vào hàng thì ghi vào POSTED, nên dù trang khởi động lại hay bài bị báo lại, kênh không nhận bài hai lần.
Kênh chỉ nhận tiêu đề, tóm tắt, loại bài và link của bài đã công khai. Không có gì về khách của trang.

Thêm ngày 16/11: tin đăng kèm ảnh số liệu khổ ngang của bài (the_so_lieu.py) bằng sendPhoto, chữ của tin làm chú thích.
Chú thích dài quá giới hạn của Telegram (1024 ký tự) thì ảnh đi với chú thích ngắn (loại bài, tiêu đề, link), rồi cả tin
đi sau thành tin chữ. Ảnh đã lên mà tin chữ chưa lên thì tin trong hàng được đánh dấu, vòng sau chỉ gửi chữ, không gửi
ảnh hai lần. Không vẽ được ảnh, hay Telegram chê ảnh (lỗi 400, 413), thì đăng chữ như trước.
"""
import json
import logging
import re

import phan_tich
import telegram
import the_so_lieu

log = logging.getLogger("site.kenh")

CHANNEL = "kenh_cong_khai"
OUTBOX = "kenh_cho_dang"
POSTED = "kenh_da_dang"
OUTBOX_MAX = 20
POSTED_MAX = 500
# Lỗi liên tiếp: chỉ ghi log lần đầu và mỗi ngần này lần (vòng đăng bài chạy 10 giây một lần).
FAILURE_LOG_EVERY = 30
# Telegram từ chối (không phải mất mạng) ngần này lần liền thì nhắn riêng cho bạn một lần.
REFUSED_WARN_AFTER = 6
TITLE_MAX = 120
# Chú thích ảnh của Telegram dài tối đa ngần này ký tự (đếm theo UTF-16 như tin chữ).
CAPTION_MAX = 1024
# Lỗi của sendPhoto mà gửi lại cũng vô ích (ảnh hay chú thích bị chê): đăng chữ thay ảnh. Lỗi khác thì chờ vòng sau.
PHOTO_REFUSED = ("Telegram trả lỗi 400", "Telegram trả lỗi 413")
# Đánh dấu trong tin chờ: "da-gui" là ảnh đã lên kênh, "bo" là thôi gửi ảnh. Cả hai: vòng sau chỉ gửi chữ.
PHOTO_DONE = ("da-gui", "bo")
USERNAME = re.compile(r"@?([A-Za-z][A-Za-z0-9_]{4,31})")
LINK = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{4,31})/?")
CHAT_ID = re.compile(r"-\d{5,20}")
OFF = ("tat", "tắt", "off", "huy", "huỷ", "hủy", "tat-kenh")
USAGE = (
    "Cách nối kênh: tạo kênh Telegram, thêm bot vào kênh làm quản trị viên có quyền Đăng tin, "
    "rồi gửi /kenh @tenkenh (kênh không có @tên thì gửi id dạng -100...).\n"
    "/kenh xem kênh đang nối, /kenh tat để thôi đăng."
)

_failures = {"count": 0, "warned": False}


# --- Lưu trong bảng settings ---


def _get(db, key):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else ""


def _put(db, key, value):
    if value:
        db.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                   "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
    else:
        db.execute("DELETE FROM settings WHERE key = ?", (key,))


def _json(db, key, default):
    try:
        value = json.loads(_get(db, key) or "null")
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def channel(db):
    """Kênh đang nối: {"id", "title", "username"}, hoặc None."""
    saved = _json(db, CHANNEL, {})
    return saved if isinstance(saved.get("id"), str) and CHAT_ID.fullmatch(saved["id"]) else None


def pending(db):
    return [item for item in _json(db, OUTBOX, []) if isinstance(item, dict)
            and isinstance(item.get("text"), str) and isinstance(item.get("slug"), str)]


def _save_pending(db, items):
    _put(db, OUTBOX, json.dumps(items[-OUTBOX_MAX:], ensure_ascii=False) if items else "")


def posted(db):
    return [slug for slug in _json(db, POSTED, []) if isinstance(slug, str)]


def describe(saved):
    name = saved.get("title") or "kênh không tên"
    return f"{name} (@{saved['username']})" if saved.get("username") else f"{name} (id {saved['id']})"


# --- Tin đăng lên kênh ---


def message(post, site_url):
    """Chữ thường, không định dạng. Telegram tự hiện ô xem trước của link."""
    # Bài tiếng Anh có kind_name tiếng Anh. Kênh viết cho người đọc tiếng Việt nên dùng tên loại tiếng Việt.
    kind = phan_tich.LOAI.get(post.get("kind"), post.get("kind_name") or "Phân tích")
    head = "📊 Phân tích mới, bài tiếng Anh" if post.get("lang") == "en" else "📊 Phân tích mới"
    return (f"{head} · {kind}\n{post['title']}\n\n{post['summary']}\n\n"
            f"Đọc bài: {site_url}/phan-tich/{post['slug']}")


def queue_post(db, post, site_url):
    """Gọi đúng lúc bài mới được báo riêng cho bạn. Chưa nối kênh, hay slug đã đăng rồi, thì không làm gì."""
    if channel(db) is None:
        return False
    done = posted(db)
    if post["slug"] in done:
        return False
    _save_pending(db, pending(db) + [{"slug": post["slug"], "text": message(post, site_url)}])
    _put(db, POSTED, json.dumps((done + [post["slug"]])[-POSTED_MAX:], ensure_ascii=False))
    return True


_utf16_length = telegram._utf16_length  # Telegram đếm độ dài chữ theo UTF-16.


def _cut(text, limit):
    while _utf16_length(text) > limit:
        text = text[:-1]
    return text


def short_caption(text):
    """Chú thích ngắn cho ảnh khi cả tin dài quá CAPTION_MAX: dòng đầu (loại bài), tiêu đề và dòng link cuối tin."""
    lines = text.split("\n")
    link = lines[-1] if len(lines) > 1 else ""
    head = "\n".join(lines[:2])
    room = CAPTION_MAX - _utf16_length(link) - 2
    if _utf16_length(head) > room:
        head = _cut(head, room - 1).rstrip() + "…"
    return f"{head}\n\n{link}" if link else head


def _picture(slug):
    """Ảnh số liệu khổ ngang, nền tối của bài. Không có (bài không còn công khai, thiếu Pillow, vẽ lỗi) thì None."""
    return the_so_lieu.card_for(slug, "ngang", "toi")


def _deliver(db, chat_id, items, send, send_photo):
    """Đăng tin đầu hàng: kèm ảnh nếu được, rồi chữ nếu chữ chưa nằm trong chú thích ảnh. Lỗi mạng hay Telegram
    từ chối thì ném TelegramError để flush dừng, vòng sau thử lại. Ảnh đã lên thì tin được đánh dấu, không gửi lại."""
    item = items[0]
    text = item["text"]
    if send_photo is not None and item.get("anh") not in PHOTO_DONE:
        png = _picture(item["slug"])
        if png is not None:
            fits = _utf16_length(text) <= CAPTION_MAX
            try:
                send_photo(chat_id, png, text if fits else short_caption(text))
            except telegram.TelegramError as error:
                if str(error) not in PHOTO_REFUSED:
                    raise
                log.warning("Telegram không nhận ảnh số liệu của %s (%s), đăng chữ thay ảnh.", item["slug"], error)
                item["anh"] = "bo"
                _save_pending(db, items)
            else:
                if fits:
                    return
                item["anh"] = "da-gui"
                _save_pending(db, items)
    send(chat_id, text)


def flush(db, send, warn=None, send_photo=None):
    """Đăng lần lượt các tin đang chờ. send(chat_id, chữ). Đăng được tin nào thì bỏ tin đó khỏi hàng ngay,
    lỗi thì dừng, vòng sau thử lại. warn(chữ): nhắn riêng cho bạn khi Telegram cứ từ chối (bot bị gỡ khỏi kênh...).
    send_photo(chat_id, png, chú thích): có thì tin đi kèm ảnh số liệu của bài (xem _deliver)."""
    saved = channel(db)
    items = pending(db)
    if saved is None or not items:
        return 0
    sent = 0
    while items:
        try:
            _deliver(db, saved["id"], items, send, send_photo)
        except telegram.TelegramError as error:
            _failures["count"] += 1
            count = _failures["count"]
            if count == 1 or count % FAILURE_LOG_EVERY == 0:
                log.warning("Chưa đăng được lên kênh (lần %d liên tiếp), còn %d tin chờ: %s", count, len(items), error)
            refused = str(error).startswith("Telegram trả lỗi")
            if refused and count >= REFUSED_WARN_AFTER and not _failures["warned"] and warn:
                _failures["warned"] = True
                warn(f"⚠️ Chưa đăng được bài lên kênh {describe(saved)}: {error}. Có thể bot không còn là quản trị "
                     f"viên hay không được Đăng tin. Còn {len(items)} bài chờ trong hàng. Gửi /kenh để xem, "
                     "hoặc /kenh @tenkenh để kiểm tra lại.")
            break
        _failures.update(count=0, warned=False)
        items.pop(0)
        sent += 1
        _save_pending(db, items)
    return sent


# --- Lệnh /kenh ---


def target_of(text):
    """ "@tenkenh", "t.me/tenkenh", "tenkenh" hay "-100123..." thành thứ getChat nhận. Sai dạng thì None."""
    text = text.strip()
    if CHAT_ID.fullmatch(text):
        return text
    match = LINK.fullmatch(text) or USERNAME.fullmatch(text)
    return "@" + match.group(1) if match else None


def _refusal(error):
    return str(error).startswith("Telegram trả lỗi")


def connect(db, text, api):
    target = target_of(text)
    if target is None:
        return f"Không đọc được tên kênh \"{text[:40]}\".\n{USAGE}"
    try:
        chat = api("getChat", {"chat_id": target})
    except telegram.TelegramError as error:
        if _refusal(error):
            return (f"Không tìm thấy kênh {target}. Kiểm tra lại tên kênh, hoặc thêm bot vào kênh trước rồi gửi lại. "
                    "Chưa đổi gì.")
        return f"Chưa kiểm tra được kênh vì {error}. Chưa đổi gì, bạn gửi lại sau ít phút."
    if not isinstance(chat, dict) or not isinstance(chat.get("id"), int):
        return "Telegram trả về dữ liệu lạ. Chưa đổi gì."
    if chat.get("type") != "channel":
        kind = {"private": "một tài khoản", "group": "một nhóm", "supergroup": "một nhóm"}.get(chat.get("type"), "không phải kênh")
        return f"{target} là {kind}, không phải kênh. Bot chỉ đăng bài lên kênh. Chưa đổi gì."
    title = " ".join(str(chat.get("title") or "").split())[:TITLE_MAX]
    username = chat.get("username") if isinstance(chat.get("username"), str) else ""
    try:
        me = api("getMe", {})
        member = api("getChatMember", {"chat_id": chat["id"], "user_id": me["id"]})
    except telegram.TelegramError as error:
        if _refusal(error):
            return (f"Bot chưa ở trong kênh {title or target}. Vào kênh, mục Quản trị viên, thêm bot và bật quyền "
                    "Đăng tin, rồi gửi lại lệnh. Chưa đổi gì.")
        return f"Chưa kiểm tra được quyền của bot vì {error}. Chưa đổi gì, bạn gửi lại sau ít phút."
    except (TypeError, KeyError):
        return "Telegram trả về dữ liệu lạ. Chưa đổi gì."
    status = member.get("status") if isinstance(member, dict) else None
    if status != "administrator" or member.get("can_post_messages") is False:
        why = "chưa có quyền Đăng tin" if status == "administrator" else "chưa là quản trị viên của kênh"
        return (f"Bot {why} trong {title or target}. Vào kênh, mục Quản trị viên, thêm bot (hoặc sửa quyền của bot) "
                "và bật Đăng tin, rồi gửi lại lệnh. Chưa đổi gì.")
    saved = {"id": str(chat["id"]), "title": title, "username": username}
    _put(db, CHANNEL, json.dumps(saved, ensure_ascii=False))
    _failures.update(count=0, warned=False)
    waiting = len(pending(db))
    extra = f" Có {waiting} bài đang chờ, sẽ đăng lên kênh này." if waiting else ""
    return (f"Đã nối kênh {describe(saved)}. Bot là quản trị viên, được đăng tin. "
            f"Từ giờ có bài phân tích mới, bot tự đăng lên kênh (bài sửa lại thì không).{extra}\n"
            "Thôi đăng: /kenh tat")


def turn_off(db):
    saved = channel(db)
    if saved is None:
        return "Chưa nối kênh nào, không có gì để tắt."
    dropped = len(pending(db))
    _put(db, CHANNEL, "")
    _save_pending(db, [])
    extra = f" Đã bỏ {dropped} bài đang chờ đăng." if dropped else ""
    return f"Đã thôi đăng lên kênh {describe(saved)}.{extra} Muốn bật lại: /kenh @tenkenh"


def status(db):
    saved = channel(db)
    if saved is None:
        return "Chưa nối kênh nào.\n" + USAGE
    waiting = len(pending(db))
    return (f"Kênh đang nối: {describe(saved)}.\nBài phân tích mới tự đăng lên kênh. "
            f"Đang chờ đăng: {waiting} bài.\nĐổi kênh: /kenh @tenkenh. Thôi đăng: /kenh tat")


def command(db, rest, api):
    """Lệnh /kenh. api(method, params) gọi Telegram bằng mã của bot."""
    text = (rest or "").strip()
    if not text:
        return status(db)
    if text.lower() in OFF:
        return turn_off(db)
    return connect(db, text, api)
