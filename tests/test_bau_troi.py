"""Phần lấy từ API ngoài (18/11/2026): thời tiết thêm không khí và mưa, trang Bầu trời (máy bay, bão, ISS, ảnh Trái Đất),
tỉ lệ cược Fed ở /vi-mo, Internet Việt Nam ở /may-chu. Mọi số ở đây là số mẫu, không gọi mạng."""
import json
import re
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import anh_trai_dat
import bao
import bau_troi
import cuoc_fed
import iss
import may_bay
import nguon_ngoai
import radar_vn
import weather
from test_app import SiteTestCase, run_sql, site

BROWSER = {"Accept": "text/html", "User-Agent": "Mozilla/5.0", "Accept-Language": "vi"}

# ISS ngày 17/11/2026 (CelesTrak).
TLE = {"line1": "1 25544U 98067A   26321.33455316  .00009848  00000+0  17876-3 0  9995",
       "line2": "2 25544  51.6318 262.2236 0007381  35.3953 324.7525 15.49430950538910"}

PLANES = {"ac": [
    {"hex": "88808a", "flight": "HVN270  ", "r": "VN-A323", "t": "A321", "alt_baro": 6550, "gs": 274.3, "baro_rate": 2688,
     "track": 345.9, "lat": 10.8092, "lon": 106.4704},
    {"hex": "888123", "flight": "VJC144", "r": "VN-A650", "t": "A21N", "alt_baro": 13375, "gs": 300, "baro_rate": -1200,
     "track": 120, "lat": 10.95, "lon": 106.80},
    {"hex": "888999", "flight": "", "r": "VN-A888", "t": "A320", "alt_baro": "ground", "gs": 5, "lat": 10.818, "lon": 106.652},
    {"hex": "far", "flight": "SIA123", "t": "B77W", "alt_baro": 35000, "gs": 480, "lat": 12.5, "lon": 108.0},
    {"hex": "nopos", "flight": "HVN1"},
]}

FED = {"events": [
    {"title": "Fed Decision in December?", "endDate": "2026-12-10T04:59:00Z", "volume": 36746194.1, "closed": False,
     "markets": [
         {"groupItemTitle": "50+ bps decrease", "question": "after the December 2026 meeting?", "outcomePrices": '["0.004", "0.996"]', "oneWeekPriceChange": 0.001},
         {"groupItemTitle": "25 bps decrease", "question": "after the December 2026 meeting?", "outcomePrices": '["0.004", "0.996"]'},
         {"groupItemTitle": "No change", "question": "after the December 2026 meeting?", "outcomePrices": '["0.032", "0.968"]', "oneWeekPriceChange": -0.005},
         {"groupItemTitle": "25 bps increase", "question": "after the December 2026 meeting?", "outcomePrices": '["0.925", "0.075"]', "oneWeekPriceChange": 0.09},
         {"groupItemTitle": "50+ bps increase", "question": "after the December 2026 meeting?", "outcomePrices": '["0.045", "0.955"]'},
     ]},
    {"title": "Fed Decision in January?", "endDate": "2027-01-28T04:59:00Z", "closed": False,
     "markets": [{"groupItemTitle": "No change", "question": "after the January 2027 meeting?", "outcomePrices": '["0.365","0.635"]'},
                 {"groupItemTitle": "25 bps increase", "question": "after the January 2027 meeting?", "outcomePrices": '["0.625","0.375"]'}]},
    {"title": "Fed decision in January?", "endDate": "2026-01-28T04:59:00Z", "closed": True, "markets": []},
    {"title": "Will the Fed chair resign?", "endDate": "2027-01-01T00:00:00Z", "markets": []},
]}


def radar_parts(hours=72):
    start = datetime(2026, 11, 10, 17, tzinfo=timezone.utc)  # 0 giờ ngày 11/11 ở Việt Nam.
    stamps, values = [], []
    for index in range(hours):
        moment = start + timedelta(hours=index)
        local = (moment.hour + 7) % 24
        stamps.append(moment.strftime("%Y-%m-%dT%H:%M:%SZ"))
        values.append(str(1.0 if local == 21 else 0.2 if local == 4 else 0.6))
    return {"traffic": {"serie_0": {"timestamps": stamps, "values": values}},
            "device": {"summary_0": {"desktop": "52.4", "mobile": "47.5", "other": "0.1"}},
            "bot": {"summary_0": {"human": "72.6", "bot": "27.4"}},
            "speed": {"summary_0": {"bandwidthDownload": "198.2", "bandwidthUpload": "122", "latencyIdle": "44.3"}},
            "top": {"top_0": [{"domain": "google.com"}, {"domain": "zadn.vn"}]},
            "outages": {"annotations": []}}


