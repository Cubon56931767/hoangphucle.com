"""Bản đồ khách ghé thăm (/khach-ghe-tham, khach_ghe_tham.py). Tra IP bằng hàm giả, không có file DB-IP thật."""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ip_nguon
import khach_ghe_tham
from test_app import SiteTestCase, run_sql, site

NOW = datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc)
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
PLACES = {
    "203.0.113.1": {"country_code": "VN", "country": "Vietnam", "region": "Hanoi", "city": "Hanoi",
                    "lat": 21.03, "lon": 105.85},
    "203.0.113.2": {"country_code": "VN", "country": "Vietnam", "region": "Ho Chi Minh", "city": "Ho Chi Minh City",
                    "lat": 10.82, "lon": 106.63},
    "203.0.113.3": {"country_code": "JP", "country": "Japan", "region": "Tokyo", "city": "Tokyo",
                    "lat": 35.69, "lon": 139.69},
    "203.0.113.4": {"country_code": "XX"},  # Nước lạ.
    "203.0.113.5": {"country_code": "FR", "country": "France", "region": "", "city": "Nowhere Village",
                    "lat": 47.123, "lon": 2.456},
    "10.0.0.8": {"private": True},
}


def fake_lookup(ip):
    if ip.startswith("198.51.100."):
        return dict(PLACES["203.0.113.1"])
    return dict(PLACES.get(ip, {}))


def rows(*items):
    """(ip, giờ trước NOW) thành dòng như visitor_rows trả về."""
    return [(ip, (NOW - timedelta(hours=hours)).isoformat(timespec="seconds")) for ip, hours in items]


class BucketTests(unittest.TestCase):
    def test_buckets_never_show_small_exact_counts(self):
        self.assertIsNone(khach_ghe_tham.bucket(0))
        self.assertEqual([khach_ghe_tham.bucket(n)["label"] for n in (1, 2, 3, 9, 10, 500)],
                         ["1-2", "1-2", "3-9", "3-9", "10+", "10+"])
        self.assertEqual([khach_ghe_tham.bucket(n)["level"] for n in (1, 5, 12)], [1, 2, 3])
        self.assertEqual([khach_ghe_tham.count_text(n) for n in (0, 1, 4, 10, 1234)], ["0", "1-2", "3-9", "10", "1.234"])


