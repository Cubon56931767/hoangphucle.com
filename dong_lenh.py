"""Dòng lệnh gõ được ở đầu mỗi trang (static/terminal.js): phần máy chủ.

Bấm vào dòng `visitor@hoangphucle.com:~$ ...` ở đầu trang, hoặc nhấn phím ` (dấu huyền, cạnh số 1), là mở một khung gõ
lệnh ngay tại chỗ. Gần như mọi lệnh chạy trong trình duyệt: danh sách trang lấy từ /lenh.json (giống bảng Ctrl+K),
số liệu máy chủ và thời tiết lấy từ /song.json (giống khung Trạng thái sống ở trang chủ).

File này chỉ trả lời lệnh `cat <bài>`: tiêu đề, tóm tắt và link của một bài phân tích hay một ghi chú trong Vườn,
qua /lenh/cat.json. Chỉ có bài đã công khai (bản nháp coi như không có), không ghi lại ai đã hỏi gì.
"""
import re

import garden
import phan_tich

# Loại bài trong địa chỉ (/phan-tich/<slug>, /vuon/<slug>) và tên hiện cho khách.
KINDS = {"phan-tich": "Phân tích", "vuon": "Vườn"}
# Slug ghi chú Vườn do garden.slugify tạo: chữ thường không dấu, số, gạch nối. Bài phân tích kiểm lại bằng phan_tich.SLUG.
NOTE_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SUMMARY_MAX = 320


def short(text, limit=SUMMARY_MAX):
    """Một đoạn, không xuống dòng, cắt gọn ở ranh giới chữ."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def post_summary(slug, link):
    """Bài phân tích đã đăng. link(slug) trả về địa chỉ của bài. Không có hay còn là bản nháp thì None."""
    post = phan_tich.find(slug)
    if not post:
        return None
    return {
        "kind": KINDS["phan-tich"],
        "title": post["title"],
        "meta": f"{post['kind_name']} · {post['date'].strftime('%d/%m/%Y')}",
        "summary": short(post["summary"]),
        "url": link(post["slug"]),
        "lang": post["lang"],
    }


def note_summary(db, slug, link):
    """Ghi chú trong Vườn (mọi ghi chú trong bảng đều công khai). link(slug) trả về địa chỉ của ghi chú."""
    if len(slug) > garden.SLUG_MAX or not NOTE_SLUG.fullmatch(slug):
        return None
    row = db.execute("SELECT slug, title, body, stage, updated_at FROM garden_notes WHERE slug = ?", (slug,)).fetchone()
    if not row:
        return None
    return {
        "kind": KINDS["vuon"],
        "title": row["title"],
        "meta": f"Ghi chú · {garden.STAGES.get(row['stage'], '')}".rstrip(" ·"),
        "summary": short(garden.preview(row["body"])),
        "url": link(row["slug"]),
        "lang": "vi",
    }


def summary(db, kind, slug, links):
    """Tóm tắt cho lệnh cat. kind là "phan-tich" hay "vuon", links là {kind: hàm(slug) -> địa chỉ}.
    Sai loại, slug lạ hay bài không có thì None."""
    kind = str(kind or "")
    slug = str(slug or "")
    if kind == "phan-tich" and phan_tich.SLUG.fullmatch(slug):
        return post_summary(slug, links["phan-tich"])
    if kind == "vuon" and slug:
        return note_summary(db, slug, links["vuon"])
    return None
