"""Việt Nam và ASEAN (/vi-mo/asean): tám chỉ tiêu vĩ mô của Việt Nam đặt cạnh các nước láng giềng.

Nguồn (miễn phí, không cần khoá). Máy chủ tự lấy ở nền, mỗi tuần một lần (loop, chạy trong serve.py); trang chỉ đọc
số đã lưu trong bảng asean_data, không bao giờ gọi ra ngoài lúc khách mở trang:
- IMF, Triển vọng Kinh tế Thế giới (WEO), qua API SDMX 2.1 của IMF (api.imf.org, bản mới nhất của bộ WEO, dạng
  XML): tăng trưởng GDP thực, lạm phát, cán cân vãng lai, nợ chính phủ, GDP đầu người theo sức mua, thất nghiệp.
  Có cả số dự báo; năm có số thật cuối cùng của từng nước đọc từ thuộc tính LATEST_ACTUAL_ANNUAL_DATA, năm sau đó
  là dự báo. Mỗi chỉ tiêu một lần hỏi cho cả bảy nước. Dạng JSON (SDMX 3.0) bỏ mất thuộc tính đó khi hỏi gộp nhiều
  nước nên không dùng. Trang DataMapper của IMF (imf.org/external/datamapper) chặn máy chủ bằng rào chống bot nên
  cũng không dùng.
- Ngân hàng Thế giới (api.worldbank.org, bộ Chỉ số Phát triển Thế giới): FDI vào ròng và xuất khẩu, theo % GDP.
  Một lần hỏi lấy cả bảy nước.
Lỗi kiểu gì cũng giữ số cũ. MARKET_ENABLED=0 (kiểm thử, xem thử) thì không gọi ra ngoài.
Chạy tay: python asean.py (lấy lại ngay mọi chỉ tiêu, không chờ hạn tuần).
"""
import json
import logging
import math
import os
import sqlite3
import sys
import time
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

from markupsafe import Markup, escape

import ban_chu
import bieu_do
from spotify import tls_context

log = logging.getLogger("site.asean")

USER_AGENT = "hoangphucle.com (trang ca nhan)"
BODY_MAX = 1024 * 1024
IMF_URL = "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO,~/{countries}.{code}.A?startPeriod={start}"
IMF_PAGE = "https://data.imf.org/en/datasets/IMF.RES:WEO"
WB_URL = ("https://api.worldbank.org/v2/country/{countries}/indicator/{code}"
          "?format=json&per_page=1000&date={start}:{end}")
WB_PAGE = "https://data.worldbank.org/indicator/{code}"
WB_HOME = "https://data.worldbank.org"
IMF_TIMEOUT = 45
IMF_ATTEMPTS = 3
WB_TIMEOUT = 60
PAUSE_SECONDS = 20  # Lần thử lại thứ n chờ n lần chừng này giây.
REFRESH_SECONDS = 7 * 86400
RETRY_SECONDS = 6 * 3600
CHECK_SECONDS = 3600
START_YEAR = 2010
SCALE_RATIO = 1.75  # Nước tham chiếu làm biểu đồ giãn quá mức này thì không vẽ, chỉ ghi trong bảng.
SCHEMA = """
CREATE TABLE IF NOT EXISTS asean_data (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL DEFAULT '',
    fetched_at REAL NOT NULL DEFAULT 0,
    tried_at REAL NOT NULL DEFAULT 0
);
"""

