"""Trang từng mã cổ phiếu (/thi-truong/<mã>): biểu đồ giá, chỉ số cơ bản và báo cáo tài chính.

Nguồn là VNDirect, cùng loại API công khai nhưng không chính thức mà market.py đang dùng:
- dchart-api: giá đóng cửa và khối lượng từng phiên, 5 năm.
- api-finfo: chỉ số mới nhất (EPS, P/E, P/B, ROE...), báo cáo tài chính theo năm và theo quý, tên các dòng báo cáo.
Chỉ máy chủ gọi, chỉ gửi mã cổ phiếu. Số giữ trong bộ nhớ (giá 15 phút, chỉ số và báo cáo 12 tiếng).
Hết hạn thì trang vẫn hiện số cũ và lấy số mới ở nền. Lỗi thì phần đó báo "chưa lấy được".
Chỉ nhận mã có trong danh sách niêm yết của VNDirect, và giới hạn số lần gọi, để không ai bắt máy chủ gọi tràn lan.

Báo cáo có bốn mẫu: doanh nghiệp thường (cân đối 1, kết quả kinh doanh 2), chứng khoán (89, 90),
ngân hàng (101, 102) và bảo hiểm (411, 412). Dòng nào có trong mẫu nào thì lấy tên dòng từ chính VNDirect.
"""
import json
import logging
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone

from market import vn_number
from spotify import tls_context

log = logging.getLogger("site.co_phieu")

HISTORY_URL = "https://dchart-api.vndirect.com.vn/dchart/history?symbol={code}&resolution=D&from={start}&to={end}"
FINFO = "https://api-finfo.vndirect.com.vn/v4"
USER_AGENT = "hoangphucle.com (trang ca nhan)"
TIMEOUT_SECONDS = 10
BODY_MAX = 4 * 1024 * 1024
CODE = re.compile(r"[A-Z0-9]{3,10}")
TEXT_MAX = 160

HISTORY_YEARS = 5
HISTORY_TTL = 15 * 60
RATIOS_TTL = 12 * 3600
STATEMENTS_TTL = 12 * 3600
LISTING_TTL = 24 * 3600
LABELS_TTL = 7 * 86400
FAIL_RETRY = 5 * 60
MARKET_TTL = 5 * 60
SECTORS_TTL = 7 * 86400
FOREIGN_TTL = 30 * 60
EVENTS_TTL = 12 * 3600
# Vốn hoá từng mã cho bản đồ nhiệt (ban_do_nhiet.py): đổi chậm, lấy lại mỗi ngày. Mỗi lần hỏi VNDirect CAPS_CHUNK mã
# (150 mã mất khoảng 4 giây, đo ngày 17/11/2026), cả ba sàn khoảng 11 lần, chạy ở nền.
CAPS_TTL = 24 * 3600
CAPS_CHUNK = 120
CACHE_MAX = 400
# Mỗi lần lấy mới (không có trong bộ nhớ) tốn một lượt. Hết lượt thì chờ, để khách lạ không bắt máy chủ gọi VNDirect liên tục.
FETCH_BUDGET = 60
FETCH_WINDOW = 10 * 60

INCOME_TYPES = (2, 90, 102, 412)
BALANCE_TYPES = (1, 89, 101, 411)
NOTE = "TT199/2014/TT-BTC,TT334/2016/TT-BTC,TT49/2014/TT-NHNN,TT202/2014/TT-BTC"
YEARS_SHOWN = 5
QUARTERS_SHOWN = 8

# Chỉ số lấy từ VNDirect. Mã số và ý nghĩa đã đối chiếu với giá và báo cáo của FPT ngày 06/11/2026:
# EPS 4 quý bằng đúng lợi nhuận công ty mẹ 4 quý chia số cổ phiếu, P/E bằng giá chia EPS, P/B bằng giá chia giá trị sổ sách.
RATIOS = {
    "51003": "market_cap", "51004": "shares", "51001": "high52", "51002": "low52", "51016": "avg_volume",
    "53007": "eps", "51006": "pe", "51035": "bvps", "51012": "pb",
    "52002": "roe", "52001": "roa", "51033": "dividend_yield", "57066": "beta",
}

# Dòng chính của báo cáo. Mỗi dòng thử lần lượt các mã, mã nào có trong mẫu của công ty thì dùng (ngân hàng không có doanh thu thuần).
KEY_INCOME = (("revenue", (21001, 421701, 21000)), ("gross", (23100,)), ("pretax", (23800,)),
              ("net", (23003,)), ("parent", (23000,)), ("eps", (23001,)))
KEY_BALANCE = (("assets", (12700,)), ("loans", (412000,)), ("deposits", (413300,)),
               ("liabilities", (13000,)), ("equity", (14000,)))

SPANS = {"3t": ("3 tháng", 63), "6t": ("6 tháng", 126), "1n": ("1 năm", 250), "3n": ("3 năm", 750), "5n": ("5 năm", 1260)}
DEFAULT_SPAN = "1n"
CHART_POINTS = 260
CHART_W, CHART_H, VOLUME_H = 600, 200, 44
# Cột doanh thu và lợi nhuận cao theo bậc 0 đến 16 (lớp CSS stock-h-0 đến stock-h-16), mỗi biểu đồ một thang riêng.
BAR_STEPS = 16

