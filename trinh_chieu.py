"""Trình chiếu một bài phân tích (/phan-tich/<slug>/trinh-chieu): chia bài đã dựng thành các trang chiếu 16:9.

Không đọc lại Markdown: lấy đúng HTML của trang bài (đã có link mã cổ phiếu, thuật ngữ, biểu đồ SVG), cắt thành các khối
cấp ngoài cùng rồi xếp vào trang chiếu theo luật sau:
- Trang 1: loại bài, tiêu đề, tóm tắt, ngày đăng, "Số liệu tính đến".
- Chữ trước mục ## đầu tiên thành trang "Mở đầu". Mỗi mục ## bắt đầu trang mới, mục ### trong đó cũng vậy.
- Chữ trong một mục được chia thành ít trang nhất có thể, mỗi trang tối đa MAX_BLOCKS khối và BUDGET dòng (ước theo
  số ký tự), các trang cân nhau. Đoạn quá dài cho cả một trang thì trang chỉ hiện mấy câu đầu, nguyên đoạn nằm trong
  ghi chú của người trình bày (phím N).
- Bảng, biểu đồ, ảnh, khối code dài: mỗi thứ một trang riêng. Đoạn ngắn dẫn vào bảng hay biểu đồ (kết thúc bằng dấu
  hai chấm, hay là đoạn chữ duy nhất ngay trước nó) và đoạn ngắn đứng riêng ngay sau nó đi cùng trang, khỏi thành
  trang lẻ một dòng. Bảng dài hơn TABLE_ROWS_SPLIT dòng chia thành nhiều trang (mỗi trang tối đa TABLE_ROWS_MAX dòng),
  trang nào cũng có dòng tiêu đề cột. Biểu đồ: bảng số liệu và phần mô tả cho trình đọc màn hình chuyển vào ghi chú.
- Ảnh và biểu đồ giữ số "Hình 2." như trên trang bài.
- Dòng --- trong bài là chỗ ngắt trang.
- Trang cuối: mục "Kết luận" hay "Ý chính" của bài (nếu có và vừa nửa trang), không thì tóm tắt của bài; bên cạnh là
  địa chỉ bài và mã QR (ma_qr.py).
Ước lượng ở máy chủ chỉ là bước đầu: static/trinh-chieu.js đo lại trong trình duyệt và thu nhỏ chữ trang nào còn tràn.
"""
import math
import re
from html.parser import HTMLParser

from markupsafe import Markup

import ma_qr

# Ước lượng chỗ trên một trang 16:9, chữ cỡ 2,3% bề ngang trang (frontend/styles/pages/trinh-chieu.css). Đo trong
# Chrome: khoảng 80 ký tự một dòng và 11 đến 12 dòng cho phần thân; số dưới đây chừa hao khoảng 10%.
LINE_CHARS = 76  # Ký tự mỗi dòng chữ chạy hết bề ngang.
LIST_CHARS = 70  # Dòng trong danh sách hẹp hơn một chút vì thụt đầu dòng.
QUOTE_CHARS = 68
BUDGET = 10.5  # Số dòng chữ tối đa của phần thân một trang.
GAP = 0.55  # Khoảng cách giữa hai khối, tính bằng dòng.
LIST_GAP = 0.3
MAX_BLOCKS = 4  # Mỗi trang tối đa bấy nhiêu khối (đoạn, danh sách, trích dẫn).
ROOMY_LINES = 4  # Trang chữ ít hơn bấy nhiêu dòng thì in chữ to hơn một bậc.
SHORT_LINES = 6  # Đoạn quá dài thì trang giữ khoảng bấy nhiêu dòng đầu.
LEAD_LINES = 2  # Đoạn dẫn ngắn (kết thúc bằng dấu hai chấm) đi cùng bảng hay biểu đồ ngay sau nó;
# một đoạn ngắn đứng riêng ngay sau bảng hay biểu đồ (kiểu "Nhìn chung, ...") cũng vậy, thay vì chiếm nguyên một trang.
CODE_LINES = 8  # Khối code dài hơn thì thành trang riêng.
TABLE_ROWS_MAX = 12  # Bảng dài hơn TABLE_ROWS_SPLIT dòng thì chia, mỗi trang tối đa TABLE_ROWS_MAX dòng.
TABLE_ROWS_SPLIT = 14
# Trang cuối: ý chính nằm ở cột trái, hẹp khoảng một nửa trang.
FINAL_CHARS = 40
FINAL_BUDGET = 9.5

