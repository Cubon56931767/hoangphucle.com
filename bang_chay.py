"""Bảng giá chạy: dải giá nhỏ chạy ngang dưới thanh menu ở mọi trang, và /bang-chay.json để số tự nhảy.

Không thêm nguồn nào. Chỉ đọc số máy chủ đang giữ sẵn: bảng giá của trang Thị trường (prices.py), VN-Index
(market.py) và bảng vĩ mô (vi_mo.py, bảng macro_auto do macro_loop lấy ở nền).
- Vẽ trang (mọi trang): chỉ đọc số đang có, không hỏi nguồn. Riêng lần đầu sau khi máy chủ khởi động (chưa hỏi
  nguồn lần nào) thì nhờ mỗi nguồn lấy một lần, để dải có số mà không phải chờ ai mở trang Thị trường.
- /bang-chay.json: trình duyệt chỉ hỏi khi tab đang mở và dải đang nằm trong màn hình, tức là có người đang xem.
  Lúc đó nhờ các nguồn lấy số mới ở nền, theo nhịp của bảng giá nhưng không nhanh hơn MIN_AGE giây một lần mỗi
  nguồn. Trang Thị trường vẫn giữ nhịp riêng (15 giây trong giờ giao dịch).
- Kết quả giữ CACHE_SECONDS giây, nên nhiều khách cùng xem thì máy chủ cũng chỉ tính một lần.
Ô nào lỗi hay thiếu số thì bỏ ô đó. Không còn ô nào thì trang không vẽ dải.
"""
import json
import logging
import math
import threading
import time
from datetime import date, datetime, timezone

from flask import Response, url_for

import prices
import vi_mo

log = logging.getLogger("site.bang_chay")

CACHE_SECONDS = 5
MIN_AGE = 60
REFRESH_LIVE = 30
REFRESH_IDLE = 60
DIRECTIONS = {"up": "up", "ceil": "up", "down": "down", "floor": "down"}
WORDS = {"up": "tăng", "down": "giảm"}


def _item(key, label, value, href, as_of, change="", direction="flat", note=""):
    direction = DIRECTIONS.get(direction, "flat")
    return {"key": key, "label": label, "note": note, "value": value, "change": change, "direction": direction,
            "word": WORDS.get(direction, "") if change else "", "as_of": as_of, "href": href}


def _fetched(feed):
    return feed["fetched_at"].isoformat(timespec="seconds")


def _today():
    return datetime.now(prices.TIMEZONE).date()


def _fresh(day):
    """Số của bảng vĩ mô: quá vi_mo.STALE_DAYS ngày thì không đưa lên dải."""
    return (_today() - date.fromisoformat(day)).days <= vi_mo.STALE_DAYS


def _percent_item(key, label, value, href, as_of, percent, note=""):
    if not isinstance(percent, (int, float)) or isinstance(percent, bool):
        return _item(key, label, value, href, as_of, note=note)
    direction = "up" if percent > 0 else "down" if percent < 0 else "flat"
    return _item(key, label, value, href, as_of, prices.signed(percent, 2, "%"), direction, note)


def _index_item(key, label, data, as_of, href):
    if not isinstance(data, dict) or not isinstance(data.get("value"), str) or not data["value"]:
        return None
    change = data.get("change") if isinstance(data.get("change"), str) else ""
    return _item(key, label, data["value"], href, as_of, change, data.get("direction"))


def vnindex(quote):
    """VN-Index của market.py. as_of là ngày của phiên (theo giờ UTC, như market.parse_history)."""
    if not isinstance(quote, dict) or not isinstance(quote.get("stamp"), (int, float)):
        return None
    day = datetime.fromtimestamp(quote["stamp"], timezone.utc).date().isoformat()
    return _index_item("vnindex", "VN-Index", quote, day, url_for("market_page"))


def vn30(feed):
    if not feed:
        return None
    return _index_item("vn30", "VN30", feed["data"], _fetched(feed), url_for("market_page", _anchor="vn30"))