# Trang một mã chờ VNDirect tối đa ngần này giây (mỗi lần gọi có thể tới TIMEOUT_SECONDS).
PAGE_WAIT_SECONDS = 4
# Các lần gọi VNDirect dùng chung một nhóm luồng, nên dù nhiều khách mở cùng lúc thì máy cũng chỉ gọi chừng này lần một lúc.
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="co-phieu")
_lock = threading.Lock()
_store = OrderedDict()  # khoá -> (lúc lấy, giá trị). Giá trị None nghĩa là lần lấy đó lỗi.
_busy = set()
_spent = []


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _text(value):
    return " ".join(value.split())[:TEXT_MAX] if isinstance(value, str) else ""


def _get_json(url):
    # dchart trả lỗi 406 nếu xin riêng application/json, nên xin mọi dạng như prices.http_get.
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=tls_context()) as response:
        body = response.read(BODY_MAX + 1)
    if len(body) > BODY_MAX:
        raise ValueError("Câu trả lời quá lớn")
    return json.loads(body)


def _finfo(path, **params):
    return _get_json(f"{FINFO}/{path}?" + urllib.parse.urlencode(params, safe=":~,/"))


def _take_budget():
    now = time.monotonic()
    with _lock:
        while _spent and now - _spent[0] > FETCH_WINDOW:
            _spent.pop(0)
        if len(_spent) >= FETCH_BUDGET:
            return False
        _spent.append(now)
        return True


def _load(key, loader):
    try:
        value = loader()
    except Exception as error:  # Nguồn không chính thức: lỗi kiểu gì cũng chỉ làm phần đó trống.
        log.warning("Không lấy được %s: %s", key[0], type(error).__name__)
        value = None
    with _lock:
        old = _store.get(key)
        if value is None and old and old[1] is not None:
            # Lỗi thì giữ số cũ, thử lại sau FAIL_RETRY.
            _store[key] = (time.time() - _ttl(key) + FAIL_RETRY, old[1])
        else:
            _store[key] = (time.time(), value)
        _store.move_to_end(key)
        while len(_store) > CACHE_MAX:
            _store.popitem(last=False)
        _busy.discard(key)
    return value if value is not None else (old[1] if old else None)


def _ttl(key):
    return {"history": HISTORY_TTL, "ratios": RATIOS_TTL, "nam": STATEMENTS_TTL, "quy": STATEMENTS_TTL,
            "listing": LISTING_TTL, "labels": LABELS_TTL, "market": MARKET_TTL, "sectors": SECTORS_TTL,
            "foreign": FOREIGN_TTL, "events": EVENTS_TTL, "caps": CAPS_TTL,
            "loc": RATIOS_TTL}[key[0]]


def _cached(key, loader):
    """Có sẵn thì trả ngay (cũ thì lấy lại ở nền). Chưa có thì lấy luôn, trong giới hạn số lần gọi."""
    # MARKET_ENABLED=0 (kiểm thử, hay muốn tắt hẳn phần thị trường) thì không gọi VNDirect.
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return None
    now = time.time()
    with _lock:
        hit = _store.get(key)
        if hit:
            _store.move_to_end(key)
        busy = key in _busy
    if hit:
        fresh = now - hit[0] < _ttl(key) if hit[1] is not None else now - hit[0] < FAIL_RETRY
        if not fresh and not busy and _take_budget():
            with _lock:
                _busy.add(key)
            threading.Thread(target=_load, args=(key, loader), daemon=True).start()
        return hit[1]
    if busy or not _take_budget():
        return None
    with _lock:
        _busy.add(key)
    return _load(key, loader)


# --- Danh sách mã niêm yết ---


def _fetch_listing():
    data = _finfo("stocks", q="type:STOCK~status:LISTED", fields="code,companyName,floor,shortName", size=5000)
    rows = data.get("data") if isinstance(data, dict) else None
    listing = {}
    for row in rows if isinstance(rows, list) else []:
        code = row.get("code") if isinstance(row, dict) else None
        if isinstance(code, str) and CODE.fullmatch(code):
            # Tên ngắn ("Hòa Phát", "Vietcombank") cho chú thích ô của bản đồ nhiệt.
            listing[code] = {"name": _text(row.get("companyName")), "floor": _text(row.get("floor"))[:10],
                             "short": _text(row.get("shortName"))[:60]}
    return listing if len(listing) > 100 else None


def company(code, fallback_codes=()):
    """Tên công ty và sàn nếu mã có trong danh sách niêm yết. Mã lạ trả None.
    Chưa lấy được danh sách thì vẫn nhận mã trong bảng giá của trang (fallback_codes)."""
    if not isinstance(code, str) or not CODE.fullmatch(code):
        return None
    listing = _cached(("listing",), _fetch_listing)
    if listing:
        return listing.get(code)
    return {"name": "", "floor": ""} if code in fallback_codes else None


def _soft(key, loader):
    """Như _cached nhưng không bao giờ bắt trang chờ: chưa có sẵn thì lấy ở nền và trả None lần này."""
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return None
    with _lock:
        hit, busy = _store.get(key), key in _busy
    if hit:
        return _cached(key, loader)  # Đã có sẵn: trả ngay, cũ thì tự lấy lại ở nền.
    if not busy and _take_budget():
        with _lock:
            _busy.add(key)
        threading.Thread(target=_load, args=(key, loader), daemon=True).start()
    return None


