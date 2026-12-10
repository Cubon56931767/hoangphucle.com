"""Vườn ghi chú: biến chữ bạn gõ thành HTML an toàn, và kiểm tra webmention.

Cách viết trong một ghi chú:
- Dòng trống ngăn các đoạn. Dòng bắt đầu bằng "## " là tiêu đề nhỏ, "- " là gạch đầu dòng.
- [[Tên ghi chú khác]] hoặc [[Tên ghi chú khác|chữ hiện ra]] để trỏ sang ghi chú khác trong vườn.
- ((chú thích)) để thêm chú thích. Màn hình rộng thì nằm bên lề, điện thoại thì bấm số để mở.
- [chữ](https://...) để chèn link ra ngoài.

Mọi chữ khác đều được escape, nên không ai chèn được HTML hay script vào trang.
"""
import functools
import html
import http.client
import ipaddress
import re
import socket
import unicodedata
from urllib.parse import urljoin, urlsplit

from markupsafe import Markup, escape

from spotify import tls_context

STAGES = {
    "seed": "Mới gieo",
    "growing": "Đang lớn",
    "evergreen": "Đã chín",
}
STAGE_HINTS = {
    "seed": "Ý mới nảy ra, còn thô, có thể sai.",
    "growing": "Đã viết kha khá, vẫn đang sửa.",
    "evergreen": "Mình đã nghĩ kỹ và ít khi sửa nữa.",
}
SLUG_MAX = 80
PREVIEW_MAX = 220

INLINE = re.compile(
    r"\[\[(?P<wiki>[^\[\]|\n]{1,120})(?:\|(?P<label>[^\[\]\n]{1,120}))?\]\]"
    r"|\(\((?P<side>[^()\n]{1,600})\)\)"
    r"|\[(?P<text>[^\[\]\n]{1,200})\]\((?P<url>https?://[^\s()<>]{1,500})\)"
)


