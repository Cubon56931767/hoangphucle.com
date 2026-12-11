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

    def _trang_nhieu_file(self):
        thu_muc = site.TRANG_KHACH_DIR / "retirement-lab"
        (thu_muc / "fonts").mkdir(parents=True)
        (thu_muc / "index.html").write_text('<!DOCTYPE html><link rel="stylesheet" href="lab.css"><h1>Lab</h1>', "utf-8")
        (thu_muc / "lab.css").write_text("h1{color:red}", "utf-8")
        (thu_muc / "lab.js").write_text("1", "utf-8")
        (thu_muc / "vn30.json").write_text("{}", "utf-8")
        (thu_muc / "fonts" / "a.woff2").write_bytes(b"wOF2")
        (thu_muc / ".an.css").write_text("x", "utf-8")
        (thu_muc / "lam.py").write_text("x", "utf-8")
        return thu_muc

    def test_trang_nhieu_file_co_csp_self_va_sandbox(self):
        self._trang_nhieu_file()
        r = self.client.get("/trang-khach/retirement-lab")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.headers["Location"].endswith("/trang-khach/retirement-lab/"))
        r = self.client.get("/trang-khach/retirement-lab/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("<h1>Lab</h1>", r.get_data(as_text=True))
        csp = r.headers["Content-Security-Policy"]
        for phan in ("script-src 'self'", "style-src 'self'", "font-src 'self'", "connect-src 'self'",
                     "default-src 'none'", "sandbox allow-scripts", "form-action 'none'"):
            self.assertIn(phan, csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("Access-Control-Allow-Origin", r.headers)
        self.assertIn("noindex", r.headers.get("X-Robots-Tag", ""))

    def test_tep_tinh_cua_trang_nhieu_file(self):
        self._trang_nhieu_file()
        for duong, loai in (("lab.css", "text/css"), ("lab.js", "text/javascript"), ("vn30.json", "application/json"),
                            ("fonts/a.woff2", "font/woff2")):
            r = self.client.get(f"/trang-khach/retirement-lab/{duong}")
            self.assertEqual(r.status_code, 200, duong)
            self.assertEqual(r.mimetype, loai)
            self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "*")
            self.assertNotIn("public", r.headers.get("Cache-Control", ""))

    def test_trang_nhieu_file_chan_duong_la(self):
        thu_muc = self._trang_nhieu_file()
        ngoai = site.TRANG_KHACH_DIR.parent / "bi-mat.css"
        ngoai.write_text("bí mật", "utf-8")
        os.symlink(ngoai, thu_muc / "lien.css")
        try:
            for duong in ("/trang-khach/retirement-lab/.an.css", "/trang-khach/retirement-lab/lam.py",
                          "/trang-khach/retirement-lab/..%2f..%2fbi-mat.css", "/trang-khach/retirement-lab/../bi-mat.css",
                          "/trang-khach/retirement-lab/lien.css", "/trang-khach/retirement-lab/khong.css",
                          "/trang-khach/Retirement-lab/", "/trang-khach/da-an/", "/trang-khach/-lab/", "/trang-khach/khongco1/", "/trang-khach/retirement-lab/fonts"):
                self.assertEqual(self.client.get(duong).status_code, 404, duong)
        finally:
            ngoai.unlink()

    def test_trang_khac_van_giu_csp_cu(self):
        r = self.client.get("/")
        self.assertNotIn("unsafe-inline", r.headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
