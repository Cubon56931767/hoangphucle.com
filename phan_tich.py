"""Mục Phân tích (/phan-tich): bài phân tích vĩ mô và chứng khoán, mỗi bài là một file Markdown.

Bài nằm ở content/phan-tich/<slug>.md, ảnh của bài ở static/phan-tich/<slug>/. Trang đọc thư mục mỗi lần
có người xem và nhớ kết quả theo thời gian sửa file, nên đăng bài mới chỉ cần chép file sang Mac Mini,
không phải khởi động lại. File nào sai quy ước thì không hiện, và ghi một dòng vào log.

Đầu mỗi file là khối thông tin giữa hai dòng ---, chỉ có dạng khoa: gia_tri và danh sách [a, b].
Kiểm tra một file trước khi đăng (in lỗi bằng tiếng Việt, không lỗi thì in "Đạt"):
    .venv/bin/python phan_tich.py content/phan-tich-cho/<slug>/bai.md

Hộp chờ tự đăng (content/phan-tich-cho/, xem README.md trong đó): Cowork chép mỗi bài thành một thư mục <slug>/
gồm bai.md và các hình, rồi tạo file XONG sau cùng. serve.py khoảng 10 giây xem hộp chờ một lần (xu_ly_hop_cho):
bài đạt thì chép sang content/phan-tich/ và static/phan-tich/<slug>/ (lên trang ngay), thư mục chuyển sang
content/phan-tich-da-dang/; bài lỗi thì chuyển sang content/phan-tich-loi/ kèm loi.txt. Không xoá file nào.

Nội dung dựng bằng markdown-it-py, tắt HTML thô nên không ai chèn được script. Link chỉ nhận http, https
và link trong trang. Ảnh chỉ nhận tên file nằm trong thư mục của chính bài đó.

Thêm ngày 16/11: khối ```bieu-do``` thành biểu đồ SVG (bieu_do.py); mã cổ phiếu tự thành link và thuật ngữ trong
bảng khái niệm gom về trang /thuat-ngu (phan_tich_them.py). Hai việc sau phụ thuộc thứ nằm ngoài file bài (danh sách
mã niêm yết, bảng khái niệm của bài khác), nên bộ nhớ đệm có hai tầng: bài dựng trơn theo thời gian sửa file (_base),
và bài có link theo thêm phiên bản của danh sách mã và bảng thuật ngữ (_shown).
"""
import logging
import os
import re
import shutil
from stat import S_ISREG
import sys
import threading
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from markupsafe import Markup, escape

from gio import TIMEZONE, today_vn

try:
    from markdown_it import MarkdownIt
except ImportError:  # Chưa cài thì mục Phân tích tự ẩn, trang vẫn chạy.
    MarkdownIt = None

try:
    from PIL import Image
except ImportError:
    Image = None

import bieu_do
import garden
import phan_tich_them

log = logging.getLogger("site.phan_tich")

BASE_DIR = Path(__file__).resolve().parent
# ngon_ngu, ban_dich, cap_nhat thêm ngày 6/11 (mục 10 của KE-HOACH-PHAN-TICH.md): bài song ngữ và bài đã sửa.
# kiem_chung thêm ngày 10/11: một nhận định đo được, trang tự chấm khi tới hạn (cham_bai.py).
FIELDS = ("tieu_de", "slug", "loai", "ngay", "so_lieu_den", "tom_tat", "the", "nhap", "ngon_ngu", "ban_dich", "cap_nhat",
          "kiem_chung")
REQUIRED = ("tieu_de", "slug", "loai", "ngay", "so_lieu_den", "tom_tat")
# kien-thuc (thêm ngày 10/11): bài giải thích một khái niệm, không gắn với số liệu của tuần nào nên không cần so_lieu_den.
LOAI = {"tuan": "Bài tuần", "cap-nhat": "Cập nhật nhanh", "kien-thuc": "Kiến thức"}
LOAI_EN = {"tuan": "Weekly analysis", "cap-nhat": "Quick update", "kien-thuc": "Explainer"}
TIMELESS = ("kien-thuc",)
# Nhận định tự chấm: "VNINDEX >= 1750 den 2026-11-30". Số viết kiểu Việt Nam (1.750,5).
CLAIM = re.compile(r"([A-Z0-9]{3,10})\s*(>=|<=|>|<)\s*(\d[\d.]*(?:,\d+)?)\s+(?:den|đến)\s+(\d{4}-\d{2}-\d{2})")
LANGUAGES = ("vi", "en")
BACKUPS_KEPT = 10
SLUG = re.compile(r"(\d{4}-\d{2}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*")
IMAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\.(?:png|jpe?g|webp|gif)")
FILE_MAX = 200 * 1024
IMAGE_MAX = 2 * 1024 * 1024
TITLE_MAX = 160
SUMMARY_MAX = 300
DATA_NOTE_MAX = 200
TAG_MAX = 40
TAGS_MAX = 12
EM_DASH = "\u2014"  # Dấu gạch dài, viết bằng mã để chính file này không chứa nó.
WORDS_PER_MINUTE = 200
# Ô bảng là số (có thể kèm dấu và đơn vị) thì canh phải, số có dấu + hay - thì tô màu tăng giảm.
UNITS = re.compile(r"\s*(?:%|điểm %|điểm|bps?|đ|đồng|tỷ đồng|nghìn tỷ|tỷ|triệu|USD|VND|lần|x|/năm)$", re.IGNORECASE)
NUMBER = re.compile(r"[+\-−–]?\s?\d[\d.,]*")
CHART_INFO = "bieu-do"

