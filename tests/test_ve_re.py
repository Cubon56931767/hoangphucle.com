"""Vé máy bay rẻ (/ve-re, ve_re.py): dựng trang từ giá giả. Không gọi mạng.

san_ve.py và san_bay.py do phần khác viết, nên ở đây luôn thay bằng module giả (mock.patch.dict(sys.modules)).
"""
import re
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import ve_re
from test_app import SiteTestCase, patch_site

TODAY = date(2026, 11, 16)
NOW = datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc)
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
CITY = {"HAN": "Hà Nội", "SGN": "TP. Hồ Chí Minh", "DAD": "Đà Nẵng", "PQC": "Phú Quốc", "DLI": "Đà Lạt",
        "CXR": "Nha Trang", "BKK": "Bangkok", "SIN": "Singapore", "ICN": "Seoul", "XYZ": "Thành phố lạ"}
AIRLINES = {"VJ": "Vietjet Air", "VN": "Vietnam Airlines", "FD": "Thai AirAsia"}


def offer(dest, day, price, origin="SGN", **extra):
    found = extra.pop("found_at", "2026-11-16T03:00:00Z")
    row = {"origin": origin, "destination": dest, "depart": day, "return": None, "price": price, "currency": "vnd",
           "airline": "VJ", "airline_name": "Vietjet Air", "flight_number": 123, "transfers": 0, "duration_min": 130,
           "found_at": found, "link": f"/search/{origin}{dest}", "source": "travelpayouts"}
    row.update(extra)
    return row


POPULAR = [
    offer("HAN", "2026-11-20", 890_000),
    offer("HAN", "2026-11-22", 950_000),  # Cùng nơi đến, đắt hơn: bỏ.
    offer("PQC", "2026-11-25", 650_000, airline="VN", airline_name="", transfers=0),
    offer("DLI", "2026-11-18", 480_000, found_at="2026-11-10T01:00:00Z"),
    offer("BKK", "2026-11-28", 1_900_000, airline="FD", airline_name="Thai AirAsia", transfers=1),
    offer("SIN", "2026-11-19", 2_100_000),
    offer("SGN", "2026-11-19", 100_000),  # Nơi đến trùng nơi đi.
    offer("PQC", "2026-11-19", 300_000, origin="HAN"),  # Nơi đi khác.
    offer("CXR", "2026-11-10", 200_000),  # Ngày bay đã qua.
    offer("DAD", "2026-11-21", -5),  # Giá lạ.
    offer("ICN", "2026-11-21", 99, currency="usd"),  # Không phải đồng.
    "không phải chuyến bay",
]


def daily(dest="PQC", prices=None, origin="SGN"):
    prices = prices or {17: 760_000, 18: 700_000, 19: 820_000, 20: 905_000, 21: 980_000, 25: 650_000, 26: 1_200_000,
                        27: 990_000}
    return [offer(dest, f"2026-11-{day:02d}", price, origin=origin) for day, price in prices.items()]


def engine(popular=POPULAR, days=None, enabled=True, marker=True, broken=False, link=None):
    """(san_ve, san_bay) giả. calls ghi lại mọi lần hỏi giá."""
    calls = []
    san_ve = types.ModuleType("san_ve")

    def fail(*args, **kwargs):
        raise RuntimeError("hỏng")

    def popular_from(origin, month=None, limit=30):
        calls.append(("popular_from", origin, month, limit))
        return list(popular)

    def cheapest(origin, destination, depart_from, depart_to, return_from=None, return_to=None, max_transfers=None,
                 limit=20):
        calls.append(("cheapest", origin, destination, depart_from, depart_to))
        found = days if days is not None else daily(destination, origin=origin)
        return [row for row in found if row["destination"] == destination]

    def booking_link(item):
        if link is not None:
            return link
        return f"https://www.aviasales.com/search/{item['origin']}{item['destination']}1" + ("?marker=777" if marker else "")

    san_ve.enabled = fail if broken == "enabled" else (lambda: enabled)
    san_ve.popular_from = fail if broken else popular_from
    san_ve.cheapest = fail if broken else cheapest
    san_ve.booking_link = fail if broken else booking_link
    san_ve.calls = calls
    san_bay = types.ModuleType("san_bay")
    san_bay.thanh_pho = lambda code: CITY.get(code, code)
    san_bay.ten = lambda code: f"{CITY.get(code, code)} ({code})"
    san_bay.hang_bay = lambda code: AIRLINES.get(code, code)
    san_bay.VIET_NAM = ["HAN", "SGN", "DAD", "PQC", "DLI", "CXR"]
    return san_ve, san_bay


