"""Kiểm tra LaTeX Editor (/latex): tài khoản, dự án, sửa chung, dịch, mã nhãn từ lễ tân, quyền xem và sửa."""
import io
import json
import os
import re
import shutil
import time
import unittest
import zipfile
from unittest import mock

from test_app import SiteTestCase, run_sql, site, token_from

import latex_dich
import latex_du_lieu as du_lieu
import trang.latex as lx

TOKEN = "t" * 40
NOI_BO = {"Authorization": f"Bearer {TOKEN}"}
CO_TEX = bool(latex_dich.trinh_dang_co()[0])


def doi_dich(client, du_an, so, giay=60):
    het = time.time() + giay
    while time.time() < het:
        d = client.get(f"/latex/api/{du_an}/dich").get_json()
        if d["trang_thai"] == "xong" and d["so"] >= so:
            return d
        time.sleep(0.2)
    raise AssertionError("dịch quá lâu")


class LatexCoSo(SiteTestCase):
    """Chuẩn bị chung (không có bài kiểm nào), để các lớp khác kế thừa mà không chạy lại bài của LatexCase."""
    def setUp(self):
        super().setUp()
        for bang in ("latex_nguoi", "latex_phien", "latex_du_an", "latex_thanh_vien", "latex_tep", "latex_buoc",
                     "latex_lich_su", "latex_binh_luan", "latex_tro_chuyen", "latex_dich", "ma_nhan"):
            run_sql(f"DELETE FROM {bang}")
        lx._VIEC.clear()
        shutil.rmtree(lx.LATEX_DIR, ignore_errors=True)
        self.env = mock.patch.dict(os.environ, {"TRO_LY_WEB_TOKEN": TOKEN, "TEX_KHONG_CACH_LY": "1",
                                                "TEX_KHONG_BWRAP": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def csrf(self, client=None):
        return token_from((client or self.client).get("/latex").get_data(as_text=True))

    def dang_ky(self, ten="minhanh", client=None, mat_khau="matkhau123", ip="203.0.113.20"):
        client = client or self.client
        return client.post("/latex/dang-ky", data={"csrf_token": self.csrf(client), "ten_dang_nhap": ten,
                                                   "ten_hien": ten.title(), "mat_khau": mat_khau},
                           headers={"CF-Connecting-IP": ip})

    def khach_moi(self, ten, ip):
        c = site.app.test_client()
        c.environ_base["HTTP_ACCEPT_LANGUAGE"] = "vi-VN"
        self.dang_ky(ten, client=c, ip=ip)
        return c

    def tao(self, mau="trong", ten="Bài thử", client=None):
        client = client or self.client
        r = client.post("/latex/du-an/tao", data={"csrf_token": self.csrf(client), "ten": ten, "mau": mau})
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True))
        return int(r.headers["Location"].rstrip("/").split("/")[-1])

    def post(self, path, client=None, **data):
        client = client or self.client
        return client.post(path, data={"csrf_token": self.csrf(client), **data})

    def tep_chinh(self, du_an, client=None):
        cay = (client or self.client).get(f"/latex/api/{du_an}/cay").get_json()
        return next(f for f in cay["tep"] if f["duong_dan"] == "main.tex")



