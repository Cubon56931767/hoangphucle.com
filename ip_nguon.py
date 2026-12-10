"""Tra địa chỉ IP ra nước, thành phố và nhà mạng, cho trang Thống kê trong /admin.

Dùng hai file dữ liệu miễn phí của DB-IP: IP to City Lite và IP to ASN Lite (giấy phép CC BY 4.0,
trang nào hiện kết quả thì phải ghi nguồn và link về DB-IP.com). File nằm ngay trên Mac Mini,
ở data/geoip/, nên IP của khách không gửi đi đâu để tra.
DB-IP ra bản mới mỗi tháng. Vòng lặp trong serve.py tự tải bản của tháng này, mở thử được rồi mới thay bản cũ.
Muốn tải ngay thì chạy trên Mac Mini, trong thư mục trang:
    .venv/bin/python ip_nguon.py
Thiếu thư viện maxminddb hay chưa có file thì tra ra rỗng, trang vẫn chạy bình thường.
Vị trí theo IP chỉ gần đúng: thường là nơi đặt máy của nhà mạng, không phải nhà của khách.
"""
import gzip
import ipaddress
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import spotify

try:
    import maxminddb
except ImportError:  # Chưa cài thì tính năng tự tắt.
    maxminddb = None

KINDS = ("city", "asn")
URL = "https://download.db-ip.com/free/dbip-{kind}-lite-{month}.mmdb.gz"
USER_AGENT = "hoangphucle.com/1.0 (+https://hoangphucle.com)"
TIMEOUT_SECONDS = 60
GZ_MAX = 400 * 1024 * 1024
MMDB_MAX = 1024 * 1024 * 1024
CHECK_SECONDS = 6 * 3600
REOPEN_SECONDS = 60
TEXT_MAX = 80
# Lúc kiểm tra file mới tải về: IP công khai của Google, file đúng thì phải tra ra được.
PROBE_IP = "8.8.8.8"

log = logging.getLogger("site.ip_nguon")
_lock = threading.Lock()
_readers = {}
_checked_at = 0.0
_generation = 0


def default_dir(base_dir):
    return Path(os.environ.get("GEOIP_DIR") or Path(base_dir) / "data" / "geoip")


_dir = default_dir(Path(__file__).resolve().parent)


def use_dir(path):
    """Đổi nơi để file (trang gọi một lần lúc khởi động, kiểm thử dùng thư mục tạm)."""
    global _dir, _checked_at
    with _lock:
        _close_all()
        _dir = Path(path)
        _checked_at = 0.0


def file_path(kind):
    return _dir / f"dbip-{kind}-lite.mmdb"


def month_path(kind):
    """File nhỏ ghi tháng của bản đang dùng, ví dụ 2026-11, để biết khi nào cần tải bản mới."""
    return _dir / f"dbip-{kind}-lite.thang"


def _close_all():
    global _generation
    for _, reader in _readers.values():
        reader.close()
    _readers.clear()
    _generation += 1


def _reader(kind):
    """Mở file một lần rồi dùng lại. Mỗi phút xem file có bị thay bằng bản mới không."""
    global _checked_at
    if maxminddb is None:
        return None
    with _lock:
        now = time.monotonic()
        if now - _checked_at > REOPEN_SECONDS:
            _checked_at = now
            for name in KINDS:
                try:
                    mtime = file_path(name).stat().st_mtime
                except OSError:
                    mtime = None
                opened = _readers.get(name)
                if opened and opened[0] != mtime:
                    _close_all()
                    break
        if kind not in _readers:
            try:
                path = file_path(kind)
                _readers[kind] = (path.stat().st_mtime, maxminddb.open_database(str(path)))
            except (OSError, ValueError, maxminddb.InvalidDatabaseError):
                return None
        return _readers[kind][1]


def _text(value):
    return " ".join(value.split())[:TEXT_MAX] if isinstance(value, str) else ""


def _name(part):
    """Tên tiếng Anh trong một phần của bản ghi DB-IP (nước, vùng hay thành phố)."""
    names = part.get("names") if isinstance(part, dict) else None
    return _text(names.get("en", "")) if isinstance(names, dict) else ""


def _place(location):
    """Vĩ độ, kinh độ của thành phố trong bản ghi DB-IP (bản đồ /khach-ghe-tham), làm tròn 2 chữ số.
    Bản Lite chỉ có toạ độ cấp thành phố; thiếu hay lạ thì bỏ."""
    if not isinstance(location, dict):
        return {}
    lat, lon = location.get("latitude"), location.get("longitude")
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (lat, lon)):
        return {}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return {}
    return {"lat": round(float(lat), 2), "lon": round(float(lon), 2)}


def flag(code):
    """Cờ nước dạng emoji từ mã hai chữ cái, ví dụ VN thành 🇻🇳."""
    if not (isinstance(code, str) and len(code) == 2 and code.isascii() and code.isalpha()):
        return ""
    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in code.upper())


