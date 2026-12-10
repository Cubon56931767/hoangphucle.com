"""Thư viện tài liệu: trang công khai, tải file, và trang quản trị tải lên, sửa, bỏ."""
from flask import abort, flash, g, redirect, render_template, request, send_from_directory, url_for

import library
import sao_luu_r2
from app import (
    LIBRARY_DIR, LIBRARY_MAX_BYTES, absolute_url, admin_required, app, clean_line, clean_text, get_db, library_row, take_slot,
    too_long, utc_now,
)


LIBRARY_TITLE_MAX = 150
LIBRARY_NOTE_MAX = 600
DOWNLOAD_LIMITS = ((60, 3600), (300, 86400))


def library_file(token):
    row = get_db().execute("SELECT * FROM library_files WHERE token = ?", (token,)).fetchone()
    if not row or not (LIBRARY_DIR / row["stored"]).is_file():
        abort(404)
    return library_row(row)


@app.get("/thu-vien")
def library_page():
    rows = get_db().execute(
        "SELECT * FROM library_files WHERE visibility = 'public' ORDER BY created_at DESC, id DESC"
    ).fetchall()
    return render_template("library.html", files=[library_row(row) for row in rows])


@app.get("/thu-vien/<token>")
def library_item(token):
    item = library_file(token)
    # Tài liệu chỉ chia sẻ bằng link thì không để Google đưa lên kết quả tìm kiếm.
    g.noindex = item["visibility"] == "link"
    return render_template("library_item.html", item=item)


@app.get("/thu-vien/<token>/tai")
def library_download(token):
    item = library_file(token)
    g.noindex = True
    if not take_slot("tai-tai-lieu", DOWNLOAD_LIMITS):
        abort(429)
    view = request.args.get("xem") == "1" and item["viewable"]
    # Chỉ đếm lượt khi bắt đầu tải từ đầu file, không đếm lại khi trình duyệt tải tiếp đoạn sau.
    range_header = request.headers.get("Range", "")
    if not range_header or range_header.startswith("bytes=0-"):
        get_db().execute("UPDATE library_files SET downloads = downloads + 1 WHERE id = ?", (item["id"],))
    if view:
        g.sandbox = True
    else:
        # Bật R2_THU_VIEN_TAI=1 thì khách tải thẳng từ Cloudflare R2, đỡ tốn mạng nhà. Xem thì vẫn qua trang.
        stored = LIBRARY_DIR / item["stored"]
        url = sao_luu_r2.library_download_url(
            item["stored"], stored.stat().st_size, item["filename"], library.TYPES[item["ext"]][0],
            LIBRARY_DIR.parent / sao_luu_r2.STATE_NAME,
        )
        if url:
            return redirect(url, 302)
    response = send_from_directory(
        LIBRARY_DIR, item["stored"], mimetype=library.TYPES[item["ext"]][0],
        as_attachment=not view, download_name=item["filename"], max_age=0, conditional=True,
    )
    return response


# --- Quản trị: Thư viện ---


def back_to_library(message, category="ok"):
    flash(message, category)
    return redirect(url_for("admin_library"))


@app.get("/admin/thu-vien")
@admin_required
def admin_library():
    rows = get_db().execute("SELECT * FROM library_files ORDER BY created_at DESC, id DESC").fetchall()
    files = [{**library_row(row), "share": absolute_url("library_item", token=row["token"])} for row in rows]
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    return render_template(
        "admin_library.html",
        files=files,
        total=library.human_size(sum(item["size"] for item in files)),
        free=library.human_size(library.shutil.disk_usage(LIBRARY_DIR).free),
        max_size=library.human_size(LIBRARY_MAX_BYTES),
        accept=",".join("." + ext for ext in library.TYPES),
        limits={"title": LIBRARY_TITLE_MAX, "note": LIBRARY_NOTE_MAX},
    )


@app.post("/admin/thu-vien/tai-len")
@admin_required
def admin_upload_library():
    storage = request.files.get("file")
    title = clean_line(request.form.get("title", ""))
    note = clean_text(request.form.get("note", ""))
    visibility = "link" if request.form.get("visibility") == "link" else "public"
    if not storage or not storage.filename:
        return back_to_library("Bạn chưa chọn file.", "error")
    if too_long((title, LIBRARY_TITLE_MAX), (note, LIBRARY_NOTE_MAX)):
        return back_to_library("Tên hoặc ghi chú dài quá. Chưa lưu gì cả.", "error")
    try:
        stored, filename, ext, size, digest = library.save(storage, LIBRARY_DIR, LIBRARY_MAX_BYTES)
    except library.UploadError as error:
        return back_to_library(str(error), "error")
    token = library.new_token()
    get_db().execute(
        "INSERT INTO library_files (token, stored, filename, ext, title, note, size, sha256, visibility, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (token, stored, filename, ext, title or filename.rsplit(".", 1)[0], note, size, digest, visibility, utc_now()),
    )
    where = "Đã đăng lên Thư viện." if visibility == "public" else "Đã lưu. Chỉ người có link mới xem được."
    return back_to_library(f"{where} Link: {absolute_url('library_item', token=token)}")


@app.post("/admin/thu-vien/<int:file_id>/sua")
@admin_required
def admin_change_library(file_id):
    db = get_db()
    row = db.execute("SELECT * FROM library_files WHERE id = ?", (file_id,)).fetchone()
    if not row:
        abort(404)
    if request.form.get("doi") == "link-moi":
        # Link cũ đã gửi cho ai thì hết dùng được.
        db.execute("UPDATE library_files SET token = ? WHERE id = ?", (library.new_token(), file_id))
        return back_to_library("Đã đổi link. Link cũ không mở được nữa.")
    title = clean_line(request.form.get("title", ""))
    note = clean_text(request.form.get("note", ""))
    visibility = "link" if request.form.get("visibility") == "link" else "public"
    if not title or too_long((title, LIBRARY_TITLE_MAX), (note, LIBRARY_NOTE_MAX)):
        return back_to_library("Cần có tên, và không ô nào quá dài. Chưa lưu gì cả.", "error")
    db.execute("UPDATE library_files SET title = ?, note = ?, visibility = ? WHERE id = ?",
               (title, note, visibility, file_id))
    return back_to_library("Đã lưu thay đổi.")


@app.post("/admin/thu-vien/<int:file_id>/bo")
@admin_required
def admin_delete_library(file_id):
    db = get_db()
    row = db.execute("SELECT stored FROM library_files WHERE id = ?", (file_id,)).fetchone()
    if row:
        db.execute("DELETE FROM library_files WHERE id = ?", (file_id,))
        library.remove(LIBRARY_DIR, row["stored"])
    return back_to_library("Đã xoá file khỏi Thư viện và khỏi ổ đĩa.")
