"""Phân tích vĩ mô và chứng khoán: trang bài, ảnh số liệu, thuật ngữ, và vòng nền tự đăng bài từ hộp chờ rồi báo Telegram."""
import re
from xml.sax.saxutils import escape, quoteattr

from flask import Response, abort, g, render_template, request, url_for

import ban_chu
import cham_bai
import co_phieu
import phan_tich
import search
import the_so_lieu
import trinh_chieu
from app import SITE_LAUNCH, SITE_URL, app, clean_line, has_glossary, is_admin, is_terminal_client, terminal_pen, terminal_text


ANALYSIS_FEED_ITEMS = 20
# Chữ trên trang một bài, theo ngôn ngữ của bài (mục 10.1). Phần khung trang (menu, chân trang) vẫn tiếng Việt.
ANALYSIS_UI = {
    "vi": {"data_until": "Số liệu tính đến", "reading": "Đọc khoảng", "minutes": "phút", "figures": "Hình minh hoạ",
           "updated": "Cập nhật lần cuối", "toc": "Trong bài này", "note_title": "Lưu ý",
           "note": "Bài viết để tự học, không phải khuyến nghị đầu tư.", "share": "Chia sẻ bài này",
           "older": "← Bài trước", "newer": "Bài sau →", "all": "← Tất cả bài phân tích", "raw": "Bản Markdown gốc",
           "translation": "Read in English", "translation_lang": "en", "draft": "Bản nháp.",
           "since": "Từ lúc đăng tới nay", "sessions": "phiên", "claim": "Nhận định tự chấm", "due": "hạn",
           "wait": "đang chờ", "right": "đúng", "wrong": "sai", "now_at": "hiện", "closed_at": "chốt ở",
           "score_note": "Trang tự tính từ giá đóng cửa, không ai sửa tay."},
    "en": {"data_until": "Data as of", "reading": "Reading time", "minutes": "min", "figures": "Figures",
           "updated": "Last updated", "toc": "In this article", "note_title": "Note",
           "note": "Written for self-study, not investment advice.", "share": "Share this article",
           "older": "← Previous", "newer": "Next →", "all": "← All analysis", "raw": "Original Markdown",
           "translation": "Đọc bằng tiếng Việt", "translation_lang": "vi", "draft": "Draft.",
           "since": "Since publication", "sessions": "sessions", "claim": "Self-graded call", "due": "due",
           "wait": "pending", "right": "right", "wrong": "wrong", "now_at": "now", "closed_at": "closed at",
           "score_note": "Computed by the site from closing prices; nobody can edit it by hand."},
}


@app.get("/phan-tich")
def phan_tich_page():
    if is_terminal_client():
        return terminal_text(ban_chu.post_list(terminal_pen(), phan_tich.listed()))
    admin = is_admin()
    # Chép ra bản riêng trước khi thêm khoá "english", để không sửa vào bài đang nằm trong bộ nhớ đệm.
    every = [dict(post) for post in phan_tich.listed(include_drafts=admin)]
    for post in every:
        # Nhãn nhỏ "EN": bài có bản tiếng Anh thì dẫn tới bản đó, bài tiếng Anh chưa có bản Việt thì chính là bài đó.
        other = phan_tich.translation_of(post, include_drafts=admin) if post["lang"] == "vi" else None
        post["english"] = other["slug"] if other else (post["slug"] if post["lang"] == "en" else None)
    kind = request.args.get("loai", "")
    kind = kind if kind in phan_tich.LOAI else ""
    tag = clean_line(request.args.get("the", ""))[:phan_tich.TAG_MAX]
    shown = [post for post in every if (not kind or post["kind"] == kind) and (not tag or tag in post["tags"])]
    tags = {}
    for post in every:
        for name in post["tags"]:
            tags[name] = tags.get(name, 0) + 1
    # Trang chưa lọc thì bài mới nhất nằm riêng một khung to ở đầu, các bài còn lại xếp theo tháng.
    featured = shown[0] if shown and not kind and not tag else None
    groups = []
    for post in shown[1:] if featured else shown:
        label = f"Tháng {post['date'].month}/{post['date'].year}"
        if not groups or groups[-1][0] != label:
            groups.append((label, []))
        groups[-1][1].append(post)
    counts = {key: sum(1 for post in every if post["kind"] == key) for key in phan_tich.LOAI}
    return render_template(
        "phan_tich.html", featured=featured, groups=groups, kind=kind, tag=tag, total=len(every), counts=counts,
        kinds=phan_tich.LOAI, tags=sorted(tags.items(), key=lambda item: (-item[1], item[0])), shown_count=len(shown),
        feed_alternate=("Phân tích của Hoàng Phúc", url_for("phan_tich_feed")), has_glossary=has_glossary(),
    )


