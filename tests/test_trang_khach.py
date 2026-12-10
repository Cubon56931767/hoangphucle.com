"""Kiểm tra /trang-khach/<mã>: trang lễ tân làm cho khách, bị khoá bằng CSP sandbox."""
import os
import shutil
import unittest

from test_app import SiteTestCase, site


class TrangKhachCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        site.TRANG_KHACH_DIR.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(site.TRANG_KHACH_DIR, ignore_errors=True)
        super().tearDown()

    def test_phat_trang_voi_csp_sandbox(self):
        (site.TRANG_KHACH_DIR / "ab12cd34.html").write_text("<!DOCTYPE html><h1>Chào</h1><script>1</script>", "utf-8")
        r = self.client.get("/trang-khach/ab12cd34")
        self.assertEqual(r.status_code, 200)
        self.assertIn("<h1>Chào</h1>", r.get_data(as_text=True))
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("sandbox allow-scripts", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertIn("form-action 'none'", csp)
        self.assertIn("noindex", r.headers.get("X-Robots-Tag", ""))
        self.assertNotIn("public", r.headers.get("Cache-Control", ""))

    def test_ma_sai_hoac_khong_co_tra_404(self):
        for duong in ("/trang-khach/khongco1", "/trang-khach/AB12CD34", "/trang-khach/..%2fsite", "/trang-khach/abc"):
            self.assertEqual(self.client.get(duong).status_code, 404, duong)

    def test_lien_ket_tuong_trung_bi_tu_choi(self):
        ngoai = site.TRANG_KHACH_DIR.parent / "bi-mat.html"
        ngoai.write_text("bí mật", "utf-8")
        os.symlink(ngoai, site.TRANG_KHACH_DIR / "zz99zz99.html")
        try:
            self.assertEqual(self.client.get("/trang-khach/zz99zz99").status_code, 404)
        finally:
            ngoai.unlink()

    def test_trang_khac_van_giu_csp_cu(self):
        r = self.client.get("/")
        self.assertNotIn("unsafe-inline", r.headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
