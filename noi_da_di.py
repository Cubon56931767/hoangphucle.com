"""Những nơi mình đã đến (/noi-da-di): bảng noi_da_di, trang công khai, và lệnh nhập từ Google Maps Timeline.

Trang chỉ đọc bảng noi_da_di trên Mac Mini. Thêm nơi bằng tay ở /admin/noi-da-di (tìm trong bảng thành phố có sẵn,
không phải gõ toạ độ), hoặc chạy lệnh này trên laptop với file Timeline xuất từ app Google Maps trên điện thoại:

    .venv/bin/python noi_da_di.py doc <file.json>        đọc file, gộp theo thành phố, ghi tmp/noi-da-di/xem-lai.csv
    (mở xem-lai.csv, ghi y vào cột dang ở những nơi muốn đăng, lưu lại)
    .venv/bin/python noi_da_di.py day-len tmp/noi-da-di/xem-lai.csv --thu    xem trước sẽ gửi gì
    .venv/bin/python noi_da_di.py day-len tmp/noi-da-di/xem-lai.csv          gửi lên Mac Mini

Tuỳ chọn của `doc`: --ca-nha (giữ cả vùng 30 km quanh nơi ở nhiều nhất, mặc định bỏ, vì đó là nhà),
--phut N (một ngày ở một thành phố phải đủ N phút mới tính, mặc định 60).

Đọc được ba kiểu file: bản xuất trên điện thoại (Android: "semanticSegments", iPhone: mảng có "visit" với
"geo:vĩ,kinh"), Semantic Location History cũ của Takeout ("timelineObjects", "placeVisit"), và Records.json
("locations"). Cũng nhận một thư mục hay file .zip chứa các file đó.

Riêng tư:
- Toạ độ được đổi ra thành phố ngay trên máy (ban_do.nearest), không gửi đi đâu. Toạ độ thô và giờ giấc không
  được ghi ở đâu cả, kể cả file xem lại (file này chỉ có tên thành phố, toạ độ trung tâm thành phố, năm và số ngày).
- Lên Mac Mini chỉ có những dòng ghi y: thành phố, vùng, nước, toạ độ trung tâm thành phố, năm. Không có số ngày.
- Trang công khai chỉ ghi năm, không ghi tháng hay ngày; không hiện gì trong 30 ngày gần nhất; không đánh dấu nơi ở.
"""
import argparse
import csv
import inspect
import io
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import ban_chu
import ban_do
from terminal_card import SITE_URL, plain, wrap

BASE_DIR = Path(__file__).resolve().parent
REVIEW_DIR = BASE_DIR / "tmp" / "noi-da-di"
REVIEW_FILE = REVIEW_DIR / "xem-lai.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS noi_da_di (
    id INTEGER PRIMARY KEY,
    city TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    years TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    visible INTEGER NOT NULL DEFAULT 1,
    source TEXT NOT NULL DEFAULT 'tay' CHECK (source IN ('tay', 'google')),
    pending_years TEXT NOT NULL DEFAULT '',
    show_from TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (country, region, city)
);
"""
TABLE = "noi_da_di"
DELAY_DAYS = 30
YEAR_MIN = 1950
YEARS_MAX = 80
CITY_MAX = 80
NOTE_MAX = 200
MIN_MINUTES = 60
NOISE_MINUTES = 10
HOME_KM = 30.0
MATCH_KM = 60.0
FILE_MAX = 2 * 1024 * 1024 * 1024
YES = {"y", "yes", "c", "co", "có", "x", "1", "dang", "đăng", "ok"}
CSV_FIELDS = ("dang", "thanh_pho", "tinh_vung", "nuoc", "ma_nuoc", "nam", "so_ngay", "vi_do", "kinh_do", "ma")
# Ghi chú công khai chỉ được có năm: chặn kiểu 12/5, 3-4, "tháng 5", "ngày 20".
DATE_LIKE = re.compile(r"\b\d{1,2}\s*[/.-]\s*\d{1,2}\b|\b(?:thang|ngay)\s*\d", re.IGNORECASE)


# --- Năm (dùng cả trên Mac Mini qua SSH, nên chỉ dùng thư viện chuẩn) ---


def nam_list(value):
    """"2019, 2023" hay [2023, 2019] thành [2019, 2023], bỏ trùng, bỏ số lạ."""
    if isinstance(value, (list, tuple, set)):
        items = value
    else:
        items = re.findall(r"\d+", str(value or ""))
    years = set()
    for item in items:
        try:
            year = int(item)
        except (TypeError, ValueError):
            continue
        if 1000 <= year <= 9999:
            years.add(year)
    return sorted(years)


def nam_text(years):
    return ", ".join(str(year) for year in nam_list(years))


def cho_hien(old_years, new_years, old_pending, old_show_from, today, delay):
    """Những năm phải chờ chưa hiện, và ngày được hiện. Năm mới thêm mà còn gần (năm của 30 ngày trước trở về sau)
    thì chờ 30 ngày, để trang không lộ là mình vừa ở đó. delay=False khi chắc chuyến đi đã qua hơn 30 ngày."""
    new_set = set(nam_list(new_years))
    waiting = set(nam_list(old_pending)) & new_set if old_show_from and old_show_from > today.isoformat() else set()
    show_from = old_show_from if waiting else ""
    if delay:
        recent = (today - timedelta(days=DELAY_DAYS)).year
        fresh = {year for year in new_set - set(nam_list(old_years)) if year >= recent}
        if fresh:
            waiting |= fresh
            show_from = (today + timedelta(days=DELAY_DAYS + 1)).isoformat()
    return nam_text(waiting), show_from


def ghi_noi(db, item, today, source, delay, note=None):
    """Thêm một nơi, hoặc gộp năm vào nơi đã có (cùng thành phố, vùng, nước). Trả ("them" hay "gop", id)."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row = db.execute(
        "SELECT id, years, pending_years, show_from FROM noi_da_di WHERE country = ? AND region = ? AND city = ?",
        (item["country"], item["region"], item["city"]),
    ).fetchone()
    if row:
        merged = nam_list(nam_list(row[1]) + nam_list(item["years"]))
        pending, show_from = cho_hien(row[1], merged, row[2], row[3], today, delay)
        db.execute(
            "UPDATE noi_da_di SET years = ?, pending_years = ?, show_from = ?, updated_at = ?"
            + (", note = ?" if note else "") + " WHERE id = ?",
            (nam_text(merged), pending, show_from, stamp) + ((note,) if note else ()) + (row[0],),
        )
        return "gop", row[0]
    years = nam_list(item["years"])
    pending, show_from = cho_hien([], years, "", "", today, delay)
    cursor = db.execute(
        "INSERT INTO noi_da_di (city, region, country, lat, lon, years, note, visible, source, pending_years, "
        "show_from, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
        (item["city"], item["region"], item["country"], round(float(item["lat"]), 2), round(float(item["lon"]), 2),
         nam_text(years), note or "", source, pending, show_from, stamp, stamp),
    )
    return "them", cursor.lastrowid


