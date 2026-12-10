"""Trang 404 dễ chịu hơn: đoán xem khách muốn tới trang nào (đi cùng templates/loi_404.html và static/loi-404.js).

Địa chỉ khách gõ được so với danh sách app.py đưa vào: trang công khai (all_pages), bài Phân tích đã đăng và ghi chú
trong Vườn. So không phân biệt dấu, hoa thường, gạch nối, và chịu được vài chữ gõ nhầm:
/phantich ra /phan-tich, /Thi-Truong ra /thi-truong, /phan-tich/casa-nim ra bài có CASA và NIM trong tên.

Chỉ so với danh sách đưa vào, toàn thứ đã công khai, nên không bao giờ gợi ý trang quản trị, bản nháp hay link riêng.
Bản chuẩn hoá của danh sách được giữ lại, chỉ dựng lại khi danh sách đổi (thêm bài, đổi tên ghi chú). Kết quả của
từng địa chỉ cũng được nhớ, vì máy dò hay gõ đi gõ lại cùng một địa chỉ lạ.
"""
import re
import threading
import unicodedata
from collections import OrderedDict

import ban_chu
from terminal_card import SITE_URL, plain

LIMIT = 5
# Điểm thấp nhất để thành một gợi ý, và điểm để coi là chắc chắn (hiện to ở đầu trang).
MIN_SCORE = 0.6
SHORT_MIN_SCORE = 0.75  # Địa chỉ chỉ hai, ba chữ cái: dễ khớp bừa, nên đòi giống hơn.
SURE_SCORE = 0.8
SURE_GAP = 0.1
QUERY_MAX = 80  # Chỉ xét ngần này chữ đầu của địa chỉ.
TOKENS_MAX = 12
MEMO_MAX = 512
DISPLAY_MAX = 100
# Phòng xa: dù app.py có lỡ đưa vào, những địa chỉ này không bao giờ thành gợi ý.
PRIVATE_PREFIXES = ("/admin", "/hen/", "/thu-vien/", "/offline")
KIND_ORDER = {"Trang": 0, "Phân tích": 1, "Vườn": 2}
WORD = re.compile(r"[a-z0-9]+")
# Địa chỉ tiếng Anh người ta hay đoán (/about, /blog...). Chỉ thêm chữ để so cho trang đã có trong danh sách.
ALIASES = {
    "/en": ("about", "english"),
    "/lien-he": ("contact",),
    "/ghi-chep": ("blog", "notes"),
    "/cv": ("resume",),
    "/tim": ("search",),
    "/feed.xml": ("rss", "atom", "feed"),
    "/phan-tich": ("analysis", "posts"),
    "/thi-truong": ("market", "markets"),
    "/so-luu-but": ("guestbook",),
    "/vuon": ("garden",),
    "/tu-sach": ("books",),
    "/trang": ("sitemap",),
}

_lock = threading.Lock()
_index = {"key": None, "entries": (), "version": 0}
_memo = OrderedDict()
stats = {"builds": 0}  # Số lần dựng lại bản chuẩn hoá, để kiểm thử thấy bộ nhớ đệm có tác dụng.


def fold(text):
    """Chữ thường, bỏ dấu tiếng Việt: "Thị Trường" thành "thi truong", "Đ" thành "d"."""
    text = unicodedata.normalize("NFD", str(text).lower()).replace("đ", "d")
    return "".join(char for char in text if not unicodedata.combining(char))


def words(text):
    return WORD.findall(fold(text))


def compact(text):
    """Chỉ còn chữ và số, dính liền: "/Phân-tích" thành "phantich"."""
    return "".join(words(text))


def distance(first, second, limit):
    """Số lần sửa (thêm, bớt, thay một chữ, hay đổi chỗ hai chữ cạnh nhau) để chữ này thành chữ kia.
    Quá limit thì dừng sớm và trả limit + 1, để so cả trăm trang vẫn nhanh."""
    if first == second:
        return 0
    if abs(len(first) - len(second)) > limit:
        return limit + 1
    if not first or not second:
        return max(len(first), len(second))
    before = None
    previous = list(range(len(second) + 1))
    for row, left in enumerate(first, 1):
        current = [row] + [0] * len(second)
        for column, right in enumerate(second, 1):
            cost = 0 if left == right else 1
            value = min(previous[column] + 1, current[column - 1] + 1, previous[column - 1] + cost)
            if (before is not None and row > 1 and column > 1 and left == second[column - 2]
                    and first[row - 2] == right):
                value = min(value, before[column - 2] + 1)
            current[column] = value
        if min(current) > limit:
            return limit + 1
        before, previous = previous, current
    return previous[-1]


