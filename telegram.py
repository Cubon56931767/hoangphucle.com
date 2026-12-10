"""Báo Telegram khi trang có lời nhắn mới.

Tin báo lời nhắn chỉ nói là có lời nhắn, không kèm tên hay nội dung của khách.
Riêng yêu cầu đặt lịch có kèm tên và nội dung để bạn duyệt ngay (send_owner trong app.py), trang /rieng-tu có ghi rõ.
Thiếu cấu hình trong .env thì không gọi mạng.
Đường dẫn gọi Telegram có chứa mã của bot, nên không bao giờ ghi nó vào log.
"""
import http.client
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.request

from spotify import tls_context

API_URL = "https://api.telegram.org/bot{token}/{method}"
TIMEOUT_SECONDS = 10
BODY_MAX = 1024 * 1024
# Có người gửi dồn dập thì cũng chỉ báo một lần mỗi phút. Tin báo có ghi tổng số, nên tin sau không bị bỏ sót.
MIN_GAP_SECONDS = 60
# Telegram không nhận tin dài hơn 4096 ký tự (đếm theo UTF-16). Tin dài hơn thì cắt bớt, để vẫn tới được tay bạn.
TEXT_MAX = 4096
CUT_NOTE = "\n(Tin dài quá nên đã cắt bớt.)"

log = logging.getLogger("site.telegram")


class TelegramError(Exception):
    """Chữ trong lỗi này không bao giờ chứa mã của bot."""


def _utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


def fit(text):
    """Cắt tin cho vừa giới hạn của Telegram. Tin ngắn giữ nguyên."""
    if not isinstance(text, str) or _utf16_length(text) <= TEXT_MAX:
        return text
    room = TEXT_MAX - _utf16_length(CUT_NOTE)
    cut = text[:room]
    while _utf16_length(cut) > room:
        cut = cut[:-1]
    return cut.rstrip() + CUT_NOTE


def call(token, method, params=None, timeout=TIMEOUT_SECONDS):
    params = dict(params or {})
    if method in ("sendMessage", "editMessageText") and "text" in params:
        params["text"] = fit(params["text"])
    request = urllib.request.Request(
        API_URL.format(token=token, method=method),
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=tls_context()) as response:
            data = json.loads(response.read(BODY_MAX))
    except urllib.error.HTTPError as error:
        with error:
            raise TelegramError(f"Telegram trả lỗi {error.code}") from None
    # http.client.HTTPException: Telegram (hay mạng giữa đường) cắt ngang câu trả lời. Không đổi sang TelegramError
    # thì các vòng nền chỉ bắt TelegramError sẽ bỏ dở việc, ví dụ bot làm lại cả loạt lệnh.
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        raise TelegramError("không kết nối được tới Telegram") from None
    if not isinstance(data, dict) or not data.get("ok"):
        raise TelegramError("Telegram trả về dữ liệu lạ")
    return data.get("result")


# Gửi ảnh lâu hơn gửi chữ: ảnh số liệu khoảng 100 KB.
UPLOAD_TIMEOUT_SECONDS = 30


def send_photo(token, chat_id, photo, caption="", filename="anh.png", timeout=UPLOAD_TIMEOUT_SECONDS):
    """Gửi ảnh (bytes PNG) kèm chú thích, tải thẳng lên Telegram bằng multipart/form-data, không cần Telegram tự
    mở link tới trang. Lỗi giống call(): TelegramError, chữ trong lỗi không chứa mã bot."""
    boundary = "hoangphucle-" + secrets.token_hex(12)
    parts = []
    for name, value in (("chat_id", str(chat_id)), ("caption", caption or "")):
        if value:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
                         + value.encode() + b"\r\n")
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="{filename}"\r\n'
                 "Content-Type: image/png\r\n\r\n".encode() + photo + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        API_URL.format(token=token, method="sendPhoto"),
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=tls_context()) as response:
            data = json.loads(response.read(BODY_MAX))
    except urllib.error.HTTPError as error:
        with error:
            raise TelegramError(f"Telegram trả lỗi {error.code}") from None
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
        raise TelegramError("không kết nối được tới Telegram") from None
    if not isinstance(data, dict) or not data.get("ok"):
        raise TelegramError("Telegram trả về dữ liệu lạ")
    return data.get("result")


class Notifier:
    def __init__(self, token="", chat_id=""):
        self.token = token
        self.chat_id = chat_id
        self.enabled = bool(token and chat_id)
        self._lock = threading.Lock()
        self._last_sent = None

    def notify(self, text):
        """Gửi ở luồng riêng để khách không phải chờ. Trả về True nếu có gửi."""
        if not self.enabled:
            return False
        with self._lock:
            now = time.monotonic()
            if self._last_sent is not None and now - self._last_sent < MIN_GAP_SECONDS:
                return False
            self._last_sent = now
        threading.Thread(target=self._send, args=(text,), daemon=True).start()
        return True

    def _send(self, text):
        try:
            call(self.token, "sendMessage", {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True})
        except TelegramError as error:
            log.warning("Không gửi được tin báo: %s", error)


def from_env():
    return Notifier(
        os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
    )
