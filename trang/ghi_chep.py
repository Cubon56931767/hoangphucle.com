"""Đời theo tuần, Ghi chép (tủ sách, câu hỏi, dự đoán), Đọc tin, Nguồn tin, Vườn ghi chú và webmention."""
import math
import re
from datetime import date
from urllib.parse import urlsplit
from xml.etree import ElementTree

from flask import Response, abort, flash, redirect, render_template, request, send_from_directory, url_for

import dich_vu
import garden
import market
from app import (
    APPROVED_SHOWN, ENROLMENT, GRADUATION, PUBLIC_READING_PATH, READING_THUMB_NAME, SITE_LAUNCH, app, birth_year, get_db,
    latest, load_books, load_feeds, load_predictions, load_reading, take_slot, today_vn, utc_now, visitor_id,
)


READING_PAGE_SIZE = 30
READING_THUMB_DIR = "public_thumbs"
READING_THUMB_MAX_AGE = 30 * 86400
HUB_ITEMS = 3
# Số hàng của bản đồ đời theo tuần. Chỉ là con số tròn, không phải dự đoán.
LIFE_YEARS = 80
WEEKS_PER_ROW = 52
# Ghi chú mở thành cột bên cạnh: nhúng sẵn tối đa bấy nhiêu ghi chú liên quan vào trang.
STACK_NOTES_MAX = 20
WEBMENTION_LIMITS = ((10, 3600), (30, 86400))
WEBMENTION_PENDING_MAX = 200
VOTE_LIMITS = ((20, 600), (60, 86400))
CALIBRATION_MIN = 5


# --- Đời theo tuần ---


