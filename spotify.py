"""Hiện bài đang phát hoặc đang tạm dừng trên Spotify. Không có bài nào thì hiện bài vừa nghe.

Chỉ máy chủ gọi Spotify, và chỉ khi có người đang xem. Trình duyệt của khách chỉ hỏi /dang-nghe.json của trang.
Thiếu SPOTIFY_CLIENT_ID hoặc SPOTIFY_REFRESH_TOKEN trong .env thì tính năng tự tắt.
Không bao giờ ghi token ra log hay ra màn hình.

Quy định của Spotify: tên bài phải đi kèm logo Spotify và link về đúng bài đó (xem templates/_spotify.html).
Bài không có link thì không hiện. Dữ liệu bài hát chỉ nằm trong bộ nhớ, không ghi xuống đĩa.
"""
import hashlib
import json
import logging
import os
import ssl
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

log = logging.getLogger("site.spotify")

TOKEN_URL = "https://accounts.spotify.com/api/token"
PLAYING_URL = "https://api.spotify.com/v1/me/player/currently-playing"
RECENT_URL = "https://api.spotify.com/v1/me/player/recently-played?limit=1"
TIMEOUT_SECONDS = 5
# Đang phát nhạc thì hỏi lại nhanh, để đổi bài là trang đổi theo. Spotify không có cách tự báo khi đổi bài.
CACHE_SECONDS = 5
IDLE_SECONDS = 10
ERROR_SECONDS = 30
# Spotify chậm hay lỗi mạng thoáng qua thì vẫn hiện bài vừa lấy thêm một lát, để trang không nháy.
# Cộng với thời gian giữ ở trên không quá 30 giây, đúng như trang /rieng-tu đã ghi.
STALE_SECONDS = 20
RATE_LIMIT_MAX_SECONDS = 3600
# Trang chỉ chờ Spotify tối đa chừng này giây. Chậm hơn thì trang hiện chữ đã gõ trong /admin.
PAGE_WAIT_SECONDS = 1.5
BODY_MAX = 1024 * 1024
TEXT_MAX = 500
TOKEN_EXPIRY_MARGIN = 60
REJECTED_ERRORS = {"invalid_grant", "invalid_client", "unauthorized_client"}
SYSTEM_CERTS = "/etc/ssl/cert.pem"


def tls_context():
    """Kiểm tra chứng chỉ như thường lệ. Python tải từ python.org không có sẵn danh sách chứng chỉ, nên dùng của macOS."""
    return ssl.create_default_context(cafile=SYSTEM_CERTS if os.path.exists(SYSTEM_CERTS) else None)


def _clean(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:TEXT_MAX]


def _track_link(item):
    """Link về bài hát. Chỉ nhận link https tới open.spotify.com, vì link này sẽ hiện trên trang."""
    urls = item.get("external_urls")
    link = urls.get("spotify") if isinstance(urls, dict) else None
    if not isinstance(link, str) or len(link) > TEXT_MAX:
        return ""
    try:
        parts = urllib.parse.urlsplit(link)
    except ValueError:
        return ""
    return link if parts.scheme == "https" and parts.netloc == "open.spotify.com" else ""


def _song_fields(item):
    """Lấy tên bài, ca sĩ và link. Thiếu một trong ba thì trả về None."""
    if not isinstance(item, dict) or item.get("type", "track") != "track":
        return None
    artists = item.get("artists")
    if not isinstance(artists, list):
        return None
    song = _clean(item.get("name"))
    names = [_clean(artist.get("name")) for artist in artists if isinstance(artist, dict)]
    artist = _clean(", ".join(name for name in names if name))
    # Nhạc trong máy (file riêng) không có link về Spotify nên cũng không hiện.
    url = _track_link(item)
    if not song or not artist or not url:
        return None
    return {"song": song, "artist": artist, "url": url}


