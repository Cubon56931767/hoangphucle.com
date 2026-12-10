"""Tra thông tin một nguồn tài liệu từ DOI, ISBN, đường link hay tên bài, tên sách. Dùng cho trang /tham-khao.

Mọi kết quả là CSL-JSON (kiểu dữ liệu chung của các trình quản lý tài liệu như Zotero), chỉ lấy từ dữ liệu thật:
- DOI: Crossref (api.crossref.org). DOI không thuộc Crossref (DataCite như Zenodo, arXiv) thì hỏi doi.org kiểu CSL-JSON.
- ISBN: Open Library, dự phòng Google Books.
- Đường link: đọc thẻ meta của trang (citation_*, Open Graph, JSON-LD). Trang có citation_doi thì tra DOI đó.
- Tên bài, tên sách: Crossref (bài báo, chương sách) và Open Library (sách), trả về vài kết quả để người dùng chọn.

Không đoán thêm gì: trường nào nguồn không có thì để trống, trang sẽ báo thiếu để người dùng tự điền.
Module này không phụ thuộc Flask, nên luồng khác (như LaTeX Editor) gọi thẳng được: tra(), tra_doi(), bibtex().
"""
import html
import ipaddress
import json
import re
import socket
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

import spotify

USER_AGENT = "hoangphucle.com/1.0 (+https://hoangphucle.com/tham-khao)"
TIMEOUT = 10
TRANG_TOI_DA = 1_500_000
CHUOI_TOI_DA = 500
TAC_GIA_TOI_DA = 60
GIU_GIAY = 24 * 3600
GIU_TOI_DA = 500

DOI_MAU = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
ARXIV_MAU = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)


class LoiTra(Exception):
    """Lỗi người dùng đọc được (tiếng Việt)."""


# --- Gọi mạng ---


def _mo(url, headers=None, limit=3_000_000):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(request, timeout=TIMEOUT, context=spotify.tls_context()) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise LoiTra("Dữ liệu trả về quá lớn.")
    return body


def _json(url, headers=None):
    return json.loads(_mo(url, {"Accept": "application/json", **(headers or {})}))


# Bộ nhớ đệm nhỏ: cùng một DOI, ISBN, câu tìm trong một ngày thì không hỏi lại.
_dem = {}
_dem_khoa = threading.Lock()


def _nho(khoa, ham):
    now = time.time()
    with _dem_khoa:
        hit = _dem.get(khoa)
        if hit and now - hit[0] < GIU_GIAY:
            return hit[1]
    value = ham()
    with _dem_khoa:
        if len(_dem) >= GIU_TOI_DA:
            for old in sorted(_dem, key=lambda k: _dem[k][0])[:GIU_TOI_DA // 5]:
                _dem.pop(old, None)
        _dem[khoa] = (now, value)
    return value


def xoa_dem():
    with _dem_khoa:
        _dem.clear()


# --- Làm sạch ---


def _chu(value, toi_da=CHUOI_TOI_DA):
    """Chuỗi một dòng: bỏ thẻ HTML (Crossref hay để <i>, <sub> trong tên bài), giải mã &amp;, gộp khoảng trắng."""
    if value is None:
        return ""
    if isinstance(value, list):
        value = value[0] if value else ""
    if not isinstance(value, (str, int, float)):
        return ""
    text = html.unescape(re.sub(r"<[^>]{0,200}>", "", str(value)))
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch in " ")
    return " ".join(text.split())[:toi_da]


def _nam(value):
    match = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", str(value or ""))
    return int(match.group(1)) if match else None


