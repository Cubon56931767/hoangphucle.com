"""Trang chủ và các trang công khai chính: Đang diễn ra, Đang nghe, sổ lưu bút, liên hệ, nghiên cứu, riêng tư, ngẫu nhiên,
bảng tin, dòng lệnh, danh mục trang, Dùng gì, Ngày này năm xưa, Lưu trữ giao diện."""
import json
import re
import secrets
from datetime import date, datetime, timedelta

from flask import Response, abort, flash, get_template_attribute, redirect, render_template, request, session, url_for

import am_lich
import ban_chu
import bangtin
import bao
import dich_vu
import dong_lenh
import garden
import phan_tich
import public_profiles
import sao_luu_r2
import server_status
import spotify
import terminal_card
import ve_re
import weather
from app import (
    APPROVED_SHOWN, APP_ACCOUNTS, CHANGELOG, DB_PATH, DESIGNS, ENROLMENT, GRADUATION, MESSAGE_MAX, NAME_MAX, PRIVATE_KEPT_MAX,
    REPLY_TO_MAX, SITE_LAUNCH, SITE_URL, TEXT_PATHS, TIMEZONE, all_pages, app, birth_year, chosen_design, clean_line,
    clean_text, days_online_text, get_db, get_setting, has_analysis, has_link, has_places, has_public_files, has_rows,
    is_terminal_client, latest, link_text, load_now_fields, load_now_history, load_reading, pick_varied_news, public_posts,
    social_of, take_slot, time_ago, today_vn, transaction, utc_now, vn_time,
)


PENDING_MAX = 200
HOME_NOTES = 3
HOME_NEWS = 3
HOME_ANALYSIS = 6
# Mỗi cặp là (số lần tối đa, trong bao nhiêu giây).
GUESTBOOK_LIMITS = ((5, 600), (20, 86400))
THANKS = "Cảm ơn bạn! Lời nhắn sẽ hiện sau khi mình đọc và duyệt."
PRIVATE_MESSAGE_MAX = 2000
PRIVATE_THANKS = "Cảm ơn bạn! Lời nhắn này chỉ mình đọc, không đăng công khai."
GUESTBOOK_REACT_LIMITS = ((15, 600), (60, 86400))
# Thư gửi tương lai: lời nhắn trong Sổ lưu bút có ngày mở, xa nhất ngần này ngày.
LETTER_MAX_DAYS = 5 * 366
# Thời tiết theo vị trí của khách: mỗi lần là một lượt máy chủ hỏi Open-Meteo.
WEATHER_LIMITS = ((10, 600), (40, 86400))
CURRENT_DESIGN = ("2026-studio", "Studio: nền sáng cực quang, kính mờ và nền tối Studio Đêm có bầu trời sao (từ 17/11/2026)")


def validate_entry(name, message):
    errors = []
    if not name:
        errors.append("Bạn nhớ điền tên nhé.")
    elif len(name) > NAME_MAX:
        errors.append(f"Tên dài tối đa {NAME_MAX} ký tự.")
    if not message:
        errors.append("Bạn nhớ viết lời nhắn nhé.")
    elif len(message) > MESSAGE_MAX:
        errors.append(f"Lời nhắn dài tối đa {MESSAGE_MAX} ký tự.")
    # Chỉ dò link khi độ dài đã hợp lệ, để chuỗi quá dài không làm máy phải tính lâu.
    if not errors and (has_link(name) or has_link(message)):
        errors.append("Lời nhắn không được chứa đường link.")
    return errors