def parse_recent(body):
    """Bài nghe gần nhất. Spotify không đưa bài nghe trong phiên riêng tư vào danh sách này."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        return None
    played_at = items[0].get("played_at")
    try:
        when = datetime.fromisoformat(played_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    fields = _song_fields(items[0].get("track"))
    return {**fields, "live": False, "played_at": when.isoformat()} if fields else None


def parse_track(body):
    """Trả về bài, ca sĩ và link về bài nếu nhạc đang phát hoặc đang tạm dừng. Chỉ lấy đúng ba thứ đó.

    Bài dừng giữa chừng chưa nằm trong danh sách vừa nghe của Spotify, vì danh sách đó chỉ có bài đã phát xong.
    Nên phải hiện ở đây, nếu không trang sẽ nhảy sang một bài cũ từ lâu."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    # Podcast, quảng cáo đều không hiện.
    playing = data.get("is_playing")
    if not isinstance(playing, bool) or data.get("currently_playing_type") != "track":
        return None
    device = data.get("device")
    if isinstance(device, dict) and device.get("is_private_session"):
        return None
    item = data.get("item")
    fields = _song_fields(item)
    if not fields:
        return None
    out = {**fields, "live": playing, "paused": not playing}
    prog = data.get("progress_ms")
    dur = item.get("duration_ms") if isinstance(item, dict) else None
    if (
        isinstance(prog, int)
        and not isinstance(prog, bool)
        and isinstance(dur, int)
        and not isinstance(dur, bool)
        and 0 <= prog <= dur
        and dur > 0
    ):
        out["progress_ms"] = prog
        out["duration_ms"] = dur
    return out


