"""Bảng tin thế giới: đăng nhập bằng tài khoản hoangphucle.com, kiểm hạng ở máy chủ và chuyển tiếp API Pro (trang/the_gioi.py)."""
import http.client
import http.server
import json
import os
import threading
import time
from unittest import mock

from test_app import SiteTestCase, patch_site, run_sql, site, token_from

import trang.the_gioi as tg

HOST = "the-gioi.hoangphucle.com"
KHOA = "wm_khoa-van-hanh-chi-de-thu"


class WmGia(http.server.BaseHTTPRequestHandler):
    """Bảng tin giả: ghi lại yêu cầu nhận được, trả SSE cho chat-analyst, JSON cho đường khác."""
    nhan = []
    ma_tra = 200
    than_tra = b'{"ok": true}'
    cho = 0.4  # Giây nghỉ giữa các đoạn khi đường có cham=1.

    def _tra(self):
        dai = int(self.headers.get("Content-Length") or 0)
        WmGia.nhan.append({"path": self.path, "method": self.command, "headers": dict(self.headers),
                           "body": self.rfile.read(dai) if dai else b""})
        if self.path.startswith("/api/chat-analyst"):
            self.send_response(WmGia.ma_tra)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Set-Cookie", "la=1")
            self.end_headers()
            for i in range(3):
                self.wfile.write(f"data: {{\"delta\": \"phan {i}\"}}\n\n".encode())
                self.wfile.flush()
                if "cham=1" in self.path:
                    time.sleep(WmGia.cho)
            return
        self.send_response(WmGia.ma_tra)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(WmGia.than_tra)

    do_GET = do_POST = _tra

    def log_message(self, *a):
        pass


class TheGioiCoSo(SiteTestCase):
    @classmethod
    def setUpClass(cls):
        cls.may = http.server.ThreadingHTTPServer(("127.0.0.1", 0), WmGia)
        threading.Thread(target=cls.may.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.may.shutdown()
        cls.may.server_close()

    def setUp(self):
        super().setUp()
        for bang in ("latex_nguoi", "latex_phien", "ma_nhan", "the_gioi_phien", "the_gioi_ve", "the_gioi_luot"):
            run_sql(f"DELETE FROM {bang}")
        WmGia.nhan, WmGia.ma_tra, WmGia.than_tra = [], 200, b'{"ok": true}'
        self.env = mock.patch.dict(os.environ, {"THE_GIOI_KHOA_VAN_HANH": KHOA,
                                                "THE_GIOI_WM_GOC": f"http://127.0.0.1:{self.may.server_port}"})
        self.env.start()
        self.tg = site.app.test_client()
        self.tg.environ_base["HTTP_ACCEPT_LANGUAGE"] = "vi-VN,vi;q=0.9"

    def tearDown(self):
        self.env.stop()
        super().tearDown()

    def tao_nguoi(self, ten="minhanh", muc="co-ban", khoa=0):
        run_sql("INSERT INTO latex_nguoi (ten_dang_nhap, ten_hien, mat_khau, muc, khoa, tao) VALUES (?, ?, '!', ?, ?, ?)",
                ten, ten.title(), muc, khoa, "2026-12-13T00:00:00")
        return run_sql("SELECT id FROM latex_nguoi WHERE ten_dang_nhap = ?", ten)[0][0]

    def dang_nhap(self, muc="co-ban", ten="minhanh"):
        """Đi đủ luồng: /hpl/dang-nhap, /the-gioi/cap-ve (đã đăng nhập LaTeX), /hpl/nhan."""
        nguoi = self.tao_nguoi(ten, muc)
        r = self.tg.get("/hpl/dang-nhap", base_url=f"https://{HOST}")
        self.assertEqual(r.status_code, 302)
        st = r.headers["Location"].split("st=")[1]
        with patch_site("nguoi_hien_tai", return_value={"id": nguoi}):
            r = self.client.get(f"/the-gioi/cap-ve?st={st}", base_url="https://hoangphucle.com")
        self.assertTrue(r.headers["Location"].startswith(f"https://{HOST}/hpl/nhan?ma="))
        ma = r.headers["Location"].split("ma=")[1]
        r = self.tg.get(f"/hpl/nhan?ma={ma}", base_url=f"https://{HOST}")
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True))
        return nguoi

    def goi(self, path, method="GET", **kw):
        return self.tg.open(path, method=method, base_url=f"https://{HOST}", **kw)


