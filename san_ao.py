"""Sàn giao dịch ảo (/choi/san-ao): mua bán giả định cổ phiếu, ETF, chứng chỉ quỹ, chứng quyền, trái phiếu niêm yết
và hợp đồng tương lai VN30 bằng giá thật, có bảng xếp hạng.

Nguồn giá: feed công khai của VPS (bgapidatafeed.vps.com.vn, không cần khoá), cùng nguồn với bảng VN30 của trang.
- /getlistallstock: danh sách mã và loại (S cổ phiếu, E quỹ ETF, U quỹ đóng, W chứng quyền, T và R trái phiếu, D phái sinh).
- /getliststockdata/<mã,...>: giá theo thời gian thực, đơn vị nghìn đồng: r tham chiếu, c trần, f sàn, lastPrice khớp gần
  nhất, g1..g3 ba giá mua tốt nhất "giá|khối lượng|...", g4..g6 ba giá bán tốt nhất, lot tổng khối lượng. Khối lượng
  tính theo đơn vị 10 chứng khoán (HPG có lot 2.196.720 tức khoảng 22 triệu cổ phiếu). Chứng quyền có thêm
  CWExcersisePrice (giá thực hiện, nghìn đồng), CWExerciseRatio ("1.7245:1" là 1,7245 chứng quyền đổi một cổ phiếu),
  CWMaturityDate và CWLastTradingDate ("20261221"). Mã đã qua ngày giao dịch cuối thì feed không trả về nữa.
- /getpsalldatalsnapshot/<mã,...>: như trên cho hợp đồng tương lai VN30 (giá là điểm, khối lượng là số hợp đồng),
  matureDate "19/11/2026". Mã kiểu 41I1GB000, tên "VN30 Index Futures 112026"; trang hiện là VN30F2611.
Đã gọi thử thật ngày 19/11/2026 bằng trình tải của trang (nguon_ngoai, có User-Agent riêng của trang). Khi bị hỏi
dồn dập, tường lửa của VPS trả một trang HTML báo lỗi thay cho JSON (máy thử bị chặn tạm như vậy), nên gặp lỗi là
trang ngừng hỏi một lúc (_failed), giá giữ chung 5 giây cho mọi khách, và lượt quét nhiều mã ở nền nghỉ giữa các lô.

Luật mô phỏng, gần sàn thật, có đơn giản hoá (trang ghi rõ cho khách):
- Khớp liên tục 9:15 tới 11:30 và 13:00 tới 14:30 ở HOSE, từ 9:00 ở HNX, UPCoM và phái sinh; UPCoM khớp tới 15:00.
  Từ 14:46 lệnh LO còn chờ ở HOSE, HNX và phái sinh được khớp theo giá đóng cửa nếu giá đặt chấp nhận được (như phiên ATC).
  Lệnh chưa khớp hết hiệu lực lúc 15:00. Lệnh đặt ngoài giờ chờ phiên kế tiếp. Không có lịch nghỉ lễ.
- Lệnh ăn vào ba mức giá tốt nhất của sổ lệnh thật, chỉ trong khối lượng đang chào, nên có thể khớp từng phần. Mỗi mức giá
  chỉ dùng được một lần cho tới khi sổ lệnh thật đổi, để không ai mua mãi ở một giá chào cũ.
- Lệnh MP (thị trường) khớp ngay phần có thể khớp, phần còn lại bị huỷ; UPCoM và trái phiếu chỉ có lệnh LO.
- Bước giá, lô và biên độ trần sàn theo sàn. Không bán khống cổ phiếu, không vay ký quỹ. Cổ phiếu, ETF, chứng quyền
  mua về T+2 mới bán được, trái phiếu T+1, phái sinh trong ngày.
- Phí 0,15% giá trị mỗi lần khớp, thuế bán 0,1%. Phái sinh 20.000 đồng mỗi hợp đồng mỗi chiều, hệ số nhân 100.000 đồng
  mỗi điểm, ký quỹ 17% giá trị hợp đồng; ký quỹ cần trên tài sản tới 80% thì không mở thêm được, tới 90% thì bị đóng
  hết vị thế phái sinh. Hợp đồng tới ngày đáo hạn được tất toán theo giá cuối ngày.
- Chứng quyền tới ngày đáo hạn được thanh toán bằng tiền: (giá cổ phiếu cơ sở trừ giá thực hiện) chia tỷ lệ chuyển đổi,
  lấy giá cơ sở mới nhất thay cho bình quân 5 phiên.
- Trái phiếu niêm yết rất ít giao dịch: khi sổ lệnh trống, lệnh khớp ở giá tham chiếu; chưa tính lãi coupon.
"""
import logging
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, time as day_time, timedelta

import nguon_ngoai
from gio import TIMEZONE

log = logging.getLogger("site.san_ao")

FEED = "https://bgapidatafeed.vps.com.vn"
START_CASH = 500_000_000
FEE = 0.0015
SELL_TAX = 0.001
FUTURE_FEE = 20_000
FUTURE_MULTIPLIER = 100_000
FUTURE_MARGIN = 0.17
OPEN_RATIO = 0.8
FORCE_RATIO = 0.9
VOLUME_UNIT = 10
QUOTE_TTL = 5.0
PAUSE_MIN = 60
PAUSE_MAX = 900
HELD_TTL = 20.0
LIST_TTL = 12 * 3600
LIST_RETRY = 300
# Sáng mỗi ngày giao dịch lấy lại danh sách mã và nhóm chứng quyền: hợp đồng tương lai, chứng quyền mới niêm yết từ sáng.
DAY_START = day_time(8, 30)
RIGHTS_MAX = 3
CODES_PER_CALL = 40
BOARD_MAX = 40
QTY_MAX = 500_000
FUTURE_QTY_MAX = 500
MATCH_SECONDS = 5
IDLE_SECONDS = 60
NAV_SECONDS = 600
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 12
KINDS = {"S": "Cổ phiếu", "E": "Quỹ ETF", "U": "Chứng chỉ quỹ", "W": "Chứng quyền", "T": "Trái phiếu", "R": "Trái phiếu",
         "D": "Hợp đồng tương lai"}
SETTLE_DAYS = {"T": 1, "R": 1, "D": 0}
BAND = {"HOSE": 0.07, "HNX": 0.10, "UPCOM": 0.15}

