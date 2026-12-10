"""Hỏi trợ lý AI (/tro-ly): khách nhắn với lễ tân AI của Phúc ngay trên trang.

Trang không tự gọi AI. Lễ tân (~/tro-ly/le-tan-sdk, cùng chạy trên Mac Mini) có thêm kênh "web": nó hỏi trang này
vài giây một lần qua hai đường nội bộ, rồi gửi câu trả lời lại:
    GET  /noi-bo/tro-ly/cho?sau=<id>   tin khách mới (id lớn hơn sau), kèm id lớn nhất
    POST /noi-bo/tro-ly/tra            {"phien": ..., "noi_dung": ...}
    POST /noi-bo/tro-ly/phuc-tra       {"phien": ..., "noi_dung": ...}: câu Phúc trả lời (duyệt qua trợ lý riêng trên
                                       Telegram), bưu tá đưa vào khung trò chuyện, hiện tên "Phúc"
    GET  /noi-bo/tro-ly/hen/trong      giờ còn trống để hẹn gặp (cùng luật với /hen)
    POST /noi-bo/tro-ly/hen/dat        lễ tân đặt lịch hẹn giúp người đang nhắn; Phúc vẫn duyệt bằng nút trên Telegram
    GET  /noi-bo/tro-ly/gioi-thieu     thông tin về Phúc đã công khai trên trang (CV, du học, nghiên cứu, liên hệ,
                                       các trang), để lễ tân trả lời khách. Chỉ lấy đúng những gì trang công khai đã hiện.
Hai đường này chỉ mở khi .env có TRO_LY_WEB_TOKEN (32 ký tự trở lên), chỉ nhận lượt gọi thẳng trong máy
(127.0.0.1, không có header của Cloudflare) và đúng "Authorization: Bearer <token>". Thiếu một điều là 404.

Khách luôn là người lạ (nhãn khach của lễ tân): lễ tân chỉ trả lời chuyện chung về Phúc đã công khai, ghi lời nhắn
và việc gấp cho Phúc, không tìm web, không đọc file. Mỗi khách một phiên (mã ngẫu nhiên giữ trong cookie phiên của
trang), không cần tên hay email. Lễ tân tắt thì tin vẫn được lưu, khách thấy báo trợ lý đang nghỉ, và Phúc được báo
qua Telegram. Phúc đọc, trả lời hay xoá ở /admin/tro-ly. Tin tự xoá sau 30 ngày.
"""
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from flask import abort, flash, g, redirect, render_template, request, session, url_for

import dich_vu
import ip_nguon
import loc_bot
from app import (ENROLMENT, NAME_MAX, REPLY_TO_MAX, SITE_URL, TIMEZONE, WEEKDAYS, admin_required, all_pages, app,
                 clean_line, clean_text, corner_links, game_json, get_db, has_link, take_slot, transaction, utc_now,
                 visitor_ip)
from trang.ho_so import DU_HOC_LABELS, cv_sections, du_hoc_rows
from trang.lich_hen import (MEETING_DURATIONS, MEETING_TOPIC_MAX, check_meeting_time, create_meeting, free_times,
                            meeting_settings)

NOI_DUNG_TOI_DA = 1000
TRA_LOI_TOI_DA = 8000
TIN_MOI_PHIEN = 60
# Mỗi khách (theo IP): 6 tin mỗi phút, 30 tin mỗi giờ, 60 tin mỗi ngày. Lễ tân còn giới hạn riêng của nó.
GIOI_HAN = ((6, 60), (30, 3600), (60, 86400))
# Tổng tin của mọi khách mỗi ngày: quá thì trang tạm không nhận, để không ai làm tốn tiền AI của Phúc.
TIN_NGAY_TOI_DA = 400
GIU_NGAY = 30
# Lễ tân hỏi vài giây một lần. Quá lâu không hỏi thì coi là đang nghỉ.
TRUC_GIAY = 90
LAY_TOI_DA = 50
PHIEN = re.compile(r"^[0-9a-f]{32}$")
AI = {"khach": "Bạn", "tro-ly": "Trợ lý AI", "phuc": "Phúc"}

_lan_hoi = {"luc": 0.0}


def dang_truc():
    return time.time() - _lan_hoi["luc"] < TRUC_GIAY


def ma_phien(tao=False):
    phien = session.get("tro_ly_phien", "")
    if not PHIEN.fullmatch(str(phien)):
        if not tao:
            return ""
        phien = secrets.token_hex(16)
        session["tro_ly_phien"] = phien
    return phien


