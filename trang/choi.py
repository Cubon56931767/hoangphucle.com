"""Góc trò chơi (/choi), trang Tết, con trỏ của mọi người và tường pixel. CSS và JS riêng trong static/choi."""
import hashlib
import os
import random
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta, timezone

from flask import Response, abort, flash, g, redirect, render_template, request, send_file, session, url_for

import ban_do
import co_phieu
import ip_nguon
import khach_ghe_tham
import market
import og_image
import phan_tich
import tro_choi
import tuong_pixel
from app import (
    SECRET_KEY, TIMEZONE, admin_required, app, game_json, game_name, get_db, is_terminal_client, json_response, remember_name,
    send_owner, take_slot, terminal_pen, terminal_text, today_vn, visitor_id, visitor_ip, vn30_codes,
)


# --- Góc trò chơi (/choi, tro_choi.py). CSS và JS riêng trong static/choi, chỉ tải ở các trang này. ---

DOAN_VNI_LIMITS = ((12, 3600), (40, 86400))


@app.get("/choi")
def choi_page():
    return render_template("choi.html")


@app.get("/choi/doan-chu")
def doan_chu_page():
    puzzle = tro_choi.daily_puzzle(today_vn(), phan_tich.glossary()["vi"])
    return render_template("doan_chu.html", puzzle=puzzle)


def vni_closes():
    """{ngày: giá đóng cửa VN-Index} từ lịch sử co_phieu (không chờ mạng: chưa có thì rỗng, lấy ở nền)."""
    rows = co_phieu.history_soft("VNINDEX") or []
    return {row[0]: round(row[1], 2) for row in rows}


def vni_view(message=None, error=None, status=200):
    db = get_db()
    closes = vni_closes()
    now = datetime.now(timezone.utc)
    last = max(closes) if closes else None
    visitor = visitor_id()
    target = tro_choi.open_session(last or today_vn() - timedelta(days=1), now)
    mine = db.execute("SELECT gia_tri FROM du_doan_vni WHERE phien = ? AND khach = ?", (target.isoformat(), visitor)).fetchone()
    scored_days = sorted((day for day in closes if db.execute(
        "SELECT 1 FROM du_doan_vni WHERE phien = ? LIMIT 1", (day.isoformat(),)).fetchone()), reverse=True)
    latest = scored_days[0] if scored_days else None
    results, count = tro_choi.session_results(db, latest, closes[latest], visitor) if latest else ([], 0)
    monday = today_vn() - timedelta(days=today_vn().weekday())
    week = tro_choi.week_board(db, closes, [monday + timedelta(days=step) for step in range(5)], visitor)
    pending = db.execute("SELECT phien, gia_tri FROM du_doan_vni WHERE khach = ? ORDER BY phien DESC LIMIT 5",
                         (visitor,)).fetchall()
    history = [{"day": tro_choi.date.fromisoformat(row[0]), "guess": row[1],
                "close": closes.get(tro_choi.date.fromisoformat(row[0]))} for row in pending]
    return render_template(
        "doan_vni.html", last=last, last_close=market.vn_number(closes[last], 2) if last else None, target=target, mine=mine[0] if mine else None,
        latest=latest, latest_close=closes.get(latest) if latest else None, results=results, count=count, week=week, history=history, name=game_name(),
        message=message, error=error, weekdays=("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"),
        points=tro_choi.points,
    ), status


@app.get("/choi/doan-vn-index")
def doan_vni_page():
    return vni_view()