@lru_cache(maxsize=8192)
def _lookup(ip, generation):
    result = {}
    city = _reader("city")
    if city is not None:
        try:
            record = city.get(ip) or {}
        except ValueError:
            record = {}
        country = record.get("country") if isinstance(record.get("country"), dict) else {}
        code = _text(country.get("iso_code", ""))[:2].upper()
        regions = record.get("subdivisions") if isinstance(record.get("subdivisions"), list) else []
        result.update(
            country_code=code,
            country=_name(country),
            region=_name(regions[0]) if regions else "",
            city=_name(record.get("city")),
            flag=flag(code),
            **_place(record.get("location")),
        )
    asn = _reader("asn")
    if asn is not None:
        try:
            record = asn.get(ip) or {}
        except ValueError:
            record = {}
        number = record.get("autonomous_system_number")
        result.update(
            asn=number if isinstance(number, int) else None,
            network=_text(record.get("autonomous_system_organization", "")),
        )
    return result


def lookup(ip):
    """Nước, vùng, thành phố, mã mạng (ASN) và tên nhà mạng của một IP. Không tra được thì trả dict rỗng."""
    try:
        address = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return {}
    if not address.is_global:
        return {"private": True}
    _reader("city")  # Xem file có bị thay chưa trước khi dùng kết quả đã nhớ.
    return dict(_lookup(str(address), _generation))


def status():
    """Tháng của từng file đang dùng, để trang Thống kê báo khi nào chưa có file."""
    result = {}
    for kind in KINDS:
        try:
            result[kind] = month_path(kind).read_text(encoding="utf-8").strip() if file_path(kind).exists() else ""
        except OSError:
            result[kind] = ""
    result["ready"] = maxminddb is not None and all(result[kind] for kind in KINDS)
    result["library"] = maxminddb is not None
    return result


def _download(url, target):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    size = 0
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS, context=spotify.tls_context()) as resp, open(target, "wb") as out:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > GZ_MAX:
                raise ValueError("File tải về quá lớn")
            out.write(chunk)


def _unpack(source, target):
    size = 0
    with gzip.open(source, "rb") as packed, open(target, "wb") as out:
        while True:
            chunk = packed.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MMDB_MAX:
                raise ValueError("File giải nén quá lớn")
            out.write(chunk)


def _check(path):
    """File mới phải mở được và tra ra được một IP công khai quen thuộc."""
    reader = maxminddb.open_database(str(path))
    try:
        if not reader.get(PROBE_IP):
            raise ValueError("File không tra được IP mẫu")
    finally:
        reader.close()


def fetch(kind, month):
    """Tải một file của một tháng, kiểm tra xong mới thay file đang dùng. Trả True nếu đã thay."""
    _dir.mkdir(parents=True, exist_ok=True)
    packed = _dir / f".dbip-{kind}-lite.mmdb.gz.tai"
    unpacked = _dir / f".dbip-{kind}-lite.mmdb.tai"
    try:
        _download(URL.format(kind=kind, month=month), packed)
        _unpack(packed, unpacked)
        _check(unpacked)
        os.replace(unpacked, file_path(kind))
        month_path(kind).write_text(month + "\n", encoding="utf-8")
    finally:
        for leftover in (packed, unpacked):
            # Chỉ dọn file tạm do chính hàm này vừa tạo.
            leftover.unlink(missing_ok=True)
    with _lock:
        _close_all()
    return True


def refresh(today=None):
    """Tải bản của tháng này nếu chưa có. Đầu tháng DB-IP có thể chưa ra bản mới: khi đó giữ bản cũ,
    còn nếu chưa có file nào thì lấy bản tháng trước. Trả danh sách việc đã làm, để in ra khi chạy tay."""
    if maxminddb is None:
        return ["Chưa cài thư viện maxminddb, bỏ qua."]
    today = today or date.today()
    this_month = today.strftime("%Y-%m")
    last_month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    done = []
    for kind in KINDS:
        try:
            current = month_path(kind).read_text(encoding="utf-8").strip() if file_path(kind).exists() else ""
        except OSError:
            current = ""
        if current == this_month:
            continue
        months = [this_month] if current else [this_month, last_month]
        for month in months:
            try:
                fetch(kind, month)
                done.append(f"Đã tải {kind} {month}.")
                break
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    done.append(f"Không tải được {kind} {month}: mã {error.code}.")
                    break
                done.append(f"DB-IP chưa có {kind} {month}.")
            except (OSError, ValueError, EOFError) as error:
                done.append(f"Không tải được {kind} {month}: {type(error).__name__}.")
                break
            except Exception as error:  # File hỏng kiểu lạ: giữ bản cũ, lần sau thử lại.
                done.append(f"File {kind} {month} không dùng được: {type(error).__name__}.")
                break
    return done


def loop():
    """Chạy suốt trong serve.py: 6 tiếng xem một lần, đã có bản của tháng này thì không tải gì."""
    while True:
        try:
            for line in refresh():
                log.info(line)
        except Exception as error:
            log.warning("Không cập nhật được file tra IP: %s", type(error).__name__)
        time.sleep(CHECK_SECONDS)


if __name__ == "__main__":
    for line in refresh() or ["File tra IP đã là bản của tháng này."]:
        print(line)
    sys.exit(0 if status()["ready"] else 1)
