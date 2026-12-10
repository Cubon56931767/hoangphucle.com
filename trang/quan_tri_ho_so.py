"""Quản trị: Hồ sơ (liên hệ, mạng xã hội, nghiên cứu, mốc đời, chân dung, tài khoản app, webring), CV và hồ sơ du học."""
import re
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

import dich_vu
import prices
import public_profiles
import tro_ly
from app import (
    APPROVED_SHOWN, APP_ACCOUNTS, CV_SECTIONS, SOCIAL, USES_NAME_MAX, USES_NOTE_MAX, USES_SECTION_MAX, admin_required, app,
    birth_year, clean_line, clean_text, get_db, get_setting, latest, library_row, safe_web_link, set_setting, social_of,
    today_vn, too_long, utc_now, vn30_codes,
)


PAPER_TITLE_MAX = 300
PAPER_ROLE_MAX = 200
PAPER_SUMMARY_MAX = 2000
LINK_LABEL_MAX = 40
EMAIL_MAX = 254
EMAIL_SHAPE = re.compile(r"[^\s@:/]+@[^\s@:/]+\.[^\s@:/]+")
MARK_LABEL_MAX = 80
# Chân dung do trình duyệt vẽ từ ảnh, máy chủ chỉ nhận chữ. Đúng bộ ký tự này thì không thể chứa nội dung gì khác.
AVATAR_CHARS = frozenset(" .:-=+*#%@\n")
AVATAR_MAX_COLS = 64
AVATAR_MAX_ROWS = 40
WEBRING_NAME_MAX = 60
APP_TEXT_MAX = 150
CV_TITLE_MAX = 150
CV_ORG_MAX = 150
CV_PERIOD_MAX = 60
CV_DETAIL_MAX = 1000
APP_LABELS = {"duolingo": "tên tài khoản Duolingo", "youtube": "link danh sách phát YouTube"}


# --- Quản trị: Hồ sơ ---