_lock = threading.Lock()
_cache = {}  # đường dẫn -> (khoá theo thời gian sửa, bài dựng trơn)
_shown_cache = {}  # đường dẫn -> ((khoá, phiên bản mã và thuật ngữ), bài có link)
_glossary = {"key": None, "signature": None, "entries": {"vi": [], "en": []}, "matchers": {}, "version": 0}
_tickers = {"source": None, "version": 0}
_logged = set()


def bai_dir():
    return Path(os.environ.get("PHAN_TICH_DIR") or BASE_DIR / "content" / "phan-tich")


def anh_dir():
    return Path(os.environ.get("PHAN_TICH_ANH_DIR") or BASE_DIR / "static" / "phan-tich")


def cho_dir():
    return Path(os.environ.get("PHAN_TICH_CHO_DIR") or BASE_DIR / "content" / "phan-tich-cho")


def loi_dir():
    return cho_dir().parent / "phan-tich-loi"


def da_dang_dir():
    return cho_dir().parent / "phan-tich-da-dang"


def cu_dir():
    """Bản cũ của bài đã sửa: content/phan-tich-cu/<slug>/<YYYYMMDD-HHMMSS>/."""
    return cho_dir().parent / "phan-tich-cu"


DONE_MARKER = "XONG"


# --- Khối thông tin ---


def _unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return inner.replace('\\"', '"') if value[0] == '"' else inner
    return value


def _value(raw):
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        return [_unquote(item.strip()) for item in inner.split(",") if item.strip()] if inner else []
    if raw in ("true", "false"):
        return raw == "true"
    return _unquote(raw)


