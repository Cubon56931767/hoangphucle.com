"""Kiểm tra /admin/trang-khach: chủ trang xem, ẩn, đăng lại và xoá trang khách lễ tân đăng."""
import json
import os
import shutil
import unittest

from test_app import SiteTestCase, site

AN = site.TRANG_KHACH_DIR / "da-an"


class QuanTriTrangKhachCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        site.TRANG_KHACH_DIR.mkdir(parents=True, exist_ok=True)
        (site.TRANG_KHACH_DIR / "ab12cd34.html").write_text("<!DOCTYPE html><h1>Lịch đi chơi</h1>", "utf-8")
        (site.TRANG_KHACH_DIR / "ab12cd34.json").write_text(json.dumps({
            "ma": "ab12cd34", "tieu_de": "Lịch <b>đi chơi</b>", "nguoi": "Bạn An", "nhan": "than",
            "kenh": "imessage", "luc": "2026-12-06T10:00:00.000Z",
        }), "utf-8")
        (site.TRANG_KHACH_DIR / "cu000001.html").write_text("<!DOCTYPE html><p>trang cũ</p>", "utf-8")

    def tearDown(self):
        shutil.rmtree(site.TRANG_KHACH_DIR, ignore_errors=True)
        super().tearDown()

    def test_chua_dang_nhap_thi_khong_vao_duoc(self):
        for duong in ("/admin/trang-khach", "/admin/trang-khach/ab12cd34/xem"):
            r = self.client.get(duong)
            self.assertEqual(r.status_code, 302, duong)
            self.assertTrue(r.headers["Location"].endswith("/admin"), duong)
        for viec in ("an", "hien", "xoa"):
            r = self.admin_post(f"/admin/trang-khach/ab12cd34/{viec}")
            self.assertEqual(r.status_code, 302)
        self.assertTrue((site.TRANG_KHACH_DIR / "ab12cd34.html").is_file())

    def test_thieu_csrf_bi_chan(self):
        self.login()
        self.assertEqual(self.client.post("/admin/trang-khach/ab12cd34/xoa").status_code, 400)
        self.assertTrue((site.TRANG_KHACH_DIR / "ab12cd34.html").is_file())

    def test_danh_sach_co_thong_tin_va_chu_duoc_thoat(self):
        self.login()
        r = self.client.get("/admin/trang-khach")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("Bạn An", html)
        self.assertIn("(Thân)", html)
        self.assertIn("qua iMessage", html)
        self.assertIn("&lt;b&gt;đi chơi&lt;/b&gt;", html)
        self.assertIn("cu000001", html)
        self.assertIn("Đang đăng: 2", html)
        self.assertIn("noindex", r.headers.get("X-Robots-Tag", ""))

    def test_trang_quan_tri_co_o_trang_khach(self):
        self.login()
        self.assertIn("/admin/trang-khach", self.client.get("/admin").get_data(as_text=True))

    def test_xem_truoc_giu_csp_sandbox(self):
        self.login()
        r = self.client.get("/admin/trang-khach/ab12cd34/xem")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Lịch đi chơi", r.get_data(as_text=True))
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("sandbox allow-scripts", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertIn("no-store", r.headers["Cache-Control"])

    def test_an_roi_dang_lai(self):
        self.login()
        self.admin_post("/admin/trang-khach/ab12cd34/an")
        self.assertFalse((site.TRANG_KHACH_DIR / "ab12cd34.html").exists())
        self.assertTrue((AN / "ab12cd34.html").is_file())
        self.assertTrue((AN / "ab12cd34.json").is_file())
        self.assertEqual(self.client.get("/trang-khach/ab12cd34").status_code, 404)
        html = self.client.get("/admin/trang-khach").get_data(as_text=True)
        self.assertIn("(đã ẩn)", html)
        self.assertIn("Đã ẩn: 1", html)
        # Trang đã ẩn chủ vẫn xem trước được.
        self.assertEqual(self.client.get("/admin/trang-khach/ab12cd34/xem").status_code, 200)
        self.admin_post("/admin/trang-khach/ab12cd34/hien")
        self.assertTrue((site.TRANG_KHACH_DIR / "ab12cd34.json").is_file())
        self.assertEqual(self.client.get("/trang-khach/ab12cd34").status_code, 200)

    def test_dang_lai_khong_de_trang_khac_cung_ma(self):
        self.login()
        self.admin_post("/admin/trang-khach/ab12cd34/an")
        (site.TRANG_KHACH_DIR / "ab12cd34.html").write_text("<!DOCTYPE html><p>mới</p>", "utf-8")
        self.admin_post("/admin/trang-khach/ab12cd34/hien")
        self.assertIn("mới", (site.TRANG_KHACH_DIR / "ab12cd34.html").read_text("utf-8"))
        self.assertTrue((AN / "ab12cd34.html").is_file())

    def test_xoa_han_ca_hai_file(self):
        self.login()
        self.admin_post("/admin/trang-khach/ab12cd34/xoa")
        self.assertFalse((site.TRANG_KHACH_DIR / "ab12cd34.html").exists())
        self.assertFalse((site.TRANG_KHACH_DIR / "ab12cd34.json").exists())
        self.assertEqual(self.client.get("/trang-khach/ab12cd34").status_code, 404)
        # Xoá được cả trang đã ẩn.
        self.admin_post("/admin/trang-khach/cu000001/an")
        self.admin_post("/admin/trang-khach/cu000001/xoa")
        self.assertFalse((AN / "cu000001.html").exists())

    def test_ma_sai_tra_404_va_khong_dung_file_ngoai(self):
        self.login()
        ngoai = site.TRANG_KHACH_DIR.parent / "bi-mat.html"
        ngoai.write_text("bí mật", "utf-8")
        os.symlink(ngoai, site.TRANG_KHACH_DIR / "zz99zz99.html")
        try:
            for duong in ("/admin/trang-khach/..%2fbi-mat/xem", "/admin/trang-khach/AB12CD34/xem",
                          "/admin/trang-khach/zz99zz99/xem", "/admin/trang-khach/da-an/xem"):
                self.assertEqual(self.client.get(duong).status_code, 404, duong)
            self.assertNotIn("zz99zz99", self.client.get("/admin/trang-khach").get_data(as_text=True))
            self.admin_post("/admin/trang-khach/zz99zz99/an")
            self.assertFalse((AN / "zz99zz99.html").exists())
            self.admin_post("/admin/trang-khach/zz99zz99/xoa")
            self.assertFalse(os.path.lexists(site.TRANG_KHACH_DIR / "zz99zz99.html"))
            self.assertTrue(ngoai.is_file())
        finally:
            ngoai.unlink()

    def test_thong_tin_hong_van_hien_trang(self):
        (site.TRANG_KHACH_DIR / "ab12cd34.json").write_text("{không phải json", "utf-8")
        self.login()
        r = self.client.get("/admin/trang-khach")
        self.assertEqual(r.status_code, 200)
        self.assertIn("ab12cd34", r.get_data(as_text=True))

    def _lab(self):
        thu_muc = site.TRANG_KHACH_DIR / "retirement-lab"
        (thu_muc / "fonts").mkdir(parents=True)
        (thu_muc / "index.html").write_text("<!DOCTYPE html><title>Retirement &amp; lab</title><h1>Lab</h1>", "utf-8")
        (thu_muc / "lab.css").write_text("h1{}", "utf-8")
        (thu_muc / "fonts" / "a.woff2").write_bytes(b"x" * 3000)
        return thu_muc

    def test_trang_nhieu_file_hien_trong_danh_sach(self):
        self._lab()
        self.login()
        html = self.client.get("/admin/trang-khach").get_data(as_text=True)
        self.assertIn("Retirement &amp; lab", html)
        self.assertIn("trang nhiều file", html)
        self.assertIn('href="/trang-khach/retirement-lab/"', html)
        self.assertIn("Đang đăng: 3", html)
        r = self.client.get("/admin/trang-khach/retirement-lab/xem")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/trang-khach/retirement-lab/"))

    def test_an_dang_lai_va_xoa_trang_nhieu_file(self):
        thu_muc = self._lab()
        self.login()
        self.admin_post("/admin/trang-khach/retirement-lab/an")
        self.assertFalse(thu_muc.exists())
        self.assertTrue((AN / "retirement-lab" / "index.html").is_file())
        self.assertEqual(self.client.get("/trang-khach/retirement-lab/").status_code, 404)
        html = self.client.get("/admin/trang-khach").get_data(as_text=True)
        self.assertIn("Đăng lại để xem", html)
        self.assertNotIn('href="/admin/trang-khach/retirement-lab/xem"', html)
        self.admin_post("/admin/trang-khach/retirement-lab/hien")
        self.assertEqual(self.client.get("/trang-khach/retirement-lab/").status_code, 200)
        self.admin_post("/admin/trang-khach/retirement-lab/xoa")
        self.assertFalse(thu_muc.exists())
        self.assertEqual(self.client.get("/trang-khach/retirement-lab/").status_code, 404)
        self.assertTrue((site.TRANG_KHACH_DIR / "ab12cd34.html").is_file())

    def test_khong_dung_toi_thu_muc_da_an_hay_lien_ket(self):
        self.login()
        AN.mkdir(parents=True, exist_ok=True)
        (AN / "index.html").write_text("x", "utf-8")
        ngoai = site.TRANG_KHACH_DIR.parent / "ngoai-trang"
        ngoai.mkdir()
        (ngoai / "index.html").write_text("bí mật", "utf-8")
        os.symlink(ngoai, site.TRANG_KHACH_DIR / "lien-ket")
        try:
            html = self.client.get("/admin/trang-khach").get_data(as_text=True)
            self.assertNotIn("lien-ket", html)
            self.admin_post("/admin/trang-khach/da-an/xoa")
            self.assertTrue(AN.is_dir())
            self.admin_post("/admin/trang-khach/lien-ket/an")
            self.assertTrue((ngoai / "index.html").is_file())
            self.admin_post("/admin/trang-khach/lien-ket/xoa")
            self.assertTrue((ngoai / "index.html").is_file())
        finally:
            shutil.rmtree(ngoai, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