def week_position(day, born):
    """Mỗi hàng là một năm dương lịch, chia 52 ô. Một hai ngày lẻ cuối năm tính vào ô cuối."""
    return day.year - born, min((day.timetuple().tm_yday - 1) // 7, WEEKS_PER_ROW - 1)


def life_marks(db):
    marks = [
        (SITE_LAUNCH, "Trang này lên mạng"),
        (date(*GRADUATION, 1), "Dự kiến tốt nghiệp đại học"),
        (date(*ENROLMENT, 1), "Dự kiến nhập học thạc sĩ"),
    ]
    marks += [(date.fromisoformat(row["on_date"]), row["label"]) for row in db.execute("SELECT * FROM life_marks")]
    return sorted(marks, key=lambda mark: mark[0])


def life_grid(born, today, marks):
    labels = {}
    shown = []
    for day, label in marks:
        place = week_position(day, born)
        if 0 <= place[0] < LIFE_YEARS:
            labels.setdefault(place, []).append(label)
            shown.append({"date": f"{day:%d/%m/%Y}", "label": label})
    now = week_position(today, born)
    rows = []
    for age in range(LIFE_YEARS):
        cells = []
        for week in range(WEEKS_PER_ROW):
            place = (age, week)
            title = ", ".join(labels.get(place, ()))
            if place == now:
                cells.append(("s", f"Tuần này, {title}" if title else "Tuần này"))
            elif title:
                cells.append(("u", title))
            else:
                cells.append(("i" if place < now else "b", ""))
        rows.append({"age": age, "cells": cells})
    total = LIFE_YEARS * WEEKS_PER_ROW
    lived = min(now[0] * WEEKS_PER_ROW + now[1] + 1, total)
    return {
        "rows": rows,
        "marks": shown,
        "lived": f"{lived:,}".replace(",", "."),
        "total": f"{total:,}".replace(",", "."),
        "percent": market.vn_number(lived / total * 100, 1),
    }


@app.get("/doi-theo-tuan")
def weeks_page():
    born = birth_year()
    grid = life_grid(born, today_vn(), life_marks(get_db())) if born else None
    return render_template("weeks.html", grid=grid, life_years=LIFE_YEARS)


# Chủ đề của các báo nước ngoài trong app RSS. Tin của chủ đề này viết bằng tiếng Anh.
WORLD_TOPIC = "Quốc tế"
WORLD_SOURCES_MAX = 8


def world_headlines(items):
    """Tin mới nhất của mỗi báo quốc tế, báo vừa có tin đứng trước."""
    latest_by_source = {}
    for item in items:
        if item["topic"] == WORLD_TOPIC and item["source"] not in latest_by_source:
            latest_by_source[item["source"]] = item
    newest_first = sorted(latest_by_source.values(), key=lambda item: item["sort_key"], reverse=True)
    return newest_first[:WORLD_SOURCES_MAX]


@app.get("/doc-tin")
def reading():
    items, generated_at = load_reading()
    world = world_headlines(items)
    topics = sorted({item["topic"] for item in items if item["topic"]})
    topic = request.args.get("chu-de", "")
    if topic in topics:
        items = [item for item in items if item["topic"] == topic]
    else:
        topic = ""
    pages = max(1, math.ceil(len(items) / READING_PAGE_SIZE))
    try:
        page = int(request.args.get("trang", "1"))
    except ValueError:
        page = 1
    page = min(max(page, 1), pages)
    start = (page - 1) * READING_PAGE_SIZE
    return render_template(
        "reading.html",
        items=items[start : start + READING_PAGE_SIZE],
        page=page,
        pages=pages,
        generated_at=generated_at,
        topics=topics,
        topic=topic,
        page_args={"chu-de": topic} if topic else {},
        world=world if page == 1 and not topic else [],
        world_topic=WORLD_TOPIC,
        quote=dich_vu.market_client.current(),
    )


@app.get("/doc-tin/anh/<name>")
def reading_thumb(name):
    # Chỉ nhận đúng dạng tên do app RSS đặt, nên không thể trỏ ra file nào khác.
    if not READING_THUMB_NAME.fullmatch(name):
        abort(404)
    return send_from_directory(
        PUBLIC_READING_PATH.parent / READING_THUMB_DIR,
        name,
        mimetype="image/jpeg",
        max_age=READING_THUMB_MAX_AGE,
    )


@app.get("/ghi-chep")
def notebook():
    db = get_db()
    open_items, done, score = load_predictions(db)
    reading_now, finished = load_books(db)
    return render_template(
        "notebook.html",
        books=(reading_now + finished)[:HUB_ITEMS],
        predictions=open_items[:HUB_ITEMS],
        score=score,
        has_predictions=bool(open_items or done),
        questions=latest(db, "questions", HUB_ITEMS),
        garden=db.execute("SELECT * FROM garden_notes ORDER BY updated_at DESC, id DESC LIMIT ?", (HUB_ITEMS,)).fetchall(),
        stages=garden.STAGES,
    )


@app.get("/cau-hoi")
def questions_page():
    return render_template("questions.html", questions=latest(get_db(), "questions", APPROVED_SHOWN))


@app.get("/tu-sach")
def books_page():
    reading_now, finished = load_books(get_db())
    return render_template("books.html", reading_now=reading_now, finished=finished)


def brier(pairs):
    """Điểm Brier của các cặp (xác suất 0 đến 1, kết quả 0 hoặc 1)."""
    return sum((prob - outcome) ** 2 for prob, outcome in pairs) / len(pairs)


def prediction_crowd(db, open_items, done, visitor):
    """Gắn phiếu đoán của khách vào từng dự đoán, và so điểm: mình, đám đông khách, và chính người đang xem.
    Phiếu chỉ lưu mã băm của khách (visitor_id), không lưu IP."""
    crowd = {row["prediction_id"]: row for row in db.execute(
        "SELECT prediction_id, COUNT(*) AS voters, AVG(prob) AS mean FROM prediction_votes GROUP BY prediction_id")}
    mine = {row["prediction_id"]: row["prob"] for row in db.execute(
        "SELECT prediction_id, prob FROM prediction_votes WHERE visitor = ?", (visitor,))}
    for item in open_items + done:
        votes = crowd.get(item["id"])
        item["voters"] = votes["voters"] if votes else 0
        item["crowd"] = round(votes["mean"]) if votes else None
        item["mine"] = mine.get(item["id"])
    judged = [item for item in done if item["crowd"] is not None]
    duel = None
    if judged:
        duel = {
            "count": len(judged),
            "owner": market.vn_number(brier([(item["confidence"] / 100, item["outcome"]) for item in judged])),
            "crowd": market.vn_number(brier([(item["crowd"] / 100, item["outcome"]) for item in judged])),
        }
        own = [(item["mine"] / 100, item["outcome"]) for item in judged if item["mine"] is not None]
        duel["you"] = market.vn_number(brier(own)) if own else None
        duel["you_count"] = len(own)
    return duel


def calibration(done):
    """Độ tin có khớp kết quả không: gom các dự đoán đã chấm theo nhóm độ tin, xem mỗi nhóm đúng bao nhiêu phần trăm."""
    if len(done) < CALIBRATION_MIN:
        return None
    rows = []
    for low in range(50, 100, 10):
        group = [item for item in done if low <= item["confidence"] <= low + 9]
        if group:
            hits = sum(item["outcome"] for item in group)
            rows.append({"range": f"{low} đến {low + 9}%", "count": len(group), "hits": hits,
                         "rate": round(hits / len(group) * 100)})
    return rows


@app.get("/du-doan")
def predictions_page():
    db = get_db()
    open_items, done, score = load_predictions(db)
    duel = prediction_crowd(db, open_items, done, visitor_id())
    return render_template("predictions.html", open_items=open_items, done=done, score=score, duel=duel,
                           calibration=calibration(done))


@app.post("/du-doan/<int:prediction_id>/doan")
def prediction_vote(prediction_id):
    """Khách đặt xác suất của mình cho một dự đoán còn mở. Mỗi khách một phiếu, đã gửi thì không sửa, như chủ trang."""
    try:
        prob = int(request.form.get("prob", ""))
    except ValueError:
        prob = 0
    row = get_db().execute("SELECT due_on, outcome FROM predictions WHERE id = ?", (prediction_id,)).fetchone()
    if not row:
        abort(404)
    back = redirect(url_for("predictions_page", _anchor=f"d{prediction_id}"))
    if row["outcome"] is not None or row["due_on"] < today_vn().isoformat():
        flash("Dự đoán này đã tới hạn, không nhận thêm phiếu.", "error")
    elif not 1 <= prob <= 99:
        flash("Xác suất là một số từ 1 đến 99.", "error")
    elif not take_slot("du-doan", VOTE_LIMITS):
        flash("Bạn gửi hơi nhiều rồi. Nghỉ một lát rồi quay lại nhé.", "error")
    else:
        done = get_db().execute(
            "INSERT OR IGNORE INTO prediction_votes (prediction_id, visitor, prob, created_at) VALUES (?, ?, ?, ?)",
            (prediction_id, visitor_id(), prob, utc_now()),
        ).rowcount
        flash("Đã ghi phiếu của bạn. Tới hạn mình chấm thì bạn biết ai đoán sát hơn." if done
              else "Bạn đã đoán câu này rồi, phiếu không sửa được.", "ok" if done else "error")
    return back


@app.get("/nguon-tin")
def sources_page():
    groups = {}
    for feed in load_feeds():
        groups.setdefault(feed["topic"] or "Khác", []).append(feed)
    return render_template("sources.html", groups=groups)


@app.get("/nguon-tin.opml")
def sources_opml():
    root = ElementTree.Element("opml", version="2.0")
    head = ElementTree.SubElement(root, "head")
    ElementTree.SubElement(head, "title").text = "Nguồn tin Hoàng Phúc đọc"
    body = ElementTree.SubElement(root, "body")
    topics = {}
    for feed in load_feeds():
        parent = body
        if feed["topic"]:
            parent = topics.get(feed["topic"])
            if parent is None:
                parent = topics[feed["topic"]] = ElementTree.SubElement(
                    body, "outline", text=feed["topic"], title=feed["topic"]
                )
        attrs = {"type": "rss", "text": feed["title"], "title": feed["title"], "xmlUrl": feed["url"]}
        if feed["site_url"]:
            attrs["htmlUrl"] = feed["site_url"]
        ElementTree.SubElement(parent, "outline", attrs)
    return Response(
        ElementTree.tostring(root, encoding="utf-8", xml_declaration=True),
        content_type="text/x-opml; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nguon-tin-hoangphucle.opml"'},
    )


# --- Vườn ghi chú ---


def garden_index(db):
    """Mọi ghi chú, theo slug, kèm đoạn xem trước. Dùng để dựng link [[...]] giữa các ghi chú."""
    return {
        row["slug"]: {
            "id": row["id"],
            "title": row["title"],
            "body": row["body"],
            "preview": garden.preview(row["body"]),
            "url": url_for("garden_note", slug=row["slug"]),
            # Các ghi chú mà ghi chú này trỏ tới. Tính sẵn một lần, vì dò liên kết ngược phải xét mọi ghi chú.
            "targets": garden.wiki_targets(row["body"]),
        }
        for row in db.execute("SELECT id, slug, title, body FROM garden_notes")
    }


def garden_graph(db, focus=None):
    """Dữ liệu các nốt và đường nối trong Vườn ghi chú để vẽ bản đồ kết nối tương tác."""
    rows = db.execute("SELECT slug, title, body, stage FROM garden_notes ORDER BY updated_at DESC, id DESC").fetchall()
    by_slug = {row["slug"]: row for row in rows}
    edges = []
    seen_edges = set()
    neighbors = {focus} if focus else set()
    for row in rows:
        source = row["slug"]
        for target in sorted(garden.wiki_targets(row["body"])):
            if target in by_slug and target != source:
                pair = tuple(sorted((source, target)))
                if pair not in seen_edges:
                    seen_edges.add(pair)
                    edges.append([source, target])
                if focus and (source == focus or target == focus):
                    neighbors.add(source)
                    neighbors.add(target)
    if focus:
        kept = neighbors if len(neighbors) > 1 else set()
        nodes = [
            {
                "slug": row["slug"],
                "title": row["title"],
                "stage": row["stage"],
                "url": url_for("garden_note", slug=row["slug"]),
                "current": row["slug"] == focus,
            }
            for row in rows if row["slug"] in kept
        ]
        edges = [edge for edge in edges if edge[0] in kept and edge[1] in kept]
    else:
        nodes = [
            {
                "slug": row["slug"],
                "title": row["title"],
                "stage": row["stage"],
                "url": url_for("garden_note", slug=row["slug"]),
                "current": False,
            }
            for row in rows
        ] if len(rows) >= 2 else []
    return {"nodes": nodes, "edges": edges}


@app.get("/vuon")
def garden_page():
    db = get_db()
    notes = db.execute("SELECT * FROM garden_notes ORDER BY updated_at DESC, id DESC").fetchall()
    return render_template(
        "garden.html", notes=notes, stages=garden.STAGES, hints=garden.STAGE_HINTS,
        previews={row["slug"]: garden.preview(row["body"]) for row in notes},
        graph=garden_graph(db),
    )


@app.get("/vuon/<slug>")
def garden_note(slug):
    db = get_db()
    note = db.execute("SELECT * FROM garden_notes WHERE slug = ?", (slug,)).fetchone()
    if not note:
        abort(404)
    index = garden_index(db)
    backlinks = [
        {"slug": key, "title": item["title"], "url": item["url"]}
        for key, item in sorted(index.items(), key=lambda pair: pair[1]["title"])
        if key != slug and slug in item["targets"]
    ]
    pointing_here = {}
    for key, item in index.items():
        for target in item["targets"]:
            pointing_here.setdefault(target, set()).add(key)
    # Ghi chú có liên quan (trỏ tới, hoặc trỏ về) được nhúng sẵn, để màn hình rộng mở thành cột bên cạnh
    # mà không phải tải trang. Đi lan ra tối đa STACK_NOTES_MAX ghi chú.
    stack, queue = [], [slug]
    seen = {slug}
    while queue and len(stack) < STACK_NOTES_MAX:
        current = queue.pop(0)
        neighbours = index[current]["targets"] | pointing_here.get(current, set())
        for key in sorted(neighbours):
            if key in index and key not in seen and len(stack) < STACK_NOTES_MAX:
                seen.add(key)
                stack.append(key)
                queue.append(key)
    stacked = [
        {"slug": key, "title": index[key]["title"], "url": index[key]["url"],
         "html": garden.render(key, index[key]["body"], index)}
        for key in stack
    ]
    body_html, toc, minutes = garden.outline(slug, note["body"], index)
    mentions = db.execute(
        "SELECT * FROM webmentions WHERE note_id = ? AND status = 'approved' ORDER BY created_at",
        (note["id"],),
    ).fetchall()
    return render_template(
        "garden_note.html",
        note=note,
        body=body_html, toc=toc, minutes=minutes,
        stage=garden.STAGES[note["stage"]],
        stage_hint=garden.STAGE_HINTS[note["stage"]],
        backlinks=backlinks,
        stacked=stacked,
        mentions=mentions,
        graph=garden_graph(db, slug),
        host_of=lambda url: urlsplit(url).hostname or url,
    )


@app.post("/webmention")
def receive_webmention():
    """Nhận báo từ trang khác rằng họ đã nhắc tới một bài trong Vườn. Bạn kiểm tra và duyệt trong /admin."""
    source = garden.public_web_url(request.form.get("source", "").strip())
    target = request.form.get("target", "").strip()
    parts = urlsplit(target)
    match = re.fullmatch(r"/vuon/([a-z0-9-]{1,80})/?", parts.path or "")
    if not source or parts.hostname not in ("hoangphucle.com", "www.hoangphucle.com") or not match:
        return Response("Cần source là link http hoặc https, target là một bài trong /vuon.\n", 400,
                        content_type="text/plain; charset=utf-8")
    if urlsplit(source).hostname in ("hoangphucle.com", "www.hoangphucle.com"):
        return Response("Source không được là chính trang này.\n", 400, content_type="text/plain; charset=utf-8")
    db = get_db()
    note = db.execute("SELECT id FROM garden_notes WHERE slug = ?", (match.group(1),)).fetchone()
    if not note:
        return Response("Không có bài này.\n", 400, content_type="text/plain; charset=utf-8")
    if not take_slot("webmention", WEBMENTION_LIMITS):
        abort(429)
    pending = db.execute("SELECT COUNT(*) FROM webmentions WHERE status = 'pending'").fetchone()[0]
    if pending >= WEBMENTION_PENDING_MAX:
        abort(429)
    db.execute(
        "INSERT OR IGNORE INTO webmentions (source, note_id, created_at) VALUES (?, ?, ?)",
        (source, note["id"], utc_now()),
    )
    return Response("Đã nhận. Mình sẽ kiểm tra rồi mới hiện lên trang.\n", 202,
                    content_type="text/plain; charset=utf-8")