class DangNhapTest(TheGioiCoSo):
    def test_luong_day_du_va_toi(self):
        self.dang_nhap("ban")
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["dang_nhap"], d["ten"], d["hang"], d["pro"], d["con_luot"]), (True, "Minhanh", "ban", False, 20))
        self.assertTrue(d["csrf"])

    def test_cookie_httponly_secure_lax_30_ngay(self):
        nguoi = self.tao_nguoi()
        r = self.tg.get("/hpl/dang-nhap", base_url=f"https://{HOST}")
        st = r.headers["Location"].split("st=")[1]
        ma = tg.tao_ve(nguoi, st)
        with mock.patch.object(tg, "COOKIE_SECURE", True):
            r = self.tg.get(f"/hpl/nhan?ma={ma}", base_url=f"https://{HOST}")
        cookie = next(c for c in r.headers.getlist("Set-Cookie") if c.startswith("hpl_tg="))
        for phan in ("HttpOnly", "Secure", "SameSite=Lax", "Max-Age=2592000", "Path=/"):
            self.assertIn(phan, cookie)
        dau = next(c for c in r.headers.getlist("Set-Cookie") if c.startswith("hpl_tg_dn="))
        self.assertNotIn("HttpOnly", dau)

    def test_chua_dang_nhap_latex_thi_qua_trang_dang_nhap(self):
        r = self.client.get("/the-gioi/cap-ve?st=" + "a" * 32, base_url="https://hoangphucle.com")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/dang-nhap?sau=/the-gioi/cap-ve%3Fst%3D" + "a" * 32, r.headers["Location"])
        r = self.client.get("/the-gioi/cap-ve?st=ngan", base_url="https://hoangphucle.com")
        self.assertEqual(r.headers["Location"], f"https://{HOST}/hpl/dang-nhap")

    def _ve(self, **kw):
        nguoi = self.tao_nguoi()
        r = self.tg.get("/hpl/dang-nhap", base_url=f"https://{HOST}")
        st = r.headers["Location"].split("st=")[1]
        return tg.tao_ve(nguoi, st, **kw)

    def test_ma_het_han(self):
        ma = self._ve(bay_gio=time.time() - 61)
        self.assertEqual(self.goi(f"/hpl/nhan?ma={ma}").status_code, 400)
        self.assertFalse(self.goi("/hpl/toi").get_json()["dang_nhap"])

    def test_dung_lai_ma(self):
        ma = self._ve()
        self.assertEqual(self.goi(f"/hpl/nhan?ma={ma}").status_code, 302)
        self.goi("/hpl/dang-nhap")  # đặt lại trạng thái, mã cũ vẫn phải bị từ chối
        self.tg.delete_cookie("hpl_tg", domain=HOST)
        self.assertEqual(self.goi(f"/hpl/nhan?ma={ma}").status_code, 400)

    def test_chu_ky_sai(self):
        ma = self._ve()
        phan = ma.split(".")
        phan[0] = str(int(phan[0]) + 1)  # đổi sang người khác
        self.assertEqual(self.goi(f"/hpl/nhan?ma={'.'.join(phan)}").status_code, 400)
        self.assertEqual(self.goi(f"/hpl/nhan?ma={ma[:-2]}xx").status_code, 400)

    def test_trang_thai_khac_trinh_duyet(self):
        ma = self._ve()
        khac = site.app.test_client()  # trình duyệt khác không có cookie trạng thái: không bị ép đăng nhập
        self.assertEqual(khac.get(f"/hpl/nhan?ma={ma}", base_url=f"https://{HOST}").status_code, 400)

    def test_cookie_gia(self):
        self.tg.set_cookie("hpl_tg", "abc.def", domain=HOST)
        self.assertFalse(self.goi("/hpl/toi").get_json()["dang_nhap"])
        ma = "x" * 43
        self.tg.set_cookie("hpl_tg", tg._cookie_phien(ma), domain=HOST)  # chữ ký đúng nhưng không có phiên
        self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "a"}).status_code, 401)
        self.assertEqual(WmGia.nhan, [])

    def test_tai_khoan_bi_khoa_mat_quyen(self):
        nguoi = self.dang_nhap("than-thiet")
        run_sql("UPDATE latex_nguoi SET khoa = 1 WHERE id = ?", nguoi)
        self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 401)

    def test_sai_host(self):
        self.assertEqual(self.client.get("/hpl/toi", base_url="https://hoangphucle.com").status_code, 404)
        self.assertIn(self.client.post("/api/chat-analyst", base_url="https://hoangphucle.com").status_code, (400, 404))
        self.assertEqual(self.client.get("/api/selfhost-key", base_url="https://hoangphucle.com").status_code, 404)
        self.assertEqual(WmGia.nhan, [])
        # Trên the-gioi không lộ trang nào khác của hoangphucle.com.
        self.assertEqual(self.goi("/latex").status_code, 404)
        self.assertEqual(self.goi("/the-gioi/cap-ve?st=" + "a" * 32).status_code, 404)

    def test_dang_xuat_can_csrf(self):
        self.dang_nhap()
        csrf = self.goi("/hpl/toi").get_json()["csrf"]
        self.assertEqual(self.goi("/hpl/dang-xuat", "POST").status_code, 403)
        self.assertEqual(self.goi("/hpl/dang-xuat", "POST", headers={"X-HPL-CSRF": "sai"}).status_code, 403)
        self.assertEqual(self.goi("/hpl/dang-xuat", "POST", headers={"X-HPL-CSRF": csrf, "Origin": "https://evil.example"}).status_code, 403)
        self.assertTrue(self.goi("/hpl/toi").get_json()["dang_nhap"])
        self.assertEqual(self.goi("/hpl/dang-xuat", "GET").status_code, 405)
        r = self.goi("/hpl/dang-xuat", "POST", headers={"X-HPL-CSRF": csrf, "Origin": f"https://{HOST}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM the_gioi_phien")[0][0], 0)
        self.assertFalse(self.goi("/hpl/toi").get_json()["dang_nhap"])