@app.get("/")
def home():
    fields, _ = load_now_fields()
    items, _ = load_reading()
    notes = get_db().execute(
        "SELECT id, name, body, created_at, likes FROM messages WHERE status = 'approved' AND open_on <= ? "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        (today_vn().isoformat(), HOME_NOTES),
    ).fetchall()
    news = pick_varied_news(items, HOME_NEWS)
    status = server_status.snapshot()
    quote = dich_vu.market_client.current()
    analysis = home_analysis()
    if is_terminal_client():
        card = terminal_card.render(
            request.headers.get("User-Agent", ""), fields, news, status, quote, posts=analysis[:3]
        )
        pen = ban_chu.Pen(request.headers.get("User-Agent", ""))
        card += "\n" + pen.green("Gõ tiếp") + "\n" + "".join(
            f"  curl hoangphucle.com{path}\n" for path in TEXT_PATHS
            if (path != "/phan-tich" or has_analysis()) and (path != "/ve-re" or ve_re.available())
            and (path != "/noi-da-di" or has_places()))
        return Response(card, content_type="text/plain; charset=utf-8")
    return render_template(
        "home.html",
        alternate=url_for("en_home"),
        tiles=home_tiles(),
        analysis=analysis,
        fields=fields,
        listening=listening_view(fields),
        news=news,
        notes=notes,
        status=status,
        quote=quote,
        weather=weather.current(),
        storm=bao.home_line(),
        app_cards=app_cards(),
        now_time=datetime.now(TIMEZONE).strftime("%H:%M"),
        # Cửa sổ dòng lệnh chạy trong trình duyệt, không gọi được máy chủ, nên số liệu đi kèm trang.
        shell_info={
            "server": status,
            "market": quote,
            "changelog": CHANGELOG[:5],
            "since": milestones(today_vn()),
            "avatar": get_setting("avatar"),
        },
        board=board_items(),
        countdown={
            "graduate": countdown_text(*GRADUATION, today_vn()),
            "enrol": countdown_text(*ENROLMENT, today_vn()),
        },
        lunar=am_lich.home_line(today_vn()),
    )


def countdown_text(year, month, today):
    """Chỉ có tháng chứ không có ngày cụ thể, nên chỉ nói "khoảng". Qua mốc rồi thì không nói gì."""
    months = (year - today.year) * 12 + month - today.month
    if months < 0:
        return ""
    return f"còn khoảng {months} tháng" if months else "trong tháng này"


def milestones(today):
    rows = [["Lên mạng", f"{SITE_LAUNCH:%d/%m/%Y}, đã được {days_online_text(today)}"]]
    for label, (year, month) in (("Tốt nghiệp", GRADUATION), ("Thạc sĩ", ENROLMENT)):
        text = countdown_text(year, month, today)
        if text:
            rows.append([label, f"{month:02d}/{year}, {text}"])
    return rows


def listening_track(fields):
    """Bài đang phát luôn hiện. Bài vừa nghe chỉ hiện khi ô Đang nghe trong /admin để trống."""
    track = dich_vu.spotify_client.current_track()
    typed = next(field["value"] for field in fields if field["key"] == "listening")
    return track if track and (track.get("live") or not typed) else None


def listening_view(fields):
    """Nội dung ô Đang nghe, và một mã để trình duyệt biết khi nào nội dung đó đổi."""
    track = listening_track(fields)
    typed = next(field["value"] for field in fields if field["key"] == "listening")
    if track:
        state = "live" if track.get("live") else "paused" if track.get("paused") else time_ago(track["played_at"])
        key = f"{track['url']}|{state}"
    else:
        key = f"typed|{typed}"
    html = get_template_attribute("_spotify.html", "listening_value")(track, typed)
    return {"track": track, "key": key, "html": html, "live": dich_vu.spotify_client.enabled}


def duolingo_card(data, username):
    card = {"key": "duolingo", "title": "Duolingo", "badge": "", "sub": "",
            "url": public_profiles.profile_url("duolingo", username), "link": "Hồ sơ"}
    if data.get("pending"):
        return {**card, "value": "Đang lấy số liệu...", "pending": True}
    streak, course = data["streak"], data["course"]
    if not streak and not course:
        return None
    if streak:
        card["badge"] = f"{streak} ngày"
        card["value"] = f"Chuỗi {streak} ngày học" + (f" {course}" if course else "")
        card["sub"] = "Hôm nay đã học" if data["last_day"] == today_vn().isoformat() else "Hôm nay chưa học"
    else:
        card["value"] = f"Đang học {course}"
    if data["xp"]:
        card["sub"] = " · ".join(part for part in (card["sub"], f"{data['xp']:,} XP".replace(",", ".")) if part)
    return card