THANG = {name: i + 1 for i, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"))}
THANG.update({name[:3]: i for name, i in list(THANG.items())})


def ngay_tu_chuoi(value):
    """'2016-11-18', '2016-11', 'November 18, 2016', '18 Nov 2016', '2016' thành [năm, tháng?, ngày?]. Không có năm: None."""
    text = _chu(value, 100).lower()
    match = re.match(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", text)
    if match:
        parts = [int(p) for p in match.groups() if p]
        return _ngay_hop_le(parts)
    year = _nam(text)
    if not year:
        return None
    month = next((THANG[w] for w in re.findall(r"[a-z]+", text) if w in THANG), None)
    parts = [year]
    if month:
        parts.append(month)
        day = re.search(r"\b(\d{1,2})\b", text.replace(str(year), " "))
        if day:
            parts.append(int(day.group(1)))
    return _ngay_hop_le(parts)


def _ngay_hop_le(parts):
    if not parts or not 1000 <= parts[0] <= 2100:
        return None
    if len(parts) > 1 and not 1 <= parts[1] <= 12:
        return [parts[0]]
    if len(parts) > 2 and not 1 <= parts[2] <= 31:
        return parts[:2]
    return parts[:3]


def ten_nguoi(full):
    """'Ian Goodfellow' thành {'given': 'Ian', 'family': 'Goodfellow'}. 'Goodfellow, Ian' cũng được.
    Tên tổ chức (có chữ như University, Bank, Ltd) giữ nguyên dạng literal."""
    full = _chu(full, 200)
    if not full:
        return None
    if re.search(r"\b(university|universit[àéy]|universidad|institute|bank|ltd|inc|association|organi[sz]ation|"
                 r"ministry|office|agency|council|committee|department|society|fund|centre|center|foundation|"
                 r"corporation|company|news|reuters|press|contributors|wikipedia|wikimedia|đại học|bộ|viện|ngân hàng|tổng cục)\b",
                 full, re.IGNORECASE):
        return {"literal": full}
    if "," in full:
        family, given = (p.strip() for p in full.split(",", 1))
        return {"family": family, "given": given} if given else {"family": family}
    words = full.split()
    if len(words) == 1:
        return {"family": words[0]}
    # Tiền tố họ kiểu van, von, de, da, del.
    for i in range(1, len(words) - 1):
        if words[i].lower() in ("van", "von", "de", "da", "del", "der", "di", "le", "la", "du"):
            return {"given": " ".join(words[:i]), "family": " ".join(words[i:])}
    return {"given": " ".join(words[:-1]), "family": words[-1]}


def _nguoi_crossref(items):
    out = []
    for item in (items or [])[:TAC_GIA_TOI_DA]:
        if not isinstance(item, dict):
            continue
        family, given, name = _chu(item.get("family"), 120), _chu(item.get("given"), 120), _chu(item.get("name"), 200)
        if family:
            out.append({"family": family, **({"given": given} if given else {})})
        elif name:
            out.append({"literal": name})
    return out


def _gon(csl):
    """Bỏ trường rỗng."""
    return {k: v for k, v in csl.items() if v not in (None, "", [], {})}


# --- Nhận dạng ô nhập ---


def chuan_doi(text):
    """Lấy DOI từ chuỗi (kể cả link https://doi.org/..., 'doi:10...'). Không có thì None."""
    text = urllib.parse.unquote(str(text or "")).strip()
    match = DOI_MAU.search(text)
    if not match:
        return None
    doi = match.group(1).rstrip(".,;)]}")
    return doi.lower() if len(doi) <= 200 else None


def chuan_isbn(text):
    """ISBN-10 hay ISBN-13 hợp lệ (đúng số kiểm tra), viết liền. Không phải thì None."""
    raw = re.sub(r"(?i)^\s*isbn(?:-1[03])?:?\s*", "", str(text or "").strip())
    digits = re.sub(r"[\s-]", "", raw).upper()
    if re.fullmatch(r"\d{9}[\dX]", digits):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits))
        return digits if total % 11 == 0 else None
    if re.fullmatch(r"97[89]\d{10}", digits):
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(digits))
        return digits if total % 10 == 0 else None
    return None


def isbn13(isbn):
    if len(isbn) == 13:
        return isbn
    core = "978" + isbn[:9]
    check = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core)) % 10) % 10
    return core + str(check)


def nhan_dang(text):
    """('doi' | 'isbn' | 'url' | 'tim', giá trị đã chuẩn)."""
    text = " ".join(str(text or "").split())[:CHUOI_TOI_DA]
    if not text:
        raise LoiTra("Bạn chưa nhập gì.")
    arxiv = ARXIV_MAU.search(text)
    if arxiv:
        return "doi", f"10.48550/arxiv.{arxiv.group(1)}"
    doi = chuan_doi(text)
    if doi and (text.lower().startswith(("10.", "doi:", "https://doi.org/", "http://doi.org/", "https://dx.doi.org/",
                                         "doi.org/")) or " " not in text and not text.lower().startswith("http")):
        return "doi", doi
    isbn = chuan_isbn(text)
    if isbn:
        return "isbn", isbn
    if re.match(r"(?i)^https?://", text) or re.match(r"(?i)^www\.[^\s]+\.[a-z]{2,}", text):
        return "url", text if text.lower().startswith("http") else "https://" + text
    return "tim", text


