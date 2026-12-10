"""Giá vé Google Flights qua SerpApi (google_ve.py) và chỗ /ve-re dùng giá đó. Không gọi mạng."""
import json
import time
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import google_ve
import nguon_ngoai
import ve_re
from test_app import SiteTestCase, patch_site
from test_ve_re import NOW, TODAY, engine

# Câu trả lời thật ngày 18/11/2026 (rút gọn): SGN đi HAN.
REPLY = {"search_metadata": {"status": "Success"},
         "prices": [{"outbound_date": "2026-11-20", "price": 2427181},
                    {"outbound_date": "2026-11-24", "price": 1575181, "low_price": True},
                    {"outbound_date": "2026-11-25", "price": "1575181"},  # Không phải số: bỏ.
                    {"outbound_date": "2026-11-26", "price": 5},  # Giá lạ: bỏ.
                    {"outbound_date": "2027-06-01", "price": 900000},  # Ngoài khoảng đã hỏi: bỏ.
                    {"outbound_date": "ngày lạ", "price": 900000}, "không phải dòng"]}


def tet_days():
    """Giá giả từ 20/1 tới 21/2/2027: leo dần tới sát Tết rồi rơi."""
    days = {}
    for step in range(33):
        day = date(2027, 1, 20) + timedelta(days=step)
        gap = abs((day - google_ve_tet()).days)
        days[day] = 3_200_000 - gap * 100_000 if day < google_ve_tet() else 800_000 + gap * 10_000
    days[date(2026, 11, 24)] = 1_575_181
    days[date(2026, 11, 27)] = 1_949_181
    return days


def google_ve_tet():
    return ve_re.TET


def fake_google(found=None, at=NOW):
    found = found if found is not None else {("SGN", "HAN"): tet_days()}
    module = types.SimpleNamespace()
    module.routes_from = google_ve.routes_from
    module.has = google_ve.has
    module.prices = lambda origin, dest: {"days": found[(origin, dest)], "at": at} if (origin, dest) in found else None
    module.link = google_ve.link
    return module


class ParseAndLinkTests(unittest.TestCase):
    def test_parse_keeps_only_good_days(self):
        parsed = google_ve.parse(REPLY, date(2026, 11, 20), date(2027, 2, 28))
        self.assertEqual(parsed["gia"], {"2026-11-20": 2427181, "2026-11-24": 1575181})
        self.assertEqual((parsed["tu"], parsed["den"]), ("2026-11-20", "2027-02-28"))

    def test_parse_rejects_errors_and_empty(self):
        start, end = date(2026, 11, 20), date(2027, 2, 28)
        self.assertIsNone(google_ve.parse({"error": "Invalid API key."}, start, end))
        self.assertIsNone(google_ve.parse({"search_metadata": {"status": "Error"}, "prices": REPLY["prices"]}, start, end))
        self.assertIsNone(google_ve.parse({"prices": []}, start, end))
        self.assertIsNone(google_ve.parse("lạ", start, end))

    def test_link_matches_the_one_google_gives(self):
        # Link SerpApi trả về cho SGN đi PQC ngày 30/11/2026, đã mở thử trên Google Flights.
        self.assertEqual(google_ve.link("SGN", "PQC", date(2026, 11, 30)),
                         "https://www.google.com/travel/flights?hl=vi&gl=vn&curr=VND&tfs="
                         "CBwQAhoeEgoyMDI2LTExLTMwagcIARIDU0dOcgcIARIDUFFDQAFIAXABmAEC&tfu=EgIIAQ")

    def test_routes(self):
        self.assertEqual(google_ve.routes_from("SGN"), ["HAN", "DAD"])
        self.assertTrue(google_ve.has("DAD", "HAN"))
        self.assertFalse(google_ve.has("SGN", "PQC"))


class FetchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        old = nguon_ngoai.data_dir()
        nguon_ngoai.use_dir(folder.name)
        self.addCleanup(nguon_ngoai.use_dir, old)
        self.addCleanup(google_ve.forget_all)
        self.folder = Path(folder.name)

    def test_no_key_never_calls(self):
        with mock.patch.dict("os.environ", {"SERPAPI_KEY": ""}), mock.patch.object(nguon_ngoai, "get_json") as get:
            self.assertIsNone(google_ve._fetch("SGN", "HAN"))
            self.assertIsNone(google_ve.prices("SGN", "HAN"))
        get.assert_not_called()

    def test_fetch_asks_calendar_in_dong_and_counts(self):
        with mock.patch.dict("os.environ", {"SERPAPI_KEY": "k" * 64}), \
                mock.patch.object(google_ve, "_today", return_value=date(2026, 11, 20)), \
                mock.patch.object(nguon_ngoai, "get_json", return_value=REPLY) as get:
            parsed = google_ve._fetch("SGN", "HAN")
        url = get.call_args.args[0]
        for part in ("engine=google_flights_calendar", "departure_id=SGN", "arrival_id=HAN", "type=2",
                     "currency=VND", "hl=vi", "gl=vn", "date_range_start=2026-11-20", "date_range_end=2027-02-28"):
            self.assertIn(part, url)
        self.assertEqual(parsed["gia"]["2026-11-24"], 1575181)
        with mock.patch.object(google_ve, "_today", return_value=date(2026, 11, 20)):
            self.assertEqual(google_ve.used(), 1)
            self.assertEqual(google_ve.quota_left(), google_ve.BACKGROUND_CAP - 1)
            self.assertEqual(google_ve.admin_left(), google_ve.TOTAL_CAP - 1)
            self.assertEqual(google_ve.used("2026-12"), 0)

    def test_monthly_cap_stops_asking(self):
        (self.folder / google_ve.COUNT_FILE).write_text(
            json.dumps({"thang": "2026-11", "luot": google_ve.BACKGROUND_CAP}), encoding="utf-8")
        with mock.patch.dict("os.environ", {"SERPAPI_KEY": "k" * 64}), \
                mock.patch.object(google_ve, "_today", return_value=date(2026, 11, 20)), \
                mock.patch.object(nguon_ngoai, "get_json") as get:
            self.assertIsNone(google_ve._fetch("SGN", "HAN"))
        get.assert_not_called()

    def test_prices_reads_the_saved_copy(self):
        source = google_ve.SOURCES[("SGN", "HAN")]
        # Bản lưu vừa ghi lúc chạy kiểm thử (KEEP tính theo giờ thật), không phải lúc NOW, để bài không hỏng khi ngày trôi qua.
        saved = {"at": time.time(), "data": {"gia": {"2026-11-24": 1575181}, "tu": "2026-11-20", "den": "2027-02-28"}}
        (self.folder / f"{source.name}.json").write_text(json.dumps(saved), encoding="utf-8")
        source._loaded_from = None  # Đọc lại từ file vừa ghi.
        with mock.patch.dict("os.environ", {"SERPAPI_KEY": "k" * 64}), \
                mock.patch.object(nguon_ngoai, "network_on", return_value=False):
            found = google_ve.prices("SGN", "HAN")
        self.assertEqual(found["days"], {date(2026, 11, 24): 1575181})
        self.assertIsNone(google_ve.prices("SGN", "PQC"))