class PhienHetTest(TheGioiCoSo):
    def test_phien_het_han_hay_bi_thu_hoi_thi_chua_dang_nhap_va_xoa_cookie(self):
        for i, lenh in enumerate(("UPDATE the_gioi_phien SET het_han = 0", "DELETE FROM the_gioi_phien")):
            self.dang_nhap("than-thiet", ten=f"nguoi{i}")
            self.assertTrue(self.goi("/hpl/toi").get_json()["dang_nhap"])
            run_sql(lenh)
            r = self.goi("/hpl/toi")
            self.assertEqual(r.get_json(), {"dang_nhap": False})
            xoa = [c for c in r.headers.getlist("Set-Cookie") if c.startswith(("hpl_tg=;", "hpl_tg_dn=;"))]
            self.assertEqual(len(xoa), 2, lenh)  # xoá cookie dấu nên nút Đăng nhập hiện lại
            self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 401)


class QuyenTest(TheGioiCoSo):
    def test_khong_cookie_thi_401(self):
        for path, method in (("/api/chat-analyst", "POST"), ("/api/market/v1/analyze-stock", "GET")):
            self.assertEqual(self.goi(path, method).status_code, 401)
        self.assertEqual(WmGia.nhan, [])

    def test_moi_hang_dung_quyen(self):
        for i, (muc, pro, luot) in enumerate((("co-ban", False, 5), ("ban", False, 20), ("than-thiet", True, 50),
                                              ("chu", True, None), ("khong-gioi-han", True, None))):
            self.tg = site.app.test_client()
            self.dang_nhap(muc, ten=f"nguoi{i}")
            d = self.goi("/hpl/toi").get_json()
            self.assertEqual((d["pro"], d["con_luot"]), (pro, luot), muc)
            if muc == "khong-gioi-han":
                self.assertEqual((d["hang"], d["ten_hang"]), ("chu", "Không giới hạn"))
            if muc == "chu":
                self.assertEqual((d["hang"], d["ten_hang"]), ("chu", "Chủ trang"))
            r = self.goi("/api/market/v1/analyze-stock?symbol=AAPL")
            self.assertEqual(r.status_code, 200 if pro else 403, muc)
            v = self.goi("/api/selfhost-key").get_json()
            self.assertEqual(v["status"], "active" if pro else "disabled", muc)
            self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 200, muc)

    def test_ma_nhan_cua_tro_ly_nang_hang(self):
        nguoi = self.dang_nhap("co-ban")
        run_sql("INSERT INTO ma_nhan (ma_bam, nhan, tao, het_han) VALUES ('m1', 'gia-dinh', 'x', 9e12)")
        run_sql("UPDATE latex_nguoi SET ma_nhan = 'm1' WHERE id = ?", nguoi)
        self.assertTrue(self.goi("/hpl/toi").get_json()["pro"])
        run_sql("UPDATE ma_nhan SET thu_hoi = 1")
        self.assertFalse(self.goi("/hpl/toi").get_json()["pro"])

    def test_het_luot_thi_429_tieng_viet(self):
        self.dang_nhap("co-ban")
        for _ in range(5):
            self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 200)
        r = self.goi("/api/chat-analyst", "POST", json={"query": "x"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("hết 5 lượt", r.get_json()["loi"])
        self.assertGreater(int(r.headers["Retry-After"]), 0)
        self.assertEqual(len(WmGia.nhan), 5)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot"], 0)

    def test_loi_tu_bang_tin_khong_tinh_luot(self):
        self.dang_nhap("co-ban")
        WmGia.ma_tra = 500
        self.goi("/api/chat-analyst", "POST", json={"query": "x"})
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot"], 5)

    def test_khong_gioi_han_la_chu_o_moi_cho(self):
        nguoi = self.dang_nhap("co-ban")
        run_sql("INSERT INTO ma_nhan (ma_bam, nhan, tao, het_han) VALUES ('m2', 'muc:khong-gioi-han', 'x', 9e12)")
        run_sql("UPDATE latex_nguoi SET ma_nhan = 'm2' WHERE id = ?", nguoi)
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["hang"], d["ten_hang"], d["pro"], d["con_luot"], d["con_luot_pro"]),
                         ("chu", "Không giới hạn", True, None, None))
        run_sql("UPDATE the_gioi_luot SET so = 10000, pro = 10000")
        self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 200)
        self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 200)
        # Mã thu hồi thì về hạng của tài khoản.
        run_sql("UPDATE ma_nhan SET thu_hoi = 1")
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["hang"], d["pro"]), ("co-ban", False))

    def test_hang_cao_nhat_giua_nhan_tro_ly_va_hang_latex(self):
        nguoi = self.dang_nhap("chu")
        run_sql("INSERT INTO ma_nhan (ma_bam, nhan, tao, het_han) VALUES ('m3', 'than', 'x', 9e12)")
        run_sql("UPDATE latex_nguoi SET ma_nhan = 'm3' WHERE id = ?", nguoi)
        self.assertEqual(self.goi("/hpl/toi").get_json()["hang"], "chu")  # nhãn thấp hơn hạng LaTeX: giữ Chủ
        run_sql("UPDATE latex_nguoi SET muc = 'ban', ma_nhan = 'm3' WHERE id = ?", nguoi)
        self.assertEqual(self.goi("/hpl/toi").get_json()["hang"], "ban")
        run_sql("UPDATE ma_nhan SET nhan = 'tin-cay' WHERE ma_bam = 'm3'")  # nhãn cao hơn hạng LaTeX
        self.assertEqual(self.goi("/hpl/toi").get_json()["hang"], "than-thiet")

    def test_ban_tin_tinh_bao_theo_hang(self):
        duong = "/api/intelligence/v1/get-country-intel-brief?country_code=VN&lang=vi"
        r = self.goi(duong)  # chưa đăng nhập: chuyển tiếp như cũ, không kèm khoá, không cookie
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("X-WorldMonitor-Key", WmGia.nhan[-1]["headers"])
        self.assertNotIn("Cookie", WmGia.nhan[-1]["headers"])
        self.dang_nhap("ban")
        self.assertEqual(self.goi(duong).status_code, 403)
        self.assertEqual(len(WmGia.nhan), 1)
        self.tg = site.app.test_client()
        self.dang_nhap("than-thiet", ten="nguoi2")
        self.assertEqual(self.goi(duong).status_code, 200)
        self.assertEqual(WmGia.nhan[-1]["headers"].get("X-WorldMonitor-Key"), KHOA)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot_pro"], 49)

    def test_chu_khong_gioi_han(self):
        self.dang_nhap("chu")
        run_sql("UPDATE the_gioi_luot SET so = 10000")
        self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 200)

    def test_api_ai_co_tran_rieng_tach_khoi_analyst(self):
        self.dang_nhap("than-thiet")
        for _ in range(50):
            self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 200)
        r = self.goi("/api/intelligence/v1/deduct-situation", "POST", json={"query": "x"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("hết 50 lượt phân tích AI", r.get_json()["loi"])
        self.assertGreater(int(r.headers["Retry-After"]), 0)
        self.assertEqual(len(WmGia.nhan), 50)
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["con_luot_pro"], d["luot_pro_ngay"], d["con_luot"]), (0, 50, 50))
        # Hết lượt AI vẫn dùng được API Pro thường và WM Analyst; lượt Analyst không trừ lượt AI.
        self.assertEqual(self.goi("/api/market/v1/get-insider-transactions?symbol=AAPL").status_code, 200)
        self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 200)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot"], 49)

    def test_moi_api_ai_tinh_mot_luot_con_api_thuong_thi_khong(self):
        self.dang_nhap("than-thiet")
        con = lambda: self.goi("/hpl/toi").get_json()["con_luot_pro"]
        self.assertEqual(con(), 50)
        self.assertEqual(tg.DUONG_PRO_AI, {"/api/market/v1/analyze-stock", "/api/intelligence/v1/classify-event",
                                           "/api/intelligence/v1/deduct-situation", "/api/scenario/v1/run-scenario",
                                           "/api/intelligence/v1/get-country-intel-brief",
                                           "/api/forecast/v1/trigger-simulation", "/api/news/v1/summarize-article"})
        WmGia.than_tra = b'{"summary": "xong"}'
        for i, path in enumerate(sorted(tg.DUONG_PRO_AI), 1):
            r = self.goi(path, "POST", json={"headlines": ["a"]}, headers={"X-HPL-Tom-Tat": "1"})
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(con(), 50 - i, path)
        self.goi("/api/scenario/v1/get-scenario-status?jobId=1")
        self.goi("/api/market/v1/get-stock-analysis-history?symbol=AAPL")
        self.assertEqual(con(), 43)

    def test_chu_khong_gioi_han_api_ai(self):
        self.dang_nhap("chu")
        run_sql("UPDATE the_gioi_luot SET pro = 10000")
        self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 200)
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["con_luot_pro"], d["luot_pro_ngay"]), (None, None))

    def test_hang_thap_van_403_khong_tinh_luot(self):
        self.dang_nhap("ban")
        self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 403)
        d = self.goi("/hpl/toi").get_json()
        self.assertEqual((d["con_luot_pro"], d["luot_pro_ngay"]), (0, 0))
        self.assertEqual(run_sql("SELECT COALESCE(SUM(pro), 0) FROM the_gioi_luot")[0][0], 0)

    def test_loi_bang_tin_tra_lai_luot_api_ai(self):
        self.dang_nhap("than-thiet")
        WmGia.ma_tra = 500
        self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 500)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot_pro"], 50)
        with mock.patch.dict(os.environ, {"THE_GIOI_WM_GOC": "http://127.0.0.1:1"}):
            self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 502)
        with mock.patch.dict(os.environ, {"THE_GIOI_KHOA_VAN_HANH": ""}):
            self.assertEqual(self.goi("/api/market/v1/analyze-stock?symbol=AAPL").status_code, 503)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot_pro"], 50)

    def test_thieu_khoa_van_hanh_thi_503(self):
        self.dang_nhap("than-thiet")
        with mock.patch.dict(os.environ, {"THE_GIOI_KHOA_VAN_HANH": ""}):
            self.assertEqual(self.goi("/api/market/v1/analyze-stock").status_code, 503)
            self.assertEqual(self.goi("/api/chat-analyst", "POST", json={"query": "x"}).status_code, 503)
        self.assertEqual(self.goi("/hpl/toi").get_json()["con_luot"], 50)


