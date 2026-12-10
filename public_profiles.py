"""Số liệu công khai của chủ trang trên Duolingo và YouTube, cho trang chủ và trang Đang diễn ra.

Trang chỉ hỏi hồ sơ hoặc danh sách công khai mà chủ trang tự điền ở /admin/ho-so. Chưa điền thì không hỏi gì.
Không gửi thông tin nào của khách. Kết quả nằm trong bộ nhớ, 15 phút mới hỏi lại một lần,
và chỉ hỏi khi có người đang xem trang. Hỏi lỗi thì giữ số cũ.

Duolingo không có API chính thức. Trang dùng địa chỉ hồ sơ công khai mà trang web của họ dùng,
nên nó có thể hỏng bất cứ lúc nào. Khi đó ô Duolingo tự ẩn.
YouTube: trang đọc bản tin RSS của một danh sách phát công khai, không cần khoá hay đăng nhập.
Bản tin xếp video theo thứ tự trong danh sách, nên video đứng đầu danh sách được coi là video vừa lưu.
"""
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from xml.etree import ElementTree

import spotify

log = logging.getLogger("site.public_profiles")

CACHE_SECONDS = 900
ERROR_SECONDS = 300
TIMEOUT_SECONDS = 5.0
BODY_MAX = 1024 * 1024
USER_AGENT = "hoangphucle.com/1.0 (+https://hoangphucle.com)"
DUOLINGO_API = "https://www.duolingo.com/2017-06-30/users"
YOUTUBE_FEED = "https://www.youtube.com/feeds/videos.xml"
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"

NAME_SHAPES = {
    "duolingo": re.compile(r"[A-Za-z0-9_.-]{1,40}"),
    # Mã danh sách phát. WL (Xem sau) và LL (Video đã thích) luôn riêng tư nên không nhận.
    "youtube": re.compile(r"(?!(?:WL|LL)$)[A-Za-z0-9_-]{10,64}"),
}
PROFILE_PATHS = {"duolingo": "/profile/"}
# Mã danh sách phát của YouTube phân biệt chữ hoa chữ thường.
CASE_SENSITIVE = {"youtube"}

# Mã khoá học của Duolingo. Mã lạ thì dùng tên tiếng Anh họ trả về.
LANGUAGES = {
    "en": "tiếng Anh", "ja": "tiếng Nhật", "ko": "tiếng Hàn", "zs": "tiếng Trung", "zh": "tiếng Trung",
    "fr": "tiếng Pháp", "es": "tiếng Tây Ban Nha", "de": "tiếng Đức", "it": "tiếng Ý", "pt": "tiếng Bồ Đào Nha",
    "ru": "tiếng Nga", "th": "tiếng Thái", "vi": "tiếng Việt", "dn": "tiếng Hà Lan",
    "math": "Toán", "music": "Âm nhạc", "chess": "Cờ vua",
}

PENDING = {"pending": True}

_lock = threading.Lock()
_cache = {}
_workers = set()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _dict(value):
    return value if isinstance(value, dict) else {}


def clean_account(kind, value):
    """Duolingo: tên trần, tên có @ ở đầu, hoặc link hồ sơ. YouTube: link danh sách phát hoặc mã của nó.
    Trả về chuỗi rỗng nếu không hợp lệ."""
    value = (value or "").strip()
    if kind == "youtube":
        if "list=" in value:
            value = urllib.parse.parse_qs(urllib.parse.urlsplit(value).query).get("list", [""])[0]
    else:
        path = PROFILE_PATHS[kind]
        if path in value:
            value = value.split(path, 1)[1].split("/", 1)[0].split("?", 1)[0]
        value = value.lstrip("@")
    return value if NAME_SHAPES[kind].fullmatch(value) else ""


def profile_url(kind, account):
    if kind == "youtube":
        return f"https://www.youtube.com/playlist?list={urllib.parse.quote(account)}"
    return f"https://www.duolingo.com{PROFILE_PATHS[kind]}{urllib.parse.quote(account)}"


