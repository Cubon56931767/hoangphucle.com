"""Hồ sơ công khai: CV, bản tiếng Anh (cho hồ sơ du học) và trang tổng kết năm."""
from datetime import datetime, timedelta

from flask import abort, render_template, url_for

import prices
from app import (
    APPROVED_SHOWN, CV_SECTIONS, ENROLMENT, GRADUATION, SITE_LAUNCH, TIMEZONE, app, corner_links, get_db, get_setting,
    has_rows, latest, library_row, today_vn,
)


# --- CV ---


def cv_sections(db):
    rows = db.execute("SELECT * FROM cv_entries ORDER BY position, id").fetchall()
    grouped = {name: [] for name in CV_SECTIONS}
    for row in rows:
        grouped.setdefault(row["section"], []).append(row)
    return {name: items for name, items in grouped.items() if items}


def cv_file():
    token = get_setting("cv_file")
    if not token:
        return None
    row = get_db().execute("SELECT * FROM library_files WHERE token = ?", (token,)).fetchone()
    return library_row(row) if row else None


@app.get("/cv")
def cv_page():
    # Tên biến không được là "links": base.html đã dùng tên đó cho menu.
    return render_template("cv.html", sections=cv_sections(get_db()), cv_file=cv_file(), cv_links=corner_links(),
                           alternate=url_for("en_cv"))


# --- Du học: trường đã nộp và kết quả (dữ liệu từ /admin/du-hoc) ---

# Tên trạng thái cho khách. Trường hỏi thêm giấy tờ vẫn là đang xét; hồ sơ còn chuẩn bị thì không hiện.
DU_HOC_LABELS = {
    "trung-tuyen": "Trúng tuyển", "offer-dk": "Offer có điều kiện", "phong-van": "Phỏng vấn",
    "da-nop": "Đang xét", "bo-sung": "Đang xét", "tu-choi": "Không đậu", "rut": "Đã rút",
}
DU_HOC_ORDER = ("trung-tuyen", "offer-dk", "phong-van", "da-nop", "bo-sung", "tu-choi", "rut")


def du_hoc_rows(db):
    rows = db.execute("SELECT school, program, status, scholarship FROM applications WHERE hien = 1 AND status != 'chuan-bi' "
                      "ORDER BY id").fetchall()
    rows = [row for row in rows if row["status"] in DU_HOC_LABELS]
    return sorted(rows, key=lambda row: DU_HOC_ORDER.index(row["status"]))


@app.get("/du-hoc")
def du_hoc_page():
    rows = du_hoc_rows(get_db())
    offers = sum(row["status"] in ("trung-tuyen", "offer-dk") for row in rows)
    waiting = sum(row["status"] in ("da-nop", "bo-sung", "phong-van") for row in rows)
    return render_template("du_hoc.html", rows=rows, labels=DU_HOC_LABELS,
                           counts={"total": len(rows), "offers": offers, "waiting": waiting}, enrol=ENROLMENT)


# --- Bản tiếng Anh (cho hồ sơ du học) ---

CV_SECTIONS_EN = {
    "Học vấn": "Education", "Kinh nghiệm": "Experience", "Nghiên cứu": "Research", "Hoạt động": "Activities",
    "Giải thưởng": "Awards", "Chứng chỉ": "Certifications", "Kỹ năng": "Skills",
}


def countdown_en(year, month, today):
    months = (year - today.year) * 12 + month - today.month
    if months < 0:
        return ""
    if months == 0:
        return "this month"
    return f"about {months} month{'s' if months != 1 else ''} to go"


@app.get("/en")
def en_home():
    today = today_vn()
    # Không đặt tên biến là links: base.html dùng links cho thanh điều hướng và ghi đè lên nó.
    return render_template(
        "en_home.html", lang="en", alternate=url_for("home"), contact_links=corner_links(),
        has_papers=has_rows("papers"), has_cv=has_rows("cv_entries"),
        countdown={"graduate": countdown_en(*GRADUATION, today), "enrol": countdown_en(*ENROLMENT, today)},
    )