class ViewTests(unittest.TestCase):
    def build(self, args=None, today=TODAY, google=None):
        return ve_re.page(args or {}, today, NOW, engine(), google if google is not None else fake_google())

    def test_main_route_card_uses_google_price_and_link(self):
        view = self.build()
        han = next(item for item in view["domestic"] if item["code"] == "HAN")
        self.assertTrue(han["google"])
        self.assertEqual(han["price_text"], "1.575.181 đ")  # Rẻ nhất tháng 11 của Google, thay giá Aviasales.
        self.assertTrue(han["link"].startswith("https://www.google.com/travel/flights?"))
        pqc = next(item for item in view["domestic"] if item["code"] == "PQC")
        self.assertFalse(pqc["google"])
        self.assertTrue(view["google"])

    def test_main_route_calendar_uses_google(self):
        view = self.build({"den": "HAN"})
        self.assertTrue(view["calendar_google"])
        cells = {cell["iso"]: cell for week in view["calendar"]["weeks"] for cell in week}
        self.assertEqual(cells["2026-11-24"]["price_text"], "1.575.181 đ")
        self.assertTrue(cells["2026-11-24"]["best"])
        self.assertIn("google.com/travel/flights", cells["2026-11-27"]["link"])
        self.assertEqual(view["calendar_updated"], "12:00 16/11")
        other = self.build({"den": "PQC"})
        self.assertFalse(other["calendar_google"])

    def test_tet_windows(self):
        view = self.build({"thang": "2027-02"})
        tet = view["tet"]
        self.assertEqual(tet["name"], "Tết Đinh Mùi")
        self.assertEqual(tet["date"], "Thứ Bảy, 06/02/2027")
        route = tet["routes"][0]
        self.assertEqual(route["dest"], "HAN")
        before, after = route["rows"]
        self.assertEqual((before["name"], before["span"]), ("Trước Tết", "25/01 đến 05/02"))
        self.assertEqual((before["low"], before["low_day"]), ("2.000.000 đ", "Thứ Hai 25/01"))
        self.assertEqual((before["high"], before["high_day"]), ("3.100.000 đ", "Thứ Sáu 05/02"))
        self.assertEqual((after["span"], after["low"], after["low_day"]), ("07/02 đến 21/02", "810.000 đ", "Chủ nhật 07/02"))
        self.assertIn("thang=2027-02", route["calendar_href"])
        self.assertEqual(len(tet["routes"]), 1)  # SGN đi DAD chưa có giá.

    def test_tet_hides_after_the_holiday_or_without_google(self):
        self.assertIsNone(ve_re.tet(fake_google(), "SGN", ve_re.TET + timedelta(days=16), None))
        self.assertIsNone(self.build(google=fake_google(found={}))["tet"])
        # Còn nằm trong cửa sổ: phần "Trước Tết" chỉ còn những ngày chưa qua.
        late = ve_re.tet(fake_google(), "SGN", date(2027, 2, 3), None)
        self.assertEqual(late["routes"][0]["rows"][0]["span"], "03/02 đến 05/02")

    def test_curl_text_names_google_and_tet(self):
        view = self.build()
        text = ve_re.text(ve_re.ban_chu.Pen(""), view)
        self.assertIn("Vé Tết Đinh Mùi (mùng 1 là Thứ Bảy, 06/02/2027)", text)
        self.assertIn("Google Flights", text)
        self.assertIn("đã gồm thuế và phí bắt buộc", text)
        self.assertTrue(all(len(line) <= 90 for line in text.splitlines()))

    def test_google_errors_fall_back_to_aviasales(self):
        broken = types.SimpleNamespace(routes_from=lambda origin: 1 / 0, prices=lambda *a: 1 / 0, link=google_ve.link,
                                       has=google_ve.has)
        view = self.build({"den": "HAN"}, google=broken)
        self.assertFalse(view["calendar_google"])
        self.assertIsNone(view["tet"])
        self.assertTrue(view["ready"])


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        for patcher in (patch_site("today_vn", return_value=TODAY),
                        mock.patch.object(ve_re, "google_ve", fake_google()),
                        mock.patch.dict(sys.modules, dict(zip(("san_ve", "san_bay"), engine())))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_page_shows_google_prices_and_tet(self):
        html = self.client.get("/ve-re?tu=SGN&den=HAN").get_data(as_text=True)
        for text in ('id="ve-tet"', "Vé Tết Đinh Mùi", "Trước Tết", "Sau Tết", "Đã gồm thuế, phí",
                     "Xem trên Google Flights", "giá Google Flights đã gồm thuế và phí", 'href="#ve-tet"',
                     "chưa gồm hành lý ký gửi", "Travelpayouts và SerpApi"):
            self.assertIn(text, html)
        for tag in __import__("re").findall(r'<a [^>]*href="https://www\.google\.com[^>]*>', html):
            self.assertIn('rel="nofollow noopener"', tag)
            self.assertNotIn("sponsored", tag)
        self.assertNotIn("style=", html)
        self.assertNotIn("\u2014", html)

    def test_privacy_names_serpapi(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("SerpApi", html)


if __name__ == "__main__":
    unittest.main()
