"""Tốc độ: những chỗ đã sửa cho trang nhanh hơn, để lần sửa sau không vô tình làm chậm lại."""
import json
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import co_phieu
import garden
import phan_tich
import search
from test_app import SiteTestCase, patch_site, run_sql, site

ROOT = Path(site.__file__).parent
BROWSER = {"User-Agent": "Mozilla/5.0 (iPhone) Safari/604.1", "Accept": "text/html"}


class StaticCacheTests(SiteTestCase):
    def static_url(self, name):
        html = self.client.get("/", headers=BROWSER).get_data(as_text=True)
        return re.search(rf'/static/{re.escape(name)}\?v=\d+', html).group(0)

    def test_versioned_file_is_kept_for_a_year(self):
        for name in ("style.css", "site.js", "anim.js"):
            with self.subTest(name=name):
                response = self.client.get(self.static_url(name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "public, max-age=31536000, immutable")
                response.close()

    def test_wrong_or_missing_version_is_not_kept_long(self):
        for url in ("/static/style.css?v=1", "/static/style.css", "/static/khong-co.css?v=1"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotIn("immutable", response.headers.get("Cache-Control", ""))
                response.close()

    def test_service_worker_does_not_refetch_versioned_files(self):
        code = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn('url.searchParams.has("v")', code)
        self.assertIn("if (cached && versioned) return cached;", code)
        # Bản cũ của cùng một file bị bỏ, bộ nhớ của khách không phình theo mỗi lần sửa trang.
        self.assertIn("dropOlder(cache, url)", code)
        # Mất mạng mà trang đã lưu còn trỏ tới bản cũ thì vẫn có CSS, JS để dùng.
        self.assertIn("cache.match(request, { ignoreSearch: true })", code)


class PerRequestWorkTests(SiteTestCase):
    def test_analysis_list_is_read_once_per_page(self):
        for path in ("/rieng-tu", "/nhat-ky-may", "/thi-truong", "/vi-mo"):
            with self.subTest(path=path), mock.patch.object(phan_tich, "listed", wraps=phan_tich.listed) as listed:
                self.assertEqual(self.client.get(path, headers=BROWSER).status_code, 200)
                self.assertLessEqual(listed.call_count, 1)

    def test_page_list_is_built_once_per_page(self):
        # Chân trang (sơ đồ trang) và ảnh xem trước đều cần danh sách mọi trang.
        with patch_site("build_all_pages", wraps=site.build_all_pages) as build:
            self.assertEqual(self.client.get("/rieng-tu", headers=BROWSER).status_code, 200)
        self.assertEqual(build.call_count, 1)

    def test_feed_list_is_read_again_only_when_file_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            feeds = Path(folder) / site.FEEDS_FILE
            item = {"title": "Nguồn A", "topic": "Tin", "url": "https://a.example.com/feed"}
            feeds.write_text(json.dumps({"feeds": [item]}), encoding="utf-8")
            with patch_site("PUBLIC_READING_PATH", Path(folder) / "public_reading.json"), \
                    patch_site("read_feeds", wraps=site.read_feeds) as read:
                for _ in range(3):
                    self.assertEqual(self.client.get("/nguon-tin", headers=BROWSER).status_code, 200)
                self.assertEqual(read.call_count, 1)
                # Người gọi sửa bản mình nhận được thì lần sau vẫn ra danh sách gốc.
                site.load_feeds()[0]["title"] = "Đã sửa"
                self.assertEqual(site.load_feeds()[0]["title"], "Nguồn A")
                item["title"] = "Nguồn B mới"
                feeds.write_text(json.dumps({"feeds": [item]}), encoding="utf-8")
                os.utime(feeds, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
                html = self.client.get("/nguon-tin", headers=BROWSER).get_data(as_text=True)
                self.assertIn("Nguồn B mới", html)
                self.assertEqual(read.call_count, 2)


class GardenTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM garden_notes")
        self.addCleanup(run_sql, "DELETE FROM garden_notes")
        stamp = "2026-11-01T00:00:00+00:00"
        rows = []
        for number in range(40):
            links = f"[[Ghi chú {number + 1}]] và [[Ghi chú {(number * 7) % 40}]]"
            rows.append((f"ghi-chu-{number}", f"Ghi chú {number}", f"Đoạn mở đầu. {links}\n\nĐoạn hai.", stamp, stamp))
        for row in rows:
            run_sql("INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'seed', ?, ?)", *row)

    def test_links_are_scanned_once_per_note(self):
        with mock.patch.object(garden, "wiki_targets", wraps=garden.wiki_targets) as scan:
            html = self.client.get("/vuon/ghi-chu-1", headers=BROWSER).get_data(as_text=True)
        # Một lần cho mục lục ghi chú, một lần cho bản đồ. Bản cũ dò lại cả vườn cho từng ghi chú nhúng kèm.
        self.assertLessEqual(scan.call_count, 2 * 40 + 5)
        # Liên kết ngược vẫn đúng: ghi chú 0 trỏ tới ghi chú 1.
        self.assertIn('href="/vuon/ghi-chu-0"', html)


class SearchTests(SiteTestCase):
    def test_fold_matches_one_character_at_a_time(self):
        text = "Lãi suất ĐIỀU HÀNH tăng; Ngân hàng Nhà nước, ﬁ, Ω, 東京, ABC xyz 123 ạầẩẫậ ỳỵỷỹ"
        self.assertEqual(search.fold(text), "".join(search.fold_char(char) for char in text))
        self.assertEqual(search.fold("lai suat"), "lai suat")
        self.assertEqual(search.fold("Lãi Suất"), "lai suat")

    def test_snippets_only_for_shown_results(self):
        run_sql("DELETE FROM questions")
        self.addCleanup(run_sql, "DELETE FROM questions")
        for number in range(3 * search.RESULTS_MAX):
            run_sql("INSERT INTO questions (body, created_at) VALUES (?, ?)",
                    f"Mẩu {number}: lãi kép làm tiền lớn dần theo thời gian.", f"2026-11-01T00:{number % 60:02d}:00+00:00")
        with mock.patch.object(search, "snippet", wraps=search.snippet) as cut:
            html = self.client.get("/tim?q=lai+kep", headers=BROWSER).get_data(as_text=True)
        self.assertLessEqual(cut.call_count, 2 * search.RESULTS_MAX)
        self.assertIn("<mark>", html)


class StockPageWaitTests(unittest.TestCase):
    def test_slow_source_does_not_hold_the_page(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def slow_history(code):
            release.wait(5)
            return None

        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}), \
                mock.patch.object(co_phieu, "PAGE_WAIT_SECONDS", 0.3), \
                mock.patch.object(co_phieu, "_store", co_phieu.OrderedDict()), \
                mock.patch.object(co_phieu, "_busy", set()), \
                mock.patch.object(co_phieu, "_spent", []), \
                mock.patch.object(co_phieu, "_fetch_history", side_effect=slow_history), \
                mock.patch.object(co_phieu, "_fetch_ratios", return_value={"pe": 12.5}), \
                mock.patch.object(co_phieu, "_fetch_statements", return_value=None):
            start = time.monotonic()
            data = co_phieu.load("FPT")
            elapsed = time.monotonic() - start
            # Việc chậm vẫn chạy tiếp ở nền. Cho nó xong trong lúc bộ nhớ tạm của bài thử còn đang dùng.
            release.set()
            for _ in range(100):
                if ("history", "FPT") not in co_phieu._busy:
                    break
                time.sleep(0.02)
        self.assertLess(elapsed, 2)
        self.assertIsNone(data["history"])
        self.assertEqual(data["ratios"], {"pe": 12.5})
        self.assertEqual(data["labels"], {})


class PulseDotTests(unittest.TestCase):
    def test_pulse_uses_only_transform_and_opacity(self):
        index = (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8")
        self.assertLess(index.index('"./pages.css"'), index.index('"./pages/toc-do.css"'))
        css = (ROOT / "frontend" / "styles" / "pages" / "toc-do.css").read_text(encoding="utf-8")
        keyframes = re.search(r"@keyframes pulseRing \{(.*?)\n\}", css, re.S).group(1)
        properties = set(re.findall(r"([a-z-]+):", keyframes))
        self.assertEqual(properties, {"transform", "opacity"})
        self.assertNotIn("\u2014", css)


if __name__ == "__main__":
    unittest.main()