def listing_soft():
    """Danh sách niêm yết đang có sẵn ({mã: {name, floor, short}}), không bao giờ bắt trang chờ: chưa có thì lấy ở nền
    và trả None lần này. Bài phân tích dùng để tự gắn link mã cổ phiếu (phan_tich_them.py), bản đồ nhiệt dùng tên ngắn."""
    return _soft(("listing",), _fetch_listing)


# --- Giá ---


def parse_history(data, now=None):
    """Mỗi phiên một dòng (ngày, giá đóng cửa nghìn đồng, khối lượng). Dữ liệu lạ trả None."""
    now = time.time() if now is None else now
    if not isinstance(data, dict) or data.get("s") != "ok":
        return None
    stamps, closes, volumes = data.get("t"), data.get("c"), data.get("v")
    if not all(isinstance(column, list) for column in (stamps, closes, volumes)):
        return None
    if not len(stamps) == len(closes) == len(volumes) or len(stamps) < 2:
        return None
    rows = []
    for stamp, close, volume in zip(stamps, closes, volumes):
        stamp, close, volume = _number(stamp), _number(close), _number(volume)
        if stamp is None or close is None or close <= 0 or stamp > now + 86400:
            return None
        rows.append((datetime.fromtimestamp(stamp, timezone.utc).date(), close, max(volume or 0, 0)))
    return rows


def _fetch_history(code):
    end = int(time.time())
    start = end - HISTORY_YEARS * 366 * 86400
    return parse_history(_get_json(HISTORY_URL.format(code=code, start=start, end=end)))


def history(code):
    """Lịch sử giá của một mã (hoặc VNINDEX). Chưa có sẵn thì lấy luôn, có thể mất vài giây."""
    return _cached(("history", code), lambda: _fetch_history(code))


def history_soft(code):
    """Như history(), nhưng không bao giờ bắt trang phải chờ: chưa có sẵn thì lấy ở nền và trả None lần này."""
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return None
    key = ("history", code)
    with _lock:
        hit, busy = _store.get(key), key in _busy
    if hit:
        return history(code)  # Đã có sẵn: trả ngay, cũ thì tự lấy lại ở nền.
    if not busy and _take_budget():
        with _lock:
            _busy.add(key)
        threading.Thread(target=_load, args=(key, lambda: _fetch_history(code)), daemon=True).start()
    return None


# --- Chỉ số ---


def parse_ratios(data):
    rows = data.get("data") if isinstance(data, dict) else None
    result = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = RATIOS.get(str(row.get("itemCode")))
        value = _number(row.get("value"))
        if name and value is not None:
            result[name] = value
    return result or None


def _fetch_ratios(code):
    return parse_ratios(_finfo(
        "ratios/latest", filter="itemCode:" + ",".join(RATIOS), where=f"code:{code}",
        order="reportDate", fields="itemCode,value",
    ))


# --- Báo cáo tài chính ---


def period_ends(kind, today=None):
    """Các ngày kết thúc kỳ gần nhất, mới trước. Lấy dư một kỳ vì kỳ mới nhất có thể chưa công bố."""
    today = today or date.today()
    if kind == "nam":
        return [date(today.year - offset, 12, 31) for offset in range(1, YEARS_SHOWN + 2)]
    ends = []
    year, quarter = today.year, (today.month - 1) // 3  # Quý đã kết thúc gần nhất.
    while len(ends) < QUARTERS_SHOWN + 1:
        if quarter == 0:
            year, quarter = year - 1, 4
        month = quarter * 3
        ends.append(date(year, month, 31 if month in (3, 12) else 30))
        quarter -= 1
    return ends


def parse_statements(data, shown):
    """values[(mẫu, mã dòng)][ngày] = đồng. Chỉ giữ shown kỳ gần nhất có số."""
    rows = data.get("data") if isinstance(data, dict) else None
    values = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        model, item, amount = _number(row.get("modelType")), _number(row.get("itemCode")), _number(row.get("numericValue"))
        when = row.get("fiscalDate")
        if model is None or item is None or amount is None or not isinstance(when, str):
            continue
        try:
            when = date.fromisoformat(when[:10])
        except ValueError:
            continue
        values.setdefault((int(model), int(item)), {})[when] = amount
    dates = sorted({when for series in values.values() for when in series}, reverse=True)[:shown]
    if not dates:
        return None
    models = {model for model, _ in values}
    income = next((model for model in INCOME_TYPES if model in models), None)
    balance = next((model for model in BALANCE_TYPES if model in models), None)
    return {"dates": sorted(dates), "values": values, "income": income, "balance": balance}


def _fetch_statements(code, kind):
    ends = period_ends(kind)
    return parse_statements(_finfo(
        "financial_statements",
        q=f"code:{code}~reportType:{'ANNUAL' if kind == 'nam' else 'QUARTER'}"
          f"~modelType:{','.join(str(model) for model in INCOME_TYPES + BALANCE_TYPES)}"
          f"~fiscalDate:{','.join(end.isoformat() for end in ends)}",
        size=5000,
    ), YEARS_SHOWN if kind == "nam" else QUARTERS_SHOWN)