@app.get("/phan-tich/feed.xml")
def phan_tich_feed():
    # Có cả bản tiếng Việt và tiếng Anh. Ngày lấy cap_nhat nếu có, không thì ngày đăng (mục 10.2).
    items = sorted(phan_tich.posts(), key=lambda post: (post["last_change"], post["slug"]), reverse=True)
    items = items[:ANALYSIS_FEED_ITEMS]
    updated = (f"{items[0]['last_change'].isoformat()}T00:00:00+07:00" if items
               else f"{SITE_LAUNCH.isoformat()}T00:00:00+00:00")
    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="vi">',
        "<title>Phân tích của Hoàng Phúc</title>",
        f"<id>{SITE_URL}/phan-tich</id>",
        f"<link rel=\"self\" href={quoteattr(SITE_URL + url_for('phan_tich_feed'))}/>",
        f"<link href={quoteattr(SITE_URL + url_for('phan_tich_page'))}/>",
        f"<updated>{escape(updated)}</updated>",
        "<author><name>Hoàng Phúc</name></author>",
    ]
    for post in items:
        link = SITE_URL + url_for("phan_tich_post", slug=post["slug"])
        # Link và ảnh trong bài viết dạng /..., app đọc tin cần địa chỉ đầy đủ.
        body = re.sub(r'(href|src)="/(?!/)', rf'\1="{SITE_URL}/', str(post["html"]))
        parts.append(
            f"<entry xml:lang={quoteattr(post['lang'])}>"
            f"<title>{escape(post['title'])}</title>"
            f"<id>tag:hoangphucle.com,2026:phan-tich/{post['slug']}</id>"
            f"<link href={quoteattr(link)}/>"
            f"<published>{post['date'].isoformat()}T00:00:00+07:00</published>"
            f"<updated>{post['last_change'].isoformat()}T00:00:00+07:00</updated>"
            f"<category term={quoteattr(post['kind_name'])}/>"
            f"<summary>{escape(post['summary'])}</summary>"
            f"<content type=\"html\">{escape(body)}</content>"
            "</entry>"
        )
    parts.append("</feed>")
    return Response("".join(parts), content_type="application/atom+xml; charset=utf-8")


@app.get("/phan-tich/<slug>.md")
def phan_tich_markdown(slug):
    post = phan_tich.find(slug, include_drafts=is_admin())
    if not post:
        abort(404)
    return Response(post["source"], content_type="text/markdown; charset=utf-8")


@app.get("/phan-tich/<slug>")
def phan_tich_post(slug):
    post = phan_tich.find(slug, include_drafts=is_admin())
    if not post:
        abort(404)
    if is_terminal_client():
        _, body, _ = phan_tich.split_front_matter(post["source"])
        return terminal_text(ban_chu.post(terminal_pen(), post, body))
    if post["draft"]:
        g.noindex = True
    older, newer = phan_tich.neighbors(post)
    other = phan_tich.translation_of(post, include_drafts=is_admin())
    alternates = [(post["lang"], url_for("phan_tich_post", slug=slug))]
    if other:
        alternates.append((other["lang"], url_for("phan_tich_post", slug=other["slug"])))
    return render_template("phan_tich_bai.html", post=post, older=older, newer=newer, other=other,
                           score=cham_bai.box(post, co_phieu.history_soft),
                           ui=ANALYSIS_UI[post["lang"]], page_lang=post["lang"],
                           lang_alternates=alternates if other else None,
                           feed_alternate=("Phân tích của Hoàng Phúc", url_for("phan_tich_feed")))


# --- Ảnh số liệu của bài phân tích (the_so_lieu.py): tải về để chia sẻ, og:image, ảnh đăng kênh Telegram ---


