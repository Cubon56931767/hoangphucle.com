"""Nhật ký truy cập, trang Thống kê và phần tra IP (ip_nguon.py). Không gọi mạng thật."""
import gzip
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import ip_nguon
from test_app import IP, SiteTestCase, run_sql, site
import viec_nen

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1"
PLACE = {"country_code": "VN", "country": "Vietnam", "region": "Ho Chi Minh", "city": "Ho Chi Minh City",
         "flag": "🇻🇳", "asn": 45899, "network": "VNPT Corp"}


class VisitLogTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM visits")

    def visit(self, path="/", ip=IP, agent=IPHONE, referrer=None, client=None):
        """Mở trang như người thật: kèm nhịp JavaScript báo "đang xem" (loc_bot.py xác nhận lượt đó)."""
        headers = {"CF-Connecting-IP": ip, "User-Agent": agent}
        if referrer:
            headers["Referer"] = referrer
        return self.seen(path, headers=headers, client=client)

    def test_page_view_is_logged_with_ip_referrer_domain_and_device(self):
        self.assertEqual(self.visit(referrer="https://www.google.com/search?q=hoang+phuc").status_code, 200)
        self.assertEqual(run_sql("SELECT ip, path, referrer, device FROM visits"),
                         [(IP, "/", "google.com", "iPhone · Safari")])

    def test_search_words_and_own_site_are_not_kept_as_referrer(self):
        self.visit(referrer="https://hoangphucle.com/doc-tin")
        self.visit(referrer="https://www.bing.com/search?q=bi+mat")
        self.assertEqual(run_sql("SELECT referrer FROM visits ORDER BY id"), [("",), ("bing.com",)])

    def test_bots_are_logged_as_bots_never_counted_and_admin_static_owner_skipped(self):
        run_sql("DELETE FROM page_views")
        self.visit(agent="Googlebot/2.1 (+http://www.google.com/bot.html)")
        self.visit(path="/static/site.js")
        self.visit(path="/admin")
        self.assertEqual(run_sql("SELECT ly_do, nguoi FROM visits"), [("ten", 0)])
        self.assertEqual(run_sql("SELECT COUNT(*) FROM page_views"), [(0,)])
        self.login()
        self.visit()
        self.client.post("/admin/logout", data={"csrf_token": self.token("/admin")})
        self.visit()  # Đã đăng xuất nhưng vẫn là máy của chủ trang (cookie khong-dem).
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits"), [(1,)])

    def test_device_summary(self):
        cases = [
            (IPHONE + " Zalo iOS", "iPhone · Zalo"),
            ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) coc_coc_browser/150.0 Chrome/144.0 Safari/537.36", "Windows · Cốc Cốc"),
            ("Mozilla/5.0 (Linux; Android 16; SM-F966B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0 Mobile Safari/537.36", "Android · Chrome"),
            ("Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Safari/605.1.15", "Mac · Safari"),
            ("", "Máy khác"),
        ]
        for agent, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(site.device_summary(agent), expected)

    def test_visits_older_than_30_days_are_erased(self):
        now = datetime.now(timezone.utc)
        for days in (31, 29):
            run_sql("INSERT INTO visits (at, ip, path) VALUES (?, ?, '/')",
                    (now - timedelta(days=days)).isoformat(timespec="seconds"), f"203.0.113.{days}")
        viec_nen.purge_old_views()
        self.assertEqual(run_sql("SELECT ip FROM visits"), [("203.0.113.29",)])

    def test_stats_page_needs_login(self):
        self.assertEqual(self.client.get("/admin/thong-ke").status_code, 302)

    def test_stats_page_shows_ip_place_and_network(self):
        self.visit(referrer="https://facebook.com/")
        self.visit(path="/doc-tin", ip="198.51.100.7", agent="Mozilla/5.0 (Windows NT 10.0) Chrome/144.0 Safari/537.36")
        self.login()
        ready = {"city": "2026-11", "asn": "2026-11", "ready": True, "library": True}
        with mock.patch.object(site.ip_nguon, "lookup", return_value=PLACE), \
                mock.patch.object(site.ip_nguon, "status", return_value=ready):
            html = self.client.get("/admin/thong-ke").get_data(as_text=True)
        for text in [IP, "198.51.100.7", "🇻🇳 Ho Chi Minh City, Vietnam", "VNPT Corp (AS45899)", "facebook.com",
                     "iPhone · Safari", "Windows · Chrome", "IP Geolocation by DB-IP", "https://db-ip.com"]:
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertRegex(html, r"<dt>Khách 30 ngày</dt><dd>2</dd>")

    def test_stats_page_says_when_lookup_files_are_missing(self):
        self.visit()
        self.login()
        html = self.client.get("/admin/thong-ke").get_data(as_text=True)
        self.assertIn(IP, html)
        self.assertIn("Chưa có file tra IP", html)
        self.assertNotIn("IP Geolocation by DB-IP", html)

    def test_one_ip_can_be_shown_and_erased(self):
        self.visit()
        self.visit(ip="198.51.100.7")
        self.login()
        html = self.client.get("/admin/thong-ke?ip=198.51.100.7").get_data(as_text=True)
        recent = html[html.index('id="gan-day"'):]
        self.assertIn("198.51.100.7", recent)
        self.assertNotIn(IP, recent)
        token = self.token("/admin")
        self.assertEqual(self.client.post("/admin/thong-ke/xoa-ip", data={"csrf_token": token, "ip": "khong-phai-ip"}).status_code, 400)
        self.client.post("/admin/thong-ke/xoa-ip", data={"csrf_token": token, "ip": "198.51.100.7"})
        self.assertEqual(run_sql("SELECT ip FROM visits"), [(IP,)])

    def test_privacy_page_tells_about_the_log(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        for text in ["nhật ký truy cập", "địa chỉ IP của bạn", "30 ngày", "DB-IP", "không gửi IP của bạn cho ai"]:
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertNotIn("không lưu địa chỉ IP", html)
        self.assertNotIn("Trang không lưu địa chỉ IP thật", html)


class IpLookupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        ip_nguon.use_dir(self.folder)
        self.addCleanup(ip_nguon.use_dir, site.DB_PATH.parent / "geoip")

    def test_without_files_lookup_is_empty(self):
        self.assertEqual(ip_nguon.lookup("8.8.8.8"), {})
        self.assertEqual(ip_nguon.lookup("192.168.1.5"), {"private": True})
        self.assertEqual(ip_nguon.lookup("khong-phai-ip"), {})
        self.assertFalse(ip_nguon.status()["ready"])

    def test_flag(self):
        self.assertEqual(ip_nguon.flag("VN"), "🇻🇳")
        self.assertEqual(ip_nguon.flag("us"), "🇺🇸")
        self.assertEqual(ip_nguon.flag(""), "")
        self.assertEqual(ip_nguon.flag("V1"), "")

    def not_found(self, kind, month):
        raise urllib.error.HTTPError("https://download.db-ip.com/", 404, "Not Found", None, None)

    def test_first_download_falls_back_to_last_month_early_in_the_month(self):
        calls = []

        def fake_fetch(kind, month):
            calls.append((kind, month))
            if month == "2026-11":
                self.not_found(kind, month)
            return True

        with mock.patch.object(ip_nguon, "fetch", side_effect=fake_fetch):
            ip_nguon.refresh(date(2026, 11, 1))
        self.assertEqual(calls, [("city", "2026-11"), ("city", "2026-10"), ("asn", "2026-11"), ("asn", "2026-10")])

    def test_keeps_old_month_until_new_one_is_out_and_skips_when_current(self):
        for kind in ip_nguon.KINDS:
            ip_nguon.file_path(kind).write_bytes(b"cu")
            ip_nguon.month_path(kind).write_text("2026-10\n", encoding="utf-8")
        with mock.patch.object(ip_nguon, "fetch", side_effect=self.not_found) as fetch:
            ip_nguon.refresh(date(2026, 11, 1))
        self.assertEqual([call.args[1] for call in fetch.call_args_list], ["2026-11", "2026-11"])
        for kind in ip_nguon.KINDS:
            ip_nguon.month_path(kind).write_text("2026-11\n", encoding="utf-8")
        with mock.patch.object(ip_nguon, "fetch") as fetch:
            ip_nguon.refresh(date(2026, 11, 20))
        fetch.assert_not_called()

    @unittest.skipIf(ip_nguon.maxminddb is None, "chưa cài maxminddb")
    def test_broken_download_never_replaces_the_working_file(self):
        ip_nguon.file_path("city").write_bytes(b"ban-dang-dung")

        def fake_download(url, target):
            self.assertEqual(url, "https://download.db-ip.com/free/dbip-city-lite-2026-11.mmdb.gz")
            Path(target).write_bytes(gzip.compress(b"khong phai file mmdb"))

        with mock.patch.object(ip_nguon, "_download", side_effect=fake_download):
            with self.assertRaises(Exception):
                ip_nguon.fetch("city", "2026-11")
        self.assertEqual(ip_nguon.file_path("city").read_bytes(), b"ban-dang-dung")
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), ["dbip-city-lite.mmdb"])


if __name__ == "__main__":
    unittest.main()