def parse_labels(data):
    rows = data.get("data") if isinstance(data, dict) else None
    labels = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        item, level = _number(row.get("itemCode")), _number(row.get("displayLevel"))
        name = _text(row.get("itemVnName"))
        if item is not None and name:
            labels.append((int(item), int(level or 0), name))
    return labels or None


def _fetch_labels(code, model):
    return parse_labels(_finfo(
        "financial_models", sort="displayOrder:asc",
        q=f"codeList:{code}~modelType:{model}~note:{NOTE}~displayLevel:0,1,2,3", size=999,
    ))


# --- Gom lại cho trang ---


def _collect(futures, deadline):
    """Kết quả của các việc đã xong trước hạn. Việc chưa xong thì None lần này, nó vẫn chạy tiếp và lưu vào bộ nhớ."""
    wait(futures.values(), timeout=max(0.0, deadline - time.monotonic()))
    return {name: future.result() if future.done() and not future.exception() else None
            for name, future in futures.items()}


def load(code):
    """Lấy song song giá, chỉ số, báo cáo năm, quý, rồi tên các dòng báo cáo. Lần đầu mất khoảng một giây,
    các lần sau trả ngay. Trang chờ tối đa PAGE_WAIT_SECONDS: VNDirect chậm thì phần chưa về để trống lần này,
    còn việc lấy vẫn chạy tiếp ở nền, để một nguồn chậm không giữ một trong bốn luồng của trang tới hàng chục giây."""
    deadline = time.monotonic() + PAGE_WAIT_SECONDS
    jobs = {
        "history": lambda: _cached(("history", code), lambda: _fetch_history(code)),
        "ratios": lambda: _cached(("ratios", code), lambda: _fetch_ratios(code)),
        "nam": lambda: _cached(("nam", code), lambda: _fetch_statements(code, "nam")),
        "quy": lambda: _cached(("quy", code), lambda: _fetch_statements(code, "quy")),
    }
    data = _collect({name: _pool.submit(job) for name, job in jobs.items()}, deadline)
    models = []
    for kind in ("nam", "quy"):
        report = data[kind]
        for model in (report["income"], report["balance"]) if report else ():
            if model and model not in models:
                models.append(model)
    data["labels"] = _collect({
        model: _pool.submit(_cached, ("labels", model), lambda model=model: _fetch_labels(code, model))
        for model in models
    }, deadline)
    return data


def billions(value):
    """Đồng ra tỷ đồng, viết kiểu Việt Nam."""
    if value is None:
        return ""
    amount = value / 1e9
    return vn_number(amount, 0 if abs(amount) >= 100 else 1)


def percent(value, decimals=1):
    return "" if value is None else vn_number(value * 100, decimals) + "%"


def _ratio(top, bottom):
    return top / bottom if top is not None and bottom else None


def chart(history, span):
    """Đường giá đóng cửa và cột khối lượng, vẽ sẵn thành toạ độ SVG ở máy chủ (không cần JavaScript)."""
    sessions = SPANS[span][1]
    rows = history[-sessions:]
    step = max(1, math.ceil(len(rows) / CHART_POINTS))
    picked = []
    for start in range(0, len(rows), step):
        chunk = rows[start:start + step]
        picked.append((chunk[-1][0], chunk[-1][1], sum(row[2] for row in chunk)))
    low = min(row[1] for row in picked)
    high = max(row[1] for row in picked)
    pad = (high - low) * 0.06 or high * 0.02
    bottom, top = low - pad, high + pad
    width = CHART_W / max(len(picked) - 1, 1)
    points = [(round(index * width, 1), round(CHART_H - (row[1] - bottom) / (top - bottom) * CHART_H, 1))
              for index, row in enumerate(picked)]
    line = "M" + " L".join(f"{x},{y}" for x, y in points)
    most = max(row[2] for row in picked) or 1
    bar = max(CHART_W / len(picked) - 0.6, 0.6)
    volumes = [(round(index * CHART_W / len(picked), 1), round(VOLUME_H * row[2] / most, 1))
               for index, row in enumerate(picked)]
    first, last = rows[0], rows[-1]
    high_row = max(rows, key=lambda row: row[1])
    low_row = min(rows, key=lambda row: row[1])
    change = (last[1] - first[1]) / first[1]
    return {
        "line": line,
        "area": f"{line} L{CHART_W},{CHART_H} L0,{CHART_H} Z",
        "volumes": volumes, "bar": round(bar, 2),
        "direction": "up" if change > 0 else "down" if change < 0 else "flat",
        "change": ("+" if change > 0 else "") + percent(change),
        "first": first[0].strftime("%d/%m/%Y"), "last": last[0].strftime("%d/%m/%Y"),
        "high": vn_number(high_row[1], 2), "high_on": high_row[0].strftime("%d/%m/%Y"),
        "low": vn_number(low_row[1], 2), "low_on": low_row[0].strftime("%d/%m/%Y"),
        "width": CHART_W, "height": CHART_H, "volume_height": VOLUME_H,
    }


