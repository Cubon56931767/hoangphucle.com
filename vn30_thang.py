"""Giá cuối tháng của các mã VN30 cho trang khách nhiều file (Retirement lab ở /trang-khach/<mã>/).

Trang đọc vn30.json nằm cạnh nó, lỗi thì dùng bản chụp vn30.js đi kèm. Module này làm lại vn30.json mỗi ngày cho mọi
thư mục trang trong data/trang-khach/ có file vn30.js (dấu hiệu trang cần số này), sau giờ đóng cửa.

Nguồn: dchart của VNDirect (co_phieu.HISTORY_URL), giá điều chỉnh theo cổ tức và chia tách, đơn vị nghìn đồng.
Định dạng giữ đúng như lam_vn30.py lúc làm trang:
    {"asOf": "YYYY-MM-DD", "months": ["2015-01", ...], "px": {"FPT": [6.304, ..., null], ...}}
Giá của một tháng là giá đóng cửa phiên cuối cùng trong tháng (tháng đang chạy: phiên gần nhất).
Lấy thiếu mã nào hay số lạ thì giữ file cũ, không ghi đè bằng bản hỏng.
"""
import json
import logging
import os
import tempfile
import time
from datetime import date, datetime, timezone

import co_phieu
from gio import TIMEZONE

log = logging.getLogger("site.vn30_thang")

CODES = ("ACB BCM BID BVH CTG FPT GAS GVR HDB HPG LPB MBB MSN MWG PLX POW SAB SHB SSB SSI STB TCB TPB VCB VHM VIB VIC "
         "VJC VNM VPB VRE NVL PDR E1VFVN30").split()
FIRST_MONTH = "2015-01"
START = int(datetime(2014, 12, 1, tzinfo=timezone.utc).timestamp())
TEN_FILE = "vn30.json"
DAU_HIEU = "vn30.js"
# Làm sau 16 giờ (giờ Việt Nam), khi giá phiên đã chốt. Mỗi giờ xem một lần; lỗi thì giờ sau thử lại.
GIO_LAM = 16
NHIP = 3600
NGHI_GIUA_MA = 0.3


def month_closes(data):
    """{"YYYY-MM": giá đóng cửa phiên cuối tháng} từ câu trả lời dchart. Dữ liệu lạ trả None."""
    if not isinstance(data, dict) or data.get("s") != "ok":
        return None
    stamps, closes = data.get("t"), data.get("c")
    if not isinstance(stamps, list) or not isinstance(closes, list) or len(stamps) != len(closes) or not stamps:
        return None
    out = {}
    for stamp, close in sorted(zip(stamps, closes), key=lambda p: p[0] if isinstance(p[0], (int, float)) else 0):
        if isinstance(stamp, bool) or isinstance(close, bool):
            return None
        if not isinstance(stamp, (int, float)) or not isinstance(close, (int, float)) or close <= 0:
            return None
        month = datetime.fromtimestamp(stamp, TIMEZONE).strftime("%Y-%m")
        out[month] = float(close)  # Sắp theo thời gian nên phiên sau cùng của tháng ghi đè lên.
    return out


def build(raw, today):
    """Giống build() trong lam_vn30.py: một dãy tháng chung, mã nào thiếu tháng thì null."""
    months = sorted({m for c in CODES for m in raw.get(c, {}) if m >= FIRST_MONTH})
    px = {c: [round(raw[c][m], 3) if m in raw[c] else None for m in months] for c in CODES if raw.get(c)}
    return {"asOf": today.isoformat(), "months": months, "px": px}


def fetch_all(get_json=None, now=None, pause=NGHI_GIUA_MA):
    """Lấy giá của mọi mã. Mã nào lỗi thì vắng trong kết quả."""
    get_json = get_json or co_phieu._get_json
    end = int(now if now is not None else time.time())
    raw = {}
    for code in CODES:
        try:
            closes = month_closes(get_json(co_phieu.HISTORY_URL.format(code=code, start=START, end=end)))
        except Exception as error:  # Mạng, JSON hỏng: bỏ mã này, bản cũ vẫn giữ.
            log.warning("Không lấy được giá %s: %s", code, type(error).__name__)
            closes = None
        if closes:
            raw[code] = closes
        if pause:
            time.sleep(pause)
    return raw


def usable(data, old=None):
    """Bản mới chỉ được ghi khi đủ quỹ VN30, đủ các mã bản cũ có, và không ngắn hơn bản cũ."""
    if not data.get("months") or "E1VFVN30" not in data["px"]:
        return False
    if any(len(v) != len(data["months"]) for v in data["px"].values()):
        return False
    if old:
        if set(old.get("px", {})) - set(data["px"]):
            return False
        if len(data["months"]) < len(old.get("months", [])):
            return False
    return True


def page_dirs(root):
    """Các thư mục trang (kể cả trang đã ẩn) có vn30.js."""
    out = []
    for base in (root, root / "da-an"):
        if base.is_dir():
            out += [d for d in sorted(base.iterdir())
                    if d.is_dir() and not d.is_symlink() and (d / DAU_HIEU).is_file()]
    return out


def _read(path):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def write_atomic(path, data):
    text = json.dumps(data, separators=(",", ":"))
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".vn30-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def due(dirs, today):
    return [d for d in dirs if (_read(d / TEN_FILE) or {}).get("asOf") != today.isoformat()]


def refresh(root, now=None, fetch=fetch_all):
    """Làm lại vn30.json cho các trang chưa có số hôm nay. Trả về số file đã ghi."""
    now = now or datetime.now(TIMEZONE)
    today = now.date() if isinstance(now, datetime) else date.today()
    if now.hour < GIO_LAM:
        return 0
    dirs = due(page_dirs(root), today)
    if not dirs:
        return 0
    data = build(fetch(), today)
    written = 0
    for d in dirs:
        if usable(data, _read(d / TEN_FILE)):
            write_atomic(d / TEN_FILE, data)
            written += 1
        else:
            log.warning("Bản vn30.json mới thiếu số, giữ bản cũ ở %s", d.name)
    return written


def loop(root):
    """Chạy suốt trong serve.py: mỗi giờ xem, sau 16 giờ mà trang chưa có số hôm nay thì lấy lại."""
    while True:
        try:
            n = refresh(root)
            if n:
                log.info("Đã cập nhật vn30.json cho %d trang", n)
        except Exception as error:
            log.warning("Không cập nhật được vn30.json: %s", type(error).__name__)
        time.sleep(NHIP)