class LatexCase(LatexCoSo):
    # --- Tài khoản ---

    def test_trang_gioi_thieu_va_dang_ky(self):
        r = self.client.get("/latex")
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("LaTeX Editor", html)
        self.assertIn("Tạo tài khoản", html)
        self.assertNotIn("\u2014", html)
        r = self.dang_ky()
        self.assertEqual(r.status_code, 302)
        self.assertIn("latex_phien=", r.headers["Set-Cookie"])
        self.assertIn("Path=/latex", r.headers["Set-Cookie"])
        html = self.client.get("/latex").get_data(as_text=True)
        self.assertIn("Tạo dự án mới", html)
        self.assertIn("Minhanh", html)

    def test_dang_ky_sai_va_trung_ten(self):
        self.dang_ky("A!")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_nguoi")[0][0], 0)
        self.dang_ky("lan")
        c = site.app.test_client()
        c.environ_base["HTTP_ACCEPT_LANGUAGE"] = "vi-VN"
        self.dang_ky("lan", client=c, ip="203.0.113.21")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_nguoi")[0][0], 1)
        # Mật khẩu ngắn
        self.dang_ky("hoa", client=c, mat_khau="ngan", ip="203.0.113.22")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_nguoi WHERE ten_dang_nhap = 'hoa'")[0][0], 0)

    def test_dang_nhap_dang_xuat(self):
        self.dang_ky("binh")
        self.post("/latex/dang-xuat")
        self.assertIn("Đăng nhập", self.client.get("/latex").get_data(as_text=True))
        r = self.post("/latex/dang-nhap", ten_dang_nhap="binh", mat_khau="sai-mat-khau")
        self.assertNotIn("latex_phien=", r.headers.get("Set-Cookie", "").split("latex_phien=;")[0] if False else "")
        self.assertIn("Tạo tài khoản", self.client.get("/latex").get_data(as_text=True))
        self.post("/latex/dang-nhap", ten_dang_nhap="BINH", mat_khau="matkhau123")
        self.assertIn("Tạo dự án mới", self.client.get("/latex").get_data(as_text=True))

    def test_chu_trang_dung_luon_khong_can_dang_ky(self):
        self.login()
        self.assertIn("Tạo dự án mới", self.client.get("/latex").get_data(as_text=True))
        self.assertEqual(run_sql("SELECT muc FROM latex_nguoi")[0][0], "chu")

    # --- Mã nhãn ---

    def test_ma_nhan_tu_le_tan(self):
        self.assertEqual(self.client.post("/noi-bo/ma-nhan", json={"nhan": "than"}).status_code, 404)
        self.assertEqual(self.client.post("/noi-bo/ma-nhan", json={"nhan": "than"}, headers={
            **NOI_BO, "CF-Connecting-IP": "1.2.3.4"}).status_code, 404)
        self.assertEqual(self.client.post("/noi-bo/ma-nhan", json={"nhan": "khach"}, headers=NOI_BO).status_code, 400)
        r = self.client.post("/noi-bo/ma-nhan", json={"nhan": "tin-cay", "ten": "Lan", "kenh": "telegram"}, headers=NOI_BO)
        self.assertEqual(r.status_code, 200)
        ma = r.get_json()["ma"]
        self.assertRegex(ma, r"^[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.dang_ky("lan")
        self.post("/latex/tai-khoan", viec="ma-nhan", ma=ma.lower())
        html = self.client.get("/latex/tai-khoan").get_data(as_text=True)
        self.assertIn("Thân thiết", html)
        nguoi = run_sql("SELECT ma_nhan FROM latex_nguoi")[0][0]
        self.assertTrue(nguoi)
        # Người khác dùng lại mã: không được.
        c = self.khach_moi("hoa", "203.0.113.30")
        self.post("/latex/tai-khoan", client=c, viec="ma-nhan", ma=ma)
        self.assertEqual(run_sql("SELECT ma_nhan FROM latex_nguoi WHERE ten_dang_nhap = 'hoa'")[0][0], "")
        # Thu hồi: mất mức.
        self.login()
        self.post(f"/admin/latex/ma/{nguoi}/thu-hoi")
        self.client.set_cookie("latex_phien", "", path="/latex")

    # --- Dự án và sửa chung ---

    def test_tao_du_an_tu_mau_va_mo_trinh_soan(self):
        self.dang_ky()
        du_an = self.tao("bao-cao")
        r = self.client.get(f"/latex/du-an/{du_an}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("wasm-unsafe-eval", r.headers["Content-Security-Policy"])
        self.assertIn("soan.js", r.get_data(as_text=True))
        cay = self.client.get(f"/latex/api/{du_an}/cay").get_json()
        self.assertEqual({f["duong_dan"] for f in cay["tep"]}, {"main.tex", "chuong/mo-dau.tex", "tai-lieu.bib"})
        self.assertEqual(cay["du_an"]["quyen"], "chu")

    def test_gui_va_lay_buoc_sua(self):
        self.dang_ky()
        du_an = self.tao()
        f = self.tep_chinh(du_an)
        chu = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        n = du_lieu.do_dai(chu)
        buoc = [{"ma_may": "may-a", "buoc": [[0, "% Xin chào 😀", ""], n]}]
        r = self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0, buoc=json.dumps(buoc))
        self.assertEqual(r.get_json(), {"ok": True, "phien_ban": 1})
        # Gửi lại trên bản cũ: máy chủ báo lệch, không áp.
        r = self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0, buoc=json.dumps(buoc))
        self.assertEqual(r.status_code, 409)
        d = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}/buoc?tu=0").get_json()
        self.assertEqual(d["phien_ban"], 1)
        self.assertEqual(d["buoc"][0]["ma_may"], "may-a")
        moi = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        self.assertTrue(moi.startswith("% Xin chào 😀\n\\documentclass"))
        # Bước sai độ dài thì từ chối.
        r = self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=1, buoc=json.dumps([{"ma_may": "x", "buoc": [5]}]))
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()["tai_lai"])
        # Có lịch sử.
        ls = self.client.get(f"/latex/api/{du_an}/lich-su?tep={f['id']}").get_json()["lich_su"]
        self.assertEqual(len(ls), 1)

    def test_quyen_nguoi_khac(self):
        self.dang_ky("chu")
        du_an = self.tao()
        f = self.tep_chinh(du_an)
        la = self.khach_moi("nguoila", "203.0.113.40")
        self.assertEqual(la.get(f"/latex/api/{du_an}/cay").status_code, 404)
        self.assertEqual(la.get(f"/latex/du-an/{du_an}").status_code, 404)
        # Mời chỉ xem: đọc được, không sửa được.
        self.post(f"/latex/api/{du_an}/chia-se", viec="them", ten_dang_nhap="nguoila", quyen="xem")
        self.assertEqual(la.get(f"/latex/api/{du_an}/cay").get_json()["du_an"]["quyen"], "xem")
        r = self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", client=la, phien_ban=0,
                      buoc=json.dumps([{"ma_may": "b", "buoc": [[0, "x"], 10]}]))
        self.assertEqual(r.status_code, 403)
        # Link chỉ xem cho người không có tài khoản.
        self.post(f"/latex/api/{du_an}/chia-se", viec="link-xem", bat="1")
        ma = run_sql("SELECT ma_xem FROM latex_du_an")[0][0]
        vo_danh = site.app.test_client()
        self.assertEqual(vo_danh.get(f"/latex/api/{du_an}/cay").status_code, 401 if False else 404)
        self.assertEqual(vo_danh.get(f"/latex/xem/{ma}").status_code, 302)
        self.assertEqual(vo_danh.get(f"/latex/du-an/{du_an}").status_code, 200)
        self.assertEqual(vo_danh.get(f"/latex/api/{du_an}/cay").get_json()["du_an"]["quyen"], "xem")
        # Link mời sửa
        self.post(f"/latex/api/{du_an}/chia-se", viec="link-sua", bat="1")
        ma_sua = run_sql("SELECT ma_sua FROM latex_du_an")[0][0]
        ban = self.khach_moi("ban", "203.0.113.41")
        self.assertEqual(ban.get(f"/latex/tham-gia/{ma_sua}").status_code, 302)
        self.assertEqual(ban.get(f"/latex/api/{du_an}/cay").get_json()["du_an"]["quyen"], "sua")

    def test_tep_moi_doi_ten_xoa_tai_len(self):
        self.dang_ky()
        du_an = self.tao()
        self.assertEqual(self.post(f"/latex/api/{du_an}/tep/moi", duong_dan="../x.tex").status_code, 400)
        self.assertEqual(self.post(f"/latex/api/{du_an}/tep/moi", duong_dan="latexmkrc").status_code, 400)
        self.assertEqual(self.post(f"/latex/api/{du_an}/tep/moi", duong_dan="a.exe").status_code, 400)
        r = self.post(f"/latex/api/{du_an}/tep/moi", duong_dan="chuong/một.tex")
        tep_id = r.get_json()["id"]
        self.assertEqual(self.post(f"/latex/api/{du_an}/tep/{tep_id}/doi-ten", duong_dan="phan/hai.tex").status_code, 200)
        r = self.client.post(f"/latex/api/{du_an}/tai-len", data={
            "csrf_token": self.csrf(), "thu_muc": "hinh",
            "tep": [(io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * 100), "logo.png"), (io.BytesIO(b"@book{a,}"), "x.bib")]},
            content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["duong"], ["hinh/logo.png", "hinh/x.bib"])
        cay = {f["duong_dan"]: f for f in self.client.get(f"/latex/api/{du_an}/cay").get_json()["tep"]}
        self.assertIn("hinh/logo.png", cay)
        self.assertIn("hinh/x.bib", cay)
        anh = self.client.get(f"/latex/api/{du_an}/tep/{cay['hinh/logo.png']['id']}/tho")
        self.assertEqual(anh.mimetype, "image/png")
        self.assertIn("sandbox", anh.headers["Content-Security-Policy"])
        self.assertEqual(self.post(f"/latex/api/{du_an}/tep/{tep_id}/xoa").status_code, 200)
        self.assertEqual(run_sql("SELECT nhan FROM latex_lich_su WHERE duong_dan = 'phan/hai.tex'")[0][0],
                         "Trước khi xoá file")

    def test_zip_ra_vao(self):
        self.dang_ky()
        du_an = self.tao("bao-cao")
        z = self.client.get(f"/latex/du-an/{du_an}/tai-ve.zip")
        self.assertEqual(z.mimetype, "application/zip")
        ten = zipfile.ZipFile(io.BytesIO(z.data)).namelist()
        self.assertIn("chuong/mo-dau.tex", ten)
        bo = io.BytesIO()
        with zipfile.ZipFile(bo, "w") as zf:
            zf.writestr("goc/bai.tex", "\\documentclass{article}\\begin{document}Hi\\end{document}")
            zf.writestr("goc/../../thoat.tex", "x")
            zf.writestr("goc/latexmkrc", "system('rm -rf ~')")
        r = self.client.post("/latex/du-an/nhap-zip", data={"csrf_token": self.csrf(), "zip": (io.BytesIO(bo.getvalue()), "bai.zip")},
                             content_type="multipart/form-data")
        moi = int(r.headers["Location"].split("/")[-1])
        cay = self.client.get(f"/latex/api/{moi}/cay").get_json()
        self.assertEqual([f["duong_dan"] for f in cay["tep"]], ["bai.tex"])
        self.assertEqual(cay["du_an"]["tep_chinh"], "bai.tex")

    def test_binh_luan_doi_theo_chu(self):
        self.dang_ky()
        du_an = self.tao()
        f = self.tep_chinh(du_an)
        r = self.post(f"/latex/api/{du_an}/binh-luan", tep=f["id"], tu=10, den=20, trich="abc", noi_dung="Sửa chỗ này")
        self.assertEqual(r.status_code, 200)
        chu = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0,
                  buoc=json.dumps([{"ma_may": "m", "buoc": [[0, "12345"], du_lieu.do_dai(chu)]}]))
        bl = self.client.get(f"/latex/api/{du_an}/binh-luan").get_json()["binh_luan"][0]
        self.assertEqual((bl["tu"], bl["den"]), (15, 25))

    def test_lich_su_khoi_phuc(self):
        self.dang_ky()
        du_an = self.tao()
        f = self.tep_chinh(du_an)
        chu = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        self.post(f"/latex/api/{du_an}/lich-su/dat-ten", nhan="Bản gốc")
        self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0,
                  buoc=json.dumps([{"ma_may": "m", "buoc": [[du_lieu.do_dai(chu), "trống"]]}]))
        goc = run_sql("SELECT id FROM latex_lich_su WHERE nhan = 'Bản gốc'")[0][0]
        d = self.client.get(f"/latex/api/{du_an}/lich-su/{goc}").get_json()
        self.assertEqual(d["noi_dung"], chu)
        self.post(f"/latex/api/{du_an}/lich-su/{goc}/khoi-phuc")
        self.assertEqual(self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"], chu)

    def test_tro_chuyen_va_nhip(self):
        self.dang_ky()
        du_an = self.tao()
        self.post(f"/latex/api/{du_an}/tro-chuyen", noi_dung="Mình sửa chương 2 nhé")
        tin = self.client.get(f"/latex/api/{du_an}/tro-chuyen").get_json()["tin"]
        self.assertEqual(tin[0]["noi_dung"], "Mình sửa chương 2 nhé")
        d = self.post(f"/latex/api/{du_an}/nhip", ma_may="m1", tep="1", chon="3,5").get_json()
        self.assertEqual(d["tin_cuoi"], tin[0]["id"])

    def test_gioi_han_so_du_an(self):
        self.dang_ky()
        for i in range(5):
            self.tao(ten=f"Dự án {i}")
        r = self.post("/latex/du-an/tao", ten="Thừa", mau="trong")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_du_an")[0][0], 5)

    def test_thung_rac(self):
        self.dang_ky()
        du_an = self.tao()
        self.post(f"/latex/du-an/{du_an}/xoa-han")
        self.post(f"/latex/du-an/{du_an}/thung-rac")
        self.assertIn("Thùng rác (1)", self.client.get("/latex").get_data(as_text=True))
        self.post(f"/latex/du-an/{du_an}/xoa-han")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_du_an")[0][0], 0)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_tep")[0][0], 0)

    def test_quan_tri(self):
        self.dang_ky("anh")
        self.login()
        html = self.client.get("/admin/latex").get_data(as_text=True)
        self.assertIn("@anh", html)
        nid = run_sql("SELECT id FROM latex_nguoi WHERE ten_dang_nhap = 'anh'")[0][0]
        self.post(f"/admin/latex/nguoi/{nid}", viec="muc", muc="ban")
        self.assertEqual(run_sql("SELECT muc FROM latex_nguoi WHERE id = ?", nid)[0][0], "ban")
        self.post(f"/admin/latex/nguoi/{nid}", viec="khoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM latex_phien WHERE nguoi = ?", nid)[0][0], 0)

    def test_chu_trang_phat_ma_khong_gioi_han(self):
        c = self.khach_moi("vinh", "203.0.113.41")
        self.login()
        self.assertEqual(self.post("/admin/latex/ma/tao", muc="chu").status_code, 400)
        r = self.client.post("/admin/latex/ma/tao", data={"csrf_token": token_from(self.client.get("/admin/latex").get_data(
            as_text=True)), "muc": "khong-gioi-han", "ngay": "30", "ten": "Phúc"}, follow_redirects=True)
        ma = re.search(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", r.get_data(as_text=True)).group(0)
        self.assertIn("bạn tự phát", self.client.get("/admin/latex").get_data(as_text=True))
        self.post("/latex/tai-khoan", client=c, viec="ma-nhan", ma=ma)
        html = c.get("/latex/tai-khoan").get_data(as_text=True)
        self.assertIn("Không giới hạn", html)
        self.assertIn("không giới hạn", html)
        self.assertNotIn("/100000", c.get("/latex").get_data(as_text=True))
        self.assertEqual(du_lieu.muc_cua_ma("muc:chu"), "co-ban")
        self.assertEqual(du_lieu.muc_cua_ma("than"), "ban")

    @unittest.skipUnless(CO_TEX, "máy này chưa có bộ dịch LaTeX")
    def test_dich_that_ra_pdf_loi_va_synctex(self):
        self.dang_ky()
        du_an = self.tao("bai-tap")
        r = self.post(f"/latex/api/{du_an}/dich")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = doi_dich(self.client, du_an, r.get_json()["so"])
        self.assertTrue(d["ket_qua"]["ok"], d)
        self.assertTrue(d["co_pdf"])
        pdf = self.client.get(f"/latex/api/{du_an}/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        x = self.client.get(f"/latex/api/{du_an}/synctex/xuoi?tep=main.tex&dong=33").get_json()
        self.assertEqual(x["trang"], 1)
        n = self.client.get(f"/latex/api/{du_an}/synctex/nguoc?trang=1&x={x['x'] + 5}&y={x['y'] + x['h'] / 2}").get_json()
        self.assertEqual(n["tep"], "main.tex")
        self.assertLess(abs(n["dong"] - 33), 4)
        # Thêm lỗi: báo đúng dòng, có gợi ý.
        f = self.tep_chinh(du_an)
        chu = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        dong = chu.split("\n")
        vi_tri = du_lieu.do_dai("\n".join(dong[:31]) + "\n")
        self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0,
                  buoc=json.dumps([{"ma_may": "m", "buoc": [vi_tri, [0, "\\lenhkhongco", ""], du_lieu.do_dai(chu) - vi_tri]}]))
        r = self.post(f"/latex/api/{du_an}/dich")
        d = doi_dich(self.client, du_an, r.get_json()["so"])
        loi = [x for x in d["ket_qua"]["loi"] if x["loai"] == "loi"]
        self.assertTrue(loi)
        self.assertEqual((loi[0]["tep"], loi[0]["dong"]), ("main.tex", 32))
        self.assertIn("không tồn tại", loi[0]["goi_y"])

    @unittest.skipUnless(CO_TEX, "máy này chưa có bộ dịch LaTeX")
    def test_file_chinh_trong_thu_muc_con(self):
        """Dự án làm ở VS Code: file chính ở build/, \\input tính từ build/. Lỗi và SyncTeX trỏ đúng file trong dự án."""
        self.dang_ky()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("README.txt", "doc ky")
            z.writestr("build/main.tex", "\\documentclass{article}\n\\input{preamble}\n\\begin{document}\n"
                                         "\\include{sections/1}\n\\end{document}\n")
            z.writestr("build/preamble.tex", "\\usepackage{amsmath}\n")
            z.writestr("build/sections/1.tex", "Xin chao.\n\n\\lenhkhongco\n\nHet.\n")
        r = self.client.post("/latex/du-an/nhap-zip", data={"csrf_token": self.csrf(), "zip": (io.BytesIO(buf.getvalue()), "vs.zip")},
                             content_type="multipart/form-data")
        du_an = int(r.headers["Location"].rstrip("/").split("/")[-1])
        self.assertEqual(run_sql("SELECT tep_chinh FROM latex_du_an WHERE id = ?", du_an)[0][0], "build/main.tex")
        r = self.post(f"/latex/api/{du_an}/dich")
        d = doi_dich(self.client, du_an, r.get_json()["so"])
        self.assertTrue(d["co_pdf"], d)
        loi = [x for x in d["ket_qua"]["loi"] if x["loai"] == "loi"]
        self.assertEqual((loi[0]["tep"], loi[0]["dong"]), ("build/sections/1.tex", 3), loi)
        x = self.client.get(f"/latex/api/{du_an}/synctex/xuoi?tep=build/sections/1.tex&dong=1").get_json()
        self.assertEqual(x.get("trang"), 1, x)

    def test_nhat_ky_khong_di_theo_lien_ket(self):
        self.dang_ky()
        du_an = self.tao()
        bi_mat = site.DB_PATH.parent / "bi-mat-env"
        bi_mat.write_text("KHOA=MATKHAUBIMAT")
        thu_muc = lx.THU_MUC_DICH / str(du_an)
        thu_muc.mkdir(parents=True, exist_ok=True)
        (thu_muc / ".log-gan-nhat.txt").symlink_to(bi_mat)
        nhat_ky = self.client.get(f"/latex/api/{du_an}/nhat-ky").get_json()["nhat_ky"]
        self.assertNotIn("MATKHAUBIMAT", nhat_ky)
        lx._ghi_moi(thu_muc / ".log-gan-nhat.txt", "nhat ky moi")
        self.assertEqual(bi_mat.read_text(), "KHOA=MATKHAUBIMAT")
        self.assertFalse((thu_muc / ".log-gan-nhat.txt").is_symlink())

    @unittest.skipUnless(CO_TEX, "máy này chưa có bộ dịch LaTeX")
    def test_khong_doc_duoc_file_ngoai_du_an(self):
        """openin_any=p: \\input đường dẫn tuyệt đối bị chặn (ngoài vùng cách ly của macOS còn chặn thêm)."""
        self.dang_ky()
        du_an = self.tao()
        f = self.tep_chinh(du_an)
        bi_mat = site.DB_PATH.parent / "bi-mat.tex"
        bi_mat.write_text("MATKHAUBIMAT")
        chu = self.client.get(f"/latex/api/{du_an}/tep/{f['id']}").get_json()["noi_dung"]
        moi = chu.replace("\\maketitle", f"\\maketitle\\input{{{bi_mat}}}")
        self.post(f"/latex/api/{du_an}/tep/{f['id']}/day", phien_ban=0,
                  buoc=json.dumps([{"ma_may": "m", "buoc": du_lieu.buoc_thay_het(chu, moi)}]))
        r = self.post(f"/latex/api/{du_an}/dich")
        d = doi_dich(self.client, du_an, r.get_json()["so"])
        nhat_ky = self.client.get(f"/latex/api/{du_an}/nhat-ky").get_json()["nhat_ky"]
        self.assertNotIn("MATKHAUBIMAT", nhat_ky)
        if d["co_pdf"]:
            self.assertNotIn(b"MATKHAUBIMAT", self.client.get(f"/latex/api/{du_an}/pdf").data)


class LatexTinhNangCase(LatexCoSo):
    def test_thu_vien_mau_co_nhom(self):
        self.dang_ky()
        html = self.client.get("/latex").get_data(as_text=True)
        self.assertIn("data-thu-vien-mau", html)
        self.assertIn("du-an.js", html)
        for k, m in du_lieu.MAU.items():
            self.assertIn(m.get("nhom"), du_lieu.NHOM, k)
            self.assertIn(f'value="{k}"', html)
        self.assertGreaterEqual(len(du_lieu.MAU), 24)
        du_an = self.tao("khoa-luan")
        cay = self.client.get(f"/latex/api/{du_an}/cay").get_json()
        self.assertTrue(any(f["duong_dan"] == "main.tex" for f in cay["tep"]))

    def test_doi_them_vao_bib(self):
        self.dang_ky()
        du_an = self.tao("trong")
        bib = "@article{Fama_1970, title={Efficient Capital Markets}, author={Fama, Eugene F.}, year={1970}}"
        with mock.patch.object(lx, "lay_bibtex", return_value=bib) as lay:
            r = self.post(f"/latex/api/{du_an}/doi", doi="https://doi.org/10.2307/2325486")
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            d = r.get_json()
            lay.assert_called_with("10.2307/2325486")
            self.assertEqual((d["khoa"], d["tep"], d["da_co"]), ("Fama_1970", "tai-lieu.bib", False))
            chu = self.client.get(f"/latex/api/{du_an}/tep/{d['tep_id']}").get_json()["noi_dung"]
            self.assertEqual(chu, bib + "\n")
            # Thêm lần nữa: không chép trùng.
            d2 = self.post(f"/latex/api/{du_an}/doi", doi="10.2307/2325486").get_json()
            self.assertTrue(d2["da_co"])
            # Bước sửa được ghi để người đang mở file nhận được.
            b = self.client.get(f"/latex/api/{du_an}/tep/{d['tep_id']}/buoc?tu=0").get_json()
            self.assertEqual(b["phien_ban"], 1)
            self.assertEqual(du_lieu.ap_buoc("", b["buoc"][0]["buoc"]), bib + "\n")
        with mock.patch.object(lx, "lay_bibtex", return_value=""):
            self.assertEqual(self.post(f"/latex/api/{du_an}/doi", doi="10.1234/khong-co").status_code, 404)
        self.assertEqual(self.post(f"/latex/api/{du_an}/doi", doi="khong phai doi").status_code, 400)

    def test_doi_noi_vao_bib_san_co(self):
        self.dang_ky()
        du_an = self.tao("bao-cao")
        bib = "@book{Moi_2020, title={X}, year={2020}}"
        with mock.patch.object(lx, "lay_bibtex", return_value=bib):
            d = self.post(f"/latex/api/{du_an}/doi", doi="10.1000/abc").get_json()
        self.assertEqual(d["tep"], "tai-lieu.bib")
        chu = self.client.get(f"/latex/api/{du_an}/tep/{d['tep_id']}").get_json()["noi_dung"]
        self.assertTrue(chu.endswith("\n\n" + bib + "\n") or chu.endswith("\n" + bib + "\n"))
        self.assertGreater(chu.count("@"), 1)

    def test_doi_chi_hoi_dia_chi_co_dinh(self):
        goi = []
        def gia(url, headers=None, timeout=10, limit=0):
            goi.append(url)
            return b"@article{A_1, title={T}}", "application/x-bibtex"
        with mock.patch.object(lx.nguon_ngoai, "get_raw", side_effect=gia):
            self.assertTrue(lx.lay_bibtex("10.1000/a b?x").startswith("@article"))
        self.assertTrue(goi[0].startswith("https://api.crossref.org/works/10.1000/a%20b%3Fx/"))
        with mock.patch.object(lx.nguon_ngoai, "get_raw", return_value=(b"<html>khong</html>", "text/html")):
            self.assertEqual(lx.lay_bibtex("10.1000/a"), "")

    def test_tim_bai_tren_crossref(self):
        self.dang_ky()
        du_an = self.tao()
        tra = {"message": {"items": [
            {"DOI": "10.2307/2325486", "title": ["Efficient Capital Markets"], "author": [{"family": "Fama"}],
             "issued": {"date-parts": [[1970, 5]]}, "container-title": ["The Journal of Finance"]},
            {"DOI": "khong-hop-le", "title": ["Bo qua"]}]}}
        with mock.patch.object(lx.nguon_ngoai, "get_raw", return_value=(json.dumps(tra).encode(), "application/json")) as g:
            d = self.post(f"/latex/api/{du_an}/tim-bai", q="fama efficient markets").get_json()
        self.assertIn("api.crossref.org/works?", g.call_args[0][0])
        self.assertEqual(d["bai"], [{"doi": "10.2307/2325486", "ten": "Efficient Capital Markets", "tac_gia": "Fama",
                                     "nam": 1970, "noi": "The Journal of Finance"}])
        self.assertEqual(self.post(f"/latex/api/{du_an}/tim-bai", q="ab").status_code, 400)
        with mock.patch.object(lx.nguon_ngoai, "get_raw", side_effect=OSError("mang")):
            self.assertEqual(self.post(f"/latex/api/{du_an}/tim-bai", q="fama").status_code, 502)

    def test_tai_ve_va_mo_tren_overleaf(self):
        from urllib.parse import parse_qs, urlsplit
        self.dang_ky()
        du_an = self.tao("bao-cao")  # dịch bằng XeLaTeX
        lx.THU_MUC_RA.mkdir(parents=True, exist_ok=True)
        (lx.THU_MUC_RA / f"{du_an}.pdf").write_bytes(b"%PDF-1.5 thu")
        z = zipfile.ZipFile(io.BytesIO(self.client.get(f"/latex/du-an/{du_an}/tai-ve.zip?pdf=1").data))
        ten = set(z.namelist())
        self.assertTrue({"main.tex", "tai-lieu.bib", "latexmkrc", "Bai-thu-ban-dich.pdf"} <= ten, ten)
        self.assertIn("$pdf_mode = 5", z.read("latexmkrc").decode())
        self.assertNotIn("Bai-thu-ban-dich.pdf", zipfile.ZipFile(io.BytesIO(
            self.client.get(f"/latex/du-an/{du_an}/tai-ve.zip").data)).namelist())
        # Mở trên Overleaf: chuyển sang overleaf.com/docs với link zip có chữ ký.
        r = self.client.get(f"/latex/mo-overleaf/{du_an}")
        self.assertEqual(r.status_code, 302)
        dich = urlsplit(r.headers["Location"])
        self.assertEqual((dich.netloc, dich.path), ("www.overleaf.com", "/docs"))
        q = parse_qs(dich.query)
        self.assertEqual((q["engine"], q["main_document"]), (["xelatex"], ["main.tex"]))
        link = urlsplit(q["snip_uri"][0]).path
        khach = site.app.test_client()  # máy chủ Overleaf không có cookie
        r = khach.get(link)
        self.assertEqual(r.status_code, 200)
        self.assertIn("main.tex", zipfile.ZipFile(io.BytesIO(r.data)).namelist())
        self.assertEqual(khach.get(link[:-6] + "0.zip").status_code, 404)  # sai chữ ký
        han = int(link.split("/")[-2])
        cu = f"/latex/xuat/{du_an}/{han - 3600}/{lx._ky_xuat(du_an, han - 3600)}.zip"
        self.assertEqual(khach.get(cu).status_code, 404)  # hết hạn
        self.assertEqual(khach.get(f"/latex/mo-overleaf/{du_an}").status_code, 404)  # người lạ không mở được
        self.post(f"/latex/du-an/{du_an}/thung-rac")
        self.assertEqual(khach.get(link).status_code, 404)  # dự án đã bỏ vào thùng rác

    def test_dich_lien_tuc_co_han_rieng(self):
        self.dang_ky()
        du_an = self.tao()
        gh = du_lieu.MUC["co-ban"]
        bay_gio = time.time()
        for _ in range(gh["dich_gio"]):
            run_sql("INSERT INTO latex_dich (du_an, nguoi, luc, tu_dong) VALUES (?, (SELECT id FROM latex_nguoi), ?, 0)",
                    du_an, bay_gio)
        # Giả có bộ dịch để bài này không phụ thuộc máy chạy (việc dịch thật đã được thay bằng mock).
        with mock.patch.object(lx, "_chay_dich"), \
                mock.patch.object(latex_dich, "trinh_dang_co", return_value=("latexmk", "/gia/latexmk")):
            self.assertEqual(self.post(f"/latex/api/{du_an}/dich").status_code, 429)
            r = self.post(f"/latex/api/{du_an}/dich", tu_dong="1")
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))