class TomTatTest(TheGioiCoSo):
    """Nút Tóm tắt bảng này: /api/news/v1/summarize-article qua Flask."""
    DUONG = "/api/news/v1/summarize-article"
    THAN = {"provider": "ollama", "mode": "brief", "headlines": ["Tin một", "Tin hai"], "lang": "vi"}

    def bam(self, than=None, **headers):
        return self.goi(self.DUONG, "POST", json=self.THAN if than is None else than,
                        headers={"X-HPL-Tom-Tat": "1", **headers})

    def con(self):
        return self.goi("/hpl/toi").get_json()["con_luot_pro"]

    def test_khach_401_hang_thap_403(self):
        self.assertEqual(self.bam().status_code, 401)
        for i, muc in enumerate(("co-ban", "ban")):
            self.tg = site.app.test_client()
            self.dang_nhap(muc, ten=f"nguoi{i}")
            self.assertEqual(self.bam().status_code, 403, muc)
        self.assertEqual(WmGia.nhan, [])

    def test_than_thiet_tru_mot_luot_doi_sang_generic_kem_khoa(self):
        self.dang_nhap("than-thiet")
        WmGia.than_tra = b'{"summary": "Hai cau.", "fallback": false}'
        r = self.bam()
        self.assertEqual((r.status_code, r.get_json()["summary"]), (200, "Hai cau."))
        gui = WmGia.nhan[-1]
        self.assertEqual(json.loads(gui["body"]), {**self.THAN, "provider": "generic"})
        self.assertEqual(gui["headers"].get("X-WorldMonitor-Key"), KHOA)
        self.assertNotIn("X-Hpl-Tom-Tat", gui["headers"])
        self.assertEqual(int(gui["headers"]["Content-Length"]), len(gui["body"]))
        self.assertEqual(self.con(), 49)

    def test_het_50_luot_thi_429_con_chu_khong_gioi_han(self):
        self.dang_nhap("than-thiet")
        WmGia.than_tra = b'{"summary": "x"}'
        self.bam()
        run_sql("UPDATE the_gioi_luot SET pro = 50")
        r = self.bam()
        self.assertEqual(r.status_code, 429)
        self.assertIn("tóm tắt bảng", r.get_json()["loi"])
        self.assertEqual(len(WmGia.nhan), 1)
        for i, muc in enumerate(("chu", "khong-gioi-han")):
            self.tg = site.app.test_client()
            self.dang_nhap(muc, ten=f"chu{i}")
            self.assertEqual(self.bam().status_code, 200, muc)
            self.assertIsNone(self.con())

    def test_loi_phia_sau_thi_tra_luot(self):
        self.dang_nhap("than-thiet")
        for ma, than in ((500, b"{}"), (200, b'{"summary": "", "fallback": true}'), (200, b"khong phai json"), (200, b"[]")):
            WmGia.ma_tra, WmGia.than_tra = ma, than
            self.assertEqual(self.bam().status_code, ma)
            self.assertEqual(self.con(), 50, than)
        with mock.patch.dict(os.environ, {"THE_GIOI_WM_GOC": "http://127.0.0.1:1"}):
            self.assertEqual(self.bam().status_code, 502)
        with mock.patch.dict(os.environ, {"THE_GIOI_KHOA_VAN_HANH": ""}):
            self.assertEqual(self.bam().status_code, 503)
        self.assertEqual(self.con(), 50)

    def test_loi_goi_tu_dong_khong_toi_mo_hinh_khong_tru_luot(self):
        self.dang_nhap("than-thiet")
        tu_dong = self.goi(self.DUONG, "POST", json=self.THAN)
        for r in (tu_dong, self.bam({**self.THAN, "mode": "translate"}), self.bam({**self.THAN, "headlines": []}),
                  self.bam([1])):
            self.assertEqual((r.status_code, r.get_json()["status"]), (200, "SUMMARIZE_STATUS_SKIPPED"))
        self.assertEqual(WmGia.nhan, [])
        self.assertEqual(self.con(), 50)