SCHEMA = """
CREATE TABLE IF NOT EXISTS san_ao_tk (
    id TEXT PRIMARY KEY,
    ten TEXT NOT NULL,
    khach TEXT NOT NULL,
    tien REAL NOT NULL,
    von REAL NOT NULL,
    tao_luc TEXT NOT NULL,
    nav REAL,
    nav_luc TEXT
);
CREATE TABLE IF NOT EXISTS san_ao_lenh (
    id INTEGER PRIMARY KEY,
    tk TEXT NOT NULL,
    ma TEXT NOT NULL,
    loai TEXT NOT NULL,
    chieu TEXT NOT NULL CHECK (chieu IN ('mua', 'ban')),
    kieu TEXT NOT NULL CHECK (kieu IN ('LO', 'MP', 'TT')),
    gia REAL,
    kl INTEGER NOT NULL,
    kl_khop INTEGER NOT NULL DEFAULT 0,
    gia_khop REAL,
    phi REAL NOT NULL DEFAULT 0,
    trang_thai TEXT NOT NULL CHECK (trang_thai IN ('cho', 'khop', 'huy', 'het')),
    ngay TEXT NOT NULL,
    tao_luc TEXT NOT NULL,
    khop_luc TEXT,
    ghi_chu TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS san_ao_lenh_tk ON san_ao_lenh (tk, id);
CREATE INDEX IF NOT EXISTS san_ao_lenh_cho ON san_ao_lenh (trang_thai);
CREATE TABLE IF NOT EXISTS san_ao_lo (
    id INTEGER PRIMARY KEY,
    tk TEXT NOT NULL,
    ma TEXT NOT NULL,
    loai TEXT NOT NULL,
    kl INTEGER NOT NULL,
    gia REAL NOT NULL,
    ve_ngay TEXT NOT NULL,
    han TEXT NOT NULL DEFAULT '',
    thuc_hien REAL NOT NULL DEFAULT 0,
    ty_le REAL NOT NULL DEFAULT 0,
    co_so TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS san_ao_lo_tk ON san_ao_lo (tk, ma);
"""


# --- Danh sách mã ---

_list = {"at": 0.0, "tried": 0.0, "items": {}}
_groups = {"at": 0.0, "tried": 0.0, "cw": [], "tp": []}
_quotes = {}
_used = {}
_pause = {"until": 0.0, "seconds": 0.0}
_lock = threading.Lock()


def _due(done, tried, ttl, retry):
    """Đã tới lúc hỏi lại chưa: lần lấy được gần nhất (done) cũ quá ttl giây, hoặc lấy từ trước DAY_START sáng nay.
    Lần hỏi gần nhất (tried) lỗi thì chờ retry giây mới hỏi tiếp."""
    now = time.time()
    if tried > done and now - tried < retry:
        return False
    if now - done >= ttl:
        return True
    cutoff = datetime.combine(datetime.now(TIMEZONE).date(), DAY_START, TIMEZONE).timestamp()
    return now >= cutoff > done


def _future_label(name):
    match = re.search(r"(\d{2})(\d{4})\s*$", name)
    return f"VN30F{match.group(2)[2:]}{match.group(1)}" if match else ""


def parse_list(rows):
    items = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        code, kind = str(row.get("stock_code", "")).upper(), row.get("type")
        if kind not in KINDS or not code.isalnum() or len(code) > 12:
            continue
        name = " ".join(str(row.get("name_vn") or code).split())[:90]
        shown = code
        if kind == "D":
            shown = _future_label(name) or code
            if shown != code:
                name = f"Hợp đồng tương lai VN30 tháng {shown[-2:]}/20{shown[-4:-2]}"
        exchange = str(row.get("post_to") or "").upper()[:8]
        items[code] = {"code": code, "label": shown, "name": name, "kind": kind, "exchange": exchange}
    return items


def instruments(fetch=True):
    """{mã: {"code", "label", "name", "kind", "exchange"}}; giữ LIST_TTL giây."""
    with _lock:
        if not _due(_list["at"], _list["tried"], LIST_TTL, LIST_RETRY):
            return _list["items"]
    if not fetch or not nguon_ngoai.network_on() or _paused():
        return _list["items"]
    with _lock:
        if not _due(_list["at"], _list["tried"], LIST_TTL, LIST_RETRY):  # Luồng khác vừa hỏi.
            return _list["items"]
        _list["tried"] = time.time()
    try:
        items = parse_list(nguon_ngoai.get_json(FEED + "/getlistallstock", timeout=20, limit=5_000_000))
    except Exception as error:
        log.warning("Không lấy được danh sách mã: %s", type(error).__name__)
        _failed(error)
        items = {}
    with _lock:
        if items:
            _list.update(at=time.time(), items=items)
        return _list["items"]


def label(code):
    item = instruments(False).get(code)
    return item["label"] if item else code


def find_code(text):
    """Mã người dùng gõ (kể cả VN30F2612) thành mã của feed, hay None."""
    text = re.sub(r"[^A-Z0-9]", "", str(text or "").upper())[:12]
    items = instruments()
    if text in items:
        return text
    return next((code for code, item in items.items() if item["label"] == text), None) if text else None


def search(text, limit=12):
    """Tìm mã theo chữ gõ: trùng mã trước, rồi mã bắt đầu bằng chữ đó, rồi tên chứa chữ đó."""
    text = " ".join(str(text or "").split()).upper()[:30]
    if not text:
        return []
    items = instruments()
    exact = [item for item in items.values() if item["label"] == text]
    start = [item for item in items.values() if item["label"].startswith(text) and item["label"] != text]
    named = [item for item in items.values() if text in item["name"].upper() and not item["label"].startswith(text)]
    start.sort(key=lambda item: (item["kind"] not in "SED", len(item["label"]), item["label"]))
    return (exact + start + named)[:limit]


# --- Giá ---


def _number(value, scale=1.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number * scale, 2) if number > 0 else None


def _levels(row, keys, scale, unit):
    levels = []
    for key in keys:
        parts = str(row.get(key) or "").split("|")
        try:
            price, volume = float(parts[0]) * scale, int(float(parts[1])) * unit
        except (ValueError, IndexError):
            continue
        if price > 0 and volume > 0:
            levels.append({"price": round(price, 2), "volume": volume})
    return levels


