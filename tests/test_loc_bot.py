"""Lọc bot (loc_bot.py): chấm từng lượt, chỉ đếm khi trang chạy JavaScript, trang Thống kê lọc và chia trang."""
import re
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import ip_nguon
import loc_bot
from test_app import IP, SiteTestCase, run_sql, site
import viec_nen

CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0 Safari/537.36"
HEADERS = {"Accept-Language": "vi-VN,vi;q=0.9"}
TENCENT = {"asn": 132203, "network": "Shenzhen Tencent Computer Systems Company Limited"}
FPT = {"asn": 18403, "network": "FPT Telecom Company"}
RELAY = {"asn": 36183, "network": "Akamai Technologies, Inc."}


class ReasonTests(unittest.TestCase):
    def test_each_layer(self):
        self.assertEqual(loc_bot.reason("curl/8.7.1", HEADERS, FPT, "/"), "ten")
        self.assertEqual(loc_bot.reason("", HEADERS, FPT, "/"), "ten")
        self.assertEqual(loc_bot.reason(CHROME, HEADERS, FPT, "/wp-login.php"), "do-tim")
        self.assertEqual(loc_bot.reason(CHROME, HEADERS, TENCENT, "/"), "may-chu")
        self.assertEqual(loc_bot.reason(CHROME, {}, FPT, "/"), "thieu-ngon-ngu")
        self.assertEqual(loc_bot.reason(CHROME, HEADERS, FPT, "/"), "")

    def test_private_relay_and_warp_are_people(self):
        self.assertFalse(loc_bot.cloud_network(RELAY))
        self.assertFalse(loc_bot.cloud_network({"asn": 13335, "network": "Cloudflare, Inc."}))
        self.assertTrue(loc_bot.cloud_network({"asn": 16509, "network": "Amazon.com, Inc."}))
        self.assertTrue(loc_bot.cloud_network({"asn": 999999, "network": "Some VPS Hosting Ltd"}))
        self.assertFalse(loc_bot.cloud_network({}))

    def test_vietnam_day_of_a_utc_stamp(self):
        self.assertEqual(loc_bot.vn_day("2026-11-16T18:30:00+00:00"), "2026-11-17")


class CountingTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM visits")
        run_sql("DELETE FROM page_views")

    def views(self):
        return dict(run_sql("SELECT path, views FROM page_views"))

    def test_view_counts_only_after_javascript_reports_and_only_once(self):
        headers = {"CF-Connecting-IP": IP, "User-Agent": CHROME}
        self.client.get("/vuon", headers=headers)
        self.assertEqual(self.views(), {})
        for _ in range(3):  # Nhịp báo 20 giây một lần: chỉ lần đầu xác nhận.
            self.client.get("/hien-dien.json?o=/vuon", headers=headers)
        self.assertEqual(self.views(), {"/vuon": 1})
        self.assertEqual(run_sql("SELECT ly_do, nguoi FROM visits"), [("", 1)])

    def test_mark_in_the_page_matches_when_the_ping_comes_from_another_ip(self):
        # Chrome hay mở trang qua HTTP/2 bằng IPv6 rồi gửi nhịp qua HTTP/3 bằng IPv4.
        page = self.client.get("/vuon", headers={"CF-Connecting-IP": "2001:db8::7", "User-Agent": CHROME})
        mark = re.search(r'data-presence-ma="([^"]+)"', page.get_data(as_text=True)).group(1)
        other = {"CF-Connecting-IP": "198.51.100.77", "User-Agent": CHROME}
        self.client.get("/hien-dien.json?o=/vuon", headers=other)
        self.assertEqual(self.views(), {})
        self.client.get("/hien-dien.json", query_string={"o": "/vuon", "m": mark}, headers=other)
        self.client.get("/hien-dien.json", query_string={"o": "/vuon", "m": mark}, headers=other)
        self.assertEqual(self.views(), {"/vuon": 1})
        self.assertEqual(run_sql("SELECT ma, nguoi FROM visits"), [(mark, 1)])

    def test_each_page_load_has_its_own_mark(self):
        headers = {"CF-Connecting-IP": IP, "User-Agent": CHROME}
        marks = [re.search(r'data-presence-ma="([^"]+)"', self.client.get("/vuon", headers=headers).get_data(as_text=True))
                 .group(1) for _ in range(2)]
        self.assertNotEqual(marks[0], marks[1])
        self.client.get("/hien-dien.json", query_string={"o": "/vuon", "m": marks[0]}, headers=headers)
        self.assertEqual(run_sql("SELECT ma FROM visits WHERE nguoi = 1"), [(marks[0],)])

    def test_slide_page_carries_a_mark_for_its_ping(self):
        html = open(site.BASE_DIR / "templates" / "trinh_chieu.html", encoding="utf-8").read()
        self.assertIn('data-ma="{{ visit_mark() }}"', html)
        script = open(site.BASE_DIR / "static" / "trinh-chieu.js", encoding="utf-8").read()
        self.assertIn("document.currentScript", script)
        self.assertIn('"&m=" + encodeURIComponent(mark)', script)

    def test_accented_path_from_location_pathname_is_matched(self):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        run_sql("INSERT INTO visits (at, ip, path) VALUES (?, ?, '/vườn')", now, IP)
        # Trình duyệt gửi location.pathname, chữ có dấu ở dạng %C6%B0...
        self.client.get("/hien-dien.json", query_string={"o": "/v%C6%B0%E1%BB%9Dn"},
                        headers={"CF-Connecting-IP": IP, "User-Agent": CHROME})
        self.assertEqual(run_sql("SELECT nguoi FROM visits"), [(1,)])
        self.assertEqual(self.views(), {"/vườn": 1})

    def test_cloud_visit_is_logged_but_never_counted(self):
        headers = {"CF-Connecting-IP": "203.0.113.50", "User-Agent": CHROME}
        with mock.patch.object(ip_nguon, "lookup", return_value=TENCENT):
            self.client.get("/", headers=headers)
            self.client.get("/hien-dien.json?o=/", headers=headers)
        self.assertEqual(run_sql("SELECT ly_do, nguoi FROM visits"), [("may-chu", 0)])
        self.assertEqual(self.views(), {})

    def test_missing_language_header_is_a_bot(self):
        client = site.app.test_client()
        client.get("/", headers={"CF-Connecting-IP": IP, "User-Agent": CHROME})
        client.get("/hien-dien.json?o=/", headers={"CF-Connecting-IP": IP, "User-Agent": CHROME})
        self.assertEqual(run_sql("SELECT ly_do FROM visits"), [("thieu-ngon-ngu",)])
        self.assertEqual(self.views(), {})

    def test_own_watchdog_is_not_logged(self):
        import canh_gac
        self.client.get("/", headers={"CF-Connecting-IP": IP, "User-Agent": canh_gac.USER_AGENT, "Accept": "text/html"})
        self.client.get("/", headers={"User-Agent": canh_gac.USER_AGENT, "Accept": "text/html"})
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits"), [(0,)])

    def test_summary_counts_people_unconfirmed_and_bots(self):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for why, person in (("", 1), ("", 1), ("", 0), ("may-chu", 0), ("ten", 0)):
            run_sql("INSERT INTO visits (at, ip, path, ly_do, nguoi) VALUES (?, ?, '/', ?, ?)", now, IP, why, person)
        db = viec_nen.raw_db()
        try:
            out = loc_bot.summary(db, "2000-01-01")
        finally:
            db.close()
        self.assertEqual((out["nguoi"], out["chua"], out["may"]), (2, 1, 2))
        self.assertEqual(out["ly_do"]["may-chu"], 1)