# --- Kiểm tra chữ nhập ở trang quản trị ---


def check_years(text, today):
    """(danh sách năm, lỗi). Năm phải từ 1950 tới năm nay."""
    found = re.findall(r"\d+", text or "")
    if not found:
        return [], "Ghi ít nhất một năm, ví dụ 2019 hay 2019, 2023."
    if re.sub(r"[\d\s,;.\-–và]+", "", text or "", flags=re.IGNORECASE).strip():
        return [], "Chỉ ghi năm (bốn chữ số), cách nhau bằng dấu phẩy."
    years = []
    for item in found:
        if len(item) != 4 or not YEAR_MIN <= int(item) <= today.year:
            return [], f"Năm phải từ {YEAR_MIN} tới {today.year}."
        years.append(int(item))
    years = nam_list(years)
    if len(years) > YEARS_MAX:
        return [], "Nhiều năm quá."
    return years, ""


def check_note(text):
    """(ghi chú đã gọn, lỗi). Trang chỉ ghi năm, nên ghi chú không được có ngày tháng."""
    note = " ".join(str(text or "").split())
    if len(note) > NOTE_MAX:
        return "", f"Ghi chú dài tối đa {NOTE_MAX} ký tự."
    if DATE_LIKE.search(ban_do.fold(note)) or DATE_LIKE.search(note):
        return "", "Ghi chú chỉ nên có năm, đừng ghi ngày hay tháng."
    return note, ""


def city_item(city, years):
    return {"city": city.name, "region": city.region, "country": city.country, "lat": city.lat, "lon": city.lon,
            "years": nam_list(years)}


# --- Trang công khai ---


def public_years(row, today):
    """Năm được hiện của một dòng: bỏ những năm còn đang chờ đủ 30 ngày."""
    years = nam_list(row["years"])
    if row["show_from"] and row["show_from"] > today.isoformat():
        waiting = set(nam_list(row["pending_years"]))
        years = [year for year in years if year not in waiting]
    return years


def public_rows(db, today):
    """Các nơi đang hiện công khai, mỗi nơi chỉ có tên, vùng, nước, toạ độ trung tâm thành phố, năm, ghi chú."""
    out = []
    for row in db.execute(f"SELECT * FROM {TABLE} WHERE visible = 1 ORDER BY id"):
        years = public_years(row, today)
        if years:
            out.append({"id": row["id"], "city": row["city"], "region": row["region"], "country": row["country"],
                        "lat": row["lat"], "lon": row["lon"], "years": years, "note": row["note"]})
    return out