def similarity(first, second, floor=0.0):
    """Từ 0 (khác hẳn) tới 1 (giống hệt). Dưới floor thì trả 0 luôn, khỏi tính hết."""
    longest = max(len(first), len(second))
    if not longest:
        return 0.0
    limit = int((1 - floor) * longest)
    steps = distance(first, second, limit)
    return 0.0 if steps > limit else 1 - steps / longest


def _segments(path):
    return [part for part in (compact(piece) for piece in str(path).split("/")) if part]


def _entry(item):
    url, title = item["url"], item["title"]
    segments = _segments(url)
    last_piece = [piece for piece in url.split("/") if piece][-1:] or [""]
    # Bài Phân tích có ngày ở đầu tên (2026-11-06-nhnn-doi-tien): bỏ ngày đi để so với phần khách nhớ.
    undated = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", last_piece[0])
    aliases = ALIASES.get(url, ())
    tokens = set(words(url)) | set(words(title)) | set(aliases)
    return {
        "url": url, "title": title, "kind": item.get("kind", "Trang"),
        "path": "".join(segments),
        "section": segments[0] if segments else "",
        "keys": {key for key in (segments[-1] if segments else "", compact(undated), compact(title), *aliases) if key},
        "tokens": tokens,
        "words": {token for token in tokens if not token.isdigit()},
    }


def _entries(candidates):
    """Bản chuẩn hoá của danh sách, dựng lại khi danh sách đổi. Trả (phiên bản, các mục)."""
    seen, chosen = set(), []
    for item in candidates:
        url = str(item.get("url") or "")
        if not url.startswith("/") or url.startswith(PRIVATE_PREFIXES) or url in seen:
            continue
        seen.add(url)
        chosen.append({"url": url, "title": str(item.get("title") or url), "kind": item.get("kind") or "Trang"})
    key = tuple((item["url"], item["title"], item["kind"]) for item in chosen)
    with _lock:
        if _index["key"] == key:
            return _index["version"], _index["entries"]
    entries = tuple(_entry(item) for item in chosen)
    with _lock:
        if _index["key"] != key:
            _index.update(key=key, entries=entries, version=_index["version"] + 1)
            _memo.clear()
            stats["builds"] += 1
        return _index["version"], _index["entries"]


def _token_score(asked, entry):
    """Phần chữ khách gõ khớp được với chữ của trang (tính theo độ dài chữ), nhân thêm chút cho trang
    mà phần lớn tên đã được nhắc tới, để /phan-tich thắng các bài nằm dưới /phan-tich/."""
    if not asked:
        return 0.0
    total = matched = 0.0
    hit_words = set()
    for token in asked:
        weight = len(token)
        total += weight
        if token in entry["tokens"]:
            matched += weight
            hit_words.add(token)
            continue
        best, best_word = 0.0, None
        for other in entry["words"]:
            if len(token) >= 3 and other.startswith(token):
                score = 0.9
            elif len(token) >= 4 and len(other) >= 4:
                score = similarity(token, other, 0.75)
            else:
                continue
            if score > best:
                best, best_word = score, other
        if best:
            matched += weight * best
            hit_words.add(best_word)
    recall = matched / total
    precision = len(hit_words & entry["words"]) / len(entry["words"]) if entry["words"] else 0.0
    return recall * (0.75 + 0.25 * precision)


def _score(query, entry):
    whole = similarity(query["path"], entry["path"], MIN_SCORE)
    last = max((similarity(query["last"], key, MIN_SCORE) for key in entry["keys"]), default=0.0)
    if query["section"] and entry["section"] and query["section"] != entry["section"] and len(query["segments"]) > 1:
        last *= 0.9  # Đúng tên mà sai mục (/vuon/x so với /phan-tich/x) thì kém một chút.
    return max(whole, last, _token_score(query["tokens"], entry))


