"""Kiểm tra các tính năng học từ trang lớn: bảng lệnh Ctrl+K, phím tắt, giao diện tự động, mục lục,
tổng kết năm, ảnh xem trước, cài như ứng dụng (PWA), chia sẻ, đọc tiếp."""
import json
import re
import struct
import unittest
from unittest import mock

import garden
import og_image
from test_app import SiteTestCase, run_sql, site
import trang.ho_so

ROOT = site.BASE_DIR
SITE_JS = (ROOT / "static" / "site.js").read_text(encoding="utf-8")


class Case(SiteTestCase):
    TABLES = ("garden_notes", "til", "picks", "books", "library_files", "page_views", "portfolio_daily", "predictions")

    def setUp(self):
        super().setUp()
        for table in self.TABLES:
            run_sql(f"DELETE FROM {table}")

    def tearDown(self):
        for table in self.TABLES:
            run_sql(f"DELETE FROM {table}")
        super().tearDown()

    def note(self, title="Lãi kép", body="## Một\n\nA\n\n## Hai\n\nB", stage="growing", created="2026-03-05T03:00:00+00:00"):
        run_sql("INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                garden.slugify(title), title, body, stage, created, created)


class PaletteTests(Case):
    def test_index_has_only_public_things(self):
        self.note()
        run_sql("INSERT INTO library_files (token, stored, filename, ext, title, size, sha256, visibility, created_at) "
                "VALUES ('congkhai1', 'a', 'a.pdf', 'pdf', 'Tài liệu công khai', 1, 'x', 'public', '2026'), "
                "('bimat1234', 'b', 'b.pdf', 'pdf', 'Tài liệu bí mật', 1, 'x', 'link', '2026')")
        data = self.client.get("/lenh.json").get_json()
        titles = [item["title"] for item in data["items"]]
        self.assertIn("Lãi kép", titles)
        self.assertIn("Tài liệu công khai", titles)
        self.assertNotIn("Tài liệu bí mật", titles)
        self.assertIn("Thị trường", titles)
        self.assertEqual(data["search"], "/tim")

    def test_page_wiring(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-palette-url="/lenh.json"', html)
        shortcuts = json.loads(re.search(r"data-shortcuts='([^']+)'", html).group(1))
        self.assertEqual(shortcuts["t"][0], "/thi-truong")
        self.assertEqual(shortcuts["r"][0], "/ngau-nhien")
        self.assertIn("data-palette-open hidden", html)
        for name in ("function setupPalette()", "function setReader(on)", "function setupReader()",
                     "function nextTheme()", "function setupToc()", "function setupShare()",
                     "function setupResume()", "function setupGardenMap()"):
            self.assertIn(name, SITE_JS)

    def test_random_page_redirects_without_caching(self):
        self.note()
        response = self.client.get("/ngau-nhien")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertTrue(response.headers["Location"].startswith("/"))

    def test_theme_has_auto_mode(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-label-auto="Tự động theo máy"', html)
        self.assertIn('var THEME_MODES = ["dark", "light", "auto"];', SITE_JS)


class TocTests(Case):
    def test_note_has_toc_reading_time_and_share(self):
        self.note(body="## Một\n\n" + "chữ " * 600 + "\n\n## Hai\n\nB")
        html = self.client.get("/vuon/lai-kep").get_data(as_text=True)
        self.assertIn('<nav class="toc" aria-label="Mục lục" data-toc>', html)
        self.assertIn('href="#lai-kep-muc-mot"', html)
        self.assertIn("Đọc khoảng 3 phút", html)
        self.assertIn("data-share", html)
        self.assertIn('data-resume="lai-kep"', html)

    def test_short_note_has_no_toc(self):
        self.note(body="Chỉ một đoạn.")
        self.assertNotIn("data-toc", self.client.get("/vuon/lai-kep").get_data(as_text=True))


class YearTests(Case):
    def test_year_numbers(self):
        self.note(created="2026-03-05T03:00:00+00:00")
        for number, day in enumerate(("2026-03-06", "2026-03-07", "2026-05-01")):
            self.note(title=f"Ghi chú {number}", created=f"{day}T03:00:00+00:00")
        run_sql("INSERT INTO books (title, score, created_at) VALUES ('Sách hay', 9, '2026-04-01T03:00:00+00:00')")
        run_sql("INSERT INTO page_views (day, path, views) VALUES ('2026-04-01', '/', 42)")
        run_sql("INSERT INTO portfolio_daily (day, total, vn30) VALUES ('2026-10-01', 100, 1000), ('2026-10-30', 110, 1020)")
        with site.app.app_context():
            data = trang.ho_so.year_review(site.get_db(), 2026)
        self.assertEqual((data["garden"], data["books"], data["views"]), (4, 1, 42))
        self.assertEqual(data["streak"], 3)  # 05, 06, 07 tháng 3.
        self.assertEqual(data["busiest"], {"month": 3, "count": 3})
        self.assertAlmostEqual(data["market"]["mine"], 10.0)
        html = self.client.get("/nam/2026").get_data(as_text=True)
        self.assertIn("Năm 2026 của mình", html)
        self.assertIn("Sách hay", html)
        self.assertIn("Thắng thị trường", html)
        self.assertNotIn("style=", html)

    def test_year_range(self):
        self.assertEqual(self.client.get("/nam/2020").status_code, 404)
        self.assertEqual(self.client.get("/nam/2999").status_code, 404)
        self.assertEqual(self.client.get("/nam").status_code, 200)


class ShareImageTests(Case):
    def test_png_for_note(self):
        if not og_image.available():
            self.skipTest("Máy này chưa có Pillow")
        self.note()
        response = self.client.get("/og/vuon/lai-kep.png")
        data = response.get_data()
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (1200, 630))
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        html = self.client.get("/vuon/lai-kep").get_data(as_text=True)
        self.assertIn('content="https://hoangphucle.com/og/vuon/lai-kep.png"', html)
        self.assertIn("/og/trang/market_page.png", self.client.get("/thi-truong").get_data(as_text=True))

    def test_unknown_and_fallback(self):
        self.assertEqual(self.client.get("/og/vuon/khong-co.png").status_code, 404)
        self.assertEqual(self.client.get("/og/la/abc.png").status_code, 404)
        self.assertEqual(self.client.get("/og/trang/admin.png").status_code, 404)
        self.note()
        with mock.patch.object(og_image, "available", return_value=False):
            response = self.client.get("/og/vuon/lai-kep.png")
            self.assertEqual(response.status_code, 302)
            self.assertIn("/static/og.png", self.client.get("/vuon/lai-kep").get_data(as_text=True))

    def test_font_license_is_shipped(self):
        self.assertTrue((ROOT / "fonts" / "LICENSE-JetBrainsMono.txt").is_file())
        self.assertIn("Pillow", (ROOT / "requirements.txt").read_text(encoding="utf-8"))
        self.assertIn("pip install -q -r requirements.txt", (ROOT / "dua-len-that.sh").read_text(encoding="utf-8"))


class AppTests(Case):
    def test_manifest(self):
        response = self.client.get("/manifest.webmanifest")
        data = json.loads(response.get_data(as_text=True))
        self.assertEqual(response.mimetype, "application/manifest+json")
        self.assertEqual(data["display"], "standalone")
        for icon in data["icons"]:
            self.assertEqual(self.client.get(icon["src"]).status_code, 200)
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">', self.client.get("/").get_data(as_text=True))

    def test_service_worker(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.headers["Service-Worker-Allowed"], "/")
        self.assertEqual(response.headers["Cache-Control"], "no-cache")
        self.assertIn("javascript", response.mimetype)
        code = response.get_data(as_text=True)
        # Không bao giờ lưu trang quản trị hay dữ liệu JSON.
        self.assertIn("admin", code)
        self.assertIn("\\.json$", code)
        response.close()
        policy = self.client.get("/").headers["Content-Security-Policy"]
        self.assertIn("manifest-src 'self'; worker-src 'self';", policy)

    def test_offline_page_not_counted(self):
        html = self.client.get("/offline", headers={"User-Agent": "Mozilla/5.0 Safari", "Accept": "text/html"})
        self.assertIn("Mất kết nối", html.get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM page_views WHERE path = '/offline'")[0][0], 0)


if __name__ == "__main__":
    unittest.main()
