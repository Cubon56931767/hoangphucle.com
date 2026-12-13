"""Kiểm tra trang Đọc tin. File tin ở đây là file giả, không đụng tới app RSS."""
import json
import os
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from test_app import SiteTestCase, _tmp, patch_site, site
import trang.ghi_chep


def item(**changes):
    base = {
        "title": "Tin mẫu",
        "source": "VnExpress",
        "topic": "Tin tức",
        "date": "2026-10-30T01:30:00+00:00",
        "link": "https://vnexpress.net/tin-mau",
        "snippet": "Tóm tắt ngắn.",
    }
    base.update(changes)
    return base


class ReadingCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.path = Path(_tmp.name) / f"tin-{self.id()}.json"
        patcher = patch_site("PUBLIC_READING_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: self.path.exists() and self.path.unlink())

    def write(self, items=None, generated_at="2026-10-30T02:00:00+00:00", **extra):
        self.path.write_text(
            json.dumps({"generated_at": generated_at, "items": items or [], **extra}, ensure_ascii=False),
            encoding="utf-8",
        )


class ReadingTests(ReadingCase):
    def page(self, query=""):
        response = self.client.get(f"/doc-tin{query}")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_good_file_shows_items(self):
        self.write([item()])
        html = self.page()
        self.assertIn("Tin mẫu", html)
        self.assertIn("VnExpress", html)
        self.assertIn("Tin tức", html)
        self.assertIn("Tóm tắt ngắn.", html)
        self.assertNotIn("Chưa có tin nào.", html)

    def test_times_are_vietnam_time(self):
        self.write([item()])
        html = self.page()
        self.assertIn("08:30, 30/10/2026", html)
        self.assertIn("Cập nhật lần cuối: 09:00, 30/10/2026", html)

    def test_links_open_safely(self):
        self.write([item()])
        self.assertIn(
            '<a class="reading-title" href="https://vnexpress.net/tin-mau" target="_blank" rel="noopener nofollow">',
            self.page(),
        )

    def test_missing_file_is_friendly(self):
        self.assertIn("Chưa có tin nào.", self.page())

    def test_empty_and_corrupt_files_are_friendly(self):
        for content in [b"", b"{", b"khong phai json", b"[1, 2]", b'"chuoi"', b"null",
                        b'{"items": "sai"}', b'{"items": {}}', b"\xff\xfe\x00", b"[" * 100000]:
            with self.subTest(content=content[:20]):
                self.path.write_bytes(content)
                self.assertIn("Chưa có tin nào.", self.page())

    def test_empty_list_is_friendly(self):
        self.write([])
        html = self.page()
        self.assertIn("Chưa có tin nào.", html)
        self.assertIn("Cập nhật lần cuối", html)

    def test_oversized_file_is_refused(self):
        self.path.write_bytes(b" " * (site.READING_FILE_MAX + 1))
        self.assertIn("Chưa có tin nào.", self.page())

    def test_bad_links_are_dropped(self):
        bad = ["javascript:alert(1)", "JAVASCRIPT:alert(1)", " javascript:alert(1)", "data:text/html,x",
               "vbscript:x", "file:///etc/passwd", "ftp://a.example/", "http://", "//a.example/x",
               "/chi-duong-dan", "https://a b.example/", "https://a.example/\nx", "", None, 5,
               "https://a.example/" + "x" * site.READING_LINK_MAX]
        self.write([item(title=f"Xấu {i}", link=link) for i, link in enumerate(bad)] + [item(title="Tin tốt")])
        html = self.page()
        self.assertIn("Tin tốt", html)
        self.assertNotIn("Xấu", html)
        self.assertNotIn("javascript:", html.lower())
        self.assertNotIn("data:text", html)

    def test_html_in_text_is_escaped(self):
        attack = "<script>alert(1)</script><img src=x onerror=alert(1)>"
        self.write([item(title=attack, source=attack, topic=attack, snippet=attack[:100])])
        html = self.page()
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_broken_items_are_dropped_not_the_whole_page(self):
        broken = [
            "khong phai object", 5, None, [],
            {"title": "Thiếu hết"},
            item(title=5), item(title=None), item(title=""), item(title="   "),
            item(source=5), item(topic=None), item(snippet=[]),
            item(date="ngay sai"), item(date=20261030), item(date=""),
            item(title="x" * (site.READING_TITLE_MAX + 1)),
            item(source="x" * (site.READING_SOURCE_MAX + 1)),
            item(topic="x" * (site.READING_TOPIC_MAX + 1)),
            item(snippet="x" * (site.READING_SNIPPET_MAX + 1)),
        ]
        self.write(broken + [item(title="Vẫn còn")])
        html = self.page()
        self.assertIn("Vẫn còn", html)
        self.assertEqual(html.count('class="reading-title"'), 1)

    def test_bad_generated_at_is_ignored(self):
        for value in ["sai", 5, None]:
            with self.subTest(value=value):
                self.write([item()], generated_at=value)
                html = self.page()
                self.assertIn("Tin mẫu", html)
                self.assertNotIn("Cập nhật lần cuối", html)

    def test_newest_comes_first_whatever_the_file_order(self):
        self.write([
            item(title="Cũ hơn", date="2026-10-29T00:00:00+00:00"),
            item(title="Mới nhất", date="2026-10-30T00:00:00Z"),
        ])
        html = self.page()
        self.assertLess(html.index("Mới nhất"), html.index("Cũ hơn"))

    def test_paging(self):
        start = datetime(2026, 10, 30, tzinfo=timezone.utc)
        self.write([
            item(title=f"Bài số {n:03d}.", date=(start - timedelta(minutes=n)).isoformat())
            for n in range(65)
        ])
        first = self.page()
        self.assertEqual(first.count('class="reading-title"'), trang.ghi_chep.READING_PAGE_SIZE)
        self.assertIn("Bài số 000.", first)
        self.assertNotIn("Bài số 030.", first)
        self.assertIn("Trang 1/3", first)
        self.assertIn('href="/doc-tin?trang=2"', first)
        self.assertNotIn('rel="prev"', first)

        second = self.page("?trang=2")
        self.assertIn("Bài số 030.", second)
        self.assertIn('href="/doc-tin?trang=1"', second)
        self.assertIn('href="/doc-tin?trang=3"', second)

        last = self.page("?trang=3")
        self.assertEqual(last.count('class="reading-title"'), 5)
        self.assertNotIn('rel="next"', last)

    def test_strange_page_numbers_do_not_break(self):
        self.write([item()])
        for query in ["?trang=abc", "?trang=-5", "?trang=0", "?trang=999999", "?trang=1.5", "?trang=" + "9" * 5000, "?trang="]:
            with self.subTest(query=query[:20]):
                html = self.page(query)
                self.assertIn("Tin mẫu", html)
        self.assertNotIn('class="pager"', self.page())

    def test_item_cap(self):
        self.write([item(title=f"Bài {n}") for n in range(site.READING_ITEMS_MAX + 50)])
        self.assertEqual(len(site.load_reading()[0]), site.READING_ITEMS_MAX)

    def test_file_is_read_again_only_when_it_changes(self):
        self.write([item(title="Lần một")])
        with mock.patch.object(site.json, "loads", wraps=json.loads) as loads:
            self.assertIn("Lần một", self.page())
            self.assertIn("Lần một", self.page())
            self.assertEqual(loads.call_count, 1)
            self.write([item(title="Lần hai dài hơn")])
            os.utime(self.path, (2_000_000_000, 2_000_000_000))
            self.assertIn("Lần hai dài hơn", self.page())
            self.assertEqual(loads.call_count, 2)

    def test_page_only_reads_never_writes(self):
        self.write([item()])
        before = (self.path.read_bytes(), self.path.stat().st_mtime_ns)
        self.page()
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_menu_has_the_new_item_in_the_right_place(self):
        # Máy có bài phân tích thật (như Mac Mini) thì thực đơn có thêm "Phân tích": tắt đi để bài này không phụ thuộc nội dung thật.
        patcher = patch_site("has_analysis", lambda: False)
        patcher.start()
        self.addCleanup(patcher.stop)
        html = self.client.get("/").get_data(as_text=True)
        nav = re.search(r'<nav class="site-nav".*?</nav>', html, re.S).group(0)
        labels = re.findall(r">([^<>]+)</a>", nav)
        self.assertEqual(labels, ["Trang chủ", "Đang diễn ra", "Đọc tin", "Thị trường", "Thế giới", "Sổ lưu bút", "Liên hệ"])
        self.assertIn('href="/doc-tin"', nav)
        current = self.page()
        self.assertRegex(current, r'href="/doc-tin" aria-current="page"')

    def test_csp_is_unchanged_and_page_has_no_inline_style(self):
        self.write([item()])
        response = self.client.get("/doc-tin")
        self.assertEqual(
            response.headers["Content-Security-Policy"],
            "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; "
            "frame-src https://open.spotify.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
        html = response.get_data(as_text=True)
        self.assertNotIn("style=", html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")

    def test_wrong_method_is_refused(self):
        self.assertEqual(self.client.put("/doc-tin").status_code, 405)

    # --- Nguồn ưu tiên ---

    def test_priority_items_come_first_even_when_older(self):
        self.write([
            item(title="Tin nước ngoài mới", date="2026-10-30T10:00:00+00:00"),
            item(title="Tin Việt Nam cũ", date="2026-10-20T10:00:00+00:00", priority=True),
            item(title="Tin Việt Nam mới", date="2026-10-29T10:00:00+00:00", priority=True),
        ])
        html = self.page()
        self.assertLess(html.index("Tin Việt Nam mới"), html.index("Tin Việt Nam cũ"))
        self.assertLess(html.index("Tin Việt Nam cũ"), html.index("Tin nước ngoài mới"))

    def test_wrong_priority_value_counts_as_not_priority(self):
        self.write([
            item(title="Giả ưu tiên", date="2026-10-20T10:00:00+00:00", priority="true"),
            item(title="Tin mới hơn", date="2026-10-30T10:00:00+00:00"),
        ])
        html = self.page()
        self.assertLess(html.index("Tin mới hơn"), html.index("Giả ưu tiên"))

    # --- Ảnh nhỏ ---

    THUMB = "0123456789abcdef0123456789abcdef.jpg"

    def thumbs_folder(self):
        folder = self.path.parent / trang.ghi_chep.READING_THUMB_DIR
        folder.mkdir(exist_ok=True)
        return folder

    def test_item_with_thumb_shows_a_local_image(self):
        self.write([item(thumb=self.THUMB)])
        html = self.page()
        self.assertIn(f'<img src="/doc-tin/anh/{self.THUMB}" alt="" width="240" height="160" loading="lazy">', html)
        self.assertNotIn("no-thumb", html)
        self.assertIn('class="reading-thumb" href="https://vnexpress.net/tin-mau" target="_blank" rel="noopener nofollow"', html)

    def test_item_without_thumb_still_shows(self):
        self.write([item()])
        html = self.page()
        self.assertIn("Tin mẫu", html)
        self.assertIn('class="no-thumb"', html)
        self.assertNotIn("<img", html)

    def test_bad_thumb_names_are_ignored_but_item_stays(self):
        for bad in ["../../.env", "https://evil.example/a.jpg", "abc.jpg", self.THUMB + "x", self.THUMB.upper(), 5, None, ["a"]]:
            with self.subTest(bad=bad):
                self.write([item(title="Vẫn còn tin", thumb=bad)])
                html = self.page()
                self.assertIn("Vẫn còn tin", html)
                self.assertNotIn("<img", html)

    def test_image_route_serves_a_jpeg_with_long_cache(self):
        (self.thumbs_folder() / self.THUMB).write_bytes(b"\xff\xd8\xff anh")
        self.addCleanup((self.thumbs_folder() / self.THUMB).unlink)
        response = self.client.get(f"/doc-tin/anh/{self.THUMB}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/jpeg")
        self.assertEqual(response.get_data(), b"\xff\xd8\xff anh")
        self.assertIn("max-age=2592000", response.headers["Cache-Control"])
        self.assertNotIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        response.close()

    def test_image_route_refuses_everything_else(self):
        secret = self.path.parent / "bi-mat.txt"
        secret.write_text("BI MAT")
        self.addCleanup(secret.unlink)
        self.thumbs_folder()
        for name in ["khong-co-file-nay.jpg", "0" * 32 + ".jpg", "bi-mat.txt", "..%2Fbi-mat.txt", "..", "%2e%2e%2fbi-mat.txt",
                     "0123456789ABCDEF0123456789ABCDEF.jpg", "a" * 32 + ".png", "a" * 32 + ".jpg.txt"]:
            with self.subTest(name=name):
                response = self.client.get(f"/doc-tin/anh/{name}")
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("BI MAT", response.get_data(as_text=True))

    def test_images_do_not_change_the_csp(self):
        self.write([item(thumb=self.THUMB)])
        policy = self.client.get("/doc-tin").headers["Content-Security-Policy"]
        self.assertIn("img-src 'self';", policy)
        # Ảnh tin luôn tải từ trang này. Link ngoài duy nhất trong CSP là khung trình phát Spotify.
        self.assertEqual(re.findall(r"https?://[^\s;]+", policy), ["https://open.spotify.com"])

    def test_thumb_styles_keep_original_colors(self):
        css = (Path(site.app.static_folder) / "style.css").read_text(encoding="utf-8")
        blocks = re.findall(r"\.reading-thumb\s+img\s*\{([^}]*)\}", css)
        self.assertTrue(blocks)
        for block in blocks:
            self.assertNotIn("filter", block)


class HomeTests(ReadingCase):
    def home(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_home_shows_one_story_per_source_first(self):
        self.write([
            item(title="Tin A1", source="A", link="https://example.com/a1"),
            item(title="Tin A2", source="A", link="https://example.com/a2"),
            item(title="Tin B1", source="B", link="https://example.com/b1"),
            item(title="Tin C1", source="C", link="https://example.com/c1"),
        ])
        html = self.home()
        self.assertIn("Tin A1", html)
        self.assertIn("Tin B1", html)
        self.assertIn("Tin C1", html)
        self.assertNotIn("Tin A2", html)

    def test_home_fills_up_when_sources_are_few(self):
        self.write([
            item(title="Tin A1", link="https://example.com/a1"),
            item(title="Tin A2", link="https://example.com/a2"),
            item(title="Tin A3", link="https://example.com/a3"),
            item(title="Tin A4", link="https://example.com/a4"),
        ])
        html = self.home()
        for title in ["Tin A1", "Tin A2", "Tin A3"]:
            self.assertIn(title, html)
        self.assertNotIn("Tin A4", html)

    def test_home_survives_without_news_or_messages(self):
        html = self.home()
        self.assertIn("Chưa có tin nào.", html)
        self.assertIn("Chưa có lời nhắn nào.", html)

    def test_home_escapes_news_titles(self):
        self.write([item(title="<script>alert(1)</script>")])
        html = self.home()
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;alert(1)", html)

    def test_home_has_no_inline_style_or_script(self):
        self.write([item()])
        html = self.home()
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script"), 6)  # dau-trang, site, rain, anim, terminal.js (dòng lệnh) và choi/con-tro.js
        self.assertNotIn("onclick", html)

    def test_share_preview_tags_point_to_real_files(self):
        html = self.home()
        match = re.search(r'property="og:image" content="https://hoangphucle\.com(/static/og\.png\?v=\d+)"', html)
        self.assertIsNotNone(match)
        self.assertEqual(self.client.get(match.group(1)).status_code, 200)


if __name__ == "__main__":
    unittest.main()


class WorldNewsTests(ReadingCase):
    def page(self, query=""):
        response = self.client.get(f"/doc-tin{query}")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_world_block_shows_newest_story_per_foreign_paper(self):
        self.write([
            item(title="Tin trong nước"),
            item(title="Old BBC story", source="BBC News", topic="Quốc tế", date="2026-10-30T01:00:00+00:00",
                 link="https://www.bbc.com/news/old"),
            item(title="New BBC story", source="BBC News", topic="Quốc tế", date="2026-10-30T03:00:00+00:00",
                 link="https://www.bbc.com/news/new"),
            item(title="Guardian story", source="The Guardian", topic="Quốc tế", date="2026-10-30T02:00:00+00:00",
                 link="https://www.theguardian.com/world/x"),
        ])
        html = self.page()
        block = html.split('class="world-news"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Báo quốc tế", html)
        self.assertIn("New BBC story", block)
        self.assertNotIn("Old BBC story", block)
        self.assertLess(block.index("New BBC story"), block.index("Guardian story"))
        self.assertIn('lang="en"', block)
        self.assertIn("chu-de=Qu%E1%BB%91c+t%E1%BA%BF", block)
        self.assertNotIn("style=", html)
        # Trong danh sách chính, tin quốc tế cũng được đánh dấu là tiếng Anh.
        self.assertRegex(html, r'class="reading-title"[^>]*lang="en"[^>]*>Old BBC story')

    def test_world_block_hidden_without_foreign_news_or_when_filtered(self):
        self.write([item()])
        self.assertNotIn('class="world-news"', self.page())
        self.write([item(title="World", source="BBC News", topic="Quốc tế")])
        self.assertNotIn('class="world-news"', self.page("?chu-de=Qu%E1%BB%91c+t%E1%BA%BF"))
        self.assertIn("World", self.page("?chu-de=Qu%E1%BB%91c+t%E1%BA%BF"))