def split_front_matter(text):
    """(thông tin, nội dung, lỗi). Gặp trường lạ thì báo lỗi, không bỏ qua im lặng."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text, ["Đầu file thiếu khối thông tin (dòng --- mở đầu)."]
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return {}, text, ["Khối thông tin chưa có dòng --- đóng lại."]
    info, errors = {}, []
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, colon, raw = line.partition(":")
        key = key.strip()
        if not colon or not re.fullmatch(r"[a-z_]+", key):
            errors.append(f"Dòng {number} của khối thông tin không đúng dạng khoa: gia_tri.")
            continue
        if key not in FIELDS:
            errors.append(f"Trường lạ ở dòng {number}: {key}.")
            continue
        if key in info:
            errors.append(f"Trường {key} xuất hiện hai lần.")
        info[key] = _value(raw.strip())
    return info, "\n".join(lines[end + 1:]).strip("\n"), errors


def check_info(info, expected_slug):
    errors = []
    for key in REQUIRED:
        if key == "so_lieu_den" and info.get("loai") in TIMELESS:
            continue
        if info.get(key) in (None, "", []):
            errors.append(f"Thiếu trường bắt buộc: {key}.")
    for key in ("tieu_de", "slug", "loai", "ngay", "so_lieu_den", "tom_tat"):
        if key in info and not isinstance(info[key], str):
            errors.append(f"Trường {key} phải là chữ.")
    title, slug = info.get("tieu_de"), info.get("slug")
    if isinstance(title, str) and len(title) > TITLE_MAX:
        errors.append(f"tieu_de dài {len(title)} ký tự, tối đa {TITLE_MAX}.")
    if isinstance(slug, str) and slug:
        match = SLUG.fullmatch(slug)
        if not match:
            errors.append("slug chỉ được có a-z, 0-9 và dấu -, và phải bắt đầu bằng ngày dạng YYYY-MM-DD-.")
        else:
            try:
                date.fromisoformat(match.group(1))
            except ValueError:
                errors.append("Ngày ở đầu slug không có thật.")
        if expected_slug and slug != expected_slug:
            errors.append(f"slug ({slug}) phải trùng tên file hay tên thư mục ({expected_slug}).")
    if isinstance(info.get("loai"), str) and info["loai"] and info["loai"] not in LOAI:
        errors.append("loai chỉ nhận tuan (bài tuần), cap-nhat (cập nhật nhanh) hoặc kien-thuc (bài kiến thức).")
    if isinstance(info.get("ngay"), str) and info["ngay"]:
        try:
            date.fromisoformat(info["ngay"])
        except ValueError:
            errors.append("ngay phải có dạng YYYY-MM-DD, ví dụ 2026-11-06.")
    if isinstance(info.get("so_lieu_den"), str) and len(info["so_lieu_den"]) > DATA_NOTE_MAX:
        errors.append(f"so_lieu_den dài quá {DATA_NOTE_MAX} ký tự.")
    if isinstance(info.get("tom_tat"), str) and len(info["tom_tat"]) > SUMMARY_MAX:
        errors.append(f"tom_tat dài {len(info['tom_tat'])} ký tự, tối đa {SUMMARY_MAX}.")
    tags = info.get("the", [])
    if not isinstance(tags, list):
        errors.append("the phải là danh sách dạng [lãi suất, tỷ giá].")
    elif len(tags) > TAGS_MAX or any(len(tag) > TAG_MAX for tag in tags):
        errors.append(f"the có tối đa {TAGS_MAX} thẻ, mỗi thẻ tối đa {TAG_MAX} ký tự.")
    if "nhap" in info and not isinstance(info["nhap"], bool):
        errors.append("nhap chỉ nhận true hoặc false.")
    if "ngon_ngu" in info and info["ngon_ngu"] not in LANGUAGES:
        errors.append("ngon_ngu chỉ nhận vi hoặc en.")
    translation = info.get("ban_dich")
    if translation is not None and (not isinstance(translation, str) or not SLUG.fullmatch(translation)):
        errors.append("ban_dich phải là slug của bản dịch (a-z, 0-9, dấu -, bắt đầu bằng ngày).")
    elif translation and translation == slug:
        errors.append("ban_dich không được trùng slug của chính bài này.")
    updated = info.get("cap_nhat")
    if updated is not None:
        try:
            updated_day = date.fromisoformat(updated) if isinstance(updated, str) else None
        except ValueError:
            updated_day = None
        if updated_day is None:
            errors.append("cap_nhat phải có dạng YYYY-MM-DD, ví dụ 2026-11-08.")
        elif isinstance(info.get("ngay"), str):
            try:
                if updated_day < date.fromisoformat(info["ngay"]):
                    errors.append("cap_nhat không được trước ngay đăng.")
            except ValueError:
                pass
    claim = info.get("kiem_chung")
    if claim is not None and parse_claim(claim) is None:
        errors.append('kiem_chung phải có dạng "VNINDEX >= 1750 den 2026-11-30" (mã, dấu so sánh, mức, ngày hạn).')
    return errors


def parse_claim(text):
    """Nhận định tự chấm của bài: mã, dấu so sánh, mức, ngày hạn. Sai dạng thì None."""
    match = CLAIM.fullmatch(text.strip()) if isinstance(text, str) else None
    if not match:
        return None
    try:
        level = float(match.group(3).replace(".", "").replace(",", "."))
        due = date.fromisoformat(match.group(4))
    except ValueError:
        return None
    return {"code": match.group(1), "op": match.group(2), "level": level, "due": due}


# --- Dựng HTML ---


def _plain(children):
    return "".join(child.content for child in children or () if child.type in ("text", "code_inline"))


ALIGN_CLASSES = (("right", "can-phai"), ("center", "can-giua"), ("left", "can-trai"))


def _number_kind(text):
    """None khi ô không chỉ có một con số; còn lại là "tang", "giam" hoặc "" (số không dấu)."""
    core = UNITS.sub("", re.sub(r"[*_`]", "", text).strip())
    if not NUMBER.fullmatch(core):
        return None
    if core.startswith("+"):
        return "tang"
    if core[0] in "-−–":
        return "giam"
    return ""


def _finish_table(columns):
    """Canh lề theo cả cột: cột toàn số thì canh phải, cột có chữ thì canh trái hết, để không ô nào lệch."""
    for column in columns:
        numeric = column["numbers"] and not column["words"]
        for token, align, color in column["cells"]:
            # Ô số trong cột có chữ vẫn giữ số và đơn vị trên một dòng (lớp lien), chỉ không canh phải.
            keep = ["so"] if numeric else (["lien"] if color is not None else [])
            names = align + keep + ([color] if color else [])
            if names:
                token.attrSet("class", " ".join(names))


def _parser():
    md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False})
    md.enable(["table", "strikethrough"])

    def image(self, tokens, index, options, env):
        token = tokens[index]
        name = (token.attrGet("src") or "").strip()
        alt = self.renderInlineAsText(token.children or [], options, env)
        if not IMAGE_NAME.fullmatch(name):
            return str(escape(alt))
        version = env["versions"].get(name)
        url = f"/static/phan-tich/{env['slug']}/{name}" + (f"?v={version}" if version else "")
        size = env["sizes"].get(name)
        box = f' width="{size[0]}" height="{size[1]}"' if size else ""
        img = Markup('<img src="{}" alt="{}" loading="lazy" decoding="async"{}>').format(url, alt, Markup(box))
        if not token.meta.get("figure"):
            return str(img)
        caption = Markup("<figcaption>{}</figcaption>").format(alt) if alt else ""
        return str(Markup('<figure class="pt-hinh"><a class="pt-hinh-mo" href="{}" title="Mở ảnh cỡ lớn">{}</a>{}</figure>')
                   .format(url, img, caption))

    def link_open(self, tokens, index, options, env):
        token = tokens[index]
        href = token.attrGet("href") or ""
        scheme = urlsplit(href).scheme.lower()
        internal = not scheme and (href.startswith("#") or (href.startswith("/") and not href.startswith("//")))
        allowed = scheme in ("http", "https") or internal
        env["links"].append(allowed)
        if not allowed:
            return ""
        if not internal:
            token.attrSet("rel", "noopener nofollow")
        return self.renderToken(tokens, index, options, env)

    def link_close(self, tokens, index, options, env):
        allowed = env["links"].pop() if env["links"] else True
        return self.renderToken(tokens, index, options, env) if allowed else ""

    def table_open(self, tokens, index, options, env):
        return '<div class="bang-cuon" tabindex="0" role="region" aria-label="Bảng số liệu, cuộn ngang được">\n<table>\n'

    def table_close(self, tokens, index, options, env):
        return "</table>\n</div>\n"

    def heading_close(self, tokens, index, options, env):
        key = tokens[index].meta.get("anchor")
        link = f' <a class="anchor" href="#{key}" aria-label="Link tới mục này">#</a>' if key else ""
        return f"{link}</{tokens[index].tag}>\n"

    default_fence = md.renderer.rules["fence"]

    def fence(self, tokens, index, options, env):
        # Khối bieu-do đã được render_post vẽ sẵn thành SVG (hay hộp báo lỗi ở bản nháp). Khối khác là code thường.
        drawn = tokens[index].meta.get("chart")
        return str(drawn) if drawn is not None else default_fence(tokens, index, options, env)

    for name, rule in (("image", image), ("link_open", link_open), ("link_close", link_close),
                       ("table_open", table_open), ("table_close", table_close), ("heading_close", heading_close),
                       ("fence", fence)):
        md.add_render_rule(name, rule)
    return md


def render(slug, body, image_dir=None, **context):
    """(HTML, mục lục [(mã neo, chữ)], tên các ảnh được nhắc tới, chữ trơn để tìm và đếm phút đọc)."""
    result = render_post(slug, body, image_dir, **context)
    return result["html"], result["toc"], result["images"], result["text"]


def render_post(slug, body, image_dir=None, lang="vi", draft=False, line_offset=0, tickers=None, matcher=None):
    """Dựng một bài. Ngoài HTML, mục lục, ảnh và chữ trơn còn trả: concepts (dòng bảng khái niệm), charts (số biểu đồ
    vẽ được), chart_errors (lỗi khối bieu-do, tiếng Việt). tickers ({mã: tên}) và matcher (phan_tich_them.Matcher)
    không bắt buộc: có thì gắn link mã cổ phiếu và thuật ngữ. Cùng đầu vào luôn ra cùng HTML."""
    md = _parser()
    tokens = md.parse(body)
    toc, images, words, used = [], [], [], set()
    charts, chart_errors, blocks = 0, [], 0
    for index, token in enumerate(tokens):
        if token.type == "fence" and token.info.strip() == CHART_INFO:
            blocks += 1
            try:
                chart = bieu_do.parse(token.content)
            except bieu_do.ChartError as error:
                line = line_offset + (token.map[0] + 1 if token.map else 0)
                chart_errors.append(f"Biểu đồ thứ {blocks} (khối bieu-do ở dòng {line}): {error}")
                if draft:
                    token.meta["chart"] = bieu_do.error_box(str(error), token.content, lang)
                continue  # Bài công khai: khối sai hiện thành code thường, không làm hỏng cả bài.
            charts += 1
            token.meta["chart"] = bieu_do.figure(chart, blocks, lang)
            words.append(chart["title"])
            continue
        if token.type == "inline":
            for child in token.children or ():
                if child.type == "image":
                    images.append((child.attrGet("src") or "").strip())
            words.append(_plain(token.children))
            kids = [child for child in token.children or ()
                    if not (child.type == "softbreak" or (child.type == "text" and not child.content.strip()))]
            # Ảnh đứng riêng một đoạn thì thành <figure> có chú thích, bỏ thẻ <p> bọc ngoài.
            if len(kids) == 1 and kids[0].type == "image" and index and tokens[index - 1].type == "paragraph_open":
                tokens[index - 1].hidden = tokens[index + 1].hidden = True
                kids[0].meta["figure"] = True
        elif token.type == "heading_open" and token.tag in ("h2", "h3"):
            text = _plain(tokens[index + 1].children).strip()
            base = garden.slugify(text) or f"muc-{len(used) + 1}"
            key, number = base, 2
            while key in used:
                key, number = f"{base}-{number}", number + 1
            used.add(key)
            token.attrSet("id", key)
            tokens[index + 2].meta["anchor"] = key
            if token.tag == "h2":
                toc.append((key, text))
        elif token.type == "table_open":
            columns = []
        elif token.type == "tr_open":
            column = 0
        elif token.type in ("th_open", "td_open"):
            style = token.attrs.pop("style", "") if token.attrs else ""
            # CSP chặn style viết trong HTML, nên cách canh lề của bảng đổi thành lớp CSS.
            align = [name for word, name in ALIGN_CLASSES if word in str(style)]
            text = tokens[index + 1].content if tokens[index + 1].type == "inline" else ""
            kind = _number_kind(text) if token.type == "td_open" and text.strip() else None
            if column == len(columns):
                columns.append({"cells": [], "numbers": 0, "words": 0})
            entry = columns[column]
            entry["cells"].append((token, align, kind))
            if token.type == "td_open" and text.strip():
                entry["numbers" if kind is not None else "words"] += 1
            column += 1
        elif token.type == "table_close":
            _finish_table(columns)
    sizes, versions = {}, {}
    folder = Path(image_dir) if image_dir else anh_dir() / slug
    for name in images:
        if IMAGE_NAME.fullmatch(name) and (folder / name).is_file():
            versions[name] = int((folder / name).stat().st_mtime)
            if Image is None:
                continue
            try:
                with Image.open(folder / name) as picture:
                    sizes[name] = picture.size
            except (OSError, ValueError):
                pass
    # Bảng khái niệm đọc sau khi tiêu đề đã có mã neo; rồi mới gắn link thuật ngữ, sau cùng là mã cổ phiếu.
    found = phan_tich_them.concepts(tokens)
    if matcher is not None:
        matcher.mark(tokens, phan_tich_them.own_terms(found))
    if tickers:
        phan_tich_them.link_tickers(tokens, tickers)
    env = {"slug": slug, "sizes": sizes, "versions": versions, "links": []}
    html = md.renderer.render(tokens, md.options, env)
    text = " ".join(" ".join(words).split())
    return {"html": Markup(html), "toc": toc, "images": images, "text": text, "concepts": found, "charts": charts,
            "chart_errors": chart_errors}


def read_post(path, expected_slug=None, image_dir=None):
    """Đọc và kiểm tra một file. Trả (bài, lỗi). Có lỗi thì bài là None.
    Khối bieu-do sai không làm bài hỏng (bài công khai hiện khối đó thành code thường), nhưng lỗi nằm trong
    bài["chart_errors"] để kiem_tra báo và hộp chờ từ chối."""
    path = Path(path)
    if MarkdownIt is None:
        return None, ["Chưa cài thư viện markdown-it-py (xem requirements.txt)."]
    try:
        if path.stat().st_size > FILE_MAX:
            return None, [f"File lớn hơn {FILE_MAX // 1024} KB."]
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return None, [f"Không đọc được file: {type(error).__name__}."]
    raw = raw.replace("\r\n", "\n")
    info, body, errors = split_front_matter(raw)
    if EM_DASH in raw:
        line = raw[: raw.index(EM_DASH)].count("\n") + 1
        errors.append(f"Có dấu gạch dài (ký tự U+2014) ở dòng {line}. Thay bằng dấu phẩy, dấu hai chấm hay dấu gạch nối.")
    errors += check_info(info, expected_slug)
    if errors:
        return None, errors
    slug = info["slug"]
    lang = info.get("ngon_ngu", "vi")
    folder = Path(image_dir) if image_dir else anh_dir() / slug
    offset = raw[: raw.find(body)].count("\n") if body else 0
    result = render_post(slug, body, folder, lang=lang, draft=info.get("nhap", False), line_offset=offset)
    images, text = result["images"], result["text"]
    for name in dict.fromkeys(images):
        if not IMAGE_NAME.fullmatch(name):
            errors.append(f"Ảnh \"{name}\" phải là tên file (chữ thường, số, dấu -) nằm trong thư mục của bài.")
        elif not (folder / name).is_file():
            errors.append(f"Thiếu ảnh {name} trong {folder}.")
        elif (folder / name).stat().st_size > IMAGE_MAX:
            errors.append(f"Ảnh {name} lớn hơn {IMAGE_MAX // (1024 * 1024)} MB.")
    if errors:
        return None, errors
    words = len(text.split())
    published = date.fromisoformat(info["ngay"])
    updated = date.fromisoformat(info["cap_nhat"]) if info.get("cap_nhat") else None
    return {
        "slug": slug, "title": info["tieu_de"], "kind": info["loai"],
        "kind_name": (LOAI_EN if lang == "en" else LOAI)[info["loai"]], "lang": lang,
        "translation": info.get("ban_dich") or None, "updated": updated, "last_change": max(published, updated or published),
        "images": [name for name in dict.fromkeys(images) if IMAGE_NAME.fullmatch(name)],
        "date": published, "data_until": info.get("so_lieu_den", ""), "summary": info["tom_tat"],
        "claim": parse_claim(info["kiem_chung"]) if info.get("kiem_chung") else None,
        "tags": list(dict.fromkeys(info.get("the", []))), "draft": info.get("nhap", False),
        "html": result["html"], "toc": result["toc"], "minutes": max(1, round(words / WORDS_PER_MINUTE)), "text": text,
        "source": raw, "figures": sum(1 for name in images if IMAGE_NAME.fullmatch(name)) + result["charts"],
        "charts": result["charts"], "chart_errors": result["chart_errors"], "concepts": result["concepts"],
    }, []


def kiem_tra(duong_dan, anh_thu_muc=None, cho_phep_cap_nhat=False):
    """Lỗi của một bài, bằng tiếng Việt (danh sách rỗng là đạt). Nhận cả bài trong hộp chờ (<slug>/bai.md).
    cho_phep_cap_nhat: hộp chờ tự đăng được gửi lại bài cùng slug để sửa bài đã đăng."""
    path = Path(duong_dan)
    in_inbox = path.name == "bai.md"
    slug = path.parent.name if in_inbox else path.stem
    folder = Path(anh_thu_muc) if anh_thu_muc else (path.parent if in_inbox else anh_dir() / slug)
    linked = _linked_entries(path.parent) if in_inbox else []
    if linked:
        # Hình trong hộp chờ được chép thẳng ra static/ để ai cũng tải được. Symlink hay hard link có thể trỏ tới
        # .env, cơ sở dữ liệu hay khoá của tunnel, nên không nhận, kể cả trước khi đọc bài.
        return [f"Không nhận symlink hay hard link trong thư mục bài: {', '.join(linked[:5])}. Chép file thật vào."]
    post, errors = read_post(path, slug, folder)
    if post:
        errors += post["chart_errors"]
    if in_inbox and not cho_phep_cap_nhat and (bai_dir() / f"{slug}.md").exists():
        errors.append(f"Đã có bài đăng với slug {slug}. Muốn sửa bài cũ thì sửa thẳng file content/phan-tich/{slug}.md.")
    return errors


def _is_linked(path):
    """Symlink, hay file thường mà có hơn một tên trên đĩa (hard link)."""
    try:
        info = path.lstat()
    except OSError:
        return False
    return path.is_symlink() or (not path.is_dir() and info.st_nlink > 1)


def _read_plain(path, limit):
    """Nội dung một file thật trong hộp chờ: không theo symlink, không nhận hard link, tối đa limit byte.
    Không đạt thì None."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(handle, "rb") as source:
        info = os.fstat(source.fileno())
        if not S_ISREG(info.st_mode) or info.st_nlink > 1 or info.st_size > limit:
            return None
        data = source.read(limit + 1)
    return data if len(data) <= limit else None