def youtube_card(data, playlist):
    card = {"key": "youtube", "title": "YouTube", "badge": "", "sub": "",
            "url": public_profiles.profile_url("youtube", playlist), "link": "Cả danh sách"}
    if data.get("pending"):
        return {**card, "value": "Đang lấy số liệu...", "pending": True}
    return {**card, "badge": "Vừa lưu", "value": data["video"], "sub": data["channel"],
            "url": data["url"], "link": "Xem video"}


def app_cards(allow_network=True):
    """Ô Duolingo và YouTube. Chỉ có khi chủ trang đã điền tài khoản, và ẩn khi không lấy được số liệu."""
    cards = []
    for kind, build in (("duolingo", duolingo_card), ("youtube", youtube_card)):
        username = get_setting(APP_ACCOUNTS[kind])
        data = public_profiles.lookup(kind, username, allow_network)
        card = build(data, username) if data else None
        if card:
            cards.append(card)
    return cards


@app.get("/dang-dien-ra")
def now():
    fields, updated_at = load_now_fields()
    return render_template(
        "now.html", fields=fields, updated_at=updated_at, listening=listening_view(fields),
        history=load_now_history(get_db(), fields),
        app_cards=[card for card in app_cards() if not card.get("pending")],
    )


@app.get("/dang-nghe.json")
def listening_live():
    """Ô Đang nghe đang mở hỏi địa chỉ này vài giây một lần. Phần HTML dựng bằng đúng khuôn của trang,
    nên chữ đã được escape và luôn có logo, link của Spotify."""
    view = listening_view(load_now_fields()[0])
    payload = {"key": view["key"], "html": str(view["html"]), "playing": bool(view["track"])}
    return Response(json.dumps(payload, ensure_ascii=False), content_type="application/json; charset=utf-8")


@app.get("/song.json")
def status_hub_live():
    """Gộp trạng thái sống cho trang chủ: bài đang nghe, bảng tin, chỉ số thị trường, máy chủ và thời tiết."""
    fields, _ = load_now_fields()
    view = listening_view(fields)
    allow_net = request.args.get("thoi-tiet") == "1"
    if allow_net and (request.args.get("lat") or request.args.get("lon")) and not take_slot("thoi-tiet", WEATHER_LIMITS):
        # Mỗi toạ độ mới là một lần máy chủ hỏi Open-Meteo. Hỏi dồn dập thì chỉ trả số đang có.
        allow_net = False
    payload = {
        "listening": {"key": view["key"], "html": str(view["html"]), "playing": bool(view["track"])},
        "board": {"items": board_items()},
        "market": dich_vu.market_client.current(),
        "server": server_status.snapshot(),
        "weather": weather.current(request.args.get("lat"), request.args.get("lon"), allow_network=allow_net),
        "vn_time": datetime.now(TIMEZONE).strftime("%H:%M"),
        "apps": {
            card["key"]: {key: card[key] for key in ("badge", "value", "sub", "url")}
            for card in app_cards() if not card.get("pending")
        },
    }
    return Response(json.dumps(payload, ensure_ascii=False), content_type="application/json; charset=utf-8")


@app.get("/rieng-tu")
def privacy():
    import du_phong
    import may_du_phong

    return render_template("privacy.html", r2_backup=sao_luu_r2.enabled(), latex_du_phong=du_phong.enabled(),
                           may_du_phong=may_du_phong.sending_enabled())


@app.get("/dieu-khoan")
def terms():
    return render_template("dieu_khoan.html")


@app.get("/nghien-cuu")
def research_page():
    return render_template("research.html", papers=latest(get_db(), "papers", APPROVED_SHOWN),
                           alternate=url_for("en_research"))