# Trang một ghi chú dò liên kết [[...]] trong mọi ghi chú, nên cùng một tên được đổi đi đổi lại nhiều lần. Nhớ kết quả.
@functools.lru_cache(maxsize=4096)
def slugify(text):
    """ "Lãi kép và thời gian" thành "lai-kep-va-thoi-gian"."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:SLUG_MAX].strip("-")


def wiki_targets(body):
    """Tên các ghi chú mà bài này trỏ tới, dạng slug."""
    return {slugify(match.group("wiki")) for match in INLINE.finditer(body) if match.group("wiki")}


def plain_text(body):
    """Bỏ hết cú pháp, để làm đoạn xem trước, feed và bản cho curl."""
    def keep(match):
        if match.group("wiki"):
            return match.group("label") or match.group("wiki")
        if match.group("side"):
            return ""
        return match.group("text")

    # Bỏ chú thích cùng dấu cách đứng trước nó, để không còn "chữ ." thừa dấu cách.
    text = INLINE.sub(keep, re.sub(r"[ \t]*\(\([^()\n]{1,600}\)\)", "", body))
    text = re.sub(r"^(## |- )", "", text, flags=re.MULTILINE)
    return " ".join(text.split())


def preview(body):
    text = plain_text(body)
    return text if len(text) <= PREVIEW_MAX else text[: PREVIEW_MAX - 1].rstrip() + "…"


class Renderer:
    """Dựng HTML cho một ghi chú. notes là {slug: {"title", "preview", "url"}} của các ghi chú đang có."""

    def __init__(self, slug, notes):
        self.slug = slug
        self.notes = notes
        self.count = 0
        self.headings = []  # (mã neo, chữ) của từng tiêu đề nhỏ, để làm mục lục.

    def anchor(self, text):
        base = f"muc-{slugify(text) or len(self.headings) + 1}"
        used = {key for key, _ in self.headings}
        key, number = base, 2
        while key in used:
            key, number = f"{base}-{number}", number + 1
        return key

    def inline(self, text, allow_side=True):
        out = []
        position = 0
        for match in INLINE.finditer(text):
            out.append(escape(text[position:match.start()]))
            position = match.end()
            if match.group("wiki"):
                out.append(self.wiki(match.group("wiki"), match.group("label")))
            elif match.group("side"):
                out.append(self.sidenote(match.group("side")) if allow_side else escape(match.group(0)))
            else:
                out.append(Markup('<a href="{}" rel="noopener nofollow">{}</a>').format(
                    match.group("url"), match.group("text")))
        out.append(escape(text[position:]))
        return Markup("").join(out)

    def wiki(self, target, label):
        key = slugify(target)
        shown = (label or target).strip()
        note = self.notes.get(key)
        if not note:
            return Markup('<span class="wiki-missing" title="Mình chưa viết ghi chú này">{}</span>').format(shown)
        return Markup(
            '<a class="wiki-link" href="{}" data-note="{}" data-preview-title="{}" data-preview="{}">{}</a>'
        ).format(note["url"], key, note["title"], note["preview"], shown)

    def sidenote(self, text):
        self.count += 1
        number = self.count
        box = f"sn-{self.slug}-{number}"
        # Ô đánh dấu ẩn giúp điện thoại bấm số để mở chú thích mà không cần JavaScript.
        return Markup(
            '<label class="sidenote-ref" for="{box}"><span class="sr-only">Chú thích </span>{n}</label>'
            '<input class="sidenote-toggle" type="checkbox" id="{box}">'
            '<span class="sidenote" role="note"><span class="sidenote-num">{n}</span> {body}</span>'
        ).format(box=box, n=number, body=self.inline(text, allow_side=False))

    def render(self, body):
        blocks = re.split(r"\n\s*\n", body.strip())
        out = []
        for block in blocks:
            lines = block.split("\n")
            if all(line.startswith("- ") for line in lines):
                items = Markup("").join(Markup("<li>{}</li>").format(self.inline(line[2:])) for line in lines)
                out.append(Markup("<ul>{}</ul>").format(items))
            elif len(lines) == 1 and block.startswith("## "):
                # Mỗi tiêu đề có mã neo và link "#" để gửi người khác đúng đoạn đó.
                title = block[3:]
                key = self.anchor(plain_text(title))
                self.headings.append((key, plain_text(title)))
                out.append(Markup('<h2 id="{0}">{1} <a class="anchor" href="#{0}" aria-label="Link tới mục này">#</a></h2>')
                           .format(f"{self.slug}-{key}", self.inline(title, allow_side=False)))
            else:
                text = Markup("<br>").join(self.inline(line) for line in lines)
                out.append(Markup("<p>{}</p>").format(text))
        return Markup("\n").join(out)


def render(slug, body, notes):
    return Renderer(slug, notes).render(body)


READING_WORDS_PER_MINUTE = 200


def outline(slug, body, notes):
    """HTML, mục lục [(mã neo, chữ)] và số phút đọc ước tính (khoảng 200 chữ mỗi phút)."""
    renderer = Renderer(slug, notes)
    html = renderer.render(body)
    toc = [(f"{slug}-{key}", text) for key, text in renderer.headings]
    words = len(plain_text(body).split())
    return html, toc, max(1, round(words / READING_WORDS_PER_MINUTE))


# --- Webmention: trang khác báo là đã nhắc tới bài của bạn ---

FETCH_TIMEOUT = 6
FETCH_MAX_BYTES = 512 * 1024
FETCH_REDIRECTS = 3
USER_AGENT = "hoangphucle.com webmention (+https://hoangphucle.com/)"


class FetchError(Exception):
    """Lý do bằng tiếng Việt, hiện thẳng cho bạn trong /admin."""


def public_web_url(value):
    """Chỉ nhận link http, https bình thường, không kèm tên đăng nhập, cổng lạ."""
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        return None
    if port not in (None, 80, 443) or len(value) > 500:
        return None
    return value


def public_address(host, port):
    """Tra địa chỉ IP. Địa chỉ trong nhà (router, app RSS, chính Mac Mini) thì từ chối."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as error:
        raise FetchError("Không tìm thấy tên miền này.") from error
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        for address in (ip, *embedded_ipv4(ip)):
            if not address.is_global or address.is_multicast:
                raise FetchError("Link trỏ vào mạng nội bộ, không được phép.")
    return infos[0][4][0]


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def embedded_ipv4(ip):
    """Địa chỉ IPv4 giấu trong một địa chỉ IPv6 (::ffff:..., 6to4, Teredo, NAT64). Mạng có NAT64 hay 6to4 sẽ
    chuyển những địa chỉ này tới đúng IPv4 đó, nên phải kiểm tra cả nó, ví dụ 64:ff9b::7f00:1 là 127.0.0.1."""
    if ip.version != 6:
        return []
    found = [ip.ipv4_mapped, ip.sixtofour, ip.teredo[1] if ip.teredo else None]
    if ip in NAT64:
        found.append(ipaddress.IPv4Address(ip.packed[-4:]))
    return [address for address in found if address is not None]


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Nối tới đúng IP đã kiểm tra, để tên miền không đổi IP giữa chừng được."""

    def __init__(self, host, ip, **kwargs):
        super().__init__(host, **kwargs)
        self.pinned_ip = ip

    def connect(self):
        sock = socket.create_connection((self.pinned_ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, ip, **kwargs):
        super().__init__(host, **kwargs)
        self.pinned_ip = ip

    def connect(self):
        self.sock = socket.create_connection((self.pinned_ip, self.port), self.timeout)


def fetch(url):
    """Tải trang nguồn của webmention. Trả về chữ HTML, tối đa FETCH_MAX_BYTES."""
    for _ in range(FETCH_REDIRECTS + 1):
        if not public_web_url(url):
            raise FetchError("Link nguồn không hợp lệ.")
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        ip = public_address(parts.hostname, port)
        if parts.scheme == "https":
            connection = PinnedHTTPSConnection(
                parts.hostname, ip, port=port, timeout=FETCH_TIMEOUT, context=tls_context())
        else:
            connection = PinnedHTTPConnection(parts.hostname, ip, port=port, timeout=FETCH_TIMEOUT)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        try:
            connection.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                # urljoin hiểu cả link tương đối ("trang-2", "../a"). Ghép chuỗi thẳng thì "trang-2" thành
                # https://ten-mien.comtrang-2, một tên miền khác hẳn. Link mới vẫn qua đủ các bước kiểm tra ở trên.
                url = urljoin(url, response.getheader("Location", "").strip())
                continue
            if response.status != 200:
                raise FetchError(f"Trang nguồn trả về mã {response.status}.")
            body = response.read(FETCH_MAX_BYTES + 1)
        except (OSError, http.client.HTTPException) as error:
            raise FetchError("Không tải được trang nguồn.") from error
        finally:
            connection.close()
        return body[:FETCH_MAX_BYTES].decode("utf-8", errors="replace")
    raise FetchError("Trang nguồn chuyển hướng quá nhiều lần.")


HREF = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.IGNORECASE)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def links_to(page, target):
    """Trang nguồn có thật sự chứa link tới bài của bạn không."""
    wanted = target.rstrip("/")
    for match in HREF.finditer(page):
        href = html.unescape(next(group for group in match.groups() if group is not None)).strip()
        if href.split("#", 1)[0].rstrip("/") == wanted:
            return True
    return False


def page_title(page, fallback):
    match = TITLE.search(page)
    title = " ".join(html.unescape(match.group(1)).split()) if match else ""
    return (title or fallback)[:200]
