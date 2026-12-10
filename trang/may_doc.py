"""Dành cho máy đọc: favicon, robots.txt, sitemap, RSS, PWA (manifest, service worker, trang mất mạng) và ảnh xem trước
khi chia sẻ (og:image)."""
import json
import re
from xml.sax.saxutils import escape, quoteattr

from flask import Response, abort, g, redirect, render_template, send_from_directory, url_for

import garden
import google_ve
import lich_su_view
import og_image
import phan_tich
import ve_re
from app import (
    SITE_LAUNCH, SITE_URL, absolute_url, all_pages, app, birth_year, get_db, has_analysis, has_glossary, has_notebook,
    has_places, has_public_files, has_rows, latest, load_feeds, vn_date,
)


FEED_ITEMS = 30


# --- Ảnh xem trước khi chia sẻ (học từ Vercel, GitHub) ---


def og_details(kind, key):
    """(tiêu đề, dòng lệnh, phụ đề, nhãn) cho ảnh của một trang. Không có thì None."""
    db = get_db()
    if kind == "vuon":
        row = db.execute("SELECT title, body, stage FROM garden_notes WHERE slug = ?", (key,)).fetchone()
        if row:
            return row["title"], f"cat vuon/{key}.txt", garden.preview(row["body"]), f"Vườn ghi chú · {garden.STAGES[row['stage']]}"
    elif kind == "phan-tich":
        post = phan_tich.find(key)
        if post:
            return post["title"], f"cat phan-tich/{key}.md", post["summary"], f"Phân tích · {post['kind_name']}"
    elif kind == "thu-vien":
        row = db.execute("SELECT title, filename, note FROM library_files WHERE token = ?", (key,)).fetchone()
        if row:
            return row["title"], f"file {row['filename'][:40]}", row["note"], "Thư viện"
    elif kind == "trang":
        for page in all_pages():
            if page["endpoint"] == key:
                return page["name"], f"cd {page['path'].strip('/') or '~'}", page["about"], "hoangphucle.com"
    return None


@app.get("/og/<kind>/<key>.png")
def og_picture(kind, key):
    details = og_details(kind, key) if re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key) else None
    if not details:
        abort(404)
    if not og_image.available():
        return redirect(url_for("static", filename="og.png"))
    title, command, subtitle, eyebrow = details
    response = Response(og_image.render(title, command, subtitle, eyebrow), content_type="image/png")
    g.og_cache = True
    return response


# --- Cài trang như một ứng dụng (PWA), đọc được khi mất mạng ---


@app.get("/manifest.webmanifest")
def web_manifest():
    data = {
        "name": "Hoàng Phúc · hoangphucle.com",
        "short_name": "Hoàng Phúc",
        "description": "Góc nhỏ của Hoàng Phúc: ghi chú, thị trường, thư viện, và những món tự dựng trên Mac Mini.",
        "lang": "vi",
        "start_url": "/?nguon=ung-dung",
        "scope": "/",
        "display": "standalone",
        "background_color": "#050805",
        "theme_color": "#050805",
        "icons": [
            {"src": url_for("static", filename="icon-192.png", v=None), "sizes": "192x192", "type": "image/png"},
            {"src": url_for("static", filename="icon-512.png", v=None), "sizes": "512x512", "type": "image/png"},
            {"src": url_for("static", filename="icon-512.png", v=None), "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Thị trường", "url": url_for("market_page")},
            {"name": "Vườn ghi chú", "url": url_for("garden_page")},
            {"name": "Tìm kiếm", "url": url_for("search_page")},
        ],
    }
    return Response(json.dumps(data, ensure_ascii=False), content_type="application/manifest+json; charset=utf-8")


@app.get("/sw.js")
def service_worker():
    """Phải nằm ở gốc trang thì mới quản lý được mọi trang. Không để trình duyệt giữ lâu, để bản sửa tới nhanh."""
    response = send_from_directory(app.static_folder, "sw.js", mimetype="text/javascript", max_age=0)
    response.headers["Service-Worker-Allowed"] = "/"
    g.sw_nocache = True
    return response


@app.get("/offline")
def offline_page():
    return render_template("offline.html")


@app.get("/favicon.ico")
def favicon_ico():
    # Safari và nhiều trình đọc tin không dùng favicon.svg, cứ tự xin /favicon.ico ở gốc trang.
    return send_from_directory(app.static_folder, "favicon.ico", mimetype="image/x-icon")