def tin_cua(db, phien, sau=0):
    rows = db.execute(
        "SELECT id, ai, noi_dung, luc FROM tro_ly_tin WHERE phien = ? AND id > ? ORDER BY id LIMIT 200",
        (phien, sau),
    ).fetchall()
    return [{"id": r["id"], "ai": r["ai"], "ten": AI.get(r["ai"], ""), "noi_dung": r["noi_dung"], "luc": r["luc"]}
            for r in rows]


def don_cu(db):
    han = (datetime.now(timezone.utc) - timedelta(days=GIU_NGAY)).isoformat(timespec="seconds")
    db.execute("DELETE FROM tro_ly_tin WHERE luc < ?", (han,))


def bao_phuc_khi_nghi():
    """Lễ tân đang tắt: báo Phúc có người nhắn (không gửi nội dung đi), để Phúc tự vào đọc."""
    if dich_vu.telegram_client and dich_vu.telegram_client.enabled:
        dich_vu.telegram_client.notify(
            f"Có khách nhắn trợ lý AI trên hoangphucle.com nhưng lễ tân đang tắt. Đọc và trả lời ở {SITE_URL}/admin/tro-ly"
        )


@app.get("/tro-ly")
def tro_ly_page():
    phien = ma_phien()
    tin = tin_cua(get_db(), phien) if phien else []
    return render_template("tro_ly.html", tin=tin, dang_truc=dang_truc(), toi_da=NOI_DUNG_TOI_DA)


@app.post("/tro-ly/gui")
def tro_ly_gui():
    noi_dung = re.sub(r"\n{3,}", "\n\n", clean_text(request.form.get("noi_dung", ""))).strip()
    if request.form.get("website"):
        # Ô bẫy có chữ thì đó là robot. Vẫn trả lời như thường để nó không thử cách khác.
        return game_json({"ok": True, "tin": [], "dang_truc": dang_truc()})
    agent = request.headers.get("User-Agent", "") or ""
    if loc_bot.reason(agent, request.headers, ip_nguon.lookup(str(visitor_ip())), request.path):
        return game_json({"loi": "Trang không nhận tin từ máy tự động."}, 403)
    if not noi_dung:
        return game_json({"loi": "Bạn viết gì đó rồi gửi nhé."}, 400)
    if len(noi_dung) > NOI_DUNG_TOI_DA:
        return game_json({"loi": f"Tin dài tối đa {NOI_DUNG_TOI_DA} ký tự."}, 400)
    if not take_slot("tro-ly", GIOI_HAN):
        return game_json({"loi": "Bạn nhắn hơi nhanh. Nghỉ một lát rồi nhắn tiếp nhé."}, 429)
    phien = ma_phien(tao=True)
    hom_nay = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    with transaction() as db:
        don_cu(db)
        if db.execute("SELECT COUNT(*) FROM tro_ly_tin WHERE ai = 'khach' AND luc > ?", (hom_nay,)).fetchone()[0] \
                >= TIN_NGAY_TOI_DA:
            return game_json({"loi": "Hôm nay trợ lý nhận đủ tin rồi. Bạn để lại lời nhắn ở trang Liên hệ nhé."}, 429)
        if db.execute("SELECT COUNT(*) FROM tro_ly_tin WHERE phien = ? AND ai = 'khach'", (phien,)).fetchone()[0] \
                >= TIN_MOI_PHIEN:
            return game_json({"loi": "Cuộc trò chuyện này đã dài rồi. Bạn để lại lời nhắn ở trang Liên hệ nhé."}, 429)
        sau = db.execute("SELECT COALESCE(MAX(id), 0) FROM tro_ly_tin WHERE phien = ?", (phien,)).fetchone()[0]
        db.execute("INSERT INTO tro_ly_tin (phien, ai, noi_dung, luc) VALUES (?, 'khach', ?, ?)",
                   (phien, noi_dung, utc_now()))
    truc = dang_truc()
    if not truc:
        bao_phuc_khi_nghi()
    return game_json({"ok": True, "tin": tin_cua(get_db(), phien, sau), "dang_truc": truc})


@app.get("/tro-ly/tin")
def tro_ly_tin():
    phien = ma_phien()
    sau = request.args.get("sau", "0")
    sau = int(sau) if sau.isdigit() else 0
    tin = tin_cua(get_db(), phien, sau) if phien else []
    return game_json({"tin": tin, "dang_truc": dang_truc()})


# --- Đường nội bộ cho lễ tân ---