def _query(path):
    segments = _segments(str(path)[:QUERY_MAX * 2])
    joined = "".join(segments)[:QUERY_MAX]
    tokens = list(dict.fromkeys(words(str(path)[:QUERY_MAX * 2])))[:TOKENS_MAX]
    return {"path": joined, "segments": segments, "section": segments[0] if segments else "",
            "last": segments[-1][:QUERY_MAX] if segments else "", "tokens": tokens}


def suggest(path, candidates, limit=LIMIT):
    """Gợi ý cho một địa chỉ không có: {"best": mục chắc chắn hay None, "items": các mục còn lại}.
    Mỗi mục là {"url", "title", "kind", "score"}. Tổng cộng không quá limit mục."""
    version, entries = _entries(candidates)
    query = _query(path)
    memo_key = (version, query["path"], tuple(query["tokens"]), str(path), limit)
    with _lock:
        if memo_key in _memo:
            _memo.move_to_end(memo_key)
            return _memo[memo_key]
    result = {"best": None, "items": []}
    if len(query["path"]) >= 2:
        floor = SHORT_MIN_SCORE if len(query["path"]) <= 3 else MIN_SCORE
        scored = []
        for entry in entries:
            if entry["url"] == path:
                continue  # Không gợi ý lại chính địa chỉ vừa hỏng (trang có thật nhưng món bên trong đã mất).
            score = _score(query, entry)
            if score >= floor:
                scored.append((score, entry))
        scored.sort(key=lambda pair: (-pair[0], KIND_ORDER.get(pair[1]["kind"], 9), len(pair[1]["url"]), pair[1]["url"]))
        found = [{"url": entry["url"], "title": entry["title"], "kind": entry["kind"], "score": round(score, 3)}
                 for score, entry in scored[:limit]]
        if found and found[0]["score"] >= SURE_SCORE and (len(found) == 1 or found[0]["score"] - found[1]["score"] >= SURE_GAP):
            result = {"best": found[0], "items": found[1:]}
        else:
            result = {"best": None, "items": found}
    with _lock:
        _memo[memo_key] = result
        while len(_memo) > MEMO_MAX:
            _memo.popitem(last=False)
    return result


def shown_path(path):
    """Địa chỉ để in lại cho khách xem: bỏ ký tự điều khiển (mã màu lạ trong Terminal), cắt bớt nếu quá dài."""
    text = plain(str(path))
    return text if len(text) <= DISPLAY_MAX else text[:DISPLAY_MAX - 1] + "…"


def search_words(path):
    """Chữ trong địa chỉ, để điền sẵn vào ô Tìm: /phan-tich/casa-nim thành "phan tich casa nim"."""
    return " ".join(list(dict.fromkeys(words(path)))[:TOKENS_MAX])[:100]


def game_word(path):
    """Đường dẫn cho trò chơi: chữ thường không dấu, chỉ chữ, số, / và -, tối đa 16 ký tự.
    Dài quá thì lấy đoạn cuối, bỏ ngày ở đầu tên bài Phân tích (2026-11-06-...)."""
    text = re.sub(r"[^a-z0-9/-]", "", fold(path))
    text = re.sub(r"/{2,}", "/", text).rstrip("/")
    if len(text) > 16:
        tail = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", text.rsplit("/", 1)[-1])
        text = "/" + tail[:15].strip("-")
    return text if len(text) >= 2 else "/404"


def text(pen, path, result, text_paths=()):
    """Bản chữ cho curl: báo không có trang, rồi các gợi ý. Trang có bản chữ thì ghi sẵn lệnh curl."""
    host = SITE_URL.removeprefix("https://")
    lines = [f"Không có trang nào ở {shown_path(path)}.", ""]
    found = ([result["best"]] if result["best"] else []) + result["items"]
    if found:
        lines.append(pen.bold("Có phải bạn muốn tìm:"))
        for item in found:
            url = item["url"]
            as_text = url == "/" or url.startswith(tuple(text_paths))
            lines.append(f"  {plain(item['title'])}")
            lines.append(pen.dim(f"    curl {host}{url}") if as_text else pen.dim(f"    {SITE_URL}{url}"))
    else:
        lines.append("Mình chưa đoán ra bạn cần trang nào. Danh sách mọi trang:")
        lines.append(pen.dim(f"  {SITE_URL}/trang"))
    return ban_chu.page(pen, "404 · Không tìm thấy trang", lines, ("", "/phan-tich", "/thi-truong"))
