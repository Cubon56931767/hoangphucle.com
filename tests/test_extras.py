"""Kiểm tra trạng thái máy chủ, bản chữ cho curl, sitemap, VN-Index, lọc chủ đề và lệnh trang chủ."""
import json
import re
import sqlite3
import time
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import market
import server_status
import terminal_card
from test_app import SiteTestCase, patch_site, run_sql, site
import dich_vu
import trang.chinh
import trang.khac
import viec_nen

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
BROWSER = {"User-Agent": "Mozilla/5.0 Chrome/130", "Accept": "text/html,application/xhtml+xml"}
QUOTE = {"value": "1.741,62", "change": "-0,80%", "direction": "down", "date": "30/10/2026", "spark": "▁▂█", "stamp": 0}


class ServerStatusTests(SiteTestCase):
    def test_spans_read_naturally(self):
        self.assertEqual(server_status.human_span(59), "0 phút")
        self.assertEqual(server_status.human_span(3700), "1 giờ 1 phút")
        self.assertEqual(server_status.human_span(3 * 86400 + 9 * 3600 + 5), "3 ngày 9 giờ")

    def test_snapshot_numbers_are_sane(self):
        data = server_status.snapshot()
        self.assertTrue(0 <= data["busy"] <= 100)
        self.assertTrue(0 <= data["disk"] <= 100)
        self.assertGreater(data["cores"], 0)

    def test_page_and_footer_show_it_without_private_details(self):
        response = self.client.get("/may-chu")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Mac Mini M4", html)
        self.assertIn("Nhật ký thay đổi", html)
        self.assertNotIn("100.100", html)
        self.assertNotIn("chumay", html)
        self.assertRegex(html, r"Mac Mini đã chạy \d+")
        self.assertNotIn("—", html)


class CurlCardTests(SiteTestCase):
    def card(self, headers=CURL):
        response = self.client.get("/", headers=headers)
        self.assertEqual(response.status_code, 200)
        return response

    def test_curl_gets_text_and_browser_gets_html(self):
        response = self.card()
        self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
        text = response.get_data(as_text=True)
        self.assertIn("██████╗", text)
        self.assertIn("Mac Mini M4", text)
        self.assertIn("https://hoangphucle.com/so-luu-but", text)
        self.assertNotIn("<html", text)
        self.assertIn("<html", self.card(BROWSER).get_data(as_text=True))
        self.assertIn("User-Agent", self.card(BROWSER).headers["Vary"])

    def test_plain_http_works_for_curl_on_the_home_page_only(self):
        visitor = {"CF-Visitor": '{"scheme":"http"}'}
        self.assertEqual(self.client.get("/", headers={**CURL, **visitor}).status_code, 200)
        self.assertEqual(self.client.get("/", headers={**BROWSER, **visitor}).status_code, 301)
        self.assertEqual(self.client.get("/doc-tin", headers={**CURL, **visitor}).status_code, 301)

    def test_curl_with_a_browser_accept_header_gets_html(self):
        self.assertIn("<html", self.card({"User-Agent": "curl/8", "Accept": "text/html"}).get_data(as_text=True))

    def test_spotify_songs_never_appear_in_the_text(self):
        # Quy định của Spotify đòi có logo, mà bản chữ thì không có hình.
        client = mock.Mock()
        client.current_track.return_value = {"song": "BAI-BI-MAT", "artist": "CA-SI", "url": "https://open.spotify.com/track/x", "live": True}
        with mock.patch.object(dich_vu, "spotify_client", client):
            text = self.card().get_data(as_text=True)
        self.assertNotIn("BAI-BI-MAT", text)
        self.assertIn("/dang-dien-ra", text)

    def test_control_characters_cannot_reach_the_terminal(self):
        run_sql("UPDATE now_fields SET value = ? WHERE key = 'reading'", "Sách\x1b[31mĐỎ\x07\x9b2J")
        items = [{"title": "Tin\x1b]0;hack\x07 mới", "link": "https://a.vn/x"}]
        with patch_site("load_reading", return_value=(items, None)):
            with patch_site("pick_varied_news", return_value=items):
                text = self.card({"User-Agent": "Wget/1.21", "Accept": "*/*"}).get_data(as_text=True)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\x07", text)
        self.assertNotIn("\x9b", text)
        self.assertIn("Tin", text)

    def test_only_curl_gets_colors(self):
        self.assertIn("\033[32m", self.card().get_data(as_text=True))
        self.assertNotIn("\033[", self.card({"User-Agent": "Wget/1.21", "Accept": "*/*"}).get_data(as_text=True))

    def test_banner_matches_the_home_page(self):
        html = (Path(site.__file__).parent / "templates" / "home.html").read_text(encoding="utf-8")
        for line in terminal_card.BANNER.splitlines():
            self.assertLessEqual(len(line), 80)
        left = [line[:44].rstrip() for line in terminal_card.BANNER.splitlines()]
        for line in left:
            self.assertIn(line, html)