# Mục "ý chính" của bài: tên mục bắt đầu bằng một trong các cụm sau (bỏ qua số thứ tự như "5." ở đầu).
TAKEAWAY = re.compile(
    r"(?:\d+[.)]?\s*)?(kết luận|ý chính|điểm chính|những điểm chính|điều cần nhớ|những điều cần nhớ|tóm lại|"
    r"key takeaways?|takeaways?|conclusions?|bottom line|in short)\b", re.IGNORECASE)
# "Tóm tắt" hay "Summary" chỉ tính là ý chính khi là mục cuối bài (có bài để mục tóm tắt ở đầu).
TAKEAWAY_LAST = re.compile(r"(?:\d+[.)]?\s*)?(tóm tắt|summary)\b", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")

UI = {
    "vi": {
        "deck": "Trình chiếu", "back": "Về bài viết", "intro": "Mở đầu", "cont": "tiếp", "takeaways": "Ý chính",
        "read_full": "Đọc toàn bài", "scan": "Quét mã bằng điện thoại để mở bài", "by": "Hoàng Phúc",
        "notes": "Ghi chú", "notes_title": "Ghi chú cho người trình bày", "no_notes": "Trang này không có ghi chú.",
        "prev": "Trang trước", "next": "Trang sau", "overview": "Xem tất cả trang", "fullscreen": "Toàn màn hình",
        "theme": "Đổi nền sáng hay tối", "help": "Phím tắt", "close": "Đóng", "slide": "Trang",
        "presenter": "Cửa sổ người trình bày", "next_up": "Trang kế", "elapsed": "Đã nói",
        "controls": "Điều khiển trình chiếu", "progress": "Tiến độ",
        "nojs": "Trang đang hiện dạng cuộn dọc. Bật JavaScript để chiếu từng trang, dùng phím mũi tên để chuyển trang.",
        "keys": [
            (["→", "↓", "Space", "PageDown"], "Trang sau"), (["←", "↑", "PageUp"], "Trang trước"),
            (["Home", "End"], "Trang đầu, trang cuối"), (["số", "Enter"], "Tới trang số đó, ví dụ 7 rồi Enter"),
            (["F"], "Toàn màn hình"), (["O"], "Xem tất cả trang"), (["N"], "Ghi chú người trình bày"),
            (["P"], "Cửa sổ người trình bày"), (["T"], "Đổi nền sáng hay tối"), (["?"], "Bảng phím tắt này"),
            (["Esc"], "Đóng bảng đang mở"),
        ],
        "touch": "Trên điện thoại: vuốt ngang để chuyển trang, chạm nửa trái hay nửa phải màn hình.",
    },
    "en": {
        "deck": "Slides", "back": "Back to the article", "intro": "Introduction", "cont": "cont.",
        "takeaways": "Key takeaways", "read_full": "Read the full article", "scan": "Scan with your phone to open it",
        "by": "Hoàng Phúc", "notes": "Notes", "notes_title": "Speaker notes",
        "no_notes": "No notes for this slide.", "prev": "Previous slide", "next": "Next slide",
        "overview": "All slides", "fullscreen": "Full screen", "theme": "Switch light or dark", "help": "Shortcuts",
        "close": "Close", "slide": "Slide", "presenter": "Presenter window", "next_up": "Next",
        "elapsed": "Elapsed", "controls": "Slide controls", "progress": "Progress",
        "nojs": "Slides are shown one after another. Turn on JavaScript to present one slide at a time.",
        "keys": [
            (["→", "↓", "Space", "PageDown"], "Next slide"), (["←", "↑", "PageUp"], "Previous slide"),
            (["Home", "End"], "First, last slide"), (["number", "Enter"], "Go to that slide, for example 7 then Enter"),
            (["F"], "Full screen"), (["O"], "All slides"), (["N"], "Speaker notes"), (["P"], "Presenter window"),
            (["T"], "Switch light or dark"), (["?"], "This list"), (["Esc"], "Close a panel"),
        ],
        "touch": "On a phone: swipe sideways, or tap the left or right half of the screen.",
    },
}

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
TEXT_TAGS = {"p", "ul", "ol", "blockquote", "h4", "h5", "h6", "dl"}


# --- Cắt HTML thành khối ---


class _Splitter(HTMLParser):
    """Tìm các phần tử cấp ngoài cùng trong HTML của bài, kèm chữ trơn và các mục cấp một của danh sách."""

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.lines = [0]
        for line in source.split("\n")[:-1]:
            self.lines.append(self.lines[-1] + len(line) + 1)
        self.depth = 0
        self.blocks = []
        self.current = None
        self.skip = 0  # Đang ở trong link "#" cạnh tiêu đề: chữ đó không tính.

    def _offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def _open(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        self.current = {"tag": tag, "attrs": dict(attrs), "classes": classes, "start": self._offset(), "text": [],
                        "items": []}

    def _close(self, end):
        block = self.current
        block["html"] = self.source[block["start"]:end]
        block["text"] = " ".join("".join(block["text"]).split())
        block["items"] = [" ".join(item.split()) for item in block["items"]]
        self.blocks.append(block)
        self.current = None

    def handle_starttag(self, tag, attrs):
        if self.depth == 0:
            self._open(tag, attrs)
            if tag in VOID:
                self._close(self._offset() + len(self.get_starttag_text()))
                return
        elif self.current is not None:
            if tag == "li" and self.depth == 1:
                self.current["items"].append("")
            if tag == "a" and "anchor" in (dict(attrs).get("class") or "").split():
                self.skip += 1
        if tag not in VOID:
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        if self.depth == 0:
            self._open(tag, attrs)
            self._close(self._offset() + len(self.get_starttag_text()))

    def handle_endtag(self, tag):
        if tag in VOID or self.depth == 0:
            return
        self.depth -= 1
        if tag == "a" and self.skip:
            self.skip -= 1
        if self.depth == 0 and self.current is not None:
            self._close(self.source.index(">", self._offset()) + 1)

    def handle_data(self, data):
        if self.current is None or self.skip:
            return
        self.current["text"].append(data)
        if self.current["items"] and self.depth >= 2:
            self.current["items"][-1] += data


def split_blocks(html):
    """Các khối cấp ngoài cùng của HTML bài: [{"kind", "tag", "html", "text", "items", ...}]."""
    parser = _Splitter(str(html))
    parser.feed(str(html))
    parser.close()
    number = 0
    for block in parser.blocks:
        block["kind"] = _kind(block)
        block["html"] = _for_slides(block["html"])
        if block["kind"] in ("hinh", "bieu-do"):
            # Số hình giống trang bài ("Hình 2."). Trang bài đếm bằng bộ đếm CSS, nhưng mỗi trang chiếu là một
            # container (cỡ chữ theo bề ngang trang) nên bộ đếm không đi xuyên các trang: ghi sẵn số vào HTML.
            number += 1
            block["html"] = block["html"].replace("<figcaption", f'<figcaption data-hinh="{number}"', 1)
    return parser.blocks


def _kind(block):
    tag, classes = block["tag"], block["classes"]
    if tag in ("h2", "h3"):
        return tag
    if tag == "hr":
        return "ngat"
    if tag == "div" and "bang-cuon" in classes:
        return "bang"
    if tag == "figure" and "pt-bieu-do" in classes:
        return "bieu-do"
    if tag == "figure":
        return "hinh"
    if tag == "pre" or (tag == "div" and "pt-bd-loi" in classes):
        return "ma"
    return "chu"


def _for_slides(html):
    # Ảnh trên trang chiếu tải ngay (trang ẩn vẫn phải có ảnh khi in ra PDF), và không bọc link: bấm vào ảnh là
    # chuyển trang, không mở file ảnh.
    html = html.replace(' loading="lazy"', "")
    return re.sub(r'<a class="pt-hinh-mo" href="[^"]*" title="[^"]*">(<img [^>]*>)</a>', r"\1", html)


# --- Ước lượng chỗ ---


def _lines(text, width):
    return max(1, math.ceil(len(text) / width)) if text else 1


def cost(block, width=LINE_CHARS):
    """Số dòng một khối chữ chiếm trên trang, ước theo số ký tự."""
    tag = block["tag"]
    if tag in ("ul", "ol") and block["items"]:
        narrow = width - (LINE_CHARS - LIST_CHARS)
        return sum(_lines(item, narrow) for item in block["items"]) + LIST_GAP * (len(block["items"]) - 1)
    if tag == "blockquote":
        return _lines(block["text"], width - (LINE_CHARS - QUOTE_CHARS)) + 0.6
    if tag in ("h4", "h5", "h6"):
        return 1.3
    if block["kind"] == "ma":
        return block["html"].count("\n") * 0.85 + 0.8
    return _lines(block["text"], width)


def _group_cost(costs, gap=GAP):
    return sum(costs) + gap * (len(costs) - 1)


def partition(costs, budget=BUDGET, most=MAX_BLOCKS, gap=GAP):
    """Chia dãy khối liên tiếp thành ít nhóm nhất (mỗi nhóm vừa budget dòng, tối đa most khối), các nhóm cân nhau.
    Khối nào một mình đã quá budget thì đứng riêng một nhóm. Trả [(đầu, cuối)]."""
    count = len(costs)
    best = [(0, 0.0, None)] + [None] * count  # (số nhóm, nhóm nặng nhất, điểm bắt đầu nhóm cuối)
    for end in range(1, count + 1):
        for start in range(end - 1, -1, -1):
            size = end - start
            weight = _group_cost(costs[start:end], gap)
            if size > 1 and (size > most or weight > budget):
                break
            if best[start] is None:
                continue
            groups, heaviest, _ = best[start]
            option = (groups + 1, max(heaviest, weight), start)
            if best[end] is None or option[:2] < best[end][:2]:
                best[end] = option
    spans, end = [], count
    while end > 0:
        start = best[end][2]
        spans.append((start, end))
        end = start
    return spans[::-1]


def _shorten(text, lines=SHORT_LINES, width=LINE_CHARS):
    """Mấy câu đầu của một đoạn, vừa khoảng lines dòng. Câu đầu đã quá dài thì cắt ở ranh giới từ, thêm dấu "…"."""
    limit = lines * width
    sentences = []
    for piece in SENTENCE_END.split(text):
        # Sau dấu chấm mà chữ tiếp theo viết thường thì chưa hết câu (viết tắt kiểu "TP. hồ"...): nối lại.
        if sentences and piece[:1].islower():
            sentences[-1] += " " + piece
        else:
            sentences.append(piece)
    kept = ""
    for sentence in sentences:
        joined = f"{kept} {sentence}".strip()
        if len(joined) > limit:
            break
        kept = joined
    if kept:
        return kept
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…" if len(text) > limit else text


# --- Trang chiếu ---


def _slide(kind, title="", kicker="", body="", notes=None, anchors=None, **extra):
    slide = {"kind": kind, "title": title, "kicker": kicker, "body": Markup(body), "notes": list(notes or []),
             "anchors": list(anchors or []), "cont": "", "lead": Markup(""), "tail": Markup("")}
    slide.update(extra)
    return slide


def _text_slides(blocks, title, kicker):
    """Một dãy khối chữ liền nhau thành một hay nhiều trang."""
    entries = []
    for block in blocks:
        weight = cost(block)
        if weight > BUDGET and block["tag"] in ("p", "blockquote"):
            # Đoạn quá dài cho cả một trang: trang hiện mấy câu đầu, nguyên đoạn vào ghi chú.
            short = _shorten(block["text"])
            html = Markup('<p class="tc-rut-gon">{}</p>').format(short)
            if block["tag"] == "blockquote":
                html = Markup("<blockquote>{}</blockquote>").format(html)
            entries.append((cost({"tag": "p", "kind": "chu", "text": short, "items": []}), html, [Markup(block["html"])]))
        elif weight > BUDGET and block["tag"] in ("ul", "ol") and len(block["items"]) > 1:
            for part in _split_list(block):
                entries.append((cost(part), Markup(part["html"]), []))
        else:
            entries.append((weight, Markup(block["html"]), []))
    slides = []
    for start, end in partition([entry[0] for entry in entries]):
        chosen = entries[start:end]
        body = Markup("\n").join(entry[1] for entry in chosen)
        notes = [note for entry in chosen for note in entry[2]]
        load = _group_cost([entry[0] for entry in chosen])
        # Trang ít chữ thì chữ to hơn một bậc cho dễ đọc từ cuối lớp.
        slides.append(_slide("chu", title, kicker, body, notes, load=load, roomy=load <= ROOMY_LINES))
    return slides


class _ListItems(HTMLParser):
    """Vị trí các thẻ <li> cấp một trong HTML một danh sách."""

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.lines = [0]
        for line in source.split("\n")[:-1]:
            self.lines.append(self.lines[-1] + len(line) + 1)
        self.depth = 0
        self.items = []

    def _offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        self.depth += 1
        if tag == "li" and self.depth == 2:
            self.items.append([self._offset(), None])

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag == "li" and self.depth == 2 and self.items:
            self.items[-1][1] = self.source.index(">", self._offset()) + 1
        self.depth -= 1


def _split_list(block):
    """Danh sách quá dài thành mấy danh sách nhỏ, mỗi cái vừa một trang. Danh sách đánh số giữ đúng số thứ tự."""
    parser = _ListItems(block["html"])
    parser.feed(block["html"])
    spans = [(start, end) for start, end in parser.items if end]
    if len(spans) != len(block["items"]):
        return [block]
    html = block["html"]
    items = [{"tag": "li", "kind": "chu", "text": text, "items": []} for text in block["items"]]
    weights = [_lines(item["text"], LIST_CHARS) for item in items]
    begin = int(block["attrs"].get("start") or 1) if block["tag"] == "ol" else 1
    parts = []
    for start, end in partition(weights, budget=BUDGET, most=len(weights), gap=LIST_GAP):
        inner = "\n".join(html[spans[index][0]:spans[index][1]] for index in range(start, end))
        number = f' start="{begin + start}"' if block["tag"] == "ol" and begin + start != 1 else ""
        parts.append({"tag": block["tag"], "kind": "chu", "text": " ".join(block["items"][start:end]),
                      "items": block["items"][start:end], "html": f"<{block['tag']}{number}>\n{inner}\n</{block['tag']}>"})
    return parts


TABLE_ROW = re.compile(r"<tr>.*?</tr>", re.DOTALL)


def _table_parts(html):
    """(phần đầu bảng tới hết <tbody>, [các dòng], phần cuối) của một bảng markdown-it. Không đúng dạng thì None."""
    head_end = html.find("<tbody>")
    tail_start = html.rfind("</tbody>")
    if head_end == -1 or tail_start == -1:
        return None
    head_end += len("<tbody>")
    return html[:head_end], TABLE_ROW.findall(html[head_end:tail_start]), html[tail_start:]


def _table_slides(block, title, kicker, lead):
    parts = _table_parts(block["html"])
    rows = parts[1] if parts else []
    columns = len(re.findall(r"<th[ >]", block["html"].split("</thead>")[0])) if parts else 0
    if len(rows) <= TABLE_ROWS_SPLIT:
        chunks = [rows]
    else:
        count = math.ceil(len(rows) / TABLE_ROWS_MAX)
        size = math.ceil(len(rows) / count)
        chunks = [rows[index:index + size] for index in range(0, len(rows), size)]
    slides = []
    for number, chunk in enumerate(chunks, start=1):
        html = block["html"] if len(chunks) == 1 else parts[0] + "\n" + "\n".join(chunk) + "\n" + parts[2]
        slides.append(_slide("bang", title, kicker, html, rows=len(chunk), columns=columns,
                             part=f"{number}/{len(chunks)}" if len(chunks) > 1 else "",
                             lead=lead if number == 1 else Markup("")))
    return slides


CHART_TITLE = re.compile(r'<span class="pt-bd-tieu-de">(.*?)</span>', re.DOTALL)
CHART_DESC = re.compile(r"<desc [^>]*>(.*?)</desc>", re.DOTALL)
CHART_TABLE = re.compile(r'<details class="pt-bd-so-lieu">.*?</details>', re.DOTALL)


def _chart_slide(block, kicker, lead):
    """Biểu đồ: tiêu đề biểu đồ làm tiêu đề trang. Mô tả số liệu và bảng số chuyển vào ghi chú."""
    html = block["html"]
    title = CHART_TITLE.search(html)
    desc = CHART_DESC.search(html)
    table = CHART_TABLE.search(html)
    notes = []
    if desc:
        notes.append(Markup("<p>{}</p>").format(Markup(desc.group(1))))
    if table:
        notes.append(Markup(table.group(0)))
        html = html.replace(table.group(0), "")
    name = Markup(title.group(1)).striptags() if title else ""
    return _slide("bieu-do", name, kicker, html, notes, lead=lead)


def _heading(block):
    text = block["text"].strip()
    return text[:-1].rstrip() if text.endswith("#") else text


def _sections(blocks):
    """Gom khối theo mục ## và mục ### trong đó: [{"title", "id", "groups": [{"title", "id", "blocks"}]}]."""
    sections = [{"title": None, "id": None, "groups": [{"title": None, "id": None, "blocks": []}]}]
    for block in blocks:
        if block["kind"] == "h2":
            sections.append({"title": _heading(block), "id": block["attrs"].get("id"),
                             "groups": [{"title": None, "id": None, "blocks": []}]})
        elif block["kind"] == "h3":
            sections[-1]["groups"].append({"title": _heading(block), "id": block["attrs"].get("id"), "blocks": []})
        else:
            sections[-1]["groups"][-1]["blocks"].append(block)
    first = sections[0]
    if not any(group["blocks"] or group["title"] for group in first["groups"]):
        sections.pop(0)
    return sections


def _takeaway_index(sections):
    found = None
    for index, section in enumerate(sections):
        title = section["title"] or ""
        if TAKEAWAY.match(title) or (index == len(sections) - 1 and TAKEAWAY_LAST.match(title)):
            found = index
    return found


def _section_slides(section, ui):
    slides = []
    anchors = [section["id"]] if section["id"] else []
    section_title = section["title"] or ui["intro"]
    for group in section["groups"]:
        if group["id"]:
            anchors.append(group["id"])
        if not group["blocks"]:
            continue  # Mục rỗng (ví dụ ## rồi ### ngay): neo của nó gắn vào trang kế.
        title = group["title"] or section_title
        kicker = section_title if group["title"] else ""
        inner = f"{kicker} · {title}" if kicker else title
        made, text, blocks, index = [], [], group["blocks"], 0
        while index < len(blocks):
            block, lead = blocks[index], Markup("")
            follows = blocks[index + 1]["kind"] if index + 1 < len(blocks) else None
            if block["kind"] == "chu" and follows in ("bang", "bieu-do") and block["tag"] == "p" \
                    and block["text"].rstrip().endswith(":") and cost(block) <= LEAD_LINES:
                # Đoạn dẫn kiểu "Số liệu chính trong tuần:" đi cùng trang với bảng hay biểu đồ ngay sau nó.
                lead, block = Markup(block["html"]), blocks[index + 1]
                index += 1
            kind = block["kind"]
            index += 1
            tail = Markup("")
            after = blocks[index + 1]["kind"] if index + 1 < len(blocks) else None
            if kind in ("bang", "bieu-do") and index < len(blocks) and blocks[index]["tag"] == "p" \
                    and blocks[index]["kind"] == "chu" and cost(blocks[index]) <= LEAD_LINES and after != "chu":
                tail = Markup(blocks[index]["html"])
                index += 1
            if kind == "chu" or (kind == "ma" and cost(block) <= CODE_LINES):
                text.append(block)
                continue
            if kind in ("bang", "bieu-do") and not lead and len(text) == 1 and text[0]["tag"] == "p" \
                    and cost(text[0]) <= LEAD_LINES:
                # Chỉ một đoạn ngắn đứng trước bảng: cho đi cùng trang bảng, khỏi thành một trang lẻ loi.
                lead, text = Markup(text[0]["html"]), []
            if text:
                made.extend(_text_slides(text, title, kicker))
                text = []
            if kind == "bang":
                made.extend(_table_slides(block, title, kicker, lead))
            elif kind == "bieu-do":
                made.append(_chart_slide(block, inner, lead))
            elif kind == "hinh":
                made.append(_slide("hinh", "", inner, block["html"]))
            elif kind == "ma":
                made.append(_slide("ma", title, kicker, block["html"]))
            # kind == "ngat" (dòng ---): chỉ ngắt trang, không thêm gì.
            if tail:
                made[-1]["tail"] = tail
        if text:
            made.extend(_text_slides(text, title, kicker))
        for number, slide in enumerate(made):
            if number and slide["kind"] == "chu":
                slide["cont"] = ui["cont"]
        if made:
            made[0]["anchors"] = anchors + made[0]["anchors"]
            anchors = []
        slides.extend(made)
    if not slides:
        # Mục chỉ có tiêu đề: một trang chuyển mục, chữ to.
        slides.append(_slide("muc", section_title, "", "", anchors=anchors))
    elif anchors:
        slides[-1]["anchors"] += anchors
    return slides


def _final_points(section):
    """Khối chữ của mục ý chính nếu vừa cột trái của trang cuối, không thì None."""
    blocks = [block for group in section["groups"] for block in group["blocks"]]
    if not blocks or any(block["kind"] not in ("chu",) for block in blocks):
        return None
    weights = [cost(block, FINAL_CHARS) for block in blocks]
    if len(blocks) > MAX_BLOCKS or _group_cost(weights) > FINAL_BUDGET:
        return None
    return Markup("\n").join(Markup(block["html"]) for block in blocks)


def short_url(url):
    return re.sub(r"^https?://", "", url).rstrip("/")


def build(post, url):
    """Các trang chiếu của một bài (bài lấy từ phan_tich.find). url là địa chỉ đầy đủ của bài, để làm mã QR."""
    ui = UI.get(post["lang"], UI["vi"])
    sections = _sections(split_blocks(post["html"]))
    chosen = _takeaway_index(sections)
    points = _final_points(sections[chosen]) if chosen is not None else None
    slides = [_slide("bia", post["title"])]
    for index, section in enumerate(sections):
        if index == chosen and points is not None:
            continue
        slides.extend(_section_slides(section, ui))
    takeaway_title = sections[chosen]["title"] if chosen is not None and points is not None else ui["takeaways"]
    anchors = []
    if chosen is not None and points is not None:
        found = [sections[chosen]["id"]] + [group["id"] for group in sections[chosen]["groups"]]
        anchors = [key for key in found if key]
    final_body = points if points is not None else Markup("<p>{}</p>").format(post["summary"])
    slides.append(_slide("ket", takeaway_title, "", final_body, anchors=anchors))
    for number, slide in enumerate(slides, start=1):
        slide["number"] = number
    return {
        "slides": slides, "total": len(slides), "url": url, "short_url": short_url(url),
        "qr": ma_qr.svg(url, label=f"{ui['read_full']}: {short_url(url)}"), "ui": ui,
    }