def _yyyymmdd(text):
    try:
        return datetime.strptime(str(text or ""), "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def _rights(items):
    """Sự kiện quyền (cổ tức, phát hành thêm) VPS kèm theo mã: vài dòng chữ ngắn, đã bỏ ký tự xuống dòng."""
    found = []
    for item in items if isinstance(items, list) else []:
        text = str(item.get("contentVi") or "") if isinstance(item, dict) else ""
        # VPS viết xuống dòng bằng hai ký tự \n. Trang không dùng dấu gạch dài nên đổi sang gạch ngắn.
        lines = [" ".join(part.split()).rstrip(" .;,") for part in re.split(r"\\[nr]|[\r\n]+", text.replace("\u2014", "-"))]
        text = ". ".join(line for line in lines if line)[:240]
        if text and text not in found:
            found.append(text)
    return found[:RIGHTS_MAX]


ISSUER_SKIP = {"CA", "EU", "CASH", "CALL", "PUT", "CW", "AM"}


def _issuer(name, underlying):
    """Tổ chức phát hành chứng quyền đọc từ tên VPS đưa. Mỗi công ty viết một kiểu:
    "Chứng quyền TCB/LPBS/Call/EU/Cash/6M/27", "Chứng quyền.FPT.VNDS.M.CA.T.6T.2026.1", "Chứng quyền ACB/5M-1/SSI/2026-02",
    "Chứng quyền SHB.9M.SSV.C.EU.Cash.26.02", "Chứng quyền FPT-HSC-MET18". Lấy chữ in hoa đầu tiên sau mã cơ sở
    mà không phải chữ mô tả kiểu chứng quyền. Tên không bắt đầu bằng "Chứng quyền" thì để trống."""
    match = re.match(r"\s*(?:Chứng quyền|CHUNG QUYEN)(.*)", str(name or ""), re.IGNORECASE)
    if not match:
        return ""
    for token in re.split(r"[\s./_-]+", match.group(1)):
        if 2 <= len(token) <= 8 and token.isalpha() and token.isupper() and token != underlying and token not in ISSUER_SKIP:
            return token
    return ""


def parse_quote(row, info):
    """Một dòng giá của VPS thành giá chuẩn: đồng (phái sinh giữ đơn vị điểm), khối lượng là số chứng khoán."""
    kind = info["kind"]
    scale, unit = (1.0, 1) if kind == "D" else (1000.0, VOLUME_UNIT)
    ref = _number(row.get("r"), scale)
    ceil, floor = _number(row.get("c"), scale), _number(row.get("f"), scale)
    if kind in "TR" and ref:  # VPS ghi trần 999999 và sàn 0 cho trái phiếu; trò chơi dùng biên 10% cho dễ hiểu.
        ceil, floor = float(round(ref * 1.1)), float(round(ref * 0.9))
    quote = {"code": info["code"], "label": info["label"], "name": info["name"], "kind": kind,
             "exchange": info["exchange"], "ref": ref, "ceil": ceil, "floor": floor,
             "last": _number(row.get("lastPrice"), scale), "high": _number(row.get("highPrice"), scale),
             "low": _number(row.get("lowPrice"), scale), "volume": int(_number(row.get("lot")) or 0) * unit,
             "bids": _levels(row, ("g1", "g2", "g3"), scale, unit), "asks": _levels(row, ("g4", "g5", "g6"), scale, unit),
             "at": time.time()}
    if kind != "D":
        # Giá mở cửa, giá bình quân, nước ngoài mua và bán (khối lượng của feed tính theo 10 chứng khoán như cột lot).
        quote.update(open=_number(row.get("openPrice"), scale), avg=_number(row.get("avePrice"), scale),
                     foreign_buy=int(_number(row.get("fBVol")) or 0) * unit,
                     foreign_sell=int(_number(row.get("fSVolume")) or 0) * unit)
    if kind in "SEU":
        quote["room"] = int(_number(row.get("fRoom")) or 0)
        quote["rights"] = _rights(row.get("rightInfos"))
    if kind == "W":
        ratio = str(row.get("CWExerciseRatio") or "").split(":")
        try:
            per_share = float(ratio[0]) / float(ratio[1])
        except (ValueError, IndexError, ZeroDivisionError):
            per_share = 0.0
        quote.update(strike=_number(row.get("CWExcersisePrice"), 1000.0) or 0.0, ratio=per_share,
                     underlying=info["code"][1:-4], last_day=_yyyymmdd(row.get("CWLastTradingDate")),
                     maturity=_yyyymmdd(row.get("CWMaturityDate")), issuer=_issuer(info["name"], info["code"][1:-4]))
    if kind == "D":
        try:
            quote["maturity"] = datetime.strptime(str(row.get("matureDate") or ""), "%d/%m/%Y").date().isoformat()
        except ValueError:
            quote["maturity"] = ""
        quote["open_interest"] = int(_number(row.get("oi")) or 0)
    return quote


def _paused():
    with _lock:
        return time.time() < _pause["until"]


def _failed(error):
    """Feed lỗi (hay tường lửa của VPS trả trang HTML): ngừng hỏi một lúc, lâu dần tới 15 phút, để không bị chặn hẳn."""
    with _lock:
        _pause["seconds"] = min(PAUSE_MAX, max(PAUSE_MIN, _pause["seconds"] * 2))
        _pause["until"] = time.time() + _pause["seconds"]
        seconds = _pause["seconds"]
    log.warning("Không lấy được giá (%s), ngừng hỏi VPS %d giây", type(error).__name__, seconds)


def _worked():
    with _lock:
        _pause["seconds"] = 0.0


def _fetch(codes, gap=0.0):
    """Hỏi VPS giá của các mã (đã có trong danh sách), theo lô CODES_PER_CALL mã, ghi vào bộ nhớ đệm.
    gap là số giây nghỉ giữa hai lô, cho các lượt hỏi nhiều mã ở nền."""
    items = instruments(False)
    codes = [code for code in codes if code in items]
    result = {}
    futures = [code for code in codes if items[code]["kind"] == "D"]
    others = [code for code in codes if items[code]["kind"] != "D"]
    for path, group in (("/getpsalldatalsnapshot/", futures), ("/getliststockdata/", others)):
        for start in range(0, len(group), CODES_PER_CALL):
            chunk = group[start:start + CODES_PER_CALL]
            if _paused():
                break
            if gap and start:
                time.sleep(gap)
            try:
                rows = nguon_ngoai.get_json(FEED + path + ",".join(chunk), timeout=8, limit=3_000_000)
            except Exception as error:
                _failed(error)
                break
            _worked()
            for row in rows if isinstance(rows, list) else []:
                code = str(row.get("sym", "")).upper() if isinstance(row, dict) else ""
                if code in items:
                    result[code] = parse_quote(row, items[code])
    with _lock:
        _quotes.update(result)
        while len(_quotes) > 4000:
            _quotes.pop(next(iter(_quotes)))
    return result


def quotes(codes, max_age=QUOTE_TTL, cap=200):
    """{mã: giá} cho các mã hợp lệ, giữ max_age giây. Hỏi lỗi thì dùng bản cũ nếu còn."""
    items = instruments()
    wanted = [code for code in dict.fromkeys(str(code).upper() for code in codes) if code in items][:cap]
    now = time.time()
    result, stale = {}, []
    with _lock:
        for code in wanted:
            hit = _quotes.get(code)
            if hit and now - hit["at"] < max_age:
                result[code] = hit
            else:
                stale.append(code)
    if stale and nguon_ngoai.network_on() and not _paused():
        result.update(_fetch(stale))
    with _lock:
        for code in stale:
            if code not in result and code in _quotes:
                result[code] = _quotes[code]
    return result


def remember(quote):
    """Cho kiểm thử: đặt sẵn một mã cùng giá của nó, như vừa hỏi feed xong."""
    with _lock:
        _list["items"][quote["code"]] = {key: quote[key] for key in ("code", "label", "name", "kind", "exchange")}
        _list["at"] = _list["at"] or time.time()
        _quotes[quote["code"]] = dict(quote, at=time.time() + 3600)


def forget_all():
    """Cho kiểm thử: quên hết danh sách mã, giá và các mức giá đã dùng."""
    with _lock:
        _list.update(at=0.0, tried=0.0, items={})
        _groups.update(at=0.0, tried=0.0, cw=[], tp=[])
        _pause.update(until=0.0, seconds=0.0)
        _quotes.clear()
        _used.clear()


def refresh_groups():
    """Chứng quyền và trái phiếu còn giao dịch (feed có trả giá), xếp theo khối lượng. Gọi 12 tiếng một lần."""
    items = instruments()
    year = int(datetime.now(TIMEZONE).strftime("%y"))
    warrants = [code for code, item in items.items() if item["kind"] == "W" and code[-4:-2].isdigit()
                and int(code[-4:-2]) >= year - 1]
    bonds = [code for code, item in items.items() if item["kind"] in "TR"]
    with _lock:
        _groups["tried"] = time.time()
    found = _fetch(warrants + bonds, gap=1.0) if (warrants or bonds) and nguon_ngoai.network_on() else {}
    today = datetime.now(TIMEZONE).date().isoformat()
    cw = sorted(((code, quote["underlying"], quote["volume"]) for code, quote in found.items()
                 if quote["kind"] == "W" and (not quote["last_day"] or quote["last_day"] >= today)),
                key=lambda row: (-row[2], row[0]))
    tp = sorted(((code, quote["volume"]) for code, quote in found.items() if quote["kind"] in "TR"),
                key=lambda row: (-row[1], row[0]))
    with _lock:
        if cw or tp:
            _groups.update(at=time.time(), cw=cw, tp=[code for code, _ in tp])
    return len(cw), len(tp)


def group_codes(group, vn30, base=""):
    """Mã của một nhóm trên bảng giá (tối đa BOARD_MAX mã)."""
    items = instruments()
    if group == "vn30":
        return [code for code in vn30 if code in items][:BOARD_MAX]
    if group == "etf":
        return sorted(code for code, item in items.items() if item["kind"] in "EU")[:BOARD_MAX]
    if group == "ps":
        return sorted((code for code, item in items.items() if item["kind"] == "D"), key=lambda code: items[code]["label"])
    with _lock:
        if group == "cw":
            return [code for code, under, _ in _groups["cw"] if not base or under == base][:BOARD_MAX]
        if group == "tp":
            return list(_groups["tp"][:BOARD_MAX])
    return []


def warrant_bases():
    with _lock:
        return sorted({under for _, under, _ in _groups["cw"]})


def board_row(quote):
    """Một dòng của bảng giá cho trình duyệt."""
    last = quote["last"]
    change = round(last - quote["ref"], 2) if last and quote["ref"] else None
    row = {key: quote[key] for key in ("code", "label", "name", "kind", "exchange", "ref", "ceil", "floor", "last", "high",
                                       "low", "volume", "bids", "asks")}
    row.update(change=change, percent=round(change / quote["ref"] * 100, 2) if change is not None else None,
               tick=tick(last or quote["ref"] or 0, quote), lot=lot(quote), mp=allows_market_order(quote))
    for key in ("open", "avg", "foreign_buy", "foreign_sell", "room", "rights", "strike", "ratio", "underlying",
                "last_day", "maturity", "issuer", "open_interest"):
        if key in quote:
            row[key] = quote[key]
    return row


def underlyings(quote_of):
    """Mã cơ sở của các chứng quyền trong một nhóm giá, để hỏi giá kèm."""
    return list(dict.fromkeys(quote["underlying"] for quote in quote_of.values()
                              if quote["kind"] == "W" and quote.get("underlying")))


def enrich(row, base_quote=None, index=None, today=None):
    """Thêm các cột riêng của từng loại vào một dòng bảng giá, như bảng giá của công ty chứng khoán:
    chứng quyền có giá cổ phiếu cơ sở, giá hòa vốn, trạng thái ITM/ATM/OTM và giá trị nội tại;
    hợp đồng tương lai có chỉ số VN30, độ lệch (basis) và số ngày tới đáo hạn."""
    today = today or datetime.now(TIMEZONE).date()
    if row["kind"] == "W" and row.get("strike") and row.get("ratio"):
        price = row["last"] or row["ref"]
        if price:
            row["breakeven"] = round(row["strike"] + price * row["ratio"], 2)
        spot = base_quote and (base_quote["last"] or base_quote["ref"])
        if spot:
            row.update(base_price=spot, base_ref=base_quote["ref"],
                       intrinsic=round(max(0.0, spot - row["strike"]) / row["ratio"], 2),
                       moneyness="ITM" if spot > row["strike"] else "OTM" if spot < row["strike"] else "ATM")
    if row["kind"] == "D":
        price = row["last"] or row["ref"]
        if index and price:
            row.update(index=index, basis=round(price - index, 2))
        if row.get("maturity"):
            try:
                row["days_left"] = (datetime.strptime(row["maturity"], "%Y-%m-%d").date() - today).days
            except ValueError:
                pass
    return row


def still_trading(quote, today):
    """Hợp đồng tương lai và chứng quyền đã qua ngày giao dịch cuối thì không hiện trên bảng giá nữa."""
    last_day = quote.get("last_day") if quote["kind"] == "W" else quote.get("maturity") if quote["kind"] == "D" else ""
    return not last_day or last_day >= today.isoformat()


# --- Luật sàn ---


def tick(price, quote):
    kind, exchange = quote["kind"], quote["exchange"]
    if kind == "D":
        return 0.1
    if kind in "TR":
        return 1.0
    if exchange == "HOSE" and kind in "EUW":
        return 10.0
    if exchange == "HOSE":
        return 10.0 if price < 10_000 else (50.0 if price < 50_000 else 100.0)
    return 100.0


def lot(quote):
    return {"D": 1, "W": 10}.get(quote["kind"], 100)


def allows_market_order(quote):
    return quote["exchange"] != "UPCOM" and quote["kind"] not in "TR"


def stage(now, quote):
    """"lien_tuc" khi đang khớp liên tục, "atc" từ 14:46 tới 15:00 (khớp theo giá đóng cửa), hay None."""
    local = now.astimezone(TIMEZONE)
    if local.weekday() >= 5:
        return None
    clock = local.time()
    upcom = quote["exchange"] == "UPCOM" and quote["kind"] != "D"
    start = day_time(9, 15) if quote["exchange"] == "HOSE" and quote["kind"] != "D" else day_time(9, 0)
    end = day_time(15, 0) if upcom else day_time(14, 30)
    if start <= clock < day_time(11, 30) or day_time(13, 0) <= clock < end:
        return "lien_tuc"
    if not upcom and day_time(14, 46) <= clock < day_time(15, 0):
        return "atc"
    return None


def session_day(now):
    """Ngày của phiên mà lệnh đặt lúc này thuộc về: hôm nay nếu chưa quá 15:00 ngày thường, không thì ngày thường kế tiếp."""
    local = now.astimezone(TIMEZONE)
    day = local.date()
    if local.weekday() < 5 and local.time() < day_time(15, 0):
        return day
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def market_status(now):
    """(đang trong phiên, câu mô tả)."""
    local = now.astimezone(TIMEZONE)
    clock = local.time()
    if local.weekday() >= 5:
        return False, "Cuối tuần, sàn nghỉ. Lệnh đặt bây giờ chờ phiên sáng thứ Hai."
    if clock < day_time(8, 45):
        return False, "Chưa vào phiên. Lệnh đặt bây giờ chờ phiên sáng nay."
    if clock < day_time(11, 30):
        return True, "Phiên sáng đang chạy."
    if clock < day_time(13, 0):
        return False, "Nghỉ trưa, 13:00 khớp tiếp."
    if clock < day_time(15, 0):
        return True, "Phiên chiều đang chạy."
    if local.weekday() == 4:
        return False, "Đã đóng cửa. Lệnh đặt bây giờ chờ phiên sáng thứ Hai."
    return False, "Đã đóng cửa. Lệnh đặt bây giờ chờ phiên sáng mai."


def add_trading_days(day, count):
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def price_band(quote, now):
    """Khoảng giá được đặt. Lệnh cho phiên sau (đặt ngoài giờ) chưa biết trần sàn mới nên lấy rộng quanh giá gần nhất."""
    local = now.astimezone(TIMEZONE)
    same_session = local.weekday() < 5 and day_time(9, 0) <= local.time() < day_time(15, 0)
    if same_session and quote["ceil"] and quote["floor"]:
        return quote["floor"], quote["ceil"]
    base = quote["last"] or quote["ref"]
    if not base:
        return None, None
    if quote["kind"] == "W":
        return 10.0, base * 3
    width = 0.07 if quote["kind"] == "D" else (0.10 if quote["kind"] in "TR" else BAND.get(quote["exchange"], 0.15))
    return base * (1 - width), base * (1 + width)


# --- Tài khoản ---


def new_code():
    return "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))


def clean_code(text):
    text = re.sub(r"[^A-Z0-9]", "", str(text or "").upper())
    return text if len(text) == CODE_LENGTH and all(letter in CODE_LETTERS for letter in text) else ""


def show_code(code):
    return "-".join(code[start:start + 4] for start in range(0, len(code), 4))


def new_account(db, name, visitor, now):
    code = new_code()
    db.execute("INSERT INTO san_ao_tk (id, ten, khach, tien, von, tao_luc) VALUES (?, ?, ?, ?, ?, ?)",
               (code, name, visitor, START_CASH, START_CASH, now.isoformat(timespec="seconds")))
    return code


def account_row(db, account):
    return db.execute("SELECT * FROM san_ao_tk WHERE id = ?", (account,)).fetchone() if account else None


def codes_for(db, account):
    """Mã cần giá để định giá và kiểm tra lệnh của một tài khoản: đang giữ, cổ phiếu cơ sở, đang có lệnh chờ."""
    codes = [row[0] for row in db.execute("SELECT DISTINCT ma FROM san_ao_lo WHERE tk = ?", (account,))]
    codes += [row[0] for row in db.execute("SELECT DISTINCT co_so FROM san_ao_lo WHERE tk = ? AND co_so != ''", (account,))]
    codes += [row[0] for row in db.execute("SELECT DISTINCT ma FROM san_ao_lenh WHERE tk = ? AND trang_thai = 'cho'",
                                           (account,))]
    return list(dict.fromkeys(codes))


def mark(item, quote, quote_of):
    """Giá để định giá một vị thế: giá khớp gần nhất; chứng quyền đã ngừng giao dịch thì lấy giá trị nội tại."""
    if quote and (quote["last"] or quote["ref"]):
        return quote["last"] or quote["ref"]
    if item["kind"] == "W" and item.get("base"):
        base = quote_of.get(item["base"])
        spot = base and (base["last"] or base["ref"])
        if spot and item["ratio"]:
            return max(0.0, spot - item["strike"]) / item["ratio"]
    return item["avg"]


def holdings(db, account, today):
    """{mã: {"qty", "sellable", "avg", "kind", ...}}; phái sinh qty có dấu (âm là bán trước)."""
    result = {}
    for row in db.execute("SELECT * FROM san_ao_lo WHERE tk = ? ORDER BY id", (account,)):
        item = result.setdefault(row["ma"], {"qty": 0, "sellable": 0, "cost": 0.0, "kind": row["loai"], "due": row["han"],
                                             "strike": row["thuc_hien"], "ratio": row["ty_le"], "base": row["co_so"]})
        item["qty"] += row["kl"]
        item["cost"] += row["kl"] * row["gia"]
        if row["ve_ngay"] <= today.isoformat():
            item["sellable"] += row["kl"]
    for item in result.values():
        item["avg"] = item["cost"] / item["qty"] if item["qty"] else 0.0
    return {code: item for code, item in result.items() if item["qty"]}


def funds(db, account, today, quote_of, skip_order=None):
    """Tiền của tài khoản: tiền mặt, ký quỹ phái sinh, lãi lỗ phái sinh chưa chốt, tiền giữ cho lệnh chờ, sức mua."""
    row = account_row(db, account)
    positions = holdings(db, account, today)
    margin = profit = 0.0
    for code, item in positions.items():
        if item["kind"] == "D":
            price = mark(item, quote_of.get(code), quote_of)
            margin += abs(item["qty"]) * price * FUTURE_MULTIPLIER * FUTURE_MARGIN
            profit += (price - item["avg"]) * item["qty"] * FUTURE_MULTIPLIER
    held_cash = held_margin = 0.0
    for order in db.execute("SELECT * FROM san_ao_lenh WHERE tk = ? AND trang_thai = 'cho'", (account,)):
        if order["id"] == skip_order or order["kieu"] != "LO":
            continue
        left = order["kl"] - order["kl_khop"]
        if order["loai"] == "D":
            held_margin += left * order["gia"] * FUTURE_MULTIPLIER * FUTURE_MARGIN
            held_cash += left * FUTURE_FEE
        elif order["chieu"] == "mua":
            held_cash += left * order["gia"] * (1 + FEE)
    power = row["tien"] + profit - (margin + held_margin) / OPEN_RATIO - held_cash
    return {"cash": row["tien"], "margin": margin, "profit": profit, "held": held_cash + held_margin, "power": power,
            "positions": positions}


def valuation(db, account, today, quote_of):
    """Giá trị tài khoản: tiền + chứng khoán theo giá mới nhất + lãi lỗ phái sinh chưa chốt."""
    row = account_row(db, account)
    money = funds(db, account, today, quote_of)
    value = row["tien"] + money["profit"]
    lines = []
    for code, item in sorted(money["positions"].items(), key=lambda pair: label(pair[0])):
        price = mark(item, quote_of.get(code), quote_of)
        if item["kind"] == "D":
            pnl = (price - item["avg"]) * item["qty"] * FUTURE_MULTIPLIER
            worth = abs(item["qty"]) * price * FUTURE_MULTIPLIER
        else:
            worth = price * item["qty"]
            pnl = (price - item["avg"]) * item["qty"]
            value += worth
        lines.append({"code": code, "label": label(code), "kind": item["kind"], "qty": item["qty"],
                      "sellable": abs(item["qty"]) if item["kind"] == "D" else item["sellable"],
                      "avg": item["avg"], "price": price, "worth": worth, "pnl": pnl,
                      "pnl_pct": (price / item["avg"] - 1) * 100 * (1 if item["qty"] > 0 else -1) if item["avg"] else 0.0,
                      "due": item["due"]})
    return {"cash": row["tien"], "nav": value, "margin": money["margin"], "power": money["power"], "held": money["held"],
            "start": row["von"], "gain": (value / row["von"] - 1) * 100, "positions": lines}


# --- Đặt lệnh ---


def check_order(db, account, side, kind_of_order, price, qty, quote, now, quote_of):
    """Câu báo lỗi nếu lệnh không hợp lệ theo luật sàn và tài khoản, hay None."""
    kind = quote["kind"]
    size = lot(quote)
    top = FUTURE_QTY_MAX if kind == "D" else QTY_MAX
    if qty <= 0 or qty > top or qty % size:
        return f"Khối lượng phải là bội của {size} và không quá {top:,} một lệnh.".replace(",", ".")
    session = session_day(now).isoformat()
    if kind == "W" and quote.get("last_day") and quote["last_day"] < session:
        return "Chứng quyền này đã qua ngày giao dịch cuối."
    if kind == "D" and quote.get("maturity") and quote["maturity"] < session:
        return "Hợp đồng này đã đáo hạn."
    if kind_of_order == "MP":
        if not allows_market_order(quote):
            return "Mã này chỉ nhận lệnh LO (giới hạn)."
        if stage(now, quote) != "lien_tuc":
            return "Lệnh MP chỉ đặt được trong giờ khớp liên tục. Ngoài giờ hãy dùng lệnh LO."
    else:
        if price is None or price <= 0:
            return "Nhập giá đặt."
        low, high = price_band(quote, now)
        if low and not low - 1e-6 <= price <= high + 1e-6:
            return "Giá phải nằm trong biên độ trần sàn."
        step = tick(price, quote)
        if abs(price / step - round(price / step)) > 1e-6:
            shown = f"{step:g}".replace(".", ",")
            return f"Giá phải là bội của bước giá {shown} {'điểm' if kind == 'D' else 'đồng'}."
    money = funds(db, account, now.astimezone(TIMEZONE).date(), quote_of)
    levels = quote["asks"] if side == "mua" else quote["bids"]
    if kind == "D":
        current = money["positions"].get(quote["code"], {}).get("qty", 0)
        signed = qty if side == "mua" else -qty
        grow = max(0, abs(current + signed) - abs(current))
        at = price or (levels[-1]["price"] if levels else quote["last"] or quote["ref"] or 0)
        need = grow * at * FUTURE_MULTIPLIER * FUTURE_MARGIN / OPEN_RATIO + qty * FUTURE_FEE
        if money["power"] < need:
            return "Không đủ tiền ký quỹ cho hợp đồng tương lai (ký quỹ cần phải dưới 80% tài sản)."
        return None
    if side == "mua":
        at = price or (levels[-1]["price"] if levels else quote["ceil"] or quote["ref"] or 0)
        if money["power"] < at * qty * (1 + FEE):
            return "Không đủ sức mua (đã trừ tiền giữ cho lệnh mua đang chờ và ký quỹ phái sinh)."
        return None
    have = money["positions"].get(quote["code"], {}).get("sellable", 0)
    waiting = db.execute("SELECT COALESCE(SUM(kl - kl_khop), 0) FROM san_ao_lenh WHERE tk = ? AND ma = ? AND chieu = 'ban' "
                         "AND trang_thai = 'cho'", (account, quote["code"])).fetchone()[0]
    if have - waiting < qty:
        return "Không đủ chứng khoán để bán. Chứng khoán mua về T+2 mới bán được, và không được bán khống."
    return None


def place(db, account, side, kind_of_order, price, qty, quote, now, quote_of):
    """Ghi lệnh rồi thử khớp ngay. Trả (mã lệnh, câu báo lỗi hay None)."""
    error = check_order(db, account, side, kind_of_order, price, qty, quote, now, quote_of)
    if error:
        return None, error
    cursor = db.execute(
        "INSERT INTO san_ao_lenh (tk, ma, loai, chieu, kieu, gia, kl, trang_thai, ngay, tao_luc) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'cho', ?, ?)",
        (account, quote["code"], quote["kind"], side, kind_of_order, price if kind_of_order == "LO" else None, qty,
         session_day(now).isoformat(), now.isoformat(timespec="seconds")))
    order_id = cursor.lastrowid
    phase = stage(now, quote)
    if phase:
        fill(db, order_by_id(db, order_id), quote, now, phase, quote_of)
    if kind_of_order == "MP":
        db.execute("UPDATE san_ao_lenh SET trang_thai = 'huy', ghi_chu = ? WHERE id = ? AND trang_thai = 'cho'",
                   ("Phần chưa khớp của lệnh thị trường bị huỷ", order_id))
    return order_id, None


def order_by_id(db, order_id):
    return db.execute("SELECT * FROM san_ao_lenh WHERE id = ?", (order_id,)).fetchone()


def cancel(db, account, order_id):
    cursor = db.execute("UPDATE san_ao_lenh SET trang_thai = 'huy', ghi_chu = 'Bạn đã huỷ' "
                        "WHERE id = ? AND tk = ? AND trang_thai = 'cho'", (order_id, account))
    return cursor.rowcount > 0


# --- Khớp lệnh ---


def _depth(quote, side, limit, want, size, market_order):
    """Kế hoạch ăn vào sổ lệnh thật: [(khoá mức giá, khối lượng, giá)], chỉ trong khối lượng còn trống."""
    levels = quote["asks"] if side == "mua" else quote["bids"]
    plan, left = [], want
    with _lock:
        for level in levels:
            if not market_order and (level["price"] > limit + 1e-9 if side == "mua" else level["price"] < limit - 1e-9):
                break
            key = (quote["code"], side, level["price"], level["volume"])
            take = min(level["volume"] - _used.get(key, 0), left) // size * size
            if take > 0:
                plan.append((key, take, level["price"]))
                left -= take
            if left == 0:
                break
    return plan


def _use(plan):
    with _lock:
        for key, take, _ in plan:
            _used[key] = _used.get(key, 0) + take
        while len(_used) > 20_000:
            _used.pop(next(iter(_used)))


def fill(db, order, quote, now, phase, quote_of):
    """Khớp hết hay một phần một lệnh chờ theo giá lúc này. Trả số lượng vừa khớp."""
    left = order["kl"] - order["kl_khop"]
    if left <= 0 or order["trang_thai"] != "cho":
        return 0
    side, kind, account = order["chieu"], order["loai"], order["tk"]
    market_order = order["kieu"] == "MP"
    plan = []
    if phase == "atc":
        close = quote["last"]
        if market_order or not close or not (order["gia"] >= close if side == "mua" else order["gia"] <= close):
            return 0
        qty, price = left, close
    elif kind in "TR" and not (quote["asks"] if side == "mua" else quote["bids"]):
        ref = quote["ref"]
        if not ref or not (market_order or (order["gia"] >= ref if side == "mua" else order["gia"] <= ref)):
            return 0
        qty, price = left, ref
    else:
        plan = _depth(quote, side, order["gia"], left, lot(quote), market_order)
        qty = sum(take for _, take, _ in plan)
        if not qty:
            return 0
        price = sum(take * at for _, take, at in plan) / qty
    today = now.astimezone(TIMEZONE).date()
    if kind == "D":
        fee = FUTURE_FEE * qty
        current = holdings(db, account, today).get(order["ma"], {"qty": 0, "avg": 0.0})
        signed = qty if side == "mua" else -qty
        realized = 0.0
        if current["qty"] and (current["qty"] > 0) != (signed > 0):
            closing = min(abs(signed), abs(current["qty"]))
            realized = (price - current["avg"]) * closing * (1 if current["qty"] > 0 else -1) * FUTURE_MULTIPLIER
        db.execute("UPDATE san_ao_tk SET tien = tien + ? - ? WHERE id = ?", (realized, fee, account))
        _apply_future(db, account, order["ma"], signed, price, quote.get("maturity", ""))
    elif side == "mua":
        value = price * qty
        fee = value * FEE
        if funds(db, account, today, quote_of, skip_order=order["id"])["power"] < value + fee:
            db.execute("UPDATE san_ao_lenh SET trang_thai = 'huy', ghi_chu = 'Không đủ sức mua lúc khớp' WHERE id = ?",
                       (order["id"],))
            return 0
        db.execute("UPDATE san_ao_tk SET tien = tien - ? WHERE id = ?", (value + fee, account))
        settle_day = add_trading_days(today, SETTLE_DAYS.get(kind, 2))
        db.execute("INSERT INTO san_ao_lo (tk, ma, loai, kl, gia, ve_ngay, han, thuc_hien, ty_le, co_so) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (account, order["ma"], kind, qty, price * (1 + FEE), settle_day.isoformat(), quote.get("maturity", ""),
                    quote.get("strike", 0.0), quote.get("ratio", 0.0), quote.get("underlying", "")))
    else:
        value = price * qty
        fee = value * (FEE + SELL_TAX)
        if not _take_lots(db, account, order["ma"], qty, today):
            db.execute("UPDATE san_ao_lenh SET trang_thai = 'huy', ghi_chu = 'Không đủ chứng khoán lúc khớp' WHERE id = ?",
                       (order["id"],))
            return 0
        db.execute("UPDATE san_ao_tk SET tien = tien + ? WHERE id = ?", (value - fee, account))
    _use(plan)
    done = order["kl_khop"] + qty
    average = ((order["gia_khop"] or 0) * order["kl_khop"] + price * qty) / done
    db.execute("UPDATE san_ao_lenh SET kl_khop = ?, gia_khop = ?, phi = phi + ?, khop_luc = ?, trang_thai = ? WHERE id = ?",
               (done, round(average, 2), fee, now.isoformat(timespec="seconds"), "khop" if done >= order["kl"] else "cho",
                order["id"]))
    return qty


