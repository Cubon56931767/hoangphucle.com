"""Giữ số lấy từ các API bên ngoài: máy bay (adsb.lol), bão (GDACS), quỹ đạo ISS (CelesTrak), ảnh thiên văn (NASA),
tỉ lệ cược kỳ họp Fed (Polymarket), Internet Việt Nam (Cloudflare Radar).

- Mỗi nguồn có hạn làm mới riêng. Bản lấy được gần nhất ghi ra data/ngoai/<tên>.json, khởi động lại không phải hỏi lại.
- Trang chỉ đọc bản đang có. Hết hạn thì một luồng nền hỏi lại; hỏi lỗi thì giữ bản cũ và chờ một lúc mới thử lại.
- Máy chủ chỉ gửi yêu cầu lấy số, không gửi gì về khách đang xem trang.
"""
import json
import logging
import os
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import spotify

log = logging.getLogger("site.ngoai")

USER_AGENT = "hoangphucle.com/1.0"
_dir = None


def network_on():
    """NGUON_NGOAI=tat (kiểm thử đặt) thì không nguồn nào tự gọi mạng; refresh() gọi tay vẫn chạy."""
    return os.environ.get("NGUON_NGOAI", "").strip().lower() != "tat"


def use_dir(path):
    """Thư mục lưu bản gần nhất của mọi nguồn (app.py gọi lúc khởi động)."""
    global _dir
    _dir = Path(path)


def data_dir():
    return _dir


def get_raw(url, headers=None, timeout=10, limit=3_000_000):
    """Tải về (bytes, kiểu nội dung) qua HTTPS có kiểm chứng chỉ. Quá `limit` byte thì bỏ."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout, context=spotify.tls_context()) as response:
        body = response.read(limit + 1)
        kind = response.headers.get("Content-Type", "")
    if len(body) > limit:
        raise ValueError("Tệp quá lớn")
    return body, kind


def get_json(url, headers=None, timeout=10, limit=3_000_000):
    body, _ = get_raw(url, {"Accept": "application/json", **(headers or {})}, timeout, limit)
    return json.loads(body)


def write_atomic(path, data):
    """Ghi file qua file tạm rồi thay một lần, để không bao giờ còn file viết dở."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".moi-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


class Source:
    """Một nguồn số. `fetch()` trả về dữ liệu đã đọc gọn (dict, list) hay None nếu chưa có gì đáng giữ.

    ttl: bao lâu thì hỏi lại (giây). retry: hỏi lỗi thì chờ ngần này mới thử lại. keep: bản cũ quá ngần này thì thôi
    không hiện nữa (số máy bay cũ 1 giờ là vô nghĩa, còn tỉ lệ cược cũ một ngày vẫn có ích nếu ghi rõ giờ)."""

    def __init__(self, name, fetch, ttl, retry=300, keep=None, persist=True):
        self.name, self.fetch, self.ttl, self.retry = name, fetch, ttl, retry
        self.keep, self.persist = keep, persist
        self._lock = threading.Lock()
        self._value = None
        self._at = 0.0  # Giờ (epoch) của bản đang giữ.
        self._next = 0.0  # Sớm nhất lúc nào được hỏi lại (đồng hồ đơn điệu).
        self._loaded_from = None
        self._busy = False

    def _path(self):
        """File lưu bản gần nhất. Nguồn theo vị trí của khách đặt persist=False: chỉ giữ trong bộ nhớ."""
        return _dir / f"{self.name}.json" if _dir and self.persist else None

    def _load(self):
        path = self._path()
        if path == self._loaded_from:
            return
        self._loaded_from = path
        self._value, self._at, self._next = None, 0.0, 0.0
        if path is None:
            return
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            self._value, self._at = saved["data"], float(saved["at"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def _fresh(self, now):
        return self._value is not None and now - self._at < self.ttl

    def _usable(self, now):
        if self._value is None:
            return None
        if self.keep is not None and now - self._at > self.keep:
            return None
        return self._value

    def refresh(self):
        """Hỏi ngay (luồng nền hay vòng lặp gọi). Trả về True nếu lấy được bản mới."""
        try:
            value = self.fetch()
        except Exception as error:
            log.warning("Không lấy được %s: %s", self.name, type(error).__name__)
            value = None
        with self._lock:
            self._busy = False
            if value is None:
                self._next = time.monotonic() + self.retry
                return False
            self._value, self._at = value, time.time()
            self._next = time.monotonic() + min(self.ttl, self.retry)
            path = self._path()
        if path is not None:
            try:
                write_atomic(path, json.dumps({"at": self._at, "data": value}, ensure_ascii=False).encode("utf-8"))
            except OSError as error:
                log.warning("Không ghi được %s: %s", path.name, type(error).__name__)
        return True

    def get(self, wait=0.0, network=True):
        """Bản đang có (có thể hơi cũ). Hết hạn thì hỏi lại ở nền; chưa có gì thì chờ tối đa `wait` giây."""
        now = time.time()
        with self._lock:
            self._load()
            if self._fresh(now) or not network or not network_on():
                return self._usable(now)
            start = not self._busy and time.monotonic() >= self._next
            if start:
                self._busy = True
            empty = self._value is None
        if start:
            worker = threading.Thread(target=self.refresh, name=f"ngoai-{self.name}", daemon=True)
            worker.start()
            if empty and wait > 0:
                worker.join(wait)
        with self._lock:
            return self._usable(time.time())

    def forget(self):
        """Quên bản đang giữ, xoá cả file (kiểm thử dùng để các bài thử không dính số của nhau)."""
        with self._lock:
            self._load()
            self._value, self._at, self._next = None, 0.0, 0.0
            path = self._path()
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass

    def updated(self):
        """Giờ của bản đang giữ (datetime UTC) hay None."""
        with self._lock:
            self._load()
            return datetime.fromtimestamp(self._at, timezone.utc) if self._value is not None else None

    def due(self):
        """Đã tới hạn hỏi lại chưa (vòng lặp nền dùng)."""
        if not network_on():
            return False
        with self._lock:
            self._load()
            return not self._fresh(time.time()) and not self._busy and time.monotonic() >= self._next
