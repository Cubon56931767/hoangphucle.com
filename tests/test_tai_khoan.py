"""Đăng nhập chung (trang/tai_khoan.py): /dang-nhap, /tai-khoan, nút ở thanh trên cùng, quay về đúng trang gốc."""
from test_app import run_sql, site
from test_latex import LatexCoSo

import trang.latex as lx


class DangNhapChungCase(LatexCoSo):
    def test_chua_dang_nhap_ghe_kiem_phien_roi_hien_form(self):
        r = self.client.get("/dang-nhap?sau=/tham-khao")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/latex/kiem-phien?sau=/tham-khao", r.headers["Location"])
        r = self.client.get(r.headers["Location"])
        self.assertIn("/dang-nhap?sau=/tham-khao", r.headers["Location"])
        self.assertIn("da_kiem=1", r.headers["Location"])
        trang = self.client.get(r.headers["Location"]).get_data(as_text=True)
        self.assertIn('name="sau" value="/tham-khao"', trang)
        self.assertIn('name="tu" value="chung"', trang)
        self.assertIn("Tài liệu tham khảo", trang)

    def test_dang_ky_tu_trang_chung_quay_ve_trang_goc(self):
        trang = self.client.get("/dang-nhap?da_kiem=1&sau=/the-gioi/cap-ve%3Fst%3D" + "a" * 32).get_data(as_text=True)
        r = self.client.post("/latex/dang-ky", data={"csrf_token": self.csrf(), "ten_dang_nhap": "minhanh",
                                                     "mat_khau": "matkhau123", "tu": "chung",
                                                     "sau": "/the-gioi/cap-ve?st=" + "a" * 32},
                             headers={"CF-Connecting-IP": "203.0.113.50"})
        self.assertIn("Bảng tin thế giới", trang)
        self.assertEqual(r.headers["Location"], "/the-gioi/cap-ve?st=" + "a" * 32)

    def test_sai_mat_khau_quay_lai_trang_chung(self):
        self.dang_ky()
        self.post("/latex/dang-xuat")
        r = self.post("/latex/dang-nhap", ten_dang_nhap="minhanh", mat_khau="sai-roi-nhe", tu="chung", sau="/tham-khao")
        self.assertEqual(r.headers["Location"], "/dang-nhap?sau=/tham-khao")
        r = self.post("/latex/dang-nhap", ten_dang_nhap="minhanh", mat_khau="matkhau123", tu="chung", sau="/tham-khao")
        self.assertEqual(r.headers["Location"], "/tham-khao")

    def test_da_dang_nhap_thi_di_thang(self):
        self.dang_ky()
        r = self.client.get("/dang-nhap?sau=/tham-khao")
        self.assertEqual(r.headers["Location"], "/tham-khao")
        self.assertEqual(self.client.get("/dang-nhap").headers["Location"], "/tai-khoan")
        # Lỗi cũ: /latex?sau=... khi đã đăng nhập giữ người ở danh sách dự án.
        r = self.client.get("/latex?sau=/the-gioi/cap-ve%3Fst%3D" + "b" * 32)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "/the-gioi/cap-ve?st=" + "b" * 32)
        self.assertEqual(self.client.get("/dang-nhap?sau=https://evil.example/").headers["Location"], "/tai-khoan")

    def test_cookie_cu_o_path_latex_duoc_chep_ra(self):
        """Phiên đặt trước 10/12/2026 nằm ở path /latex: trang khác không thấy, trước đây làm Bảng tin kẹt ở LaTeX."""
        self.dang_ky()
        ma = self.client.get_cookie(lx.COOKIE).value
        self.client.delete_cookie(lx.COOKIE)
        self.client.set_cookie(lx.COOKIE, ma, path="/latex")
        st = "c" * 32
        r = self.client.get(f"/the-gioi/cap-ve?st={st}")
        self.assertIn("/dang-nhap?sau=", r.headers["Location"])
        r = self.client.get(r.headers["Location"])
        self.assertIn("/latex/kiem-phien", r.headers["Location"])
        r = self.client.get(r.headers["Location"])
        self.assertEqual(r.headers["Location"], f"/the-gioi/cap-ve?st={st}")
        cookie = [c for c in r.headers.getlist("Set-Cookie") if c.startswith(lx.COOKIE + "=" + ma)]
        self.assertTrue(cookie and "Path=/;" in cookie[0] and "HttpOnly" in cookie[0], cookie)
        r = self.client.get(f"/the-gioi/cap-ve?st={st}")
        self.assertIn("/hpl/nhan?ma=", r.headers["Location"])

    def test_tai_khoan(self):
        self.assertEqual(self.client.get("/tai-khoan").headers["Location"], "/dang-nhap?sau=/tai-khoan")
        self.dang_ky()
        trang = self.client.get("/tai-khoan").get_data(as_text=True)
        self.assertIn("@minhanh", trang)
        self.assertIn("Cơ bản", trang)
        self.assertIn("/hpl/dang-nhap", trang)

    def test_thanh_tren_cung(self):
        trang = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="tai-khoan-btn"', trang)
        self.assertIn('/dang-nhap?sau=/', trang)
        self.assertIn(site.THE_GIOI_URL, trang)
        self.assertIn(">Thế giới</a>", trang)
        self.dang_ky()
        trang = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="tai-khoan-btn is-vao" href="/tai-khoan" aria-label=', trang)
        self.assertIn("Minhanh", trang)


