"""Bảng tin thế giới: script tùy biến dashboard.html (the-gioi/tuy_bien.py) và liên kết từ các trang."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "the-gioi"))
import tuy_bien  # noqa: E402

GOC = """<!DOCTYPE html>
<html lang="en">
  <head>
    <title>Live World Map | World Monitor</title>
    <meta name="robots" content="index, follow" />
    <meta name="application-name" content="World Monitor" />
    <meta property="og:site_name" content="World Monitor" />
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/assets/main.js" nonce="wm-static-bootstrap"></script>
  </body>
</html>"""


class TuyBienTest(unittest.TestCase):
    def setUp(self):
        self.out = tuy_bien.tuy_bien(GOC, "abc123")

    def test_doi_ten_va_chan_lap_chi_muc(self):
        self.assertIn("<title>Bảng tin thế giới | hoangphucle.com (dựa trên World Monitor)</title>", self.out)
        self.assertIn('content="noindex, nofollow"', self.out)
        self.assertIn('og:site_name" content="Bảng tin thế giới"', self.out)

    def test_ghi_nguon_agpl_commit_va_chu_quyen(self):
        self.assertIn("commit gốc abc123", self.out)
        self.assertIn("AGPL-3.0", self.out)
        self.assertIn(tuy_bien.MA_NGUON, self.out)
        self.assertIn("Hoàng Sa và quần đảo Trường Sa là của Việt Nam", self.out)

    def test_script_mac_dinh_chay_truoc_app_va_co_nonce(self):
        mac_dinh = self.out.index("hpl-mac-dinh-v1")
        self.assertLess(mac_dinh, self.out.index('src="/assets/main.js"'))
        self.assertEqual(self.out.count('<script nonce="wm-static-bootstrap">'), 2)
        self.assertIn("q.get('lang')==='en'", self.out)

    def test_an_quang_cao_pro_va_giu_ten_tab(self):
        self.assertIn(".pro-banner,.pro-banner-slot{display:none!important}", self.out)
        self.assertIn("MutationObserver(ten)", self.out)

    def test_khong_tuy_bien_hai_lan(self):
        with self.assertRaises(SystemExit):
            tuy_bien.tuy_bien(self.out, "abc123")

    def test_thieu_nonce_thi_dung(self):
        with self.assertRaises(SystemExit):
            tuy_bien.tuy_bien(GOC.replace('nonce="wm-static-bootstrap"', ""), "abc123")

    def test_khong_co_gach_dai(self):
        for path in (ROOT / "the-gioi").iterdir():
            if path.is_file():
                self.assertNotIn("—", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