def _take_lots(db, account, code, qty, today):
    """Bán: lấy từ các lô đã về, lô cũ trước."""
    lots = db.execute("SELECT id, kl FROM san_ao_lo WHERE tk = ? AND ma = ? AND ve_ngay <= ? ORDER BY ve_ngay, id",
                      (account, code, today.isoformat())).fetchall()
    if sum(row["kl"] for row in lots) < qty:
        return False
    for row in lots:
        if qty <= 0:
            break
        take = min(qty, row["kl"])
        if take == row["kl"]:
            db.execute("DELETE FROM san_ao_lo WHERE id = ?", (row["id"],))
        else:
            db.execute("UPDATE san_ao_lo SET kl = kl - ? WHERE id = ?", (take, row["id"]))
        qty -= take
    return True


def _apply_future(db, account, code, signed, price, maturity):
    """Phái sinh giữ một dòng mỗi hợp đồng: kl có dấu, gia là giá vốn bình quân của phần đang mở."""
    row = db.execute("SELECT id, kl, gia FROM san_ao_lo WHERE tk = ? AND ma = ?", (account, code)).fetchone()
    if row is None:
        db.execute("INSERT INTO san_ao_lo (tk, ma, loai, kl, gia, ve_ngay, han) VALUES (?, ?, 'D', ?, ?, '', ?)",
                   (account, code, signed, price, maturity))
        return
    qty, avg = row["kl"], row["gia"]
    new_qty = qty + signed
    if new_qty == 0:
        db.execute("DELETE FROM san_ao_lo WHERE id = ?", (row["id"],))
    elif (qty > 0) == (signed > 0):
        db.execute("UPDATE san_ao_lo SET kl = ?, gia = ? WHERE id = ?", (new_qty, (avg * qty + price * signed) / new_qty, row["id"]))
    elif (new_qty > 0) == (qty > 0):
        db.execute("UPDATE san_ao_lo SET kl = ? WHERE id = ?", (new_qty, row["id"]))
    else:
        db.execute("UPDATE san_ao_lo SET kl = ?, gia = ? WHERE id = ?", (new_qty, price, row["id"]))


