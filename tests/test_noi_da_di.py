"""Nơi mình đã đến (/noi-da-di, noi_da_di.py): đọc ba kiểu file Google Maps Timeline (dữ liệu giả tự dựng ở đây),
gộp theo thành phố, file xem lại, gửi lên Mac Mini (SSH giả, không gọi mạng), quy tắc riêng tư, trang quản trị."""
import csv
import io
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import ban_do
import noi_da_di
import ve_re
from test_app import SiteTestCase, patch_site, run_sql

NOW = datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc)
TODAY = date(2026, 11, 16)
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
HOME = (10.7769, 106.7009)       # TP.HCM: nơi ở nhiều nhất trong dữ liệu giả.
DA_LAT = (11.9404, 108.4583)
HA_NOI = (21.0285, 105.8542)
TOKYO = (35.6812, 139.7671)


def iso(day, hour=8, offset="+07:00"):
    return f"{day.isoformat()}T{hour:02d}:00:00.000{offset}"


def android_export():
    """Bản xuất trên Android: "semanticSegments", latLng dạng "10.7769°, 106.7009°"."""
    def visit(lat_lon, start, end, kind="UNKNOWN"):
        return {"startTime": start, "endTime": end, "startTimeTimezoneUtcOffsetMinutes": 420,
                "visit": {"hierarchyLevel": 0, "probability": 0.9,
                          "topCandidate": {"placeId": "ChIJgia", "semanticType": kind, "probability": 0.8,
                                           "placeLocation": {"latLng": f"{lat_lon[0]}°, {lat_lon[1]}°"}}}}

    segments = [visit(HOME, iso(date(2025, 1, 1), 0), iso(date(2025, 3, 1), 0), "HOME")]
    segments += [visit(DA_LAT, iso(date(2023, 7, 10), 9), iso(date(2023, 7, 12), 18)),
                 visit(DA_LAT, iso(date(2019, 4, 30), 10), iso(date(2019, 4, 30), 15)),
                 visit(HA_NOI, iso(date(2024, 12, 31), 20), iso(date(2025, 1, 1), 10)),
                 visit(HA_NOI, iso(date(2022, 5, 5), 10), iso(date(2022, 5, 5), 10) .replace("10:00", "10:05")),
                 visit(HA_NOI, iso(NOW.date() - timedelta(days=5), 9), iso(NOW.date() - timedelta(days=4), 9)),
                 {"startTime": iso(date(2023, 7, 9), 6), "endTime": iso(date(2023, 7, 9), 9),
                  "activity": {"start": {"latLng": "10.77°, 106.70°"}, "end": {"latLng": "11.94°, 108.45°"},
                               "distanceMeters": 300000, "topCandidate": {"type": "IN_PASSENGER_VEHICLE"}}},
                 {"startTime": iso(date(2023, 7, 9), 6), "endTime": iso(date(2023, 7, 9), 9),
                  "timelinePath": [{"point": "10.80°, 106.90°", "time": iso(date(2023, 7, 9), 6)}]}]
    return {"semanticSegments": segments, "rawSignals": [{"position": {"LatLng": "10.0°, 106.0°"}}],
            "userLocationProfile": {"frequentPlaces": [{"placeId": "x", "placeLocation": f"{HOME[0]}°, {HOME[1]}°",
                                                       "label": "HOME"}]}}


def ios_export():
    """Bản xuất trên iPhone: mảng các đoạn, placeLocation là chuỗi "geo:vĩ,kinh", số viết thành chuỗi."""
    return [
        {"startTime": "2024-08-01T09:00:00.000+09:00", "endTime": "2024-08-03T21:00:00.000+09:00",
         "visit": {"hierarchyLevel": "0", "probability": "0.95",
                   "topCandidate": {"probability": "0.8", "semanticType": "Unknown", "placeID": "ChIJx",
                                    "placeLocation": f"geo:{TOKYO[0]},{TOKYO[1]}"}}},
        {"startTime": "2024-08-04T09:00:00.000+07:00", "endTime": "2024-08-04T09:30:00.000+07:00",
         "activity": {"start": "geo:35.68,139.76", "end": "geo:10.81,106.66", "distanceMeters": "4300000",
                      "topCandidate": {"type": "flying", "probability": "0.9"}}},
        {"startTime": "2024-08-04T09:00:00.000+07:00", "endTime": "2024-08-04T12:00:00.000+07:00",
         "timelinePath": [{"point": "geo:10.81,106.66", "durationMinutesOffsetFromStartTime": "5"}]},
        {"startTime": "2024-09-01T09:00:00.000+07:00", "endTime": "2024-12-01T09:00:00.000+07:00",
         "visit": {"topCandidate": {"placeLocation": f"geo:{HOME[0]},{HOME[1]}"}}},
    ]