class ChuyenTiepTest(TheGioiCoSo):
    def test_header_khoa_va_bo_cookie(self):
        self.dang_nhap("than-thiet")
        r = self.goi("/api/market/v1/analyze-stock?symbol=AAPL&x=1", headers={
            "Authorization": "Bearer la", "X-WorldMonitor-Key": "wms_gia", "CF-Connecting-IP": "203.0.113.7",
            "Accept": "application/json"})
        self.assertEqual(r.get_json(), {"ok": True})
        gui = WmGia.nhan[-1]
        self.assertEqual(gui["path"], "/api/market/v1/analyze-stock?symbol=AAPL&x=1")
        self.assertEqual(gui["headers"]["X-WorldMonitor-Key"], KHOA)
        self.assertEqual(gui["headers"]["Host"], HOST)
        self.assertEqual(gui["headers"]["X-Forwarded-For"], "203.0.113.7")
        self.assertNotIn("Cookie", gui["headers"])
        self.assertNotIn("Authorization", gui["headers"])

    def test_sse_giu_luong_va_than_post(self):
        self.dang_nhap("ban")
        than = json.dumps({"query": "Giá dầu hôm nay?", "history": []}).encode()
        r = self.goi("/api/chat-analyst", "POST", data=than, headers={"Content-Type": "application/json"},
                     buffered=False)
        self.assertEqual(r.mimetype, "text/event-stream")
        self.assertTrue(r.is_streamed)
        self.assertEqual(r.get_data(as_text=True).count("data: "), 3)
        self.assertNotIn("Set-Cookie", r.headers)
        self.assertEqual(WmGia.nhan[-1]["body"], than)

    def test_sse_ra_tung_doan_khong_doi_het(self):
        """Đoạn đầu phải tới tay khách trước khi bảng tin nói xong (không bị Flask gom đệm)."""
        self.dang_nhap("chu")
        t0 = time.monotonic()
        r = self.goi("/api/chat-analyst?cham=1", "POST", json={"query": "x"}, buffered=False)
        gio = []
        for doan in r.response:
            if doan:
                gio.append(time.monotonic() - t0)
        self.assertEqual(len(gio), 3)
        self.assertLess(gio[0], WmGia.cho * 0.75)
        self.assertGreater(gio[2] - gio[0], WmGia.cho * 1.5)

    def test_sse_ra_tung_doan_qua_waitress(self):
        """Cùng kiểm tra nhưng qua waitress thật (máy chủ của trang), đo ở phía khách."""
        import waitress
        from flask import Flask
        mini = Flask("mini")
        mini.add_url_rule("/api/chat-analyst", "s", lambda: tg.chuyen_tiep(), methods=["POST"])
        may = waitress.create_server(mini, host="127.0.0.1", port=0, threads=2, ident=None)

        def chay():
            try:
                may.run()
            except OSError:  # Đóng ổ cắm lúc vòng lặp còn đang chờ: bình thường khi dọn test.
                pass
        threading.Thread(target=chay, daemon=True).start()
        self.addCleanup(may.close)
        ket_noi = http.client.HTTPConnection("127.0.0.1", may.effective_port, timeout=10)
        t0 = time.monotonic()
        ket_noi.request("POST", "/api/chat-analyst?cham=1", body=b"{}")
        tra = ket_noi.getresponse()
        gio = []
        while True:
            doan = tra.read1(1024)
            if not doan:
                break
            gio.append(time.monotonic() - t0)
        ket_noi.close()
        self.assertEqual(len(gio), 3, gio)
        self.assertLess(gio[0], WmGia.cho * 0.75)
        self.assertGreater(gio[2] - gio[0], WmGia.cho * 1.5)

    def test_duong_khong_trong_danh_sach_thi_404(self):
        self.dang_nhap("chu")
        for path in ("/api/bootstrap", "/api/mcp-proxy",
                     "/api/investigations/v1/vote-investigation", "/api/latest-brief"):
            self.assertEqual(self.goi(path).status_code, 404, path)
        self.assertEqual(WmGia.nhan, [])