@app.post("/choi/doan-vn-index")
def doan_vni_guess():
    raw = str(request.form.get("gia_tri", "")).strip().replace(" ", "").replace(".", "").replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        value = None
    if value is None or not tro_choi.GUESS_MIN <= value <= tro_choi.GUESS_MAX:
        return vni_view(error="Nhập một con số VN-Index hợp lệ, ví dụ 1.712,5.", status=400)
    if not take_slot("doan-vni", DOAN_VNI_LIMITS):
        return vni_view(error="Bạn đã đổi dự đoán nhiều lần quá. Thử lại sau nhé.", status=429)
    closes = vni_closes()
    last = max(closes) if closes else today_vn() - timedelta(days=1)
    target = tro_choi.open_session(last, datetime.now(timezone.utc))
    name = remember_name(request.form.get("ten", ""))
    tro_choi.save_guess(get_db(), target, visitor_id(), name, round(value, 2))
    return vni_view(message=f"Đã ghi dự đoán {market.vn_number(value, 2)} điểm cho phiên {target:%d/%m}. Bạn đổi được tới 9 giờ sáng hôm đó.")


# Đánh bại thị trường: ván mở bằng POST (có mã CSRF) để máy đi theo link không làm trang tải lịch sử giá.
DANH_BAI_LIMITS = ((20, 3600), (80, 86400))


@app.get("/choi/danh-bai-thi-truong")
def danh_bai_page():
    db = get_db()
    week = tro_choi.week_key(today_vn())
    rows = tro_choi.board(db, "danh-bai", week, visitor_id())
    for row in rows:
        row["score_text"] = ("+" if row["score"] > 0 else "") + market.vn_number(row["score"], 2)
    return render_template("danh_bai.html", board=rows, name=game_name(), play_days=tro_choi.PLAY_DAYS)


@app.post("/choi/danh-bai-thi-truong/van-moi")
def danh_bai_new():
    if not take_slot("danh-bai", DANH_BAI_LIMITS):
        return game_json({"loi": "Bạn đã chơi nhiều ván quá. Nghỉ chút rồi quay lại nhé."}, 429)
    rng = random.SystemRandom()
    codes = vn30_codes()
    rng.shuffle(codes)
    rows, code = None, None
    for candidate in codes:
        rows = co_phieu.history_soft(candidate)
        if rows:
            code = candidate
            break
    if not rows:
        code = codes[0]
        try:
            rows = co_phieu.history(code)
        except Exception:
            rows = None
    opened = tro_choi.new_round(code, rows, rng, time.time()) if rows else None
    if not opened:
        return game_json({"loi": "Chưa lấy được giá cổ phiếu. Thử lại sau ít phút nhé."}, 503)
    token, context = opened
    return game_json({"van": token, "gia": context, "so_phien": tro_choi.PLAY_DAYS})


@app.post("/choi/danh-bai-thi-truong/buoc")
def danh_bai_step():
    view = tro_choi.round_step(str(request.form.get("van", ""))[:40], request.form.get("giu") == "1")
    if view is None:
        return game_json({"loi": "Ván này đã hết hạn. Bấm Ván mới để chơi lại."}, 404)
    if view["done"]:
        vni = tro_choi.change_between(co_phieu.history_soft("VNINDEX"), date.fromisoformat(view["first"]),
                                      date.fromisoformat(view["last"]))
        view["vni"] = vni
    return game_json(view)


@app.post("/choi/danh-bai-thi-truong/luu")
def danh_bai_save():
    token = str(request.form.get("van", ""))[:40]
    result = tro_choi.round_result(token)
    if result is None or not tro_choi.mark_saved(token):
        return game_json({"loi": "Ván này chưa xong hay đã lưu rồi."}, 400)
    name = remember_name(request.form.get("ten", ""))
    best = tro_choi.save_score(get_db(), "danh-bai", tro_choi.week_key(today_vn()), visitor_id(), name, result["edge"],
                               detail=f"{result['code']} {result['first']} {result['last']}")
    return game_json({"luu": True, "tot_nhat": best})


# Cỗ máy thời gian: lịch sử giá dài (từ 2012) lấy riêng, giữ 12 giờ; mỗi khách chỉ làm trang tải vài mã mỗi giờ.
LONG_HISTORY = {}
LONG_HISTORY_TTL = 12 * 3600
LONG_HISTORY_FROM = date(2012, 1, 1)
THOI_GIAN_LIMITS = ((12, 3600), (40, 86400))