def _linked_entries(folder):
    """Tên các mục là link trong thư mục bài ở hộp chờ, kể cả khi chính thư mục là symlink."""
    folder = Path(folder)
    if folder.is_symlink():
        return [folder.name]
    try:
        return sorted(entry.name for entry in folder.iterdir() if _is_linked(entry))
    except OSError:
        return []


def _base(path):
    """(khoá, bài dựng trơn) theo thời gian sửa của file và ảnh. File lỗi hay không đọc được thì (None, None)."""
    try:
        stat = path.stat()
        folder = anh_dir() / path.stem
        pictures = tuple(sorted((entry.name, entry.stat().st_mtime_ns) for entry in os.scandir(folder)
                                if entry.is_file())) if folder.is_dir() else ()
        key = (stat.st_mtime_ns, stat.st_size, pictures)
    except OSError:
        return None, None
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == key:
            return key, hit[1]
    post, errors = read_post(path, path.stem)
    if (errors or (post and post["chart_errors"])) and (path, key) not in _logged:
        _logged.add((path, key))
        problem = "không hiện" if errors else "có biểu đồ lỗi"
        log.warning("Bài %s %s: %s", path.name, problem, " ".join(errors or post["chart_errors"]))
    with _lock:
        _cache[path] = (key, post)
    return key, post