# --- DOI ---

LOAI_CROSSREF = {
    "journal-article": "article-journal", "book": "book", "monograph": "book", "edited-book": "book",
    "reference-book": "book", "book-chapter": "chapter", "book-section": "chapter", "book-part": "chapter",
    "proceedings-article": "paper-conference", "report": "report", "report-component": "report",
    "dissertation": "thesis", "posted-content": "article", "dataset": "dataset", "reference-entry": "entry-encyclopedia",
    "standard": "standard", "peer-review": "review",
}


def _ngay_crossref(item):
    for key in ("issued", "published-print", "published-online", "published", "created"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            clean = _ngay_hop_le([int(p) for p in parts[0] if isinstance(p, (int, float)) or str(p).isdigit()])
            if clean:
                return {"date-parts": [clean]}
    return None


def tu_crossref(item):
    """Một bản ghi 'message' của Crossref thành CSL-JSON."""
    loai = LOAI_CROSSREF.get(item.get("type"), "article")
    title = _chu(item.get("title"))
    subtitle = _chu(item.get("subtitle"))
    if subtitle and subtitle.lower() not in title.lower():
        title = f"{title}: {subtitle}"
    doi = _chu(item.get("DOI"), 200).lower()
    csl = {
        "type": loai,
        "title": title,
        "author": _nguoi_crossref(item.get("author")),
        "editor": _nguoi_crossref(item.get("editor")),
        "container-title": _chu(item.get("container-title")),
        "issued": _ngay_crossref(item),
        "volume": _chu(item.get("volume"), 40),
        "issue": _chu(item.get("issue"), 40),
        "page": _chu(item.get("page"), 40),
        "publisher": _chu(item.get("publisher"), 200),
        "publisher-place": _chu(item.get("publisher-location"), 120),
        "edition": _chu(item.get("edition-number"), 20),
        "ISBN": _chu(item.get("ISBN"), 20),
        "ISSN": _chu(item.get("ISSN"), 20),
        "DOI": doi,
        "URL": f"https://doi.org/{doi}" if doi else _chu(item.get("URL"), 1000),
        "_nguon": "Crossref",
    }
    if loai == "paper-conference" and not csl["container-title"]:
        csl["container-title"] = _chu((item.get("event") or {}).get("name"))
    return _gon(csl)


def tu_csl(data, nguon):
    """CSL-JSON từ doi.org (DataCite, mEDRA...): giữ các trường trang dùng, làm sạch từng trường."""
    csl = {"type": _chu(data.get("type"), 40) or "article", "_nguon": nguon}
    for key in ("title", "container-title", "publisher", "publisher-place", "volume", "issue", "page", "edition",
                "ISBN", "genre", "number"):
        csl[key] = _chu(data.get(key), 40 if key in ("volume", "issue", "page", "edition", "number") else CHUOI_TOI_DA)
    for role in ("author", "editor"):
        people = []
        for p in (data.get(role) or [])[:TAC_GIA_TOI_DA]:
            if isinstance(p, dict) and p.get("family"):
                people.append(_gon({"family": _chu(p["family"], 120), "given": _chu(p.get("given"), 120)}))
            elif isinstance(p, dict) and p.get("literal"):
                people.append({"literal": _chu(p["literal"], 200)})
        csl[role] = people
    parts = ((data.get("issued") or {}).get("date-parts") or [[None]])[0]
    clean = _ngay_hop_le([int(p) for p in parts if str(p).isdigit()]) if parts else None
    csl["issued"] = {"date-parts": [clean]} if clean else None
    doi = _chu(data.get("DOI"), 200).lower()
    csl["DOI"] = doi
    csl["URL"] = f"https://doi.org/{doi}" if doi else _chu(data.get("URL"), 1000)
    if csl["type"] in ("article", "post") and "arxiv" in doi:
        csl["type"] = "article"
        csl["container-title"] = csl.get("container-title") or "arXiv"
    return _gon(csl)


def tra_doi(doi):
    """CSL-JSON của một DOI. Không thấy: LoiTra."""
    doi = chuan_doi(doi)
    if not doi:
        raise LoiTra("DOI chưa đúng dạng (phải bắt đầu bằng 10.).")

    def hoi():
        try:
            data = _json("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/:;()"))
            return tu_crossref(data["message"])
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        try:
            body = _mo("https://doi.org/" + urllib.parse.quote(doi, safe="/:;()"),
                       {"Accept": "application/vnd.citationstyles.csl+json"})
            return tu_csl(json.loads(body), "doi.org")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise LoiTra("Không tìm thấy DOI này ở Crossref hay doi.org.") from None
            raise

    return _nho(("doi", doi), hoi)


