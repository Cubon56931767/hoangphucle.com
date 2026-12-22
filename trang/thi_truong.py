"""Thị trường và vĩ mô: bảng giá, bản đồ nhiệt, so sánh, lịch sử, vĩ mô, ASEAN, mô hình, lịch sự kiện và phản ứng thị trường,
danh mục mô phỏng, thẻ nhúng."""
import json
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from flask import Response, abort, g, get_template_attribute, redirect, render_template, request, url_for

import asean
import ban_chu
import ban_do_nhiet
import co_phieu
import cuoc_fed
import dich_vu
import lich
import lich_su_thi_truong
import lich_su_view
import loc_co_phieu
import mo_hinh
import phan_tich
import phan_ung
import portfolio
import prices
import so_sanh
import the_nhung
import vi_mo
from app import (
    SITE_URL, app, calendar_groups, extra_codes, get_db, is_admin, is_terminal_client, load_now_fields, load_trades,
    portfolio_capital, public_posts, terminal_pen, terminal_text, today_vn, vn30_codes,
)


THEO_DOI_MAX = 20


def portfolio_chart(rows, width=600, height=200, pad=8):
    """Hai đường, đều quy về 100 ở ngày đầu: danh mục và VN30. Trả về None khi chưa đủ hai ngày."""
    if len(rows) < 2:
        return None
    mine = [row["total"] / rows[0]["total"] * 100 for row in rows]
    market_line = [row["vn30"] / rows[0]["vn30"] * 100 for row in rows]
    low, high = min(mine + market_line), max(mine + market_line)
    span = (high - low) or 1

    def points(values):
        step = (width - 2 * pad) / (len(values) - 1)
        return " ".join(
            f"{pad + i * step:.1f},{pad + (high - value) / span * (height - 2 * pad):.1f}" for i, value in enumerate(values)
        )

    return {
        "width": width, "height": height, "mine": points(mine), "market": points(market_line),
        "mine_end": mine[-1] - 100, "market_end": market_line[-1] - 100,
        "first": rows[0]["day"], "last": rows[-1]["day"], "days": len(rows),
        "high": high, "low": low,
    }


def market_heat(choice):
    """Bản đồ nhiệt thị trường (ban_do_nhiet.py) cho sàn đang chọn. Vốn hoá và tên ngắn lấy ở nền, trang không chờ."""
    market, sectors = co_phieu.market_raw()
    return ban_do_nhiet.page(market, sectors, co_phieu.market_caps(market), choice, vn30_codes(),
                             co_phieu.listing_soft())


@app.get("/thi-truong")
def market_page():
    dich_vu.price_board.set_extra(extra_codes(get_db()))
    board = dich_vu.price_board.snapshot(vn30_codes())
    view = prices.view(board)
    heat = market_heat(request.args.get("san"))
    if is_terminal_client():
        return terminal_text(ban_chu.market_page(terminal_pen(), board, view, heat))
    latest = next(iter(public_posts()), None)
    return render_template("market.html", board=board, view=view, latest_analysis=latest,
                           whole=co_phieu.whole_market(), heat=heat, cards=ban_do_nhiet.index_cards(board, view),
                           moc_vi_mo=lich.upcoming(get_db(), today_vn()))


@app.get("/thi-truong/ban-do-nhiet.json")
def market_heat_json():
    """Phần Bản đồ nhiệt của trang Thị trường cho sàn khác (?san=), để static/ban-do-nhiet.js thay tại chỗ.
    Trả JSON nên không đếm thành một lượt xem trang."""
    heat = market_heat(request.args.get("san"))
    html = render_template("_ban_do_nhiet.html", heat=heat) if heat else ""
    g.cache_seconds = 60
    return Response(json.dumps({"html": html, "san": heat["choice"] if heat else ""}, ensure_ascii=False),
                    content_type="application/json; charset=utf-8")


@app.get("/vi-mo")
def macro_page():
    """Bảng vĩ mô: phần tự động do macro_loop lấy sẵn ở nền, phần nhập tay từ /admin/vi-mo. Trang chỉ đọc số đã lưu."""
    sections = vi_mo.view(get_db(), today_vn())
    if is_terminal_client():
        return terminal_text(ban_chu.macro_page(terminal_pen(), sections))
    return render_template("macro.html", sections=sections, stale_days=vi_mo.STALE_DAYS,
                           latest_analysis=next(iter(public_posts()), None), fed=cuoc_fed.view(),
                           moc_vi_mo=lich.upcoming(get_db(), today_vn()))