def has_public(db, today):
    try:
        return bool(public_rows(db, today))
    except sqlite3.Error:
        return False


def page_view(rows, airport=None):
    """Nhóm theo nước (Việt Nam trước), trong nước xếp theo tên. airport(row) trả link /ve-re hay None."""
    groups = {}
    for row in rows:
        group = groups.setdefault(row["country"], {"code": row["country"], "name": ban_do.country_name(row["country"]),
                                                   "places": []})
        label = ban_do.place_label(row["city"], row["region"]) if row["country"] == "VN" else row["city"]
        group["places"].append({
            "city": row["city"], "region": row["region"], "label": label, "years": row["years"],
            "years_text": nam_text(row["years"]), "note": row["note"],
            "ve_re": airport(row) if airport else None, "lat": row["lat"], "lon": row["lon"],
        })
    ordered = sorted(groups.values(), key=lambda group: (group["code"] != "VN", ban_do.fold(group["name"])))
    for group in ordered:
        group["places"].sort(key=lambda place: ban_do.fold(place["label"]))
        group["region_hint"] = group["code"] != "VN"
    provinces = {ban_do.squash(row["region"] or row["city"]) for row in rows if row["country"] == "VN"}
    dots = []
    for group in ordered:
        for place in group["places"]:
            count = len(place["years"])
            dots.append({"lat": place["lat"], "lon": place["lon"], "level": 1 if count == 1 else 2 if count < 4 else 3,
                         "kind": "bd-cham-da-den", "label": f"{place['label']} ({group['name']}): {place['years_text']}"})
    years = sorted({year for row in rows for year in row["years"]})
    return {"groups": ordered, "province_count": len(provinces), "country_count": len(ordered),
            "place_count": len(rows), "has_vn": "VN" in groups, "dots": dots,
            "highlight": sorted(groups), "first_year": years[0] if years else None,
            "last_year": years[-1] if years else None, "summary": summary(len(provinces), len(ordered), "VN" in groups)}


def summary(provinces, countries, has_vn):
    """"Mình đã đến 12 tỉnh thành và 5 nước (tính cả Việt Nam).\""""
    if not countries:
        return "Mình chưa ghi nơi nào."
    parts = []
    if has_vn:
        parts.append(f"{provinces} tỉnh thành")
    parts.append(f"{countries} nước" + (" (tính cả Việt Nam)" if has_vn and countries > 1 else ""))
    if has_vn and countries == 1:
        return f"Mình đã đến {provinces} tỉnh thành ở Việt Nam."
    return "Mình đã đến " + " và ".join(parts) + "."


# Hiện ở đầu trang /noi-da-di (và bản chữ cho curl), theo ý chủ trang ngày 17/11/2026.
CHU_QUYEN = "Quần đảo Hoàng Sa và quần đảo Trường Sa là của Việt Nam."


def text(pen, view):
    """curl hoangphucle.com/noi-da-di"""
    lines = [pen.bold(CHU_QUYEN), ""]
    lines += [view["summary"], ""] if view["groups"] else ["Mình chưa ghi nơi nào lên trang. Bạn quay lại sau nhé.", ""]
    for group in view["groups"]:
        rows = [[plain(group["name"]), "Năm"]]
        rows += [[f"  {plain(place['label'])}", place["years_text"]] for place in group["places"]]
        lines += ban_chu.table(rows, pen, numeric_from=1) + [""]
    notes = ("Trang chỉ ghi năm, không ghi ngày tháng, và những chuyến trong 30 ngày gần nhất chưa hiện. "
             "Toạ độ là trung tâm thành phố. Dữ liệu thành phố: GeoNames (CC BY 4.0).")
    lines += [pen.dim(wrap(notes, ban_chu.WIDTH)), "", f"Xem bản đồ: {SITE_URL}/noi-da-di"]
    return ban_chu.page(pen, "Nơi mình đã đến", lines, hints=("/khach-ghe-tham",))


# --- Đọc file Google Maps Timeline (chạy trên laptop) ---

LATLNG = re.compile(r"(-?\d+(?:\.\d+)?)\s*°?\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*°?")


def parse_latlng(value):
    """"10.7769°, 106.7009°", "geo:10.7769,106.7009", {"latLng": "..."}, {"latitudeE7": ...}, {"latitude": ...}
    thành (vĩ độ, kinh độ). Không đọc được thì None."""
    if isinstance(value, dict):
        for key in ("latLng", "LatLng", "point", "placeLocation", "location"):
            if key in value:
                found = parse_latlng(value[key])
                if found:
                    return found
        for lat_key, lon_key, scale in (("latitudeE7", "longitudeE7", 1e7), ("latE7", "lngE7", 1e7),
                                        ("centerLatE7", "centerLngE7", 1e7), ("latitude", "longitude", 1),
                                        ("lat", "lng", 1), ("lat", "lon", 1)):
            if lat_key in value and lon_key in value:
                try:
                    lat, lon = float(value[lat_key]) / scale, float(value[lon_key]) / scale
                except (TypeError, ValueError):
                    return None
                return _valid(lat, lon)
        return None
    if not isinstance(value, str):
        return None
    text_value = value.strip()
    if text_value.lower().startswith("geo:"):
        text_value = text_value[4:]
    match = LATLNG.search(text_value)
    if not match:
        return None
    return _valid(float(match.group(1)), float(match.group(2)))