def _get(url, accept):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS, context=spotify.tls_context()) as resp:
        body = resp.read(BODY_MAX + 1)
    if len(body) > BODY_MAX:
        raise ValueError("Câu trả lời quá lớn")
    return body


def _get_json(url):
    return json.loads(_get(url, "application/json").decode("utf-8", errors="replace"))


def course_name(course):
    code = course.get("learningLanguage")
    if code in LANGUAGES:
        return LANGUAGES[code]
    title = course.get("title")
    return title if isinstance(title, str) else ""


def parse_duolingo(data):
    """Chuỗi ngày học, ngày học gần nhất của chuỗi đó và khoá đang học. Hồ sơ đặt riêng tư thì trả None."""
    users = _dict(data).get("users")
    if not isinstance(users, list) or not users or not isinstance(users[0], dict):
        return None
    user = users[0]
    current = _dict(_dict(user.get("streakData")).get("currentStreak"))
    streak = current.get("length") if _is_int(current.get("length")) else user.get("streak")
    end_date = current.get("endDate")
    courses = [
        {"id": course.get("id"), "name": course_name(course), "xp": course["xp"]}
        for course in user.get("courses") or []
        if isinstance(course, dict) and _is_int(course.get("xp"))
    ]
    courses = [course for course in courses if course["name"]]
    courses.sort(key=lambda course: course["xp"], reverse=True)
    studying = next((c for c in courses if c["id"] == user.get("currentCourseId")), courses[0] if courses else None)
    if not _is_int(streak) and not studying:
        return None
    return {
        "streak": streak if _is_int(streak) and streak > 0 else 0,
        "last_day": end_date if isinstance(end_date, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_date) else "",
        "course": studying["name"] if studying else "",
        "xp": user.get("totalXp") if _is_int(user.get("totalXp")) else None,
    }


def fetch_duolingo(username):
    query = urllib.parse.urlencode({"username": username})
    return parse_duolingo(_get_json(f"{DUOLINGO_API}?{query}"))


def parse_youtube(body):
    """Video đứng đầu danh sách phát, kèm tên kênh và tên danh sách. Danh sách trống hoặc lỗi thì trả None."""
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    entries = root.findall(f"{ATOM}entry")
    for entry in entries:
        video_id = (entry.findtext(f"{YT}videoId") or "").strip()
        title = (entry.findtext(f"{ATOM}title") or "").strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) and title:
            return {
                "video": title[:200],
                "channel": (entry.findtext(f"{ATOM}author/{ATOM}name") or "").strip()[:120],
                "playlist": (root.findtext(f"{ATOM}title") or "").strip()[:120],
                "url": f"https://www.youtube.com/watch?v={video_id}",
            }
    return None


def fetch_youtube(playlist_id):
    query = urllib.parse.urlencode({"playlist_id": playlist_id})
    return parse_youtube(_get(f"{YOUTUBE_FEED}?{query}", "application/atom+xml"))


FETCHERS = {"duolingo": fetch_duolingo, "youtube": fetch_youtube}


def _refresh(key):
    kind, account = key
    try:
        data = FETCHERS[kind](account)
    except Exception as error:
        log.warning("Không lấy được số liệu %s: %s", kind, type(error).__name__)
        data = None
    with _lock:
        old = _cache.get(key)
        if data:
            _cache[key] = (time.monotonic() + CACHE_SECONDS, data)
        else:
            _cache[key] = (time.monotonic() + ERROR_SECONDS, old[1] if old else None)
        _workers.discard(key)


def lookup(kind, account, allow_network=True):
    """Số liệu đang có trong bộ nhớ. Hết hạn thì hỏi lại ở nền, trong lúc đó vẫn trả số cũ.
    Chưa hỏi xong lần nào thì trả PENDING. Đã hỏi mà không có gì thì trả None."""
    if not account:
        return None
    key = (kind, account if kind in CASE_SENSITIVE else account.lower())
    with _lock:
        entry = _cache.get(key)
        if allow_network and (not entry or time.monotonic() >= entry[0]) and key not in _workers:
            _workers.add(key)
            threading.Thread(target=_refresh, args=(key,), daemon=True).start()
    return entry[1] if entry else dict(PENDING)