ALL_SOURCES = (may_bay.SOURCE, bao.SOURCE, iss.SOURCE, anh_trai_dat.SOURCE, cuoc_fed.SOURCE, radar_vn.SOURCE)


def forget_all():
    for source in ALL_SOURCES:
        source.forget()


def remember(source, value):
    """Cho một nguồn giữ sẵn số mẫu (như vừa lấy được)."""
    with mock.patch.object(source, "fetch", return_value=value):
        assert source.refresh()


class WeatherExtrasTests(unittest.TestCase):
    def test_rain_outlook_sentences(self):
        times = [f"2026-11-18T14:{m:02d}" for m in (0, 15, 30, 45)]
        dry = {"time": times, "precipitation": [0, 0, 0, 0], "precipitation_probability": [0, 10, 20, 10]}
        self.assertEqual(weather.rain_view(dry, 2)["text"], "2 giờ tới không mưa")
        soon = {**dry, "precipitation": [0, 0, 0.4, 0.2], "precipitation_probability": [10, 30, 70, 80]}
        self.assertEqual(weather.rain_view(soon, 2)["text"], "Có thể mưa từ khoảng 14:30 (70%)")
        now = {**dry, "precipitation": [0.6, 0.2, 0, 0]}
        self.assertEqual(weather.rain_view(now, 63)["text"], "Đang mưa, có thể tạnh khoảng 14:30")
        self.assertIsNone(weather.rain_view(None, 0))

    def test_air_quality_levels_follow_the_aqi_bands(self):
        def air(aqi):
            return weather.parse_air(json.dumps({"current": {"us_aqi": aqi, "pm2_5": 20.24}}))
        self.assertEqual(air(61)["text"], "Không khí trung bình (AQI 61)")
        self.assertEqual(air(50)["key"], "tot")
        self.assertEqual(air(151)["level"], "xấu")
        self.assertEqual(air(420)["key"], "nguy-hai")
        self.assertIsNone(weather.parse_air("{}"))

    def test_uv_only_by_day_and_old_shape_kept(self):
        body = {"current": {"temperature_2m": 31.4, "weather_code": 1, "is_day": 1, "uv_index": 7.4}}
        parsed = weather.parse_open_meteo(json.dumps(body))
        self.assertEqual(parsed["uv"], {"value": 7, "level": "rất cao"})
        night = weather.parse_open_meteo(json.dumps({"current": {**body["current"], "is_day": 0}}))
        self.assertNotIn("uv", night)
        self.assertEqual(weather.detail_text({"air": {"text": "Không khí tốt (AQI 30)"}, "uv": {"value": 7, "level": "cao"}}),
                         "Không khí tốt (AQI 30) · UV 7, cao")


class SourceTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.folder = tempfile.TemporaryDirectory()
        self.old = nguon_ngoai.data_dir()
        nguon_ngoai.use_dir(Path(self.folder.name))

    def tearDown(self):
        nguon_ngoai.use_dir(self.old)
        self.folder.cleanup()

    def test_keeps_last_good_copy_on_disk_and_on_failure(self):
        source = nguon_ngoai.Source("thu", lambda: {"so": 1}, ttl=60)
        self.assertTrue(source.refresh())
        again = nguon_ngoai.Source("thu", lambda: None, ttl=60)  # Như sau khi khởi động lại trang.
        self.assertEqual(again.get(network=False), {"so": 1})
        self.assertFalse(again.refresh())
        self.assertEqual(again.get(network=False), {"so": 1})

    def test_too_old_copy_is_hidden_and_tests_never_call_out(self):
        calls = []
        source = nguon_ngoai.Source("cu", lambda: calls.append(1) or {"so": 2}, ttl=60, keep=600)
        nguon_ngoai.write_atomic(nguon_ngoai.data_dir() / "cu.json", json.dumps({"at": time.time() - 3600, "data": {"so": 1}}).encode())
        self.assertIsNone(source.get())
        self.assertFalse(nguon_ngoai.network_on())
        self.assertFalse(source.due())
        self.assertEqual(calls, [])