def noi_bo_hop_le():
    token = os.environ.get("TRO_LY_WEB_TOKEN", "").strip()
    if len(token) < 32:
        return False
    # Mọi lượt từ Internet đi qua Cloudflare Tunnel, luôn có các header này. Lễ tân gọi thẳng nên không có.
    if any(request.headers.get(h) for h in ("CF-Connecting-IP", "CF-Ray", "X-Forwarded-For", "CF-Visitor")):
        return False
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return False
    gui = request.headers.get("Authorization", "")
    return hmac.compare_digest(gui.encode(), f"Bearer {token}".encode())


@app.get("/noi-bo/tro-ly/cho")
def tro_ly_cho():
    if not noi_bo_hop_le():
        abort(404)
    g.noindex = True
    _lan_hoi["luc"] = time.time()
    sau = request.args.get("sau", "0")
    sau = int(sau) if sau.isdigit() else 0
    db = get_db()
    rows = db.execute(
        "SELECT id, phien, noi_dung, luc FROM tro_ly_tin WHERE ai = 'khach' AND id > ? ORDER BY id LIMIT ?",
        (sau, LAY_TOI_DA),
    ).fetchall()
    moi_nhat = db.execute("SELECT COALESCE(MAX(id), 0) FROM tro_ly_tin").fetchone()[0]
    return game_json({"tin": [dict(r) for r in rows], "moi_nhat": moi_nhat})


GIOI_THIEU_TOI_DA = 6000


def gioi_thieu(db):
    """Những gì về Phúc mà trang đã hiện công khai, viết thành chữ thô cho lễ tân. Không có gì riêng tư ở đây:
    CV như /cv, du học như /du-hoc (không hạn nộp, không ghi chú), nghiên cứu như /nghien-cuu, link như nút Liên hệ."""
    phan = ["Trang hoangphucle.com: góc nhỏ của Hoàng Phúc trên Internet, mình đang đọc gì, đang làm gì, và những món tự "
            "dựng trên một chiếc Mac Mini ở nhà. Phúc là sinh viên kinh doanh, quan tâm tài chính và thị trường."]
    sections = cv_sections(db)
    if sections:
        dong = ["CV (" + SITE_URL + "/cv):"]
        for ten, items in sections.items():
            for r in items:
                chi_tiet = ", ".join(x for x in (r["org"], r["period"]) if x)
                dong.append(f"- {ten}: {r['title']}" + (f" ({chi_tiet})" if chi_tiet else "")
                            + (f". {' '.join(r['detail'].split())[:200]}" if r["detail"] else ""))
        phan.append("\n".join(dong))
    rows = du_hoc_rows(db)
    if rows:
        dong = [f"Du học, dự kiến nhập học {ENROLMENT[1]:02d}/{ENROLMENT[0]} ({SITE_URL}/du-hoc):"]
        for r in rows:
            dong.append(f"- {r['school']}, {r['program']}: {DU_HOC_LABELS[r['status']]}"
                        + (f", học bổng {r['scholarship']}" if r["scholarship"] else ""))
        phan.append("\n".join(dong))
    papers = db.execute("SELECT title, role, summary FROM papers ORDER BY id DESC LIMIT 10").fetchall()
    if papers:
        phan.append("Nghiên cứu (" + SITE_URL + "/nghien-cuu):\n" + "\n".join(
            f"- {r['title']}" + (f" ({r['role']})" if r["role"] else "") for r in papers))
    lien_he = [f"- {x['label']}: {x['url'].removeprefix('mailto:')}" for x in corner_links()]
    lien_he.append(f"- Gửi lời nhắn riêng: {SITE_URL}/lien-he")
    phan.append("Liên hệ công khai:\n" + "\n".join(lien_he))
    phan.append("Các trang trên web:\n" + "\n".join(f"- {p['name']} ({SITE_URL}{p['path']}): {p['about']}"
                                                    for p in all_pages()))
    return "\n\n".join(phan)[:GIOI_THIEU_TOI_DA]


@app.get("/noi-bo/tro-ly/gioi-thieu")
def tro_ly_gioi_thieu():
    if not noi_bo_hop_le():
        abort(404)
    g.noindex = True
    db = get_db()
    # "trang": danh sách đủ các trang đang hiện (như /trang), để lễ tân giới thiệu web cho người mới nhắn ở
    # iMessage, Telegram, Discord, email. Đi riêng vì gioi_thieu có giới hạn độ dài.
    trang = [{"ten": p["name"], "url": SITE_URL + p["path"], "mo_ta": p["about"]} for p in all_pages()]
    trang.append({"ten": "Mọi trang", "url": SITE_URL + "/trang", "mo_ta": "Danh sách đầy đủ mọi trang trên web."})
    return game_json({"gioi_thieu": gioi_thieu(db), "trang": trang})