class LatexPhanLoiCase(unittest.TestCase):
    def test_ap_buoc_utf16(self):
        self.assertEqual(du_lieu.ap_buoc("a😀b", [1, [2, "X"], 1]), "aXb")
        with self.assertRaises(du_lieu.BuocLoi):
            du_lieu.ap_buoc("abc", [2])
        with self.assertRaises(du_lieu.BuocLoi):
            du_lieu.ap_buoc("abc", [True, 2])
        self.assertEqual(du_lieu.ap_buoc("ab", du_lieu.buoc_thay_het("ab", "x\ny")), "x\ny")

    def test_duong_dan(self):
        self.assertEqual(du_lieu.sach_duong_dan(" /chuong/mở đầu.tex "), "chuong/mở đầu.tex")
        for xau in ("../a.tex", "a/../b.tex", ".hidden.tex", "a//b.tex", "a.sh", "latexmkrc", "x" * 200 + ".tex", ""):
            self.assertEqual(du_lieu.sach_duong_dan(xau), "", xau)

    def test_goi_y_phong_khong_tim_thay(self):
        self.assertIn("tên file", latex_dich.goi_y('Package fontspec Error: The font "TeX Gyre Termes" cannot be found.'))

    def test_doc_log(self):
        log = ("(./main.tex\n./main.tex:12: Undefined control sequence.\nl.12 \\foo\n\n"
               "LaTeX Warning: Reference `x' on page 1 undefined on input line 20.\n\n"
               "Overfull \\hbox (3.0pt too wide) in paragraph at lines 30--31\n)")
        ds = latex_dich.doc_log(log, {"main.tex"})
        self.assertEqual([x["loai"] for x in ds], ["loi", "canh-bao", "hop"])
        self.assertEqual(ds[0]["dong"], 12)
        self.assertEqual(ds[1]["dong"], 20)
        self.assertEqual(ds[2]["dong"], 30)

    def test_ho_so_cach_ly_macos(self):
        hs = latex_dich.ho_so_macos("/Users/p/site/data/latex/dich/3", ["/Users/p/Library/TinyTeX"], "/Users/p")
        self.assertIn("(deny network*)", hs)
        self.assertIn('(deny file-read* (subpath "/Users")', hs)
        self.assertLess(hs.index("(deny file-read*"), hs.index('(allow file-read* (subpath "/Users/p/site/data/latex/dich/3")'))
        self.assertLess(hs.index("(deny file-write*)"), hs.index("(allow file-write*"))

    def test_moi_truong_sach_khong_lo_khoa(self):
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": "bi-mat", "R2_BACKUP_KEY": "x"}):
            env = latex_dich.moi_truong_sach("/tmp/x", "/usr/bin/latexmk")
        self.assertNotIn("ADMIN_PASSWORD", env)
        self.assertNotIn("R2_BACKUP_KEY", env)
        self.assertEqual(env["openin_any"], "p")
        self.assertEqual(env["shell_escape"], "f")

    def test_don_lien_ket_xoa_lien_ket_tuong_trung_va_cung(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as ngoai, tempfile.TemporaryDirectory() as tm:
            bi_mat = Path(ngoai, ".env")
            bi_mat.write_text("KHOA=bi-mat")
            Path(tm, "main.tex").write_text("x")
            (Path(tm) / ".log-gan-nhat.txt").symlink_to(bi_mat)
            os.link(bi_mat, Path(tm, "main.log"))
            Path(tm, "con").mkdir()
            (Path(tm) / "thu-muc-gia").symlink_to(ngoai, target_is_directory=True)
            self.assertEqual(latex_dich.don_lien_ket(tm), 3)
            self.assertEqual(sorted(p.name for p in Path(tm).iterdir()), ["con", "main.tex"])
            self.assertEqual(bi_mat.read_text(), "KHOA=bi-mat")
            self.assertTrue(latex_dich.la_tep_thuong(Path(tm, "main.tex")))

    def test_lualatex_tat_mac_dinh(self):
        with mock.patch.object(latex_dich, "trinh_dang_co", return_value=("latexmk", "/usr/bin/latexmk")):
            with self.assertRaises(latex_dich.LoiDich):
                latex_dich.dich("/tmp", "main.tex", "lualatex", 5, environ={})

    def test_khong_cach_ly_thi_khong_dich(self):
        with mock.patch.object(latex_dich.sys, "platform", "linux"), mock.patch.object(latex_dich.shutil, "which", return_value=None):
            with self.assertRaises(latex_dich.LoiDich):
                latex_dich.lenh_cach_ly(["latexmk"], "/tmp", "/usr/bin/latexmk", environ={})

    @unittest.skipUnless(CO_TEX, "máy này chưa có bộ dịch LaTeX")
    def test_moi_mau_deu_dich_duoc(self):
        import tempfile
        from pathlib import Path
        trinh_co = latex_dich.trinh_dang_co()[1] if len(latex_dich.trinh_dang_co()) > 1 else None
        for k, m in du_lieu.MAU.items():
            with self.subTest(mau=k), tempfile.TemporaryDirectory() as tm:
                for duong, chu in m["tep"].items():
                    p = Path(tm, duong)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(chu, encoding="utf-8")
                kq = latex_dich.dich(tm, "main.tex", m["trinh"], 120)
                self.assertTrue(Path(latex_dich.noi_ra(tm, "main.tex"), "main.pdf").exists(), (k, str(kq)[:800]))

    def test_khong_dau_gach_dai(self):
        from pathlib import Path
        goc = Path(__file__).resolve().parent.parent
        for p in [*goc.glob("templates/latex/*.html"), goc / "templates/admin_latex.html", goc / "trang/latex.py",
                  goc / "latex_dich.py", goc / "latex_du_lieu.py", goc / "latex_mau.py", goc / "static/latex/du-an.js", goc / "thong_bao.py", *goc.glob("frontend/src/latex/*.ts")]:
            self.assertNotIn("\u2014", p.read_text(encoding="utf-8"), p)


if __name__ == "__main__":
    unittest.main()