# --- ISBN ---


def _tac_gia_open_library(data):
    """Open Library gộp cả người biên tập bộ sách vào authors. Có dòng by_statement ("Ian Goodfellow, Yoshua Bengio,
    and Aaron Courville") thì chỉ giữ người có tên trong dòng đó."""
    people = [p for p in (ten_nguoi((a or {}).get("name")) for a in (data.get("authors") or [])[:TAC_GIA_TOI_DA]) if p]
    by = _chu(data.get("by_statement"), 1000).lower()
    if by:
        kept = [p for p in people if (p.get("family") or p.get("literal") or "").lower() in by]
        if kept:
            return kept
    # Không có by_statement (như cuốn Deep Learning của MIT Press): hỏi Wikidata, nơi tách tác giả (P50) khỏi người
    # biên tập. Google Books (đối chiếu ở _doi_chieu_google) hay trả 429 khi không có khoá, nên cần nguồn thứ hai.
    qid = next(iter(((data.get("identifiers") or {}).get("wikidata") or [])), "")
    if len(people) > 1 and re.fullmatch(r"Q\d{1,12}", str(qid)):
        try:
            names = " | ".join(_ho_gon(n) for n in _tac_gia_wikidata(qid))
        except (LoiTra, OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
            names = ""
        if names:
            kept = [p for p in people if _ho_gon(p.get("family") or p.get("literal")) in names]
            if kept:
                return kept
    return people


def _tac_gia_wikidata(qid):
    """Tên tác giả (P50, P2093) của một mục Wikidata, tiếng Anh."""
    entity = next(iter(_json(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json")["entities"].values()))
    claims = entity.get("claims") or {}
    values = [((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") for c in claims.get("P50") or []]
    ids = [v["id"] for v in values if isinstance(v, dict) and re.fullmatch(r"Q\d{1,12}", str(v.get("id")))][:50]
    names = [v for v in (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                         for c in claims.get("P2093") or []) if isinstance(v, str)]
    if ids:
        labels = _json("https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=labels&languages=en&ids="
                       + "|".join(ids))
        names += [((e.get("labels") or {}).get("en") or {}).get("value") or "" for e in labels["entities"].values()]
    return [_chu(n, 200) for n in names if n]


def _tu_open_library(data, isbn):
    csl = {
        "type": "book",
        "title": _chu(data.get("title")),
        "author": _tac_gia_open_library(data),
        "publisher": _chu(((data.get("publishers") or [{}])[0] or {}).get("name"), 200),
        "publisher-place": _chu(((data.get("publish_places") or [{}])[0] or {}).get("name"), 120),
        "ISBN": isbn,
        "_nguon": "Open Library",
    }
    subtitle = _chu(data.get("subtitle"))
    if subtitle and csl["title"] and subtitle.lower() not in csl["title"].lower():
        csl["title"] = f"{csl['title']}: {subtitle}"
    parts = ngay_tu_chuoi(data.get("publish_date"))
    csl["issued"] = {"date-parts": [parts[:1]]} if parts else None
    return _gon(csl)


def _tu_google_books(info, isbn):
    title = _chu(info.get("title"))
    subtitle = _chu(info.get("subtitle"))
    if subtitle:
        title = f"{title}: {subtitle}"
    parts = ngay_tu_chuoi(info.get("publishedDate"))
    return _gon({
        "type": "book", "title": title, "ISBN": isbn, "_nguon": "Google Books",
        "author": [p for p in (ten_nguoi(a) for a in (info.get("authors") or [])[:TAC_GIA_TOI_DA]) if p],
        "publisher": _chu(info.get("publisher"), 200),
        "issued": {"date-parts": [parts[:1]]} if parts else None,
    })


def _ho_gon(text):
    return _khong_dau(str(text or "")).lower()


def _doi_chieu_google(csl, isbn):
    """Open Library đôi khi ghi cả người biên tập bộ sách là tác giả (như Francis Bach ở cuốn Deep Learning).
    Google Books có cùng ISBN thì chỉ giữ người có tên ở cả hai nơi. Chỉ bớt người, không thêm; Google lỗi thì thôi."""
    authors = csl.get("author") or []
    if len(authors) < 2:
        return csl
    try:
        items = _json(f"https://www.googleapis.com/books/v1/volumes?q=isbn:{isbn}").get("items") or []
    except (OSError, ValueError):
        return csl
    names = " ".join(_ho_gon(n) for n in ((items[0].get("volumeInfo") or {}).get("authors") or [])) if items else ""
    if not names:
        return csl
    kept = [p for p in authors if _ho_gon(p.get("family") or p.get("literal")) in names]
    if kept and len(kept) < len(authors):
        csl = {**csl, "author": kept, "_nguon": "Open Library, đối chiếu Google Books"}
    return csl


def tra_isbn(isbn):
    isbn = chuan_isbn(isbn)
    if not isbn:
        raise LoiTra("ISBN chưa đúng (sai số kiểm tra). Bạn xem lại các chữ số.")

    def hoi():
        loi = None
        for key in dict.fromkeys((isbn, isbn13(isbn))):
            try:
                data = _json(f"https://openlibrary.org/api/books?bibkeys=ISBN:{key}&format=json&jscmd=data")
                if data.get(f"ISBN:{key}"):
                    return _doi_chieu_google(_tu_open_library(data[f"ISBN:{key}"], isbn), isbn)
            except (OSError, ValueError) as error:
                loi = error
        try:
            data = _json(f"https://www.googleapis.com/books/v1/volumes?q=isbn:{isbn}")
            items = data.get("items") or []
            if items:
                return _tu_google_books(items[0].get("volumeInfo") or {}, isbn)
        except (OSError, ValueError) as error:
            loi = error
        if loi:
            raise loi
        raise LoiTra("Không tìm thấy ISBN này ở Open Library hay Google Books. Bạn có thể nhập tay.")

    return _nho(("isbn", isbn), hoi)


# --- Đường link ---


def _host_an_toan(host):
    """Chỉ đọc trang trên Internet công khai: không đọc 127.0.0.1, mạng nhà, mạng Tailscale, máy trong tunnel."""
    if not host or host.lower() in ("localhost",) or host.lower().endswith((".local", ".internal", ".lan")):
        return False
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not address.is_global or address in ipaddress.ip_network("100.64.0.0/10"):
            return False
    return bool(infos)


class _KhongTuChuyen(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_mo_trang = urllib.request.build_opener(_KhongTuChuyen, urllib.request.HTTPSHandler(context=spotify.tls_context()))


def tai_trang(url):
    """HTML của một trang công khai (tối đa 3 lần chuyển trang, mỗi lần kiểm lại địa chỉ). Trả về (url cuối, chữ)."""
    for _ in range(4):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.port not in (None, 80, 443) or parts.username:
            raise LoiTra("Chỉ đọc được đường link http hay https thường.")
        if not _host_an_toan(parts.hostname):
            raise LoiTra("Không đọc được địa chỉ này.")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5",
                                                       "Accept-Language": "vi,en;q=0.8"})
        try:
            response = _mo_trang.open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            if error.code in (301, 302, 303, 307, 308) and error.headers.get("Location"):
                url = urllib.parse.urljoin(url, error.headers["Location"])
                continue
            raise LoiTra(f"Trang trả lời lỗi {error.code}. Bạn có thể nhập tay.") from None
        with response:
            kind = response.headers.get("Content-Type", "")
            if "html" not in kind.lower():
                raise LoiTra("Link này không phải trang web (có thể là PDF). Nếu là bài báo, bạn thử dán DOI.")
            body = response.read(TRANG_TOI_DA)
            charset = response.headers.get_content_charset() or "utf-8"
        return url, body.decode(charset, errors="replace")
    raise LoiTra("Trang chuyển hướng quá nhiều lần.")


class _DocMeta(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = []
        self.ld = []
        self.title = ""
        self._in_title = False
        self._in_ld = False
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attrs = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (attrs.get("name") or attrs.get("property") or attrs.get("itemprop") or "").strip().lower()
            if key and attrs.get("content"):
                self.meta.append((key, attrs["content"]))
        elif tag == "title" and not self.title:
            self._in_title = True
        elif tag == "script" and "ld+json" in attrs.get("type", "").lower():
            self._in_ld, self._buf = True, []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld.append("".join(self._buf))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._in_ld:
            self._buf.append(data)


def _ld_cac_muc(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    items = data if isinstance(data, list) else [data]
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append(item)
            out.extend(i for i in item.get("@graph") or [] if isinstance(i, dict))
    return out


def _ten_ld(value):
    if isinstance(value, list):
        return [n for v in value for n in _ten_ld(v)]
    if isinstance(value, dict):
        return [_chu(value.get("name"), 200)] if value.get("name") else []
    if isinstance(value, str):
        return [_chu(value, 200)]
    return []


def _bo_ten_trang(title, site, host=""):
    """'Deep learning - Wikipedia' thành 'Deep learning': đuôi là tên trang web (og:site_name) hay một phần tên miền
    (en.wikipedia.org), không phải một phần của tên bài."""
    title = _chu(title)
    site, host = str(site or "").strip().lower(), str(host or "").lower()
    for sep in (" - ", " | ", " – ", " :: "):
        head, _, tail = title.rpartition(sep)
        tail = tail.strip().lower()
        gon = re.sub(r"[^a-z0-9]", "", tail)
        if head and tail and len(tail) <= 40 and (tail == site or tail in site or (len(gon) >= 3 and gon in host)):
            return head.strip()
    return title


def _la_bai(item):
    kinds = item.get("@type") or []
    kinds = kinds if isinstance(kinds, list) else [kinds]
    return any(str(k).lower() in LOAI_BAI for k in kinds)


LOAI_BAI = ("article", "newsarticle", "blogposting", "scholarlyarticle", "report", "webpage", "reportagenewsarticle")


def tu_trang(url, text):
    """Đọc thẻ meta. Trả về CSL-JSON, hay ('doi', doi) khi trang có DOI để tra cho chuẩn."""
    doc = _DocMeta()
    try:
        doc.feed(text)
    except Exception:  # noqa: BLE001 - trang hỏng thì dùng phần đã đọc được.
        pass
    meta = {}
    authors = []
    for key, value in doc.meta:
        if key in ("citation_author", "dc.creator", "dc.contributor"):
            authors.append(value)
        else:
            meta.setdefault(key, value)
    doi = chuan_doi(meta.get("citation_doi") or meta.get("dc.identifier") or meta.get("prism.doi") or "")
    if doi:
        return ("doi", doi)
    ld = next((i for raw in doc.ld for i in _ld_cac_muc(raw) if _la_bai(i)), {})
    if not authors:
        authors = _ten_ld(ld.get("author"))
    if not authors and meta.get("author") and not meta["author"].startswith("http"):
        authors = [a.strip() for a in re.split(r",| and | và ", meta["author"]) if a.strip()][:10]
    site = meta.get("og:site_name") or _ten_ld(ld.get("publisher"))[:1] or [urllib.parse.urlsplit(url).hostname or ""]
    site = site[0] if isinstance(site, list) else site
    # og:title trước headline của JSON-LD: Wikipedia để dòng mô tả ngắn trong headline, tên bài ở og:title.
    title = _bo_ten_trang(meta.get("citation_title") or meta.get("dc.title") or meta.get("og:title")
                          or meta.get("twitter:title") or ld.get("name") or ld.get("headline") or doc.title, site,
                          urllib.parse.urlsplit(url).hostname)
    journal = meta.get("citation_journal_title")
    # Wiki (Wikipedia...) sửa liên tục: Cite Them Right lấy năm của lần sửa gần nhất, không phải ngày tạo bài.
    wiki = "wiki" in (urllib.parse.urlsplit(url).hostname or "") and ld.get("dateModified")
    date = wiki or (meta.get("citation_publication_date") or meta.get("citation_date") or meta.get("dc.date")
            or meta.get("article:published_time") or ld.get("datePublished") or meta.get("date")
            or meta.get("pubdate"))
    parts = ngay_tu_chuoi(date)
    canonical = meta.get("og:url") if str(meta.get("og:url", "")).startswith("http") else url
    csl = {
        "type": "article-journal" if journal else ("article-newspaper" if "newsarticle" in str(ld.get("@type", "")).lower()
                                                     else "webpage"),
        "title": _chu(title),
        "author": [p for p in (ten_nguoi(a) for a in authors[:TAC_GIA_TOI_DA]) if p],
        "container-title": _chu(journal or site, 200),
        "issued": {"date-parts": [parts]} if parts else None,
        "volume": _chu(meta.get("citation_volume"), 40),
        "issue": _chu(meta.get("citation_issue"), 40),
        "page": "–".join(p for p in (_chu(meta.get("citation_firstpage"), 20), _chu(meta.get("citation_lastpage"), 20))
                         if p),
        "publisher": _chu(meta.get("citation_publisher"), 200),
        "URL": _chu(canonical, 1000),
        "_nguon": "Trang web",
    }
    if not csl["title"]:
        raise LoiTra("Trang không có tiêu đề đọc được. Bạn có thể nhập tay.")
    return _gon(csl)


def tra_url(url):
    def hoi():
        try:
            cuoi, text = tai_trang(url)
        except (LoiTra, OSError):
            # Nhiều nhà xuất bản chặn máy đọc trang. Link có DOI (như .../doi/full/10.1080/...) thì tra DOI đó.
            doi = chuan_doi(url)
            if doi:
                return tra_doi(doi)
            raise
        ket_qua = tu_trang(cuoi, text)
        if isinstance(ket_qua, tuple):
            return dict(tra_doi(ket_qua[1]))
        return ket_qua

    return _nho(("url", url), hoi)


# --- Tìm theo tên ---


def tim_crossref(cau, so=5):
    query = urllib.parse.urlencode({"query.bibliographic": cau, "rows": so,
                                    "select": "DOI,title,subtitle,author,editor,container-title,issued,published-print,"
                                              "published-online,volume,issue,page,publisher,publisher-location,type,"
                                              "ISBN,edition-number,event"})
    data = _json("https://api.crossref.org/works?" + query)
    return [tu_crossref(item) for item in (data.get("message") or {}).get("items") or [] if item.get("title")]


def tim_open_library(cau, so=5):
    query = urllib.parse.urlencode({"q": cau, "limit": so,
                                    "fields": "title,subtitle,author_name,first_publish_year,publisher,publish_place,isbn"})
    data = _json("https://openlibrary.org/search.json?" + query)
    out = []
    for doc in data.get("docs") or []:
        if not doc.get("title"):
            continue
        title = _chu(doc["title"])
        if doc.get("subtitle"):
            title = f"{title}: {_chu(doc['subtitle'])}"
        isbn = next((i for i in doc.get("isbn") or [] if chuan_isbn(i) and len(i) == 13), "")
        out.append(_gon({
            "type": "book", "title": title,
            "author": [p for p in (ten_nguoi(a) for a in (doc.get("author_name") or [])[:TAC_GIA_TOI_DA]) if p],
            "issued": {"date-parts": [[int(doc["first_publish_year"])]]} if doc.get("first_publish_year") else None,
            "publisher": _chu(doc.get("publisher"), 200),
            "_nguon": "Open Library",
            "_isbn_goi_y": isbn,
            "_luu_y": "Năm là năm in lần đầu, nhà xuất bản có thể khác bản bạn đọc. Dán ISBN in trên sách để lấy đúng bản.",
        }))
    return out


_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tra-nguon")


def tim(cau):
    """Tìm cả hai nơi cùng lúc. Trả về {'bai': [...], 'sach': [...], 'chua_hoi_duoc': [tên nơi lỗi]}."""
    cau = _chu(cau, 300)
    if len(cau) < 3:
        raise LoiTra("Gõ dài hơn một chút để tìm.")

    def hoi():
        jobs = {"bai": _pool.submit(tim_crossref, cau), "sach": _pool.submit(tim_open_library, cau)}
        out = {"bai": [], "sach": [], "chua_hoi_duoc": []}
        for key, job in jobs.items():
            try:
                out[key] = job.result(timeout=TIMEOUT + 5)
            except Exception:  # noqa: BLE001 - một nơi lỗi thì vẫn trả kết quả nơi còn lại.
                out["chua_hoi_duoc"].append("Crossref" if key == "bai" else "Open Library")
        if out["chua_hoi_duoc"] and not out["bai"] and not out["sach"]:
            raise LoiTra("Không hỏi được Crossref và Open Library lúc này. Bạn thử lại sau nhé.")
        return out

    return _nho(("tim", cau.lower()), hoi)


def tra(text):
    """Cửa chung: {'kieu': 'mot', 'nguon': csl} hay {'kieu': 'nhieu', 'bai': [...], 'sach': [...]}."""
    kind, value = nhan_dang(text)
    try:
        if kind == "doi":
            return {"kieu": "mot", "nguon": tra_doi(value)}
        if kind == "isbn":
            return {"kieu": "mot", "nguon": tra_isbn(value)}
        if kind == "url":
            return {"kieu": "mot", "nguon": tra_url(value)}
        return {"kieu": "nhieu", **tim(value)}
    except LoiTra:
        raise
    except urllib.error.HTTPError as error:
        raise LoiTra(f"Nguồn dữ liệu trả lời lỗi {error.code}. Bạn thử lại sau nhé.") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise LoiTra("Không lấy được dữ liệu lúc này. Bạn thử lại sau, hoặc nhập tay.") from None


# --- BibTeX (cho LaTeX) ---

LOAI_BIBTEX = {"article-journal": "article", "article": "misc", "book": "book", "chapter": "incollection",
               "paper-conference": "inproceedings", "report": "techreport", "thesis": "phdthesis",
               "webpage": "online", "article-newspaper": "article", "article-magazine": "article", "dataset": "misc"}


def _bib_chu(text):
    text = str(text or "")
    for ch in "\\{}":
        text = text.replace(ch, "")
    return re.sub(r"([&%$#_])", r"\\\1", text)


def _khong_dau(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
                   if c.isascii() and c.isalnum())


def khoa_bibtex(csl, da_co=()):
    people = csl.get("author") or csl.get("editor") or []
    first = (people[0].get("family") or people[0].get("literal") or "") if people else ""
    word = next((w for w in re.findall(r"\w+", csl.get("title", "")) if len(w) > 3), "")
    year = str(((csl.get("issued") or {}).get("date-parts") or [[""]])[0][0] or "nd")
    base = (_khong_dau(first.split()[0] if first else "") or "nguon").lower() + year + _khong_dau(word).lower()
    key, n = base, 0
    while key in da_co:
        n += 1
        key = base + "abcdefghijklmnopqrstuvwxyz"[(n - 1) % 26]
    return key


def bibtex(csl, khoa=None):
    def names(role):
        return " and ".join("{" + _bib_chu(p["literal"]) + "}" if p.get("literal")
                            else _bib_chu(p.get("family", "")) + (", " + _bib_chu(p["given"]) if p.get("given") else "")
                            for p in csl.get(role) or [])

    loai = LOAI_BIBTEX.get(csl.get("type"), "misc")
    parts = ((csl.get("issued") or {}).get("date-parts") or [[None]])[0]
    container = {"article": "journal", "incollection": "booktitle", "inproceedings": "booktitle"}.get(loai)
    fields = [
        ("author", names("author")), ("editor", names("editor")), ("title", "{" + _bib_chu(csl.get("title")) + "}"
                                                                    if csl.get("title") else ""),
        (container or "howpublished" if loai in ("misc", "online") and csl.get("container-title") else container,
         _bib_chu(csl.get("container-title"))),
        ("year", parts[0] if parts and parts[0] else ""), ("volume", _bib_chu(csl.get("volume"))),
        ("number", _bib_chu(csl.get("issue") or csl.get("number"))), ("pages", re.sub(r"\s*[-–]+\s*", "--", str(csl.get("page") or ""))),
        ("edition", _bib_chu(csl.get("edition"))), ("publisher", _bib_chu(csl.get("publisher"))),
        ("address", _bib_chu(csl.get("publisher-place"))), ("isbn", csl.get("ISBN")), ("doi", csl.get("DOI")),
        ("url", "" if csl.get("DOI") else csl.get("URL")),
    ]
    if loai == "techreport":
        fields = [("institution", v) if k == "publisher" else (k, v) for k, v in fields]
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields if k and v)
    return f"@{loai}{{{khoa or khoa_bibtex(csl)},\n{body}\n}}\n"