class AggregateTests(unittest.TestCase):
    def setUp(self):
        khach_ghe_tham.resolve.cache_clear()

    def test_city_and_country_counts(self):
        visits = rows(("203.0.113.1", 1), ("203.0.113.2", 30), ("203.0.113.3", 2), ("203.0.113.4", 3),
                      ("10.0.0.8", 1), *[(f"198.51.100.{n}", 50) for n in range(12)])
        cities, countries, totals = khach_ghe_tham.aggregate(visits, fake_lookup, NOW)
        names = {item["name"]: item for item in cities.values()}
        self.assertEqual(names["Hà Nội"]["day"], 1)
        self.assertEqual(names["Hà Nội"]["week"], 13)
        self.assertEqual(names["TP. Hồ Chí Minh"]["day"], 0)
        self.assertEqual(names["Tokyo"]["country"], "Nhật Bản")
        self.assertEqual(countries["VN"]["week"], 14)
        self.assertEqual(totals, {"day": 3, "week": 16, "unknown_day": 1, "unknown_week": 1})

    def test_unknown_city_keeps_only_city_level_rounded_position(self):
        place = khach_ghe_tham.resolve("FR", "Nowhere Village", "", 47.123, 2.456)
        self.assertEqual((place["lat"], place["lon"]), (47.1, 2.5))
        self.assertIsNone(khach_ghe_tham.resolve("FR", "", "", None, None))

    def test_view_has_no_ip_and_no_small_exact_counts(self):
        visits = rows(("203.0.113.1", 1), ("203.0.113.2", 2), ("203.0.113.3", 26),
                      *[(f"198.51.100.{n}", 3) for n in range(4)])
        view = khach_ghe_tham.build(visits, fake_lookup, NOW, True)
        dumped = json.dumps(view, default=str, ensure_ascii=False)
        self.assertNotRegex(dumped, r"\d+\.\d+\.\d+\.\d+")
        self.assertNotRegex(dumped, r'"(day|week)": \d')
        self.assertEqual(view["today_line"], "Hôm nay có khách từ Hà Nội và TP.HCM.")
        vietnam = next(item for item in view["countries"] if item["code"] == "VN")
        self.assertEqual((vietnam["day"], vietnam["week"]), ("3-9", "3-9"))
        self.assertEqual([item["group"] for item in view["places_today"]], ["3-9", "1-2"])
        kinds = {dot["label"].split(" (")[0]: dot["kind"] for dot in view["dots"]}
        self.assertEqual(kinds["Tokyo"], "bd-cham-tuan")
        self.assertEqual(kinds["Hà Nội"], "bd-cham-hom-nay")

    def test_today_line_shortens_long_lists(self):
        cities = [{"name": f"Nơi {n}", "day": n + 1} for n in range(8)]
        self.assertEqual(khach_ghe_tham.today_line(cities),
                         "Hôm nay có khách từ Nơi 7, Nơi 6, Nơi 5, Nơi 4, Nơi 3 và 3 nơi khác.")
        self.assertIn("chưa thấy khách", khach_ghe_tham.today_line([]))


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM visits")
        khach_ghe_tham.clear()
        khach_ghe_tham.resolve.cache_clear()
        self.addCleanup(khach_ghe_tham.clear)
        self.addCleanup(run_sql, "DELETE FROM visits")
        # Mở trang trong test không ghi nhật ký (máy của chủ trang), để chỉ đo việc tra IP của bản đồ.
        self.client.set_cookie(site.OWNER_COOKIE, "1")
        self.lookup = mock.patch.object(ip_nguon, "lookup", side_effect=fake_lookup)
        self.lookup_mock = self.lookup.start()
        self.addCleanup(self.lookup.stop)
        status = mock.patch.object(ip_nguon, "status", return_value={"city": "2026-11", "asn": "2026-11",
                                                                    "ready": True, "library": True})
        status.start()
        self.addCleanup(status.stop)

    def add_visit(self, ip, hours, path="/"):
        stamp = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
        run_sql("INSERT INTO visits (at, ip, path, referrer, device, nguoi) VALUES (?, ?, ?, '', 'Mac · Safari', 1)",
                stamp, ip, path)

    def test_page_shows_cities_without_ips(self):
        self.add_visit("203.0.113.1", 1)
        self.add_visit("203.0.113.3", 2)
        self.add_visit("203.0.113.2", 60)
        self.add_visit("203.0.113.9", 1, path="/admin/thong-ke")  # Trang quản trị: không tính.
        self.add_visit("203.0.113.5", 24 * 8)  # Quá 7 ngày.
        response = self.client.get("/khach-ghe-tham")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Khách ghé thăm", "Hôm nay có khách từ", "Hà Nội", "Tokyo", "Nhật Bản", "1-2",
                     'href="https://db-ip.com">IP Geolocation by DB-IP</a>', "chỉ gần đúng", 'class="bd-svg"',
                     "Quần đảo Hoàng Sa", "Quần đảo Trường Sa", "ban-do.js"):
            self.assertIn(text, html)
        self.assertNotIn("203.0.113", html)
        self.assertNotIn("Pháp", html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("—", html)
        # Hôm nay có Hà Nội (ở cả hai khung) và Tokyo (chỉ ở khung thế giới).
        self.assertEqual(html.count("bd-cham-hom-nay"), 3)
        looked_up = {call.args[0] for call in self.lookup_mock.call_args_list}
        self.assertNotIn("203.0.113.9", looked_up)

    def test_aggregate_is_cached_for_ten_minutes(self):
        self.add_visit("203.0.113.1", 1)
        self.client.get("/khach-ghe-tham")
        calls = self.lookup_mock.call_count
        self.add_visit("203.0.113.3", 1)
        html = self.client.get("/khach-ghe-tham").get_data(as_text=True)
        self.assertEqual(self.lookup_mock.call_count, calls)
        self.assertNotIn("Tokyo (", html)
        with mock.patch.object(khach_ghe_tham.time, "monotonic", return_value=khach_ghe_tham.time.monotonic() + 601):
            html = self.client.get("/khach-ghe-tham").get_data(as_text=True)
        self.assertIn("Tokyo (Nhật Bản)", html)

    def test_without_geoip_file_the_map_is_empty_with_a_note(self):
        self.add_visit("203.0.113.1", 1)
        with mock.patch.object(ip_nguon, "status", return_value={"city": "", "asn": "", "ready": False, "library": True}):
            html = self.client.get("/khach-ghe-tham").get_data(as_text=True)
        self.assertIn("Bản đồ đang trống", html)
        self.assertNotIn("bd-cham ", html)
        self.lookup_mock.assert_not_called()

    def test_curl_gets_text(self):
        self.add_visit("203.0.113.1", 1)
        response = self.client.get("/khach-ghe-tham", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertIn("User-Agent", response.headers.get("Vary", ""))
        body = response.get_data(as_text=True)
        self.assertIn("Hôm nay có khách từ Hà Nội.", body)
        self.assertIn("Việt Nam", body)
        self.assertIn("IP Geolocation by DB-IP", body)
        self.assertNotIn("203.0.113", body)

    def test_listed_everywhere(self):
        self.assertIn('href="/khach-ghe-tham"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/khach-ghe-tham"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/khach-ghe-tham<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn("curl hoangphucle.com/khach-ghe-tham", self.client.get("/", headers=CURL).get_data(as_text=True))
        home = self.client.get("/").get_data(as_text=True)
        self.assertRegex(home, r'<summary>Trang này</summary>\s*<ul>.*href="/khach-ghe-tham">Khách ghé thăm</a>')

    def test_privacy_page_explains_the_map(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("Bản đồ khách ghé thăm", html)
        self.assertIn("không bao giờ hiện IP", html)
        self.assertIn("gần đúng", html)

    def test_lookup_returns_city_coordinates(self):
        class Reader:
            def get(self, ip):
                return {"country": {"iso_code": "VN", "names": {"en": "Vietnam"}}, "city": {"names": {"en": "Hanoi"}},
                        "location": {"latitude": 21.0245123, "longitude": 105.8411999}}

        with mock.patch.object(ip_nguon, "_reader", side_effect=lambda kind: Reader() if kind == "city" else None):
            ip_nguon._lookup.cache_clear()
            found = ip_nguon._lookup("203.0.113.77", 99)
        ip_nguon._lookup.cache_clear()
        self.assertEqual((found["lat"], found["lon"]), (21.02, 105.84))
        self.assertEqual(ip_nguon._place({"latitude": "x", "longitude": 1}), {})
        self.assertEqual(ip_nguon._place({"latitude": 91, "longitude": 1}), {})


if __name__ == "__main__":
    unittest.main()