class Spotify:
    def __init__(self, client_id, refresh_token, state_path):
        self.client_id = client_id or ""
        self._env_token = refresh_token or ""
        self._refresh_token = self._env_token
        self._state_path = Path(state_path)
        self._access_token = ""
        self._access_until = 0.0
        self._lock = threading.Lock()
        self._worker = None
        self._cache_value = None
        self._cache_until = 0.0
        self._show_until = 0.0
        self._switched_off = False
        # Mã cũ chưa có quyền xem bài vừa nghe. Đã biết thì thôi không hỏi lại, để log khỏi đầy.
        self._recent_denied = False
        if self.configured:
            self._load_saved_token()

    @property
    def configured(self):
        return bool(self.client_id and self._env_token)

    @property
    def enabled(self):
        return self.configured and not self._switched_off

    def current_track(self):
        """Bài đang phát, hoặc None. Không làm trang chậm quá PAGE_WAIT_SECONDS."""
        if not self.enabled:
            return None
        with self._lock:
            if time.monotonic() < self._cache_until:
                return self._shown()
            worker = self._worker
            if worker is None or not worker.is_alive():
                worker = threading.Thread(target=self._update_cache, daemon=True)
                self._worker = worker
                worker.start()
        worker.join(PAGE_WAIT_SECONDS)
        with self._lock:
            return self._shown()

    def _shown(self):
        # Bản cũ đã quá hạn thì không hiện, vì có thể bài đó đã dừng từ lâu.
        return self._cache_value if time.monotonic() < self._show_until else None

    # --- Gọi mạng ---

    def _update_cache(self):
        try:
            value, seconds = self._fetch_track()
        except Exception as error:
            # Chỉ ghi loại lỗi, để không bao giờ lộ token.
            log.warning("Không lấy được bài đang phát từ Spotify: %s", type(error).__name__)
            with self._lock:
                self._cache_until = time.monotonic() + ERROR_SECONDS
            return
        with self._lock:
            self._cache_value = value
            self._cache_until = time.monotonic() + seconds
            self._show_until = self._cache_until + STALE_SECONDS

    def _fetch_track(self):
        token = self._valid_access_token()
        if not token:
            return None, ERROR_SECONDS
        status, headers, body = self._send(PLAYING_URL, {"Authorization": f"Bearer {token}"})
        if status == 401:
            # Token hết hạn sớm hơn dự kiến: xin token mới rồi thử lại đúng một lần.
            self._access_token = ""
            token = self._valid_access_token()
            if not token:
                return None, ERROR_SECONDS
            status, headers, body = self._send(PLAYING_URL, {"Authorization": f"Bearer {token}"})
        if status == 429:
            return None, self._retry_after(headers)
        if status not in (200, 204):
            # 204 nghĩa là không có gì đang phát, hoặc đang ở phiên riêng tư. Mã khác là có lỗi, ví dụ 403 khi hết Premium.
            log.warning("Spotify trả về mã %s khi hỏi bài đang phát.", status)
            return None, ERROR_SECONDS
        track = parse_track(body) if status == 200 else None
        if track is not None:
            return track, CACHE_SECONDS
        return self._fetch_recent(token), IDLE_SECONDS

    def _fetch_recent(self, token):
        if self._recent_denied:
            return None
        status, _headers, body = self._send(RECENT_URL, {"Authorization": f"Bearer {token}"})
        if status == 403:
            self._recent_denied = True
            log.warning("Mã đăng nhập Spotify chưa có quyền xem bài vừa nghe. Hãy chạy lại spotify_login.py.")
            return None
        return parse_recent(body) if status == 200 else None

    @staticmethod
    def _retry_after(headers):
        try:
            seconds = int(headers.get("Retry-After", ERROR_SECONDS))
        except (TypeError, ValueError):
            seconds = ERROR_SECONDS
        return min(max(seconds, ERROR_SECONDS), RATE_LIMIT_MAX_SECONDS)

    def _valid_access_token(self):
        if self._access_token and time.monotonic() < self._access_until:
            return self._access_token
        return self._refresh_access_token()

    def _refresh_access_token(self):
        form = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "refresh_token": self._refresh_token,
            "client_id": self.client_id,
        }).encode()
        status, _headers, body = self._send(
            TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form
        )
        try:
            data = json.loads(body)
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        if status in (400, 401) and data.get("error") in REJECTED_ERRORS:
            self._switched_off = True
            log.warning("Spotify từ chối mã đăng nhập, đã tắt tính năng. Hãy chạy lại spotify_login.py.")
            return ""
        token = data.get("access_token")
        if status != 200 or not isinstance(token, str) or not token:
            log.warning("Spotify không cấp mã truy cập mới, mã trả về %s.", status)
            return ""
        expires_in = data.get("expires_in")
        expires_in = expires_in if isinstance(expires_in, int) and expires_in > 0 else 3600
        self._access_token = token
        self._access_until = time.monotonic() + max(expires_in - TOKEN_EXPIRY_MARGIN, 1)
        # Với PKCE, Spotify có thể cấp mã mới. Phải giữ mã mới nhất, nếu không lần sau sẽ bị từ chối.
        rotated = data.get("refresh_token")
        if isinstance(rotated, str) and rotated and rotated != self._refresh_token:
            self._refresh_token = rotated
            self._save_token(rotated)
        return token

    def _send(self, url, headers, data=None):
        """Gửi một yêu cầu, tối đa 5 giây. Trả về (mã trạng thái, header, nội dung)."""
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
                return response.status, response.headers, response.read(BODY_MAX)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers, error.read(BODY_MAX)

    # --- Lưu mã đăng nhập mới nhất ---

    def _fingerprint(self):
        return hashlib.sha256(self._env_token.encode()).hexdigest()

    def _load_saved_token(self):
        """Dùng mã đã được Spotify đổi. Nếu .env có mã mới (đăng nhập lại) thì bỏ qua mã đã lưu."""
        try:
            saved = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(saved, dict) and saved.get("from_env") == self._fingerprint():
            token = saved.get("token")
            if isinstance(token, str) and token:
                self._refresh_token = token

    def _save_token(self, token):
        temp_name = None
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temp_name = tempfile.mkstemp(dir=self._state_path.parent, prefix=".spotify-", suffix=".tmp")
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                json.dump({"from_env": self._fingerprint(), "token": token}, output)
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, self._state_path)
        except OSError as error:
            log.warning("Không lưu được mã đăng nhập Spotify mới: %s", type(error).__name__)
            if temp_name:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass


def from_env(state_path):
    return Spotify(
        os.environ.get("SPOTIFY_CLIENT_ID", "").strip(),
        os.environ.get("SPOTIFY_REFRESH_TOKEN", "").strip(),
        state_path,
    )