def _record(db, account, code, kind, side, qty, price, fee, now, note):
    """Ghi một dòng tất toán (đáo hạn hay bị đóng vị thế) vào sổ lệnh để khách thấy."""
    stamp = now.isoformat(timespec="seconds")
    db.execute("INSERT INTO san_ao_lenh (tk, ma, loai, chieu, kieu, gia, kl, kl_khop, gia_khop, phi, trang_thai, ngay, "
               "tao_luc, khop_luc, ghi_chu) VALUES (?, ?, ?, ?, 'TT', ?, ?, ?, ?, ?, 'khop', ?, ?, ?, ?)",
               (account, code, kind, side, round(price, 2), qty, qty, round(price, 2), fee,
                now.astimezone(TIMEZONE).date().isoformat(), stamp, stamp, note))


def expire_day(db, now):
    """15:00 (hay sang ngày mới) lệnh chờ của phiên đó hết hiệu lực, như lệnh trong ngày ở sàn thật."""
    local = now.astimezone(TIMEZONE)
    today = local.date().isoformat()
    closed = 1 if local.time() >= day_time(15, 0) else 0
    db.execute("UPDATE san_ao_lenh SET trang_thai = 'het', ghi_chu = 'Hết hiệu lực cuối phiên' WHERE trang_thai = 'cho' "
               "AND (ngay < ? OR (ngay = ? AND ?))", (today, today, closed))