@app.get("/mo-hinh")
def mo_hinh_page():
    """Phòng mô hình (mo_hinh.py): CIP, lãi suất thực, trái phiếu, UIP, điền sẵn bằng số đã lưu, khách sửa được hết.
    ?dang=json: chỉ các phần đổi theo số (mo_hinh_phan.html) cho static/mo-hinh.js thay tại chỗ, không đếm lượt xem."""
    facts, history = mo_hinh.nguon(get_db(), dich_vu.price_board.fx.current())
    view = mo_hinh.trang(request.args, facts, today_vn(), history, phan_tich.glossary().get("vi", []))
    if request.args.get("dang") != "json":
        return render_template("mo_hinh.html", m=view)
    parts = {}
    for key in ("cip", "fisher", "trai_phieu", "uip"):
        parts[f"kq-{key}"] = str(get_template_attribute("mo_hinh_phan.html", f"ket_qua_{key}")(view))
        parts[f"noi-{key}"] = escape(view[key]["say"])
    nguon = get_template_attribute("mo_hinh_phan.html", "nguon")
    parts.update({f"nguon-{name}": str(nguon(field)) for name, field in view["fields"].items()})
    return Response(json.dumps({"parts": parts, "values": view["values"]}, ensure_ascii=False),
                    content_type="application/json; charset=utf-8")


@app.get("/vi-mo/asean")
def asean_page():
    """Việt Nam đặt cạnh các nước ASEAN: số IMF và Ngân hàng Thế giới do asean.loop lấy sẵn mỗi tuần. Trang chỉ đọc số đã lưu."""
    page = asean.view(get_db())
    if is_terminal_client():
        return terminal_text(asean.terminal(terminal_pen(), page))
    return render_template("asean.html", page=page)


@app.get("/lich")
def lich_page():
    """Lịch sự kiện 60 ngày tới. Lần đầu sau mỗi 12 tiếng có thể chờ khoảng một giây để lấy lịch từ VNDirect."""
    db = get_db()
    today = today_vn()
    admin = is_admin()
    groups, corporate_ok = calendar_groups(db, today, lich.WINDOW_DAYS, private=admin)
    return render_template(
        "lich.html", groups=groups, weeks=lich.grid(groups, today, lich.WINDOW_DAYS), corporate_ok=corporate_ok,
        admin=admin, days=lich.WINDOW_DAYS, group_names=lich.GROUPS,
        total=sum(len(group["events"]) for group in groups),
        codes=len({item["code"] for group in groups for item in group["events"] if item["code"]}),
        weekdays=lich.WEEKDAYS_SHORT, fed_page=lich.FED_PAGE, cpi_rule=lich.CPI_RULE,
        reaction=(phan_ung.load(today, wait=False) or {}).get("notes", {}),
        recent=lich.recent(db, today, [post for post in public_posts() if post["lang"] == "vi"]),
        ics_url=SITE_URL + url_for("lich_ics"),
    )


