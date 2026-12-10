"""Phần thêm cho bài phân tích: tự gắn link mã cổ phiếu, và bảng thuật ngữ chung /thuat-ngu.

1. Mã cổ phiếu. Chữ in hoa ba ký tự đứng riêng (VCB, FPT, HPG) có trong danh sách niêm yết thì lần nhắc đầu tiên
   trong bài thành link tới /thi-truong/<mã>. Chỉ gắn trong đoạn văn, gạch đầu dòng, trích dẫn và ô thân bảng;
   không gắn trong link có sẵn, mã `code`, tiêu đề, chú thích hình hay ô tiêu đề bảng. Danh sách mã lấy từ bộ nhớ
   của co_phieu (co_phieu.listing_soft), không bao giờ bắt trang chờ mạng; chưa có thì không gắn link nào.
   STOPLIST là chữ viết tắt hay gặp trong bài vĩ mô mà trùng mã thật (VND, USD, CPI, CEO, SBV, VIX...):
   không bao giờ tự thành link. Muốn dẫn tới mã đó thì viết link tay: [VND](/thi-truong/VND).

2. Thuật ngữ. Bảng có ô tiêu đề đầu tiên là "Khái niệm" (hay "Concept" ở bài tiếng Anh) là bảng khái niệm, ba cột
   khái niệm | ý chính | ví dụ. Ô "Swap points (forward points)" cho tên chính "Swap points" và tên khác
   "forward points" (nhiều tên khác thì ngăn bằng dấu phẩy hay chấm phẩy). Trang /thuat-ngu gom bảng khái niệm của
   mọi bài công khai, mỗi ngôn ngữ một danh sách. Trong thân bài, lần nhắc đầu tiên của mỗi thuật ngữ trong đoạn văn
   hay gạch đầu dòng thành link /thuat-ngu#<neo>, có title là ý chính và gạch chân chấm. Bài định nghĩa thuật ngữ
   trong bảng khái niệm của chính nó thì không gắn thuật ngữ đó: bài đã tự giải thích, gắn thì chỉ dẫn ra rồi dẫn về.
   Tên viết hoa hết (OMO, CIP) khớp đúng chữ hoa; tên khác không phân biệt hoa thường. Tên dưới 3 ký tự bị bỏ qua.

Mọi hàm ở đây chỉ đọc và sửa dãy token của markdown-it, không đọc file, nên kết quả chỉ phụ thuộc đầu vào.
"""
import re
import unicodedata

from markdown_it.token import Token

import garden

# Trùng mã niêm yết thật (đã dò danh sách VNDirect ngày 16/11/2026) và hay mang nghĩa khác trong bài vĩ mô.
STOPLIST = frozenset("""
    VND USD SGD PHP CPI PPI HPI CEO SBV API CAR NAV OIL PIT PPP BOT ABS MBS CDO AMC SPV DCF SMA SSC MAS MPC NDX TTF
    TPP VIX VNI HCM SGN HAN CNN DNA ICT EMS TOP VIP TIN PRO PET GIC CIP TIP SIP IPA
    GDP FDI FII OMO ETF IPO EPS ROE ROA ROS NIM CFO FED IMF DXY PMI WTO ECB BOJ BOE WTI LNG LPG VAT NPL LDR YTD YOY
    QOQ ATH ESG EBIT NHNN FOMC HOSE UPCOM MSCI FTSE OPEC
""".split())
TICKER = re.compile(r"(?<![\w./&@#$+-])[A-Z][A-Z0-9]{2}(?![\w&@#$/+-]|\.\w)")
TICKER_LINK = re.compile(r"/thi-truong/([A-Z][A-Z0-9]{2})")
CONCEPT_HEADERS = {"khái niệm", "concept"}
TERM_MIN = 3
TITLE_MAX = 160
ALPHABET = "aăâbcdđeêfghijklmnoôơpqrstuưvwxyz"
# Thứ tự thanh điệu khi hai chữ chỉ khác dấu: không dấu, huyền, hỏi, ngã, sắc, nặng.
TONES = {"\u0300": 1, "\u0309": 2, "\u0303": 3, "\u0301": 4, "\u0323": 5}