# Chứng chỉ gốc công khai "Sectigo Public Server Authentication Root R46" (SHA-256 7B:B6:47:A6:2A:EE:AC:88:BF:25:7A:A5:
# 22:D0:1F:FE:A3:95:E0:AB:45:C7:3F:93:F6:56:54:EC:38:F2:5A:06), chép từ kho chứng chỉ gốc của macOS. api.imf.org dùng
# chứng chỉ của gốc này, mà file /etc/ssl/cert.pem (Python của trang đọc) chưa có. Chỉ thêm một gốc tin cậy, vẫn kiểm
# tra chứng chỉ như thường.
SECTIGO_R46 = """
-----BEGIN CERTIFICATE-----
MIIFijCCA3KgAwIBAgIQdY39i658BwD6qSWn4cetFDANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNNDYwMzIxMjM1OTU5WjBfMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQDEy1TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYwggIiMA0GCSqGSIb3DQEB
AQUAA4ICDwAwggIKAoICAQCTvtU2UnXYASOgHEdCSe5jtrch/cSV1UgrJnwUUxDa
ef0rty2k1Cz66jLdScK5vQ9IPXtamFSvnl0xdE8H/FAh3aTPaE8bEmNtJZlMKpnz
SDBh+oF8HqcIStw+KxwfGExxqjWMrfhu6DtK2eWUAtaJhBOqbchPM8xQljeSM9xf
iOefVNlI8JhD1mb9nxc4Q8UBUQvX4yMPFF1bFOdLvt30yNoDN9HWOaEhUTCDsG3X
ME6WW5HwcCSrv0WBZEMNvSE6Lzzpng3LILVCJ8zab5vuZDCQOc2TZYEhMbUjUDM3
IuM47fgxMMxF/mL50V0yeUKH32rMVhlATc6qu/m1dkmU8Sf4kaWD5QazYw6A3OAS
VYCmO2a0OYctyPDQ0RTp5A1NDvZdV3LFOxxHVp3i1fuBYYzMTYCQNFu31xR13NgE
SJ/AwSiItOkcyqex8Va3e0lMWeUgFaiEAin6OJRpmkkGj80feRQXEgyDet4fsZfu
+Zd4KKTIRJLpfSYFplhym3kT2BFfrsU4YjRosoYwjviQYZ4ybPUHNs2iTG7sijbt
8uaZFURww3y8nDnAtOFr94MlI1fZEoDlSfB1D++N6xybVCi0ITz8fAr/73trdf+L
HaAZBav6+CuBQug4urv7qv094PPK306Xlynt8xhW6aWWrL3DkJiy4Pmi1KZHQ3xt
zwIDAQABo0IwQDAdBgNVHQ4EFgQUVnNYZJX5khqwEioEYnmhQBWIIUkwDgYDVR0P
AQH/BAQDAgGGMA8GA1UdEwEB/wQFMAMBAf8wDQYJKoZIhvcNAQEMBQADggIBAC9c
mTz8Bl6MlC5w6tIyMY208FHVvArzZJ8HXtXBc2hkeqK5Duj5XYUtqDdFqij0lgVQ
YKlJfp/imTYpE0RHap1VIDzYm/EDMrraQKFz6oOht0SmDpkBm+S8f74TlH7Kph52
gDY9hAaLMyZlbcp+nv4fjFg4exqDsQ+8FxG75gbMY/qB8oFM2gsQa6H61SilzwZA
Fv97fRheORKkU55+MkIQpiGRqRxOF3yEvJ+M0ejf5lG5Nkc/kLnHvALcWxxPDkjB
JYOcCj+esQMzEhonrPcibCTRAUH4WAP+JWgiH5paPHxsnnVI84HxZmduTILA7rpX
DhjvLpr3Etiga+kFpaHpaPi8TD8SHkXoUsCjvxInebnMMTzD9joiFgOgyY9mpFui
TdaBJQbpdqQACj7LzTWb4OE4y2BThihCQRxEV+ioratF4yUQvNs+ZUH7G6aXD+u5
dHn5HrwdVw1Hr8Mvn4dGp+smWg9WY7ViYG4A++MnESLn/pmPNPW56MORcr3Ywx65
LvKRRFHQV80MNNVIIb/bE/FmJUNS0nAiNs2fxBx1IK1jcmMGDw4nztJqDby1ORrp
0XZ60Vzk50lJLVU3aPAaOpg+VBeHVOmmJ1CJeyAvP/+/oYtKR5j/K3tJPsMpRmAY
QqszKbrAKbkTidOIijlBO8n9pu0f9GBj39ItVQGL
-----END CERTIFICATE-----
"""

# (mã ISO, tên, thuộc ASEAN). Việt Nam và bốn nước cùng nhóm luôn được vẽ; Singapore và Trung Quốc là mốc tham chiếu,
# số lớn hơn hẳn thì không vẽ cho khỏi ép dẹt các đường khác. Trung Quốc không thuộc ASEAN nên không xếp hạng.
COUNTRIES = (
    ("VNM", "Việt Nam", True), ("THA", "Thái Lan", True), ("IDN", "Indonesia", True), ("MYS", "Malaysia", True),
    ("PHL", "Philippines", True), ("SGP", "Singapore", True), ("CHN", "Trung Quốc", False),
)
NAMES = {code: name for code, name, _ in COUNTRIES}
CORE = ("VNM", "THA", "IDN", "MYS", "PHL")
HOME = "VNM"
# Màu dự phòng khi không có CSS (bảng màu sáng của skill dataviz, mỗi nước một màu cố định). CSS của trang đè lên.
FALLBACK = {"VNM": "#2a78d6", "THA": "#eb6834", "IDN": "#1baf7a", "MYS": "#eda100", "PHL": "#e87ba4",
            "CHN": "#008300", "SGP": "#6250d6"}