@app.post("/noi-bo/tro-ly/tra")
def tro_ly_tra():
    if not noi_bo_hop_le():
        abort(404)
    _lan_hoi["luc"] = time.time()
    data = request.get_json(silent=True) or {}
    tin_id, loi = chen_tra_loi(data.get("phien"), data.get("noi_dung"), "tro-ly")
    if loi:
        return game_json({"loi": loi[0]}, loi[1])
    return game_json({"ok": True, "id": tin_id})


def chen_tra_loi(phien, noi_dung, ai):
    """Thêm một câu trả lời vào phiên đã có tin của khách. Trả về (id, lỗi)."""
    if not isinstance(phien, str) or not PHIEN.fullmatch(phien) or not isinstance(noi_dung, str):
        return None, ("sai dữ liệu", 400)
    noi_dung = clean_text(noi_dung).strip()[:TRA_LOI_TOI_DA]
    if not noi_dung:
        return None, ("trống", 400)
    with transaction() as db:
        # Chỉ trả lời vào phiên có thật: không ai mở được cuộc trò chuyện mới với khách qua đường này.
        if not db.execute("SELECT 1 FROM tro_ly_tin WHERE phien = ? AND ai = 'khach' LIMIT 1", (phien,)).fetchone():
            return None, ("không có phiên này", 404)
        cursor = db.execute("INSERT INTO tro_ly_tin (phien, ai, noi_dung, luc) VALUES (?, ?, ?, ?)",
                            (phien, ai, noi_dung, utc_now()))
    return cursor.lastrowid, None


@app.post("/noi-bo/tro-ly/phuc-tra")
def tro_ly_phuc_tra():
    """Bưu tá (~/tro-ly/scripts/buu-ta.ts) gửi câu Phúc đã duyệt trên Telegram cho khách web. Hiện dưới tên Phúc."""
    if not noi_bo_hop_le():
        abort(404)
    data = request.get_json(silent=True) or {}
    tin_id, loi = chen_tra_loi(data.get("phien"), data.get("noi_dung"), "phuc")
    if loi:
        return game_json({"loi": loi[0]}, loi[1])
    return game_json({"ok": True, "id": tin_id})


# --- Lễ tân đặt lịch hẹn giúp khách ---

# Mọi lịch lễ tân đặt (cộng lại, mọi kênh): tối đa 5 mỗi giờ, 15 mỗi ngày. Lễ tân còn giới hạn mỗi người riêng.
HEN_TRO_LY_GIOI_HAN = ((5, 3600), (15, 86400))
HEN_NGAY_TOI_DA = 14
NGUON_TOI_DA = 120


@app.get("/noi-bo/tro-ly/hen/trong")
def tro_ly_hen_trong():
    if not noi_bo_hop_le():
        abort(404)
    g.noindex = True
    db = get_db()
    settings = meeting_settings(db)
    now = datetime.now(TIMEZONE)
    try:
        tu = datetime.strptime(request.args.get("tu", ""), "%Y-%m-%d").date()
    except ValueError:
        tu = now.date()
    tu = max(tu, now.date())
    so_ngay = request.args.get("so_ngay", "7")
    so_ngay = min(max(int(so_ngay) if so_ngay.isdigit() else 7, 1), HEN_NGAY_TOI_DA)
    phut = request.args.get("phut", "30")
    phut = int(phut) if phut.isdigit() and int(phut) in MEETING_DURATIONS else 30
    ngay = [{"ngay": d, "thu": WEEKDAYS[datetime.strptime(d, "%Y-%m-%d").weekday()], "gio": gio}
            for d, gio in free_times(db, tu, so_ngay, phut, settings, now)]
    return game_json({
        "phut": phut, "thoi_luong": list(MEETING_DURATIONS), "noi_gap": settings["place"],
        "gio_nhan": f"{settings['from']}:00 tới {settings['to']}:00", "bao_truoc_gio": settings["notice"],
        "dat_truoc_ngay": settings["days"], "ngay": ngay,
    })


