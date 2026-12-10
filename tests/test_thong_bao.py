"""Thông báo khi được nhắc (@tên) ở LaTeX Editor: tìm tên, chỉ báo thành viên dự án, cài kênh, nối Telegram."""
import sqlite3
import time
import unittest
from unittest import mock

from test_app import run_sql, site
import test_latex

import bangtin
import thong_bao
import trang.latex as lx

WEBHOOK = "https://discord.com/api/webhooks/123456789012/" + "a" * 40


class TimNhacCase(unittest.TestCase):
    def test_tim_nhac(self):
        ung = {"minh": 1, "lan.anh": 2, "ha": 3}
        self.assertEqual(thong_bao.tim_nhac("Chào @Minh và @lan.anh, @minh lần nữa", ung), [1, 2])
        self.assertEqual(thong_bao.tim_nhac("Xem giúp @lan.anh.", ung), [2])
        self.assertEqual(thong_bao.tim_nhac("email a@minh.com, @khongco, (@ha)", ung), [3])

    def test_discord_chi_nhan_dia_chi_that(self):
        self.assertTrue(thong_bao.DISCORD.fullmatch(WEBHOOK))
        for xau in ("https://evil.com/api/webhooks/1/x", "http://discord.com/api/webhooks/123456/" + "a" * 30,
                    "https://discord.com.evil.com/api/webhooks/123456/" + "a" * 30, WEBHOOK + "/../x"):
            self.assertFalse(thong_bao.DISCORD.fullmatch(xau), xau)
        with self.assertRaises(ValueError):
            thong_bao.gui_discord("https://evil.com/x", "chào")

    def test_noi_telegram_qua_bot(self):
        db = sqlite3.connect(site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row
        run_sql("DELETE FROM latex_nguoi")
        run_sql("INSERT INTO latex_nguoi (ten_dang_nhap, ten_hien, mat_khau, tao) VALUES ('minh', 'Minh', '!', 'x')")
        nid = run_sql("SELECT id FROM latex_nguoi")[0][0]
        ma = thong_bao.ma_noi_telegram(db, nid)
        gui = []
        tin = {"update_id": 5, "message": {"chat": {"id": 4242, "type": "private"}, "from": {"id": 4242},
                                           "date": int(time.time()), "text": f"/start {ma}"}}
        offset = bangtin.process_updates(db, [tin], "1", lambda t: None, api=lambda m, p: gui.append(p),
                                         link=thong_bao.noi_telegram)
        self.assertEqual(offset, 6)
        self.assertEqual(run_sql("SELECT tb_telegram, tb_ma_tg FROM latex_nguoi")[0], ("4242", ""))
        self.assertEqual(gui[0]["chat_id"], 4242)
        self.assertIn("@minh", gui[0]["text"])
        # Dùng lại mã: hết hạn. Tin người lạ khác vẫn bị bỏ qua, không trả lời.
        gui.clear()
        bangtin.process_updates(db, [tin, {**tin, "update_id": 6, "message": {**tin["message"], "text": "chào"}}], "1",
                                lambda t: None, api=lambda m, p: gui.append(p), link=thong_bao.noi_telegram)
        self.assertEqual(len(gui), 1)
        self.assertIn("hết hạn", gui[0]["text"])
        db.close()


class NhacTrongDuAnCase(test_latex.LatexCoSo):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM latex_thong_bao")

    def chuan_bi(self):
        self.dang_ky("chudan")
        du_an = self.tao(ten="Luận văn")
        ban = self.khach_moi("banlam", "203.0.113.31")
        la = self.khach_moi("nguoila", "203.0.113.32")
        r = self.post(f"/latex/api/{du_an}/chia-se", viec="them", ten_dang_nhap="banlam", quyen="sua")
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        for ten in ("banlam", "nguoila"):
            run_sql("UPDATE latex_nguoi SET tb_discord = ? WHERE ten_dang_nhap = ?", WEBHOOK, ten)
        return du_an, ban, la

    def test_tro_chuyen_chi_bao_thanh_vien(self):
        du_an, ban, _ = self.chuan_bi()
        gui = []
        with mock.patch.object(thong_bao, "gui_discord", side_effect=lambda url, chu: gui.append(chu)), \
                mock.patch.object(thong_bao, "bao_nhac", side_effect=lambda *a, **k: thong_bao._bao_nhac(*a[:5])):
            d = self.post(f"/latex/api/{du_an}/tro-chuyen", noi_dung="@banlam @nguoila @chudan xem chương 2 nhé").get_json()
        self.assertEqual(d["da_bao"], ["banlam"])  # người lạ không thuộc dự án, người viết không tự báo mình
        self.assertEqual(len(gui), 1)
        self.assertIn("Chudan nhắc tới bạn trong trò chuyện của “Luận văn”", gui[0])
        self.assertIn(f"/latex/du-an/{du_an}#tro-chuyen", gui[0])
        self.assertEqual(run_sql("SELECT kenh, ok FROM latex_thong_bao"), [("Discord", 1)])

    def test_binh_luan_va_gioi_han_gio(self):
        du_an, ban, _ = self.chuan_bi()
        f = self.tep_chinh(du_an)
        gui = []
        with mock.patch.object(thong_bao, "gui_discord", side_effect=lambda url, chu: gui.append(chu)), \
                mock.patch.object(thong_bao, "bao_nhac", side_effect=lambda *a, **k: thong_bao._bao_nhac(*a[:5])), \
                mock.patch.object(thong_bao, "GIO_TOI_DA", 2):
            for i in range(3):
                d = self.post(f"/latex/api/{du_an}/binh-luan", tep=f["id"], tu=0, den=5, trich="abc",
                              noi_dung=f"@banlam sửa chỗ này {i}").get_json()
                self.assertEqual(d["da_bao"], ["banlam"])
            # Người được mời nhắc lại chủ dự án.
            run_sql("UPDATE latex_nguoi SET tb_tat = 1 WHERE ten_dang_nhap = 'chudan'")
            run_sql("UPDATE latex_nguoi SET tb_discord = ? WHERE ten_dang_nhap = 'chudan'", WEBHOOK)
            d = ban.post(f"/latex/api/{du_an}/tro-chuyen", data={"csrf_token": self.csrf(ban), "noi_dung": "ok @chudan"}).get_json()
            self.assertEqual(d["da_bao"], ["chudan"])
        self.assertEqual(len(gui), 2)  # tối đa 2 một giờ (đã hạ để thử), và chủ đang tạm tắt
        self.assertIn("#binh-luan", gui[0])

    def test_cai_kenh_o_trang_tai_khoan(self):
        self.dang_ky("caidat")
        html = self.client.get("/latex/tai-khoan").get_data(as_text=True)
        self.assertIn('id="thong-bao"', html)
        self.post("/latex/tai-khoan", viec="tb-discord", url="https://evil.com/api/webhooks/1/x")
        self.assertEqual(run_sql("SELECT tb_discord FROM latex_nguoi")[0][0], "")
        self.post("/latex/tai-khoan", viec="tb-discord", url=WEBHOOK)
        self.assertEqual(run_sql("SELECT tb_discord FROM latex_nguoi")[0][0], WEBHOOK)
        html = self.client.get("/latex/tai-khoan").get_data(as_text=True)
        self.assertNotIn(WEBHOOK, html)  # không hiện lại cả địa chỉ webhook
        with mock.patch.object(thong_bao, "gui_discord") as g:
            r = self.post("/latex/tai-khoan", viec="tb-thu")
        g.assert_called_once()
        self.assertEqual(r.status_code, 302)
        self.post("/latex/tai-khoan", viec="tb-tat")
        self.assertEqual(run_sql("SELECT tb_tat FROM latex_nguoi")[0][0], 1)
        self.post("/latex/tai-khoan", viec="tb-discord-go")
        self.assertEqual(run_sql("SELECT tb_discord FROM latex_nguoi")[0][0], "")
        # Telegram: có bot thì tạo mã nối và link t.me.
        with mock.patch.object(thong_bao, "ten_bot", return_value="hoangphucle_bot"):
            r = self.post("/latex/tai-khoan", viec="tb-telegram")
            self.assertIn("noi=telegram", r.headers["Location"])
            html = self.client.get("/latex/tai-khoan?noi=telegram").get_data(as_text=True)
        ma = run_sql("SELECT tb_ma_tg FROM latex_nguoi")[0][0]
        self.assertIn(f"https://t.me/hoangphucle_bot?start={ma}", html)

    def test_email_phai_xac_nhan(self):
        self.dang_ky("thudien")
        with mock.patch.object(thong_bao, "email_bat", return_value=True), \
                mock.patch.object(thong_bao.nhan_bai, "send") as send:
            self.post("/latex/tai-khoan", viec="tb-email", email="Ban@Example.com")
        self.assertEqual(send.call_args[0][0], "ban@example.com")
        ma = run_sql("SELECT tb_email_ma FROM latex_nguoi")[0][0]
        self.assertIn(f"/latex/thong-bao/email/{ma}", send.call_args[0][3])
        self.assertEqual(run_sql("SELECT tb_email FROM latex_nguoi")[0][0], "")
        self.client.get(f"/latex/thong-bao/email/{ma}")
        self.assertEqual(run_sql("SELECT tb_email, tb_email_ma FROM latex_nguoi")[0], ("ban@example.com", ""))
        self.assertEqual(self.client.get("/latex/thong-bao/email/ngan").status_code, 404)


if __name__ == "__main__":
    unittest.main()