class PlaneTests(unittest.TestCase):
    def test_parse_reads_flights_like_a_ticket(self):
        planes = may_bay.parse(PLANES)
        self.assertEqual([p["flight"] for p in planes], ["VN-A888", "VN270", "VJ144"])  # Gần sân bay trước; xa quá thì bỏ.
        vn = planes[1]
        self.assertEqual((vn["airline"], vn["type"], vn["alt_m"], vn["doing"]), ("Vietnam Airlines", "Airbus A321", 2000, "Đang lên"))
        self.assertEqual(vn["speed_kmh"], 508)
        self.assertEqual(vn["where"], "Tây")
        self.assertEqual(planes[2]["doing"], "Đang hạ")
        self.assertEqual(planes[0]["doing"], "Dưới đất")

    def test_radar_points_north_up(self):
        x, y = may_bay.radar_point(may_bay.RADIUS_KM, 0)
        self.assertEqual((x, y), (may_bay.CENTER, may_bay.CENTER - may_bay.PLOT_R))
        x, _ = may_bay.radar_point(10, 90)
        self.assertGreater(x, may_bay.CENTER)


class StormTests(unittest.TestCase):
    def test_beaufort_and_vietnamese_names(self):
        self.assertEqual((bao.beaufort(83), bao.kind(bao.beaufort(83))), (9, ("bao", "Bão")))
        self.assertEqual(bao.kind(bao.beaufort(55)), ("ap-thap", "Áp thấp nhiệt đới"))
        self.assertEqual(bao.kind(bao.beaufort(140))[1], "Bão rất mạnh")
        self.assertEqual(bao.beaufort(296), 18)
        self.assertEqual(bao.storm_name("KAJIKI-26"), "Kajiki")

    def test_describe_uses_vietnamese_places_and_islands(self):
        info = bao.describe({"name": "Kajiki", "lat": 17.0, "lon": 113.0, "wind": 296})
        self.assertEqual(info["short"], "Siêu bão Kajiki (trên cấp 17) cách Đà Nẵng khoảng 520 km, cách quần đảo Hoàng Sa khoảng 130 km")
        self.assertTrue(info["near"])
        far = bao.describe({"name": "Champi", "lat": 31.2, "lon": 127.4, "wind": 120})
        self.assertFalse(far["near"])

    def test_list_keeps_current_storms_near_vietnam_only(self):
        def feature(name, lon, lat, current="true"):
            return {"geometry": {"coordinates": [lon, lat]}, "properties": {
                "eventid": 1, "episodeid": 2, "eventname": name, "iscurrent": current, "alertlevel": "Orange",
                "severitydata": {"severity": 83.3}, "country": "China", "todate": "2026-11-17T12:00:00"}}
        storms = bao.parse_list({"features": [feature("AKVAN-26", 87.3, 12.2), feature("OLD-26", 112, 15, "false"),
                                              feature("KAJIKI-26", 113.0, 17.0)]})
        self.assertEqual([s["name"] for s in storms], ["Kajiki"])
        self.assertNotIn("country", storms[0])  # Không giữ tên nước do nguồn ngoài ghi.

    def test_fetch_asks_for_every_alert_level_and_reads_empty_reply_as_no_storm(self):
        # Từ 20/11/2026 GDACS mặc định chỉ trả cảnh báo Cam và Đỏ, và trả 204 rỗng khi không có cơn nào.
        now = datetime(2026, 11, 20, tzinfo=timezone.utc)
        with mock.patch.object(bao.nguon_ngoai, "get_raw", return_value=(b"", "")) as call:
            self.assertEqual(bao.fetch(now), {"storms": []})
        self.assertIn("alertlevel=Green;Orange;Red", call.call_args.args[0])
        green = {"features": [{"geometry": {"coordinates": [113.0, 17.0]}, "properties": {
            "eventid": 1, "episodeid": 2, "eventname": "KAJIKI-26", "iscurrent": "true", "alertlevel": "Green",
            "severitydata": {"severity": 83.3}, "todate": "2026-11-20T00:00:00"}}]}
        reply = (json.dumps(green).encode(), "application/json; charset=utf-8")
        with mock.patch.object(bao.nguon_ngoai, "get_raw", return_value=reply), \
                mock.patch.object(bao.nguon_ngoai, "get_json", return_value={"features": []}):
            storms = bao.fetch(now)["storms"]
        self.assertEqual([(s["name"], s["alert"]) for s in storms], [("Kajiki", "green")])

    def test_geometry_track_forecast_and_wind_zones(self):
        now = datetime(2026, 10, 24, tzinfo=timezone.utc)
        ring = [[112, 16], [113, 16], [113, 17], [112, 17], [112, 16]]
        data = {"features": [
            {"geometry": {"type": "LineString", "coordinates": [[115, 15], [114, 15.5]]}, "properties": {"Class": "Line_Line_0", "polygonlabel": "TS"}},
            {"geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {"Class": "Point_Polygon_Point_0", "polygonlabel": "23/10 12:00 UTC"}},
            {"geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {"Class": "Poly_Green", "polygonlabel": "60 km/h"}},
            {"geometry": {"type": "Polygon", "coordinates": [[[110, 17], [111, 17], [111, 18], [110, 18], [110, 17]]]},
             "properties": {"Class": "Poly_Green", "polygonlabel": "25/10 18:00"}},
        ]}
        shape = bao.parse_geometry(data, now)
        self.assertEqual(shape["segments"][0]["key"], "bao")
        self.assertEqual(shape["points"][0]["at"], "2026-10-23T12:00:00+00:00")
        self.assertEqual((shape["points"][0]["lon"], shape["points"][0]["lat"]), (112.5, 16.5))
        self.assertEqual(len(shape["zones"]["60"]), 1)
        self.assertEqual(shape["forecast"], [{"lon": 110.5, "lat": 17.5, "at": "2026-10-25T18:00:00+00:00"}])


class IssTests(unittest.TestCase):
    def test_tle_parsing_rejects_other_objects(self):
        text = "ISS (ZARYA)\n" + TLE["line1"] + "\n" + TLE["line2"] + "\n"
        self.assertEqual(iss.parse_tle(text), TLE)
        self.assertIsNone(iss.parse_tle(text.replace("25544", "20580")))

    def test_orbit_and_visible_passes(self):
        start = datetime(2026, 11, 17, 17, 0, tzinfo=timezone.utc)
        state = iss.Orbit(TLE).state(start)
        self.assertTrue(400 < state["height"] < 460)
        self.assertTrue(27000 < state["speed"] < 28000)
        visible = iss.visible_passes(TLE, start)
        self.assertTrue(visible)
        first = visible[0]
        self.assertEqual(first["date"], "Thứ Năm 03/12")  # Tối 3/12 lúc 18:38, gần như ngay trên đầu.
        self.assertTrue(first["time"].startswith("18:3"))
        self.assertIn(first["from"], iss.COMPASS)


class EarthTests(unittest.TestCase):
    def test_pick_frame_facing_vietnam_and_safe_names(self):
        items = [{"image": "epic_1b_20261114023357", "centroid_coordinates": {"lon": 128.7}},
                 {"image": "epic_1b_20261114042159", "centroid_coordinates": {"lon": 101.8}},
                 {"image": "../etc/passwd", "centroid_coordinates": {"lon": 106.0}}]
        self.assertEqual(anh_trai_dat.pick(items)["image"], "epic_1b_20261114042159")
        self.assertIsNone(anh_trai_dat.file_for("../../data/site"))


class FedTests(unittest.TestCase):
    def test_parse_orders_scenarios_and_skips_closed(self):
        meetings = cuoc_fed.parse(FED, now=datetime(2026, 11, 18, tzinfo=timezone.utc))
        self.assertEqual([(m["month"], m["year"]) for m in meetings], [(12, 2026), (1, 2027)])
        december = meetings[0]
        self.assertEqual([o["key"] for o in december["options"]], list(cuoc_fed.ORDER))
        self.assertEqual(december["options"][3]["pct"], 92.5)
        self.assertEqual(december["options"][3]["week"], 9.0)

    def tearDown(self):
        forget_all()

    def test_view_bars_add_up_and_label_only_wide_parts(self):
        remember(cuoc_fed.SOURCE, {"meetings": cuoc_fed.parse(FED, now=datetime(2026, 11, 18, tzinfo=timezone.utc))})
        view = cuoc_fed.view()
        bar = view["meetings"][0]
        self.assertAlmostEqual(sum(part["w"] for part in bar["parts"]), 100, delta=0.1)
        self.assertEqual([part["key"] for part in bar["parts"] if part["show"]], ["tang-25"])
        self.assertEqual(bar["lead"]["name"], "Tăng 0,25 điểm %")


class RadarTests(unittest.TestCase):
    def test_parse_and_chart_find_busy_and_quiet_hours(self):
        data = radar_vn.parse(radar_parts())
        self.assertEqual(data["device"]["mobile"], 47.5)
        self.assertEqual(data["top"], ["google.com", "zadn.vn"])
        chart = radar_vn.chart(data["traffic"])
        self.assertEqual((chart["peak"], chart["low"], chart["low_pct"]), (21, 4, 20))
        self.assertEqual(len(chart["days"]), 3)

    def test_no_token_no_card(self):
        self.assertIsNone(radar_vn.fetch())


class PagesTests(SiteTestCase):
    def tearDown(self):
        forget_all()
        super().tearDown()

    def test_sky_page_with_sample_data(self):
        with mock.patch.object(may_bay.nguon_ngoai, "get_json", return_value=PLANES):
            remember(may_bay.SOURCE, may_bay.fetch())
        remember(iss.SOURCE, TLE)
        remember(bao.SOURCE, {"storms": [{"event": 7, "episode": 1, "name": "Kajiki", "lat": 17.0, "lon": 113.0, "wind": 120,
                                          "alert": "orange", "until": "", "segments": [], "points": [], "zones": {}, "forecast": []}]})
        html = self.client.get("/bau-troi", headers=BROWSER).get_data(as_text=True)
        for text in ("Bầu trời Sài Gòn", "Có <strong>3 máy bay</strong>", "VN270", "Vietnam Airlines", "Bão rất mạnh Kajiki",
                     "cách quần đảo Hoàng Sa", "Lần tới nhìn thấy được", "Tân Sơn Nhất", "bau-troi.js"):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)

    def test_plane_refresh_is_json_and_not_counted(self):
        run_sql("DELETE FROM visits")
        response = self.client.get("/bau-troi?dang=json", headers=BROWSER)
        self.assertEqual(response.content_type, "application/json; charset=utf-8")
        self.assertIn("may-bay", response.get_json())
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits"), [(0,)])

    def test_earth_image_route_only_serves_known_files(self):
        self.assertEqual(self.client.get("/bau-troi/trai-dat/epic_1b_20261114042159.jpg").status_code, 404)
        self.assertEqual(self.client.get("/bau-troi/trai-dat/..%2F..%2Fsite.jpg").status_code, 404)

    def test_macro_page_shows_fed_odds(self):
        remember(cuoc_fed.SOURCE, {"meetings": cuoc_fed.parse(FED, now=datetime(2026, 11, 18, tzinfo=timezone.utc))})
        html = self.client.get("/vi-mo", headers=BROWSER).get_data(as_text=True)
        self.assertIn("Thị trường dự đoán đang cược gì cho Fed", html)
        self.assertIn("nghiêng về <strong>tăng 0,25 điểm %</strong> với 92,5%, tăng 9 điểm so với một tuần trước", html)
        self.assertIn("không phải lời khuyên đầu tư", html)

    def test_server_page_shows_internet_card_only_with_data(self):
        html = self.client.get("/may-chu", headers=BROWSER).get_data(as_text=True)
        self.assertNotIn('id="internet-vn"', html)  # Chữ "Internet Việt Nam hôm nay" có thể nằm trong nhật ký thay đổi.
        remember(radar_vn.SOURCE, radar_vn.parse(radar_parts()))
        html = self.client.get("/may-chu", headers=BROWSER).get_data(as_text=True)
        self.assertIn("Internet Việt Nam hôm nay", html)
        self.assertIn("nhiều nhất khoảng <strong>21 giờ</strong>", html)
        self.assertIn("chạy ngầm cho Zalo", html)

    def test_home_weather_card_shows_air_rain_and_storm(self):
        sample = {"city": "TP.HCM", "temp_c": 30.0, "code": 2, "desc": "Mây rải rác", "live": True,
                  "air": {"aqi": 61, "key": "trung-binh", "level": "trung bình", "pm25": 20.2, "text": "Không khí trung bình (AQI 61)"},
                  "detail": "Không khí trung bình (AQI 61)", "rain": {"text": "2 giờ tới không mưa", "wet": False}}
        remember(bao.SOURCE, {"storms": [{"event": 7, "episode": 1, "name": "Kajiki", "lat": 17.0, "lon": 113.0, "wind": 120,
                                          "alert": "orange", "until": "", "segments": [], "points": [], "zones": {}, "forecast": []}]})
        with mock.patch.object(weather, "current", return_value=sample):
            html = self.client.get("/", headers=BROWSER).get_data(as_text=True)
        self.assertIn("hub-aqi hub-aqi-trung-binh", html)
        self.assertIn("2 giờ tới không mưa", html)
        self.assertIn("Bão rất mạnh Kajiki (cấp 12)", html)

    def test_storm_alert_is_sent_once(self):
        remember(bao.SOURCE, {"storms": [{"event": 9, "episode": 1, "name": "Kajiki", "lat": 17.0, "lon": 113.0, "wind": 120,
                                          "alert": "orange", "until": "", "segments": [], "points": [], "zones": {}, "forecast": []}]})
        sent = []
        self.assertEqual(bau_troi.storm_alerts(sent.append), ["9"])
        self.assertEqual(bau_troi.storm_alerts(sent.append), [])
        self.assertEqual(len(sent), 1)
        self.assertIn("nchmf.gov.vn", sent[0])

    def test_pages_list_and_sitemap_include_the_sky(self):
        self.assertIn("/bau-troi", self.client.get("/sitemap.xml").get_data(as_text=True))


STORM = {"storms": [{"event": 7, "episode": 1, "name": "Kajiki", "lat": 17.0, "lon": 113.0, "wind": 120, "alert": "orange",
                     "until": "", "segments": [], "points": [], "zones": {}, "forecast": []}]}


class LocationTests(SiteTestCase):
    def tearDown(self):
        forget_all()
        may_bay._near.clear()
        super().tearDown()

    def test_locate_rounds_and_names_the_place_offline(self):
        self.assertEqual(bau_troi.locate("10.8512", "106.7718"), {"lat": 10.85, "lon": 106.77, "label": "Thủ Đức"})
        self.assertEqual(bau_troi.locate("10.776", "106.70")["label"], "TP.HCM")
        self.assertIsNone(bau_troi.locate("abc", "1"))
        self.assertIsNone(bau_troi.locate("95", "1"))
        self.assertIsNone(bau_troi.locate("nan", "1"))

    def test_blocks_are_rebuilt_for_the_visitor_and_nothing_hits_the_disk(self):
        source, key = may_bay.near_source(10.85, 106.77)
        self.assertEqual(key, (10.8, 106.8))
        with mock.patch.object(may_bay.nguon_ngoai, "get_json", return_value=PLANES):
            remember(source, may_bay.fetch(key, near=True))
        remember(iss.SOURCE, TLE)
        remember(bao.SOURCE, STORM)
        data = self.client.get("/bau-troi?dang=json&lat=10.8512&lon=106.7718", headers=BROWSER).get_json()
        self.assertEqual(data["noi"], "Thủ Đức")
        self.assertIn("quanh Thủ Đức", data["may-bay"])
        self.assertIn(">Bạn<", data["may-bay"])
        self.assertIn("Giờ tính cho Thủ Đức", data["iss"])
        self.assertIn("cách chỗ bạn (Thủ Đức) khoảng", data["bao"])
        self.assertEqual(data["tieu-de"], {"may-bay": "Máy bay quanh Thủ Đức", "iss": "Trạm vũ trụ ISS bay qua Thủ Đức"})
        saved = " ".join(path.name + path.read_text(encoding="utf-8", errors="replace")
                         for path in nguon_ngoai.data_dir().glob("*.json"))
        saved = re.sub(r'"at": [0-9.]+', "", saved)  # Bỏ mốc giờ: số giây đôi khi tình cờ chứa "10.8".
        self.assertNotIn("10.8", saved.replace("10.8188", ""))  # Chỉ còn toạ độ Tân Sơn Nhất, không có chỗ của khách.

    def test_bad_coordinates_fall_back_to_the_airport(self):
        data = self.client.get("/bau-troi?dang=json&lat=abc&lon=1", headers=BROWSER).get_json()
        self.assertNotIn("noi", data)
        self.assertIn("may-bay", data)

    def test_daily_budget_stops_calls(self):
        today = datetime.now(timezone.utc).date()
        with mock.patch.dict(may_bay._calls, {"day": today, "all": 0, "near": may_bay.NEAR_CALLS}):
            with mock.patch.object(may_bay.nguon_ngoai, "get_json") as call:
                self.assertIsNone(may_bay.fetch((10.8, 106.8), near=True))
                call.assert_not_called()
                self.assertFalse(may_bay._quota_left({"lat": 10.8, "lon": 106.8}))
                self.assertTrue(may_bay._quota_left(None))


if __name__ == "__main__":
    unittest.main()