@app.get("/lich/vi-mo.ics")
def lich_ics():
    """Lịch vĩ mô dạng file .ics để thêm vào Google Calendar, Apple Calendar (lich.ics). Chỉ đọc bảng macro_events."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    g.cache_seconds = 3600
    response = Response(lich.ics(get_db(), today_vn(), SITE_URL, stamp), content_type="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = 'inline; filename="lich-vi-mo.ics"'
    return response


# Đăng ký trước /thi-truong/<code>. Werkzeug vốn đã ưu tiên đường dẫn cố định hơn đường dẫn có biến,
# và "so-sanh" có dấu gạch nên không bao giờ là mã hợp lệ (co_phieu.CODE).
@app.get("/thi-truong/so-sanh")
def stock_compare():
    """So sánh 2 đến 3 mã: giá đưa về cùng mốc 100 và bảng chỉ số đặt cạnh nhau (so_sanh.py)."""
    typed = request.args.getlist("ma")
    span = request.args.get("khung", "")
    span = span if span in co_phieu.SPANS else co_phieu.DEFAULT_SPAN
    codes, errors, notes = so_sanh.parse_codes(typed)
    if typed:
        g.noindex = True  # Mỗi tổ hợp mã là một địa chỉ riêng, không cho máy tìm kiếm lưu.
    joined = ",".join(codes)
    if codes and not errors and not notes and (typed != [joined] or request.args.get("khung", span) != span):
        # Gom về một dạng địa chỉ: ?ma=FPT,VNM&khung=1n (mã đã kiểm chỉ có chữ in hoa và số).
        return redirect(f"{url_for('stock_compare')}?ma={joined}&khung={span}")
    fallback = set(vn30_codes()) | set(extra_codes(get_db()))
    stocks = []
    for code in codes:
        info = co_phieu.company(code, fallback_codes=fallback)
        if info is None:
            errors.append(f"Không tìm thấy mã {code} trong danh sách cổ phiếu đang niêm yết. "
                          "Nếu chắc mã đúng, bạn thử lại sau ít phút.")
        else:
            stocks.append((code, info))
    compare = None
    if not errors and len(stocks) >= 2:
        board = dich_vu.price_board.stocks.current() or {}
        live = {row.get("code"): row for row in board.get("data") or [] if isinstance(row, dict)}
        compare = so_sanh.view(stocks, span, live)
    elif not errors and len(stocks) == 1:
        notes.append(f"Nhập thêm 1 hoặc 2 mã nữa để so sánh với {stocks[0][0]}.")
    return render_template("stock_compare.html", compare=compare, errors=errors, notes=notes,
                           fields=so_sanh.typed_fields(typed), span=span,
                           spans=[(key, label) for key, (label, _) in co_phieu.SPANS.items()])


@app.get("/thi-truong/loc")
def stock_screen():
    """Bộ lọc cổ phiếu (loc_co_phieu.py): lọc mọi mã có khớp lệnh theo P/E, P/B, ROE, cổ tức, vốn hoá.
    Chỉ đọc số đã có trong bộ nhớ; chỉ số chưa có thì lấy ở nền và trang báo đang lấy."""
    market, _ = co_phieu.market_raw()
    page = loc_co_phieu.view(market, loc_co_phieu.ratios_soft(market), request.args, vn30_codes(),
                             co_phieu.listing_soft())
    if any(request.args.get(name) for name in ("san", "sap", "chieu", *(field[0] for field in loc_co_phieu.FIELDS))):
        g.noindex = True  # Mỗi bộ lọc là một địa chỉ riêng, không cho máy tìm kiếm lưu.
    links = {sort: url_for("stock_screen", **loc_co_phieu.sort_link(request.args, sort)) for sort in loc_co_phieu.SORTS}
    return render_template("loc_co_phieu.html", page=page, sort_links=links)


@app.get("/thi-truong/theo-doi.json")
def watchlist_json():
    """Giá các mã khách đánh dấu theo dõi (static/theo-doi.js). Danh sách mã nằm trong trình duyệt của khách,
    chỉ gửi lên khi hỏi giá, máy chủ không lưu. Đọc giá phiên mới nhất đã có sẵn cho bản đồ nhiệt."""
    codes = []
    for code in request.args.get("ma", "")[:400].upper().split(","):
        code = code.strip()
        if co_phieu.CODE.fullmatch(code) and code not in codes:
            codes.append(code)
    codes = codes[:THEO_DOI_MAX]
    market, _ = co_phieu.market_raw()
    prices = (market or {}).get("prices", {})
    names = co_phieu.listing_soft() or {}
    rows = []
    for code in codes:
        price = prices.get(code)
        pct = price["pct"] if price else None
        rows.append({
            "code": code, "name": (names.get(code) or {}).get("short", ""), "floor": price["floor"] if price else "",
            "close": loc_co_phieu.cell_text("close", price["close"]) if price else "",
            "pct": loc_co_phieu.cell_text("pct", pct) if price else "",
            "dir": "up" if pct and pct > 0 else "down" if pct and pct < 0 else "ref",
            "url": url_for("stock_page", code=code),
        })
    day = "/".join(reversed(str((market or {}).get("day", "")).split("-")))
    g.cache_seconds = 60
    return Response(json.dumps({"rows": rows, "day": day}, ensure_ascii=False),
                    content_type="application/json; charset=utf-8")


@app.get("/thi-truong/lich-su")
def market_history_page():
    """Thị trường theo ngày: khối ngoại, độ rộng, nhóm ngành qua 20 hay 60 phiên đã lưu (lich_su_view.py).
    Trang chỉ đọc bảng thi_truong_ngay; bảng chưa có hay trống thì báo chưa có dữ liệu."""
    window = lich_su_view.window_of(request.args.get("phien", ""))
    page = lich_su_view.view(lich_su_view.load(get_db()), window)
    if is_terminal_client():
        return terminal_text(lich_su_view.text_page(terminal_pen(), page))
    return render_template("market_history.html", page=page, window=window, windows=lich_su_view.WINDOWS)


@app.get("/thi-truong/lich-su.txt")
def market_history_text():
    """Tuần qua bằng số, chữ trơn để chép vào bài viết hằng tuần."""
    days = lich_su_view.load(get_db(), lich_su_view.WEEK + 1)
    return terminal_text(lich_su_view.week_text(lich_su_view.week_summary(days)))


@app.get("/lich/phan-ung")
def phan_ung_page():
    """VN-Index quanh các lần Fed họp, công bố CPI (phan_ung.py). Lần đầu mỗi ngày có thể chờ vài giây lấy giá."""
    page = phan_ung.load(today_vn())
    if is_terminal_client():
        return terminal_text("\n".join(phan_ung.text_lines(page)) + "\n")
    return render_template("phan_ung.html", page=page, sources={**phan_ung.SOURCES, "cpi_rule": lich.CPI_RULE})


@app.get("/thi-truong/<code>")
def stock_page(code):
    """Biểu đồ giá, chỉ số cơ bản và báo cáo tài chính của một mã (co_phieu.py lấy từ VNDirect)."""
    if code != code.upper():
        # Chỉ giữ hai tham số trang dùng. Chép nguyên request.args thì ?code=... hay ?_method=... làm url_for lỗi 500.
        kept = {key: request.args[key] for key in ("khung", "ky") if key in request.args}
        return redirect(url_for("stock_page", code=code.upper(), **kept), code=301)
    info = co_phieu.company(code, fallback_codes=set(vn30_codes()) | set(extra_codes(get_db())))
    if info is None:
        abort(404)
    # Khối ngoại lấy cùng lúc với phần còn lại, không đợi xong mới bắt đầu: mã chưa có sẵn mở nhanh hơn.
    foreign = co_phieu.start_foreign(code)
    stocks = dich_vu.price_board.stocks.current() or {}
    live = next((row for row in stocks.get("data") or [] if row.get("code") == code), None)
    stock = co_phieu.view(code, info, request.args.get("khung", ""), request.args.get("ky", ""), live)
    return render_template("stock.html", stock=stock, foreign=foreign())


# --- Thẻ nhúng (the_nhung.py) ---


@app.get("/the")
def embed_page():
    return render_template("the_nhung.html", cards=the_nhung.gallery(SITE_URL), widths=the_nhung.WIDTHS,
                           picture=the_nhung.picture_snippet(SITE_URL))


@app.get("/the/<name>.svg")
def embed_card(name):
    """Ảnh SVG tự cập nhật. Chỉ đọc số trang đang có, không gọi nơi nào khác trong lúc trả lời.
    Không phải text/html nên count_view không đếm vào Thống kê."""
    if name not in the_nhung.CARDS:
        abort(404)
    theme, width = the_nhung.options(request.args)
    quote = dich_vu.market_client.current() if name != "phan-tich" else None
    post = next(iter(phan_tich.listed()), None) if name != "thi-truong" else None
    doing = [(field["label"], field["value"]) for field in load_now_fields()[0]
             if field["key"] in ("reading", "working_on")] if name == "tong-hop" else []
    svg, ready = the_nhung.draw(name, theme, width, quote=quote, post=post, doing=doing)
    g.the_nhung = the_nhung.CACHE_READY if ready else the_nhung.CACHE_WAITING
    return the_nhung.svg_response(svg, request)


@app.get("/thi-truong.json")
def market_live():
    """Số liệu mới cho trang Thị trường đang mở. Trình duyệt hỏi 15 đến 30 giây một lần rồi chỉ thay chữ."""
    view = prices.view(dich_vu.price_board.snapshot(vn30_codes()))
    return Response(json.dumps(view, ensure_ascii=False), content_type="application/json; charset=utf-8")


@app.get("/thi-truong/lich-su.json")
def market_history_json():
    """Số toàn thị trường đã lưu mỗi phiên (lich_su_thi_truong.py), cũ tới mới. ?ngay= số phiên, mặc định 60, tối đa 250.
    Chỉ đọc bảng thi_truong_ngay, không gọi VNDirect."""
    g.cache_seconds = 300
    text = lich_su_thi_truong.payload(get_db(), lich_su_thi_truong.days_param(request.args.get("ngay")))
    return Response(text, content_type="application/json; charset=utf-8")


@app.get("/danh-muc")
def portfolio_page():
    db = get_db()
    trades = load_trades(db)
    dich_vu.price_board.set_extra(extra_codes(db))
    dich_vu.price_board.snapshot(vn30_codes())  # Gọi để bảng giá tự cập nhật ở nền.
    try:
        result = portfolio.summary(trades, portfolio_capital(), dich_vu.price_board.quotes())
    except portfolio.TradeError:
        # Lệnh cũ không còn hợp lệ (ví dụ vừa giảm vốn). Trang không hỏng, chỉ báo.
        result = None
    history = db.execute("SELECT * FROM portfolio_daily ORDER BY day").fetchall()
    return render_template(
        "portfolio.html", trades=list(reversed(trades)), result=result, money=prices.money,
        chart=portfolio_chart(history),
        signed=prices.signed, fee=portfolio.FEE_RATE * 100, tax=portfolio.SELL_TAX * 100,
    )