class CleanUpTests(SiteTestCase):
    def test_old_cloud_visits_are_marked_and_full_days_recounted(self):
        run_sql("DELETE FROM visits")
        run_sql("DELETE FROM page_views")
        base = datetime(2026, 11, 10, 3, 0, tzinfo=timezone.utc)
        rows = [(base, "198.51.100.1"), (base + timedelta(days=1), "198.51.100.1"),
                (base + timedelta(days=1, hours=1), "203.0.113.9"), (base + timedelta(days=1, hours=2), "198.51.100.2")]
        for at, ip in rows:
            run_sql("INSERT INTO visits (at, ip, path) VALUES (?, ?, '/')", at.isoformat(timespec="seconds"), ip)
        run_sql("INSERT INTO page_views (day, path, views) VALUES ('2026-11-11', '/', 9)")
        lookup = lambda ip: TENCENT if ip == "203.0.113.9" else FPT
        db = viec_nen.raw_db()
        try:
            with db:
                removed, days = loc_bot.clean_up(db, lookup)
        finally:
            db.close()
        self.assertEqual((removed, days), (1, 1))
        self.assertEqual(run_sql("SELECT views FROM page_views WHERE day = '2026-11-11'"), [(2,)])
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits WHERE ly_do = 'may-chu'"), [(1,)])

    def test_reason_already_given_by_the_live_site_is_kept(self):
        run_sql("DELETE FROM visits")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        run_sql("INSERT INTO visits (at, ip, path, ly_do) VALUES (?, '198.51.100.1', '/', 'thieu-ngon-ngu')", now)
        db = viec_nen.raw_db()
        try:
            with db:
                loc_bot.clean_up(db, lambda ip: FPT)
        finally:
            db.close()
        self.assertEqual(run_sql("SELECT ly_do, nguoi FROM visits"), [("thieu-ngon-ngu", 0)])

    def test_clean_up_command_runs_only_once(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "data").mkdir()
            (Path(folder) / "data" / loc_bot.DONE_MARK).write_text("2026-11-17T23:47:00+07:00\n", encoding="utf-8")
            with mock.patch.object(loc_bot, "__file__", str(Path(folder) / "loc_bot.py")), \
                    mock.patch("builtins.print"), mock.patch("sqlite3.connect") as connect:
                self.assertEqual(loc_bot.main(["loc_bot.py", "don-lai"]), 1)
            connect.assert_not_called()


class StatsPageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM visits")
        now = datetime.now(timezone.utc)
        for index in reversed(range(450)):  # Ghi theo đúng thứ tự thời gian, như ngoài đời.
            why = "may-chu" if index % 3 == 0 else ""
            run_sql("INSERT INTO visits (at, ip, path, ly_do, nguoi) VALUES (?, ?, ?, ?, ?)",
                    (now - timedelta(minutes=index)).isoformat(timespec="seconds"), f"198.51.100.{index % 200}",
                    f"/trang-{index}", why, 0 if why else 1)
        self.login()

    def test_log_is_paged_so_every_visit_can_be_seen(self):
        first = self.client.get("/admin/thong-ke").get_data(as_text=True)
        self.assertIn("Trang 1 trên 3", first)
        self.assertIn("/trang-0<", first)
        self.assertIn("Cũ hơn ›", first)
        last = self.client.get("/admin/thong-ke?trang=3").get_data(as_text=True)
        self.assertIn("/trang-449<", last)
        self.assertIn("‹ Mới hơn", last)

    def test_filter_bots_or_people(self):
        bots = self.client.get("/admin/thong-ke?loai=may").get_data(as_text=True)
        self.assertIn("150 lượt còn trong nhật ký", bots)
        self.assertNotIn("/trang-1<", bots)
        people = self.client.get("/admin/thong-ke?loai=nguoi").get_data(as_text=True)
        self.assertIn("300 lượt còn trong nhật ký", people)
        self.assertIn("Người thật và máy", people)


class VisitorMapTests(SiteTestCase):
    def test_visitor_map_only_uses_confirmed_people(self):
        import khach_ghe_tham
        run_sql("DELETE FROM visits")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        run_sql("INSERT INTO visits (at, ip, path, ly_do, nguoi) VALUES (?, '198.51.100.1', '/', '', 1)", now)
        run_sql("INSERT INTO visits (at, ip, path, ly_do, nguoi) VALUES (?, '203.0.113.9', '/', 'may-chu', 0)", now)
        db = viec_nen.raw_db()
        try:
            ips = [row[0] for row in khach_ghe_tham.visitor_rows(db, datetime.now(timezone.utc))]
        finally:
            db.close()
        self.assertEqual(ips, ["198.51.100.1"])


if __name__ == "__main__":
    unittest.main()