def _period_name(when, kind, short=False):
    """2025, Q3/2026, hay Q3/26 cho nhãn dưới cột (8 cột trên điện thoại không đủ chỗ)."""
    if kind == "nam":
        return str(when.year)
    return f"Q{(when.month - 1) // 3 + 1}/{when.year % 100:02d}" if short else f"Q{(when.month - 1) // 3 + 1}/{when.year}"


def statements_view(report, labels, kind):
    """Bảng chính (vài dòng quan trọng và vài tỷ số tự tính) và hai bảng đầy đủ để mở xem."""
    if not report:
        return None
    dates, values = report["dates"], report["values"]
    names = {}
    for model in (report["income"], report["balance"]):
        for item, _, name in labels.get(model) or ():
            names.setdefault((model, item), name)

    def series(model, codes):
        for code in codes:
            found = values.get((model, code))
            if found:
                return code, [found.get(when) for when in dates]
        return None, None

    rows, picked = [], {}
    for model, lines in ((report["income"], KEY_INCOME), (report["balance"], KEY_BALANCE)):
        for key, codes in lines:
            code, numbers = series(model, codes)
            # Dòng toàn số 0 hay trống (EPS theo quý của công ty chứng khoán, cho vay ở công ty bảo hiểm) thì bỏ.
            if numbers is None or not any(numbers):
                continue
            picked[key] = numbers
            label = names.get((model, code)) or key
            if key == "eps":
                rows.append({"label": f"{label} (đồng)", "cells": [vn_number(n, 0) if n is not None else "" for n in numbers]})
            else:
                rows.append({"label": label, "cells": [billions(n) for n in numbers], "strong": key in ("revenue", "parent"),
                             "key": key})
    ratio_rows = []
    count = len(dates)
    empty = [None] * count
    for label, top, bottom in (("Biên lợi nhuận gộp", "gross", "revenue"), ("Biên lợi nhuận ròng", "net", "revenue"),
                               ("Nợ phải trả / vốn chủ sở hữu", "liabilities", "equity")):
        # "Lợi nhuận gộp" của công ty bảo hiểm là số khác hẳn, chia cho doanh thu thì vô nghĩa.
        if top == "gross" and report["income"] not in (2, 90):
            continue
        if top in picked and bottom in picked:
            cells = [_ratio(a, b) for a, b in zip(picked[top], picked[bottom])]
            if label.startswith("Nợ"):
                ratio_rows.append({"label": label, "cells": [vn_number(n, 2) if n is not None else "" for n in cells]})
            else:
                ratio_rows.append({"label": label, "cells": [percent(n) for n in cells]})
    if kind == "nam" and "parent" in picked and "equity" in picked:
        roe = [_ratio(a, b) for a, b in zip(picked["parent"], picked.get("equity", empty))]
        ratio_rows.append({"label": "ROE (lợi nhuận công ty mẹ / vốn chủ sở hữu cuối năm)", "cells": [percent(n) for n in roe]})
    full = []
    for title, model in (("Kết quả kinh doanh", report["income"]), ("Bảng cân đối kế toán", report["balance"])):
        lines = []
        for item, level, name in labels.get(model) or ():
            numbers = values.get((model, item))
            if level > 1 or not numbers or not any(numbers.get(when) for when in dates):
                continue
            cells = [vn_number(numbers[when], 0) if item == 23001 and numbers.get(when) is not None
                     else billions(numbers.get(when)) for when in dates]
            lines.append({"label": name, "cells": cells, "level": level})
        if lines:
            full.append({"title": title, "lines": lines})
    revenue_label = next((row["label"] for row in rows if row.get("key") == "revenue"), "Doanh thu")
    charts = []
    for key, title in (("revenue", revenue_label), ("parent", "Lợi nhuận sau thuế của công ty mẹ")):
        numbers = picked.get(key)
        if not numbers:
            continue
        tallest = max(abs(n) for n in numbers if n is not None) or 1
        charts.append({"title": title, "key": key, "bars": [
            {"period": _period_name(when, kind, short=True), "full": _period_name(when, kind), "value": billions(n),
             "step": round(BAR_STEPS * abs(n) / tallest) if n is not None else 0, "loss": n is not None and n < 0}
            for when, n in zip(dates, numbers)
        ]})
    return {"periods": [_period_name(when, kind) for when in dates], "rows": rows, "ratios": ratio_rows,
            "full": full, "charts": charts}