class LatexNextTest(SiteTestCase):
    def test_sau_dang_nhap_ve_cap_ve(self):
        run_sql("DELETE FROM latex_nguoi")
        trang_dn = self.client.get("/latex?sau=/the-gioi/cap-ve%3Fst%3D" + "b" * 32).get_data(as_text=True)
        self.assertIn('name="sau" value="/the-gioi/cap-ve?st=' + "b" * 32 + '"', trang_dn)
        r = self.client.post("/latex/dang-ky", data={"csrf_token": token_from(trang_dn), "ten_dang_nhap": "khachmoi",
                                                     "mat_khau": "matkhau123", "sau": "/the-gioi/cap-ve?st=" + "b" * 32},
                             headers={"CF-Connecting-IP": "203.0.113.30"})
        self.assertEqual(r.headers["Location"], "/the-gioi/cap-ve?st=" + "b" * 32)

    def test_next_khong_hop_le_bi_chan(self):
        run_sql("DELETE FROM latex_nguoi")
        # Từ 13/12/2026 (đăng nhập chung) mọi đường trong hoangphucle.com đều quay về được; chỉ chặn trang ngoài.
        for i, sau in enumerate(("https://evil.example/", "//evil.example/the-gioi/cap-ve", "/\\evil.example",
                                 "https://the-gioi.hoangphucle.com/hpl/nhan", "javascript:alert(1)", "/latex/dang-xuat",
                                 " //evil.example", "/a b")):
            trang_dn = self.client.get("/latex", query_string={"sau": sau}).get_data(as_text=True)
            self.assertNotIn('name="sau"', trang_dn, sau)
            r = self.client.post("/latex/dang-ky", data={"csrf_token": token_from(trang_dn), "ten_dang_nhap": f"khach{i}x",
                                                         "mat_khau": "matkhau123", "sau": sau},
                                 headers={"CF-Connecting-IP": f"203.0.113.{40 + i}"})
            self.assertEqual(r.headers["Location"], "/latex", sau)
            self.client.post("/latex/dang-xuat", data={"csrf_token": token_from(trang_dn)})


class IngressTest(SiteTestCase):
    def test_file_mau_khop_danh_sach(self):
        import re
        from pathlib import Path
        mau = (Path(__file__).resolve().parent.parent / "the-gioi" / "tunnel-ingress-mau.yml").read_text(encoding="utf-8")
        self.assertIn(f"path: '{tg.duong_ingress()}'", mau)
        bt = re.compile(tg.duong_ingress())
        for p in [*tg.DUONG_PRO, "/api/chat-analyst", "/api/selfhost-key", "/hpl/dang-nhap"]:
            self.assertTrue(bt.match(p), p)
        for p in ("/", "/api/bootstrap", "/api/chat-analystx",
                  "/assets/App.js", "/api/market/v1/analyze-stock/x"):
            self.assertFalse(bt.match(p), p)