def _bases():
    """[(đường dẫn, khoá, bài dựng trơn)] của mọi file đọc được, kể cả bản nháp."""
    try:
        paths = sorted(bai_dir().glob("*.md"))
    except OSError:
        return []
    found = []
    for path in paths:
        key, post = _base(path)
        if post:
            found.append((path, key, post))
    return found


def _context(bases):
    """Thứ nằm ngoài file bài mà HTML phụ thuộc: danh sách mã niêm yết và bảng thuật ngữ gom từ các bài công khai.
    version đổi khi một trong hai đổi; bằng (0, 0) khi chẳng có gì để gắn."""
    public = tuple((path, key) for path, key, post in bases if not post["draft"])
    tickers = phan_tich_them.ma_niem_yet() or None
    with _lock:
        memo = _glossary
        if memo["key"] != public:
            chosen = sorted((post for _, _, post in bases if not post["draft"]),
                            key=lambda post: (post["date"], post["slug"]), reverse=True)
            entries = phan_tich_them.build(chosen)
            # Chỉ dựng lại các bài khi phần dùng để gắn link đổi, không phải mỗi lần sửa chữ một bài nào đó.
            signature = tuple((lang, entry["anchor"], entry["term"], tuple(entry["aliases"]), entry["short"])
                              for lang, items in entries.items() for entry in items)
            if signature != memo["signature"]:
                memo.update(signature=signature, version=memo["version"] + 1,
                            matchers={lang: phan_tich_them.Matcher(items) for lang, items in entries.items()})
            memo.update(key=public, entries=entries)
        if tickers is not _tickers["source"]:
            _tickers.update(source=tickers, version=_tickers["version"] + 1)
        return {"tickers": tickers, "matchers": memo["matchers"], "entries": memo["entries"],
                "version": (_tickers["version"] if tickers else 0, memo["version"] if memo["signature"] else 0)}


