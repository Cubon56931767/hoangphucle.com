"""Tìm kiếm toàn trang, không phân biệt dấu: gõ "lai kep" vẫn ra "lãi kép".

Trang cá nhân chỉ có vài nghìn dòng, nên đọc hết rồi lọc trong Python là đủ nhanh, không cần chỉ mục.
Chỉ tìm trong những gì đã công khai. Tài liệu "chỉ người có link" trong Thư viện không bao giờ hiện ở đây.
"""
import re
import unicodedata

from flask import url_for
from markupsafe import Markup, escape

import garden
import phan_tich

QUERY_MAX = 100
RESULTS_MAX = 50
SNIPPET = 160


def fold_char(char):
    """Bỏ dấu một ký tự, giữ nguyên độ dài để vị trí trong chữ gốc và chữ đã bỏ dấu khớp nhau."""
    if char in "đĐ":
        return "d"
    base = unicodedata.normalize("NFD", char)[0]
    return base.lower() if len(base) == 1 else char.lower()


class _FoldTable(dict):
    """Bảng đổi ký tự cho str.translate. Ký tự nào gặp lần đầu thì tính bằng fold_char rồi nhớ lại,
    nên bỏ dấu cả bài dài chỉ còn một lần duyệt chữ, không phải gọi hàm Python cho từng ký tự."""

    def __missing__(self, code):
        folded = self[code] = fold_char(chr(code))
        return folded


_FOLD = _FoldTable()


def fold(text):
    # Chữ không dấu (ASCII) thì bỏ dấu chính là viết thường.
    return text.lower() if text.isascii() else text.translate(_FOLD)


def terms(query):
    return [word for word in fold(unicodedata.normalize("NFC", query)).split() if word][:8]


def snippet(text, words):
    """Một đoạn quanh chữ tìm thấy đầu tiên, tô sáng mọi chữ tìm được."""
    text = " ".join(unicodedata.normalize("NFC", text).split())
    folded = fold(text)
    first = min((folded.find(word) for word in words if word in folded), default=0)
    start = max(0, first - SNIPPET // 3)
    end = min(len(text), start + SNIPPET)
    part, part_folded = text[start:end], folded[start:end]
    marks = []
    for word in words:
        for match in re.finditer(re.escape(word), part_folded):
            marks.append((match.start(), match.end()))
    marks.sort()
    out, position = [], 0
    for begin, finish in marks:
        if begin < position:
            continue
        out.append(escape(part[position:begin]))
        out.append(Markup("<mark>{}</mark>").format(part[begin:finish]))
        position = finish
    out.append(escape(part[position:]))
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return Markup(prefix) + Markup("").join(out) + Markup(suffix)


def sources(db):
    """Mỗi mục: (loại, tiêu đề, chữ để tìm, link)."""
    for post in phan_tich.posts():
        yield "Phân tích", post["title"], f"{post['summary']} {' '.join(post['tags'])} {post['text']}", \
            url_for("phan_tich_post", slug=post["slug"])
    for row in db.execute("SELECT slug, title, body FROM garden_notes"):
        yield "Vườn ghi chú", row["title"], garden.plain_text(row["body"]), url_for("garden_note", slug=row["slug"])
    for row in db.execute("SELECT title, author, note FROM books"):
        yield "Tủ sách", row["title"], f"{row['author']} {row['note']}", url_for("books_page")
    for row in db.execute("SELECT id, body, note FROM questions"):
        yield "Câu hỏi", row["body"], row["note"], url_for("questions_page", _anchor=f"q{row['id']}")
    for row in db.execute("SELECT id, claim, review FROM predictions"):
        yield "Dự đoán", row["claim"], row["review"], url_for("predictions_page", _anchor=f"d{row['id']}")
    for row in db.execute("SELECT title, role, summary FROM papers"):
        yield "Nghiên cứu", row["title"], f"{row['role']} {row['summary']}", url_for("research_page")
    for row in db.execute("SELECT token, title, note, filename FROM library_files WHERE visibility = 'public'"):
        yield "Thư viện", row["title"], f"{row['note']} {row['filename']}", url_for("library_item", token=row["token"])
    for row in db.execute("SELECT title, org, detail FROM cv_entries"):
        yield "CV", row["title"], f"{row['org']} {row['detail']}", url_for("cv_page")


def run(db, query):
    words = terms(query)
    if not words:
        return []
    found = []
    for kind, title, body, link in sources(db):
        haystack = fold(f"{title} {body}")
        if not all(word in haystack for word in words):
            continue
        # Chữ nằm trong tiêu đề thì xếp trước.
        folded_title = fold(title)
        score = sum(2 if word in folded_title else 1 for word in words)
        found.append((score, kind, title, body, link))
    found.sort(key=lambda item: -item[0])
    # Chỉ cắt đoạn trích cho những kết quả được hiện.
    return [{
        "kind": kind, "url": link, "score": score,
        # Ghi chú ngắn có tiêu đề chính là nội dung, nên không hiện lại lần hai.
        "title": snippet(title, words),
        "snippet": snippet(body, words) if body.strip() and body.strip() != title.strip() else "",
    } for score, kind, title, body, link in found[:RESULTS_MAX]]