def back_to_profile(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_profile"))



@app.get("/admin/ho-so")
@admin_required
def admin_profile():
    db = get_db()
    return render_template(
        "admin_profile.html",
        contact_links=db.execute("SELECT * FROM contact_links ORDER BY id").fetchall(),
        social={social_of(row["url"]): row["url"] for row in db.execute("SELECT url FROM contact_links")},
        social_names={key: label for key, (label, _) in SOCIAL.items()},
        papers=latest(db, "papers", APPROVED_SHOWN),
        marks=db.execute("SELECT * FROM life_marks ORDER BY on_date, id").fetchall(),
        born=birth_year(),
        uses=get_db().execute("SELECT * FROM uses_items ORDER BY section, id").fetchall(),
        ring={key: get_setting(f"webring_{key}") for key in ("name", "home", "prev", "next")},
        vn30=" ".join(vn30_codes()),
        vn30_custom=bool(get_setting("vn30_codes")),
        app_accounts={kind: get_setting(key) for kind, key in APP_ACCOUNTS.items()},
        avatar=get_setting("avatar"),
        telegram_on=dich_vu.telegram_client.enabled,
        limits={
            "label": LINK_LABEL_MAX, "paper_title": PAPER_TITLE_MAX, "paper_role": PAPER_ROLE_MAX,
            "paper_summary": PAPER_SUMMARY_MAX, "mark": MARK_LABEL_MAX,
            "uses_section": USES_SECTION_MAX, "uses_name": USES_NAME_MAX, "uses_note": USES_NOTE_MAX,
            "webring": WEBRING_NAME_MAX,
        },
    )


def safe_contact_link(value):
    """Nhận link http, https, hoặc email. Email gõ trần thì tự thêm mailto: (mở app thư)."""
    if len(value) <= EMAIL_MAX:
        address = value[7:] if value.lower().startswith("mailto:") else value
        if EMAIL_SHAPE.fullmatch(address):
            return f"mailto:{address}"
    return safe_web_link(value)


@app.post("/admin/lien-he")
@admin_required
def admin_add_contact_link():
    label = clean_line(request.form.get("label", ""))
    url = safe_contact_link(request.form.get("url", "").strip())
    if not label or too_long((label, LINK_LABEL_MAX)) or not url:
        return back_to_profile("Cần có tên, và địa chỉ phải là link http, https hoặc email. Chưa lưu gì cả.", "error")
    get_db().execute("INSERT INTO contact_links (label, url) VALUES (?, ?)", (label, url))
    return back_to_profile("Đã thêm vào trang Liên hệ.")


@app.post("/admin/mang-xa-hoi")
@admin_required
def admin_save_social():
    """Dán link Facebook, GitHub, LinkedIn. Ô để trống thì bỏ nút của mạng đó."""
    db = get_db()
    existing = {social_of(row["url"]): row["id"] for row in db.execute("SELECT id, url FROM contact_links")}
    changes = []
    for key, (label, domains) in SOCIAL.items():
        value = request.form.get(key, "").strip()
        if value and not value.startswith(("http://", "https://")):
            value = "https://" + value
        value = value.replace("http://", "https://", 1)
        if value and (social_of(value) != key or not safe_web_link(value) or len(value) > 300):
            return back_to_profile(f"Link {label} phải là địa chỉ trên {domains[0]}. Chưa lưu gì cả.", "error")
        changes.append((key, label, value))
    for key, label, value in changes:
        if key in existing:
            db.execute("DELETE FROM contact_links WHERE id = ?", (existing[key],))
        if value:
            db.execute("INSERT INTO contact_links (label, url) VALUES (?, ?)", (label, value))
    return back_to_profile("Đã lưu các nút mạng xã hội. Chúng hiện ở trang Liên hệ, nút góc màn hình và trang CV.")


@app.post("/admin/nghien-cuu")
@admin_required
def admin_add_paper():
    title = clean_line(request.form.get("title", ""))
    role = clean_line(request.form.get("role", ""))
    summary = clean_text(request.form.get("summary", ""))
    raw_link = request.form.get("link", "").strip()
    link = safe_web_link(raw_link)
    if not title or too_long((title, PAPER_TITLE_MAX), (role, PAPER_ROLE_MAX), (summary, PAPER_SUMMARY_MAX)):
        return back_to_profile("Cần có tên bài, và không ô nào quá dài. Chưa lưu gì cả.", "error")
    if raw_link and not link:
        return back_to_profile("Link phải bắt đầu bằng http hoặc https. Chưa lưu gì cả.", "error")
    get_db().execute(
        "INSERT INTO papers (title, role, summary, link, created_at) VALUES (?, ?, ?, ?, ?)",
        (title, role, summary, link, utc_now()),
    )
    return back_to_profile("Đã đăng lên trang Nghiên cứu.")


@app.post("/admin/nghien-cuu/<int:paper_id>/tieng-anh")
@admin_required
def admin_paper_english(paper_id):
    title = clean_line(request.form.get("title_en", ""))
    role = clean_line(request.form.get("role_en", ""))
    summary = clean_text(request.form.get("summary_en", ""))
    if too_long((title, PAPER_TITLE_MAX), (role, PAPER_ROLE_MAX), (summary, PAPER_SUMMARY_MAX)):
        return back_to_profile("Có ô dài quá. Chưa lưu gì cả.", "error")
    get_db().execute("UPDATE papers SET title_en = ?, role_en = ?, summary_en = ? WHERE id = ?",
                     (title, role, summary, paper_id))
    return back_to_profile("Đã lưu bản tiếng Anh cho bài nghiên cứu.")


@app.post("/admin/nam-sinh")
@admin_required
def admin_birth_year():
    value = request.form.get("birth_year", "").strip()
    if not value:
        set_setting("birth_year", "")
        return back_to_profile("Đã bỏ năm sinh. Trang Đời theo tuần đã ẩn.")
    if not re.fullmatch(r"[0-9]{4}", value) or not 1900 <= int(value) <= today_vn().year:
        return back_to_profile("Năm sinh chưa đúng. Chưa lưu gì cả.", "error")
    set_setting("birth_year", value)
    return back_to_profile("Đã lưu năm sinh. Trang Đời theo tuần đang công khai.")


@app.post("/admin/moc-doi")
@admin_required
def admin_add_life_mark():
    label = clean_line(request.form.get("label", ""))
    try:
        on_date = date.fromisoformat(request.form.get("on_date", "").strip())
    except ValueError:
        return back_to_profile("Ngày chưa đúng. Chưa lưu gì cả.", "error")
    if not label or too_long((label, MARK_LABEL_MAX)):
        return back_to_profile("Cần có tên mốc, và không quá dài. Chưa lưu gì cả.", "error")
    get_db().execute("INSERT INTO life_marks (on_date, label) VALUES (?, ?)", (on_date.isoformat(), label))
    return back_to_profile("Đã thêm mốc.")


def clean_avatar(text):
    """Chỉ nhận đúng bộ ký tự do trình duyệt vẽ ra, trong khổ cho phép. Sai thì trả về chuỗi rỗng."""
    text = text.replace("\r\n", "\n").rstrip("\n")
    lines = text.split("\n")
    if not text.strip() or len(lines) > AVATAR_MAX_ROWS or max(map(len, lines)) > AVATAR_MAX_COLS:
        return ""
    return text if AVATAR_CHARS.issuperset(text) else ""


@app.post("/admin/chan-dung")
@admin_required
def admin_save_avatar():
    if request.form.get("xoa"):
        set_setting("avatar", "")
        return back_to_profile("Đã xoá chân dung.")
    avatar = clean_avatar(request.form.get("avatar", ""))
    if not avatar:
        return back_to_profile("Chưa có chân dung hợp lệ. Bạn chọn ảnh rồi lưu lại nhé.", "error")
    set_setting("avatar", avatar)
    return back_to_profile("Đã lưu chân dung. Gõ cat avatar.txt ở trang chủ để xem.")


# --- Quản trị: CV ---


@app.get("/admin/cv")
@admin_required
def admin_cv():
    db = get_db()
    return render_template(
        "admin_cv.html",
        entries=db.execute("SELECT * FROM cv_entries ORDER BY section, position, id").fetchall(),
        sections=CV_SECTIONS,
        files=[library_row(row) for row in db.execute("SELECT * FROM library_files ORDER BY created_at DESC")],
        chosen=get_setting("cv_file"),
        limits={"title": CV_TITLE_MAX, "org": CV_ORG_MAX, "period": CV_PERIOD_MAX, "detail": CV_DETAIL_MAX},
    )


def back_to_cv(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_cv"))


@app.post("/admin/cv")
@admin_required
def admin_add_cv():
    section = request.form.get("section")
    title = clean_line(request.form.get("title", ""))
    org = clean_line(request.form.get("org", ""))
    period = clean_line(request.form.get("period", ""))
    detail = clean_text(request.form.get("detail", ""))
    english = {key: clean_line(request.form.get(key, "")) for key in ("title_en", "org_en", "period_en")}
    english["detail_en"] = clean_text(request.form.get("detail_en", ""))
    position = request.form.get("position", "0").strip()
    entry_id = request.form.get("entry_id", "").strip()
    if section not in CV_SECTIONS or not title or not re.fullmatch(r"-?[0-9]{1,3}", position or "0"):
        return back_to_cv("Cần chọn mục, có tên, và thứ tự là số. Chưa lưu gì cả.", "error")
    if too_long((title, CV_TITLE_MAX), (org, CV_ORG_MAX), (period, CV_PERIOD_MAX), (detail, CV_DETAIL_MAX),
                (english["title_en"], CV_TITLE_MAX), (english["org_en"], CV_ORG_MAX),
                (english["period_en"], CV_PERIOD_MAX), (english["detail_en"], CV_DETAIL_MAX)):
        return back_to_cv("Có ô dài quá. Chưa lưu gì cả.", "error")
    values = (section, title, org, period, detail, int(position or 0), english["title_en"], english["org_en"],
              english["period_en"], english["detail_en"])
    if entry_id.isdigit():
        get_db().execute(
            "UPDATE cv_entries SET section = ?, title = ?, org = ?, period = ?, detail = ?, position = ?, "
            "title_en = ?, org_en = ?, period_en = ?, detail_en = ? WHERE id = ?", values + (int(entry_id),),
        )
        return back_to_cv("Đã lưu thay đổi.")
    get_db().execute(
        "INSERT INTO cv_entries (section, title, org, period, detail, position, title_en, org_en, period_en, detail_en) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values,
    )
    return back_to_cv("Đã thêm vào CV.")


@app.post("/admin/cv/file")
@admin_required
def admin_cv_file():
    token = request.form.get("token", "")
    if token and not get_db().execute("SELECT 1 FROM library_files WHERE token = ?", (token,)).fetchone():
        return back_to_cv("Không tìm thấy file này trong Thư viện.", "error")
    set_setting("cv_file", token)
    return back_to_cv("Đã lưu file CV." if token else "Đã bỏ nút tải CV.")


@app.get("/admin/du-hoc")
@admin_required
def admin_applications():
    db = get_db()
    apps = []
    for row in db.execute("SELECT * FROM applications ORDER BY deadline IS NULL, deadline, id"):
        items = db.execute("SELECT * FROM app_items WHERE app_id = ? ORDER BY done, id", (row["id"],)).fetchall()
        left = (date.fromisoformat(row["deadline"]) - today_vn()).days if row["deadline"] else None
        apps.append({**dict(row), "items": items, "left": left})
    return render_template("admin_applications.html", apps=apps, statuses=tro_ly.APP_STATUSES, text_max=APP_TEXT_MAX,
                           telegram_on=dich_vu.telegram_client.enabled)


def back_to_apps(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_applications"))


@app.post("/admin/du-hoc")
@admin_required
def admin_save_application():
    school = clean_line(request.form.get("school", ""))
    program = clean_line(request.form.get("program", ""))
    status = request.form.get("status", "chuan-bi")
    note = clean_text(request.form.get("note", ""))
    scholarship = clean_line(request.form.get("scholarship", ""))
    shown = int(request.form.get("hien") == "1")
    raw_link = request.form.get("link", "").strip()
    link = safe_web_link(raw_link)
    raw_deadline = request.form.get("deadline", "").strip()
    app_id = request.form.get("app_id", "").strip()
    try:
        deadline = date.fromisoformat(raw_deadline).isoformat() if raw_deadline else None
    except ValueError:
        return back_to_apps("Hạn nộp chưa đúng. Chưa lưu gì cả.", "error")
    if not school or status not in tro_ly.APP_STATUSES or (raw_link and not link):
        return back_to_apps("Cần có tên trường, trạng thái hợp lệ, link http hoặc https. Chưa lưu gì cả.", "error")
    if too_long((school, APP_TEXT_MAX), (program, APP_TEXT_MAX), (scholarship, APP_TEXT_MAX), (note, 1000)):
        return back_to_apps("Có ô dài quá. Chưa lưu gì cả.", "error")
    db = get_db()
    if app_id.isdigit():
        db.execute("UPDATE applications SET school = ?, program = ?, deadline = ?, status = ?, link = ?, note = ?, "
                   "scholarship = ?, hien = ? WHERE id = ?",
                   (school, program, deadline, status, link or "", note, scholarship, shown, int(app_id)))
        return back_to_apps("Đã lưu thay đổi.")
    db.execute("INSERT INTO applications (school, program, deadline, status, link, note, scholarship, hien, created_at) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (school, program, deadline, status, link or "", note, scholarship, shown, utc_now()))
    return back_to_apps("Đã thêm trường.")


@app.post("/admin/du-hoc/<int:app_id>/giay-to")
@admin_required
def admin_app_item(app_id):
    db = get_db()
    action = request.form.get("doi")
    if action == "them":
        text = clean_line(request.form.get("text", ""))
        if not text or too_long((text, APP_TEXT_MAX)):
            return back_to_apps("Tên giấy tờ trống hoặc dài quá.", "error")
        db.execute("INSERT INTO app_items (app_id, text) VALUES (?, ?)", (app_id, text))
    elif action in ("xong", "chua", "xoa"):
        item_id = int(request.form.get("item_id", "0") or 0)
        if action == "xoa":
            db.execute("DELETE FROM app_items WHERE id = ? AND app_id = ?", (item_id, app_id))
        else:
            db.execute("UPDATE app_items SET done = ? WHERE id = ? AND app_id = ?", (int(action == "xong"), item_id, app_id))
    else:
        abort(400)
    return back_to_apps("Đã cập nhật giấy tờ.")


@app.post("/admin/du-hoc/<int:app_id>/xoa")
@admin_required
def admin_delete_application(app_id):
    db = get_db()
    db.execute("DELETE FROM app_items WHERE app_id = ?", (app_id,))
    db.execute("DELETE FROM applications WHERE id = ?", (app_id,))
    return back_to_apps("Đã xoá trường.")


@app.post("/admin/tai-khoan-app")
@admin_required
def admin_save_app_accounts():
    """Tên tài khoản Duolingo và link danh sách phát YouTube công khai. Ô để trống thì ẩn ô đó ở trang chủ."""
    accounts = {}
    for kind in APP_ACCOUNTS:
        raw = request.form.get(kind, "").strip()
        accounts[kind] = public_profiles.clean_account(kind, raw)
        if raw and not accounts[kind]:
            return back_to_profile(f"Ô {APP_LABELS[kind]} không đúng dạng. Chưa lưu gì cả.", "error")
    for kind, account in accounts.items():
        set_setting(APP_ACCOUNTS[kind], account)
        # Hỏi luôn ở nền, để lúc mở trang chủ đã có số.
        public_profiles.lookup(kind, account)
    return back_to_profile("Đã lưu. Các ô này hiện ở trang chủ và trang Đang diễn ra khi lấy được số liệu.")


@app.post("/admin/webring")
@admin_required
def admin_save_webring():
    name = clean_line(request.form.get("name", ""))
    links = {key: request.form.get(key, "").strip() for key in ("home", "prev", "next")}
    if not name and not any(links.values()):
        for key in ("name", "home", "prev", "next"):
            set_setting(f"webring_{key}", "")
        return back_to_profile("Đã bỏ webring khỏi chân trang.")
    checked = {key: safe_web_link(value) for key, value in links.items()}
    if not name or too_long((name, WEBRING_NAME_MAX)) or not checked["home"] or any(
        value and not checked[key] for key, value in links.items()
    ):
        return back_to_profile("Cần có tên webring và link trang chủ của nó. Mọi link phải là http hoặc https.", "error")
    set_setting("webring_name", name)
    for key, value in checked.items():
        set_setting(f"webring_{key}", value or "")
    return back_to_profile("Đã lưu webring. Nó hiện ở chân trang.")


# --- Quản trị: Mình dùng gì và rổ VN30 (form ở trang Hồ sơ) ---


@app.post("/admin/dung-gi")
@admin_required
def admin_add_uses():
    section = clean_line(request.form.get("section", ""))
    name = clean_line(request.form.get("name", ""))
    note = clean_text(request.form.get("note", ""))
    raw_link = request.form.get("link", "").strip()
    link = safe_web_link(raw_link)
    if not section or not name or too_long((section, USES_SECTION_MAX), (name, USES_NAME_MAX), (note, USES_NOTE_MAX)):
        return back_to_profile("Cần có nhóm và tên món, và không ô nào quá dài. Chưa lưu gì cả.", "error")
    if raw_link and not link:
        return back_to_profile("Link phải bắt đầu bằng http hoặc https. Chưa lưu gì cả.", "error")
    get_db().execute(
        "INSERT INTO uses_items (section, name, note, link) VALUES (?, ?, ?, ?)", (section, name, note, link)
    )
    return back_to_profile("Đã thêm vào trang Mình dùng gì.")


@app.post("/admin/vn30")
@admin_required
def admin_save_vn30():
    text = request.form.get("codes", "")
    if not text.strip():
        set_setting("vn30_codes", "")
        return back_to_profile("Đã quay về danh sách VN30 mặc định.")
    codes = prices.clean_codes(text)
    if not codes:
        return back_to_profile(
            f"Mỗi mã gồm 3 chữ hoặc số, cách nhau bằng dấu phẩy hoặc dấu cách, tối đa {prices.VN30_SIZE_MAX} mã. Chưa lưu gì cả.",
            "error",
        )
    set_setting("vn30_codes", " ".join(codes))
    return back_to_profile(f"Đã lưu {len(codes)} mã cho bảng VN30.")