def _shown(path, key, post, context):
    """Bài kèm link mã cổ phiếu và thuật ngữ. Nhớ theo khoá của file và phiên bản của context."""
    matcher = context["matchers"].get(post["lang"])
    if not context["tickers"] and (matcher is None or matcher.regex is None):
        return post
    stamp = (key, context["version"])
    with _lock:
        hit = _shown_cache.get(path)
        if hit and hit[0] == stamp:
            return hit[1]
    _, body, _ = split_front_matter(post["source"])
    result = render_post(post["slug"], body, anh_dir() / post["slug"], lang=post["lang"], draft=post["draft"],
                         tickers=context["tickers"], matcher=matcher)
    shown = dict(post, html=result["html"])
    with _lock:
        _shown_cache[path] = (stamp, shown)
    return shown


def posts(include_drafts=False):
    """Mọi bài đọc được, mới nhất trước. Bản nháp chỉ có khi include_drafts (admin đang đăng nhập)."""
    bases = _bases()
    context = _context(bases)
    found = [_shown(path, key, post, context) for path, key, post in bases if include_drafts or not post["draft"]]
    found.sort(key=lambda post: (post["date"], post["slug"]), reverse=True)
    return found


def find(slug, include_drafts=False):
    if not SLUG.fullmatch(slug or ""):
        return None
    path = bai_dir() / f"{slug}.md"
    key, post = _base(path) if path.is_file() else (None, None)
    if not post or (post["draft"] and not include_drafts):
        return None
    return _shown(path, key, post, _context(_bases()))