INDICATORS = (
    {"key": "tang-truong", "source": "imf", "code": "NGDP_RPCH", "title": "Tăng trưởng GDP thực",
     "unit": "%", "places": 1, "limits": (-60, 60), "zero": False,
     "explain": "Nền kinh tế làm ra nhiều hơn năm trước bao nhiêu phần trăm, sau khi đã trừ phần do giá cả tăng; "
                "số càng cao thì kinh tế lớn lên càng nhanh."},
    {"key": "lam-phat", "source": "imf", "code": "PCPIPCH", "title": "Lạm phát",
     "unit": "%", "places": 1, "limits": (-50, 1000), "zero": False,
     "explain": "Giá hàng hoá và dịch vụ mà người dân mua tăng bao nhiêu phần trăm so với năm trước (bình quân cả năm); "
                "lạm phát cao thì cùng một số tiền mua được ít đồ hơn."},
    {"key": "vang-lai", "source": "imf", "code": "BCA_NGDPD", "title": "Cán cân vãng lai",
     "unit": "% GDP", "places": 1, "limits": (-100, 100), "zero": False,
     "explain": "Phần chênh giữa tiền một nước thu từ nước ngoài (bán hàng, dịch vụ, kiều hối) và tiền trả ra ngoài, "
                "so với quy mô nền kinh tế; số dương nghĩa là thu về nhiều hơn chi ra."},
    {"key": "no-cong", "source": "imf", "code": "GGXWDG_NGDP", "title": "Nợ chính phủ",
     "unit": "% GDP", "places": 1, "limits": (0, 1000), "zero": True,
     "explain": "Tổng số tiền nhà nước (trung ương và địa phương) đang nợ, so với quy mô nền kinh tế; tỷ lệ càng cao "
                "thì càng nhiều tiền thuế phải dành để trả lãi."},
    {"key": "gdp-dau-nguoi", "source": "imf", "code": "PPPPC", "title": "GDP bình quân đầu người theo sức mua",
     "unit": "đô la quốc tế", "places": 0, "limits": (0, 1_000_000), "zero": True,
     "explain": "Mỗi người dân làm ra bao nhiêu giá trị trong một năm, đã quy về cùng một mặt bằng giá (sức mua tương "
                "đương, PPP) để so được mức sống giữa những nước có giá cả rất khác nhau."},
    {"key": "that-nghiep", "source": "imf", "code": "LUR", "title": "Tỷ lệ thất nghiệp",
     "unit": "%", "places": 1, "limits": (0, 100), "zero": True,
     "explain": "Trong những người muốn đi làm, bao nhiêu phần trăm đang tìm mà chưa có việc; mỗi nước đo một kiểu, "
                "vì vậy nên xem xu hướng của từng nước hơn là so từng con số."},
    {"key": "fdi", "source": "wb", "code": "BX.KLT.DINV.WD.GD.ZS", "title": "Vốn FDI vào ròng",
     "unit": "% GDP", "places": 1, "limits": (-100, 500), "zero": False,
     "explain": "Tiền nhà đầu tư nước ngoài bỏ vào để xây nhà máy hay nắm phần lớn doanh nghiệp, trừ phần họ rút ra, "
                "so với quy mô nền kinh tế; số cao cho thấy nước đó đang hút vốn sản xuất từ bên ngoài."},
    {"key": "xuat-khau", "source": "wb", "code": "NE.EXP.GNFS.ZS", "title": "Xuất khẩu hàng hoá và dịch vụ",
     "unit": "% GDP", "places": 1, "limits": (0, 1000), "zero": True,
     "explain": "Giá trị hàng hoá và dịch vụ bán ra nước ngoài so với quy mô nền kinh tế; số càng cao thì nền kinh tế "
                "càng dựa vào khách nước ngoài và càng chịu ảnh hưởng khi thế giới mua ít đi."},
)
BY_CODE = {item["code"]: item for item in INDICATORS}

LAYOUTS = {
    "rong": {"width": 640, "height": 300, "font": 12, "ticks": 5, "end_label": True},
    "hep": {"width": 340, "height": 250, "font": 12, "ticks": 4, "end_label": False},
}
DASH = "5 4"


# --- Lấy số ---


def tls():
    """Kiểm tra chứng chỉ như mọi nguồn khác của trang, thêm gốc Sectigo R46 cho api.imf.org."""
    context = tls_context()
    context.load_verify_locations(cadata=SECTIGO_R46)
    return context


def _get(url, timeout, accept):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(request, timeout=timeout, context=tls()) as response:
        body = response.read(BODY_MAX + 1)
    if len(body) > BODY_MAX:
        raise ValueError("Câu trả lời quá lớn")
    return body.decode("utf-8", errors="replace")


def _number(raw, limits):
    """Một ô số liệu thành float; ô trống, chữ lạ, NaN hay số ngoài khoảng hợp lý thì None."""
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    low, high = limits
    return value if math.isfinite(value) and low <= value <= high else None


def _year(raw):
    text = str(raw).strip() if isinstance(raw, (str, int)) and not isinstance(raw, bool) else ""
    return int(text) if len(text) == 4 and text.isdigit() and 1900 <= int(text) <= 2100 else None


def _day(raw):
    """"2026-10-13T02:00:00Z" hay "2026-11-11" thành "2026-10-13"; sai dạng thì None."""
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip()[:10]).isoformat()
    except ValueError:
        return None


