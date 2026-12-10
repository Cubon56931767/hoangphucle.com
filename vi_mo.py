"""Bảng vĩ mô (/vi-mo): tỷ giá, lãi suất Mỹ, hàng hoá lấy tự động; lãi suất liên ngân hàng, OMO... nhập tay.

Phần tự động, máy chủ tự lấy ở nền (macro_loop trong app.py), trang chỉ đọc số đã lưu nên không bao giờ phải chờ:
- Ngân hàng Nhà nước (sbv.gov.vn, trang Tỷ giá): tỷ giá trung tâm và tỷ giá tham khảo. Trang này chậm, có lúc
  hết giờ chờ, nên chờ tới 90 giây, lỗi thì giữ số cũ và 20 phút sau thử lại.
- Fed New York (markets.newyorkfed.org): lãi suất EFFR, SOFR và biên độ mục tiêu của Fed.
- Bộ Tài chính Mỹ (home.treasury.gov): lợi suất trái phiếu Mỹ theo ngày.
- VNDirect (api-finfo): USD/VND thị trường, dầu, vàng.
Máy chủ chỉ gửi yêu cầu lấy số, không gửi gì về khách. Không lấy số từ nơi nào có rào chống bot.

Phần nhập tay (bảng macro_manual): những số chưa có nguồn tự động. Chủ trang nhập ở /admin/vi-mo, hoặc agent viết
bài gửi file content/phan-tich-cho/vi-mo.json. Số nào cũng phải có ngày và nguồn, quá 7 ngày thì ghi "số cũ".
"""
import csv
import html
import io
import json
import logging
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import market
from spotify import tls_context

log = logging.getLogger("site.vi_mo")

USER_AGENT = "hoangphucle.com (trang ca nhan)"
BODY_MAX = 2 * 1024 * 1024
SBV_URL = "https://sbv.gov.vn/t%E1%BB%B7-gi%C3%A1"
SBV_PAGE = "https://sbv.gov.vn/tỷ-giá"
FED_URL = "https://markets.newyorkfed.org/api/rates/{kind}/last/1.json"
FED_PAGE = "https://www.newyorkfed.org/markets/reference-rates/effr"
UST_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
           "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
UST_PAGE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"
FINFO = "https://api-finfo.vndirect.com.vn/v4"
UST_TENORS = (("3 Mo", "3 tháng"), ("2 Yr", "2 năm"), ("10 Yr", "10 năm"), ("30 Yr", "30 năm"))
# Lợi suất tín phiếu theo kỳ hạn, lưu thêm cho mô hình ngang giá lãi suất ở /mo-hinh. Không hiện trên /vi-mo.
UST_BILLS = ("1 Mo", "3 Mo", "6 Mo", "1 Yr")
GOODS = (("GEN1ST_BRENT_OIL", "Dầu Brent", "USD/thùng"), ("GEN1ST_WTI_OIL", "Dầu WTI", "USD/thùng"),
         ("SPOT_GOLDS", "Vàng thế giới", "USD/ounce"))
RETRY_SECONDS = 20 * 60
STALE_DAYS = 7
SCHEMA = """
CREATE TABLE IF NOT EXISTS macro_auto (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL DEFAULT '',
    fetched_at REAL NOT NULL DEFAULT 0,
    tried_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS macro_manual (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    as_of TEXT NOT NULL,
    source TEXT NOT NULL,
    link TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
-- Lịch sử số nhập tay, mỗi số mỗi ngày một dòng, để Phòng mô hình (mo_hinh.py) vẽ lãi suất thực theo thời gian.
CREATE TABLE IF NOT EXISTS macro_manual_log (
    key TEXT NOT NULL,
    as_of TEXT NOT NULL,
    value TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (key, as_of)
);
INSERT OR IGNORE INTO macro_manual_log (key, as_of, value, source) SELECT key, as_of, value, source FROM macro_manual;
"""
# Các số nhập tay, theo thứ tự hiện trên trang. Chỉ nhận đúng các khoá này.
MANUAL = {
    "lnh_on": "Lãi suất liên ngân hàng qua đêm",
    "lnh_1w": "Lãi suất liên ngân hàng 1 tuần",
    "lnh_1m": "Lãi suất liên ngân hàng 1 tháng",
    "omo_ls": "Lãi suất OMO (mua kỳ hạn)",
    "omo_rong": "OMO bơm hay hút ròng trong tuần",
    "tin_phieu": "Tín phiếu NHNN đang lưu hành",
    "usd_tu_do": "USD tự do (bán ra)",
    "huy_dong_12t": "Lãi suất huy động 12 tháng, nhóm ngân hàng lớn",
    "tin_dung": "Tăng trưởng tín dụng từ đầu năm",
    "cpi": "CPI so với cùng kỳ",
}
VALUE_MAX = 40
SOURCE_MAX = 120
LINK_MAX = 500
MANUAL_OLDEST_DAYS = 400
FEED_FILE = "vi-mo.json"
FEED_MAX = 64 * 1024