@app.post("/noi-bo/tro-ly/hen/dat")
def tro_ly_hen_dat():
    """Lễ tân đặt lịch giúp người đang nhắn. Cùng luật với form /hen; Phúc nhận tin Telegram có nút Nhận, Từ chối.
    nguon (do chương trình lễ tân điền, không phải mô hình): ghi vào tin báo Phúc, khách không thấy."""
    if not noi_bo_hop_le():
        abort(404)
    data = request.get_json(silent=True) or {}
    chu = {k: data.get(k) if isinstance(data.get(k), str) else "" for k in
           ("ten", "lien_lac", "noi_dung", "ngay", "gio", "nguon")}
    form = {
        "name": clean_line(chu["ten"]),
        "contact": clean_line(chu["lien_lac"]),
        "topic": re.sub(r"\n{3,}", "\n\n", clean_text(chu["noi_dung"])).strip(),
        "day": chu["ngay"].strip(),
        "time": chu["gio"].strip(),
    }
    phut = data.get("phut")
    if not form["name"] or len(form["name"]) > NAME_MAX or has_link(form["name"]):
        return game_json({"loi": f"cần tên người hẹn, tối đa {NAME_MAX} ký tự, không có link"}, 400)
    if not form["contact"] or len(form["contact"]) > REPLY_TO_MAX:
        return game_json({"loi": "cần cách liên lạc (email hoặc số điện thoại)"}, 400)
    if not form["topic"] or len(form["topic"]) > MEETING_TOPIC_MAX:
        return game_json({"loi": f"cần nội dung muốn trao đổi, tối đa {MEETING_TOPIC_MAX} ký tự"}, 400)
    if not isinstance(phut, int) or isinstance(phut, bool):
        return game_json({"loi": "thời lượng phải là số phút"}, 400)
    db = get_db()
    settings = meeting_settings(db)
    start, loi = check_meeting_time(db, form["day"], form["time"], phut, settings)
    if loi:
        return game_json({"loi": loi}, 409)
    if not take_slot("hen-tro-ly", HEN_TRO_LY_GIOI_HAN):
        return game_json({"loi": "trợ lý đã đặt nhiều lịch trong giờ qua, để khách tự đặt ở trang /hen"}, 429)
    nguon = clean_line(chu["nguon"])[:NGUON_TOI_DA] or "Đặt qua trợ lý AI"
    so, ma, loi = create_meeting(db, form, start, phut, settings, source=nguon)
    if loi:
        return game_json({"loi": loi}, 409)
    row = db.execute("SELECT starts_at, minutes FROM meeting_requests WHERE id = ?", (so,)).fetchone()
    return game_json({"ok": True, "so": so, "link": f"{SITE_URL}/hen/{ma}", "bat_dau": row["starts_at"],
                      "phut": row["minutes"], "noi_gap": settings["place"]})


# --- Quản trị ---


@app.get("/admin/tro-ly")
@admin_required
def admin_tro_ly():
    db = get_db()
    phien_ds = db.execute(
        "SELECT phien, MAX(id) AS cuoi, MIN(luc) AS bat_dau, COUNT(*) AS so_tin FROM tro_ly_tin "
        "GROUP BY phien ORDER BY cuoi DESC LIMIT 50"
    ).fetchall()
    cuoc = [{"phien": p["phien"], "bat_dau": p["bat_dau"], "so_tin": p["so_tin"], "tin": tin_cua(db, p["phien"])}
            for p in phien_ds]
    return render_template("admin_tro_ly.html", cuoc=cuoc, dang_truc=dang_truc(), giu_ngay=GIU_NGAY,
                           co_token=len(os.environ.get("TRO_LY_WEB_TOKEN", "").strip()) >= 32)


@app.post("/admin/tro-ly/<phien>/tra-loi")
@admin_required
def admin_tro_ly_tra_loi(phien):
    if not PHIEN.fullmatch(phien):
        abort(404)
    noi_dung = clean_text(request.form.get("noi_dung", "")).strip()[:TRA_LOI_TOI_DA]
    if noi_dung:
        with transaction() as db:
            if db.execute("SELECT 1 FROM tro_ly_tin WHERE phien = ? LIMIT 1", (phien,)).fetchone():
                db.execute("INSERT INTO tro_ly_tin (phien, ai, noi_dung, luc) VALUES (?, 'phuc', ?, ?)",
                           (phien, noi_dung, utc_now()))
                flash("Đã gửi. Khách thấy câu trả lời nếu còn mở trang hoặc quay lại trong phiên đó.", "ok")
    return redirect(url_for("admin_tro_ly") + f"#p-{phien}")


@app.post("/admin/tro-ly/<phien>/xoa")
@admin_required
def admin_tro_ly_xoa(phien):
    if not PHIEN.fullmatch(phien):
        abort(404)
    with transaction() as db:
        db.execute("DELETE FROM tro_ly_tin WHERE phien = ?", (phien,))
    flash("Đã xoá cuộc trò chuyện.", "ok")
    return redirect(url_for("admin_tro_ly"))