def build(args=None, **options):
    modules = engine(**options)
    return ve_re.page(args or {}, TODAY, NOW, modules), modules[0].calls


class ViewTests(unittest.TestCase):
    def test_domestic_and_international_split_with_cheapest_per_place(self):
        view, calls = build({"tu": "SGN"})
        self.assertTrue(view["enabled"])
        self.assertTrue(view["ready"])
        self.assertEqual([item["code"] for item in view["domestic"]], ["DLI", "PQC", "HAN"])
        self.assertEqual([item["code"] for item in view["international"]], ["BKK", "SIN"])
        han = view["domestic"][2]
        self.assertEqual((han["price_text"], han["depart_text"], han["city"]), ("890.000 đ", "T6 20/11", "Hà Nội"))
        self.assertEqual((han["airline"], han["airline_name"], han["stops"], han["flight"]), ("VJ", "Vietjet Air", "Bay thẳng", "VJ123"))
        self.assertEqual(han["duration"], "2 giờ 10 phút")
        self.assertEqual(han["seen"], "2 giờ trước")
        self.assertFalse(han["stale"])
        # Hãng không có tên trong Offer thì hỏi san_bay.hang_bay().
        self.assertEqual(view["domestic"][1]["airline_name"], "Vietnam Airlines")
        self.assertTrue(view["domestic"][0]["stale"])  # Giá thấy từ 10/11, quá 72 giờ.
        bkk, sin = view["international"]
        self.assertEqual((bkk["country"], bkk["stops"]), ("Thái Lan", "1 điểm dừng"))
        self.assertEqual(sin["country"], "")  # Tên nước trùng tên thành phố.
        self.assertEqual(han["calendar_href"], "?tu=SGN&thang=2026-11&den=HAN#lich-gia")
        self.assertIn(("popular_from", "SGN", "2026-11", ve_re.POPULAR_LIMIT), calls)

    def test_international_keeps_the_15_cheapest(self):
        places = [f"X{chr(65 + index)}{chr(65 + index)}" for index in range(20)]
        popular = [offer(code, "2026-11-20", 3_000_000 - index * 10_000) for index, code in enumerate(places)]
        view, _ = build(popular=popular)
        self.assertEqual(len(view["international"]), 15)
        self.assertEqual(view["international"][0]["code"], places[-1])
        self.assertEqual(view["international"][-1]["price"], 3_000_000 - 5 * 10_000)
        self.assertEqual(view["domestic"], [])

    def test_server_side_sorting(self):
        by_date, _ = build({"xep": "ngay"})
        self.assertEqual([item["code"] for item in by_date["domestic"]], ["DLI", "HAN", "PQC"])
        by_name, _ = build({"xep": "ten"})
        self.assertEqual([item["city"] for item in by_name["domestic"]], ["Đà Lạt", "Hà Nội", "Phú Quốc"])
        odd, _ = build({"xep": "../../etc"})
        self.assertEqual(odd["sort"], "gia")
        self.assertEqual([item["key"] for item in by_date["sorts"] if item["current"]], ["ngay"])
        # Link đổi cách xếp giữ nơi đi, tháng; kiểu mặc định thì không ghi vào link.
        self.assertEqual(by_date["sorts"][0]["href"], "?tu=SGN&thang=2026-11#noi-dia")

    def test_calendar_grid_levels_and_cheapest_day(self):
        view, calls = build({"den": "PQC"})
        self.assertIn(("cheapest", "SGN", "PQC", "2026-11-16", "2026-11-30"), calls)
        cal = view["calendar"]
        self.assertEqual(view["dest"], "PQC")
        self.assertFalse(view["dest_auto"])
        self.assertTrue(all(len(week) == 7 for week in cal["weeks"]))
        cells = {cell["iso"]: cell for week in cal["weeks"] for cell in week if cell["in_month"]}
        self.assertEqual(len(cells), 30)
        self.assertEqual(cal["weeks"][0][0]["in_month"], False)  # 01/11/2026 là Chủ nhật.
        self.assertTrue(cells["2026-11-01"]["past"])
        self.assertEqual(cells["2026-11-01"]["label"], "Chủ nhật 01/11: đã qua")
        self.assertEqual(cells["2026-11-22"]["label"], "Chủ nhật 22/11: chưa có giá")
        self.assertTrue(cells["2026-11-16"]["today"])
        best = cells["2026-11-25"]
        self.assertTrue(best["best"])
        self.assertEqual((best["level"], best["price_short"]), (1, "650k"))
        self.assertEqual(best["label"], "Thứ Tư 25/11: 650.000 đ, rẻ nhất tháng")
        self.assertTrue(best["link"].startswith("https://www.aviasales.com/"))
        self.assertEqual([cell["iso"] for cell in cells.values() if cell["best"]], ["2026-11-25"])
        # 8 ngày có giá, 4 mức: mỗi mức 2 ngày, theo thứ hạng giá.
        levels = {iso[-2:]: cell["level"] for iso, cell in cells.items() if cell["level"]}
        self.assertEqual(levels, {"25": 1, "18": 1, "17": 2, "19": 2, "20": 3, "21": 3, "27": 4, "26": 4})
        self.assertEqual(cells["2026-11-26"]["price_short"], "1,2tr")
        self.assertEqual([item["name"] for item in cal["legend"]], ["Rẻ", "Khá rẻ", "Khá đắt", "Đắt"])
        self.assertEqual(cal["legend"][0]["span"], "650.000 đ đến 700.000 đ")
        self.assertEqual(cal["lowest"], "650.000 đ")
        self.assertEqual([item["depart_iso"][-2:] for item in cal["top"]], ["25", "18", "17", "19", "20"])

    def test_calendar_keeps_cheapest_offer_of_each_day(self):
        days = daily(prices={20: 900_000}) + daily(prices={20: 800_000}) + daily(prices={20: 850_000})
        view, _ = build({"den": "PQC"}, days=days)
        cell = next(cell for week in view["calendar"]["weeks"] for cell in week if cell["iso"] == "2026-11-20")
        self.assertEqual((cell["price_text"], cell["level"], cell["best"]), ("800.000 đ", 1, True))
        self.assertEqual(view["calendar"]["legend"], [{"level": 1, "name": "Rẻ", "span": "800.000 đ"}])

    def test_levels_split_by_rank(self):
        self.assertEqual(ve_re.levels([500]), {500: 0})
        self.assertEqual(ve_re.levels([500, 900]), {500: 0, 900: 2})
        self.assertEqual(ve_re.levels([5, 1, 3]), {1: 0, 3: 1, 5: 2})
        # Một ngày đắt bất thường chỉ lấy một mức, không kéo mọi ngày khác về cùng màu.
        spread = ve_re.levels([100, 110, 120, 130, 140, 150, 160, 9_000])
        self.assertEqual(sorted(spread.values()), [0, 0, 1, 1, 2, 2, 3, 3])
        self.assertEqual(ve_re.levels([]), {})

    def test_future_month_asks_the_whole_month_and_crosses_the_year(self):
        view, calls = build({"thang": "2027-01", "den": "PQC", "tu": "han"},
                            days=daily(prices={5: 1_000_000}, origin="HAN"))
        self.assertEqual(view["origin"], "HAN")
        self.assertIn(("cheapest", "HAN", "PQC", "2027-01-01", "2027-01-31"), calls)
        self.assertIn(("popular_from", "HAN", "2027-01", ve_re.POPULAR_LIMIT), calls)
        self.assertEqual(view["month"]["label"], "Tháng 1/2027")
        options = ve_re.month_options(date(2026, 12, 5))
        self.assertEqual([item["value"] for item in options], ["2026-12", "2027-01", "2027-02", "2027-03"])
        self.assertEqual([item["label"] for item in options], ["Tháng 12", "Tháng 1/2027", "Tháng 2/2027", "Tháng 3/2027"])
        self.assertEqual(ve_re.month_days("2027-02"), (date(2027, 2, 1), date(2027, 2, 28)))
        self.assertEqual(ve_re.month_days("2028-02")[1], date(2028, 2, 29))
        self.assertEqual(ve_re.month_days("2026-12")[1], date(2026, 12, 31))

    def test_relative_times(self):
        found = ve_re.parse_found("2026-11-16T03:00:00Z")
        self.assertEqual(found, datetime(2026, 11, 16, 3, 0, tzinfo=timezone.utc))
        self.assertEqual(ve_re.parse_found("2026-11-16T03:00:00"), found)  # Không ghi múi giờ: coi là UTC.
        for bad in (None, "", "hôm qua", 12345):
            self.assertIsNone(ve_re.parse_found(bad))
        self.assertEqual(ve_re.relative(NOW - timedelta(seconds=20), NOW), "vừa xong")
        self.assertEqual(ve_re.relative(NOW + timedelta(minutes=3), NOW), "vừa xong")  # Đồng hồ lệch.
        self.assertEqual(ve_re.relative(NOW - timedelta(minutes=5), NOW), "5 phút trước")
        self.assertEqual(ve_re.relative(NOW - timedelta(hours=3, minutes=50), NOW), "3 giờ trước")
        self.assertEqual(ve_re.relative(NOW - timedelta(days=2, hours=1), NOW), "2 ngày trước")
        self.assertEqual(ve_re.relative(datetime(2026, 9, 30, 20, 0, tzinfo=timezone.utc), NOW), "01/10/2026")

    def test_numbers_and_words(self):
        self.assertEqual(ve_re.money(1_250_000), "1.250.000 đ")
        self.assertEqual([ve_re.short_price(price) for price in (890_000, 999_600, 1_250_000, 2_000_000, 1_900_000)],
                         ["890k", "1tr", "1,25tr", "2tr", "1,9tr"])
        self.assertEqual([ve_re.stops_text(value) for value in (None, 0, 1, 2)],
                         ["", "Bay thẳng", "1 điểm dừng", "2 điểm dừng"])
        self.assertEqual([ve_re.duration_text(value) for value in (None, 45, 60, 135)],
                         ["", "45 phút", "1 giờ", "2 giờ 15 phút"])

    def test_disclosure_only_when_links_carry_a_marker(self):
        self.assertTrue(build(marker=True)[0]["affiliate"])
        self.assertFalse(build(marker=False)[0]["affiliate"])
        self.assertTrue(ve_re.has_marker("https://www.aviasales.com/search/SGN1?marker=777"))
        self.assertFalse(ve_re.has_marker("https://www.aviasales.com/search/SGN1"))
        self.assertFalse(ve_re.has_marker(None))

    def test_only_https_booking_links(self):
        for bad in ("javascript:alert(1)", "http://aviasales.com/x", "https://a b", "https://x\n", 42):
            view, _ = build(link=bad)
            self.assertEqual({item["link"] for item in view["domestic"]}, {""}, bad)
        view, _ = build(link="https://www.aviasales.com/search/X?marker=1")
        self.assertTrue(view["affiliate"])

    def test_odd_params_fall_back_safely(self):
        choice = ve_re.choose({"tu": "XXX", "thang": "1999-01", "den": "<script>", "xep": "zz"}, TODAY)
        self.assertEqual((choice["origin"], choice["month"], choice["dest"], choice["sort"]), ("SGN", "2026-11", "", "gia"))
        self.assertTrue(choice["asked"])
        self.assertEqual(ve_re.choose({"tu": " dad ", "den": "pqc"}, TODAY)["origin"], "DAD")
        self.assertEqual(ve_re.choose({"tu": "DAD", "den": "pqc"}, TODAY)["dest"], "PQC")
        self.assertEqual(ve_re.choose({"tu": "HAN", "den": "HAN"}, TODAY)["dest"], "")
        self.assertEqual(ve_re.choose({"tu": "H" * 5000}, TODAY)["origin"], "SGN")
        self.assertEqual(ve_re.choose({"thang": "2027-03"}, TODAY)["month"], "2026-11")  # Quá 4 tháng.
        self.assertEqual(ve_re.choose(None, TODAY)["origin"], "SGN")

    def test_unknown_destination_falls_back_to_cheapest_route(self):
        view, calls = build({"den": "ZZZ"})
        self.assertTrue(view["dest_missing"])
        self.assertEqual((view["dest"], view["dest_auto"]), ("DLI", True))
        self.assertNotIn("ZZZ", str(calls))
        bad, _ = build({"den": "<b>"})
        self.assertTrue(bad["dest_missing"])
        # Sân bay trong nước chưa có trong danh sách phổ biến vẫn xem lịch được.
        inland, calls = build({"den": "CXR"})
        self.assertEqual((inland["dest"], inland["dest_missing"]), ("CXR", False))
        self.assertIn(("cheapest", "SGN", "CXR", "2026-11-16", "2026-11-30"), calls)
        self.assertIn({"code": "CXR", "label": "Nha Trang (CXR)"}, inland["destinations"])

    def test_empty_states(self):
        disabled, calls = build(enabled=False)
        self.assertEqual((disabled["enabled"], disabled["ready"], calls), (False, False, []))
        empty, _ = build(popular=[], days=[])
        self.assertEqual((empty["enabled"], empty["ready"], empty["calendar"]), (True, False, None))
        broken, _ = build(broken=True)
        self.assertEqual((broken["enabled"], broken["ready"], broken["domestic"]), (True, False, []))
        sick, _ = build(broken="enabled")
        self.assertFalse(sick["enabled"])
        odd, _ = build(popular="không phải danh sách")
        self.assertFalse(odd["ready"])
        quiet, _ = build(popular=[], days=daily())
        self.assertFalse(quiet["ready"])  # Không có chặng nào thì không biết hỏi lịch chặng nào.
        lone, _ = build({"den": "PQC"}, popular=[])
        self.assertTrue(lone["ready"])

    def test_engine_missing_or_switched_off(self):
        with mock.patch.dict(sys.modules, {"san_ve": None, "san_bay": None}):
            self.assertEqual(ve_re.engine(), (None, None))
            self.assertFalse(ve_re.available())
            self.assertFalse(ve_re.page({}, TODAY, NOW)["enabled"])
        san_ve, san_bay = engine(enabled=False)
        with mock.patch.dict(sys.modules, {"san_ve": san_ve, "san_bay": san_bay}):
            self.assertFalse(ve_re.available())
        san_ve, san_bay = engine()
        with mock.patch.dict(sys.modules, {"san_ve": san_ve, "san_bay": san_bay}):
            self.assertTrue(ve_re.available())

    def test_curl_text(self):
        view, _ = build({"den": "PQC"})
        text = ve_re.text(ve_re.ban_chu.Pen("Wget/1.21"), view)
        for part in ("Vé máy bay rẻ từ TP.HCM, tháng 11/2026", "Nội địa", "Quốc tế", "Bangkok, Thái Lan", "890.000 đ",
                     "Ngày rẻ nhất TP.HCM đi Phú Quốc", "Thứ Tư, 25/11/2026: 650.000 đ", "hoa hồng nhỏ",
                     "curl 'hoangphucle.com/ve-re?tu=HAN'"):
            self.assertIn(part, text)
        self.assertNotIn("\x1b", text)
        self.assertTrue(all(len(line) <= 90 for line in text.splitlines()))
        off = ve_re.text(ve_re.ban_chu.Pen(""), build(enabled=False)[0])
        self.assertIn("Mục này đang được chuẩn bị", off)
        self.assertNotIn("hoa hồng", off)


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch_site("today_vn", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def use(self, **options):
        san_ve, san_bay = engine(**options)
        patcher = mock.patch.dict(sys.modules, {"san_ve": san_ve, "san_bay": san_bay})
        patcher.start()
        self.addCleanup(patcher.stop)
        return san_ve

    def test_page_shows_three_sections_and_safe_links(self):
        self.use()
        response = self.client.get("/ve-re?tu=SGN&den=PQC")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Vé máy bay rẻ", 'id="noi-dia"', 'id="quoc-te"', 'id="lich-gia"', "890.000 đ", "650.000 đ",
                     "Hà Nội", "Thái Lan", "Bay thẳng", "1 điểm dừng", "Cập nhật", "Xem và đặt vé",
                     'rel="nofollow sponsored noopener" target="_blank"', 'class="ve-o ve-muc-1 ve-o-re-nhat"',
                     "Rẻ nhất tháng".lower(), "Travelpayouts", "không phải lời khuyên",
                     "Link đặt vé có thể mang lại hoa hồng nhỏ cho trang, bạn không phải trả thêm.",
                     'href="/ve-re?tu=HAN&amp;thang=2026-11"', 'aria-current="page">TP.HCM',
                     '<option value="PQC" selected>'):
            self.assertIn(text, html)
        self.assertNotIn("Mục này đang được chuẩn bị", html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("\u2014", html)
        # Link ra ngoài nào cũng là trang đặt vé, có đủ rel.
        for tag in re.findall(r'<a [^>]*href="https://www\.aviasales[^>]*>', html):
            self.assertIn('rel="nofollow sponsored noopener"', tag)
        self.assertNotIn("X-Robots-Tag", response.headers)

    def test_no_disclosure_without_marker(self):
        self.use(marker=False)
        html = self.client.get("/ve-re").get_data(as_text=True)
        self.assertIn("Xem và đặt vé", html)
        self.assertNotIn("hoa hồng", html)

    def test_disabled_page_is_friendly_and_kept_out_of_lists(self):
        self.use(enabled=False)
        response = self.client.get("/ve-re")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Mục này đang được chuẩn bị", html)
        self.assertNotIn('id="noi-dia"', html)
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotIn("/ve-re<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertNotIn('href="/ve-re"', self.client.get("/trang").get_data(as_text=True))
        self.assertNotIn('"/ve-re"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertNotIn('href="/ve-re"', self.client.get("/").get_data(as_text=True))
        self.assertNotIn("/ve-re", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_missing_engine_files_do_not_break_anything(self):
        with mock.patch.dict(sys.modules, {"san_ve": None, "san_bay": None}):
            response = self.client.get("/ve-re?tu=HAN&thang=2026-12&den=PQC")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Mục này đang được chuẩn bị", response.get_data(as_text=True))
            self.assertEqual(self.client.get("/trang").status_code, 200)

    def test_listed_everywhere_when_enabled(self):
        self.use()
        self.assertIn("https://hoangphucle.com/ve-re<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/ve-re"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/ve-re"', self.client.get("/lenh.json").get_data(as_text=True))
        home = self.client.get("/").get_data(as_text=True)
        self.assertRegex(home, r'<summary>Tài chính</summary>\s*<ul>.*href="/ve-re">Vé máy bay rẻ</a>')
        self.assertIn("curl hoangphucle.com/ve-re", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_odd_params_never_fail(self):
        self.use()
        for query in ("?tu=XXX", "?tu=", "?thang=2020-01", "?thang=abc", "?thang=2026-13", "?den=%3Cscript%3E",
                      "?den=ZZZ", "?den=SGN", "?xep=%00", "?tu=han&den=pqc&thang=2027-01&xep=ten",
                      "?tu=SGN&tu=HAN", "?den=" + "A" * 3000):
            with self.subTest(query=query):
                response = self.client.get("/ve-re" + query)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("<script>", response.get_data(as_text=True))
        self.assertIn("Chưa có giá cho nơi đến bạn chọn",
                      self.client.get("/ve-re?den=ZZZ").get_data(as_text=True))

    def test_engine_errors_never_fail(self):
        self.use(broken=True)
        response = self.client.get("/ve-re?den=PQC")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mục này đang được chuẩn bị", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/ve-re", headers=CURL).status_code, 200)

    def test_curl_gets_text(self):
        self.use()
        response = self.client.get("/ve-re?tu=HAN", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertIn("User-Agent", response.headers.get("Vary", ""))
        body = response.get_data(as_text=True)
        self.assertIn("Vé máy bay rẻ từ Hà Nội", body)
        self.assertIn("curl 'hoangphucle.com/ve-re?tu=SGN'", body)

    def test_privacy_names_the_price_source(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("Travelpayouts", html)
        self.assertIn("chỉ gửi nơi đi, nơi đến và ngày bay", html)


if __name__ == "__main__":
    unittest.main()
