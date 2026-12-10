"""Chỉ số VN-Index lấy từ VNDirect, để hiện ở lệnh market và trang Đọc tin.

Đây là API không chính thức nên có thể đổi hoặc ngừng bất cứ lúc nào. Khi đó trang chỉ ẩn phần này.
Khách không gọi VNDirect. Chỉ máy chủ gọi, ở nền, nên trang không bao giờ phải chờ.
"""
import json
import logging
import math
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone

from spotify import tls_context

log = logging.getLogger("site.market")

URL = "https://dchart-api.vndirect.com.vn/dchart/history?symbol=VNINDEX&resolution=D&from={start}&to={end}"
USER_AGENT = "hoangphucle.com (trang ca nhan)"
HISTORY_SECONDS = 60 * 86400
REFRESH_SECONDS = 15 * 60
# Quá chừng này ngày không có số mới thì coi như nguồn đã hỏng, không hiện số cũ nữa.
MAX_AGE_SECONDS = 7 * 86400
TIMEOUT_SECONDS = 8
BODY_MAX = 1024 * 1024
SPARK_POINTS = 30
SPARK_BARS = "▁▂▃▄▅▆▇█"


def vn_number(value, decimals=2):
    """Viết số theo kiểu Việt Nam: 1.741,62."""
    return f"{value:,.{decimals}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")


def sparkline(values):
    """Vẽ biểu đồ bằng chữ. Số thấp nhất là vạch thấp nhất, cao nhất là vạch cao nhất."""
    low, high = min(values), max(values)
    if high == low:
        return SPARK_BARS[0] * len(values)
    return "".join(SPARK_BARS[round((value - low) / (high - low) * (len(SPARK_BARS) - 1))] for value in values)


def _day(stamp):
    """Ngày của một phiên (dd/mm/yyyy). Số lạ thì trả chuỗi rỗng, không làm hỏng cả bảng."""
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool) or not math.isfinite(stamp):
        return ""
    try:
        return datetime.fromtimestamp(stamp, timezone.utc).strftime("%d/%m/%Y")
    except (OverflowError, OSError, ValueError):
        return ""


def parse_history(body, now=None):
    """Đọc dữ liệu VNDirect. Bất kỳ chỗ nào lạ đều trả về None."""
    now = time.time() if now is None else now
    try:
        data = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("s") != "ok":
        return None
    closes, stamps = data.get("c"), data.get("t")
    if not isinstance(closes, list) or not isinstance(stamps, list) or len(closes) != len(stamps) or len(closes) < 2:
        return None
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
               for value in closes):
        return None
    stamp = stamps[-1]
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool) or stamp < now - MAX_AGE_SECONDS or stamp > now + 86400:
        return None
    last, previous = closes[-1], closes[-2]
    percent = (last - previous) / previous * 100
    sign = "+" if percent > 0 else ""
    diff = last - previous
    shown = stamps[-SPARK_POINTS:]
    return {
        "value": vn_number(last),
        "change": f"{sign}{vn_number(percent)}%",
        # Số điểm tăng giảm so với phiên trước, cho thẻ chỉ số ở đầu trang Thị trường (ban_do_nhiet.py).
        "diff": ("+" if diff > 0 else "") + vn_number(diff),
        "direction": "up" if percent > 0 else "down" if percent < 0 else "flat",
        "spark": sparkline(closes[-SPARK_POINTS:]),
        # Số thật của các phiên đó, cho biểu đồ đường trong thẻ nhúng /the (the_nhung.py) và trang Thị trường.
        "closes": [round(value, 2) for value in closes[-SPARK_POINTS:]],
        # Ngày của từng phiên trong "closes", và giá đóng cửa phiên ngay trước phiên đầu (để tính phiên đầu tăng giảm bao nhiêu).
        "days": [_day(when) for when in shown],
        "before": round(closes[-SPARK_POINTS - 1], 2) if len(closes) > SPARK_POINTS else None,
        "date": datetime.fromtimestamp(stamp, timezone.utc).strftime("%d/%m/%Y"),
        "stamp": stamp,
    }


class Market:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self._value = None
        self._checked_at = None
        self._worker = None
        self._lock = threading.Lock()

    def current(self):
        """Trả về số đã có ngay lập tức, rồi cập nhật ở nền nếu số đã cũ."""
        if not self.enabled:
            return None
        with self._lock:
            stale = self._checked_at is None or time.monotonic() - self._checked_at > REFRESH_SECONDS
            if stale and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._update, daemon=True)
                self._worker.start()
            value = self._value
        if value and value["stamp"] < time.time() - MAX_AGE_SECONDS:
            return None
        return value

    def peek(self):
        """Như current() nhưng không bao giờ gọi VNDirect. Dải giá chạy ở mọi trang chỉ đọc số đang có."""
        if not self.enabled:
            return None
        with self._lock:
            value = self._value
        if value and value["stamp"] < time.time() - MAX_AGE_SECONDS:
            return None
        return value

    def nudge(self, at_least=0):
        """Lấy số mới ở nền khi lần hỏi gần nhất đã cũ hơn cả REFRESH_SECONDS lẫn at_least giây. Không chờ."""
        if not self.enabled:
            return
        with self._lock:
            if self._checked_at is not None and time.monotonic() - self._checked_at <= max(REFRESH_SECONDS, at_least):
                return
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._update, daemon=True)
                self._worker.start()

    def _update(self):
        try:
            value = self._fetch()
        except Exception as error:
            log.warning("Không lấy được VN-Index: %s", type(error).__name__)
            value = None
        with self._lock:
            self._checked_at = time.monotonic()
            # Lần này lỗi thì giữ số cũ. current() sẽ ẩn nó khi đã quá cũ.
            if value:
                self._value = value

    def _fetch(self):
        end = int(time.time())
        request = urllib.request.Request(
            URL.format(start=end - HISTORY_SECONDS, end=end), headers={"User-Agent": USER_AGENT}
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
            return parse_history(response.read(BODY_MAX))


def from_env():
    return Market(os.environ.get("MARKET_ENABLED", "1") != "0")