_listing = (None, {})  # (danh sách gốc của co_phieu, {mã: tên}) lần đọc gần nhất; thay cả cặp một lần


def ma_niem_yet():
    """{mã: tên công ty} đang có trong bộ nhớ, không chờ mạng. Chưa có (hay MARKET_ENABLED=0) thì {}.
    Danh sách gốc chưa đổi thì trả lại đúng dict cũ: phan_tich so dict này theo danh tính để biết khi nào phải
    dựng lại bài, nên không được tạo dict mới mỗi lần gọi. Kiểm thử thay hàm này bằng mock để có danh sách cố định."""
    global _listing
    import co_phieu  # Nhập muộn: kiểm tra một bài bằng dòng lệnh không cần tới phần thị trường.

    listing = co_phieu.listing_soft()
    if not listing:
        return {}
    source, names = _listing
    if listing is not source:
        names = {code: (row or {}).get("name", "") for code, row in listing.items()}
        _listing = (listing, names)
    return names


def _nfc(text):
    return unicodedata.normalize("NFC", text)


def _plain(token):
    return _nfc("".join(child.content for child in token.children or () if child.type in ("text", "code_inline")))


# --- Thay chữ trong dãy token ---


def _link(text, attrs):
    opening = Token("link_open", "a", 1, attrs=attrs)
    return [opening, Token("text", "", 0, content=text), Token("link_close", "a", -1)]


def _rewrite(token, find):
    """Thay trong các token chữ nằm ngoài link: find(chữ, vị trí) trả (đầu, cuối, thuộc tính link) hay None."""
    children, depth, changed = [], 0, False
    for child in token.children or ():
        if child.type == "link_open":
            depth += 1
        elif child.type == "link_close":
            depth = max(0, depth - 1)
        if child.type != "text" or depth:
            children.append(child)
            continue
        text, position = _nfc(child.content), 0
        while True:
            found = find(text, position)
            if not found:
                break
            start, end, attrs = found
            if start > position:
                children.append(Token("text", "", 0, content=text[position:start]))
            children.extend(_link(text[start:end], attrs))
            position, changed = end, True
        if position == 0:
            children.append(child)
        elif position < len(text):
            children.append(Token("text", "", 0, content=text[position:]))
    if changed:
        token.children = children


def _inline_tokens(tokens, kinds):
    """Các token inline theo thứ tự trong bài, chỉ trong khối thuộc kinds ("doan": đoạn văn, gạch đầu dòng, trích dẫn;
    "o": ô thân bảng). Tiêu đề và ô tiêu đề bảng không bao giờ có."""
    for index in range(1, len(tokens)):
        token = tokens[index]
        if token.type != "inline":
            continue
        opener = tokens[index - 1].type
        if (opener == "paragraph_open" and "doan" in kinds) or (opener == "td_open" and "o" in kinds):
            yield token


def link_tickers(tokens, tickers):
    """Gắn link /thi-truong/<mã> cho lần nhắc đầu tiên của mỗi mã niêm yết. tickers: {mã: tên công ty}."""
    if not tickers:
        return
    done = set()
    for token in tokens:  # Mã đã có link tay ở bất cứ đâu trong bài thì không gắn thêm.
        for child in token.children or ():
            if child.type == "link_open":
                match = TICKER_LINK.fullmatch(str(child.attrGet("href") or ""))
                if match:
                    done.add(match.group(1))

    def find(text, position):
        for match in TICKER.finditer(text, position):
            code = match.group(0)
            if code in tickers and code not in STOPLIST and code not in done:
                done.add(code)
                attrs = {"href": f"/thi-truong/{code}", "class": "pt-ma"}
                if tickers[code]:
                    attrs["title"] = tickers[code]
                return match.start(), match.end(), attrs
        return None

    for token in _inline_tokens(tokens, ("doan", "o")):
        _rewrite(token, find)