def usd(feed, auto):
    """Giá bán USD của Vietcombank. Chưa có thì dùng USD/VND thị trường của bảng vĩ mô (VNDirect), kèm % đổi."""
    rate = next((rate for rate in feed["data"]["rates"] if rate.get("code") == "USD"), None) if feed else None
    if rate and rate.get("sell"):
        return _item("usd", "USD/VND", prices.money(rate["sell"]), url_for("market_page", _anchor="ty-gia"),
                     _fetched(feed), note="VCB bán")
    fx = auto.get("fx")
    if isinstance(fx, dict) and _fresh(fx["day"]):
        return _percent_item("usd", "USD/VND", prices.money(fx["close"]), url_for("macro_page", _anchor="ty-gia"),
                             fx["day"], fx.get("percent"), "thị trường")
    return None


def sjc(feed):
    """Giá bán vàng miếng SJC trong bảng của PNJ, triệu đồng một lượng. Không có dòng SJC thì bỏ, không lấy dòng khác."""
    if not feed:
        return None
    row = next((row for row in feed["data"]["rows"] if "SJC" in row.get("name", "").upper()), None)
    if not row or not row.get("sell"):
        return None
    return _item("sjc", "Vàng SJC", prices.money(row["sell"] / 1_000_000, 1) + " triệu",
                 url_for("market_page", _anchor="vang"), _fetched(feed), note="bán")


def bitcoin(feed):
    if not feed:
        return None
    coin = next((row for row in feed["data"] if row.get("symbol") == "BTC"), None)
    if not coin or not coin.get("usd"):
        return None
    return _percent_item("btc", "Bitcoin", prices.money(coin["usd"]) + " USD",
                         url_for("market_page", _anchor="tien-so"), _fetched(feed), coin.get("change"))


def movers(feed, codes):
    """Mã VN30 tăng mạnh nhất và giảm mạnh nhất. Chỉ tính mã đã khớp lệnh."""
    if not feed:
        return []
    basket = set(codes)
    rows = [row for row in feed["data"] if row.get("code") in basket and row.get("matched")
            and isinstance(row.get("percent"), (int, float)) and math.isfinite(row["percent"])]
    found = []
    best = max(rows, key=lambda row: row["percent"], default=None)
    if best and best["percent"] > 0:
        found.append(_mover("tang", best, "tăng nhất VN30", feed))
    worst = min(rows, key=lambda row: row["percent"], default=None)
    if worst and worst["percent"] < 0:
        found.append(_mover("giam", worst, "giảm nhất VN30", feed))
    return found


def _mover(key, row, note, feed):
    return _item(key, row["code"], prices.money(row["price"], 2), url_for("stock_page", code=row["code"]),
                 _fetched(feed), prices.signed(row["percent"], 2, "%"), row.get("state"), note)


def brent(auto):
    goods = auto.get("goods")
    oil = goods.get("GEN1ST_BRENT_OIL") if isinstance(goods, dict) else None
    if not isinstance(oil, dict) or not _fresh(oil["day"]):
        return None
    return _percent_item("brent", "Dầu Brent", prices.money(oil["close"], 2) + " USD",
                         url_for("macro_page", _anchor="hang-hoa"), oil["day"], oil.get("percent"))


def _safe(build, *args):
    """Một ô lỗi (nguồn đổi định dạng, số lạ) thì bỏ ô đó, không làm hỏng dải hay cả trang."""
    try:
        found = build(*args)
    except Exception as error:  # noqa: BLE001
        log.warning("Bỏ một ô của bảng giá chạy (%s): %s", build.__name__, type(error).__name__)
        return []
    if not found:
        return []
    return found if isinstance(found, list) else [found]


def _peek(source):
    """Gọi peek() nếu có. Đối tượng giả trong kiểm thử có thể chỉ có current(): khi đó coi như chưa có số."""
    reader = getattr(source, "peek", None)
    return reader() if callable(reader) else None


def _feed(source):
    value = _peek(source)
    return value if isinstance(value, dict) and "data" in value and "fetched_at" in value else None


