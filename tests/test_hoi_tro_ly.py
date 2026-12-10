"""Kiểm tra Hỏi trợ lý AI (/tro-ly): khách nhắn, lễ tân lấy tin và trả lời qua đường nội bộ, quản trị đọc và trả lời."""
import os
import time
import unittest
from unittest import mock

from datetime import datetime, timedelta

from test_app import SiteTestCase, patch_site, run_sql, site, token_from

import trang.hoi_tro_ly as tl

TOKEN = "t" * 40
NOI_BO = {"Authorization": f"Bearer {TOKEN}"}
TRINH_DUYET = {"User-Agent": "Mozilla/5.0 (iPhone) Safari", "Accept-Language": "vi-VN,vi;q=0.9",
               "CF-Connecting-IP": "203.0.113.7"}


class HoiTroLyCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM tro_ly_tin")
        run_sql("DELETE FROM meeting_requests")
        run_sql("DELETE FROM attempts")
        tl._lan_hoi["luc"] = 0.0
        self.env = mock.patch.dict(os.environ, {"TRO_LY_WEB_TOKEN": TOKEN})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def gui(self, noi_dung="Chào trợ lý", client=None, **extra):
        client = client or self.client
        csrf = token_from(client.get("/tro-ly").get_data(as_text=True))
        data = {"csrf_token": csrf, "noi_dung": noi_dung, **extra}
        return client.post("/tro-ly/gui", data=data, headers=TRINH_DUYET)

    def cho(self, sau=0, headers=None):
        return self.client.get(f"/noi-bo/tro-ly/cho?sau={sau}", headers=headers if headers is not None else NOI_BO)

    def tra(self, phien, noi_dung, headers=None):
        return self.client.post("/noi-bo/tro-ly/tra", json={"phien": phien, "noi_dung": noi_dung},
                                headers=headers if headers is not None else NOI_BO)

    def test_trang_mo_duoc_va_co_loi_chao(self):
        r = self.client.get("/tro-ly")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("Hỏi trợ lý AI", html)
        self.assertIn("Trợ lý đang nghỉ", html)
        self.assertIn("tro-ly.js", html)
        self.assertNotIn("\u2014", html)

    def test_gui_roi_le_tan_lay_va_tra_loi(self):
        r = self.gui("Phúc có rảnh tối nay không?")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["tin"][0]["ai"], "khach")
        self.assertFalse(data["dang_truc"])

        r = self.cho()
        self.assertEqual(r.status_code, 200)
        tin = r.get_json()["tin"]
        self.assertEqual(len(tin), 1)
        self.assertEqual(tin[0]["noi_dung"], "Phúc có rảnh tối nay không?")
        phien = tin[0]["phien"]
        self.assertRegex(phien, r"^[0-9a-f]{32}$")
        self.assertEqual(r.get_json()["moi_nhat"], tin[0]["id"])

        self.assertEqual(self.tra(phien, "Mình là trợ lý AI của Phúc. Tối nay Phúc bận.").status_code, 200)
        moi = self.client.get(f"/tro-ly/tin?sau={tin[0]['id']}").get_json()
        self.assertTrue(moi["dang_truc"])
        self.assertEqual([t["ai"] for t in moi["tin"]], ["tro-ly"])
        self.assertIn("Tối nay Phúc bận", moi["tin"][0]["noi_dung"])
        # Tin đã lấy thì lần sau (sau=id cuối) không lấy lại.
        self.assertEqual(self.cho(sau=tin[0]["id"]).get_json()["tin"], [])

    def test_khach_khac_khong_thay_tin_cua_nhau(self):
        self.gui("Tin riêng của khách A")
        other = site.app.test_client()
        other.environ_base["HTTP_ACCEPT_LANGUAGE"] = "vi-VN"
        self.assertEqual(other.get("/tro-ly/tin").get_json()["tin"], [])
        self.assertNotIn("Tin riêng của khách A", other.get("/tro-ly").get_data(as_text=True))
        self.assertIn("Tin riêng của khách A", self.client.get("/tro-ly").get_data(as_text=True))

    def test_noi_bo_dong_khi_khong_dung_dieu_kien(self):
        self.gui()
        phien = self.cho().get_json()["tin"][0]["phien"]
        # Sai token, không có token, đi qua Cloudflare: đều 404, không lộ là có đường này.
        self.assertEqual(self.cho(headers={"Authorization": "Bearer " + "x" * 40}).status_code, 404)
        self.assertEqual(self.cho(headers={}).status_code, 404)
        self.assertEqual(self.cho(headers={**NOI_BO, "CF-Connecting-IP": "203.0.113.9"}).status_code, 404)
        self.assertEqual(self.cho(headers={**NOI_BO, "CF-Ray": "abc"}).status_code, 404)
        self.assertEqual(self.tra(phien, "giả", headers={**NOI_BO, "X-Forwarded-For": "1.2.3.4"}).status_code, 404)
        self.assertEqual(self.client.get("/noi-bo/tro-ly/cho", headers=NOI_BO,
                                         environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code, 404)
        with mock.patch.dict(os.environ, {"TRO_LY_WEB_TOKEN": "ngan"}):
            self.assertEqual(self.cho(headers={"Authorization": "Bearer ngan"}).status_code, 404)

    def test_le_tan_khong_mo_duoc_phien_moi(self):
        self.assertEqual(self.tra("a" * 32, "Chào bạn lạ").status_code, 404)
        self.assertEqual(self.tra("khong-hop-le", "x").status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM tro_ly_tin")[0][0], 0)

    def test_o_bay_va_may_tu_dong(self):
        r = self.gui("spam", website="http://x")
        self.assertTrue(r.get_json()["ok"])
        csrf = token_from(self.client.get("/tro-ly").get_data(as_text=True))
        r = self.client.post("/tro-ly/gui", data={"csrf_token": csrf, "noi_dung": "spam"},
                             headers={**TRINH_DUYET, "User-Agent": "python-requests/2.32"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM tro_ly_tin")[0][0], 0)

    def test_thieu_csrf_bi_chan(self):
        self.assertEqual(self.client.post("/tro-ly/gui", data={"noi_dung": "x"}, headers=TRINH_DUYET).status_code, 400)

    def test_tin_trong_hay_qua_dai(self):
        self.assertEqual(self.gui("   ").status_code, 400)
        self.assertEqual(self.gui("a" * (tl.NOI_DUNG_TOI_DA + 1)).status_code, 400)

    def test_gioi_han_moi_phut(self):
        for i in range(tl.GIOI_HAN[0][0]):
            self.assertEqual(self.gui(f"tin {i}").status_code, 200)
        self.assertEqual(self.gui("thêm một tin").status_code, 429)

    def test_tran_moi_ngay(self):
        with mock.patch.object(tl, "TIN_NGAY_TOI_DA", 1):
            self.assertEqual(self.gui("một").status_code, 200)
            self.assertEqual(self.gui("hai").status_code, 429)

    def test_dang_truc_khi_le_tan_vua_hoi(self):
        self.cho()
        self.assertIn("Trợ lý đang trực", self.client.get("/tro-ly").get_data(as_text=True))
        tl._lan_hoi["luc"] = time.time() - tl.TRUC_GIAY - 1
        self.assertIn("Trợ lý đang nghỉ", self.client.get("/tro-ly").get_data(as_text=True))

    def test_le_tan_nghi_thi_bao_phuc(self):
        bao = mock.Mock(enabled=True)
        with mock.patch.object(site.dich_vu, "telegram_client", bao):
            self.gui("Có ai không?")
        bao.notify.assert_called_once()
        self.assertNotIn("Có ai không?", bao.notify.call_args[0][0])
        bao.reset_mock()
        self.cho()
        with mock.patch.object(site.dich_vu, "telegram_client", bao):
            self.gui("Lần này lễ tân đang trực")
        bao.notify.assert_not_called()

    def test_tin_cu_tu_xoa(self):
        run_sql("INSERT INTO tro_ly_tin (phien, ai, noi_dung, luc) VALUES (?, 'khach', 'cũ', '2020-01-01T00:00:00+00:00')",
                "b" * 32)
        self.gui("mới")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM tro_ly_tin WHERE noi_dung = 'cũ'")[0][0], 0)

    def test_quan_tri_doc_tra_loi_xoa(self):
        self.assertEqual(self.client.get("/admin/tro-ly").status_code, 302)
        self.gui("Cho mình xin email của Phúc")
        phien = self.cho().get_json()["tin"][0]["phien"]
        admin = site.app.test_client()
        self.login(client=admin)
        html = admin.get("/admin/tro-ly").get_data(as_text=True)
        self.assertIn("Cho mình xin email của Phúc", html)
        self.assertIn("/admin/tro-ly", admin.get("/admin").get_data(as_text=True))
        csrf = token_from(html)
        admin.post(f"/admin/tro-ly/{phien}/tra-loi", data={"csrf_token": csrf, "noi_dung": "Phúc đây, bạn nhắn qua trang Liên hệ nhé"})
        moi = self.client.get("/tro-ly/tin").get_json()["tin"]
        self.assertEqual(moi[-1]["ai"], "phuc")
        self.assertEqual(moi[-1]["ten"], "Phúc")
        admin.post(f"/admin/tro-ly/{phien}/xoa", data={"csrf_token": csrf})
        self.assertEqual(run_sql("SELECT COUNT(*) FROM tro_ly_tin")[0][0], 0)

    def test_bua_ta_dua_cau_phuc_tra_loi_vao_khung_chat(self):
        self.gui("Cho mình hỏi Phúc một chuyện")
        phien = self.cho().get_json()["tin"][0]["phien"]
        r = self.client.post("/noi-bo/tro-ly/phuc-tra", json={"phien": phien, "noi_dung": "Phúc đây, mình trả lời nè"},
                             headers=NOI_BO)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        moi = self.client.get("/tro-ly/tin").get_json()["tin"]
        self.assertEqual((moi[-1]["ai"], moi[-1]["ten"]), ("phuc", "Phúc"))
        # Không mở được phiên mới, không qua Cloudflare, không sai token.
        self.assertEqual(self.client.post("/noi-bo/tro-ly/phuc-tra", json={"phien": "c" * 32, "noi_dung": "x"},
                                          headers=NOI_BO).status_code, 404)
        self.assertEqual(self.client.post("/noi-bo/tro-ly/phuc-tra", json={"phien": phien, "noi_dung": "x"},
                                          headers={**NOI_BO, "CF-Ray": "abc"}).status_code, 404)
        self.assertEqual(self.client.post("/noi-bo/tro-ly/phuc-tra", json={"phien": phien, "noi_dung": "x"},
                                          headers={"Authorization": "Bearer " + "x" * 40}).status_code, 404)
        self.assertEqual(self.client.post("/noi-bo/tro-ly/phuc-tra", json={"phien": phien, "noi_dung": "  "},
                                          headers=NOI_BO).status_code, 400)

    def ngay(self, days=3):
        return (datetime.now(site.TIMEZONE) + timedelta(days=days)).date().isoformat()

    def dat(self, **doi):
        data = {"ten": "Lan", "lien_lac": "lan@example.com", "noi_dung": "Hỏi về học bổng", "ngay": self.ngay(),
                "gio": "19:00", "phut": 30, "nguon": "Đặt qua trợ lý AI: trang web, nhãn khach", **doi}
        return self.client.post("/noi-bo/tro-ly/hen/dat", json=data, headers=NOI_BO)

    def test_le_tan_xem_gio_trong(self):
        r = self.client.get(f"/noi-bo/tro-ly/hen/trong?tu={self.ngay()}&so_ngay=2&phut=60", headers=NOI_BO)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["phut"], 60)
        self.assertEqual(d["ngay"][0]["ngay"], self.ngay())
        self.assertIn("19:00", d["ngay"][0]["gio"])
        self.assertNotIn("20:30", d["ngay"][0]["gio"])  # 20:30 + 60 phút quá 21:00
        self.assertEqual(self.client.get("/noi-bo/tro-ly/hen/trong", headers={}).status_code, 404)
        with patch_site("send_owner"):
            self.assertEqual(self.dat().status_code, 200)
        gio = self.client.get(f"/noi-bo/tro-ly/hen/trong?tu={self.ngay()}&so_ngay=1", headers=NOI_BO).get_json()
        self.assertNotIn("19:00", gio["ngay"][0]["gio"])
        self.assertIn("20:00", gio["ngay"][0]["gio"])

    def test_le_tan_dat_lich_hen(self):
        with patch_site("send_owner") as bao:
            r = self.dat()
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertTrue(d["link"].startswith(site.SITE_URL + "/hen/"))
        self.assertEqual(d["bat_dau"], self.ngay() + "T19:00")
        chu = bao.call_args.args[0]
        self.assertIn("Đặt qua trợ lý AI: trang web, nhãn khach", chu)
        self.assertIn("Lan", chu)
        self.assertNotIn("lan@example.com", chu)
        self.assertEqual(bao.call_args.kwargs["buttons"][0], ("Nhận", f"hen:nhan:{d['so']}"))
        trang = self.client.get(d["link"].removeprefix(site.SITE_URL)).get_data(as_text=True)
        self.assertIn("đang chờ mình xác nhận", trang)
        self.assertNotIn("nhãn khach", trang)
        # Trùng giờ, thiếu liên lạc, sai thời lượng, ngoài giờ nhận: đều không đặt.
        with patch_site("send_owner") as bao:
            self.assertEqual(self.dat().status_code, 409)
            self.assertEqual(self.dat(gio="20:00", lien_lac="").status_code, 400)
            self.assertEqual(self.dat(gio="20:00", phut=25).status_code, 409)
            self.assertEqual(self.dat(gio="20:00", phut="30").status_code, 400)
            self.assertEqual(self.dat(gio="06:00").status_code, 409)
            self.assertEqual(self.dat(gio="20:00", ten="http://x.com").status_code, 400)
        bao.assert_not_called()
        self.assertEqual(run_sql("SELECT COUNT(*) FROM meeting_requests")[0][0], 1)
        self.assertEqual(self.client.post("/noi-bo/tro-ly/hen/dat", json={}, headers={**NOI_BO, "CF-Ray": "a"}).status_code, 404)

    def test_le_tan_dat_qua_nhieu_lich(self):
        with patch_site("send_owner"), mock.patch.object(tl, "HEN_TRO_LY_GIOI_HAN", ((1, 3600),)):
            self.assertEqual(self.dat().status_code, 200)
            self.assertEqual(self.dat(gio="20:00").status_code, 429)

    def test_gioi_thieu_chi_co_thong_tin_cong_khai(self):
        run_sql("INSERT INTO cv_entries (section, title, org, period) VALUES ('Học vấn', 'Cử nhân Kinh doanh', 'Đại học A', '2023-2027')")
        run_sql("INSERT INTO applications (school, program, status, note, hien, created_at) VALUES ('Trường B', 'MSc Finance', 'trung-tuyen', 'ghi chú riêng', 1, '2026-12-01')")
        run_sql("INSERT INTO applications (school, program, status, hien, created_at) VALUES ('Trường Ẩn', 'MSc', 'trung-tuyen', 0, '2026-12-01')")
        try:
            self.assertEqual(self.client.get("/noi-bo/tro-ly/gioi-thieu").status_code, 404)
            chu = self.client.get("/noi-bo/tro-ly/gioi-thieu", headers=NOI_BO).get_json()["gioi_thieu"]
            self.assertIn("Cử nhân Kinh doanh", chu)
            self.assertIn("Trường B, MSc Finance: Trúng tuyển", chu)
            self.assertNotIn("ghi chú riêng", chu)
            self.assertNotIn("Trường Ẩn", chu)
            self.assertIn("/lien-he", chu)
            self.assertLessEqual(len(chu), tl.GIOI_THIEU_TOI_DA)
            trang = self.client.get("/noi-bo/tro-ly/gioi-thieu", headers=NOI_BO).get_json()["trang"]
            ten = {t["ten"]: t for t in trang}
            self.assertEqual(ten["Góc trò chơi"]["url"], "https://hoangphucle.com/choi")
            self.assertIn("Sàn ảo", ten["Góc trò chơi"]["mo_ta"])
            self.assertEqual(trang[-1]["url"], "https://hoangphucle.com/trang")
            self.assertTrue(all(t["url"].startswith("https://hoangphucle.com") for t in trang))
        finally:
            run_sql("DELETE FROM cv_entries")
            run_sql("DELETE FROM applications")

    def test_chu_cua_khach_duoc_thoat(self):
        self.gui("<script>alert(1)</script>")
        html = self.client.get("/tro-ly").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