def takeout_semantic():
    """Semantic Location History của Takeout: placeVisit, latitudeE7, duration (cả kiểu mới và kiểu mili giây)."""
    return {"timelineObjects": [
        {"placeVisit": {"location": {"latitudeE7": int(HA_NOI[0] * 1e7), "longitudeE7": int(HA_NOI[1] * 1e7),
                                     "placeId": "ChIJ", "address": "Hồ Gươm", "name": "Hồ Gươm"},
                        "duration": {"startTimestamp": "2018-02-10T02:11:13.214Z",
                                     "endTimestamp": "2018-02-10T07:30:00Z"},
                        "placeConfidence": "HIGH_CONFIDENCE"}},
        {"activitySegment": {"startLocation": {"latitudeE7": 1, "longitudeE7": 2},
                             "duration": {"startTimestamp": "2018-02-10T07:30:00Z", "endTimestamp": "2018-02-10T08:00:00Z"}}},
        {"placeVisit": {"location": {"placeId": "ChIJ"}, "centerLatE7": int(DA_LAT[0] * 1e7),
                        "centerLngE7": int(DA_LAT[1] * 1e7),
                        "duration": {"startTimestampMs": str(int(datetime(2017, 6, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)),
                                     "endTimestampMs": str(int(datetime(2017, 6, 1, 9, tzinfo=timezone.utc).timestamp() * 1000))}}},
        {"placeVisit": {"location": {"latitudeE7": int(HOME[0] * 1e7), "longitudeE7": int(HOME[1] * 1e7)},
                        "duration": {"startTimestamp": "2018-01-01T00:00:00Z", "endTimestamp": "2018-02-01T00:00:00Z"}}},
    ]}


def records():
    """Records.json: chỉ có các điểm rời (latitudeE7, timestamp hay timestampMs)."""
    points = []
    start = datetime(2016, 3, 3, 1, 0, tzinfo=timezone.utc)
    for minute in range(0, 180, 10):  # Ba tiếng ở Hà Nội ngày 3/3/2016.
        points.append({"latitudeE7": int((HA_NOI[0] + minute / 10000) * 1e7), "longitudeE7": int(HA_NOI[1] * 1e7),
                       "accuracy": 20, "timestamp": (start + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")})
    points.append({"latitudeE7": int(TOKYO[0] * 1e7), "longitudeE7": int(TOKYO[1] * 1e7),
                   "timestampMs": str(int(datetime(2016, 4, 1, tzinfo=timezone.utc).timestamp() * 1000))})
    for day in range(40):  # Nhà: nhiều ngày ở TP.HCM.
        when = datetime(2016, 5, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)
        for hour in (0, 10):
            points.append({"latitudeE7": int(HOME[0] * 1e7), "longitudeE7": int(HOME[1] * 1e7),
                           "timestamp": (when + timedelta(hours=hour)).isoformat()})
    return {"locations": points}


class ParseTests(unittest.TestCase):
    def test_lat_lng_strings_and_objects(self):
        cases = [("10.7769°, 106.7009°", (10.7769, 106.7009)), ("geo:10.7769,106.7009", (10.7769, 106.7009)),
                 ("-33.86°, 151.2°", (-33.86, 151.2)), ({"latLng": "1.5°, 2.5°"}, (1.5, 2.5)),
                 ({"latitudeE7": 107769000, "longitudeE7": 1067009000}, (10.7769, 106.7009)),
                 ({"latitude": 1, "longitude": 2}, (1.0, 2.0))]
        for value, expected in cases:
            with self.subTest(value=value):
                found = noi_da_di.parse_latlng(value)
                self.assertAlmostEqual(found[0], expected[0])
                self.assertAlmostEqual(found[1], expected[1])
        for bad in ("", "geo:", "abc", "95°, 10°", "10°, 200°", "0°, 0°", None, 5, {"latitudeE7": "x", "longitudeE7": 1}):
            self.assertIsNone(noi_da_di.parse_latlng(bad), bad)

    def test_times(self):
        self.assertEqual(noi_da_di.parse_time("2024-01-02T03:04:05.123Z"),
                         datetime(2024, 1, 2, 3, 4, 5, 123000, tzinfo=timezone.utc))
        self.assertEqual(noi_da_di.parse_time("2024-01-02T10:00:00.000+07:00").utcoffset(), timedelta(hours=7))
        self.assertEqual(noi_da_di.parse_time("1700000000000"), datetime.fromtimestamp(1700000000, timezone.utc))
        self.assertEqual(noi_da_di.parse_time(1700000000), datetime.fromtimestamp(1700000000, timezone.utc))
        self.assertEqual(noi_da_di.parse_time("2024-01-02T03:04:05.1234567Z").microsecond, 123456)
        for bad in ("", "hôm qua", None, True, [], "2024-13-01T00:00:00Z"):
            self.assertIsNone(noi_da_di.parse_time(bad), bad)

    def test_three_google_formats(self):
        stays, kind, hints = noi_da_di.stays_from_data(android_export())
        self.assertEqual(kind, "dien-thoai")
        self.assertEqual(len(stays), 6)  # Chỉ các đoạn "visit"; đoạn đi đường và đường đi bị bỏ.
        self.assertEqual(len(hints), 1)
        stays, kind, _ = noi_da_di.stays_from_data(ios_export())
        self.assertEqual((kind, len(stays)), ("dien-thoai", 2))
        self.assertAlmostEqual(stays[0]["lat"], TOKYO[0])
        stays, kind, _ = noi_da_di.stays_from_data(takeout_semantic())
        self.assertEqual((kind, len(stays)), ("takeout", 3))
        self.assertEqual(stays[1]["start"], datetime(2017, 6, 1, 1, tzinfo=timezone.utc))
        stays, kind, _ = noi_da_di.stays_from_data(records())
        self.assertEqual(kind, "records")
        cities = {ban_do.nearest(stay["lat"], stay["lon"])[0].name for stay in stays}
        self.assertIn("Hà Nội", cities)
        self.assertNotIn("Tokyo", cities)  # Chỉ một điểm, không đủ một giờ.
        for odd in ({}, [], "x", {"semanticSegments": "x"}, {"timelineObjects": [1, None]}, {"locations": [{}]}):
            self.assertEqual(noi_da_di.stays_from_data(odd)[0], [])

    def test_inputs_from_folder_and_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "Semantic Location History" / "2018").mkdir(parents=True)
            (base / "Semantic Location History" / "2018" / "2018_FEBRUARY.json").write_text(
                json.dumps(takeout_semantic()), encoding="utf-8")
            (base / "hong.json").write_text("{không phải json", encoding="utf-8")
            self.assertEqual(len(noi_da_di.read_inputs(base)), 1)
            archive = base / "takeout.zip"
            with zipfile.ZipFile(archive, "w") as packed:
                packed.writestr("Takeout/Location History/Records.json", json.dumps(records()))
                packed.writestr("Takeout/khac.txt", "x")
            found = noi_da_di.read_inputs(archive)
            self.assertEqual(len(found), 1)
            self.assertIn("locations", found[0])
            single = base / "Timeline.json"
            single.write_text("﻿" + json.dumps(ios_export()), encoding="utf-8")
            self.assertIsInstance(noi_da_di.read_inputs(single)[0], list)


class SummaryTests(unittest.TestCase):
    def summary(self, data, **options):
        stays, _, hints = noi_da_di.stays_from_data(data)
        return noi_da_di.summarize(stays, NOW, hints=hints, **options)

    def test_android_cities_years_days_and_privacy_filters(self):
        places, stats = self.summary(android_export())
        by_name = {place["city"]: place for place in places}
        self.assertEqual(set(by_name), {"Đà Lạt", "Hà Nội"})  # Nhà (TP.HCM) bị bỏ.
        self.assertEqual(by_name["Đà Lạt"]["years"], [2019, 2023])
        self.assertEqual(by_name["Đà Lạt"]["days"], 4)
        self.assertEqual(by_name["Đà Lạt"]["region"], "Lâm Đồng")
        self.assertEqual(by_name["Hà Nội"]["years"], [2024, 2025])  # Qua đêm giao thừa: cả hai năm.
        self.assertEqual(stats["recent"], 1)  # Chuyến Hà Nội 5 ngày trước: chưa được tính.
        self.assertEqual(stats["home"], 1)
        self.assertEqual(stats["short"], 1)  # Chặng 5 phút.
        self.assertEqual(places[0]["country"], "VN")

    def test_home_can_be_kept_on_request(self):
        places, _ = self.summary(android_export(), keep_home=True)
        self.assertIn("TP. Hồ Chí Minh", {place["city"] for place in places})

    def test_ios_and_takeout_and_records(self):
        places, _ = self.summary(ios_export())
        self.assertEqual([(place["city"], place["country"], place["years"], place["days"]) for place in places],
                         [("Tokyo", "JP", [2024], 3)])
        places, _ = self.summary(takeout_semantic())
        self.assertEqual({place["city"]: place["years"] for place in places}, {"Hà Nội": [2018], "Đà Lạt": [2017]})
        places, _ = self.summary(records())
        self.assertEqual({place["city"]: place["years"] for place in places}, {"Hà Nội": [2016]})

    def test_minimum_minutes_per_day(self):
        places, _ = self.summary(android_export(), min_minutes=6 * 60)
        self.assertEqual({place["city"]: place["years"] for place in places}, {"Đà Lạt": [2023], "Hà Nội": [2024, 2025]})

    def test_stays_far_from_any_city_are_dropped(self):
        stays = [{"lat": 16.0, "lon": 113.0, "start": datetime(2020, 1, 1, tzinfo=timezone.utc),
                  "end": datetime(2020, 1, 1, 5, tzinfo=timezone.utc)}]
        places, stats = noi_da_di.summarize(stays, NOW, keep_home=True)
        self.assertEqual((places, stats["far"]), ([], 1))


class ReviewFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "noi-da-di" / "xem-lai.csv"

    def write(self):
        stays, _, hints = noi_da_di.stays_from_data(android_export())
        places, _ = noi_da_di.summarize(stays, NOW, hints=hints)
        return noi_da_di.write_review(places, self.path)

    def test_review_file_has_only_city_level_data(self):
        self.write()
        raw = self.path.read_text(encoding="utf-8-sig")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        rows = list(csv.DictReader(io.StringIO(raw)))
        self.assertEqual(list(rows[0]), list(noi_da_di.CSV_FIELDS))
        self.assertTrue(all(row["dang"] == "n" for row in rows))
        # Không có toạ độ thô (chỉ toạ độ trung tâm thành phố, 2 chữ số), không có giờ hay ngày.
        self.assertNotIn("11.9404", raw)
        self.assertNotIn("108.4583", raw)
        self.assertNotRegex(raw, r"\d{4}-\d{2}-\d{2}|T\d{2}:\d{2}")
        da_lat = next(row for row in rows if row["thanh_pho"] == "Đà Lạt")
        self.assertEqual((da_lat["nam"], da_lat["so_ngay"], da_lat["ma_nuoc"]), ("2019 2023", "4", "VN"))

    def test_only_approved_rows_are_read(self):
        self.write()
        raw = self.path.read_text(encoding="utf-8-sig").replace("n,Đà Lạt", "y,Đà Lạt")
        self.path.write_text(raw, encoding="utf-8-sig")
        chosen, problems = noi_da_di.read_review(self.path, TODAY)
        self.assertEqual(problems, [])
        self.assertEqual(chosen, [{"city": "Đà Lạt", "region": "Lâm Đồng", "country": "VN", "lat": 11.95,
                                   "lon": 108.44, "years": [2019, 2023]}])

    def test_review_accepts_semicolons_edits_and_skips_bad_rows(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(
            "dang;thanh_pho;tinh_vung;nuoc;ma_nuoc;nam;so_ngay;vi_do;kinh_do;ma\n"
            "Có;Phố cổ Hội An;Đà Nẵng;Việt Nam;VN;2015 2030;2;15.88;108.33;\n"
            "y;;;;VN;2020;1;10;106;\n"
            "y;Nơi lạ;;;V1;2020;1;10;106;\n"
            "n;Huế;Huế;Việt Nam;VN;2021;1;16.46;107.6;\n", encoding="utf-8")
        chosen, problems = noi_da_di.read_review(self.path, TODAY)
        self.assertEqual(chosen, [{"city": "Phố cổ Hội An", "region": "Đà Nẵng", "country": "VN", "lat": 15.88,
                                   "lon": 108.33, "years": [2015]}])
        self.assertEqual(len(problems), 2)


class UploadTests(unittest.TestCase):
    PLACES = [{"city": "Đà Lạt", "region": "Lâm Đồng", "country": "VN", "lat": 11.95, "lon": 108.44, "years": [2019, 2023]}]

    def test_payload_has_only_allowed_fields(self):
        extra = [{**self.PLACES[0], "days": 4, "start": "2023-07-10", "gid": "1584071"}]
        data = noi_da_di.payload(extra, TODAY)
        self.assertEqual(set(data["noi"][0]), {"city", "region", "country", "lat", "lon", "years"})

    def test_send_puts_data_on_stdin_not_on_the_command_line(self):
        seen = {}

        def runner(command, **kwargs):
            seen.update(command=command, **kwargs)
            return subprocess.CompletedProcess(command, 0, stdout='{"them": 1, "gop": 0}\n', stderr="")

        ok, message = noi_da_di.send(self.PLACES, TODAY, runner=runner)
        self.assertTrue(ok)
        self.assertIn("Đã thêm 1 nơi mới", message)
        self.assertEqual(seen["command"][0], "ssh")
        self.assertNotIn("Đà Lạt", " ".join(seen["command"]))
        self.assertNotIn("108.44", " ".join(seen["command"]))
        self.assertEqual(json.loads(seen["input"])["noi"][0]["city"], "Đà Lạt")
        fail = lambda command, **kwargs: subprocess.CompletedProcess(command, 255, stdout="", stderr="x")
        self.assertFalse(noi_da_di.send(self.PLACES, TODAY, runner=fail)[0])

    def test_remote_code_writes_the_mac_mini_database(self):
        """Chạy đúng đoạn mã gửi lên Mac Mini, với một thư mục nhà giả và Python của máy này."""
        with tempfile.TemporaryDirectory() as home:
            db_path = Path(home) / "personal-site" / "data" / "site.db"
            db_path.parent.mkdir(parents=True)
            sqlite3.connect(db_path).close()
            env = {**os.environ, "HOME": home}
            for _ in range(2):
                done = subprocess.run([sys.executable, "-I", "-c", noi_da_di.remote_code()],
                                      input=json.dumps(noi_da_di.payload(self.PLACES, TODAY)), capture_output=True,
                                      text=True, env=env, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout), {"them": 0, "gop": 1})
            db = sqlite3.connect(db_path)
            rows = db.execute("SELECT city, region, country, lat, lon, years, source, pending_years FROM noi_da_di").fetchall()
            db.close()
            self.assertEqual(rows, [("Đà Lạt", "Lâm Đồng", "VN", 11.95, 108.44, "2019, 2023", "google", "")])
            missing = subprocess.run([sys.executable, "-I", "-c", noi_da_di.remote_code()], input="{}",
                                     capture_output=True, text=True, env={**os.environ, "HOME": home + "/khong-co"},
                                     timeout=60)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("khong-co-db", missing.stdout)

    def test_cli_dry_run_never_connects(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "Timeline.json"
            source.write_text(json.dumps(android_export()), encoding="utf-8")
            review = Path(folder) / "xem-lai.csv"
            out = io.StringIO()
            with mock.patch.object(noi_da_di, "REVIEW_FILE", review), redirect_stdout(out):
                self.assertEqual(noi_da_di.main(["doc", str(source)], now=NOW), 0)
            self.assertIn("Được 2 thành phố", out.getvalue())
            self.assertTrue(review.exists())
            review.write_text(review.read_text(encoding="utf-8-sig").replace("\nn,", "\ny,"), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(subprocess, "run", side_effect=AssertionError("không được gọi SSH")), \
                    redirect_stdout(out):
                self.assertEqual(noi_da_di.main(["day-len", str(review), "--thu"], now=NOW), 0)
            self.assertIn("Sẽ gửi 2 nơi", out.getvalue())
            self.assertIn("Đà Lạt, Lâm Đồng (VN): 2019, 2023", out.getvalue())
            self.assertIn("chưa gửi gì", out.getvalue())
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(noi_da_di.main(["doc", str(Path(folder) / "khong-co.json")], now=NOW), 1)


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(noi_da_di.SCHEMA)

    def item(self, years, city="Đà Lạt"):
        return {"city": city, "region": "Lâm Đồng", "country": "VN", "lat": 11.9404, "lon": 108.4583, "years": years}

    def test_recent_years_wait_thirty_days(self):
        noi_da_di.ghi_noi(self.db, self.item([2019, 2026]), TODAY, "tay", delay=True)
        row = self.db.execute("SELECT * FROM noi_da_di").fetchone()
        self.assertEqual((row["lat"], row["lon"]), (11.94, 108.46))
        self.assertEqual(row["pending_years"], "2026")
        self.assertEqual(noi_da_di.public_years(row, TODAY), [2019])
        self.assertEqual(noi_da_di.public_years(row, TODAY + timedelta(days=30)), [2019])
        self.assertEqual(noi_da_di.public_years(row, TODAY + timedelta(days=31)), [2019, 2026])
        # Đầu tháng 1 thì năm vừa qua cũng còn gần.
        self.assertEqual(noi_da_di.cho_hien([], [2026], "", "", date(2027, 1, 5), True)[0], "2026")
        self.assertEqual(noi_da_di.cho_hien([], [2025], "", "", date(2027, 1, 5), True), ("", ""))

    def test_only_recent_new_place_is_hidden_and_merge_keeps_waiting(self):
        noi_da_di.ghi_noi(self.db, self.item([2026]), TODAY, "tay", delay=True)
        self.assertEqual(noi_da_di.public_rows(self.db, TODAY), [])
        what, _ = noi_da_di.ghi_noi(self.db, self.item([2018]), TODAY + timedelta(days=3), "google", delay=False)
        self.assertEqual(what, "gop")
        rows = noi_da_di.public_rows(self.db, TODAY + timedelta(days=3))
        self.assertEqual([row["years"] for row in rows], [[2018]])

    def test_no_delay_when_trip_is_old(self):
        noi_da_di.ghi_noi(self.db, self.item([2026]), TODAY, "tay", delay=False)
        self.assertEqual([row["years"] for row in noi_da_di.public_rows(self.db, TODAY)], [[2026]])

    def test_hidden_rows_are_not_public(self):
        noi_da_di.ghi_noi(self.db, self.item([2019]), TODAY, "tay", delay=True)
        self.db.execute("UPDATE noi_da_di SET visible = 0")
        self.assertEqual(noi_da_di.public_rows(self.db, TODAY), [])

    def test_years_and_note_checks(self):
        self.assertEqual(noi_da_di.check_years("2019, 2023 và 2019", TODAY), ([2019, 2023], ""))
        for bad in ("", "abc", "2027", "1949", "19", "2019 tháng 5"):
            self.assertTrue(noi_da_di.check_years(bad, TODAY)[1], bad)
        self.assertEqual(noi_da_di.check_note("  Đi  cùng lớp  "), ("Đi cùng lớp", ""))
        for bad in ("Ngày 20 đi chợ", "về hồi 12/5", "tháng 7 mưa", "x" * 201):
            self.assertTrue(noi_da_di.check_note(bad)[1], bad)

    def test_summary_sentence(self):
        self.assertEqual(noi_da_di.summary(12, 5, True), "Mình đã đến 12 tỉnh thành và 5 nước (tính cả Việt Nam).")
        self.assertEqual(noi_da_di.summary(3, 1, True), "Mình đã đến 3 tỉnh thành ở Việt Nam.")
        self.assertEqual(noi_da_di.summary(0, 2, False), "Mình đã đến 2 nước.")


def add_place(city, region, country, lat, lon, years, visible=1, pending="", show_from="", note=""):
    run_sql("INSERT INTO noi_da_di (city, region, country, lat, lon, years, note, visible, source, pending_years, "
            "show_from, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'tay', ?, ?, '2026-01-01', '2026-01-01')",
            city, region, country, lat, lon, years, note, visible, pending, show_from)


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM noi_da_di")
        self.addCleanup(run_sql, "DELETE FROM noi_da_di")
        patcher = patch_site("today_vn", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fill(self):
        add_place("Đà Lạt", "Lâm Đồng", "VN", 11.94, 108.46, "2019, 2023", note="Đi cùng lớp")
        add_place("Vũng Tàu", "TP. Hồ Chí Minh", "VN", 10.35, 107.08, "2020")
        add_place("Hội An", "Đà Nẵng", "VN", 15.88, 108.34, "2021")
        add_place("Tokyo", "Tokyo", "JP", 35.69, 139.69, "2024")
        add_place("Huế", "Huế", "VN", 16.46, 107.6, "2022", visible=0)
        add_place("Bangkok", "Bangkok", "TH", 13.75, 100.5, "2026", pending="2026", show_from="2026-12-10")

    def test_public_page_lists_years_only(self):
        self.fill()
        response = self.client.get("/noi-da-di")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Nơi mình đã đến", "Mình đã đến 3 tỉnh thành và 2 nước (tính cả Việt Nam).",
                     "Đà Lạt, Lâm Đồng", "2019, 2023", "Đi cùng lớp", "Vũng Tàu, TP. Hồ Chí Minh", "Nhật Bản", "Tokyo",
                     "bd-dat-to", "Quần đảo Hoàng Sa", "là của Việt Nam", "GeoNames", "34 tỉnh, thành phố"):
            self.assertIn(text, html)
        self.assertNotIn("Huế", html.split("Cách mình ghi")[0])  # Đang ẩn.
        self.assertNotIn("Bangkok", html)  # Năm còn đang chờ 30 ngày.
        self.assertLess(html.index("Việt Nam <span"), html.index("Nhật Bản <span"))
        self.assertNotIn("style=", html)
        self.assertNotIn("—", html)
        self.assertNotIn("X-Robots-Tag", response.headers)
        self.assertNotRegex(html.split("Danh sách")[1].split("Cách mình ghi")[0], r"\d{1,2}/\d{1,2}")

    def test_empty_page_is_friendly_and_kept_out_of_lists(self):
        response = self.client.get("/noi-da-di")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mình chưa ghi nơi nào lên đây", response.get_data(as_text=True))
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotIn('href="/noi-da-di"', self.client.get("/trang").get_data(as_text=True))
        self.assertNotIn("/noi-da-di<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertNotIn("curl hoangphucle.com/noi-da-di", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_listed_when_there_are_places(self):
        self.fill()
        self.assertIn('href="/noi-da-di"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/noi-da-di"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/noi-da-di<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn("curl hoangphucle.com/noi-da-di", self.client.get("/", headers=CURL).get_data(as_text=True))
        self.assertRegex(self.client.get("/").get_data(as_text=True),
                         r'<summary>Về mình</summary>\s*<ul>.*href="/noi-da-di">Nơi mình đã đến</a>')

    def test_curl_text(self):
        self.fill()
        response = self.client.get("/noi-da-di", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        body = response.get_data(as_text=True)
        self.assertIn("Mình đã đến 3 tỉnh thành và 2 nước", body)
        self.assertIn("Đà Lạt, Lâm Đồng", body)
        self.assertIn("2019, 2023", body)
        self.assertNotIn("Bangkok", body)

    def test_cheap_ticket_link_only_when_the_ticket_page_is_on(self):
        import san_bay

        self.fill()
        self.assertNotIn("Vé rẻ tới đây", self.client.get("/noi-da-di").get_data(as_text=True))
        with mock.patch.object(ve_re, "available", return_value=True), \
                mock.patch.object(ve_re, "engine", return_value=(object(), san_bay)):
            html = self.client.get("/noi-da-di").get_data(as_text=True)
        self.assertIn('href="/ve-re?den=DLI"', html)
        self.assertNotIn("den=TYO", html)


class AdminTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM noi_da_di")
        self.addCleanup(run_sql, "DELETE FROM noi_da_di")
        patcher = patch_site("today_vn", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_admin_needs_login(self):
        self.assertEqual(self.client.get("/admin/noi-da-di").status_code, 302)
        self.login()
        token = self.token("/admin")
        self.client.post("/admin/logout", data={"csrf_token": token})
        response = self.client.post("/admin/noi-da-di/them", data={"csrf_token": self.token("/admin"), "ma": "1584071",
                                                                    "nam": "2019"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM noi_da_di"), [(0,)])

    def test_search_add_edit_hide_delete(self):
        self.login()
        html = self.client.get("/admin/noi-da-di?tim=da lat").get_data(as_text=True)
        da_lat = ban_do.search("da lat")[0]
        self.assertIn(f'value="{da_lat.gid}"', html)
        self.assertIn("Đà Lạt, Lâm Đồng", html)
        # Không có mã CSRF thì bị từ chối.
        self.assertEqual(self.client.post("/admin/noi-da-di/them", data={"ma": da_lat.gid, "nam": "2019"}).status_code, 400)
        response = self.admin_post("/admin/noi-da-di/them", ma=da_lat.gid, nam="2019, 2026", ghi_chu="Đi cùng lớp")
        self.assertEqual(response.status_code, 302)
        rows = run_sql("SELECT id, city, region, country, lat, lon, years, note, source, pending_years FROM noi_da_di")
        self.assertEqual(rows[0][1:], ("Đà Lạt", "Lâm Đồng", "VN", da_lat.lat, da_lat.lon, "2019, 2026", "Đi cùng lớp",
                                       "tay", "2026"))
        place_id = rows[0][0]
        html = self.client.get("/admin/noi-da-di").get_data(as_text=True)
        self.assertIn("Năm 2026 hiện công khai từ 17/12/2026", html)
        self.assertNotIn("2026", self.client.get("/noi-da-di").get_data(as_text=True).split("Danh sách")[1].split("Cách")[0])
        # Thêm lần nữa thì gộp năm.
        self.admin_post("/admin/noi-da-di/them", ma=da_lat.gid, nam="2017", da_lau="1")
        self.assertEqual(run_sql("SELECT years FROM noi_da_di"), [("2017, 2019, 2026",)])
        # Sửa: bỏ năm 2026, đổi ghi chú.
        self.admin_post(f"/admin/noi-da-di/{place_id}/sua", nam="2017, 2019", ghi_chu="Mùa hoa", hien="1")
        self.assertEqual(run_sql("SELECT years, note, visible, pending_years FROM noi_da_di"),
                         [("2017, 2019", "Mùa hoa", 1, "")])
        # Ghi chú có ngày tháng hay năm lạ thì không lưu.
        self.admin_post(f"/admin/noi-da-di/{place_id}/sua", nam="2017", ghi_chu="ngày 12/5", hien="1")
        self.admin_post(f"/admin/noi-da-di/{place_id}/sua", nam="2099", ghi_chu="", hien="1")
        self.assertEqual(run_sql("SELECT years, note FROM noi_da_di"), [("2017, 2019", "Mùa hoa")])
        # Ẩn rồi hiện lại.
        self.admin_post(f"/admin/noi-da-di/{place_id}/an")
        self.assertEqual(run_sql("SELECT visible FROM noi_da_di"), [(0,)])
        self.assertIn("Mình chưa ghi nơi nào", self.client.get("/noi-da-di").get_data(as_text=True))
        self.admin_post(f"/admin/noi-da-di/{place_id}/an")
        self.assertIn("Đà Lạt, Lâm Đồng", self.client.get("/noi-da-di").get_data(as_text=True))
        # Xoá.
        self.admin_post(f"/admin/noi-da-di/{place_id}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM noi_da_di"), [(0,)])

    def test_unknown_city_or_bad_years_are_refused(self):
        self.login()
        self.admin_post("/admin/noi-da-di/them", ma="khong-co", nam="2019")
        self.admin_post("/admin/noi-da-di/them", ma=ban_do.search("hue")[0].gid, nam="năm ngoái")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM noi_da_di"), [(0,)])
        self.assertEqual(self.admin_post("/admin/noi-da-di/999/sua", nam="2019").status_code, 404)

    def test_admin_page_links_from_dashboard(self):
        self.login()
        self.assertIn('href="/admin/noi-da-di"', self.client.get("/admin").get_data(as_text=True))
        html = self.client.get("/admin/noi-da-di?tim=" + "%3Cscript%3E").get_data(as_text=True)
        self.assertNotIn("<script>", html)


if __name__ == "__main__":
    unittest.main()