def validate_private(name, reply_to, message):
    errors = []
    if not name:
        errors.append("Bạn nhớ điền tên nhé.")
    elif len(name) > NAME_MAX:
        errors.append(f"Tên dài tối đa {NAME_MAX} ký tự.")
    elif has_link(name):
        errors.append("Tên không được chứa đường link.")
    if len(reply_to) > REPLY_TO_MAX:
        errors.append(f"Cách liên hệ lại dài tối đa {REPLY_TO_MAX} ký tự.")
    if not message:
        errors.append("Bạn nhớ viết lời nhắn nhé.")
    elif len(message) > PRIVATE_MESSAGE_MAX:
        errors.append(f"Lời nhắn dài tối đa {PRIVATE_MESSAGE_MAX} ký tự.")
    return errors


def notify_owner():
    """Chỉ báo là có tin mới. Tên và nội dung của khách không gửi đi."""
    if not dich_vu.telegram_client.enabled:
        return
    db = get_db()
    pending = db.execute("SELECT COUNT(*) FROM messages WHERE status = 'pending'").fetchone()[0]
    private = db.execute("SELECT COUNT(*) FROM private_messages").fetchone()[0]
    dich_vu.telegram_client.notify(
        f"Có lời nhắn mới trên hoangphucle.com. Chờ duyệt: {pending}. Lời nhắn riêng đang lưu: {private}. "
        f"Đọc ở {SITE_URL}/admin"
    )


@app.route("/lien-he", methods=["GET", "POST"])
def contact():
    form = {"name": "", "reply_to": "", "message": ""}
    errors = []
    status = 200
    if request.method == "POST":
        form["name"] = clean_line(request.form.get("name", ""))
        form["reply_to"] = clean_line(request.form.get("reply_to", ""))
        form["message"] = re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("message", "")))
        if not take_slot("contact", GUESTBOOK_LIMITS):
            errors.append("Bạn gửi hơi nhiều rồi. Nghỉ một lát rồi quay lại nhé.")
            status = 429
        elif request.form.get("website"):
            # Ô bẫy có chữ thì đó là robot. Vẫn báo thành công để nó không thử cách khác.
            flash(PRIVATE_THANKS, "ok")
            return redirect(url_for("contact"))
        else:
            errors = validate_private(form["name"], form["reply_to"], form["message"])
            if not errors:
                with transaction() as db:
                    kept = db.execute("SELECT COUNT(*) FROM private_messages").fetchone()[0]
                    if kept >= PRIVATE_KEPT_MAX:
                        errors.append("Hộp thư đang đầy. Bạn quay lại sau nhé.")
                    else:
                        db.execute(
                            "INSERT INTO private_messages (name, reply_to, body, created_at) VALUES (?, ?, ?, ?)",
                            (form["name"], form["reply_to"], form["message"], utc_now()),
                        )
            if not errors:
                notify_owner()
                flash(PRIVATE_THANKS, "ok")
                return redirect(url_for("contact"))
            status = 400
    contact_links = [
        {"label": row["label"], "url": row["url"], "text": link_text(row["url"]), "social": social_of(row["url"])}
        for row in get_db().execute("SELECT * FROM contact_links ORDER BY id")
    ]
    return (
        render_template(
            "contact.html", contact_links=contact_links, form=form, errors=errors,
            reply_max=REPLY_TO_MAX, message_max=PRIVATE_MESSAGE_MAX,
        ),
        status,
    )


def home_analysis():
    """Vài bài mới nhất cho trang chủ, lấy đúng danh sách /phan-tich đang hiện (không bao giờ có bản nháp)."""
    return public_posts()[:HOME_ANALYSIS]