class Ticker:
    def __init__(self, board, market_client, codes, db):
        # Giữ hàm trả về đối tượng, không giữ thẳng đối tượng: kiểm thử và bản xem thử thay được app.price_board.
        self._board = board
        self._market = market_client
        self._codes = codes
        self._db = db
        self._lock = threading.Lock()
        self._cached = None
        self._cached_at = None
        self._nudged_at = None

    def clear(self):
        with self._lock:
            self._cached = self._cached_at = self._nudged_at = None

    def _nudge(self, at_least):
        board = self._board()
        for source in (self._market(), board.index, board.stocks, board.fx, board.gold, board.crypto):
            nudge = getattr(source, "nudge", None)
            if not callable(nudge):
                continue
            try:
                nudge(at_least)
            except Exception as error:  # noqa: BLE001
                log.warning("Không nhờ được nguồn lấy số mới: %s", type(error).__name__)

    def _build(self):
        board = self._board()
        try:
            auto = vi_mo.load_auto(self._db())
        except Exception as error:  # noqa: BLE001
            log.warning("Không đọc được bảng vĩ mô cho bảng giá chạy: %s", type(error).__name__)
            auto = {}
        try:
            codes = list(self._codes())
        except Exception:  # noqa: BLE001
            codes = list(prices.DEFAULT_VN30)
        items = (
            _safe(vnindex, _peek(self._market()))
            + _safe(vn30, _feed(board.index))
            + _safe(usd, _feed(board.fx), auto)
            + _safe(sjc, _feed(board.gold))
            + _safe(bitcoin, _feed(board.crypto))
            + _safe(movers, _feed(board.stocks), codes)
            + _safe(brent, auto)
        )
        live = prices.in_session()
        return {
            "items": items,
            "live": live,
            "status": "Đang giao dịch" if live else "Ngoài giờ",
            "refresh": REFRESH_LIVE if live else REFRESH_IDLE,
            "generated_at": datetime.now(prices.TIMEZONE).isoformat(timespec="seconds"),
        }

    def _current(self, viewer):
        now = time.monotonic()
        with self._lock:
            # Có người đang xem (trình duyệt hỏi JSON): nhờ nguồn lấy số mới, nhiều nhất một lần mỗi CACHE_SECONDS.
            # Tách khỏi bộ nhớ đệm, để trang được mở liên tục cũng không làm dải đứng số.
            due = viewer and (self._nudged_at is None or now - self._nudged_at >= CACHE_SECONDS)
            if due:
                self._nudged_at = now
            cached = self._cached if self._cached_at is not None and now - self._cached_at < CACHE_SECONDS else None
        if due:
            self._nudge(MIN_AGE)
        if cached:
            return cached
        if not viewer:
            self._nudge(math.inf)  # Chỉ nguồn chưa hỏi lần nào (máy chủ vừa khởi động) mới được nhờ.
        try:
            view = self._build()
        except Exception as error:  # noqa: BLE001
            log.warning("Không dựng được bảng giá chạy: %s", type(error).__name__)
            view = {"items": [], "live": False, "status": "Ngoài giờ", "refresh": REFRESH_IDLE, "generated_at": ""}
        built = (view, json.dumps(view, ensure_ascii=False).encode("utf-8"))
        with self._lock:
            self._cached, self._cached_at = built, time.monotonic()
        return built

    def view(self):
        """Cho base.html (qua _bang_chay.html). Không có ô nào thì trả None và trang không vẽ dải."""
        view, _ = self._current(viewer=False)
        return view if view["items"] else None

    def json_view(self):
        _, body = self._current(viewer=True)
        return Response(body, content_type="application/json; charset=utf-8")


def init_app(app, board, market_client, codes, db):
    """Gắn /bang-chay.json và hàm bang_chay() cho mọi template. Các tham số là hàm, gọi lúc cần."""
    ticker = Ticker(board, market_client, codes, db)
    app.add_url_rule("/bang-chay.json", "bang_chay_json", ticker.json_view)
    app.context_processor(lambda: {"bang_chay": ticker.view})
    return ticker