@app.get("/en/cv")
def en_cv():
    return render_template(
        "en_cv.html", lang="en", alternate=url_for("cv_page"), sections=cv_sections(get_db()),
        names=CV_SECTIONS_EN, cv_file=cv_file(), cv_links=corner_links(),
    )


@app.get("/en/research")
def en_research():
    return render_template(
        "en_research.html", lang="en", alternate=url_for("research_page"),
        papers=latest(get_db(), "papers", APPROVED_SHOWN),
    )


# --- Tổng kết năm (học từ Spotify Wrapped) ---


def local_day(value):
    return datetime.fromisoformat(value).astimezone(TIMEZONE).date()


def year_review(db, year):
    """Những con số của một năm, chỉ từ phần đã công khai. Không có chi tiêu hay gì riêng tư."""
    def in_year(rows, column="created_at"):
        return [row for row in rows if row[column] and local_day(row[column]).year == year]

    garden_rows = in_year(db.execute("SELECT * FROM garden_notes").fetchall())
    books = in_year(db.execute("SELECT * FROM books").fetchall())
    questions = in_year(db.execute("SELECT * FROM questions").fetchall())
    resolved = [row for row in db.execute("SELECT * FROM predictions WHERE resolved_at IS NOT NULL")
                if local_day(row["resolved_at"]).year == year]
    messages = in_year(db.execute("SELECT created_at FROM messages WHERE status = 'approved' AND open_on <= ?",
                                  (today_vn().isoformat(),)).fetchall())
    views = db.execute("SELECT COALESCE(SUM(views), 0) FROM page_views WHERE day LIKE ?", (f"{year}-%",)).fetchone()[0]

    # Ngày có viết (Vườn ghi chú): tháng viết nhiều nhất, chuỗi ngày liên tiếp dài nhất.
    days = sorted({local_day(row["created_at"]) for row in garden_rows})
    months = {}
    for row in garden_rows:
        month = local_day(row["created_at"]).month
        months[month] = months.get(month, 0) + 1
    busiest = max(months.items(), key=lambda pair: pair[1]) if months else None
    streak = best = 0
    previous = None
    for day in days:
        streak = streak + 1 if previous and day - previous == timedelta(days=1) else 1
        best = max(best, streak)
        previous = day

    top_book = max((row for row in books if row["score"] is not None), key=lambda row: row["score"], default=None)
    hits = sum(row["outcome"] for row in resolved)
    daily = db.execute("SELECT * FROM portfolio_daily WHERE day LIKE ? ORDER BY day", (f"{year}-%",)).fetchall()
    market = None
    if len(daily) >= 2:
        market = {
            "mine": (daily[-1]["total"] / daily[0]["total"] - 1) * 100,
            "vn30": (daily[-1]["vn30"] / daily[0]["vn30"] - 1) * 100,
            "days": len(daily),
        }
    return {
        "year": year,
        "garden": len(garden_rows), "books": len(books),
        "questions": len(questions), "messages": len(messages), "views": views,
        "predictions": len(resolved), "hits": hits,
        "accuracy": round(hits / len(resolved) * 100) if resolved else None,
        "writing_days": len(days), "streak": best,
        "busiest": {"month": busiest[0], "count": busiest[1]} if busiest else None,
        "top_book": top_book, "market": market,
        "total": len(garden_rows) + len(books) + len(questions),
    }


@app.get("/nam")
@app.get("/nam/<int:year>")
def year_page(year=None):
    this_year = today_vn().year
    year = year or this_year
    if not SITE_LAUNCH.year <= year <= this_year:
        abort(404)
    return render_template(
        "year.html", data=year_review(get_db(), year), years=list(range(this_year, SITE_LAUNCH.year - 1, -1)),
        signed=prices.signed, this_year=this_year,
    )
