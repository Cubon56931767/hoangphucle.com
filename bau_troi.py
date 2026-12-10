"""Trang Bầu trời (/bau-troi): máy bay quanh Tân Sơn Nhất, bão gần Việt Nam, trạm vũ trụ ISS bay qua TP.HCM,
và ảnh Trái Đất mỗi ngày từ vệ tinh DSCOVR. Cùng vòng lặp nền lấy số cho mọi nguồn ngoài (nguon_ngoai.py),
kể cả tỉ lệ cược kỳ họp Fed (trang Vĩ mô) và Internet Việt Nam (trang Máy chủ).

Máy bay không có trong vòng lặp: adsb.lol chỉ cho 500 lượt hỏi một ngày, nên chỉ hỏi khi có người mở trang.
Có bão mới vào khung bản đồ Việt Nam và Biển Đông thì nhắn Telegram cho chủ trang một lần cho mỗi cơn.
"""
import json
import logging
import time

import anh_trai_dat
import ban_do
import bao
import cuoc_fed
import google_ve
import iss
import may_bay
import nguon_ngoai
import noi_da_di
import radar_vn

log = logging.getLogger("site.bau_troi")
LOOP_SECONDS = 300
# Giá vé Google (google_ve) đi cùng vòng này để sáu chặng chính được lấy lại mỗi ngày dù không ai mở /ve-re.
LOOP_SOURCES = (bao.SOURCE, iss.SOURCE, anh_trai_dat.SOURCE, cuoc_fed.SOURCE, radar_vn.SOURCE,
                *google_ve.SOURCES.values())
CHU_QUYEN = noi_da_di.CHU_QUYEN


def storm_map(storms):
    """Khung bản đồ Việt Nam và Biển Đông (cùng nền với /noi-da-di) kèm lớp bão."""
    frame = ban_do.frame("viet-nam")
    base = ban_do.map_view("viet-nam")
    return {**base, "storms": [{"title": storm["title"], "key": storm["key"], "x": storm["x"], "y": storm["y"],
                                "inside": ban_do.inside(frame, storm["x"], storm["y"], -6), **storm["map"]}
                               for storm in storms]}


def locate(lat, lon):
    """Chỗ của khách từ toạ độ trình duyệt gửi: làm tròn 2 chữ số (khoảng 1 km), tên quận hay thành phố tra ngay trên
    máy (ban_do.nearest, GeoNames). Toạ độ lạ thì None. Không ghi gì xuống đĩa."""
    try:
        lat, lon = round(float(lat), 2), round(float(lon), 2)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) != (lat, lon):
        return None
    city, _ = ban_do.nearest(lat, lon, max_km=40)
    label = ban_do.short_name(city.name) if city else "chỗ bạn"
    return {"lat": lat, "lon": lon, "label": label}


def page(place=None):
    """Mọi thứ template bau_troi.html cần. place: chỗ của khách (locate), không thì TP.HCM và Tân Sơn Nhất."""
    storms = bao.view(place=place)
    return {
        "planes": may_bay.view(wait=6, place=place),
        "storms": storms,
        "storm_map": storm_map(storms["storms"]),
        "iss": iss.view(wait=4, place=place),
        "earth": anh_trai_dat.view(),
        "chu_quyen": CHU_QUYEN,
        "place": place,
    }


def _notified_path():
    base = nguon_ngoai.data_dir()
    return base / "bao-da-bao.json" if base else None


def storm_alerts(notify):
    """Nhắn chủ trang một lần cho mỗi cơn bão vừa vào khung Việt Nam và Biển Đông."""
    path = _notified_path()
    if notify is None or path is None:
        return []
    try:
        done = set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        done = set()
    sent = []
    for storm in bao.view()["near"]:
        key = str(storm["event"])
        if key in done:
            continue
        text = (f"Bão gần Việt Nam: {storm['short']}. Gió mạnh nhất khoảng {storm['wind']} km/h theo JTWC qua GDACS. "
                f"Tin chính thức: nchmf.gov.vn. Bản đồ: https://hoangphucle.com/bau-troi#bao")
        notify(text)
        done.add(key)
        sent.append(key)
    if sent:
        nguon_ngoai.write_atomic(path, json.dumps(sorted(done)[-50:]).encode("utf-8"))
    return sent


def tick(notify=None):
    """Một vòng: nguồn nào tới hạn thì hỏi lại, rồi xem có bão mới cần báo không."""
    for source in LOOP_SOURCES:
        if source.due():
            source.refresh()
    try:
        storm_alerts(notify)
    except Exception as error:
        log.warning("Không báo được bão: %s", type(error).__name__)


def loop(notify=None):
    """Chạy suốt trong serve.py."""
    while True:
        try:
            tick(notify)
        except Exception as error:
            log.warning("Vòng lấy số ngoài lỗi: %s", type(error).__name__)
        time.sleep(LOOP_SECONDS)
