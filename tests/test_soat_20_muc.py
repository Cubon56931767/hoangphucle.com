"""Soát trước khi lên mạng (10/12/2026): trang Điều khoản, mô tả riêng cho từng trang, Quyền riêng tư nói về LaTeX Editor."""
import re
import unittest

from test_app import SiteTestCase


def mo_ta(html):
    found = re.search(r'<meta name="description" content="([^"]*)"', html)
    return found.group(1) if found else None


class SoatTruocKhiLenMang(SiteTestCase):
    def test_trang_dieu_khoan(self):
        response = self.client.get("/dieu-khoan")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Không phải lời khuyên đầu tư", html)
        self.assertIn('id="latex"', html)
        self.assertNotIn("\u2014", html)

    def test_chan_trang_va_sitemap_co_dieu_khoan(self):
        self.assertIn('href="/dieu-khoan"', self.client.get("/rieng-tu").get_data(as_text=True))
        self.assertIn("/dieu-khoan", self.client.get("/sitemap.xml").get_data(as_text=True))

    def test_moi_trang_co_mo_ta_rieng(self):
        chung = mo_ta(self.client.get("/").get_data(as_text=True))
        self.assertTrue(chung)
        for path in ("/rieng-tu", "/dieu-khoan", "/latex"):
            with self.subTest(path=path):
                rieng = mo_ta(self.client.get(path).get_data(as_text=True))
                self.assertTrue(rieng)
                self.assertNotEqual(rieng, chung)

    def test_dang_ky_latex_dan_toi_dieu_khoan(self):
        html = self.client.get("/latex").get_data(as_text=True)
        self.assertIn('/dieu-khoan#latex', html)
        self.assertIn('/rieng-tu#latex', html)

    def test_quyen_rieng_tu_noi_ve_latex(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn('id="latex"', html)
        self.assertIn("latex_phien", html)
        self.assertNotIn("Máy tính lãi kép", html)


if __name__ == "__main__":
    unittest.main()