@app.get("/robots.txt")
def robots():
    body = f"User-agent: *\nDisallow: /admin\nSitemap: {SITE_URL}/sitemap.xml\n"
    return Response(body, content_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml")
def sitemap():
    db = get_db()
    pages = [
        "home", "now", "reading", "guestbook", "contact", "server_page", "privacy", "terms",
        "pages_index", "on_this_day", "design_archive", "market_page", "en_home", "year_page",
        "diary_page", "macro_page", "lich_page", "embed_page", "phan_ung_page", "asean_page", "on_thi_page",
        "on_thi_ielts", "on_thi_cfa", "choi_page", "doan_chu_page", "doan_vni_page", "danh_bai_page", "thoi_gian_page",
        "thong_doc_page", "go_phim_page", "tet_page", "san_ao_page",
    ]
    pages.append("tuong_pixel_page")
    pages.append("stock_screen")
    pages.append("mo_hinh_page")
    pages.append("hop_thu_page")
    pages.append("lich_am_page")
    pages.append("bau_troi_page")
    pages.append("visitor_map")
    if has_places():
        pages.append("places_page")
    if load_feeds():
        pages.append("sources_page")
    if has_rows(lich_su_view.TABLE):
        pages.append("market_history_page")
    if has_analysis():
        pages.append("phan_tich_page")
    if has_glossary():
        pages.append("glossary_page")
    if ve_re.available():
        pages.append("ve_re_page")
    if google_ve.enabled():
        pages.append("tim_ve_page")
    if has_notebook():
        pages.append("notebook")
    if birth_year():
        pages.append("weeks_page")
    if has_public_files():
        pages.append("library_page")
    # Bản tiếng Anh của CV và Nghiên cứu (cho hồ sơ du học) cũng là trang công khai, có link hreflang từ bản tiếng Việt.
    for table, endpoint in (("cv_entries", "cv_page"), ("cv_entries", "en_cv"), ("papers", "en_research"),
                            ("paper_trades", "portfolio_page"),
                            ("applications", "du_hoc_page")):
        if has_rows(table):
            pages.append(endpoint)
    for table, endpoint in (
        ("books", "books_page"), ("predictions", "predictions_page"),
        ("questions", "questions_page"), ("papers", "research_page"), ("garden_notes", "garden_page"),
        ("uses_items", "uses_page"),
    ):
        if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            pages.append(endpoint)
    links = [absolute_url(page) for page in pages] + [
        absolute_url("garden_note", slug=row["slug"]) for row in db.execute("SELECT slug FROM garden_notes")
    ]
    urls = "".join(f"<url><loc>{escape(link)}</loc></url>" for link in links)
    # Bài phân tích có ngày sửa gần nhất (cap_nhat, không có thì ngày đăng), cả bản tiếng Việt và tiếng Anh.
    urls += "".join(
        f"<url><loc>{escape(absolute_url('phan_tich_post', slug=post['slug']))}</loc>"
        f"<lastmod>{post['last_change'].isoformat()}</lastmod></url>"
        for post in phan_tich.posts()
    )
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    )
    return Response(body, content_type="application/xml; charset=utf-8")


def feed_entries(db):
    entries = []
    for row in latest(db, "predictions", FEED_ITEMS):
        verdict = "" if row["outcome"] is None else ("Kết quả: đúng. " if row["outcome"] else "Kết quả: sai. ")
        entries.append({
            "id": f"prediction-{row['id']}", "title": f"Dự đoán: {row['claim']}",
            "link": absolute_url("predictions_page", _anchor=f"d{row['id']}"),
            "body": f"{verdict}Độ tin {row['confidence']}%, hạn {vn_date(row['due_on'])}. {row['review']}".strip(),
            "updated": row["resolved_at"] or row["created_at"],
        })
    for row in latest(db, "questions", FEED_ITEMS):
        entries.append({
            "id": f"question-{row['id']}", "title": f"Câu hỏi: {row['body']}",
            "link": absolute_url("questions_page", _anchor=f"q{row['id']}"),
            "body": row["note"] or row["body"], "updated": row["created_at"],
        })
    for row in db.execute("SELECT * FROM garden_notes ORDER BY updated_at DESC LIMIT ?", (FEED_ITEMS,)):
        entries.append({
            "id": f"garden-{row['id']}", "title": f"Vườn ghi chú: {row['title']}",
            "link": absolute_url("garden_note", slug=row["slug"]),
            "body": f"[{garden.STAGES[row['stage']]}] {garden.plain_text(row['body'])}",
            "updated": row["updated_at"],
        })
    entries.sort(key=lambda entry: entry["updated"], reverse=True)
    return entries[:FEED_ITEMS]


@app.get("/feed.xml")
def feed():
    entries = feed_entries(get_db())
    # Chưa có bài nào thì dùng ngày trang lên mạng, để máy đọc tin không tưởng trang có gì mới.
    updated = entries[0]["updated"] if entries else f"{SITE_LAUNCH.isoformat()}T00:00:00+00:00"
    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="vi">',
        "<title>Ghi chép của Hoàng Phúc</title>",
        f"<id>{SITE_URL}/</id>",
        f"<link rel=\"self\" href={quoteattr(SITE_URL + '/feed.xml')}/>",
        f"<link href={quoteattr(SITE_URL + '/')}/>",
        f"<updated>{escape(updated)}</updated>",
        "<author><name>Hoàng Phúc</name></author>",
    ]
    for entry in entries:
        parts.append(
            "<entry>"
            f"<title>{escape(entry['title'])}</title>"
            f"<id>tag:hoangphucle.com,2026:{entry['id']}</id>"
            f"<link href={quoteattr(entry['link'])}/>"
            f"<updated>{escape(entry['updated'])}</updated>"
            f"<content type=\"text\">{escape(entry['body'])}</content>"
            "</entry>"
        )
    parts.append("</feed>")
    return Response("".join(parts), content_type="application/atom+xml; charset=utf-8")