# --- Lấy số ---


def _get(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=timeout, context=tls_context()) as response:
        body = response.read(BODY_MAX + 1)
    if len(body) > BODY_MAX:
        raise ValueError("Câu trả lời quá lớn")
    return body.decode("utf-8", errors="replace")


def _vn_float(text):
    """ "25.600" hay "24.370,00" thành số."""
    return float(text.replace(".", "").replace(",", "."))


def _day(text, pattern):
    return datetime.strptime(text, pattern).date().isoformat()


def parse_sbv(page):
    """Tỷ giá trung tâm và tỷ giá tham khảo mua, bán từ trang Tỷ giá của NHNN. Trang đổi dạng thì trả None."""
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " | ", text)).split())
    rate = re.search(r"1 Đô la Mỹ\s*=\s*(?:\|\s*)*([\d.]+)\s*VND", text)
    day = re.search(r"áp dụng cho ngày\s*(\d{2}/\d{2}/\d{4})", text)
    if not rate or not day:
        return None
    try:
        central = _vn_float(rate.group(1))
        found = {"central": central, "day": _day(day.group(1), "%d/%m/%Y")}
    except ValueError:
        return None
    if not 15000 <= central <= 45000:
        return None
    band = re.search(r"USD\s*(?:\|\s*)+Đô la Mỹ\s*(?:\|\s*)+([\d.,]+)\s*(?:\|\s*)+([\d.,]+)", text)
    if band:
        try:
            buy, sell = _vn_float(band.group(1)), _vn_float(band.group(2))
            if 15000 <= buy <= sell <= 45000:
                found.update(buy=buy, sell=sell)
        except ValueError:
            pass
    return found


def fetch_sbv():
    return parse_sbv(_get(SBV_URL, 90))


def parse_fed(body):
    data = json.loads(body)
    row = data["refRates"][0]
    rate = row["percentRate"]
    if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not 0 <= rate <= 30:
        return None
    found = {"rate": float(rate), "day": date.fromisoformat(row["effectiveDate"]).isoformat()}
    low, high = row.get("targetRateFrom"), row.get("targetRateTo")
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (low, high)):
        found.update(target_low=float(low), target_high=float(high))
    return found


def fetch_fed():
    effr = parse_fed(_get(FED_URL.format(kind="unsecured/effr"), 20))
    sofr = parse_fed(_get(FED_URL.format(kind="secured/sofr"), 20))
    return {"effr": effr, "sofr": sofr} if effr and sofr else None


def parse_ust(body):
    """Hai dòng mới nhất của bảng lợi suất trái phiếu Mỹ: mức hôm đó và thay đổi so với phiên trước."""
    rows = []
    for row in csv.DictReader(io.StringIO(body)):
        try:
            day = _day(row["Date"], "%m/%d/%Y")
            rates = {name: float(row[name]) for name, _ in UST_TENORS}
        except (KeyError, TypeError, ValueError):
            continue
        if all(0 <= value <= 30 for value in rates.values()):
            bills = {}
            for name in UST_BILLS:
                try:
                    value = float(row.get(name) or "")
                except (TypeError, ValueError):
                    continue
                if 0 <= value <= 30:
                    bills[name] = value
            rows.append((day, rates, bills))
    rows.sort(key=lambda row: row[0], reverse=True)
    if not rows:
        return None
    latest = rows[0]
    previous = rows[1][1] if len(rows) > 1 else None
    return {"day": latest[0], "rates": latest[1], "bills": latest[2],
            "changes": {name: round(latest[1][name] - previous[name], 2) for name in latest[1]} if previous else {}}