@app.get("/ngau-nhien")
def random_page():
    """Đưa khách tới ngẫu nhiên một bài ghi chú, mẩu viết hoặc trang công khai."""
    db = get_db()
    choices = [
        url_for("now"),
        url_for("reading"),
        url_for("market_page"),
        url_for("server_page"),
        url_for("year_page"),
    ]
    for row in db.execute("SELECT slug FROM garden_notes"):
        choices.append(url_for("garden_note", slug=row["slug"]))
    for post in phan_tich.posts():
        choices.append(url_for("phan_tich_post", slug=post["slug"]))
    for table, endpoint, prefix in (
        ("questions", "questions_page", "q"),
        ("predictions", "predictions_page", "d"),
    ):
        for row in db.execute(f"SELECT id FROM {table}"):
            choices.append(url_for(endpoint, _anchor=f"{prefix}{row['id']}"))
    if has_rows("books"):
        choices.append(url_for("books_page"))
    if has_rows("papers"):
        choices.append(url_for("research_page"))
    if has_rows("uses_items"):
        choices.append(url_for("uses_page"))
    if birth_year():
        choices.append(url_for("weeks_page"))
    if has_public_files():
        choices.append(url_for("library_page"))
    response = redirect(secrets.choice(choices))
    response.headers["Cache-Control"] = "no-store"
    return response


def home_tiles():
    """Các ô lớn ở trang chủ, học từ Apple.com: mỗi ô một phần chính của trang.
    Chữ chỉ mô tả tính năng của trang, không phải nội dung riêng của bạn. Phần chưa có nội dung thì không hiện."""
    tiles = []
    if has_analysis():
        tiles.append({"key": "analysis", "eyebrow": "Phân tích", "title": "Vĩ mô và chứng khoán, viết mỗi tuần.",
                      "text": "Bài tuần, cập nhật nhanh và bài kiến thức, có nguồn và số liệu đi kèm.",
                      "links": [("Đọc phân tích", url_for("phan_tich_page")), ("Lịch sự kiện", url_for("lich_page"))]})
    tiles += [{
        "key": "market", "eyebrow": "Thị trường", "title": "VN30, vàng, tỷ giá. Số tự nhảy.",
        "text": "Bảng giá cập nhật 15 giây một lần trong giờ giao dịch.",
        "links": [("Xem bảng giá", url_for("market_page"))]
                 + ([("Danh mục mô phỏng", url_for("portfolio_page"))] if has_rows("paper_trades") else []),
    }]
    tiles.append({"key": "macro", "eyebrow": "Vĩ mô", "title": "Lãi suất, lạm phát, tỷ giá trên một bảng.",
                  "text": "Các mốc vĩ mô sắp tới, thêm vào lịch của bạn được.",
                  "links": [("Mở bảng vĩ mô", url_for("macro_page"))]})
    if has_rows("garden_notes"):
        tiles.append({"key": "garden", "eyebrow": "Vườn ghi chú", "title": "Ghi chú trỏ qua lại nhau.",
                      "text": "Mỗi ghi chú có nhãn độ chín, từ mới gieo tới đã chín.",
                      "links": [("Vào vườn", url_for("garden_page"))]})
    if has_rows("cv_entries"):
        tiles.append({"key": "cv", "eyebrow": "CV", "title": "Học vấn, nghiên cứu, kỹ năng.",
                      "text": "In ra giấy được, có bản tiếng Anh.",
                      "links": [("Xem CV", url_for("cv_page")), ("English", url_for("en_cv"))]})
    if has_public_files():
        tiles.append({"key": "library", "eyebrow": "Thư viện", "title": "Tài liệu mình chia sẻ.",
                      "text": "Xem trong trình duyệt hoặc tải về.",
                      "links": [("Mở thư viện", url_for("library_page"))]})
    tiles.append({"key": "study", "eyebrow": "Ôn thi", "title": "IELTS và CFA Level I, ôn mỗi ngày.",
                  "text": "Lộ trình IELTS 4 tuần và sơ đồ kiến thức 10 môn CFA.",
                  "links": [("Vào ôn thi", url_for("on_thi_page"))]})
    tiles.append({"key": "latex", "eyebrow": "LaTeX", "title": "Soạn LaTeX ngay trên trình duyệt.",
                  "text": "Có mẫu sẵn, biên dịch ra PDF, tạo tài khoản là dùng được.",
                  "links": [("Mở LaTeX Editor", url_for("latex_trang_chu"))]})
    tiles.append({"key": "games", "eyebrow": "Trò chơi", "title": "Vài trò nhỏ cho lúc nghỉ tay.",
                  "text": "Đoán chữ mỗi ngày, đoán VN-Index, sàn chứng khoán ảo.",
                  "links": [("Vào góc trò chơi", url_for("choi_page"))]})
    tiles.append({"key": "meet", "eyebrow": "Gặp mình", "title": "Muốn nói chuyện? Chọn một khung giờ.",
                  "text": "Hoặc để lại lời nhắn, công khai hay riêng tư đều được.",
                  "links": [("Đặt lịch gặp", url_for("meeting_page")), ("Gửi lời nhắn", url_for("contact"))]})
    tiles.append({"key": "search", "eyebrow": "Tìm kiếm", "title": "Tìm gì cũng được, không cần gõ dấu.",
                  "text": "Ghi chú, tủ sách, thư viện, CV.",
                  "links": [("Tìm kiếm", url_for("search_page")), ("Mọi trang", url_for("pages_index"))]})
    return tiles