def _valid(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def parse_time(value):
    """Giờ ISO 8601 (có Z hay +07:00) hay số mili giây thành datetime có múi giờ. Không đọc được thì None."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    elif isinstance(value, str) and value.strip().isdigit():
        number = float(value.strip())
    elif isinstance(value, str) and value.strip():
        text_value = value.strip().replace("Z", "+00:00")
        text_value = re.sub(r"(\.\d{6})\d+", r"\1", text_value)
        try:
            found = datetime.fromisoformat(text_value)
        except ValueError:
            return None
        return found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    else:
        return None
    if number > 1e11:  # mili giây
        number /= 1000
    try:
        return datetime.fromtimestamp(number, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _stay(lat_lon, start, end):
    if not lat_lon or not start or not end or end < start:
        return None
    return {"lat": lat_lon[0], "lon": lat_lon[1], "start": start, "end": end}


def stays_from_segments(segments):
    """Bản xuất trên điện thoại: mỗi đoạn có "visit" là một lần ở một chỗ."""
    for segment in segments if isinstance(segments, list) else ():
        if not isinstance(segment, dict) or not isinstance(segment.get("visit"), dict):
            continue
        candidate = segment["visit"].get("topCandidate") or {}
        place = candidate.get("placeLocation") if isinstance(candidate, dict) else None
        found = _stay(parse_latlng(place), parse_time(segment.get("startTime")), parse_time(segment.get("endTime")))
        if found:
            yield found


def stays_from_timeline_objects(objects):
    """Semantic Location History của Takeout: "placeVisit" có location và duration."""
    for item in objects if isinstance(objects, list) else ():
        visit = item.get("placeVisit") if isinstance(item, dict) else None
        if not isinstance(visit, dict):
            continue
        duration = visit.get("duration") or {}
        start = parse_time(duration.get("startTimestamp") or duration.get("startTimestampMs"))
        end = parse_time(duration.get("endTimestamp") or duration.get("endTimestampMs"))
        lat_lon = parse_latlng(visit.get("location") or {}) or parse_latlng(
            {"centerLatE7": visit.get("centerLatE7"), "centerLngE7": visit.get("centerLngE7")})
        found = _stay(lat_lon, start, end)
        if found:
            yield found


def stays_from_records(locations, min_minutes):
    """Records.json chỉ có các điểm rời: gộp theo (thành phố, ngày), ở đủ min_minutes thì thành một lần ở."""
    spans, cells = {}, {}
    for point in locations if isinstance(locations, list) else ():
        if not isinstance(point, dict):
            continue
        lat_lon = parse_latlng(point)
        when = parse_time(point.get("timestamp") or point.get("timestampMs"))
        if not lat_lon or not when:
            continue
        cell = (round(lat_lon[0] * 20), round(lat_lon[1] * 20))  # Ô khoảng 5 km, tra thành phố một lần mỗi ô.
        if cell not in cells:
            cells[cell] = ban_do.nearest(lat_lon[0], lat_lon[1], max_km=MATCH_KM)[0]
        city = cells[cell]
        key = (city.gid if city else cell, local_day(when, lat_lon[1]))
        first, last, at = spans.get(key, (when, when, lat_lon))
        spans[key] = (min(first, when), max(last, when), (city.lat, city.lon) if city else at)
    for (_, _), (first, last, at) in spans.items():
        if (last - first).total_seconds() >= min_minutes * 60:
            yield {"lat": at[0], "lon": at[1], "start": first, "end": last}


def home_hints(data):
    """Nơi Google tự gắn nhãn HOME (bản xuất trên điện thoại), nếu có."""
    profile = data.get("userLocationProfile") if isinstance(data, dict) else None
    places = profile.get("frequentPlaces") if isinstance(profile, dict) else None
    hints = []
    for place in places if isinstance(places, list) else ():
        if isinstance(place, dict) and str(place.get("label", "")).upper() == "HOME":
            found = parse_latlng(place.get("placeLocation"))
            if found:
                hints.append(found)
    return hints


def stays_from_data(data, min_minutes=MIN_MINUTES):
    """(các lần ở, kiểu file, các điểm Google ghi là nhà)."""
    if isinstance(data, list):
        return list(stays_from_segments(data)), "dien-thoai", []
    if not isinstance(data, dict):
        return [], "", []
    if "semanticSegments" in data:
        return list(stays_from_segments(data["semanticSegments"])), "dien-thoai", home_hints(data)
    if "timelineObjects" in data:
        return list(stays_from_timeline_objects(data["timelineObjects"])), "takeout", []
    if "locations" in data:
        return list(stays_from_records(data["locations"], min_minutes)), "records", []
    return [], "", []


def read_inputs(path):
    """Đọc một file JSON, một thư mục, hay một file .zip (Takeout): trả danh sách nội dung JSON đã đọc."""
    path = Path(path)
    found = []
    if path.is_dir():
        for child in sorted(path.rglob("*.json")):
            if child.stat().st_size <= FILE_MAX:
                found.append(_load(child.read_bytes()))
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.filename.lower().endswith(".json") and info.file_size <= FILE_MAX:
                    found.append(_load(archive.read(info)))
    else:
        found.append(_load(path.read_bytes()))
    return [item for item in found if item is not None]


def _load(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None


def local_day(when, lon):
    """Ngày theo giờ địa phương: giữ múi giờ ghi trong file, giờ UTC thì đoán theo kinh độ."""
    if when.utcoffset() and when.utcoffset().total_seconds():
        return when.date()
    return when.astimezone(timezone(timedelta(hours=max(-12, min(14, round(lon / 15)))))).date()


def stay_days(stay):
    first, last = local_day(stay["start"], stay["lon"]), local_day(stay["end"], stay["lon"])
    days = []
    day = first
    while day <= last and len(days) < 366:
        days.append(day)
        day += timedelta(days=1)
    return days


def find_home(stays, hints=()):
    """Nơi ở nhiều nhất: ô khoảng 1 km có tổng thời gian dài nhất. Cùng với nơi Google ghi là nhà (nếu có)."""
    totals = {}
    for stay in stays:
        cell = (round(stay["lat"], 2), round(stay["lon"], 2))
        totals[cell] = totals.get(cell, 0.0) + (stay["end"] - stay["start"]).total_seconds()
    homes = list(hints)
    if totals:
        homes.append(max(totals.items(), key=lambda item: item[1])[0])
    return homes


def summarize(stays, now, min_minutes=MIN_MINUTES, keep_home=False, hints=()):
    """Gộp các lần ở thành thành phố: năm và số ngày. Bỏ chặng ngắn, bỏ 30 ngày gần nhất, bỏ vùng quanh nhà."""
    cutoff = now - timedelta(days=DELAY_DAYS)
    homes = [] if keep_home else find_home(stays, hints)
    stats = {"stays": len(stays), "recent": 0, "home": 0, "short": 0, "far": 0}
    per_day = {}
    for stay in stays:
        if stay["end"] > cutoff or stay["start"] > now:
            stats["recent"] += 1
            continue
        if (stay["end"] - stay["start"]).total_seconds() < NOISE_MINUTES * 60:
            stats["short"] += 1
            continue
        if any(ban_do.distance_km(stay["lat"], stay["lon"], lat, lon) <= HOME_KM for lat, lon in homes):
            stats["home"] += 1
            continue
        city, _ = ban_do.nearest(stay["lat"], stay["lon"], max_km=MATCH_KM)
        if city is None:
            stats["far"] += 1
            continue
        minutes = (stay["end"] - stay["start"]).total_seconds() / 60
        days = stay_days(stay)
        for day in days:
            key = (city.gid, day)
            per_day[key] = per_day.get(key, 0.0) + minutes / len(days)
    places = {}
    for (gid, day), minutes in per_day.items():
        if minutes < min_minutes:
            continue
        city = ban_do.city_by_id(gid)
        place = places.setdefault(gid, {"city": city, "years": set(), "days": set()})
        place["years"].add(day.year)
        place["days"].add(day)
    out = []
    for gid, place in places.items():
        city = place["city"]
        out.append({"gid": gid, "city": city.name, "region": city.region, "country": city.country,
                    "country_name": ban_do.country_name(city.country), "lat": city.lat, "lon": city.lon,
                    "years": sorted(place["years"]), "days": len(place["days"])})
    out.sort(key=lambda item: (item["country"] != "VN", ban_do.fold(item["country_name"]), -item["days"],
                               ban_do.fold(item["city"])))
    stats["short"] += sum(1 for minutes in per_day.values() if minutes < min_minutes)
    return out, stats


def write_review(places, path):
    """File xem lại (CSV, mở được bằng Numbers hay Excel). Chỉ có thành phố, toạ độ trung tâm, năm, số ngày."""
    path = Path(path)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_FIELDS)
    for place in places:
        writer.writerow(["n", place["city"], place["region"], place["country_name"], place["country"],
                         " ".join(str(year) for year in place["years"]), place["days"], f"{place['lat']:.2f}",
                         f"{place['lon']:.2f}", place["gid"]])
    old_mask = os.umask(0o077)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(buffer.getvalue(), encoding="utf-8-sig")
        os.chmod(path, 0o600)
    finally:
        os.umask(old_mask)
    return path


def read_review(path, today):
    """Các dòng ghi y ở cột dang, đã kiểm: (danh sách nơi sẽ gửi, danh sách lỗi theo dòng)."""
    raw = Path(path).read_text(encoding="utf-8-sig")
    sample = raw[:2000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(raw), dialect=dialect)
    chosen, problems = [], []
    for number, row in enumerate(reader, start=2):
        row = {(key or "").strip().lower(): (value or "").strip() for key, value in row.items() if key}
        if ban_do.fold(row.get("dang", "")).replace(" ", "") not in {ban_do.fold(word).replace(" ", "") for word in YES}:
            continue
        city = " ".join(row.get("thanh_pho", "").split())[:CITY_MAX]
        region = " ".join(row.get("tinh_vung", "").split())[:CITY_MAX]
        country = row.get("ma_nuoc", "").upper()
        years = [year for year in nam_list(row.get("nam", "")) if YEAR_MIN <= year <= today.year]
        known = ban_do.city_by_id(row.get("ma", ""))
        try:
            lat, lon = (known.lat, known.lon) if known else (float(row.get("vi_do", "")), float(row.get("kinh_do", "")))
        except ValueError:
            lat = lon = None
        if not city or not re.fullmatch(r"[A-Z]{2}", country) or not years or lat is None or not _valid(lat, lon):
            problems.append(f"Dòng {number}: thiếu tên, mã nước, năm hay toạ độ, bỏ qua.")
            continue
        chosen.append({"city": city, "region": region, "country": country, "lat": round(lat, 2),
                       "lon": round(lon, 2), "years": years})
    return chosen, problems


# --- Gửi lên Mac Mini qua SSH (stdin), giống nhap_env.py ---

REMOTE_MAIN = '''
data = json.loads(sys.stdin.read())
path = os.path.expanduser("~/personal-site/data/site.db")
if not os.path.exists(path):
    print("khong-co-db")
    sys.exit(1)
db = sqlite3.connect(path, timeout=20, isolation_level=None)
db.executescript(SCHEMA)
db.execute("BEGIN IMMEDIATE")
counts = {"them": 0, "gop": 0}
try:
    for item in data["noi"]:
        counts[ghi_noi(db, item, date.fromisoformat(data["hom_nay"]), "google", False)[0]] += 1
except BaseException:
    db.execute("ROLLBACK")
    raise
db.execute("COMMIT")
print(json.dumps(counts))
'''


def remote_code():
    """Đoạn Python chạy trên Mac Mini: chỉ thư viện chuẩn, đúng các hàm ghi_noi, cho_hien, nam_list, nam_text."""
    head = ("import json, os, re, sqlite3, sys\nfrom datetime import date, datetime, timedelta, timezone\n"
            f"SCHEMA = {SCHEMA!r}\nDELAY_DAYS = {DELAY_DAYS}\n")
    return head + "".join(inspect.getsource(function) for function in (nam_list, nam_text, cho_hien, ghi_noi)) \
        + REMOTE_MAIN


def payload(places, today):
    """Chỉ đúng những trường được phép lên Mac Mini."""
    keep = ("city", "region", "country", "lat", "lon", "years")
    return {"hom_nay": today.isoformat(), "noi": [{key: place[key] for key in keep} for place in places]}


def send(places, today, runner=subprocess.run):
    """Gửi qua SSH, dữ liệu đi bằng stdin (không nằm trong dòng lệnh). Trả (thành công, chữ báo)."""
    from nhap_env import SSH

    remote = "/usr/local/bin/python3 -c " + shlex.quote(remote_code())
    done = runner(SSH + [remote], input=json.dumps(payload(places, today), ensure_ascii=False),
                  capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        if "khong-co-db" in (done.stdout or ""):
            return False, "Trên Mac Mini chưa có data/site.db. Chưa gửi gì."
        return False, f"Không ghi được lên Mac Mini (mã lỗi {done.returncode}). Chưa đổi gì."
    try:
        counts = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return False, "Mac Mini trả lời lạ, kiểm tra lại trang /admin/noi-da-di."
    return True, f"Đã thêm {counts.get('them', 0)} nơi mới, gộp năm vào {counts.get('gop', 0)} nơi đã có."


# --- Dòng lệnh ---


def describe(place):
    label = ban_do.place_label(place["city"], place["region"])
    return f"{label} ({place['country']}): {nam_text(place['years'])}"


# --- Thư viện Ảnh của macOS: lấy nơi đã đến từ vị trí và giờ chụp của ảnh ---

PHOTOS_DB = Path.home() / "Pictures" / "Photos Library.photoslibrary" / "database" / "Photos.sqlite"
PHOTOS_REVIEW_FILE = REVIEW_DIR / "xem-lai-anh.csv"
APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
# Mỗi ảnh có vị trí tính như một lần ở dài ngần này phút tại chỗ chụp. Một ngày ở một thành phố chỉ được tính
# khi có ít nhất PHOTOS_PER_DAY ảnh, để bỏ lần chỉ đi ngang qua (ảnh chụp từ xe, ở sân bay).
PHOTO_MINUTES = 60
PHOTOS_PER_DAY = 2


def stays_from_photos(db_path):
    """Đọc từ cơ sở dữ liệu của Ảnh (Photos.sqlite) chỉ vĩ độ, kinh độ và giờ chụp. Không mở ảnh nào.
    Bỏ ảnh trong Đã xoá gần đây, ảnh bạn đã ẩn, ảnh không có vị trí (Ảnh ghi -180). Mở ở chế độ chỉ đọc."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        table, cols = None, set()
        for name in ("ZASSET", "ZGENERICASSET"):
            cols = {row[1] for row in con.execute(f"PRAGMA table_info({name})")}
            if {"ZLATITUDE", "ZLONGITUDE", "ZDATECREATED"} <= cols:
                table = name
                break
        if table is None:
            raise ValueError("Không thấy bảng ảnh trong file")
        where = ["ZLATITUDE BETWEEN -90 AND 90", "ZLONGITUDE > -180 AND ZLONGITUDE <= 180",
                 "NOT (ZLATITUDE = 0 AND ZLONGITUDE = 0)", "ZDATECREATED IS NOT NULL"]
        if "ZTRASHEDSTATE" in cols:
            where.append("COALESCE(ZTRASHEDSTATE, 0) = 0")
        if "ZHIDDEN" in cols:
            where.append("COALESCE(ZHIDDEN, 0) = 0")
        rows = con.execute(f"SELECT ZLATITUDE, ZLONGITUDE, ZDATECREATED FROM {table} WHERE " + " AND ".join(where))
        stays = []
        for lat, lon, created in rows:
            try:
                when = APPLE_EPOCH + timedelta(seconds=float(created))
            except (TypeError, ValueError, OverflowError):
                continue
            if not _valid(float(lat), float(lon)):
                continue
            stays.append({"lat": float(lat), "lon": float(lon), "start": when,
                          "end": when + timedelta(minutes=PHOTO_MINUTES)})
        return stays
    finally:
        con.close()


def cmd_anh(args, now):
    path = Path(args.thu_vien).expanduser() if args.thu_vien else PHOTOS_DB
    if path.is_dir():
        path = path / "database" / "Photos.sqlite" if (path / "database").is_dir() else path / "Photos.sqlite"
    try:
        stays = stays_from_photos(path)
    except PermissionError:
        stays = None
    except (sqlite3.Error, ValueError, OSError) as error:
        if "unable to open" in str(error) or isinstance(error, OSError):
            stays = None
        else:
            print("Không đọc được thư viện Ảnh:", type(error).__name__)
            return 1
    if stays is None:
        print("macOS chưa cho đọc thư viện Ảnh. Một trong hai cách:")
        print("  1. Trong Finder, mở thư mục Ảnh (Pictures), bấm chuột phải vào Photos Library, chọn Hiển thị nội dung gói,")
        print("     mở thư mục database,")
        print("     chép ba file Photos.sqlite, Photos.sqlite-wal, Photos.sqlite-shm vào một thư mục mới trong Tải về, rồi chạy:")
        print("     .venv/bin/python noi_da_di.py anh --thu-vien ~/Downloads/<thư mục đó>")
        print("  2. Hoặc cấp quyền Truy cập toàn bộ ổ đĩa cho app đang chạy lệnh (Cài đặt hệ thống > Quyền riêng tư và bảo mật).")
        return 1
    if not ban_do.cities():
        print("Thiếu bảng thành phố static/ban-do/thanh-pho.tsv.")
        return 1
    if not stays:
        print("Không thấy ảnh nào có vị trí.")
        return 1
    places, stats = summarize(stays, now, PHOTO_MINUTES * max(1, args.anh), args.ca_nha)
    out = write_review(places, PHOTOS_REVIEW_FILE)
    years = sorted({stay["start"].year for stay in stays})
    print(f"Đọc được {stats['stays']} ảnh có vị trí, chụp từ {years[0]} tới {years[-1]}. Bỏ {stats['recent']} ảnh "
          f"trong 30 ngày gần nhất, {stats['home']} ảnh quanh nơi chụp nhiều nhất"
          + (" " if args.ca_nha else f" (trong {HOME_KM:.0f} km) ")
          + f"và {stats['far']} ảnh ở xa mọi thành phố trong bảng.")
    print(f"Được {len(places)} thành phố (mỗi ngày cần ít nhất {max(1, args.anh)} ảnh). File xem lại: {out}")
    print("Ghi y vào cột dang ở dòng muốn đăng, rồi chạy day-len với file này. Nơi đã có thì chỉ được thêm năm.")
    return 0


def cmd_doc(args, now):
    try:
        documents = read_inputs(args.file)
    except (OSError, zipfile.BadZipFile) as error:
        print("Không đọc được file:", type(error).__name__)
        return 1
    if not ban_do.cities():
        print("Thiếu bảng thành phố static/ban-do/thanh-pho.tsv.")
        return 1
    stays, kinds, hints = [], set(), []
    for data in documents:
        found, kind, home = stays_from_data(data, args.phut)
        stays += found
        hints += home
        if kind:
            kinds.add(kind)
    if not stays:
        print("Không thấy chỗ ở nào trong file. File phải là bản xuất Timeline (JSON) của Google Maps.")
        return 1
    places, stats = summarize(stays, now, args.phut, args.ca_nha, hints)
    path = write_review(places, REVIEW_FILE)
    names = {"dien-thoai": "bản xuất trên điện thoại", "takeout": "Semantic Location History", "records": "Records.json"}
    print("Kiểu file:", ", ".join(names[kind] for kind in sorted(kinds)))
    print(f"Đọc được {stats['stays']} lần ở. Bỏ {stats['recent']} lần trong 30 ngày gần nhất, "
          f"{stats['home']} lần quanh nhà" + (" " if args.ca_nha else f" (trong {HOME_KM:.0f} km) ")
          + f"và {stats['far']} lần ở xa mọi thành phố trong bảng.")
    print(f"Được {len(places)} thành phố. File xem lại: {path}")
    print("Mở file, ghi y vào cột dang ở dòng muốn đăng, lưu lại (giữ dạng CSV), rồi chạy:")
    print(f"  .venv/bin/python noi_da_di.py day-len {path.relative_to(BASE_DIR) if path.is_relative_to(BASE_DIR) else path} --thu")
    return 0


def cmd_day_len(args, today):
    try:
        places, problems = read_review(args.file, today)
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        print("Không đọc được file xem lại:", type(error).__name__)
        return 1
    for line in problems:
        print(line)
    if not places:
        print("Chưa có dòng nào ghi y ở cột dang. Chưa gửi gì.")
        return 1
    print(f"Sẽ gửi {len(places)} nơi (chỉ tên, vùng, nước, toạ độ trung tâm thành phố và năm):")
    for place in places:
        print("  " + describe(place))
    if args.thu:
        print("Chạy thử (--thu): chưa gửi gì.")
        return 0
    ok, message = send(places, today)
    print(message)
    return 0 if ok else 1


def main(argv=None, now=None):
    parser = argparse.ArgumentParser(prog="noi_da_di.py", description="Nhập nơi đã đến từ Google Maps Timeline hoặc từ vị trí ảnh trong thư viện Ảnh.")
    commands = parser.add_subparsers(dest="lenh", required=True)
    doc = commands.add_parser("doc", help="đọc file Timeline, ghi tmp/noi-da-di/xem-lai.csv")
    doc.add_argument("file")
    doc.add_argument("--ca-nha", action="store_true", help="giữ cả vùng quanh nơi ở nhiều nhất")
    doc.add_argument("--phut", type=int, default=MIN_MINUTES, help="số phút tối thiểu mỗi ngày ở một thành phố")
    photos = commands.add_parser("anh", help="đọc vị trí ảnh trong thư viện Ảnh, ghi tmp/noi-da-di/xem-lai-anh.csv")
    photos.add_argument("--thu-vien", help="thư mục chứa Photos.sqlite đã chép ra (mặc định: thư viện Ảnh của máy)")
    photos.add_argument("--anh", type=int, default=PHOTOS_PER_DAY, help="số ảnh tối thiểu mỗi ngày ở một thành phố")
    photos.add_argument("--ca-nha", action="store_true", help="giữ cả vùng quanh nơi chụp nhiều nhất")
    up = commands.add_parser("day-len", help="gửi các dòng ghi y lên Mac Mini")
    up.add_argument("file")
    up.add_argument("--thu", action="store_true", help="chạy thử, chỉ in ra sẽ gửi gì")
    args = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    if args.lenh == "doc":
        return cmd_doc(args, now)
    if args.lenh == "anh":
        return cmd_anh(args, now)
    return cmd_day_len(args, now.astimezone(timezone(timedelta(hours=7))).date())


if __name__ == "__main__":
    sys.exit(main())