def settle(db, now, quote_of):
    """Tất toán hợp đồng tương lai và chứng quyền tới ngày đáo hạn (sau 14:46). Trả số vị thế đã tất toán."""
    local = now.astimezone(TIMEZONE)
    today = local.date().isoformat()
    after_close = local.time() >= day_time(14, 46)
    done = 0
    for row in db.execute("SELECT * FROM san_ao_lo WHERE loai IN ('D', 'W') AND han != '' AND han <= ?", (today,)).fetchall():
        if row["han"] == today and not after_close:
            continue
        if row["loai"] == "D":
            quote = quote_of.get(row["ma"])
            price = (quote and (quote["last"] or quote["ref"])) or row["gia"]
            db.execute("UPDATE san_ao_tk SET tien = tien + ? WHERE id = ?",
                       ((price - row["gia"]) * row["kl"] * FUTURE_MULTIPLIER, row["tk"]))
            _record(db, row["tk"], row["ma"], "D", "ban" if row["kl"] > 0 else "mua", abs(row["kl"]), price, 0.0, now,
                    "Tất toán khi hợp đồng đáo hạn")
        else:
            base = quote_of.get(row["co_so"])
            spot = base and (base["last"] or base["ref"])
            if not spot or not row["ty_le"]:
                continue
            price = max(0.0, spot - row["thuc_hien"]) / row["ty_le"]
            db.execute("UPDATE san_ao_tk SET tien = tien + ? WHERE id = ?", (price * row["kl"], row["tk"]))
            _record(db, row["tk"], row["ma"], "W", "ban", row["kl"], price, 0.0, now,
                    "Chứng quyền đáo hạn, thanh toán bằng tiền theo giá cổ phiếu cơ sở")
        db.execute("DELETE FROM san_ao_lo WHERE id = ?", (row["id"],))
        done += 1
    return done