@app.get("/phan-tich/<slug>/the.png")
def phan_tich_the(slug):
    """Ảnh số liệu khổ dọc (kieu=doc, 1080x1350) hay ngang (kieu=ngang, 1200x675), nền tối (giao-dien=toi) hay sáng
    (giao-dien=sang). Bài công khai thì Cloudflare giữ một ngày (link trên trang có ?v= đổi theo bài). Bản nháp chỉ
    chủ trang xem được và không ai được giữ lại."""
    kieu = request.args.get("kieu", "doc")
    giao_dien = request.args.get("giao-dien", "toi")
    if kieu not in the_so_lieu.KIEU or giao_dien not in the_so_lieu.GIAO_DIEN or not the_so_lieu.available():
        abort(404)
    post = phan_tich.find(slug, include_drafts=is_admin())
    if not post:
        abort(404)
    response = Response(the_so_lieu.card(post, kieu, giao_dien), content_type="image/png")
    if post["draft"]:
        g.noindex = True
    else:
        g.og_cache = True
    return response


@app.get("/phan-tich/<slug>/trinh-chieu")
def phan_tich_trinh_chieu(slug):
    """Bài phân tích dạng trang chiếu 16:9 để thuyết trình trên lớp (trinh_chieu.py). Bản nháp chỉ chủ trang mở được."""
    post = phan_tich.find(slug, include_drafts=is_admin())
    if not post:
        abort(404)
    if post["draft"]:
        g.noindex = True
    deck = trinh_chieu.build(post, SITE_URL + url_for("phan_tich_post", slug=slug))
    return render_template("trinh_chieu.html", post=post, deck=deck, ui=ANALYSIS_UI[post["lang"]])


# --- Thuật ngữ: gom từ bảng "Ôn lại khái niệm" của các bài phân tích (phan_tich_them.py) ---

GLOSSARY_QUERY_MAX = 60
# Neo của nhóm chữ cái viết theo kiểu gõ Telex, để link không có ký tự có dấu: Ă thành chu-aw, Đ thành chu-dd.
GLOSSARY_LETTERS = {"Ă": "aw", "Â": "aa", "Đ": "dd", "Ê": "ee", "Ô": "oo", "Ơ": "ow", "Ư": "uw", "#": "so"}
GLOSSARY_UI = {
    "vi": {"heading": "Thuật ngữ", "letters": "Theo chữ cái", "example": "Ví dụ", "in": "Trong bài", "prefix": "chu"},
    "en": {"heading": "English glossary", "letters": "By letter", "example": "Example", "in": "In", "prefix": "en-chu"},
}


@app.get("/thuat-ngu")
def glossary_page():
    entries = phan_tich.glossary()
    query = clean_line(request.args.get("q", ""))[:GLOSSARY_QUERY_MAX]
    words = search.terms(query) if query else []
    sections = []
    for lang in ("vi", "en"):
        items = [entry for entry in entries[lang]
                 if all(word in search.fold(" ".join([entry["term"], *entry["aliases"], entry["definition"]]))
                        for word in words)]
        groups = []
        for entry in items:
            if not groups or groups[-1]["letter"] != entry["letter"]:
                code = GLOSSARY_LETTERS.get(entry["letter"], entry["letter"].lower())
                groups.append({"letter": entry["letter"], "anchor": f"{GLOSSARY_UI[lang]['prefix']}-{code}", "items": []})
            groups[-1]["items"].append(entry)
        if items:
            sections.append({"lang": lang, "ui": GLOSSARY_UI[lang], "groups": groups, "count": len(items)})
    total = len(entries["vi"]) + len(entries["en"])
    shown = sum(section["count"] for section in sections)
    if is_terminal_client():
        lines = ["Thuật ngữ · hoangphucle.com/thuat-ngu", ""]
        for section in sections:
            for group in section["groups"]:
                for entry in group["items"]:
                    aliases = f" ({', '.join(entry['aliases'])})" if entry["aliases"] else ""
                    lines += [f"{entry['term']}{aliases}", f"  {entry['definition']}"]
                    lines += [f"  {SITE_URL}{url_for('phan_tich_post', slug=source['slug'])}" for source in entry["sources"]]
                    lines.append("")
        if not shown:
            lines.append("Chưa có thuật ngữ nào khớp." if words else "Chưa có thuật ngữ nào.")
        return terminal_text("\n".join(lines) + "\n")
    return render_template("thuat_ngu.html", sections=sections, query=query, total=total, shown=shown)
