"""Bảng giá cho trang Thị trường: VN30, giá vàng PNJ, tỷ giá Vietcombank, tiền điện tử.

Khách không gọi các nguồn này. Chỉ máy chủ gọi, ở nền, rồi giữ số trong bộ nhớ. Trang luôn trả lời ngay
bằng số đang có. Nguồn nào lỗi thì chỉ phần đó báo "chưa lấy được", các phần khác vẫn hiện.

Các nguồn đều là API công khai nhưng không chính thức, có thể đổi định dạng bất cứ lúc nào. Mọi chỗ lạ
đều bị bỏ qua, không bao giờ hiện số sai lên trang. Muốn thử từng nguồn: python3 kiem_tra_nguon.py
"""
import json
import logging
import math
import re
import threading
import time
import urllib.request
from datetime import datetime
from xml.etree import ElementTree

import market
from gio import TIMEZONE
from spotify import tls_context

log = logging.getLogger("site.prices")

USER_AGENT = "hoangphucle.com (trang ca nhan)"
TIMEOUT_SECONDS = 8
BODY_MAX = 2 * 1024 * 1024

VN30_INDEX_URL = "https://dchart-api.vndirect.com.vn/dchart/history?symbol=VN30&resolution=D&from={start}&to={end}"
INDEX_URL = "https://dchart-api.vndirect.com.vn/dchart/history?symbol={symbol}&resolution=D&from={start}&to={end}"
# Bốn chỉ số ở đầu trang Thị trường: mã của dchart, tên hiện ra. Đã thử từng mã với dchart ngày 17/11/2026.
# VN30 lấy qua Board.index như trước; ba chỉ số còn lại mỗi chỉ số một Feed, cùng nhịp làm mới.
INDICES = (("VNINDEX", "VN-Index"), ("VN30", "VN30"), ("HNX", "HNX-Index"), ("UPCOM", "UPCoM-Index"))
STOCKS_URL = "https://bgapidatafeed.vps.com.vn/getliststockdata/{codes}"
# Trang của SJC có lớp chống bot nên máy chủ không đọc được. Bảng của PNJ có cả vàng miếng SJC.
GOLD_URL = "https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price?zone=00"
VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"
COINGECKO_URL = (
    "https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd,vnd&include_24hr_change=true"
)

# Tên hiện ra, mã viết tắt, mã của CoinGecko.
COINS = (
    ("Bitcoin", "BTC", "bitcoin"),
    ("Ethereum", "ETH", "ethereum"),
    ("BNB", "BNB", "binancecoin"),
    ("Solana", "SOL", "solana"),
    ("XRP", "XRP", "ripple"),
    ("Tether", "USDT", "tether"),
)
# Ngoại tệ hay dùng đứng đầu, còn lại theo thứ tự Vietcombank đưa.
FX_FIRST = ("USD", "EUR", "JPY", "GBP", "CNY", "KRW", "AUD", "SGD", "THB", "CAD", "CHF", "HKD")
STOCK_CODE = re.compile(r"[A-Z0-9]{3}")
# Rổ VN30 bạn đưa ngày 31/10/2026 (kỳ tháng 7/2026). Đổi được trong /admin, mục Hồ sơ.
DEFAULT_VN30 = (
    "ACB BCM BID BVH CTG FPT GAS GVR HDB HPG LPB MCH MBB MSN MWG "
    "SAB SHB SSB SSI STB TCB TCX VCB VHM VIB VIC VJC VNM VPB VRE"
).split()
VN30_SIZE_MAX = 40
TEXT_MAX = 80
GOLD_TO_DONG_PER_LUONG = 1000 * 10  # Nghìn đồng ra đồng, và một lượng bằng 10 chỉ.

# Mỗi nguồn: làm mới sau bao lâu khi đang và không đang giao dịch, và quá bao lâu thì coi như hỏng.
STOCK_REFRESH_LIVE = 15
STOCK_REFRESH_IDLE = 10 * 60
CRYPTO_REFRESH = 30
GOLD_REFRESH = 5 * 60
FX_REFRESH = 5 * 60
STALE_AFTER = {"stocks": 4 * 86400, "index": 7 * 86400, "gold": 3 * 86400, "fx": 4 * 86400, "crypto": 30 * 60}


def in_session(now=None):
    """Giờ khớp lệnh của HOSE: thứ Hai tới thứ Sáu, 9:00 đến 11:30 và 13:00 đến 15:00, giờ Việt Nam.
    Không tính ngày lễ, nên ngày lễ trang chỉ hỏi nguồn thường hơn một chút, không sai số liệu."""
    now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return 9 * 60 <= minutes <= 11 * 60 + 30 or 13 * 60 <= minutes <= 15 * 60