def _local(tag):
    """Tên thẻ XML bỏ phần không gian tên: "{...message}DataSet" thành "DataSet"."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_imf(body, code):
    """Bảng WEO của một chỉ tiêu cho mọi nước, dạng SDMX-ML 2.1 "structure specific" của api.imf.org:
    DataSet (có PUBLICATION_DATE) chứa các thẻ Group (mỗi nước một thẻ, có LATEST_ACTUAL_ANNUAL_DATA là năm có số
    thật cuối cùng) và Series (mỗi nước một chuỗi, mỗi năm một thẻ Obs).
    Trả {"countries": {"VNM": {"values": {"2010": 9.2, ...}, "actual_until": 2025}}, "published": "2026-10-13"};
    sai dạng thì None. Nước không ghi năm số thật cuối thì actual_until là None."""
    if not isinstance(body, str) or "<!DOCTYPE" in body or "<!ENTITY" in body:
        return None  # Câu trả lời số liệu không bao giờ cần khai báo thực thể; có thì bỏ, khỏi lo bom XML.
    limits = BY_CODE[code]["limits"]
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    dataset = next((node for node in root.iter() if _local(node.tag) == "DataSet"), None)
    if dataset is None:
        return None
    actual, countries = {}, {}
    for node in dataset:
        kind, country = _local(node.tag), node.get("COUNTRY")
        if node.get("INDICATOR") != code or country not in NAMES:
            continue
        if kind == "Group" and _year(node.get("LATEST_ACTUAL_ANNUAL_DATA")):
            actual[country] = _year(node.get("LATEST_ACTUAL_ANNUAL_DATA"))
        elif kind == "Series" and node.get("FREQUENCY", "A") == "A":
            values = {}
            for cell in node:
                year, value = _year(cell.get("TIME_PERIOD")), _number(cell.get("OBS_VALUE"), limits)
                if _local(cell.tag) == "Obs" and year and year >= START_YEAR and value is not None:
                    values[str(year)] = round(value, 4)
            if values:
                countries[country] = values
    if not countries:
        return None
    return {"countries": {country: {"values": values, "actual_until": actual.get(country)}
                          for country, values in countries.items()},
            "published": _day(dataset.get("PUBLICATION_DATE")) or _day(dataset.get("UPDATE_DATE"))}


def parse_wb(body, code):
    """Bảng của Ngân hàng Thế giới (API v2, format=json) cho mọi nước trong COUNTRIES.
    Trả {"countries": {"VNM": {"values": {...}, "actual_until": 2025}}, "published": "2026-11-11"}; sai dạng thì None."""
    limits = BY_CODE[code]["limits"]
    try:
        data = json.loads(body)
        if not isinstance(data, list) or len(data) < 2 or not isinstance(data[0], dict) or not isinstance(data[1], list):
            return None  # Lỗi của API cũng là JSON: [{"message": [...]}].
        countries = {}
        for row in data[1]:
            if not isinstance(row, dict) or (row.get("indicator") or {}).get("id") != code:
                continue
            country, year = row.get("countryiso3code"), _year(row.get("date"))
            value = _number(row.get("value"), limits)
            if country in NAMES and year and year >= START_YEAR and value is not None:
                countries.setdefault(country, {})[str(year)] = round(value, 4)
        published = _day(data[0].get("lastupdated"))
    except (LookupError, TypeError, ValueError, AttributeError):
        return None
    if not countries:
        return None
    return {"countries": {country: {"values": values, "actual_until": max(int(year) for year in values)}
                          for country, values in countries.items()},
            "published": published}


def _keep_old(found, previous):
    """Nước nào lần này không có số thì giữ số cũ của nước đó."""
    for code, _, _ in COUNTRIES:
        old = ((previous or {}).get("countries") or {}).get(code)
        if code not in found["countries"] and old:
            found["countries"][code] = old
    return found


def fetch_imf(indicator, previous=None, pause=PAUSE_SECONDS):
    """Một lần hỏi cho cả bảy nước. API của IMF thỉnh thoảng trả lỗi 500 (sau khoảng 30 giây) rồi lần sau lại được,
    nên thử tối đa IMF_ATTEMPTS lần. Trả (dữ liệu, xong chưa)."""
    url = IMF_URL.format(countries="+".join(code for code, _, _ in COUNTRIES), code=indicator["code"], start=START_YEAR)
    found, problem = None, "không đọc được câu trả lời"
    for attempt in range(IMF_ATTEMPTS):
        if attempt and pause:
            time.sleep(pause * attempt)
        try:
            found = parse_imf(_get(url, IMF_TIMEOUT, "application/xml"), indicator["code"])
        except Exception as error:  # Nguồn ngoài: lỗi kiểu gì cũng chỉ làm chỉ tiêu này giữ số cũ.
            problem = type(error).__name__
        if found:
            break
    if not found:
        log.warning("Không lấy được %s từ IMF sau %d lần: %s", indicator["code"], IMF_ATTEMPTS, problem)
        return None, False
    for item in found["countries"].values():
        if item["actual_until"] is None and found["published"]:
            item["actual_until"] = int(found["published"][:4]) - 1  # Theo lệ WEO: năm trước kỳ công bố là số thật.
    return _keep_old(found, previous), True


def fetch_wb(indicator, previous=None, today=None):
    year = (today or date.today()).year
    url = WB_URL.format(countries=";".join(code for code, _, _ in COUNTRIES), code=indicator["code"],
                        start=START_YEAR, end=year)
    found = parse_wb(_get(url, WB_TIMEOUT, "application/json"), indicator["code"])
    if not found:
        return None, False
    return _keep_old(found, previous), True


FETCHERS = {"imf": fetch_imf, "wb": fetch_wb}


def load(db):
    """{mã chỉ tiêu: dữ liệu đã lưu}. Dòng hỏng thì bỏ qua."""
    found = {}
    try:
        rows = db.execute("SELECT name, data FROM asean_data WHERE data != ''").fetchall()
    except sqlite3.OperationalError:
        return found  # Bảng chưa có (cơ sở dữ liệu cũ chưa chạy init_db).
    for name, data in rows:
        try:
            item = json.loads(data)
        except ValueError:
            continue
        if isinstance(item, dict) and isinstance(item.get("countries"), dict):
            found[name] = item
    return found


def refresh(db, now=None, fetchers=None, force=False):
    """Lấy lại những chỉ tiêu đã quá một tuần. Thiếu nước nào thì giữ số cũ của nước đó và RETRY_SECONDS sau thử lại.
    Trả về mã các chỉ tiêu vừa có số mới."""
    if os.environ.get("MARKET_ENABLED", "1") == "0":
        return []
    now = time.time() if now is None else now
    fetchers = fetchers or FETCHERS
    db.executescript(SCHEMA)
    state = {row[0]: (row[1], row[2], row[3]) for row in
             db.execute("SELECT name, data, fetched_at, tried_at FROM asean_data")}
    updated = []
    for indicator in INDICATORS:
        name = indicator["code"]
        data, fetched_at, tried_at = state.get(name, ("", 0, 0))
        if not force and (now - fetched_at < REFRESH_SECONDS or now - tried_at < RETRY_SECONDS):
            continue
        try:
            previous = json.loads(data) if data else None
        except ValueError:
            previous = None
        try:
            found, complete = fetchers[indicator["source"]](indicator, previous)
        except Exception as error:
            log.warning("Không lấy được %s: %s", name, type(error).__name__)
            found, complete = None, False
        if found and found.get("countries"):
            found["checked"] = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
            db.execute(
                "INSERT INTO asean_data (name, data, fetched_at, tried_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (name) DO UPDATE SET data = excluded.data, fetched_at = excluded.fetched_at, "
                "tried_at = excluded.tried_at",
                (name, json.dumps(found, ensure_ascii=False), now if complete else fetched_at, now),
            )
            updated.append(name)
        else:
            db.execute(
                "INSERT INTO asean_data (name, tried_at) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET tried_at = excluded.tried_at",
                (name, now),
            )
        db.commit()
    return updated


def loop(db_path):
    """Chạy suốt trong serve.py: mỗi giờ xem một lần, chỉ tiêu nào quá một tuần thì lấy lại."""
    while True:
        try:
            db = sqlite3.connect(db_path, timeout=5)
            try:
                refresh(db)
            finally:
                db.close()
        except Exception as error:
            log.warning("Không cập nhật được trang ASEAN: %s", type(error).__name__)
        time.sleep(CHECK_SECONDS)


# --- Dựng trang ---


def number(value, places, unit=""):
    """8.01883 thành "8,0%" (kiểu Việt Nam). unit chỉ gắn khi bắt đầu bằng %."""
    return bieu_do.number_text(value, places) + ("%" if unit.startswith("%") else "")


def short_day(text):
    day = date.fromisoformat(text)
    return f"{day.day}/{day.month}/{day.year}"


def source_label(indicator, data):
    """Chữ ghi nguồn có ngày, theo đúng ngày mà API báo."""
    published = _day((data or {}).get("published"))
    if indicator["source"] == "imf":
        edition = f" tháng {int(published[5:7])}/{published[:4]}" if published else ""
        return f"IMF, Triển vọng Kinh tế Thế giới (WEO){edition}", IMF_PAGE
    stamp = f", cập nhật ngày {short_day(published)}" if published else ""
    return f"Ngân hàng Thế giới, Chỉ số Phát triển Thế giới{stamp}", WB_PAGE.format(code=indicator["code"])


def _series(data, indicator):
    """{nước: {"values": {năm: số}, "actual_until": năm}} với năm là số nguyên; nước lạ hay số hỏng thì bỏ."""
    out = {}
    for country, item in (data.get("countries") or {}).items():
        if country not in NAMES or not isinstance(item, dict):
            continue
        values = {}
        for year, value in (item.get("values") or {}).items():
            year, value = _year(year), _number(value, indicator["limits"])
            if year and year >= START_YEAR and value is not None:
                values[year] = value
        if values:
            actual = item.get("actual_until")
            actual = actual if isinstance(actual, int) and not isinstance(actual, bool) else max(values)
            out[country] = {"values": values, "actual_until": actual}
    return out


def _drawn(series, indicator):
    """Những nước được vẽ. Việt Nam và bốn nước cùng nhóm luôn có; nước tham chiếu làm khoảng giá trị giãn quá
    SCALE_RATIO lần thì để riêng ra, chỉ ghi trong bảng."""
    core = [value for country in CORE if country in series for value in series[country]["values"].values()]
    if not core:
        return [code for code, _, _ in COUNTRIES if code in series], []
    low, high = min(core + ([0] if indicator["zero"] else [])), max(core)
    span = (high - low) or 1
    drawn, left_out = [], []
    for code, _, _ in COUNTRIES:
        if code not in series:
            continue
        if code not in CORE:
            values = list(series[code]["values"].values())
            if max(high, max(values)) - min(low, min(values)) > SCALE_RATIO * span:
                left_out.append(code)
                continue
        drawn.append(code)
    return drawn, left_out


def ranking(series, indicator):
    """Bảng xếp hạng năm có số thật gần nhất của Việt Nam (không có Việt Nam thì năm mới nhất có số thật).
    Xếp từ cao xuống thấp trong các nước ASEAN; Trung Quốc chỉ để tham chiếu, không có hạng."""
    if not series:
        return None
    year = series[HOME]["actual_until"] if HOME in series else max(item["actual_until"] for item in series.values())
    imf = indicator["source"] == "imf"
    rows = []
    for code, name, member in COUNTRIES:
        item = series.get(code)
        value = item["values"].get(year) if item else None
        later = item["values"].get(year + 1) if item and imf else None
        rows.append({"code": code, "name": name, "member": member, "value": value, "next": later,
                     "estimate": bool(item) and value is not None and year > item["actual_until"],
                     "home": code == HOME})
    ranked = sorted((row for row in rows if row["member"] and row["value"] is not None), key=lambda row: -row["value"])
    for place, row in enumerate(ranked, start=1):
        row["rank"] = place
    others = [row for row in rows if not (row["member"] and row["value"] is not None)]
    others.sort(key=lambda row: (row["value"] is None, row["member"]))
    has_next = any(row["next"] is not None for row in rows)
    home = next((row for row in ranked if row["home"]), None)
    return {"year": year, "rows": ranked + others, "count": len(ranked), "home": home, "has_next": has_next}


def with_unit(value, indicator):
    """Số kèm đơn vị để đọc trong câu: "8,0%", "6,7% GDP", "17.962 đô la quốc tế"."""
    unit = indicator["unit"]
    text = number(value, indicator["places"], unit)
    return text + ("" if unit == "%" else " GDP" if unit == "% GDP" else f" {unit}")


def rank_sentence(table, indicator):
    if not table:
        return ""
    home = table["home"]
    if not home:
        return f"Chưa có số của Việt Nam cho năm {table['year']}."
    return (f"Năm {table['year']}, Việt Nam ở mức {with_unit(home['value'], indicator)}, đứng thứ {home['rank']} "
            f"trong {table['count']} nước ASEAN có số (xếp từ cao xuống thấp).")


def _forecast_start(series, drawn):
    """Năm đầu tiên là dự báo, theo số đông các nước được vẽ (WEO thường như nhau cho mọi nước)."""
    actual = [series[code]["actual_until"] for code in drawn
              if any(year > series[code]["actual_until"] for year in series[code]["values"])]
    if not actual:
        return None
    return Counter(actual).most_common(1)[0][0] + 1


def _tooltip(year, series, drawn, indicator, forecast):
    """Chữ hiện khi rê chuột lên một năm. Năm dự báo ghi ở đầu; nước nào chưa có số thật trong một năm thường
    (IMF mới ước tính) thì ghi riêng "ước tính"."""
    ahead = bool(forecast) and year >= forecast
    parts = []
    for code in drawn:
        value = series[code]["values"].get(year)
        if value is not None:
            mark = " (ước tính)" if not ahead and year > series[code]["actual_until"] else ""
            parts.append(f"{NAMES[code]}: {number(value, indicator['places'], indicator['unit'])}{mark}")
    return f"{year}{' (dự báo)' if ahead else ''} · " + "; ".join(parts)


def describe(series, drawn, indicator, years):
    """Đoạn chữ tóm tắt cho trình đọc màn hình."""
    say = lambda value: number(value, indicator["places"], indicator["unit"])  # noqa: E731
    dashed = ", nét đứt là dự báo" if _forecast_start(series, drawn) else ""
    parts = [f"Biểu đồ đường, {years[0]} đến {years[-1]}{dashed}."]
    for code in drawn:
        item = series[code]
        values = item["values"]
        first = min(values)
        actual = max((year for year in values if year <= item["actual_until"]), default=None)
        text = f"{NAMES[code]}: năm {first} {say(values[first])}"
        if actual and actual != first:
            text += f", năm {actual} {say(values[actual])}"
        last = max(values)
        if last > item["actual_until"]:
            text += f", dự báo năm {last} {say(values[last])}"
        parts.append(text + ".")
    return " ".join(parts)


def svg(series, drawn, indicator, layout, ident):
    """Một bản vẽ (rộng cho máy tính, hẹp cho điện thoại): Việt Nam đậm, nước khác nhạt, dự báo nét đứt,
    nền nhạt cho các năm dự báo. Dùng chung cách chia vạch, viết số và giãn nhãn với bieu_do.py."""
    spec = LAYOUTS[layout]
    width, height, font = spec["width"], spec["height"], spec["font"]
    years = list(range(min(min(series[code]["values"]) for code in drawn),
                       max(max(series[code]["values"]) for code in drawn) + 1))
    count = len(years)
    present = [value for code in drawn for value in series[code]["values"].values()]
    low, high = min(present), max(present)
    if indicator["zero"]:
        low = min(low, 0)
    tick_values, tick_places = bieu_do.ticks(low, high, spec["ticks"])
    low, high = tick_values[0], tick_values[-1]
    tick_text = [bieu_do.number_text(value, tick_places) for value in tick_values]
    forecast = _forecast_start(series, drawn)
    home = series.get(HOME) if HOME in drawn else None

    left = max(bieu_do._width(text, font) for text in tick_text) + 10
    top = font + 14
    bottom = font + 16
    right = bieu_do._width(str(years[-1]), font) / 2 + 4
    end_text = None
    if spec["end_label"] and home:
        last = max(home["values"])
        end_text = number(home["values"][last], indicator["places"], indicator["unit"])
        right = max(right, bieu_do._width(end_text, font) + 14)
    plot_right, plot_bottom = width - right, height - bottom
    spacing = (plot_right - left) / (count - 1) if count > 1 else plot_right - left
    f = bieu_do._f

    def x_of(year):
        return left + (year - years[0]) * spacing if count > 1 else (left + plot_right) / 2

    def y_of(value):
        return plot_bottom - (value - low) / (high - low) * (plot_bottom - top)

    out = [f'<svg class="as-svg as-{layout}" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
           f'role="img" aria-labelledby="{ident}-t {ident}-d" font-size="{font}">',
           f'<title id="{ident}-t">{escape(indicator["title"])}, Việt Nam và các nước</title>',
           f'<desc id="{ident}-d">{escape(describe(series, drawn, indicator, years))}</desc>']
    if forecast and years[0] < forecast <= years[-1]:
        start = x_of(forecast - 1)
        out.append(f'<rect class="as-nen-du-bao" x="{f(start)}" y="{f(top)}" width="{f(plot_right - start)}" '
                   f'height="{f(plot_bottom - top)}" fill="#8a877d" fill-opacity="0.08"/>')
        out.append(f'<text class="as-chu-du-bao" x="{f(start + 4)}" y="{f(font)}">dự báo</text>')
    for value, text in zip(tick_values, tick_text):
        y = f(y_of(value))
        name = "as-goc" if value == 0 or (value == low and low > 0) else "as-luoi"
        out.append(f'<line class="{name}" x1="{f(left)}" x2="{f(plot_right)}" y1="{y}" y2="{y}" stroke="#e1e0d9"/>')
        out.append(f'<text class="as-truc" x="{f(left - 8)}" y="{f(y_of(value) + font * 0.35)}" '
                   f'text-anchor="end">{escape(text)}</text>')
    out.append(f'<text class="as-truc" x="0" y="{font}">{escape(indicator["unit"])}</text>')
    labels = [str(year) for year in years]
    for index in bieu_do._shown_labels(labels, spacing, font):
        out.append(f'<text class="as-truc" x="{f(x_of(years[index]))}" y="{f(plot_bottom + font + 8)}" '
                   f'text-anchor="middle">{labels[index]}</text>')

    # Nước khác vẽ trước, Việt Nam vẽ sau cùng để nằm trên.
    for code in sorted(drawn, key=lambda code: code == HOME):
        item = series[code]
        solid, dashed = [], []
        for part, keep in ((solid, lambda year: year <= item["actual_until"]),
                           (dashed, lambda year: year >= item["actual_until"])):
            pen = "M"
            for year in years:
                value = item["values"].get(year)
                if value is None or not keep(year):
                    pen = "M"
                    continue
                part.append(f"{pen}{f(x_of(year))},{f(y_of(value))}")
                pen = "L"
        look = "as-vn" if code == HOME else "as-khac"
        thick = "3" if code == HOME else "1.5"
        for part, extra in ((solid, ""), (dashed, f' stroke-dasharray="{DASH}"')):
            if sum(1 for step in part if step.startswith("L")):
                kind = "as-du-bao" if extra else "as-that"
                out.append(f'<path class="as-duong {look} {kind} as-n-{code}" d="{"".join(part)}" fill="none" '
                           f'stroke="{FALLBACK[code]}" stroke-width="{thick}" stroke-linejoin="round" '
                           f'stroke-linecap="round"{extra}/>')
    if home:
        actual = max((year for year in home["values"] if year <= home["actual_until"]), default=None)
        for year in {actual, max(home["values"])} - {None}:
            out.append(f'<circle class="as-diem as-n-{HOME}" cx="{f(x_of(year))}" cy="{f(y_of(home["values"][year]))}" '
                       f'r="4.5" fill="{FALLBACK[HOME]}"/>')
        if end_text:
            last = max(home["values"])
            out.append(f'<text class="as-nhan" x="{f(x_of(last) + 9)}" y="{f(y_of(home["values"][last]) + font * 0.35)}">'
                       f'{escape(end_text)}</text>')

    # Rê chuột: mỗi năm một dải dọc trong suốt, title là số của mọi nước năm đó.
    for year in years:
        x0, x1 = max(left, x_of(year) - spacing / 2), min(plot_right, x_of(year) + spacing / 2)
        out.append(f'<g class="as-vung"><title>{escape(_tooltip(year, series, drawn, indicator, forecast))}</title>'
                   f'<rect x="{f(x0)}" y="{f(top)}" width="{f(x1 - x0)}" height="{f(plot_bottom - top)}" '
                   f'fill="transparent"/><line x1="{f(x_of(year))}" x2="{f(x_of(year))}" y1="{f(top)}" '
                   f'y2="{f(plot_bottom)}"/></g>')
    out.append("</svg>")
    return "".join(out)


def data_table(series, drawn, indicator):
    """Bảng số liệu đầy đủ (gập lại), dùng lại bảng của bieu_do.py. Năm dự báo của Việt Nam ghi kèm chữ."""
    codes = [code for code, _, _ in COUNTRIES if code in series]
    years = sorted({year for code in codes for year in series[code]["values"]})
    forecast = _forecast_start(series, drawn or codes)
    rows = [(f"{year} (dự báo)" if forecast and year >= forecast else str(year),
             [series[code]["values"].get(year) for code in codes]) for year in years]
    chart = {"unit": indicator["unit"], "series": [NAMES[code] for code in codes], "rows": rows,
             "places": [indicator["places"]] * len(codes), "x_name": "Năm"}
    return Markup(bieu_do.table(chart))  # bieu_do.table đã thoát mọi chữ bên trong.


def section(indicator, data):
    """Một mục của trang: biểu đồ, bảng xếp hạng, câu giải thích, nguồn. Chưa có số thì chỉ có chữ."""
    base = {"key": indicator["key"], "title": indicator["title"], "explain": indicator["explain"],
            "unit": indicator["unit"], "code": indicator["code"], "imf": indicator["source"] == "imf"}
    label, link = source_label(indicator, data)
    base.update(source=label, source_link=link)
    series = _series(data or {}, indicator)
    if not series:
        return dict(base, empty=True)
    drawn, left_out = _drawn(series, indicator)
    table = ranking(series, indicator)
    notes = []
    for code in left_out:
        latest = series[code]["values"].get(table["year"])
        shown = f" (năm {table['year']}: {number(latest, indicator['places'], indicator['unit'])})" if latest is not None else ""
        notes.append(f"{NAMES[code]} không vẽ trên biểu đồ vì số lớn hơn hẳn các nước còn lại{shown}, xem ở bảng.")
    forecast = _forecast_start(series, drawn)
    for row in table["rows"]:
        row["value_text"] = number(row["value"], indicator["places"], indicator["unit"]) if row["value"] is not None else ""
        row["next_text"] = number(row["next"], indicator["places"], indicator["unit"]) if row["next"] is not None else ""
    drawings = Markup("".join(svg(series, drawn, indicator, layout, f"as-{indicator['key']}-{layout}") for layout in LAYOUTS))
    return dict(base, empty=False, svg=drawings, legend=[(code, NAMES[code]) for code in drawn],
                first_year=min(min(series[code]["values"]) for code in drawn),
                last_year=max(max(series[code]["values"]) for code in drawn),
                notes=notes, forecast=forecast, table=table, rank_text=rank_sentence(table, indicator),
                data_table=data_table(series, drawn, indicator), checked=(data or {}).get("checked"))


def view(db):
    """Mọi mục của trang, theo thứ tự INDICATORS, cùng danh sách nguồn có ngày."""
    stored = load(db)
    sections = [section(indicator, stored.get(indicator["code"])) for indicator in INDICATORS]
    sources = []
    for kind, home in (("imf", IMF_PAGE), ("wb", WB_HOME)):
        # Mỗi nguồn ghi một lần, kèm ngày của bản mới nhất đã lưu.
        found = [stored[item["code"]] for item in INDICATORS if item["source"] == kind and item["code"] in stored]
        newest = max(found, key=lambda data: data.get("published") or "", default=None)
        sources.append((source_label(next(item for item in INDICATORS if item["source"] == kind), newest)[0], home))
    checked = [item["checked"] for item in stored.values() if isinstance(item.get("checked"), str) and _day(item["checked"])]
    return {"sections": sections, "has_data": any(not item["empty"] for item in sections),
            "sources": sources, "checked": short_day(max(checked)) if checked else None}


def terminal(pen, page):
    """Bản chữ cho curl: mỗi chỉ tiêu một bảng xếp hạng nhỏ."""
    lines = []
    for item in page["sections"]:
        lines.append(pen.bold(ban_chu.plain(item["title"])) + pen.dim(f" ({item['unit']})"))
        lines.append(ban_chu.wrap(item["explain"], ban_chu.WIDTH))
        if item["empty"]:
            lines += ["Chưa có số liệu, máy chủ sẽ lấy trong lần cập nhật tới.", ""]
            continue
        table = item["table"]
        head = ["Hạng", "Nước", str(table["year"])] + ([f"Dự báo {table['year'] + 1}"] if table["has_next"] else [])
        rows = [head]
        for row in table["rows"]:
            rank = str(row["rank"]) if row.get("rank") else ("tham chiếu" if not row["member"] else "")
            cells = [rank, row["name"] + (" *" if row["estimate"] else ""), row["value_text"] or "chưa có"]
            rows.append(cells + ([row["next_text"]] if table["has_next"] else []))
        lines += ban_chu.table(rows, None, numeric_from=2)
        if item["rank_text"]:
            lines.append(ban_chu.wrap(item["rank_text"], ban_chu.WIDTH))
        lines += [pen.dim(f"Nguồn: {item['source']}."), ""]
    if not page["has_data"]:
        lines = ["Chưa lấy được số liệu. Máy chủ sẽ thử lại sau ít giờ.", ""]
    lines.append(pen.dim("* là số ước tính hay dự báo của IMF cho năm đó. Không phải lời khuyên đầu tư."))
    return ban_chu.page(pen, "Việt Nam và ASEAN", lines, ("/vi-mo", "/thi-truong"))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    path = Path(os.environ.get("SITE_DB_PATH", Path(__file__).resolve().parent / "data" / "site.db"))
    connection = sqlite3.connect(path, timeout=5)
    try:
        done = refresh(connection, force=True)
    finally:
        connection.close()
    print("Đã cập nhật: " + (", ".join(done) if done else "không có chỉ tiêu nào"))
    sys.exit(0 if done else 1)