# --- Bảng khái niệm ---


def split_term(text):
    """"Swap points (forward points)" thành ("Swap points", ["forward points"])."""
    text = " ".join(_nfc(text).split())
    match = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", text)
    if not match:
        return text, []
    aliases = [part.strip() for part in re.split(r"[,;]", match.group(2)) if part.strip()]
    return match.group(1).strip(), aliases


def concepts(tokens):
    """Các dòng của mọi bảng khái niệm trong bài: [{term, aliases, definition, example, section}].
    section là mã neo của tiêu đề ## hay ### gần nhất phía trên bảng (đã gắn id trước khi gọi hàm này)."""
    found, section, index = [], "", 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open" and token.attrGet("id"):
            section = str(token.attrGet("id"))
        if token.type != "table_open":
            index += 1
            continue
        cells, rows, header, end = [], [], None, index
        while end < len(tokens) and tokens[end].type != "table_close":
            item = tokens[end]
            if item.type == "tr_open":
                cells = []
            elif item.type == "inline" and tokens[end - 1].type in ("th_open", "td_open"):
                cells.append(" ".join(_plain(item).split()))
            elif item.type == "tr_close":
                if header is None:
                    header = cells
                else:
                    rows.append(cells)
            end += 1
        if header and header[0].strip().rstrip(":").casefold() in CONCEPT_HEADERS:
            for row in rows:
                if not row or not row[0]:
                    continue
                term, aliases = split_term(row[0])
                found.append({"term": term, "aliases": aliases, "definition": row[1] if len(row) > 1 else "",
                              "example": row[2] if len(row) > 2 else "", "section": section})
        index = end + 1
    return found


# --- Thứ tự chữ cái tiếng Việt ---


def _letter(char):
    """Chữ cái gốc của một ký tự sau khi bỏ thanh điệu: "ấ" thành "â", "Đ" thành "đ"."""
    bare = "".join(mark for mark in unicodedata.normalize("NFD", char.casefold()) if mark not in TONES)
    return unicodedata.normalize("NFC", bare)


def sort_key(text):
    """Khoá sắp xếp theo bảng chữ cái tiếng Việt (a ă â b c d đ e ê ...), thanh điệu chỉ phân xử sau cùng."""
    primary, tones = [], []
    for char in _nfc(text):
        letter = _letter(char)
        if letter in ALPHABET and len(letter) == 1:
            primary.append((2, ALPHABET.index(letter)))
        elif letter.isdigit():
            primary.append((1, ord(letter)))
        elif letter.isspace() or letter in "-/":
            primary.append((0, 0))
        elif letter.isalpha():
            primary.append((3, ord(letter[0])))
        else:
            continue
        tones.append(max((TONES.get(mark, 0) for mark in unicodedata.normalize("NFD", char)), default=0))
    return tuple(primary), tuple(tones), text


def initial(text):
    """Chữ đầu để chia nhóm trên trang thuật ngữ: "Đáo hạn" vào nhóm Đ, "Ấn định" vào nhóm Â, số vào nhóm #."""
    for char in _nfc(text):
        letter = _letter(char)
        if letter in ALPHABET and len(letter) == 1:
            return letter.upper()
        if char.isalnum():
            return "#"
    return "#"


# --- Bảng thuật ngữ chung ---


def _key(name):
    return " ".join(_nfc(name).split()).casefold()


def _short(text):
    text = " ".join(text.split())
    if len(text) <= TITLE_MAX:
        return text
    cut = text[:TITLE_MAX].rsplit(" ", 1)[0].rstrip(",;:.")
    return cut + "…"