def glossary():
    """Bảng thuật ngữ gom từ bảng khái niệm của các bài công khai: {"vi": [mục], "en": [mục]} (phan_tich_them.build)."""
    return _context(_bases())["entries"]


def listed(include_drafts=False):
    """Bài cho danh sách /phan-tich: bài tiếng Việt, và bài tiếng Anh chưa có bản tiếng Việt (mục 10.1)."""
    every = posts(include_drafts)
    vietnamese = {post["slug"] for post in every if post["lang"] == "vi"}
    return [post for post in every
            if post["lang"] == "vi" or not (post["translation"] and post["translation"] in vietnamese)]


def translation_of(post, include_drafts=False):
    """Bản dịch của bài, nếu đã có trên trang. Chưa có thì None, không coi là lỗi (hai bản có thể tới cách nhau vài phút)."""
    other = find(post["translation"], include_drafts) if post.get("translation") else None
    return other if other and other["lang"] != post["lang"] else None


def neighbors(post):
    """(bài cũ hơn, bài mới hơn) trong các bài công khai cùng ngôn ngữ."""
    public = [item for item in posts() if item["lang"] == post["lang"]]
    slugs = [item["slug"] for item in public]
    if post["slug"] not in slugs:
        return None, None
    index = slugs.index(post["slug"])
    older = public[index + 1] if index + 1 < len(public) else None
    newer = public[index - 1] if index > 0 else None
    return older, newer


def backup_current(slug, now=None):
    """Cất bản đang chạy (file .md và ảnh) vào content/phan-tich-cu/<slug>/<YYYYMMDD-HHMMSS>/. Giữ 10 bản mới nhất."""
    now = now or datetime.now(TIMEZONE)
    root = cu_dir() / slug
    target = root / now.strftime("%Y%m%d-%H%M%S")
    number = 2
    while target.exists():
        target = root / f"{now.strftime('%Y%m%d-%H%M%S')}-{number}"
        number += 1
    target.mkdir(parents=True)
    shutil.copy2(bai_dir() / f"{slug}.md", target / f"{slug}.md")
    images = anh_dir() / slug
    if images.is_dir():
        for picture in images.iterdir():
            if picture.is_file():
                shutil.copy2(picture, target / picture.name)
    kept = sorted((path for path in root.iterdir() if path.is_dir()), key=lambda path: path.name)
    for old in kept[:-BACKUPS_KEPT]:
        shutil.rmtree(old)  # Mục 10.2: giữ tối đa 10 bản sao lưu mỗi bài.
    return target


def _set_field(text, key, value):
    """Đặt một trường trong khối thông tin: có rồi thì thay giá trị, chưa có thì thêm trước dòng --- đóng."""
    lines = text.split("\n")
    end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    for index in range(1, end):
        if lines[index].partition(":")[0].strip() == key:
            lines[index] = f"{key}: {value}"
            return "\n".join(lines)
    lines.insert(end, f"{key}: {value}")
    return "\n".join(lines)