class SitemapTests(SiteTestCase):
    def test_sitemap_lists_public_pages_only(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        locs = [el.text for el in ET.fromstring(response.get_data()).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertIn("https://hoangphucle.com/", locs)
        self.assertIn("https://hoangphucle.com/doc-tin", locs)
        self.assertIn("https://hoangphucle.com/may-chu", locs)
        self.assertFalse([loc for loc in locs if "admin" in loc])

    def test_robots_points_to_sitemap_and_hides_admin(self):
        text = self.client.get("/robots.txt").get_data(as_text=True)
        self.assertIn("Disallow: /admin", text)
        self.assertIn("Sitemap: https://hoangphucle.com/sitemap.xml", text)

    def test_machine_files_can_be_cached(self):
        self.assertIn("max-age", self.client.get("/sitemap.xml").headers["Cache-Control"])
        self.assertEqual(self.client.get("/").headers["Cache-Control"], "no-store")

    def test_canonical_link(self):
        self.assertIn('<link rel="canonical" href="https://hoangphucle.com/doc-tin">',
                      self.client.get("/doc-tin").get_data(as_text=True))


class MarketTests(unittest.TestCase):
    def body(self, **changes):
        now = int(time.time())
        data = {"s": "ok", "t": [now - 86400, now], "c": [1755.61, 1741.62]}
        data.update(changes)
        return json.dumps(data).encode()

    def test_good_data(self):
        quote = market.parse_history(self.body())
        self.assertEqual(quote["value"], "1.741,62")
        self.assertEqual(quote["change"], "-0,80%")
        self.assertEqual(quote["direction"], "down")
        self.assertEqual(len(quote["spark"]), 2)

    def test_rise_has_a_plus_sign(self):
        self.assertEqual(market.parse_history(self.body(c=[100, 101]))["change"], "+1,00%")

    def test_odd_data_is_hidden(self):
        old = int(time.time()) - 30 * 86400
        for body in [b"", b"[]", b"null", self.body(s="no_data"), self.body(c=[1]), self.body(t=[1]),
                     self.body(c=["a", "b"]), self.body(c=[0, 0]), self.body(t=[old - 1, old]),
                     self.body(c=[True, False]), self.body(t=[1, "x"])]:
            with self.subTest(body=body[:40]):
                self.assertIsNone(market.parse_history(body))

    def test_sparkline_uses_lowest_and_highest_bars(self):
        self.assertEqual(market.sparkline([1, 2, 3]), "▁▅█")
        self.assertEqual(market.sparkline([5, 5]), "▁▁")

    def test_vietnamese_number_format(self):
        self.assertEqual(market.vn_number(1234567.5), "1.234.567,50")

    def test_page_never_waits_and_failure_stays_quiet(self):
        client = market.Market(True)
        with mock.patch.object(market.urllib.request, "urlopen", side_effect=OSError("mang hong")):
            with self.assertLogs("site.market", level="WARNING") as logs:
                self.assertIsNone(client.current())
                client._worker.join(2)
        self.assertIn("OSError", logs.output[0])
        self.assertIsNone(client.current())

    def test_turned_off_means_no_network(self):
        with mock.patch.object(market.urllib.request, "urlopen") as call:
            self.assertIsNone(market.Market(False).current())
        call.assert_not_called()


class ReadingExtrasTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        def item(title, topic):
            return {"title": title, "topic": topic, "source": "Nguồn", "snippet": "", "link": f"https://a.vn/{title}",
                    "date": "2026-10-30T10:00:00+00:00", "thumb": "", "priority": False}
        self.items = [item(f"Tin{i}", "Kinh doanh" if i % 2 else "Công nghệ") for i in range(40)]
        patcher = patch_site("load_reading", return_value=(self.items, None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_topic_filter_and_pager_keep_the_topic(self):
        html = self.client.get("/doc-tin", query_string={"chu-de": "Công nghệ"}).get_data(as_text=True)
        self.assertIn("Tin0<", html)
        self.assertNotIn(">Tin1<", html)
        self.assertIn('aria-current="page">Công nghệ', html)

    def test_pager_keeps_the_topic(self):
        many = self.items * 3
        with patch_site("load_reading", return_value=(many, None)):
            html = self.client.get("/doc-tin", query_string={"chu-de": "Công nghệ"}).get_data(as_text=True)
        self.assertRegex(html, r'chu-de=[^"]+[^>]*rel="next"')

    def test_unknown_topic_shows_everything(self):
        html = self.client.get("/doc-tin", query_string={"chu-de": "<script>"}).get_data(as_text=True)
        self.assertNotIn("<script>", html)
        self.assertIn(">Tin1<", html)

    def test_market_line_shows_source_and_warning(self):
        with mock.patch.object(dich_vu, "market_client", mock.Mock(current=lambda: QUOTE)):
            html = self.client.get("/doc-tin").get_data(as_text=True)
        self.assertIn("1.741,62", html)
        self.assertIn("Nguồn: VNDirect", html)
        self.assertIn("Không phải lời khuyên đầu tư", html)


class ShellDataTests(SiteTestCase):
    def test_home_passes_numbers_to_the_shell_safely(self):
        with mock.patch.object(dich_vu, "market_client", mock.Mock(current=lambda: QUOTE)):
            html = self.client.get("/").get_data(as_text=True)
        raw = re.search(r"data-info='([^']*)'", html).group(1)
        info = json.loads(raw.replace("&#39;", "'"))
        self.assertEqual(info["market"]["value"], "1.741,62")
        self.assertIn("uptime", info["server"])
        self.assertTrue(info["changelog"])

    def test_csp_is_unchanged_and_no_new_script(self):
        response = self.client.get("/may-chu")
        self.assertEqual(response.headers["Content-Security-Policy"], site.CSP)
        self.assertEqual(site.CSP, (
            # Chỉ thêm connect-src 'self' cho số tự nhảy ở trang Thị trường, font-src 'self' cho font tự lưu trữ
            "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; "
            "frame-src https://open.spotify.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        ))
        html = response.get_data(as_text=True)
        self.assertEqual(html.count("<script"), 5)  # dau-trang, site, rain, anim và terminal.js (dòng lệnh)
        self.assertNotIn("style=", html)

    def test_visitor_text_has_no_long_dash(self):
        root = Path(site.__file__).parent
        for path in [*root.glob("templates/*.html"), root / "changelog.json", root / "static" / "site.js"]:
            with self.subTest(path=path.name):
                self.assertNotIn("—", path.read_text(encoding="utf-8"))


class MilestoneTests(SiteTestCase):
    def test_countdown_words(self):
        today = date(2026, 10, 31)
        self.assertEqual(trang.chinh.countdown_text(2027, 7, today), "còn khoảng 9 tháng")
        self.assertEqual(trang.chinh.countdown_text(2026, 10, today), "trong tháng này")
        self.assertEqual(trang.chinh.countdown_text(2026, 9, today), "")

    def test_days_online(self):
        self.assertEqual(site.days_online_text(date(2026, 10, 30)), "hôm nay")
        self.assertEqual(site.days_online_text(date(2026, 11, 9)), "10 ngày")

    def test_passed_milestones_disappear(self):
        rows = trang.chinh.milestones(date(2027, 8, 1))
        self.assertEqual([row[0] for row in rows], ["Lên mạng", "Thạc sĩ"])
        self.assertEqual(len(trang.chinh.milestones(date(2028, 1, 1))), 1)

    def test_home_shows_the_countdown_and_passes_it_to_the_shell(self):
        with patch_site("today_vn", return_value=date(2026, 10, 31)):
            html = self.client.get("/").get_data(as_text=True)
        self.assertIn("còn khoảng 9 tháng", html)
        self.assertIn("còn khoảng 11 tháng", html)
        info = json.loads(re.search(r"data-info='([^']*)'", html).group(1))
        self.assertEqual(info["since"][0][0], "Lên mạng")

    def test_no_countdown_after_the_date(self):
        with patch_site("today_vn", return_value=date(2028, 1, 1)):
            self.assertNotIn("fact-count", self.client.get("/").get_data(as_text=True))


class HeartbeatTests(SiteTestCase):
    # 12:00 ngày 31/10/2026 giờ Việt Nam.
    NOW = datetime(2026, 10, 31, 12, 0, tzinfo=site.TIMEZONE).timestamp()

    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM heartbeats")

    def history(self, now=None):
        with site.app.app_context():
            return trang.khac.uptime_history(site.get_db(), self.NOW if now is None else now)

    def beat(self, *hours_ago):
        for hours in hours_ago:
            viec_nen.record_heartbeat(self.NOW - hours * 3600)

    def test_no_data_yet(self):
        self.assertIsNone(self.history())
        self.assertIn("mới bắt đầu ghi", self.client.get("/may-chu").get_data(as_text=True))

    def test_same_slot_counts_once(self):
        viec_nen.record_heartbeat(self.NOW)
        viec_nen.record_heartbeat(self.NOW + 10)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM heartbeats")[0][0], 1)

    def test_old_rows_are_removed(self):
        viec_nen.record_heartbeat(self.NOW - 100 * 86400)
        viec_nen.record_heartbeat(self.NOW)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM heartbeats")[0][0], 1)

    def test_full_day_is_full_and_days_before_the_start_are_empty(self):
        for slot in range(12):
            viec_nen.record_heartbeat(self.NOW - slot * 300)
        history = self.history(self.NOW + 1)
        self.assertEqual(len(history["days"]), site.UPTIME_DAYS)
        self.assertEqual(history["days"][-1]["kind"], "full")
        self.assertEqual(history["days"][-2]["kind"], "none")
        self.assertEqual(history["percent"], "100,0")
        self.assertEqual(history["since"], "31/10/2026")

    def test_gap_lowers_the_score_and_day_boundary_uses_vietnam_time(self):
        # Bắt đầu từ 00:00 ngày 30/10 giờ Việt Nam, chạy 2 giờ, rồi tắt tới 12:00 ngày 31/10.
        start = datetime(2026, 10, 30, 0, 0, tzinfo=site.TIMEZONE).timestamp()
        for slot in range(24):
            viec_nen.record_heartbeat(start + slot * 300)
        viec_nen.record_heartbeat(self.NOW)
        history = self.history(self.NOW + 1)
        self.assertEqual(history["days"][-2]["kind"], "down")
        self.assertEqual(history["days"][-2]["title"], "30/10/2026: 8,3%")
        self.assertEqual(history["days"][-1]["kind"], "down")
        self.assertEqual(history["since"], "30/10/2026")

    def test_page_shows_the_grid_without_inline_styles(self):
        viec_nen.record_heartbeat()
        html = self.client.get("/may-chu").get_data(as_text=True)
        self.assertEqual(html.count("uptime-day"), site.UPTIME_DAYS)
        self.assertNotIn("style=", html)

    def test_loop_survives_an_error(self):
        with patch_site("record_heartbeat", side_effect=sqlite3.OperationalError("khoa")):
            with mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt):
                with self.assertLogs("site.uptime", level="WARNING"):
                    with self.assertRaises(KeyboardInterrupt):
                        viec_nen.heartbeat_loop()


class SourcesTests(SiteTestCase):
    def write(self, feeds):
        path = site.PUBLIC_READING_PATH.parent / site.FEEDS_FILE
        path.write_text(json.dumps({"feeds": feeds}), encoding="utf-8")
        self.addCleanup(path.unlink, missing_ok=True)

    FEED = {"title": "Tin <A> & B", "topic": "Kinh doanh", "url": "https://a.vn/rss?x=1&y=2",
            "site_url": "https://a.vn/", "priority": True}

    def test_no_file_is_polite(self):
        self.assertIn("quay lại sau", self.client.get("/nguon-tin").get_data(as_text=True))
        self.assertNotIn("/nguon-tin<", self.client.get("/sitemap.xml").get_data(as_text=True))

    def test_page_lists_feeds_and_escapes_text(self):
        self.write([self.FEED])
        html = self.client.get("/nguon-tin").get_data(as_text=True)
        self.assertIn("Tin &lt;A&gt; &amp; B", html)
        self.assertIn("Kinh doanh", html)
        self.assertIn("https://hoangphucle.com/nguon-tin", self.client.get("/sitemap.xml").get_data(as_text=True))

    def test_opml_is_valid_and_a_download(self):
        self.write([self.FEED, {"title": "Không chủ đề", "topic": "", "url": "https://b.vn/rss", "site_url": ""}])
        response = self.client.get("/nguon-tin.opml")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("text/x-opml", response.headers["Content-Type"])
        root = ET.fromstring(response.get_data())
        urls = [node.attrib["xmlUrl"] for node in root.iter("outline") if "xmlUrl" in node.attrib]
        self.assertEqual(urls, ["https://a.vn/rss?x=1&y=2", "https://b.vn/rss"])
        self.assertEqual(root.find("body/outline").attrib["text"], "Kinh doanh")

    def test_bad_entries_are_skipped(self):
        self.write([
            {"title": "Xấu", "topic": "T", "url": "javascript:alert(1)"},
            {"title": "", "topic": "T", "url": "https://a.vn/r"},
            {"title": 5, "topic": "T", "url": "https://a.vn/r"},
            "khong-phai-doi-tuong",
            {"title": "Tốt", "topic": "T", "url": "https://a.vn/r", "site_url": "javascript:alert(1)"},
        ])
        with site.app.app_context():
            feeds = site.load_feeds()
        self.assertEqual([feed["title"] for feed in feeds], ["Tốt"])
        self.assertEqual(feeds[0]["site_url"], "")

    def test_broken_file_means_no_feeds(self):
        path = site.PUBLIC_READING_PATH.parent / site.FEEDS_FILE
        self.addCleanup(path.unlink, missing_ok=True)
        for body in ["{hong", "[]", '{"feeds": 3}']:
            with self.subTest(body=body):
                path.write_text(body, encoding="utf-8")
                self.assertEqual(site.load_feeds(), [])


if __name__ == "__main__":
    unittest.main()