class DangXuatChungCase(LatexCoSo):
    """Đăng xuất ở một chỗ là đăng xuất mọi chỗ: hoangphucle.com và Bảng tin thế giới (trang/the_gioi.py)."""
    TG = "the-gioi.hoangphucle.com"

    def setUp(self):
        super().setUp()
        for bang in ("the_gioi_phien", "the_gioi_ve"):
            run_sql(f"DELETE FROM {bang}")
        self.tg = site.app.test_client()

    def goi_tg(self, path, method="GET", **kw):
        return self.tg.open(path, method=method, base_url=f"https://{self.TG}", **kw)

    def vao_ca_hai(self):
        self.dang_ky()
        st = self.goi_tg("/hpl/dang-nhap").headers["Location"].split("st=")[1]
        r = self.client.get(f"/the-gioi/cap-ve?st={st}")
        self.assertIn("/hpl/nhan?ma=", r.headers["Location"])
        self.assertEqual(self.goi_tg("/hpl/nhan?ma=" + r.headers["Location"].split("ma=")[1]).status_code, 302)
        d = self.goi_tg("/hpl/toi").get_json()
        self.assertTrue(d["dang_nhap"])
        return d

    def test_dang_xuat_o_trang_chinh(self):
        self.vao_ca_hai()
        self.post("/latex/dang-xuat", sau="/")
        self.assertEqual(self.client.get("/tai-khoan").status_code, 302)
        self.assertFalse(self.goi_tg("/hpl/toi").get_json()["dang_nhap"])
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_phien")[0][0], 0)

    def test_dang_xuat_o_bang_tin(self):
        d = self.vao_ca_hai()
        r = self.goi_tg("/hpl/dang-xuat", "POST", headers={"X-HPL-CSRF": d["csrf"], "Origin": f"https://{self.TG}"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.goi_tg("/hpl/toi").get_json()["dang_nhap"])
        r = self.client.get("/tai-khoan")
        self.assertIn("/dang-nhap", r.headers["Location"])
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_phien")[0][0], 0)

    def test_doi_mat_khau_o_may_khac_cung_het_phien_bang_tin(self):
        self.vao_ca_hai()
        run_sql("DELETE FROM latex_phien")  # như đổi mật khẩu ở máy khác, hay chủ trang khoá phiên
        self.assertFalse(self.goi_tg("/hpl/toi").get_json()["dang_nhap"])

    def test_phien_cu_khong_gan_phien_chinh_thi_het(self):
        self.vao_ca_hai()
        run_sql("UPDATE the_gioi_phien SET phien_chinh = NULL")
        self.assertFalse(self.goi_tg("/hpl/toi").get_json()["dang_nhap"])
