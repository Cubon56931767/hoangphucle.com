"""Tìm chuyến bay, nơi bán và gợi ý chặng (tim_ve.py, /ve-re/tim, /ve-re/noi-ban). Không gọi mạng.

Hai file mẫu trong tests/fixtures là câu trả lời thật của SerpApi ngày 18/11/2026 (đã rút gọn):
SGN đi HAN ngày 03/02/2027, và nơi bán của chuyến Vietjet VJ 162 hôm đó.
"""
import json
import types
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import google_ve
import tim_ve
from test_app import SiteTestCase

FIXTURES = Path(__file__).parent / "fixtures"
SEARCH = json.loads((FIXTURES / "serpapi-tim-sgn-han.json").read_text(encoding="utf-8"))
OPTIONS = json.loads((FIXTURES / "serpapi-noi-ban-vj162.json").read_text(encoding="utf-8"))
TODAY = date(2026, 11, 18)
TET_DAY = date(2027, 2, 3)


def resolve(text):
    return {"ha noi": "HAN", "tp.hcm": "SGN", "nha trang": "NHA"}.get(text.lower())


class ParseTests(unittest.TestCase):
    def test_flights_sorted_with_times_stops_and_tokens(self):
        flights, found = tim_ve.parse_flights(SEARCH)
        self.assertEqual([item["price"] for item in flights], [3205181, 3435581, 3459021, 3724181])
        stop = flights[0]
        self.assertEqual(stop["stops_text"], "1 điểm dừng")
        self.assertEqual(stop["numbers"], "9G 1975, 9G 1244")
        self.assertEqual((stop["leave"], stop["land"]), ("14:55", "23:40"))
        self.assertTrue(stop["stops"][0]["place"])
        vietjet = flights[1]
        self.assertEqual((vietjet["airlines"], vietjet["leave"], vietjet["land"]), ("Vietjet", "16:55", "19:05"))
        self.assertEqual((vietjet["stops_text"], vietjet["total"], vietjet["price_text"]), ("Bay thẳng", "2 giờ 10 phút", "3.435.581 đ"))
        self.assertFalse(vietjet["best"])
        self.assertTrue(flights[2]["best"])
        self.assertTrue(all(tim_ve.TOKEN.fullmatch(item["token"]) for item in flights))
        self.assertEqual(found["level"], "binh-thuong")
        self.assertEqual(found["level_text"], "Giá đang ở mức bình thường")
        self.assertEqual(found["typical"], "970.000 đ đến 3.500.000 đ")
        self.assertEqual(found["lowest"], "3.205.181 đ")
        self.assertEqual(len(found["history"]), 8)
        self.assertIsInstance(found["history"][0][0], date)

    def test_odd_rows_are_skipped(self):
        broken = {"best_flights": ["lạ", {"price": "1", "flights": []}, {"price": 900000, "flights": [{"x": 1}]}],
                  "other_flights": None, "price_insights": "lạ"}
        self.assertEqual(tim_ve.parse_flights(broken), ([], None))
        self.assertEqual(tim_ve.parse_flights("lạ"), ([], None))

    def test_options_airline_first_with_link_and_bags_in_vietnamese(self):
        options = tim_ve.parse_options(OPTIONS)
        self.assertEqual([item["seller"] for item in options], ["Vietjet", "Jettzy"])
        self.assertTrue(options[0]["airline"])
        self.assertFalse(options[1]["airline"])
        self.assertEqual(options[0]["price_text"], "3.435.581 đ")
        self.assertTrue(options[0]["link"].startswith("https://www.google.com/travel/clk/f?u="))
        self.assertEqual(options[0]["bags"], ["1 kiện xách tay miễn phí", "Kiện ký gửi thứ nhất: 216.000 đ đến 680.000 đ"])

    def test_text_helpers(self):
        self.assertEqual(tim_ve.bag_text("2nd checked bag: 300000"), "Kiện ký gửi thứ hai: 300.000 đ")
        self.assertEqual(tim_ve.bag_text("Something new"), "")
        self.assertEqual(tim_ve.fare_text("Non-refundable"), "Không hoàn tiền")
        self.assertEqual(tim_ve.duration_text(130), "2 giờ 10 phút")
        self.assertEqual(tim_ve.airport("nha"), "CXR")

    def test_seller_link_only_from_google_redirect(self):
        self.assertEqual(tim_ve._link({"url": "https://evil.example/f", "post_data": "u=abc"}), "")
        self.assertEqual(tim_ve._link({"url": tim_ve.CLICK_URL, "post_data": "u=a b"}), "")
        self.assertEqual(tim_ve._link({"url": tim_ve.CLICK_URL, "post_data": "u=abc_D-1"}), tim_ve.CLICK_URL + "?u=abc_D-1")