def margin_calls(db, now, quote_of):
    """Tài khoản có ký quỹ cần từ 90% tài sản trở lên: đóng hết vị thế phái sinh theo giá khớp gần nhất."""
    today = now.astimezone(TIMEZONE).date()
    closed = 0
    for (account,) in db.execute("SELECT DISTINCT tk FROM san_ao_lo WHERE loai = 'D'").fetchall():
        money = funds(db, account, today, quote_of)
        equity = money["cash"] + money["profit"]
        if not money["margin"] or money["margin"] < FORCE_RATIO * equity:
            continue
        for code, item in money["positions"].items():
            if item["kind"] != "D":
                continue
            price = mark(item, quote_of.get(code), quote_of)
            fee = FUTURE_FEE * abs(item["qty"])
            db.execute("UPDATE san_ao_tk SET tien = tien + ? - ? WHERE id = ?",
                       ((price - item["avg"]) * item["qty"] * FUTURE_MULTIPLIER, fee, account))
            db.execute("DELETE FROM san_ao_lo WHERE tk = ? AND ma = ?", (account, code))
            _record(db, account, code, "D", "ban" if item["qty"] > 0 else "mua", abs(item["qty"]), price, fee, now,
                    "Bị đóng vị thế vì ký quỹ cần vượt 90% tài sản")
            closed += 1
        db.execute("UPDATE san_ao_lenh SET trang_thai = 'huy', ghi_chu = 'Huỷ khi bị đóng vị thế' "
                   "WHERE tk = ? AND loai = 'D' AND trang_thai = 'cho'", (account,))
    return closed