def fetch_ust(today=None):
    year = (today or date.today()).year
    for attempt in (year, year - 1):  # Đầu tháng 1 bảng của năm mới còn trống.
        found = parse_ust(_get(UST_URL.format(year=attempt), 30))
        if found:
            return found
    return None


def _finfo_latest(path, code):
    query = urllib.parse.urlencode({"q": f"code:{code}~locale:VN", "sort": "tradingDate:desc", "size": 1}, safe=":~")
    rows = json.loads(_get(f"{FINFO}/{path}?{query}", 15)).get("data") or []
    row = rows[0] if rows else {}
    close, change = row.get("closePrice"), row.get("changePct")
    if not isinstance(close, (int, float)) or isinstance(close, bool) or close <= 0:
        return None
    return {"close": float(close), "day": date.fromisoformat(row["tradingDate"]).isoformat(),
            "percent": float(change) if isinstance(change, (int, float)) and not isinstance(change, bool) else None}


def fetch_fx():
    found = _finfo_latest("currencies", "USD_VND")
    return found if found and 15000 <= found["close"] <= 45000 else None


def fetch_goods():
    found = {}
    for code, _, _ in GOODS:
        row = _finfo_latest("commodities", code)
        if row:
            found[code] = row
    return found or None


# Mỗi nguồn: (hàm lấy, bao lâu lấy lại một lần).
SOURCES = {"sbv": (fetch_sbv, 3 * 3600), "fed": (fetch_fed, 3 * 3600), "ust": (fetch_ust, 3 * 3600),
           "fx": (fetch_fx, 30 * 60), "goods": (fetch_goods, 30 * 60)}


def refresh(db, now=None, sources=None):
    """Lấy lại những nguồn đã tới hạn. Lỗi thì giữ số cũ và RETRY_SECONDS sau mới thử lại. Trả về tên các nguồn vừa có số mới."""
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return []
    now = time.time() if now is None else now
    state = {row[0]: (row[1], row[2]) for row in db.execute("SELECT name, fetched_at, tried_at FROM macro_auto")}
    updated = []
    for name, (fetch, ttl) in (sources or SOURCES).items():
        fetched_at, tried_at = state.get(name, (0, 0))
        if now - fetched_at < ttl or now - tried_at < RETRY_SECONDS:
            continue
        try:
            found = fetch()
        except Exception as error:  # Nguồn ngoài: lỗi kiểu gì cũng chỉ làm phần đó giữ số cũ.
            log.warning("Không lấy được số vĩ mô %s: %s", name, type(error).__name__)
            found = None
        if found:
            db.execute(
                "INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (name) DO UPDATE SET data = excluded.data, fetched_at = excluded.fetched_at, tried_at = excluded.tried_at",
                (name, json.dumps(found), now, now),
            )
            updated.append(name)
        else:
            db.execute(
                "INSERT INTO macro_auto (name, tried_at) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET tried_at = excluded.tried_at",
                (name, now),
            )
        db.commit()
    return updated


# --- Số nhập tay ---


def _clean(text):
    kept = "".join(" " if char.isspace() else char for char in unicodedata.normalize("NFC", text)
                   if char.isspace() or unicodedata.category(char)[0] != "C")
    return " ".join(kept.split())


def check_manual(key, value, as_of, source, link, today):
    """(dòng đã làm sạch, lỗi). Sai thì dòng là None."""
    if key not in MANUAL:
        return None, f"Không có số nào tên {key}."
    if not all(isinstance(item, str) for item in (value, as_of, source, link)):
        return None, f"{key}: mọi trường phải là chữ."
    value, source, link = _clean(value), _clean(source), link.strip()
    if not value or len(value) > VALUE_MAX:
        return None, f"{key}: mức phải có và dài tối đa {VALUE_MAX} ký tự."
    if not source or len(source) > SOURCE_MAX:
        return None, f"{key}: phải ghi nguồn, tối đa {SOURCE_MAX} ký tự."
    try:
        day = date.fromisoformat(as_of.strip())
    except ValueError:
        return None, f"{key}: ngày phải có dạng YYYY-MM-DD."
    if not today - timedelta(days=MANUAL_OLDEST_DAYS) <= day <= today:
        return None, f"{key}: ngày của số liệu không được ở tương lai hay quá cũ."
    if link:
        try:
            parts = urlsplit(link)
            good = parts.scheme == "https" and bool(parts.hostname)
        except ValueError:
            good = False
        if not good or len(link) > LINK_MAX or any(char.isspace() for char in link):
            return None, f"{key}: link nguồn phải bắt đầu bằng https://."
    return {"key": key, "value": value, "as_of": day.isoformat(), "source": source, "link": link}, None