def long_history(code, allow_fetch):
    hit = LONG_HISTORY.get(code)
    if hit and time.time() - hit[0] < LONG_HISTORY_TTL:
        return hit[1]
    if not allow_fetch or os.environ.get("MARKET_ENABLED", "1") == "0":
        return hit[1] if hit else None
    start = int(datetime.combine(LONG_HISTORY_FROM, datetime.min.time(), timezone.utc).timestamp())
    try:
        rows = co_phieu.parse_history(co_phieu._get_json(co_phieu.HISTORY_URL.format(code=code, start=start, end=int(time.time()))))
    except Exception:
        rows = None
    if rows:
        LONG_HISTORY[code] = (time.time(), rows)
        while len(LONG_HISTORY) > 60:
            LONG_HISTORY.pop(next(iter(LONG_HISTORY)))
    return rows


def time_machine_chart(result, title):
    import bieu_do

    names = list(result["series"])
    by_month = {}
    for column, name in enumerate(names):
        for day, value in result["series"][name]:
            by_month.setdefault(day.strftime("%m/%Y"), [None] * len(names))[column] = round(value, 1)
    rows = []
    for month in sorted(by_month, key=lambda text: (text[3:], text[:2])):
        values = by_month[month]
        if all(value is not None for value in values):
            rows.append((month, values))
    if len(rows) < 2:
        return None
    figure = {"kind": "duong", "title": title, "unit": "triệu đồng", "source": "giá VNDirect (chỉ tính giá, chưa cộng cổ tức tiền mặt), lãi tiết kiệm giả định 6%/năm",
              "x_name": "Tháng", "series": names, "rows": rows, "places": [1] * len(names)}
    return bieu_do.figure(figure, "cmtg")


@app.get("/choi/co-may-thoi-gian")
def thoi_gian_page():
    today = today_vn()
    codes = sorted(vn30_codes())
    years = list(range(2013, today.year))
    code = str(request.args.get("ma", "")).upper()[:10]
    year = request.args.get("nam", type=int)
    money = request.args.get("tien", type=float)
    view = {"codes": codes, "years": years, "code": code if code in codes else "FPT", "year": year or 2018,
            "money": money or 10, "result": None, "chart": None, "error": None}
    if request.args:
        g.noindex = True
        if code not in codes or year not in years or not money or not 1 <= money <= 100_000:
            view["error"] = "Chọn một mã VN30, một năm từ 2013 tới năm ngoái và số tiền từ 1 tới 100.000 triệu đồng."
        else:
            missing = [name for name in (code, "VNINDEX") if long_history(name, False) is None]
            allowed = not missing or take_slot("thoi-gian", THOI_GIAN_LIMITS)
            stock, index = long_history(code, allowed), long_history("VNINDEX", allowed)
            if not stock or not index:
                view["error"] = "Chưa lấy được lịch sử giá lúc này. Thử lại sau ít phút nhé."
            else:
                result = tro_choi.time_machine({code: stock, "VN-Index": index}, date(year, 1, 1), money, today)
                if result is None:
                    view["error"] = f"Chưa đủ dữ liệu giá của {code} từ năm {year}. Thử năm sau đó."
                else:
                    for item in result["summary"]:
                        item.update(end_text=market.vn_number(item["end"], 1), gain_text=market.vn_number(item["gain"], 1),
                                    cagr_text=market.vn_number(item["cagr"], 1), drawdown_text=market.vn_number(item["drawdown"], 1))
                    view["result"] = result
                    view["chart"] = time_machine_chart(result, f"{market.vn_number(money, 0)} triệu đồng bỏ vào từ {result['first']:%d/%m/%Y}")
    return render_template("thoi_gian.html", **view)


@app.get("/choi/thong-doc")
def thong_doc_page():
    return render_template("thong_doc.html")


GO_PHIM_LIMITS = ((15, 3600), (60, 86400))