class CheckTests(unittest.TestCase):
    def test_inputs(self):
        self.assertEqual(tim_ve.check("tp.hcm", "ha noi", "2027-02-03", TODAY, resolve), ("SGN", "HAN", TET_DAY, ""))
        self.assertEqual(tim_ve.check("sgn", "Nha Trang", "2026-12-01", TODAY, resolve)[:2], ("SGN", "CXR"))
        self.assertEqual(tim_ve.check("BKK", "icn", "2026-12-01", TODAY)[:2], ("BKK", "ICN"))
        for args in (("", "HAN", "2026-12-01"), ("SGN", "SGN", "2026-12-01"), ("SGN", "HAN", "lạ"),
                     ("SGN", "HAN", "2026-11-17"), ("SGN", "HAN", "2027-12-01"), ("Sài Gòn xa lắm", "HAN", "2026-12-01"),
                     ("<script>", "HAN", "2026-12-01")):
            with self.subTest(args=args):
                self.assertTrue(tim_ve.check(*args, TODAY, resolve)[3])


class SearchTests(unittest.TestCase):
    def setUp(self):
        tim_ve.forget()
        self.addCleanup(tim_ve.forget)
        for patcher in (mock.patch.dict("os.environ", {"SERPAPI_KEY": "k" * 64}),
                        mock.patch.object(google_ve, "admin_left", return_value=50)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_search_asks_once_then_uses_memory(self):
        with mock.patch.object(google_ve, "ask", return_value=SEARCH) as ask:
            first, cached = tim_ve.search("SGN", "HAN", TET_DAY)
            again, cached_again = tim_ve.search("SGN", "HAN", TET_DAY)
        self.assertEqual(ask.call_count, 1)
        params = ask.call_args.args[0]
        self.assertEqual({key: params[key] for key in ("engine", "type", "outbound_date", "currency", "hl", "gl")},
                         {"engine": "google_flights", "type": "2", "outbound_date": "2027-02-03", "currency": "VND",
                          "hl": "vi", "gl": "vn"})
        self.assertNotIn("api_key", params)
        self.assertEqual((first["error"], cached, cached_again), ("", False, True))
        self.assertEqual(len(again["flights"]), 4)

    def test_options_pass_the_token(self):
        token = tim_ve.parse_flights(SEARCH)[0][1]["token"]
        with mock.patch.object(google_ve, "ask", return_value=OPTIONS) as ask:
            result, _ = tim_ve.options("SGN", "HAN", TET_DAY, token)
        self.assertEqual(ask.call_args.args[0]["booking_token"], token)
        self.assertEqual(result["flight"]["numbers"], "VJ 162")
        self.assertEqual(len(result["options"]), 2)
        self.assertIn("1 kiện xách tay miễn phí", result["bags"])

    def test_errors_are_friendly_and_not_kept(self):
        with mock.patch.object(google_ve, "ask", side_effect=OSError("mạng")) as ask:
            self.assertIn("chưa trả lời", tim_ve.search("SGN", "HAN", TET_DAY)[0]["error"])
            tim_ve.search("SGN", "HAN", TET_DAY)
        self.assertEqual(ask.call_count, 2)
        with mock.patch.object(google_ve, "ask", return_value={"error": "Invalid API key."}):
            self.assertIn("không tìm được", tim_ve.search("SGN", "HAN", TET_DAY)[0]["error"])
        empty = {"error": "Google Flights hasn't returned any results for this query."}
        with mock.patch.object(google_ve, "ask", return_value=empty):
            self.assertEqual(tim_ve.search("SGN", "PQC", TET_DAY)[0]["flights"], [])
        with mock.patch.object(google_ve, "admin_left", return_value=0), mock.patch.object(google_ve, "ask") as ask:
            self.assertTrue(tim_ve.search("SGN", "DAD", TET_DAY)[0]["out"])
        with mock.patch.object(google_ve, "public_left", return_value=0), mock.patch.object(google_ve, "ask") as ask:
            self.assertTrue(tim_ve.search("SGN", "DAD", TET_DAY, public=True)[0]["out"])
            self.assertIsNone(tim_ve.peek(tim_ve.search_key("SGN", "DAD", TET_DAY), 60))  # Hết lượt thì không giữ.
        ask.assert_not_called()
        with mock.patch.dict("os.environ", {"SERPAPI_KEY": ""}):
            self.assertTrue(tim_ve.search("SGN", "VII", TET_DAY)[0]["out"])


class SuggestTests(unittest.TestCase):
    def test_deals_pick_cheap_days_ahead(self):
        days = {TODAY + timedelta(days=step): 2_000_000 for step in range(100)}
        days[TODAY + timedelta(days=10)] = 900_000
        days[TODAY + timedelta(days=20)] = 1_000_000
        days[TODAY + timedelta(days=80)] = 500_000  # Quá 60 ngày: không gợi ý.
        google = types.SimpleNamespace(routes_from=lambda origin: ["HAN", "DAD"],
                                       prices=lambda o, d: {"days": days, "at": None} if d == "HAN" else None)
        routes = tim_ve.deals("SGN", TODAY, google, city={"HAN": "Hà Nội"}.get)
        self.assertEqual(len(routes), 1)
        self.assertEqual(routes[0]["city"], "Hà Nội")
        self.assertEqual([day["price"] for day in routes[0]["days"]], ["900.000 đ", "1.000.000 đ", "2.000.000 đ"])
        self.assertEqual(routes[0]["days"][0]["below"], 55)
        self.assertIn("ngay=2026-11-28", routes[0]["days"][0]["href"])

    def test_cheap_places_domestic_first(self):
        rows = [{"destination": "PQC", "price": 650_000, "depart": "2026-11-25"},
                {"destination": "PQC", "price": 700_000, "depart": "2026-12-02"},
                {"destination": "NHA", "price": 690_000, "depart": "2026-12-01"},
                {"destination": "BKK", "price": 1_900_000, "depart": "2026-11-28"},
                {"destination": "DLI", "price": 400_000, "depart": "2026-11-10"},  # Ngày đã qua.
                {"destination": "SGN", "price": 100_000, "depart": "2026-11-28"},
                {"origin": "HAN", "destination": "VII", "price": 300_000, "depart": "2026-11-28"}, "lạ"]  # Nơi đi khác.
        san_ve = types.SimpleNamespace(popular_from=lambda origin, month=None, limit=30: rows)
        places = tim_ve.cheap_places("SGN", TODAY, san_ve, viet_nam={"PQC", "NHA", "DLI"})
        self.assertEqual([item["dest"] for item in places], ["PQC", "NHA", "BKK"])
        self.assertIn("den=CXR", places[1]["href"])
        self.assertFalse(places[2]["domestic"])
        self.assertEqual(tim_ve.cheap_places("SGN", TODAY, None), [])


BROWSER = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"}


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        tim_ve.forget()
        self.addCleanup(tim_ve.forget)
        for patcher in (mock.patch.dict("os.environ", {"SERPAPI_KEY": "k" * 64}),
                        mock.patch.object(google_ve, "public_left", return_value=4),
                        mock.patch.object(google_ve, "admin_left", return_value=100)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def page_token(self):
        html = self.client.get("/ve-re/tim", headers=BROWSER).get_data(as_text=True)
        return __import__("re").search(r'name="csrf_token" value="([^"]+)"', html)[1]

    def search(self, day="2027-02-03", headers=BROWSER, **extra):
        form = {"csrf_token": self.page_token(), "tu": "SGN", "den": "HAN", "ngay": day, **extra}
        return self.client.post("/ve-re/tim", data=form, headers=headers)

    def test_opening_the_page_never_searches(self):
        with mock.patch.object(google_ve, "ask") as ask:
            response = self.client.get("/ve-re/tim?tu=SGN&den=HAN&ngay=2027-02-03", headers=BROWSER)
        ask.assert_not_called()
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        for text in ("Tìm chuyến bay", 'value="SGN"', 'value="2027-02-03"', "Hôm nay còn 4 trên 5 lượt", "Gợi ý chặng bay",
                     'method="post" action="/ve-re/tim#ket-qua"', "không gửi gì về bạn"):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertNotIn("\u2014", html)

    def test_post_needs_csrf(self):
        with mock.patch.object(google_ve, "ask") as ask:
            response = self.client.post("/ve-re/tim", data={"tu": "SGN", "den": "HAN", "ngay": "2027-02-03"})
        self.assertEqual(response.status_code, 400)
        ask.assert_not_called()

    def test_search_shows_flights_then_reuses_the_result(self):
        with mock.patch.object(google_ve, "ask", return_value=SEARCH) as ask:
            html = self.search().get_data(as_text=True)
            again = self.search().get_data(as_text=True)
        self.assertEqual(ask.call_count, 1)
        self.assertTrue(ask.call_args.kwargs["public"])
        for text in ("TP. Hồ Chí Minh → Hà Nội", "3.205.181 đ", "Vietjet", "Giá đang ở mức bình thường",
                     'action="/ve-re/noi-ban"', 'name="chuyen"', "Mở trên Google Flights", "pt-bieu-do",
                     'href="https://www.google.com/travel/flights?hl=vi&amp;gl=vn&amp;curr=VND&amp;tfs='):
            self.assertIn(text, html)
        self.assertIn("không tốn thêm lượt", again)

    def test_each_visitor_has_a_few_live_searches(self):
        with mock.patch.object(google_ve, "ask", return_value=SEARCH) as ask:
            for day in ("2027-02-01", "2027-02-02", "2027-02-03"):
                self.search(day)
            html = self.search("2027-02-04").get_data(as_text=True)
        self.assertEqual(ask.call_count, 3)
        self.assertIn("Bạn đã tìm khá nhiều lần hôm nay", html)
        self.assertIn("Mở trên Google Flights", html)

    def test_daily_share_used_up_shows_saved_prices(self):
        with mock.patch.object(google_ve, "public_left", return_value=0), mock.patch.object(google_ve, "ask") as ask:
            html = self.search().get_data(as_text=True)
        ask.assert_not_called()
        self.assertIn("đã dùng hết 5 lượt", html)
        self.assertIn("Mở trên Google Flights", html)

    def test_bots_never_search_live(self):
        with mock.patch.object(google_ve, "ask") as ask:
            response = self.search(headers={"User-Agent": "curl/8.7.1"})
        ask.assert_not_called()
        self.assertEqual(response.status_code, 200)

    def test_bad_inputs(self):
        with mock.patch.object(google_ve, "ask") as ask:
            for day in ("lạ", "2020-01-01"):
                self.assertEqual(self.search(day).status_code, 400)
            self.assertEqual(self.search(tu="<script>").status_code, 400)
            response = self.client.post("/ve-re/noi-ban", data={"csrf_token": self.page_token(), "tu": "SGN", "den": "HAN",
                                                                "ngay": "2027-02-03", "chuyen": "ngan"})
            self.assertEqual(response.status_code, 400)
            self.assertIn("Thiếu chuyến bay", response.get_data(as_text=True))
        ask.assert_not_called()

    def test_seller_page(self):
        token = tim_ve.parse_flights(SEARCH)[0][1]["token"]
        with mock.patch.object(google_ve, "ask", return_value=OPTIONS) as ask:
            html = self.client.post("/ve-re/noi-ban", headers=BROWSER, data={
                "csrf_token": self.page_token(), "tu": "SGN", "den": "HAN", "ngay": "2027-02-03", "chuyen": token}).get_data(as_text=True)
        self.assertEqual(ask.call_args.args[0]["booking_token"], token)
        for text in ("Nơi bán vé", "2 nơi bán", "Mở trang Vietjet", "Hãng bán trực tiếp", "Jettzy", "3.529.045 đ",
                     'href="https://www.google.com/travel/clk/f?u=', 'rel="nofollow noopener noreferrer"',
                     "không giữ thông tin thẻ", "Quay lại danh sách chuyến"):
            self.assertIn(text, html)

    def test_admin_page_moved_to_public(self):
        self.login()
        response = self.client.get("/admin/san-ve/tim?tu=SGN&den=HAN")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/ve-re/tim?tu=SGN&den=HAN", response.headers["Location"])
        self.assertIn('href="/ve-re/tim"', self.client.get("/admin/san-ve").get_data(as_text=True))

    def test_listed_and_private(self):
        self.assertIn('href="/ve-re/tim"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn("/ve-re/tim<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn("SerpApi", self.client.get("/rieng-tu").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