def view(code, info, span=DEFAULT_SPAN, kind="nam", live_row=None):
    """Mọi thứ trang cần, đã viết thành chữ. live_row là dòng của mã này trong bảng giá VPS nếu có (giá mới hơn)."""
    span = span if span in SPANS else DEFAULT_SPAN
    kind = kind if kind in ("nam", "quy") else "nam"
    data = load(code)
    history, ratios = data["history"], data["ratios"] or {}
    price = change = pct = None
    if live_row:
        price, change, pct = live_row["price"], live_row["change"], live_row["percent"]
        price_note = "Giá trong phiên từ bảng giá VPS"
    elif history:
        price, previous = history[-1][1], history[-2][1]
        change, pct = price - previous, (price - previous) / previous * 100
        price_note = f"Giá đóng cửa phiên {history[-1][0].strftime('%d/%m/%Y')}"
    else:
        price_note = ""
    cards = []

    def card(label, value, note=""):
        if value:
            cards.append({"label": label, "value": value, "note": note})

    get = ratios.get
    card("Vốn hoá", billions(get("market_cap")) + " tỷ" if get("market_cap") else "")
    card("EPS 4 quý gần nhất", vn_number(get("eps"), 0) + " đồng" if get("eps") is not None else "")
    card("P/E", vn_number(get("pe"), 2) if get("pe") else "", "giá / EPS")
    card("Giá trị sổ sách / cổ phiếu", vn_number(get("bvps"), 0) + " đồng" if get("bvps") else "")
    card("P/B", vn_number(get("pb"), 2) if get("pb") else "", "giá / giá trị sổ sách")
    card("ROE", percent(get("roe")), "lợi nhuận / vốn chủ sở hữu")
    card("ROA", percent(get("roa")), "lợi nhuận / tổng tài sản")
    card("Tỷ suất cổ tức", percent(get("dividend_yield")))
    card("Beta", vn_number(get("beta"), 2) if get("beta") is not None else "", "biến động so với thị trường")
    if get("high52") and get("low52"):
        card("Cao, thấp 52 tuần", f"{vn_number(get('high52') / 1000, 2)} · {vn_number(get('low52') / 1000, 2)}", "nghìn đồng")
    card("Cổ phiếu lưu hành", vn_number(get("shares") / 1e6, 1) + " triệu" if get("shares") else "")
    card("Khối lượng bình quân 10 phiên", vn_number(get("avg_volume"), 0) if get("avg_volume") else "")
    report = data[kind]
    return {
        "code": code, "name": info.get("name", ""), "floor": info.get("floor", ""),
        "price": vn_number(price, 2) if price is not None else "",
        "change": (("+" if change > 0 else "") + vn_number(change, 2)) if change is not None else "",
        "percent": (("+" if pct > 0 else "") + vn_number(pct, 2) + "%") if pct is not None else "",
        "direction": "up" if change and change > 0 else "down" if change and change < 0 else "flat",
        "price_note": price_note,
        "chart": chart(history, span) if history and len(history) >= 2 else None,
        "span": span, "spans": [(key, label) for key, (label, _) in SPANS.items()],
        "cards": cards,
        "kind": kind,
        "report": statements_view(report, data["labels"], kind),
    }


# --- Toàn thị trường: độ rộng, nhóm ngành, khối ngoại (trang Thị trường) ---

FLOORS = ("HOSE", "HNX", "UPCOM")
TOP_FOREIGN = 6
BAR_W = 100