def build(posts):
    """{"vi": [mục], "en": [mục]} từ các bài công khai (mới nhất trước). Mỗi mục: term, aliases, definition, short,
    anchor, letter, sources [{slug, title, date, example, section}]. Cùng thuật ngữ ở nhiều bài thì gộp làm một,
    ý chính lấy từ bài mới nhất."""
    result = {}
    for lang in ("vi", "en"):
        merged = {}
        for post in posts:
            if post.get("lang", "vi") != lang:
                continue
            for concept in post.get("concepts") or ():
                key = _key(concept["term"])
                if not key:
                    continue
                entry = merged.get(key)
                if entry is None:
                    entry = merged[key] = {"term": concept["term"], "aliases": [], "definition": concept["definition"],
                                           "sources": []}
                for alias in concept["aliases"]:
                    if _key(alias) not in {_key(name) for name in entry["aliases"]} and _key(alias) != key:
                        entry["aliases"].append(alias)
                if not any(source["slug"] == post["slug"] for source in entry["sources"]):
                    entry["sources"].append({"slug": post["slug"], "title": post["title"], "date": post["date"],
                                             "example": concept["example"], "section": concept["section"]})
        entries = sorted(merged.values(), key=lambda entry: sort_key(entry["term"]))
        used = set()
        for entry in entries:
            base = garden.slugify(entry["term"]) or "thuat-ngu"
            base = f"en-{base}" if lang == "en" else base
            anchor, number = base, 2
            while anchor in used:
                anchor, number = f"{base}-{number}", number + 1
            used.add(anchor)
            entry.update(anchor=anchor, letter=initial(entry["term"]), short=_short(entry["definition"]))
        result[lang] = entries
    return result


def _acronym(name):
    return any(char.isupper() for char in name) and not any(char.islower() for char in name)


class Matcher:
    """Tìm thuật ngữ trong chữ của bài. Tạo một lần cho mỗi phiên bản bảng thuật ngữ (một ngôn ngữ)."""

    def __init__(self, entries):
        self.exact, self.folded = {}, {}
        names = []
        for entry in entries:
            for name in [entry["term"], *entry["aliases"]]:
                name = " ".join(_nfc(name).split())
                if sum(char.isalnum() for char in name) < TERM_MIN:
                    continue
                exact = _acronym(name)
                table, key = (self.exact, name) if exact else (self.folded, name.casefold())
                if key in table:
                    continue
                table[key] = entry
                names.append((name, exact))
        # Tên dài trước, để "lãi suất thực" thắng "lãi suất" khi cả hai cùng bắt đầu ở một chỗ.
        names.sort(key=lambda item: -len(item[0]))
        pieces = []
        for name, exact in names:
            pattern = r"\s+".join(re.escape(word) for word in name.split())
            pieces.append(pattern if exact else f"(?i:{pattern})")
        self.regex = re.compile(r"(?<!\w)(?:" + "|".join(pieces) + r")(?!\w)") if pieces else None

    def entry(self, text):
        text = " ".join(text.split())
        return self.exact.get(text) or self.folded.get(text.casefold())

    def mark(self, tokens, own=()):
        """Gắn link /thuat-ngu#<neo> cho lần nhắc đầu tiên của mỗi thuật ngữ trong đoạn văn và gạch đầu dòng.
        own: khoá (chữ thường) các tên mà chính bài này định nghĩa trong bảng khái niệm, không gắn."""
        if self.regex is None:
            return
        done = set()

        def find(text, position):
            for match in self.regex.finditer(text, position):
                entry = self.entry(match.group(0))
                if entry is None or entry["anchor"] in done:
                    continue
                if any(_key(name) in own for name in [entry["term"], *entry["aliases"]]):
                    continue
                done.add(entry["anchor"])
                return match.start(), match.end(), {"href": f"/thuat-ngu#{entry['anchor']}", "class": "pt-thuat-ngu",
                                                    "title": entry["short"]}
            return None

        for token in _inline_tokens(tokens, ("doan",)):
            _rewrite(token, find)


def own_terms(found):
    """Khoá các tên (chính và khác) trong bảng khái niệm của một bài, cho Matcher.mark(own=...)."""
    return frozenset(_key(name) for concept in found for name in [concept["term"], *concept["aliases"]])
