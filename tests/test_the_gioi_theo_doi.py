"""Bảng tin thế giới: nút Follow lưu theo tài khoản (/hpl/theo-doi) và bản tin tuần (the_gioi_tuan.py)."""
import time
from datetime import datetime
from unittest import mock

from test_app import run_sql, site
from test_the_gioi_dang_nhap import HOST, TheGioiCoSo, WmGia

import the_gioi_tuan
import thong_bao
from gio import TIMEZONE


class TheoDoiTest(TheGioiCoSo):
    def setUp(self):
        super().setUp()
        for bang in ("the_gioi_theo_doi", "the_gioi_tin_tuan", "attempts"):
            run_sql(f"DELETE FROM {bang}")

    def theo(self, nuoc="MM", theo=True, csrf=True, **kw):
        h = {"X-HPL-CSRF": self.goi("/hpl/toi").get_json()["csrf"]} if csrf else {}
        h.update(kw.pop("headers", {}))
        return self.goi("/hpl/theo-doi", "POST", json={"nuoc": nuoc, "theo": theo}, headers=h, **kw)

    def test_chua_dang_nhap_401_co_cau_tieng_viet(self):
        r = self.goi("/hpl/theo-doi", "POST", json={"nuoc": "MM", "theo": True})
        self.assertEqual(r.status_code, 401)
        self.assertIn("đăng nhập", r.get_json()["loi"])
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_theo_doi")[0][0], 0)

    def test_chi_nhan_post(self):
        self.dang_nhap()
        self.assertEqual(self.goi("/hpl/theo-doi").status_code, 405)

    def test_thieu_hay_sai_csrf_403_va_khong_ghi(self):
        self.dang_nhap()
        self.assertEqual(self.theo(csrf=False).status_code, 403)
        self.assertEqual(self.theo(headers={"X-HPL-CSRF": "sai"}).status_code, 403)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_theo_doi")[0][0], 0)

    def test_nguon_la_403(self):
        self.dang_nhap()
        r = self.theo(headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)

    def test_theo_doi_roi_bo_theo_doi(self):
        nguoi = self.dang_nhap()
        self.assertEqual(self.goi("/hpl/toi").get_json()["theo_doi"], [])
        r = self.theo("MM")
        self.assertEqual((r.status_code, r.get_json()["theo_doi"]), (200, ["MM"]))
        self.theo("MM")  # bấm lại: không nhân đôi
        self.theo("VN")
        self.assertEqual(sorted(self.goi("/hpl/toi").get_json()["theo_doi"]), ["MM", "VN"])
        self.assertEqual(run_sql("SELECT nuoc FROM the_gioi_theo_doi WHERE nguoi = ? ORDER BY nuoc", nguoi), [("MM",), ("VN",)])
        r = self.theo("MM", False)
        self.assertEqual(r.get_json()["theo_doi"], ["VN"])
        self.assertEqual(self.theo("MM", False).status_code, 200)  # bỏ cái chưa theo dõi vẫn êm

    def test_ma_nuoc_khong_hop_le(self):
        self.dang_nhap()
        for ma in ("mm", "MMM", "M", "1A", "", None, "M;"):
            self.assertEqual(self.theo(ma).status_code, 400, ma)
        r = self.goi("/hpl/theo-doi", "POST", json={"nuoc": "MM", "theo": "co"},
                     headers={"X-HPL-CSRF": self.goi("/hpl/toi").get_json()["csrf"]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_theo_doi")[0][0], 0)

    def test_tran_so_nuoc(self):
        self.dang_nhap()
        for i in range(the_gioi_tuan.THEO_TOI_DA):
            self.assertEqual(self.theo("A" + chr(65 + i)).status_code, 200)
        r = self.theo("ZZ")
        self.assertEqual(r.status_code, 409)
        self.assertIn("tối đa", r.get_json()["loi"])
        self.assertEqual(self.theo("AA", False).status_code, 200)
        self.assertEqual(self.theo("ZZ").status_code, 200)

    def test_moi_nguoi_mot_danh_sach_rieng(self):
        self.dang_nhap(ten="an")
        self.theo("MM")
        self.tg = site.app.test_client()
        self.dang_nhap(ten="binh")
        self.assertEqual(self.goi("/hpl/toi").get_json()["theo_doi"], [])

    def test_kenh_tin_trong_toi(self):
        nguoi = self.dang_nhap()
        with mock.patch.object(thong_bao, "email_bat", return_value=False), \
                mock.patch.object(the_gioi_tuan, "co_telegram", return_value=False):
            self.assertEqual(self.goi("/hpl/toi").get_json()["kenh_tin"], "cho-bat-email")
        run_sql("UPDATE latex_nguoi SET tb_telegram = '123' WHERE id = ?", nguoi)
        with mock.patch.object(thong_bao, "email_bat", return_value=False), \
                mock.patch.object(the_gioi_tuan, "co_telegram", return_value=True):
            self.assertEqual(self.goi("/hpl/toi").get_json()["kenh_tin"], "telegram")
        run_sql("UPDATE latex_nguoi SET tb_email = 'a@example.com' WHERE id = ?", nguoi)
        with mock.patch.object(thong_bao, "email_bat", return_value=True), \
                mock.patch.object(the_gioi_tuan, "co_telegram", return_value=True):
            self.assertEqual(self.goi("/hpl/toi").get_json()["kenh_tin"], "email")  # email trước Telegram
        run_sql("UPDATE latex_nguoi SET tb_tat = 1 WHERE id = ?", nguoi)
        self.assertEqual(self.goi("/hpl/toi").get_json()["kenh_tin"], "tat")

    def test_duong_theo_doi_nam_trong_luat_tunnel(self):
        import re
        self.assertTrue(re.fullmatch(the_gioi_tuan_ingress(), "/hpl/theo-doi"))


def the_gioi_tuan_ingress():
    import trang.the_gioi as tg
    return tg.duong_ingress()


class BanTinTuanTest(TheGioiCoSo):
    THU_HAI_9H = datetime(2026, 12, 21, 9, 0, tzinfo=TIMEZONE)
    THU_HAI_7H = datetime(2026, 12, 21, 7, 0, tzinfo=TIMEZONE)
    CHU_NHAT = datetime(2026, 12, 27, 20, 0, tzinfo=TIMEZONE)

    def setUp(self):
        super().setUp()
        for bang in ("the_gioi_theo_doi", "the_gioi_tin_tuan"):
            run_sql(f"DELETE FROM {bang}")
        self.nguoi = self.tao_nguoi("hoa")
        for ma in ("MM", "VN"):
            run_sql("INSERT INTO the_gioi_theo_doi (nguoi, nuoc, tao) VALUES (?, ?, 'x')", self.nguoi, ma)
        self.email, self.tele, self.lay_goi = [], [], []

    def chay(self, bay_gio, lay=None, email_bat=False, co_tg=True):
        import sqlite3
        import test_app
        db = sqlite3.connect(test_app.site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row

        def lay_mac_dinh(ma):
            self.lay_goi.append(ma)
            return (f"Nước {ma}", f"Tình hình {ma}")
        try:
            with mock.patch.object(thong_bao, "email_bat", return_value=email_bat), \
                    mock.patch.object(the_gioi_tuan, "co_telegram", return_value=co_tg):
                return the_gioi_tuan.chay_tuan(
                    db, bay_gio, lay=lay or lay_mac_dinh,
                    gui_email=lambda *a: self.email.append(a), gui_telegram=lambda *a: self.tele.append(a))
        finally:
            db.close()

    def test_khong_co_kenh_thi_khong_gui_gi(self):
        self.assertEqual(self.chay(self.THU_HAI_9H, co_tg=False), 0)
        self.assertEqual((self.email, self.tele, self.lay_goi), ([], [], []))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_tin_tuan")[0][0], 0)  # có kênh sau đó thì còn gửi bù

    def test_telegram_moi_nuoc_mot_tin(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H), 1)
        self.assertEqual([t[0] for t in self.tele], ["777", "777"])
        self.assertIn("Tình hình MM", self.tele[0][1])
        self.assertIn("/?country=MM", self.tele[0][1])
        self.assertEqual(self.email, [])

    def test_email_neu_bat_resend_uu_tien_hon_telegram(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777', tb_email = 'hoa@example.com' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H, email_bat=True), 1)
        self.assertEqual(self.tele, [])
        self.assertEqual(len(self.email), 1)  # một thư gom hai nước
        dia_chi, tieu_de, chu, link = self.email[0]
        self.assertEqual(dia_chi, "hoa@example.com")
        self.assertIn("Nước MM", tieu_de)
        self.assertIn("Tình hình VN", chu)

    def test_email_chua_bat_thi_dung_telegram_du_co_email(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777', tb_email = 'hoa@example.com' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H, email_bat=False), 1)
        self.assertEqual((len(self.email), len(self.tele)), (0, 2))

    def test_moi_tuan_mot_lan_va_gui_bu(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_7H), 0)  # chưa tới 8 giờ sáng thứ Hai
        self.assertEqual(self.chay(self.THU_HAI_9H), 1)
        self.assertEqual(self.chay(self.THU_HAI_9H), 0)  # không gửi hai lần
        self.assertEqual(len(self.tele), 2)
        self.assertEqual(self.chay(datetime(2026, 12, 28, 9, 0, tzinfo=TIMEZONE)), 1)  # tuần sau gửi lại

    def test_noi_telegram_giua_tuan_thi_gui_bu(self):
        self.assertEqual(self.chay(self.THU_HAI_9H, co_tg=False), 0)
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.CHU_NHAT), 1)

    def test_tat_thong_bao_hay_bi_khoa_thi_bo_qua(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777', tb_tat = 1 WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H), 0)
        run_sql("UPDATE latex_nguoi SET tb_tat = 0, khoa = 1 WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H), 0)
        self.assertEqual(self.tele, [])

    def test_chua_co_ban_tin_thi_chua_danh_dau_xong_va_thu_lai_sau(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777' WHERE id = ?", self.nguoi)
        self.assertEqual(self.chay(self.THU_HAI_9H, lay=lambda ma: None), 0)
        self.assertEqual(run_sql("SELECT ok, lan FROM the_gioi_tin_tuan")[0], (0, 1))
        self.assertEqual(self.chay(self.THU_HAI_9H), 0)  # chưa đủ 6 giờ, chưa thử lại
        run_sql("UPDATE the_gioi_tin_tuan SET luc = ?", time.time() - the_gioi_tuan.CACH_LAN_THU - 1)
        self.assertEqual(self.chay(self.THU_HAI_9H), 1)
        self.assertEqual(run_sql("SELECT ok, lan FROM the_gioi_tin_tuan")[0], (1, 2))

    def test_gui_loi_thi_thu_toi_da_ba_lan(self):
        run_sql("UPDATE latex_nguoi SET tb_telegram = '777' WHERE id = ?", self.nguoi)
        import sqlite3
        import test_app

        def hong(*a):
            raise ValueError("Telegram: hỏng")
        for _ in range(5):
            db = sqlite3.connect(test_app.site.DB_PATH, isolation_level=None)
            db.row_factory = sqlite3.Row
            with mock.patch.object(the_gioi_tuan, "co_telegram", return_value=True):
                the_gioi_tuan.chay_tuan(db, self.THU_HAI_9H, lay=lambda m: ("X", "y"), gui_telegram=hong)
            db.close()
            run_sql("UPDATE the_gioi_tin_tuan SET luc = ?", time.time() - the_gioi_tuan.CACH_LAN_THU - 1)
        self.assertEqual(run_sql("SELECT ok, lan FROM the_gioi_tin_tuan")[0], (0, the_gioi_tuan.LAN_TOI_DA))

    def test_lay_ban_tin_goi_cong_noi_bo_kem_khoa_va_tieng_viet(self):
        self.assertIsNone(the_gioi_tuan.lay_ban_tin("MM"))  # bảng tin giả trả {"ok": true}, không có bản tin
        nhan = WmGia.nhan[-1]
        self.assertEqual(nhan["method"], "GET")
        self.assertIn("/api/intelligence/v1/get-country-intel-brief?country_code=MM&lang=vi", nhan["path"])
        self.assertEqual(nhan["headers"]["X-WorldMonitor-Key"], __import__("test_the_gioi_dang_nhap").KHOA)
        self.assertIsNone(the_gioi_tuan.lay_ban_tin("mm; DROP"))
        self.assertEqual(len([n for n in WmGia.nhan if "country_code" in n["path"]]), 1)  # mã sai không gọi ra ngoài