def _number(value):
    """Số hữu hạn, không phải True hay False. Chuỗi "84,500" hay "26.340,00" không nhận ở đây."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _text(value):
    return " ".join(value.split())[:TEXT_MAX] if isinstance(value, str) else ""


def _json(body):
    try:
        return json.loads(body)
    except (TypeError, ValueError, RecursionError):
        return None


# --- Cổ phiếu VN30 (VPS) ---


def clean_codes(text):
    """Danh sách mã do bạn dán vào /admin. Trả về None nếu có mã sai."""
    codes = [code for code in re.split(r"[\s,;]+", text.upper()) if code]
    if not codes or len(codes) > VN30_SIZE_MAX or not all(STOCK_CODE.fullmatch(code) for code in codes):
        return None
    return list(dict.fromkeys(codes))


def stock_state(price, ref, ceiling, floor):
    """Màu theo quy ước bảng giá Việt Nam: trần tím, sàn xanh lơ, tăng xanh, giảm đỏ, đứng giá vàng."""
    if ceiling and price >= ceiling:
        return "ceil"
    if floor and price <= floor:
        return "floor"
    if price > ref:
        return "up"
    if price < ref:
        return "down"
    return "ref"


def parse_stocks(body, codes):
    """Bảng giá VPS. Giá tính bằng nghìn đồng. Chưa khớp lệnh trong phiên thì lấy giá tham chiếu."""
    data = _json(body)
    if not isinstance(data, list):
        return None
    wanted = set(codes)
    rows = {}
    for item in data:
        if not isinstance(item, dict) or item.get("sym") not in wanted:
            continue
        ref, ceiling, floor = _number(item.get("r")), _number(item.get("c")), _number(item.get("f"))
        price = _number(item.get("lastPrice"))
        volume = _number(item.get("lot"))
        if not ref or ref <= 0:
            continue
        matched = bool(price and price > 0)
        price = price if matched else ref
        change = price - ref
        rows[item["sym"]] = {
            "code": item["sym"],
            "price": price,
            "ref": ref,
            "ceiling": ceiling,
            "floor": floor,
            "change": change,
            "percent": change / ref * 100,
            "volume": volume if volume and volume > 0 else 0,
            "matched": matched,
            "state": stock_state(price, ref, ceiling, floor) if matched else "ref",
        }
    # Thiếu quá nửa số mã thì coi như nguồn đã đổi định dạng, không hiện bảng nửa vời.
    if len(rows) < max(1, len(codes) // 2):
        return None
    return [rows[code] for code in codes if code in rows]


# --- Vàng (PNJ) ---


def parse_gold(body):
    """Bảng giá PNJ ở TP.HCM. PNJ viết nghìn đồng một chỉ, ví dụ 13900 nghĩa là 139.000.000 đồng một lượng."""
    data = _json(body)
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return None
    rows = []
    for item in data["data"]:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("tensp"))
        buy, sell = _number(item.get("giamua")), _number(item.get("giaban"))
        # Dòng chỉ thu mua để trống giá bán, bỏ qua.
        if not name or not buy or not sell:
            continue
        buy, sell = buy * GOLD_TO_DONG_PER_LUONG, sell * GOLD_TO_DONG_PER_LUONG
        # Giá một lượng vàng nằm trong khoảng này. Ngoài khoảng là PNJ đã đổi đơn vị.
        if not 10_000_000 <= buy <= 1_000_000_000 or sell < buy:
            continue
        rows.append({"name": name, "buy": buy, "sell": sell})
    if not rows:
        return None
    return {"rows": rows[:20], "time": _text(data.get("updateDate"))}


# --- Tỷ giá (Vietcombank) ---


def _vcb_number(text):
    """Vietcombank viết "26,340.00". Ô trống hoặc "-" nghĩa là không mua bán loại đó."""
    text = (text or "").strip().replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def parse_fx(body):
    raw = body.encode() if isinstance(body, str) else body
    # Không nhận khai báo DOCTYPE hay ENTITY: XML thật của Vietcombank không cần, và chặn được bom XML.
    if not isinstance(raw, bytes) or len(raw) > BODY_MAX or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        return None
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    rates = []
    for node in root.iter("Exrate"):
        code = (node.get("CurrencyCode") or "").strip().upper()
        sell = _vcb_number(node.get("Sell"))
        if not re.fullmatch(r"[A-Z]{3}", code) or not sell:
            continue
        rates.append({
            "code": code,
            "name": _text((node.get("CurrencyName") or "").title()),
            "buy": _vcb_number(node.get("Buy")),
            "transfer": _vcb_number(node.get("Transfer")),
            "sell": sell,
        })
    if not rates:
        return None
    rank = {code: index for index, code in enumerate(FX_FIRST)}
    rates.sort(key=lambda rate: rank.get(rate["code"], len(rank)))
    stamp = root.findtext("DateTime") or ""
    return {"rates": rates, "time": _text(stamp)}


# --- Tiền điện tử (CoinGecko) ---


def parse_crypto(body):
    data = _json(body)
    if not isinstance(data, dict):
        return None
    rows = []
    for name, symbol, key in COINS:
        item = data.get(key)
        if not isinstance(item, dict):
            continue
        usd, vnd, change = _number(item.get("usd")), _number(item.get("vnd")), _number(item.get("usd_24h_change"))
        if not usd or usd <= 0:
            continue
        rows.append({
            "name": name, "symbol": symbol, "usd": usd,
            "vnd": vnd if vnd and vnd > 0 else None,
            "change": change,
            "state": "flat" if change is None or abs(change) < 0.005 else ("up" if change > 0 else "down"),
        })
    return rows or None


# --- Lấy số ở nền ---


def http_get(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
        return response.read(BODY_MAX)


class Feed:
    """Một nguồn số liệu. current() trả lời ngay bằng số đang có, và cập nhật ở nền khi số đã cũ."""

    def __init__(self, name, fetch, refresh, stale_after, enabled=True):
        self.name = name
        self.fetch = fetch
        self.refresh = refresh  # Hàm trả về số giây, vì cổ phiếu cần nhanh hơn trong giờ giao dịch.
        self.stale_after = stale_after
        self.enabled = enabled
        self._value = None
        self._fetched_at = None  # Giờ thật (time.time) của lần lấy được số gần nhất.
        self._checked_at = None
        self._worker = None
        self._lock = threading.Lock()

    def current(self):
        if not self.enabled:
            return None
        with self._lock:
            stale = self._checked_at is None or time.monotonic() - self._checked_at > self.refresh()
            if stale and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._update, daemon=True)
                self._worker.start()
            value, fetched_at = self._value, self._fetched_at
        if value is None or time.time() - fetched_at > self.stale_after:
            return None
        return {"data": value, "fetched_at": datetime.fromtimestamp(fetched_at, TIMEZONE)}

    def peek(self):
        """Như current() nhưng không bao giờ hỏi nguồn. Dải giá chạy ở mọi trang (bang_chay.py) chỉ đọc số đang có."""
        if not self.enabled:
            return None
        with self._lock:
            value, fetched_at = self._value, self._fetched_at
        if value is None or time.time() - fetched_at > self.stale_after:
            return None
        return {"data": value, "fetched_at": datetime.fromtimestamp(fetched_at, TIMEZONE)}

    def nudge(self, at_least=0):
        """Lấy số mới ở nền, nhưng chỉ khi lần hỏi nguồn gần nhất đã cũ hơn cả refresh() lẫn at_least giây. Không chờ.
        at_least=math.inf: chỉ hỏi khi máy chủ chưa hỏi lần nào (vừa khởi động)."""
        if not self.enabled:
            return
        with self._lock:
            if self._checked_at is not None and time.monotonic() - self._checked_at <= max(self.refresh(), at_least):
                return
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._update, daemon=True)
                self._worker.start()

    def _update(self):
        try:
            value = self.fetch()
        except Exception as error:
            log.warning("Không lấy được %s: %s", self.name, type(error).__name__)
            value = None
        if value is None:
            log.warning("Số liệu %s có định dạng lạ, bỏ qua.", self.name)
        with self._lock:
            self._checked_at = time.monotonic()
            # Lần này lỗi thì giữ số cũ. current() tự ẩn khi đã quá cũ.
            if value is not None:
                self._value = value
                self._fetched_at = time.time()


class Board:
    def __init__(self, enabled=True):
        # Luồng chạy nền không đọc được cơ sở dữ liệu, nên trang truyền danh sách mã vào mỗi lần mở.
        self._codes = list(DEFAULT_VN30)
        # Mã ngoài VN30 cần giá: mã trong danh mục mô phỏng và mã đang đặt báo giá.
        self._extra = []
        self._codes_lock = threading.Lock()
        stock_refresh = lambda: STOCK_REFRESH_LIVE if in_session() else STOCK_REFRESH_IDLE  # noqa: E731
        self.index = Feed("chỉ số VN30", self._fetch_index, stock_refresh, STALE_AFTER["index"], enabled)
        self.indices = {
            symbol: Feed(f"chỉ số {name}", lambda symbol=symbol: self._fetch_symbol(symbol), stock_refresh,
                         STALE_AFTER["index"], enabled)
            for symbol, name in INDICES if symbol != "VN30"
        }
        self.stocks = Feed("giá VN30", self._fetch_stocks, stock_refresh, STALE_AFTER["stocks"], enabled)
        self.gold = Feed("giá vàng PNJ", self._fetch_gold, lambda: GOLD_REFRESH, STALE_AFTER["gold"], enabled)
        self.fx = Feed("tỷ giá Vietcombank", self._fetch_fx, lambda: FX_REFRESH, STALE_AFTER["fx"], enabled)
        self.crypto = Feed("tiền điện tử", self._fetch_crypto, lambda: CRYPTO_REFRESH, STALE_AFTER["crypto"], enabled)

    def codes(self):
        with self._codes_lock:
            return list(self._codes)

    def set_extra(self, codes):
        with self._codes_lock:
            self._extra = [code for code in dict.fromkeys(codes) if STOCK_CODE.fullmatch(code)][:VN30_SIZE_MAX]

    def fetch_codes(self):
        with self._codes_lock:
            return list(dict.fromkeys(self._codes + self._extra))

    def quotes(self):
        """Giá mọi mã đang có, kể cả ngoài VN30: {mã: dòng giá}."""
        stocks = self.stocks.current()
        return {row["code"]: row for row in stocks["data"]} if stocks else {}

    def snapshot(self, codes=None):
        if codes is not None:
            with self._codes_lock:
                self._codes = list(codes)
        codes = self.codes()
        stocks = self.stocks.current() if codes else None
        if stocks:
            # Bảng VN30 chỉ hiện mã trong rổ, đúng thứ tự. Thiếu quá nửa thì chờ lần lấy sau
            # (danh sách mã vừa đổi trong /admin).
            rows = {row["code"]: row for row in stocks["data"]}
            kept = [rows[code] for code in codes if code in rows]
            stocks = {**stocks, "data": kept} if len(kept) >= max(1, len(codes) // 2) else None
        return {
            "index": self.index.current(),
            "indices": {symbol: feed.current() for symbol, feed in self.indices.items()},
            "stocks": stocks,
            "codes": codes,
            "gold": self.gold.current(),
            "fx": self.fx.current(),
            "crypto": self.crypto.current(),
            "live": in_session(),
        }

    def _fetch_index(self):
        end = int(time.time())
        return market.parse_history(http_get(VN30_INDEX_URL.format(start=end - market.HISTORY_SECONDS, end=end)))

    def _fetch_symbol(self, symbol):
        end = int(time.time())
        return market.parse_history(http_get(INDEX_URL.format(symbol=symbol, start=end - market.HISTORY_SECONDS, end=end)))

    def _fetch_stocks(self):
        codes = self.fetch_codes()
        if not codes:
            return None
        return parse_stocks(http_get(STOCKS_URL.format(codes=",".join(codes))), codes)

    def _fetch_gold(self):
        return parse_gold(http_get(GOLD_URL))

    def _fetch_fx(self):
        return parse_fx(http_get(VCB_URL))

    def _fetch_crypto(self):
        return parse_crypto(http_get(COINGECKO_URL.format(ids=",".join(key for _, _, key in COINS))))


# --- Cách viết số cho trang ---


def money(value, decimals=0):
    return market.vn_number(value, decimals) if value is not None else "-"


def signed(value, decimals=2, suffix=""):
    if value is None:
        return "-"
    sign = "+" if value > 0 else ""
    return f"{sign}{market.vn_number(value, decimals)}{suffix}"


def short_volume(value):
    """Khối lượng: 12,3 tr hoặc 845 N, cho bảng vừa màn hình điện thoại."""
    if not value:
        return "-"
    if value >= 1_000_000:
        return f"{market.vn_number(value / 1_000_000, 1)} tr"
    if value >= 1_000:
        return f"{market.vn_number(value / 1_000, 0)} N"
    return market.vn_number(value, 0)


def since_text(moment, now=None):
    seconds = max(0, ((now or datetime.now(TIMEZONE)) - moment).total_seconds())
    if seconds < 60:
        return f"{int(seconds)} giây trước"
    if seconds < 3600:
        return f"{int(seconds // 60)} phút trước"
    if seconds < 86400:
        return f"{int(seconds // 3600)} giờ trước"
    return moment.strftime("%d/%m/%Y")


ARROWS = {"up": "▲ ", "ceil": "▲ ", "down": "▼ ", "floor": "▼ "}


def view(board, now=None):
    """Mọi con số trên trang Thị trường, đã viết sẵn thành chữ.

    Trang HTML và địa chỉ JSON (để số tự nhảy) đều đọc từ đây, nên hai bên không bao giờ lệch nhau.
    cells: chữ của từng ô. states: màu của từng dòng. shape: các bảng và các dòng đang có. Shape đổi
    (một bảng vừa có số, rổ VN30 vừa đổi) thì trình duyệt tải lại cả trang thay vì chỉ thay chữ.
    """
    now = now or datetime.now(TIMEZONE)
    cells, states, shape = {}, {}, []

    def stamp(key, feed):
        if feed:
            cells[f"m:{key}"] = f"Lấy lúc {feed['fetched_at'].strftime('%H:%M:%S')} ({since_text(feed['fetched_at'], now)})"

    index = board["index"]
    # Thẻ chỉ số đầu trang (VN-Index, VN30, HNX, UPCoM): giá trị, điểm và % so với phiên trước.
    feeds = {**(board.get("indices") or {}), "VN30": index}
    shown = [symbol for symbol, _ in INDICES if feeds.get(symbol)]
    for symbol in shown:
        data, key = feeds[symbol]["data"], f"x:{symbol}"
        states[key] = data["direction"]
        cells[f"{key}:value"] = data["value"]
        arrow = ARROWS.get(data["direction"], "■ ")
        cells[f"{key}:change"] = arrow + data["diff"] if data.get("diff") else arrow.strip()
        cells[f"{key}:pct"] = data["change"]
    if shown:
        shape.append("x:" + ",".join(shown))
        newest = max((feeds[symbol] for symbol in shown), key=lambda feed: feed["fetched_at"])
        stamp("chi-so", newest)
    if board["stocks"]:
        shape.append("stocks:" + ",".join(row["code"] for row in board["stocks"]["data"]))
        for row in board["stocks"]["data"]:
            key = f"s:{row['code']}"
            states[key] = row["state"]
            cells[f"{key}:price"] = money(row["price"], 2)
            cells[f"{key}:change"] = signed(row["change"], 2) if row["matched"] else "-"
            cells[f"{key}:percent"] = signed(row["percent"], 2, "%") if row["matched"] else "-"
            cells[f"{key}:ref"] = money(row["ref"], 2)
            cells[f"{key}:ceil"] = money(row["ceiling"], 2)
            cells[f"{key}:floor"] = money(row["floor"], 2)
            cells[f"{key}:volume"] = short_volume(row["volume"])
    stamp("vn30", board["stocks"] or index)
    if board["gold"]:
        rows = board["gold"]["data"]["rows"]
        shape.append("gold:" + str(len(rows)))
        for number, row in enumerate(rows):
            cells[f"g:{number}:buy"] = money(row["buy"])
            cells[f"g:{number}:sell"] = money(row["sell"])
        cells["g:time"] = board["gold"]["data"]["time"]
    stamp("gold", board["gold"])
    if board["fx"]:
        rates = board["fx"]["data"]["rates"]
        shape.append("fx:" + ",".join(rate["code"] for rate in rates))
        for rate in rates:
            for part in ("buy", "transfer", "sell"):
                cells[f"f:{rate['code']}:{part}"] = money(rate[part], 2)
        cells["f:time"] = board["fx"]["data"]["time"]
    stamp("fx", board["fx"])
    if board["crypto"]:
        rows = board["crypto"]["data"]
        shape.append("crypto:" + ",".join(row["symbol"] for row in rows))
        for row in rows:
            key = f"c:{row['symbol']}"
            states[key] = row["state"]
            cells[f"{key}:usd"] = money(row["usd"], 2 if row["usd"] < 1000 else 0)
            cells[f"{key}:vnd"] = money(row["vnd"])
            change = row["change"]
            cells[f"{key}:change"] = "-" if change is None else ARROWS.get(row["state"], "") + signed(change, 2, "%")
    stamp("crypto", board["crypto"])
    live = board["live"]
    return {
        "cells": cells,
        "states": states,
        "shape": "|".join(shape),
        "live": live,
        "refresh": 15 if live else 30,
        "codes": board["codes"],
    }


def from_env(enabled):
    return Board(enabled)