def save_manual(db, row, stamp):
    db.execute(
        "INSERT INTO macro_manual (key, value, as_of, source, link, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value, as_of = excluded.as_of, source = excluded.source, "
        "link = excluded.link, updated_at = excluded.updated_at",
        (row["key"], row["value"], row["as_of"], row["source"], row["link"], stamp),
    )
    db.execute("INSERT OR REPLACE INTO macro_manual_log (key, as_of, value, source) VALUES (?, ?, ?, ?)",
               (row["key"], row["as_of"], row["value"], row["source"]))


def take_feed(folder, db, today, stamp):
    """Agent viết bài gửi số vĩ mô bằng file vi-mo.json trong hộp chờ. Trả (số dòng đã ghi, các lỗi), hoặc None khi không có file.
    Dòng đúng thì ghi, dòng sai thì bỏ và báo. File đọc xong được đổi tên, không xoá."""
    path = Path(folder) / FEED_FILE
    if not path.is_file():
        return None
    saved, errors = 0, []
    try:
        # Symlink hay hard link có thể trỏ tới file riêng của máy (.env...). Hộp chờ chỉ nhận file thật.
        if path.is_symlink() or path.lstat().st_nlink > 1:
            raise ValueError("phải là file thật, không phải symlink hay hard link")
        if path.stat().st_size > FEED_MAX:
            raise ValueError("file lớn hơn 64 KB")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("file phải là một đối tượng JSON, mỗi khoá là một số liệu")
        for key, item in data.items():
            item = item if isinstance(item, dict) else {}
            row, error = check_manual(key, item.get("value", ""), item.get("as_of", ""), item.get("source", ""),
                                      item.get("link", ""), today)
            if error:
                errors.append(error)
            else:
                save_manual(db, row, stamp)
                saved += 1
    except (OSError, ValueError, RecursionError) as error:
        errors.append(f"Không đọc được {FEED_FILE}: {error}")
    name = f"vi-mo-{datetime.now().strftime('%Y%m%d-%H%M%S')}{'-loi' if errors else ''}.json"
    target = Path(folder).parent / ("phan-tich-loi" if errors else "phan-tich-da-dang")
    target.mkdir(parents=True, exist_ok=True)
    path.rename(target / name)
    return saved, errors


# --- Dựng trang ---


def _short_day(text):
    return date.fromisoformat(text).strftime("%d/%m/%Y")


def _stale(text, today):
    return (today - date.fromisoformat(text)).days > STALE_DAYS


def _signed(value, decimals=2, suffix=""):
    if value is None:
        return "", ""
    text = ("+" if value > 0 else "") + market.vn_number(value, decimals) + suffix
    return text, "tang" if value > 0 else "giam" if value < 0 else ""


def _row(name, value, day, today, change=("", ""), note=""):
    return {"name": name, "value": value, "change": change[0], "direction": change[1], "day": _short_day(day),
            "stale": _stale(day, today), "note": note}


def load_auto(db):
    found = {}
    for name, data in db.execute("SELECT name, data FROM macro_auto WHERE data != ''"):
        try:
            found[name] = json.loads(data)
        except ValueError:
            pass
    return found


