"""Mọi trang có bản đồ (/noi-da-di, /khach-ghe-tham, /bau-troi): dòng "Quần đảo Hoàng Sa và quần đảo Trường Sa là của
Việt Nam." nằm trên cùng, trước tiêu đề, chữ to (chủ trang dặn ngày 17 và 18/11/2026). Bản chữ cho curl cũng mở đầu bằng dòng đó."""
import unittest

import noi_da_di
from test_app import SiteTestCase

PAGES = (("/noi-da-di", "<h1>Nơi mình đã đến</h1>"), ("/khach-ghe-tham", "<h1>Khách ghé thăm</h1>"),
         ("/bau-troi", "<h1>Bầu trời Sài Gòn</h1>"))


class SovereigntyLineTests(SiteTestCase):
    def test_line_is_the_first_thing_on_every_map_page(self):
        for path, title in PAGES:
            with self.subTest(path=path):
                html = self.client.get(path, headers={"Accept": "text/html", "User-Agent": "Mozilla/5.0"}).get_data(as_text=True)
                self.assertEqual(html.count(noi_da_di.CHU_QUYEN), 1)
                line = html.index(noi_da_di.CHU_QUYEN)
                self.assertLess(line, html.index(title))
                self.assertLess(line, html.index('class="prompt"'))
                self.assertIn('class="bd-chu-quyen" role="note"', html)

    def test_text_versions_start_with_the_line(self):
        for path in ("/noi-da-di", "/khach-ghe-tham"):
            with self.subTest(path=path):
                text = self.client.get(path, headers={"User-Agent": "curl/8.0"}).get_data(as_text=True)
                body = [line for line in text.splitlines() if line.strip()]
                self.assertTrue(any(noi_da_di.CHU_QUYEN in line for line in body[:3]), body[:4])

    def test_line_is_set_large(self):
        css = open(noi_da_di.__file__.replace("noi_da_di.py", "frontend/styles/pages/ban-do.css"), encoding="utf-8").read()
        rule = css[css.index(".bd-chu-quyen {"):]
        self.assertIn("font-size: clamp(1.1rem", rule[:rule.index("}")])


if __name__ == "__main__":
    unittest.main()