@app.get("/choi/go-phim")
def go_phim_page():
    texts = [post.get("text", "") for post in phan_tich.posts()]
    pool = tro_choi.sentences(texts)
    picks = random.SystemRandom().sample(pool, min(12, len(pool)))
    rows = tro_choi.board(get_db(), "go-phim", tro_choi.week_key(today_vn()), visitor_id())
    for row in rows:
        row["score_text"] = market.vn_number(row["score"], 0)
    return render_template("go_phim.html", sentences=picks, board=rows, name=game_name())


@app.post("/choi/go-phim/diem")
def go_phim_save():
    try:
        wpm = float(request.form.get("wpm", ""))
        accuracy = float(request.form.get("chinh_xac", ""))
    except ValueError:
        return game_json({"loi": "Điểm không hợp lệ."}, 400)
    if not (0 < wpm <= 200 and 0 <= accuracy <= 100):
        return game_json({"loi": "Điểm không hợp lệ."}, 400)
    if not take_slot("go-phim", GO_PHIM_LIMITS):
        return game_json({"loi": "Bạn lưu nhiều lần quá. Thử lại sau nhé."}, 429)
    net = round(wpm * accuracy / 100, 1)
    name = remember_name(request.form.get("ten", ""))
    best = tro_choi.save_score(get_db(), "go-phim", tro_choi.week_key(today_vn()), visitor_id(), name, net,
                               detail=f"{wpm:.0f} từ/phút, đúng {accuracy:.0f}%")
    return game_json({"luu": True, "tot_nhat": best, "diem": net})


# --- Tết Đinh Mùi (/tet): đếm ngược, pháo hoa mọi người cùng thấy (chỉ giữ trong bộ nhớ vài giây), thiệp Tết ---

GIAO_THUA = datetime(2027, 2, 6, 0, 0, tzinfo=TIMEZONE)
FIREWORKS = deque(maxlen=200)
FIREWORK_LOCK = threading.Lock()
FIREWORK_KEEP = 20
FIREWORK_GAP = 1.2
FIREWORK_LAST = {}
FIREWORK_COUNT = [0]
WISHES = ("An khang thịnh vượng", "Vạn sự như ý", "Sức khỏe dồi dào", "Tiền vào như nước", "Học hành tấn tới")


@app.get("/tet")
def tet_page():
    return render_template("tet.html", giao_thua=GIAO_THUA.isoformat(), wishes=enumerate(WISHES))


@app.post("/tet/phao-hoa")
def tet_fire():
    now = time.time()
    visitor = visitor_id()
    try:
        x = min(max(float(request.form.get("x", "0.5")), 0.0), 1.0)
        hue = int(request.form.get("mau", "0")) % 360
    except ValueError:
        return game_json({"loi": "Sai dữ liệu."}, 400)
    with FIREWORK_LOCK:
        if now - FIREWORK_LAST.get(visitor, 0) < FIREWORK_GAP:
            return game_json({"loi": "Chậm lại chút nhé."}, 429)
        FIREWORK_LAST[visitor] = now
        if len(FIREWORK_LAST) > 5000:
            FIREWORK_LAST.clear()
        FIREWORK_COUNT[0] += 1
        FIREWORKS.append({"id": FIREWORK_COUNT[0], "x": round(x, 3), "mau": hue, "luc": now, "khach": visitor})
    return game_json({"id": FIREWORK_COUNT[0]})


@app.get("/tet/phao-hoa.json")
def tet_fire_list():
    after = request.args.get("sau", type=int) or 0
    now = time.time()
    visitor = visitor_id()
    with FIREWORK_LOCK:
        items = [{"id": item["id"], "x": item["x"], "mau": item["mau"]} for item in FIREWORKS
                 if item["id"] > after and now - item["luc"] < FIREWORK_KEEP and item["khach"] != visitor]
        last = FIREWORK_COUNT[0]
    return game_json({"phao": items[-40:], "cuoi": last})


