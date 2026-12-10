"""Góc ôn thi (/on-thi): hai app chuyển từ artifact, chạy hẳn trong trình duyệt. Không gọi mạng."""
import re
import unittest
from pathlib import Path

from test_app import SiteTestCase

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static" / "on-thi"


class PageTests(SiteTestCase):
    def test_pages_open_and_load_their_files(self):
        for path, needed in (("/on-thi", ("Góc ôn thi", "Ôn IELTS 4 tuần", "Sơ đồ kiến thức CFA Level I", "ngày")),
                             ("/on-thi/ielts", ("Ôn IELTS 4 tuần", "on-thi/ielts.js", "on-thi/giong-noi.js", 'id="view-today"',
                                                'id="save-status"', "Chrome làm việc này bằng cách gửi tiếng nói")),
                             ("/on-thi/cfa", ("Sơ đồ kiến thức CFA Level I", "on-thi/cfa.js", 'id="side"', 'id="view"'))):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn("on-thi/on-thi.css", html)
                for text in needed:
                    self.assertIn(text, html)
                self.assertEqual(html.count("<h1"), 1)
                self.assertEqual(len(re.findall(r"<main\b", html)), 1)
                self.assertNotIn("style=", html)
                self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
                self.assertNotIn("—", html)

    def test_owner_old_scores_are_hidden(self):
        html = self.client.get("/on-thi/ielts").get_data(as_text=True)
        self.assertNotIn("9/2023", html)
        self.assertNotIn("Điểm cũ", html)

    def test_listed_in_pages_and_sitemap(self):
        self.assertIn('href="/on-thi"', self.client.get("/trang").get_data(as_text=True))
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        for path in ("/on-thi<", "/on-thi/ielts<", "/on-thi/cfa<"):
            self.assertIn(path, sitemap)


class FileTests(unittest.TestCase):
    def test_scripts_follow_the_csp(self):
        for name in ("ielts.js", "cfa.js"):
            text = (STATIC / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                # CSP chặn style nội dòng: chỉ được gán qua CSSOM (el.style.x), không viết style="..." vào HTML.
                self.assertNotRegex(re.sub(r"\.style\.", "", text), r"style=")
                self.assertNotIn("window.claude", text.replace("window.otNenTang", ""))
                self.assertNotIn("fonts.googleapis", text)
                self.assertNotIn("—", text)
        css = (STATIC / "on-thi.css").read_text(encoding="utf-8")
        self.assertNotIn("@import", css)
        self.assertNotIn("http", css)

    def test_speech_layer_never_offers_sync_or_grading(self):
        text = (STATIC / "giong-noi.js").read_text(encoding="utf-8")
        self.assertIn('if (name === "tts")', text)
        self.assertIn('if (name === "dictation")', text)
        self.assertIn("return Promise.resolve(null);", text)
        self.assertNotIn("fetch(", text)
        self.assertNotIn("XMLHttpRequest", text)

    def test_ielts_uses_the_site_speech_layer(self):
        text = (STATIC / "ielts.js").read_text(encoding="utf-8")
        self.assertIn("return window.otNenTang || null;", text)

    def test_cfa_has_no_second_h1(self):
        self.assertNotIn("<h1", (STATIC / "cfa.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