def view(db, today):
    """Các phần của trang /vi-mo. Phần nào chưa có số thì không có trong danh sách."""
    auto = load_auto(db)
    sections = []
    sbv, fx = auto.get("sbv"), auto.get("fx")
    rows = []
    if sbv:
        rows.append(_row("Tỷ giá trung tâm", market.vn_number(sbv["central"], 0) + " đ/USD", sbv["day"], today, note="NHNN"))
        if "buy" in sbv:
            rows.append(_row("Tỷ giá tham khảo tại NHNN, mua và bán",
                             f"{market.vn_number(sbv['buy'], 0)} và {market.vn_number(sbv['sell'], 0)}", sbv["day"], today, note="NHNN"))
    if fx:
        rows.append(_row("USD/VND trên thị trường", market.vn_number(fx["close"], 0) + " đ/USD", fx["day"], today,
                         _signed(fx.get("percent"), 2, "%"), "VNDirect"))
    if sbv and fx and abs((date.fromisoformat(fx["day"]) - date.fromisoformat(sbv["day"])).days) <= 4:
        gap = (fx["close"] - sbv["central"]) / sbv["central"] * 100
        rows.append(_row("Thị trường so với trung tâm", _signed(gap, 2, "%")[0], min(fx["day"], sbv["day"]), today,
                         note="tự tính, biên độ cho phép ±5%"))
    if rows:
        sections.append({"key": "ty-gia", "title": "Tỷ giá", "rows": rows,
                         "sources": [("Ngân hàng Nhà nước", SBV_PAGE), ("VNDirect", "https://www.vndirect.com.vn")]})
    manual = [dict(zip(("key", "value", "as_of", "source", "link"), row)) for row in
              db.execute("SELECT key, value, as_of, source, link FROM macro_manual")]
    order = list(MANUAL)
    manual = sorted((row for row in manual if row["key"] in MANUAL), key=lambda row: order.index(row["key"]))
    if manual:
        rows = []
        for item in manual:
            row = _row(MANUAL[item["key"]], item["value"], item["as_of"], today, note=item["source"])
            row["link"] = item["link"]
            rows.append(row)
        sections.append({"key": "viet-nam", "title": "Tiền tệ Việt Nam", "rows": rows, "manual": True, "sources": []})
    fed, ust = auto.get("fed"), auto.get("ust")
    rows = []
    if fed:
        effr = fed["effr"]
        if "target_low" in effr:
            rows.append(_row("Lãi suất mục tiêu của Fed",
                             f"{market.vn_number(effr['target_low'])}% đến {market.vn_number(effr['target_high'])}%",
                             effr["day"], today, note="Fed New York"))
        rows.append(_row("Lãi suất quỹ liên bang thực tế (EFFR)", market.vn_number(effr["rate"]) + "%", effr["day"], today,
                         note="Fed New York"))
        rows.append(_row("SOFR", market.vn_number(fed["sofr"]["rate"]) + "%", fed["sofr"]["day"], today, note="Fed New York"))
    if ust:
        for name, label in UST_TENORS:
            rows.append(_row(f"Trái phiếu Mỹ {label}", market.vn_number(ust["rates"][name]) + "%", ust["day"], today,
                             _signed(ust["changes"].get(name), 2, " điểm"), "Bộ Tài chính Mỹ"))
        spread = ust["rates"]["10 Yr"] - ust["rates"]["2 Yr"]
        rows.append(_row("Chênh lệch 10 năm trừ 2 năm", _signed(spread, 2, " điểm")[0], ust["day"], today, note="tự tính"))
    if rows:
        sections.append({"key": "my", "title": "Lãi suất Mỹ", "rows": rows,
                         "sources": [("Fed New York", FED_PAGE), ("Bộ Tài chính Mỹ", UST_PAGE)]})
    goods = auto.get("goods") or {}
    rows = [_row(label, f"{market.vn_number(goods[code]['close'])} {unit}", goods[code]["day"], today,
                 _signed(goods[code].get("percent"), 2, "%"), "VNDirect") for code, label, unit in GOODS if code in goods]
    if rows:
        sections.append({"key": "hang-hoa", "title": "Hàng hoá", "rows": rows,
                         "sources": [("VNDirect", "https://www.vndirect.com.vn")]})
    return sections


def manual_form(db):
    """Mọi số nhập tay, kể cả số chưa điền, cho trang /admin/vi-mo."""
    saved = {row[0]: row for row in db.execute("SELECT key, value, as_of, source, link FROM macro_manual")}
    return [{"key": key, "label": label, "value": saved[key][1] if key in saved else "",
             "as_of": saved[key][2] if key in saved else "", "source": saved[key][3] if key in saved else "",
             "link": saved[key][4] if key in saved else ""} for key, label in MANUAL.items()]