def match_pending(db, now, quote_of):
    """Một vòng khớp: hết hạn lệnh cũ, khớp lệnh chờ, tất toán đáo hạn, đóng vị thế thiếu ký quỹ. Trả số lệnh có khớp."""
    expire_day(db, now)
    filled = 0
    for order in db.execute("SELECT * FROM san_ao_lenh WHERE trang_thai = 'cho' ORDER BY id").fetchall():
        quote = quote_of.get(order["ma"])
        phase = stage(now, quote) if quote else None
        if phase and fill(db, order, quote, now, phase, quote_of):
            filled += 1
    settle(db, now, quote_of)
    margin_calls(db, now, quote_of)
    return filled


def save_nav(db, account, nav, now):
    db.execute("UPDATE san_ao_tk SET nav = ?, nav_luc = ? WHERE id = ?", (nav, now.isoformat(timespec="seconds"), account))


def refresh_navs(db, now, quote_of):
    """Tính lại giá trị mọi tài khoản cho bảng xếp hạng."""
    today = now.astimezone(TIMEZONE).date()
    accounts = [row[0] for row in db.execute("SELECT id FROM san_ao_tk")]
    for account in accounts:
        save_nav(db, account, valuation(db, account, today, quote_of)["nav"], now)
    return len(accounts)


def leaderboard(db, account=None, limit=20):
    """Xếp theo phần trăm lãi so với vốn ban đầu, chỉ tài khoản đã có lệnh khớp. Trả (bảng, dòng của bạn, số người)."""
    rows = db.execute(
        "SELECT t.id, t.ten, t.nav, t.von, COUNT(l.id) AS so_lenh FROM san_ao_tk t "
        "JOIN san_ao_lenh l ON l.tk = t.id AND l.kl_khop > 0 AND l.kieu != 'TT' "
        "WHERE t.nav IS NOT NULL GROUP BY t.id").fetchall()
    ranked = sorted(rows, key=lambda row: (-(row["nav"] / row["von"]), row["id"]))
    board = [{"rank": index + 1, "name": row["ten"], "nav": row["nav"], "gain": (row["nav"] / row["von"] - 1) * 100,
              "trades": row["so_lenh"], "mine": row["id"] == account} for index, row in enumerate(ranked)]
    mine = next((item for item in board if item["mine"]), None)
    return board[:limit], mine, len(board)


def orders(db, account, limit=40):
    rows = db.execute("SELECT * FROM san_ao_lenh WHERE tk = ? ORDER BY id DESC LIMIT ?", (account, limit)).fetchall()
    return [{"id": row["id"], "code": row["ma"], "label": label(row["ma"]), "kind": row["loai"], "side": row["chieu"],
             "type": row["kieu"], "price": row["gia"], "qty": row["kl"], "filled": row["kl_khop"],
             "fill_price": row["gia_khop"], "fee": row["phi"], "status": row["trang_thai"], "day": row["ngay"],
             "at": row["tao_luc"], "note": row["ghi_chu"]} for row in rows]


# --- Chạy nền ---


def step(db_path, now, last_nav):
    """Một lượt của vòng nền. Hỏi giá trước, rồi mới giữ khoá ghi của cơ sở dữ liệu trong lúc khớp."""
    db = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        pending = [row[0] for row in db.execute("SELECT DISTINCT ma FROM san_ao_lenh WHERE trang_thai = 'cho'")]
        risky = [row[0] for row in db.execute("SELECT DISTINCT ma FROM san_ao_lo WHERE loai IN ('D', 'W')")]
        risky += [row[0] for row in db.execute("SELECT DISTINCT co_so FROM san_ao_lo WHERE co_so != ''")]
        nav_due = time.time() - last_nav >= NAV_SECONDS
        if not pending and not risky and not nav_due:
            return last_nav
        quote_of = quotes(pending, QUOTE_TTL, cap=2000)
        quote_of.update(quotes(risky, HELD_TTL, cap=2000))
        if nav_due:
            held = [row[0] for row in db.execute("SELECT DISTINCT ma FROM san_ao_lo")]
            quote_of.update(quotes([code for code in held if code not in quote_of], 60, cap=2000))
        db.execute("BEGIN IMMEDIATE")
        try:
            match_pending(db, now, quote_of)
            if nav_due:
                refresh_navs(db, now, quote_of)
                last_nav = time.time()
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
    finally:
        db.close()
    return last_nav


def loop(db_path):
    """Chạy suốt trong serve.py: khớp lệnh chờ mỗi MATCH_SECONDS giây trong giờ, tính lại bảng xếp hạng 10 phút một lần."""
    last_nav = 0.0
    while True:
        now = datetime.now(TIMEZONE)
        try:
            with _lock:
                groups_due = _due(_groups["at"], _groups["tried"], LIST_TTL, 600)
            if groups_due:
                refresh_groups()
            last_nav = step(db_path, now, last_nav)
        except Exception as error:
            log.warning("Vòng khớp lệnh sàn ảo lỗi: %s", type(error).__name__)
        busy = now.weekday() < 5 and day_time(8, 45) <= now.time() < day_time(15, 1)
        time.sleep(MATCH_SECONDS if busy else IDLE_SECONDS)