def _rows(data):
    rows = data.get("data") if isinstance(data, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _code(row):
    code = row.get("code")
    return code if isinstance(code, str) and CODE.fullmatch(code) else None


def parse_market(prices_data, flows_data, day):
    """Giá và giao dịch khối ngoại của mọi mã trong một phiên, đã lọc dữ liệu lạ."""
    prices, flows = {}, {}
    for row in _rows(prices_data):
        code, floor = _code(row), row.get("floor")
        pct, value, close = _number(row.get("pctChange")), _number(row.get("nmValue")), _number(row.get("close"))
        if code and floor in FLOORS and pct is not None and value is not None and close is not None:
            prices[code] = {"floor": floor, "pct": pct, "value": value, "close": close,
                            "ceil": _number(row.get("ceilingPrice")), "floor_price": _number(row.get("floorPrice"))}
    for row in _rows(flows_data):
        code, net = _code(row), _number(row.get("netVal"))
        if code and net is not None and row.get("floor") in FLOORS:
            flows[code] = {"floor": row["floor"], "net": net}
    if len(prices) < 100:
        return None
    return {"day": day, "prices": prices, "flows": flows}


def latest_market_day():
    """Ngày ('YYYY-MM-DD') của phiên mới nhất VNDirect đã có số, kể cả phiên đang diễn ra. Số lạ trả None."""
    latest = _rows(_finfo("foreigns", q="type:STOCK", sort="tradingDate:desc", size=1, fields="tradingDate"))
    day = latest[0].get("tradingDate") if latest else None
    return day if isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None


def fetch_market_day(day):
    """Giá và khối ngoại của mọi mã trong phiên `day`. VNDirect nhận cả ngày cũ (lich_su_thi_truong.py bù phiên cũ)."""
    fields = "code,floor,pctChange,nmValue,close,ceilingPrice,floorPrice"
    prices = _finfo("stock_prices", q=f"date:{day}~type:STOCK", size=5000, fields=fields)
    flows = _finfo("foreigns", q=f"tradingDate:{day}~type:STOCK", size=5000, fields="code,floor,netVal")
    return parse_market(prices, flows, day)


def _fetch_market():
    day = latest_market_day()
    market = fetch_market_day(day) if day else None
    if market:
        market["fetched"] = time.time()  # Giờ máy chủ lấy số, cho dòng "cập nhật hh:mm" của bản đồ nhiệt.
    return market


def parse_sectors(data):
    """Nhóm ngành cấp 2 của VNDirect (ngân hàng, bất động sản...): [(tên, [mã])]."""
    sectors = []
    for row in _rows(data):
        name, codes = _text(row.get("vietnameseName")), row.get("codeList")
        if name and isinstance(codes, str):
            members = [code for code in codes.split(",") if CODE.fullmatch(code.strip())]
            if members:
                sectors.append((name, [code.strip() for code in members]))
    return sectors or None


def _fetch_sectors():
    return parse_sectors(_finfo("industry_classification", q="industryLevel:2", size=100,
                                fields="vietnameseName,codeList"))


def _signed_billions(value):
    text = billions(value)
    return ("+" + text) if value and value > 0 and not text.startswith("-") else text


def _bar(value, most):
    """Thanh ngang SVG quanh trục giữa: số dương sang phải, số âm sang trái (toạ độ 0 tới BAR_W)."""
    half = BAR_W / 2
    width = round(min(abs(value) / most, 1) * half, 1) if most else 0
    return {"x": half if value >= 0 else round(half - width, 1), "w": max(width, 0.6),
            "dir": "up" if value > 0 else "down" if value < 0 else "flat"}


def market_numbers(market, sectors):
    """Số thô (đồng, phần trăm) của độ rộng từng sàn, nhóm ngành và khối ngoại. Trang Thị trường (market_view) và
    bản lưu mỗi ngày (lich_su_thi_truong.py) cùng tính từ đây, nên hai nơi không bao giờ lệch nhau. Thiếu số trả None.
    Độ rộng chỉ đếm mã có giá trị khớp lệnh. Thay đổi của nhóm ngành là trung bình % có trọng số theo giá trị khớp."""
    if not market:
        return None
    prices, flows = market["prices"], market["flows"]
    breadth = {}
    for floor in FLOORS:
        traded = [row for row in prices.values() if row["floor"] == floor and row["value"] > 0]
        if not traded:
            continue
        ceil = sum(1 for row in traded if row["ceil"] and row["close"] >= row["ceil"] - 1e-9)
        bottom = sum(1 for row in traded if row["floor_price"] and row["close"] <= row["floor_price"] + 1e-9)
        up = sum(1 for row in traded if row["pct"] > 0)
        down = sum(1 for row in traded if row["pct"] < 0)
        total = len(traded)
        breadth[floor] = {"up": up, "down": down, "flat": total - up - down, "ceil": ceil, "bottom": bottom,
                          "total": total, "value": sum(row["value"] for row in traded)}
    groups = []
    for name, codes in sectors or ():
        members = [prices[code] for code in codes if code in prices and prices[code]["value"] > 0]
        value = sum(row["value"] for row in members)
        if not members or value <= 0:
            continue
        change = sum(row["pct"] * row["value"] for row in members) / value
        net = sum(flows[code]["net"] for code in codes if code in flows)
        groups.append({"name": name, "change": change, "value": value, "net": net,
                       "up": sum(1 for row in members if row["pct"] > 0),
                       "down": sum(1 for row in members if row["pct"] < 0), "count": len(members)})
    groups.sort(key=lambda group: group["change"], reverse=True)
    totals = {floor: sum(row["net"] for row in flows.values() if row["floor"] == floor)
              for floor in FLOORS if any(row["floor"] == floor for row in flows.values())}
    return {"breadth": breadth, "sectors": groups,
            "foreign": {"totals": totals, "codes": {code: row["net"] for code, row in flows.items() if row["net"]}}}


def market_view(market, sectors):
    """Độ rộng từng sàn, nhóm ngành và khối ngoại, viết sẵn thành chữ cho trang. Thiếu số thì trả None."""
    numbers = market_numbers(market, sectors)
    if numbers is None:
        return None
    prices = market["prices"]
    breadth = []
    for floor, row in numbers["breadth"].items():
        breadth.append({"floor": floor, **row, "value": billions(row["value"]),
                        "up_w": round(row["up"] / row["total"] * BAR_W, 1),
                        "flat_w": round(row["flat"] / row["total"] * BAR_W, 1)})
    groups = [dict(group) for group in numbers["sectors"]]
    most = max((abs(group["change"]) for group in groups), default=0)
    for group in groups:
        group.update(bar=_bar(group["change"], most), net_text=_signed_billions(group["net"]),
                     value_text=billions(group["value"]),
                     change_text=("+" if group["change"] > 0 else "") + vn_number(group["change"], 2) + "%")
    ranked = sorted(numbers["foreign"]["codes"].items(), key=lambda item: item[1])
    most_flow = max((abs(net) for _, net in ranked[:TOP_FOREIGN] + ranked[-TOP_FOREIGN:]), default=0)

    def flow_row(code, net):
        return {"code": code, "net": _signed_billions(net), "bar": _bar(net, most_flow),
                "w": max(round(abs(net) / most_flow * BAR_W, 1), 0.6) if most_flow else 0.6,
                "pct": (("+" if prices[code]["pct"] > 0 else "") + vn_number(prices[code]["pct"], 2) + "%") if code in prices else ""}

    totals = [{"floor": floor, "net": _signed_billions(net), "dir": "up" if net > 0 else "down" if net < 0 else "flat"}
              for floor, net in numbers["foreign"]["totals"].items()]
    day = datetime.strptime(market["day"], "%Y-%m-%d").date()
    return {
        "day": day.strftime("%d/%m/%Y"), "breadth": breadth, "sectors": groups,
        "buy": [flow_row(code, net) for code, net in reversed(ranked[-TOP_FOREIGN:]) if net > 0],
        "sell": [flow_row(code, net) for code, net in ranked[:TOP_FOREIGN] if net < 0],
        "foreign_totals": totals, "bar_w": BAR_W,
    }


def whole_market():
    """Cho trang Thị trường. Lấy ở nền khi số đã cũ; chưa có số thì trả None và trang ẩn các mục này."""
    return market_view(*market_raw())


def market_raw():
    """(giá mọi mã trong phiên, nhóm ngành) đúng như parse_market và parse_sectors trả về, cho bản đồ nhiệt."""
    return _cached(("market",), _fetch_market), _cached(("sectors",), _fetch_sectors)


# --- Vốn hoá (bản đồ nhiệt ở trang Thị trường) ---


def parse_caps(data):
    """{mã: vốn hoá, đồng} từ ratios/latest của VNDirect (chỉ số 51003). Dòng lạ hay vốn hoá không dương thì bỏ."""
    caps = {}
    for row in _rows(data):
        code, value = _code(row), _number(row.get("value"))
        if code and value and value > 0:
            caps[code] = value
    return caps


def _fetch_caps(codes):
    caps = {}
    for start in range(0, len(codes), CAPS_CHUNK):
        part = codes[start:start + CAPS_CHUNK]
        caps.update(parse_caps(_finfo("ratios/latest", filter="itemCode:51003", where="code:" + ",".join(part),
                                      order="reportDate", fields="code,value")))
    # Thiếu quá nửa số mã thì coi như nguồn đã đổi, bản đồ nhiệt quay về chia ô theo giá trị khớp lệnh.
    return caps if codes and len(caps) * 2 >= len(codes) else None


def market_caps(market):
    """Vốn hoá mọi mã trong phiên, lấy ở nền mỗi ngày một lần. Trang không bao giờ chờ: chưa có thì trả None."""
    codes = sorted(code for code in (market or {}).get("prices", {}) if CODE.fullmatch(code))
    if not codes:
        return None
    return _soft(("caps",), lambda: _fetch_caps(codes))


# --- Khối ngoại của một mã (trang từng mã) ---

FOREIGN_SESSIONS = 20


def parse_foreign(data):
    """[(ngày, ròng, mua, bán)] từ cũ tới mới, kèm room còn lại (tỷ lệ 0..1) của phiên mới nhất."""
    sessions, room = [], None
    for row in _rows(data):
        try:
            day = datetime.strptime(str(row.get("tradingDate")), "%Y-%m-%d").date()
        except ValueError:
            continue
        net, buy, sell = (_number(row.get(key)) for key in ("netVal", "buyVal", "sellVal"))
        if net is None:
            continue
        sessions.append((day, net, buy or 0.0, sell or 0.0))
        if room is None:
            current, total = _number(row.get("currentRoom")), _number(row.get("totalRoom"))
            room = current / total if current is not None and total else None
    sessions.sort()
    return {"sessions": sessions[-FOREIGN_SESSIONS:], "room": room} if sessions else None


def _fetch_foreign(code):
    return parse_foreign(_finfo("foreigns", q=f"code:{code}", sort="tradingDate:desc", size=FOREIGN_SESSIONS,
                                fields="tradingDate,netVal,buyVal,sellVal,currentRoom,totalRoom"))


def foreign_view(data):
    if not data:
        return None
    sessions = data["sessions"]
    most = max((abs(net) for _, net, _, _ in sessions), default=0) or 1
    width = CHART_W / len(sessions)
    half = 60
    bars = []
    for index, (day, net, buy, sell) in enumerate(sessions):
        height = round(abs(net) / most * (half - 2), 1)
        bars.append({"x": round(index * width + width * 0.15, 1), "w": round(width * 0.7, 1),
                     "y": round(half - height if net >= 0 else half, 1), "h": max(height, 0.6),
                     "dir": "up" if net > 0 else "down" if net < 0 else "flat",
                     "title": f"{day.strftime('%d/%m')}: ròng {_signed_billions(net)} tỷ (mua {billions(buy)}, bán {billions(sell)})"})
    total = sum(net for _, net, _, _ in sessions)
    buy_days = sum(1 for _, net, _, _ in sessions if net > 0)
    return {
        "bars": bars, "width": CHART_W, "height": half * 2, "mid": half,
        "total": _signed_billions(total), "dir": "up" if total > 0 else "down" if total < 0 else "flat",
        "buy_days": buy_days, "sell_days": sum(1 for _, net, _, _ in sessions if net < 0), "count": len(sessions),
        "first": sessions[0][0].strftime("%d/%m"), "last": sessions[-1][0].strftime("%d/%m"),
        "room": vn_number(data["room"] * 100, 1) + "%" if data["room"] is not None else "",
        "latest": _signed_billions(sessions[-1][1]),
    }


def foreign(code):
    return foreign_view(_cached(("foreign", code), lambda: _fetch_foreign(code)))


def start_foreign(code):
    """Bắt đầu lấy khối ngoại ở nền, trả về hàm để nhận kết quả sau. Chờ tối đa PAGE_WAIT_SECONDS như load()."""
    deadline = time.monotonic() + PAGE_WAIT_SECONDS
    job = {"foreign": _pool.submit(foreign, code)}
    return lambda: _collect(job, deadline)["foreign"]