@app.get("/tet/thiep.png")
def tet_card():
    name = tro_choi.clean_name(request.args.get("ten", ""))
    if name == tro_choi.DEFAULT_NAME:
        name = "bạn"
    wish = WISHES[(request.args.get("loi", type=int) or 0) % len(WISHES)]
    data = og_image.tet_card(name, wish)
    if data is None:
        abort(404)
    response = Response(data, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=86400"
    response.headers["Content-Disposition"] = 'inline; filename="thiep-tet.png"'
    return response


# --- Con trỏ của mọi người (trang chủ): vị trí chuột giữ trong bộ nhớ 6 giây, không ghi xuống đĩa ---

CURSORS = {}
CURSOR_LOCK = threading.Lock()
CURSOR_KEEP = 6
CURSOR_GAP = 0.7
CURSOR_MAX = 300


def cursor_place():
    """Tên nơi khách đang ở (tiếng Việt, làm tròn tới thành phố) cho nhãn con trỏ. Không rõ thì "Khách"."""
    try:
        info = ip_nguon.lookup(str(visitor_ip()))
    except Exception:
        info = {}
    code = (info.get("country_code") or "").upper()
    if not code or not ban_do.known_country(code):
        return "Khách"
    lat, lon = info.get("lat"), info.get("lon")
    place = khach_ghe_tham.resolve(code, info.get("city") or "", info.get("region") or "",
                                   lat if isinstance(lat, (int, float)) else None, lon if isinstance(lon, (int, float)) else None)
    return (place or {}).get("name") or ban_do.country_name(code, "") or "Khách"


@app.post("/con-tro.json")
def cursors():
    now = time.time()
    visitor = visitor_id()
    try:
        x = min(max(float(request.form.get("x", "")), 0.0), 1.0)
        y = min(max(float(request.form.get("y", "")), 0.0), 1.0)
    except ValueError:
        return game_json({"loi": "Sai dữ liệu."}, 400)
    page = str(request.form.get("trang", "/"))[:60]
    with CURSOR_LOCK:
        mine = CURSORS.get(visitor)
        if mine and now - mine["luc"] < CURSOR_GAP:
            others = []
        else:
            place = mine["noi"] if mine else None
            CURSORS[visitor] = {"x": round(x, 4), "y": round(y, 4), "trang": page, "luc": now, "noi": place}
            for key in [key for key, item in CURSORS.items() if now - item["luc"] > CURSOR_KEEP]:
                del CURSORS[key]
            if len(CURSORS) > CURSOR_MAX:
                CURSORS.clear()
        others = [{"id": hashlib.sha256(key.encode()).hexdigest()[:8], "x": item["x"], "y": item["y"], "noi": item["noi"] or "Khách"}
                  for key, item in CURSORS.items() if key != visitor and item["trang"] == page][:20]
    if CURSORS.get(visitor) and CURSORS[visitor]["noi"] is None:
        CURSORS[visitor]["noi"] = cursor_place()
    return game_json({"khac": others})


# --- Tường pixel (tuong_pixel.py): 48 x 48 ô mọi khách cùng tô, mỗi người một ô mỗi phút ---


def pixel_visitor(create=False):
    """(mã khách, mã IP) cho tường pixel. Mã khách lấy từ chuỗi ngẫu nhiên giữ trong cookie phiên (site_session);
    chưa có chuỗi thì tạo khi create, không thì để trống. Không lưu IP thật, chỉ mã của visitor_id()."""
    token = session.get("tuong_pixel")
    if not tuong_pixel.valid_token(token):
        if not create:
            return "", visitor_id()
        token = tuong_pixel.new_token()
        session["tuong_pixel"] = token
    return tuong_pixel.visitor_hash(SECRET_KEY, token), visitor_id()


@app.get("/tuong-pixel")
def tuong_pixel_page():
    if is_terminal_client():
        return terminal_text(tuong_pixel.text(terminal_pen(), tuong_pixel.page_view(get_db(), "", "")))
    visitor, ip = pixel_visitor(create=True)
    return render_template("tuong_pixel.html", view=tuong_pixel.page_view(get_db(), visitor, ip))


@app.route("/tuong-pixel.json", methods=["GET", "POST"])
def tuong_pixel_json():
    """GET: cả tường, hoặc chỉ các ô đổi sau ?tu=<phiên>. POST (mã CSRF của trang): tô một ô, máy chủ giữ thời gian chờ."""
    db = get_db()
    if request.method == "GET":
        visitor, ip = pixel_visitor()
        wait = tuong_pixel.wait_left(db, visitor, ip, time.time())
        return json_response(tuong_pixel.state(db, tuong_pixel.parse_since(request.args.get("tu")), wait))
    cell = tuong_pixel.parse_paint(request.form)
    if cell is None:
        return json_response({"ok": False, "cho": 0, "loi": "Ô hoặc màu không hợp lệ."}, 400)
    visitor, ip = pixel_visitor(create=True)
    status, payload, notice = tuong_pixel.paint(db, *cell, visitor, ip)
    if notice:
        send_owner(notice)
    payload.update(tuong_pixel.state(db, tuong_pixel.parse_since(request.form.get("tu")), payload["cho"]))
    return json_response(payload, status)


@app.get("/tuong-pixel.png")
def tuong_pixel_png():
    """Ảnh tường lúc này, cho khách tắt JavaScript. Chỉ vẽ lại khi tường đã đổi."""
    current, data = tuong_pixel.current_png(get_db())
    response = Response(data, content_type="image/png")
    response.set_etag(f"phien-{current}")
    g.cache_control = "public, max-age=60"
    return response.make_conditional(request)


@app.get("/tuong-pixel/ngay/<day>.<kind>")
def tuong_pixel_day(day, kind):
    """Tua nhanh một ngày (GIF) và khung cuối của nó (PNG, cho người chọn giảm chuyển động)."""
    path = tuong_pixel.day_file(day, kind)
    if path is None:
        abort(404)
    g.cache_control = "public, max-age=86400"
    return send_file(path, mimetype=f"image/{kind}", conditional=True, etag=True, max_age=86400)


@app.get("/admin/tuong-pixel")
@admin_required
def admin_tuong_pixel():
    return render_template("admin_tuong_pixel.html", view=tuong_pixel.admin_view(get_db()))


@app.post("/admin/tuong-pixel/vung")
@admin_required
def admin_tuong_pixel_area():
    found = tuong_pixel.parse_area(request.form)
    if isinstance(found, str):
        flash(found + " Chưa đổi gì cả.", "error")
    else:
        changed = tuong_pixel.rollback_area(get_db(), *found)
        flash(f"Đã đưa vùng đó về lúc đã chọn, đổi {changed} ô." if changed
              else "Vùng đó đã đúng như lúc đã chọn, không ô nào phải đổi.", "ok")
    return redirect(url_for("admin_tuong_pixel"))


@app.post("/admin/tuong-pixel/khach")
@admin_required
def admin_tuong_pixel_visitor():
    code = request.form.get("ma", "").strip().lower()
    if not tuong_pixel.HASH.fullmatch(code):
        flash("Mã khách phải đủ 32 ký tự (0 tới 9, a tới f). Chưa đổi gì cả.", "error")
    else:
        changed = tuong_pixel.rollback_visitor(get_db(), code)
        flash(f"Đã bỏ nét của mã {code[:12]}, đổi {changed} ô.", "ok")
    return redirect(url_for("admin_tuong_pixel"))


@app.post("/admin/tuong-pixel/xoa-trang")
@admin_required
def admin_tuong_pixel_clear():
    changed = tuong_pixel.clear(get_db())
    flash(f"Đã xoá trắng tường ({changed} ô). Muốn lấy lại thì hoàn tác cả tường về lúc trước khi xoá.", "ok")
    return redirect(url_for("admin_tuong_pixel"))