def _keep_original_date(text, published_path):
    """Bản cập nhật giữ ngày đăng gốc; thiếu cap_nhat thì điền ngày hôm nay (giờ Việt Nam)."""
    old_info, _, _ = split_front_matter(published_path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    new_info, _, _ = split_front_matter(text)
    if old_info.get("ngay") and new_info.get("ngay") != old_info["ngay"]:
        text = _set_field(text, "ngay", old_info["ngay"])
    if not new_info.get("cap_nhat"):
        text = _set_field(text, "cap_nhat", today_vn().isoformat())
    return text


def _move_out(folder, root):
    """Chuyển thư mục khỏi hộp chờ. Trùng tên thì thêm giờ vào sau, không ghi đè thư mục cũ."""
    root.mkdir(parents=True, exist_ok=True)
    target = root / folder.name
    if target.exists():
        target = root / f"{folder.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    shutil.move(str(folder), str(target))
    return target


def _write_reason(target, slug, errors):
    # Thư mục là symlink thì ghi lý do bên cạnh, không ghi xuyên qua link vào thư mục nó trỏ tới.
    note = target.with_name(target.name + "-loi.txt") if target.is_symlink() else target / "loi.txt"
    note.write_text(
        f"Bài {slug} chưa đăng được ({datetime.now().strftime('%H:%M %d/%m/%Y')}):\n"
        + "".join(f"- {error}\n" for error in errors)
        + "Sửa xong thì chép lại thư mục vào content/phan-tich-cho/, tạo file XONG sau cùng.\n",
        encoding="utf-8",
    )


def _publish_folder(folder):
    """Đăng một thư mục đã có file XONG. Trả về (việc, slug, lỗi)."""
    slug, source = folder.name, folder / "bai.md"
    errors = kiem_tra(source, cho_phep_cap_nhat=True) if source.is_file() else ["Thư mục không có file bai.md."]
    raw = None if errors else _read_plain(source, FILE_MAX)
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n") if raw is not None else None
    except UnicodeDecodeError:
        text = None
    if not errors and text is None:
        errors = [f"bai.md phải là file chữ UTF-8 thật (không phải symlink hay hard link), tối đa {FILE_MAX // 1024} KB."]
    if errors:
        _write_reason(_move_out(folder, loi_dir()), slug, errors)
        return ("loi", slug, errors)
    target_md = bai_dir() / f"{slug}.md"
    existed = target_md.exists()
    if existed:
        backup_current(slug)
        text = _keep_original_date(text, target_md)
    new_post, _ = read_post(source, slug, folder)
    referenced = set(new_post["images"]) if new_post else set()
    images = anh_dir() / slug
    for picture in sorted(folder.iterdir()):
        if IMAGE_NAME.fullmatch(picture.name):
            # Đọc lại ngay lúc chép, không theo symlink, để file không bị đổi thành link sau lần kiểm tra ở trên.
            data = _read_plain(picture, IMAGE_MAX)
            if data is None:
                continue
            images.mkdir(parents=True, exist_ok=True)
            # Ghi mới (không giữ giờ cũ của file): ảnh mới luôn có ?v= mới.
            (images / picture.name).write_bytes(data)
    # Ghi bài sau cùng và thay một lần, để người đọc không bao giờ thấy bài mới đi với ảnh cũ.
    bai_dir().mkdir(parents=True, exist_ok=True)
    temporary = bai_dir() / f".{slug}.md.tam"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, target_md)
    if existed and images.is_dir():
        # Ảnh bản cũ không còn được nhắc tới thì bỏ (đã có trong bản sao lưu ở content/phan-tich-cu/).
        # Bỏ sau khi đã thay bài: thay bài lỗi giữa chừng thì bài đang chạy vẫn còn đủ ảnh của nó.
        for picture in images.iterdir():
            if picture.is_file() and picture.name not in referenced:
                picture.unlink()
    _move_out(folder, da_dang_dir())
    return ("cap-nhat" if existed else "dang", slug, [])


# Thư mục đăng hỏng vì lỗi bất ngờ mà không chuyển đi được: (tên, giờ sửa file XONG). Không thử lại mỗi 10 giây
# (mỗi lần thử lại cất thêm một bản cũ và báo Telegram thêm một tin). Chép lại thư mục, tạo XONG mới là thử lại.
_failed = set()


def xu_ly_hop_cho():
    """Đăng mọi bài trong hộp chờ đã có file XONG. Trả về [(việc, slug, lỗi)], việc là "dang", "cap-nhat" hay "loi"."""
    inbox = cho_dir()
    if not inbox.is_dir():
        return []
    events = []
    for folder in sorted(path for path in inbox.iterdir() if path.is_dir() and not path.name.startswith(".")):
        marker = folder / DONE_MARKER
        if not marker.is_file():
            continue  # Đang chép dở: chờ file XONG.
        try:
            seen = (folder.name, marker.stat().st_mtime_ns)
        except OSError:
            continue
        if seen in _failed:
            continue
        try:
            events.append(_publish_folder(folder))
        except Exception as error:
            # Lỗi bất ngờ (ổ đầy, thiếu quyền, thư mục bị đổi tên giữa chừng): một bài lỗi không được chặn các bài
            # khác, và không thử lại mãi. Chuyển sang phan-tich-loi như bài sai, kèm lý do.
            errors = [f"Lỗi khi đăng ({type(error).__name__}): {error}"]
            log.warning("Hộp chờ: bài %s gặp lỗi %s", folder.name, type(error).__name__)
            try:
                _write_reason(_move_out(folder, loi_dir()), folder.name, errors)
            except OSError:
                _failed.add(seen)
            events.append(("loi", folder.name, errors))
    return events


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Cách dùng: .venv/bin/python phan_tich.py <đường dẫn tới bài .md>")
        sys.exit(2)
    problems = kiem_tra(sys.argv[1])
    print("\n".join(f"- {problem}" for problem in problems) if problems else "Đạt")
    sys.exit(1 if problems else 0)