# --- Bảng tin: bạn nhắn qua Telegram, tin hiện ở trang chủ ---


def board_items():
    now = bangtin.utc_now()
    return [
        {
            "id": row["id"],
            "body": row["body"],
            "when": vn_time(row["created_at"]),
            "left": bangtin.left_text(bangtin.parse_time(row["expires_at"]), now),
            "expires": row["expires_at"] or "",
        }
        for row in bangtin.active(get_db(), now)
    ]


@app.get("/bang-tin.json")
def board_live():
    """Trang chủ hỏi địa chỉ này vài giây một lần, để tin mới hiện lên mà không phải tải lại trang."""
    return Response(json.dumps({"items": board_items()}, ensure_ascii=False),
                    content_type="application/json; charset=utf-8")


@app.get("/lenh.json")
def palette_index():
    """Danh sách cho bảng lệnh Ctrl+K: mọi trang đang có nội dung, ghi chú trong Vườn, tài liệu công khai.
    Chỉ có thứ đã công khai, nên ai đọc file này cũng không thấy gì riêng tư."""
    db = get_db()
    items = [{"title": page["name"], "hint": page["about"], "url": page["url"], "kind": "Trang"} for page in all_pages()]
    items += [{"title": post["title"], "hint": f"{post['kind_name']} · {post['date'].strftime('%d/%m/%Y')}",
               "url": url_for("phan_tich_post", slug=post["slug"]), "kind": "Phân tích"} for post in phan_tich.posts()]
    items += [{"title": row["title"], "hint": garden.STAGES[row["stage"]], "url": url_for("garden_note", slug=row["slug"]),
               "kind": "Vườn"} for row in db.execute("SELECT title, slug, stage FROM garden_notes ORDER BY updated_at DESC")]
    items += [{"title": row["title"], "hint": row["filename"], "url": url_for("library_item", token=row["token"]),
               "kind": "Thư viện"}
              for row in db.execute("SELECT title, filename, token FROM library_files WHERE visibility = 'public' "
                                    "ORDER BY created_at DESC")]
    items.append({"title": "English", "hint": "About, CV, research in English", "url": url_for("en_home"), "kind": "Trang"})
    return Response(json.dumps({"items": items[:400], "search": url_for("search_page")}, ensure_ascii=False),
                    content_type="application/json; charset=utf-8")


@app.get("/lenh/cat.json")
def terminal_cat():
    """Lệnh cat của dòng lệnh gõ được (static/terminal.js, dong_lenh.py): tiêu đề, tóm tắt, link một bài đã công khai."""
    found = dong_lenh.summary(get_db(), request.args.get("loai", ""), request.args.get("slug", ""), {
        "phan-tich": lambda slug: url_for("phan_tich_post", slug=slug),
        "vuon": lambda slug: url_for("garden_note", slug=slug),
    })
    payload = found or {"error": "Không có bài này, hoặc bài chưa công khai."}
    return Response(json.dumps(payload, ensure_ascii=False), status=200 if found else 404,
                    content_type="application/json; charset=utf-8")


@app.get("/trang")
def pages_index():
    return render_template("pages.html", pages=all_pages())


@app.get("/dung-gi")
def uses_page():
    rows = get_db().execute("SELECT * FROM uses_items ORDER BY section, id").fetchall()
    sections = {}
    for row in rows:
        sections.setdefault(row["section"], []).append(row)
    return render_template("uses.html", sections=sections)


def on_this_day_items(db, today):
    """Những gì đăng đúng ngày và tháng này ở các năm trước, tính theo giờ Việt Nam."""
    sources = (
        ("garden_notes", "Vườn ghi chú", "title", lambda row: url_for("garden_note", slug=row["slug"])),
        ("questions", "Câu hỏi", "body", lambda row: url_for("questions_page", _anchor=f"q{row['id']}")),
        ("predictions", "Dự đoán", "claim", lambda row: url_for("predictions_page", _anchor=f"d{row['id']}")),
        ("books", "Tủ sách", "title", lambda row: url_for("books_page")),
    )
    items = []
    for table, label, column, link in sources:
        for row in db.execute(f"SELECT * FROM {table}"):
            day = datetime.fromisoformat(row["created_at"]).astimezone(TIMEZONE).date()
            if (day.month, day.day) == (today.month, today.day) and day.year < today.year:
                text = row[column].split("\n", 1)[0]
                items.append({"year": day.year, "kind": label, "text": text[:200], "url": link(row)})
    for entry in CHANGELOG:
        day = date.fromisoformat(entry["date"])
        if (day.month, day.day) == (today.month, today.day) and day.year < today.year:
            items.append({"year": day.year, "kind": "Trang thay đổi", "text": entry["text"],
                          "url": url_for("server_page")})
    items.sort(key=lambda item: item["year"], reverse=True)
    return items


@app.get("/ngay-nay")
def on_this_day():
    today = today_vn()
    return render_template(
        "on_this_day.html", items=on_this_day_items(get_db(), today), today=today, launch=SITE_LAUNCH,
        lunar=am_lich.home_line(today),
    )


@app.get("/luu-tru")
def design_archive():
    return render_template("archive.html", current=CURRENT_DESIGN, designs=DESIGNS, chosen=chosen_design())


@app.get("/luu-tru/<year>")
def design_try(year):
    if year == "hien-tai":
        session.pop("design", None)
        flash("Đã quay về giao diện hiện tại.", "ok")
    elif year in DESIGNS:
        session["design"] = year
        flash(f"Bạn đang xem trang bằng giao diện cũ: {DESIGNS[year]}. Quay về ở trang Lưu trữ giao diện.", "ok")
    else:
        abort(404)
    return redirect(url_for("design_archive"))


@app.route("/so-luu-but", methods=["GET", "POST"])
def guestbook():
    form = {"name": "", "message": "", "open_on": ""}
    errors = []
    status = 200
    today = today_vn()
    if request.method == "POST":
        form["open_on"] = request.form.get("open_on", "").strip()[:10]
        form["name"] = clean_line(request.form.get("name", ""))
        form["message"] = re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("message", "")))
        if not take_slot("guestbook", GUESTBOOK_LIMITS):
            errors.append("Bạn gửi hơi nhiều rồi. Nghỉ một lát rồi quay lại nhé.")
            status = 429
        elif request.form.get("website"):
            # Ô bẫy có chữ thì đó là robot. Vẫn báo thành công để nó không thử cách khác.
            flash(THANKS, "ok")
            return redirect(url_for("guestbook"))
        else:
            errors = validate_entry(form["name"], form["message"])
            if form["open_on"]:
                # Thư gửi tương lai: ngày mở phải sau hôm nay và không quá xa.
                try:
                    opens = date.fromisoformat(form["open_on"])
                except ValueError:
                    opens = None
                if opens is None or not today < opens <= today + timedelta(days=LETTER_MAX_DAYS):
                    errors.append("Ngày mở thư phải sau hôm nay và trong vòng 5 năm tới.")
                else:
                    # Python nhận cả "20261231" hay "2026-W53-4". Lưu đúng dạng YYYY-MM-DD, vì câu SQL so ngày bằng chuỗi.
                    form["open_on"] = opens.isoformat()
            if not errors:
                with transaction() as db:
                    pending = db.execute(
                        "SELECT COUNT(*) FROM messages WHERE status = 'pending'"
                    ).fetchone()[0]
                    if pending >= PENDING_MAX:
                        errors.append("Sổ đang có quá nhiều tin chờ duyệt. Bạn quay lại sau nhé.")
                    else:
                        db.execute(
                            "INSERT INTO messages (name, body, created_at, open_on) VALUES (?, ?, ?, ?)",
                            (form["name"], form["message"], utc_now(), form["open_on"]),
                        )
            if not errors:
                notify_owner()
                flash(THANKS, "ok")
                return redirect(url_for("guestbook"))
            status = 400
    # Thư đã tới ngày mở thì xếp theo ngày mở, để lá vừa mở nằm trên cùng.
    entries = get_db().execute(
        "SELECT id, name, body, created_at, likes, open_on FROM messages WHERE status = 'approved' AND open_on <= ? "
        "ORDER BY CASE WHEN open_on = '' THEN created_at ELSE open_on END DESC, id DESC LIMIT ?",
        (today.isoformat(), APPROVED_SHOWN),
    ).fetchall()
    sealed = get_db().execute(
        "SELECT COUNT(*) AS count, MIN(open_on) AS next FROM messages WHERE status = 'approved' AND open_on > ?",
        (today.isoformat(),),
    ).fetchone()
    letters = None
    if sealed["count"]:
        opens = date.fromisoformat(sealed["next"])
        letters = {"count": sealed["count"], "next": opens, "days": (opens - today).days}
    return render_template(
        "guestbook.html", entries=entries, form=form, errors=errors, letters=letters,
        letter_min=(today + timedelta(days=1)).isoformat(), letter_max=(today + timedelta(days=LETTER_MAX_DAYS)).isoformat(),
    ), status


@app.post("/so-luu-but/<int:message_id>/tha-tim")
def guestbook_like(message_id):
    """Thả tim cho một lời nhắn đã duyệt trên Sổ lưu bút."""
    db = get_db()
    row = db.execute("SELECT id, likes FROM messages WHERE id = ? AND status = 'approved' AND open_on <= ?",
                     (message_id, today_vn().isoformat())).fetchone()
    if not row:
        abort(404)
    if not take_slot("tha-tim", GUESTBOOK_REACT_LIMITS):
        abort(429)
    with transaction() as tx:
        tx.execute("UPDATE messages SET likes = likes + 1 WHERE id = ? AND status = 'approved'", (message_id,))
        likes = tx.execute("SELECT likes FROM messages WHERE id = ?", (message_id,)).fetchone()[0]
    if "application/json" in request.headers.get("Accept", ""):
        return Response(
            json.dumps({"id": message_id, "likes": likes}, ensure_ascii=False),
            content_type="application/json; charset=utf-8",
        )
    flash("Đã thả tim cho lời nhắn.", "ok")
    return redirect(url_for("guestbook", _anchor=f"m{message_id}"))
# Thiếu cấu hình trong .env thì đối tượng này không gọi mạng, trang chạy như không có Spotify.
dich_vu.spotify_client = spotify.from_env(DB_PATH.parent / "spotify_token.json")
