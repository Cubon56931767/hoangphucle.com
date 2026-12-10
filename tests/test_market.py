"""Kiểm tra trang Thị trường (VN30, vàng, tỷ giá, tiền điện tử) và nút Liên hệ ở góc màn hình.

Dữ liệu mẫu dưới đây viết theo định dạng của từng nguồn mà mình tra được, chưa đối chiếu với nguồn thật.
Thử với nguồn thật bằng: python3 kiem_tra_nguon.py
"""
import json
import re
import threading
import time
import unittest
from datetime import datetime
from unittest import mock

import prices
from test_app import SiteTestCase, run_sql, site
import dich_vu

CODES = ["ACB", "FPT", "VCB", "HPG"]
VPS = json.dumps([
    {"sym": "ACB", "r": 24.4, "c": 26.1, "f": 22.7, "lastPrice": 24.9, "lot": 12_345_600},
    {"sym": "FPT", "r": 120.0, "c": 128.4, "f": 111.6, "lastPrice": 128.4, "lot": 845_000},
    {"sym": "VCB", "r": 90.0, "c": 96.3, "f": 83.7, "lastPrice": 0, "lot": 0},
    {"sym": "HPG", "r": 27.0, "c": 28.85, "f": 25.15, "lastPrice": 26.5, "lot": 3_000_000},
    {"sym": "XXX", "r": 10.0, "c": 11.0, "f": 9.0, "lastPrice": 10.5, "lot": 1},
])
PNJ = json.dumps({
    "chinhanh": "hochiminh",
    "updateDate": "31/10/2026 10:38:15",
    "data": [
        {"masp": "SJC", "tensp": "Vàng miếng SJC 999.9", "giaban": 8650, "giamua": 8450},
        {"masp": "N24K", "tensp": "Nhẫn Trơn PNJ 999.9", "giaban": 8480, "giamua": 8300},
        {"masp": "RAW_9999", "tensp": "Vàng nguyên liệu mua ngoài 99.99", "giaban": "", "giamua": 8000},
        {"masp": "HONG", "tensp": "Hỏng", "giaban": 6, "giamua": 5},
    ],
})
VCB = b"""<?xml version="1.0" encoding="utf-8"?>
<ExrateList>
  <DateTime>10/31/2026 8:00:00 AM</DateTime>
  <Exrate CurrencyCode="EUR" CurrencyName="EURO" Buy="27,800.12" Transfer="28,080.93" Sell="29,320.45" />
  <Exrate CurrencyCode="KWD" CurrencyName="KUWAITI DINAR" Buy="-" Transfer="84,000.00" Sell="87,000.00" />
  <Exrate CurrencyCode="USD" CurrencyName="US DOLLAR" Buy="25,950.00" Transfer="25,980.00" Sell="26,340.00" />
  <Exrate CurrencyCode="BAD" CurrencyName="NO PRICE" Buy="-" Transfer="-" Sell="-" />
  <Source>Joint Stock Commercial Bank for Foreign Trade of Vietnam - Vietcombank</Source>
</ExrateList>"""
COINGECKO = json.dumps({
    "bitcoin": {"usd": 101234.5, "vnd": 2_660_000_000, "usd_24h_change": 1.234},
    "ethereum": {"usd": 3456.7, "vnd": 90_800_000, "usd_24h_change": -2.5},
    "tether": {"usd": 1.0, "vnd": 26_300, "usd_24h_change": 0.001},
    "solana": {"usd": True},
})


class ParserTests(unittest.TestCase):
    def test_stocks(self):
        rows = prices.parse_stocks(VPS, CODES)
        self.assertEqual([row["code"] for row in rows], CODES)
        acb, fpt, vcb, hpg = rows
        self.assertEqual(acb["state"], "up")
        self.assertAlmostEqual(acb["percent"], 0.5 / 24.4 * 100)
        self.assertEqual(fpt["state"], "ceil")
        # Chưa khớp lệnh: hiện giá tham chiếu, màu vàng, không có +/-.
        self.assertEqual((vcb["matched"], vcb["price"], vcb["state"]), (False, 90.0, "ref"))
        self.assertEqual(hpg["state"], "down")

    def test_stocks_reject_odd_data(self):
        self.assertIsNone(prices.parse_stocks("không phải json", CODES))
        self.assertIsNone(prices.parse_stocks(json.dumps({"sym": "ACB"}), CODES))
        # Thiếu quá nửa số mã thì không hiện bảng.
        self.assertIsNone(prices.parse_stocks(json.dumps([{"sym": "ACB", "r": 24.4, "lastPrice": 25}]), CODES))
        weird = json.dumps([{"sym": code, "r": "24.4", "lastPrice": 25} for code in CODES])
        self.assertIsNone(prices.parse_stocks(weird, CODES))

    def test_floor_state(self):
        self.assertEqual(prices.stock_state(22.7, 24.4, 26.1, 22.7), "floor")
        self.assertEqual(prices.stock_state(24.4, 24.4, 26.1, 22.7), "ref")

    def test_clean_codes(self):
        self.assertEqual(prices.clean_codes("acb, fpt\nVCB  vcb;HPG"), ["ACB", "FPT", "VCB", "HPG"])
        self.assertIsNone(prices.clean_codes(""))
        self.assertIsNone(prices.clean_codes("ACB, <script>"))
        self.assertIsNone(prices.clean_codes("ACBD"))
        self.assertIsNone(prices.clean_codes(" ".join(f"A{n:02d}" for n in range(41))))
        self.assertEqual(len(prices.DEFAULT_VN30), 30)
        self.assertEqual(len(set(prices.DEFAULT_VN30)), 30)

    def test_gold(self):
        data = prices.parse_gold(PNJ)
        # Dòng chỉ thu mua và dòng số lạ bị bỏ. Nghìn đồng một chỉ đổi thành đồng một lượng.
        self.assertEqual([row["name"] for row in data["rows"]], ["Vàng miếng SJC 999.9", "Nhẫn Trơn PNJ 999.9"])
        self.assertEqual((data["rows"][0]["buy"], data["rows"][0]["sell"]), (84_500_000, 86_500_000))
        self.assertEqual(data["time"], "31/10/2026 10:38:15")
        self.assertIsNone(prices.parse_gold(json.dumps({"data": []})))
        self.assertIsNone(prices.parse_gold("[]"))

    def test_gold_changed_unit_is_not_shown(self):
        # PNJ đổi sang đồng một lượng, hoặc triệu đồng một lượng, thì thà trống còn hơn hiện số sai.
        for buy, sell in ((136_000_000, 139_000_000), (136, 139)):
            with self.subTest(buy=buy):
                body = json.dumps({"data": [{"tensp": "Vàng", "giamua": buy, "giaban": sell}]})
                self.assertIsNone(prices.parse_gold(body))

    def test_fx(self):
        data = prices.parse_fx(VCB)
        self.assertEqual([rate["code"] for rate in data["rates"]], ["USD", "EUR", "KWD"])
        usd = data["rates"][0]
        self.assertEqual((usd["buy"], usd["transfer"], usd["sell"]), (25950.0, 25980.0, 26340.0))
        self.assertIsNone(data["rates"][2]["buy"])
        self.assertEqual(data["time"], "10/31/2026 8:00:00 AM")

    def test_fx_refuses_entities_and_junk(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><ExrateList><DateTime>&a;</DateTime></ExrateList>'
        self.assertIsNone(prices.parse_fx(bomb))
        self.assertIsNone(prices.parse_fx(b"<html>loi</html>"))
        self.assertIsNone(prices.parse_fx(b"khong phai xml"))

    def test_crypto(self):
        rows = prices.parse_crypto(COINGECKO)
        self.assertEqual([row["symbol"] for row in rows], ["BTC", "ETH", "USDT"])
        self.assertEqual([row["state"] for row in rows], ["up", "down", "flat"])
        self.assertIsNone(prices.parse_crypto("{}"))
        self.assertIsNone(prices.parse_crypto("[1, 2]"))

    def test_session_hours(self):
        tz = prices.TIMEZONE
        self.assertTrue(prices.in_session(datetime(2026, 10, 30, 10, 0, tzinfo=tz)))  # Thứ Sáu
        self.assertFalse(prices.in_session(datetime(2026, 10, 30, 12, 0, tzinfo=tz)))  # Nghỉ trưa
        self.assertTrue(prices.in_session(datetime(2026, 10, 30, 14, 30, tzinfo=tz)))
        self.assertFalse(prices.in_session(datetime(2026, 10, 30, 15, 1, tzinfo=tz)))
        self.assertFalse(prices.in_session(datetime(2026, 10, 31, 10, 0, tzinfo=tz)))  # Thứ Bảy

    def test_number_formats(self):
        self.assertEqual(prices.money(26340), "26.340")
        self.assertEqual(prices.money(24.9, 2), "24,90")
        self.assertEqual(prices.money(None), "-")
        self.assertEqual(prices.signed(0.5, 2), "+0,50")
        self.assertEqual(prices.signed(-1.25, 2, "%"), "-1,25%")
        self.assertEqual(prices.short_volume(12_345_600), "12,3 tr")
        self.assertEqual(prices.short_volume(845_000), "845 N")
        self.assertEqual(prices.short_volume(0), "-")


class FeedTests(unittest.TestCase):
    def wait(self, feed):
        for _ in range(100):
            if feed._worker and not feed._worker.is_alive():
                return
            time.sleep(0.01)

    def test_answers_at_once_then_fills_in(self):
        gate = threading.Event()

        def slow():
            gate.wait(2)
            return {"so": 1}

        feed = prices.Feed("thử", slow, lambda: 30, 60)
        started = time.monotonic()
        self.assertIsNone(feed.current())
        self.assertLess(time.monotonic() - started, 0.5)
        gate.set()
        self.wait(feed)
        self.assertEqual(feed.current()["data"], {"so": 1})

    def test_keeps_old_value_on_error_until_too_old(self):
        values = iter([{"so": 1}, None])
        feed = prices.Feed("thử", lambda: next(values), lambda: 0, 60)
        feed.current()
        self.wait(feed)
        self.assertEqual(feed.current()["data"], {"so": 1})
        self.wait(feed)
        self.assertEqual(feed.current()["data"], {"so": 1})
        feed._fetched_at -= 61
        self.assertIsNone(feed.current())

    def test_exceptions_do_not_escape(self):
        def broken():
            raise OSError("mạng hỏng")

        feed = prices.Feed("thử", broken, lambda: 30, 60)
        with self.assertLogs("site.prices", "WARNING"):
            feed.current()
            self.wait(feed)
        self.assertIsNone(feed.current())

    def test_disabled_never_fetches(self):
        called = []
        feed = prices.Feed("thử", lambda: called.append(1), lambda: 0, 60, enabled=False)
        self.assertIsNone(feed.current())
        self.assertEqual(called, [])


def filled(data):
    return {"data": data, "fetched_at": datetime.now(prices.TIMEZONE)}


class MarketPageTests(SiteTestCase):
    def tearDown(self):
        run_sql("DELETE FROM settings WHERE key = 'vn30_codes'")
        run_sql("DELETE FROM contact_links")
        super().tearDown()

    def board(self, **parts):
        snapshot = {"index": None, "stocks": None, "codes": CODES, "gold": None, "fx": None, "crypto": None,
                    "live": True}
        snapshot.update(parts)
        return mock.patch.object(dich_vu.price_board, "snapshot", return_value=snapshot)

    def test_empty_page_is_polite(self):
        with self.board(live=False):
            response = self.client.get("/thi-truong")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(html.count("Chưa lấy được số liệu"), 4)
        self.assertIn('data-refresh="30"', html)
        self.assertIn("ngoài giờ giao dịch", html)
        self.assertIn("Không phải lời khuyên đầu tư", html)

    def test_full_page(self):
        index = {"value": "1.850,12", "change": "+0,85%", "direction": "up", "spark": "▁▂█", "date": "31/10/2026",
                 "stamp": 0}
        with self.board(
            index=filled(index),
            stocks=filled(prices.parse_stocks(VPS, CODES)),
            gold=filled(prices.parse_gold(PNJ)),
            fx=filled(prices.parse_fx(VCB)),
            crypto=filled(prices.parse_crypto(COINGECKO)),
        ):
            html = self.client.get("/thi-truong").get_data(as_text=True)
        self.assertIn("1.850,12", html)
        self.assertIn('<tr class="board-ceil" data-row="s:FPT">', html)
        self.assertIn("24,90", html)
        self.assertIn("12,3 tr", html)
        self.assertIn("86.500.000", html)
        self.assertIn("26.340,00", html)
        self.assertIn("101.234", html)
        self.assertIn('data-refresh="15"', html)
        self.assertNotIn("Chưa lấy được số liệu", html)
        self.assertNotIn("style=", html)

    def test_menu_and_pages_index(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/thi-truong"', html)
        self.assertIn('data-market="/thi-truong"', html)
        self.assertIn('href="/thi-truong"', self.client.get("/trang").get_data(as_text=True))

    def test_admin_sets_codes(self):
        self.login()
        self.admin_post("/admin/vn30", codes="acb fpt, <b>")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key = 'vn30_codes'")[0][0], 0)
        self.admin_post("/admin/vn30", codes="acb, fpt\nvcb")
        self.assertEqual(run_sql("SELECT value FROM settings WHERE key = 'vn30_codes'")[0][0], "ACB FPT VCB")
        with mock.patch.object(dich_vu.price_board, "snapshot", wraps=dich_vu.price_board.snapshot) as spy:
            self.client.get("/thi-truong")
        self.assertEqual(spy.call_args.args[0], ["ACB", "FPT", "VCB"])
        self.admin_post("/admin/vn30", codes="")
        with mock.patch.object(dich_vu.price_board, "snapshot", wraps=dich_vu.price_board.snapshot) as spy:
            self.client.get("/thi-truong")
        self.assertEqual(spy.call_args.args[0], list(prices.DEFAULT_VN30))

    def test_needs_login(self):
        response = self.admin_post("/admin/vn30", codes="ACB")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key = 'vn30_codes'")[0][0], 0)

    def test_tests_never_call_the_network(self):
        self.assertFalse(dich_vu.price_board.gold.enabled)


class CornerContactTests(SiteTestCase):
    def tearDown(self):
        run_sql("DELETE FROM contact_links")
        super().tearDown()

    def test_corner_on_every_public_page(self):
        for path in ["/", "/thi-truong", "/so-luu-but", "/vuon"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn('<details class="corner-contact"', html)
                self.assertIn('href="/lien-he">Gửi lời nhắn riêng</a>', html)
        self.assertNotIn("corner-contact", self.client.get("/admin").get_data(as_text=True))

    def test_shows_links_from_admin(self):
        run_sql("INSERT INTO contact_links (label, url) VALUES ('LinkedIn', 'https://linkedin.com/in/thu')")
        run_sql("INSERT INTO contact_links (label, url) VALUES ('Email', 'mailto:thu@example.com')")
        html = self.client.get("/").get_data(as_text=True)
        corner = html[html.index('<details class="corner-contact"'):]
        self.assertIn('<a href="https://linkedin.com/in/thu" target="_blank" rel="noopener me" class="corner-social">', corner)
        self.assertIn("icons/linkedin.svg", corner)
        self.assertIn('<a href="mailto:thu@example.com">Email</a>', corner)

    def test_script_closes_panel(self):
        code = (site.BASE_DIR / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn("function setupCorner()", code)
        self.assertIn("function setupLiveBoard()", code)


class LiveBoardTests(MarketPageTests):
    def full(self):
        index = {"value": "1.850,12", "change": "+0,85%", "direction": "up", "spark": "▁▂█", "date": "31/10/2026",
                 "stamp": 0}
        return self.board(
            index=filled(index),
            stocks=filled(prices.parse_stocks(VPS, CODES)),
            gold=filled(prices.parse_gold(PNJ)),
            fx=filled(prices.parse_fx(VCB)),
            crypto=filled(prices.parse_crypto(COINGECKO)),
        )

    def test_json_matches_every_cell_on_the_page(self):
        with self.full():
            html = self.client.get("/thi-truong").get_data(as_text=True)
            response = self.client.get("/thi-truong.json")
        data = response.get_json()
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("connect-src 'self'", response.headers["Content-Security-Policy"])
        cells = re.findall(r'data-k="([^"]+)"[^>]*>([^<]*)<', html)
        # 4 mã x 7 ô, chỉ số, vàng, tỷ giá, tiền điện tử và giờ lấy số.
        self.assertGreater(len(cells), 50)
        for key, text in cells:
            with self.subTest(key=key):
                self.assertEqual(html_unescape(text), data["cells"][key])
        shape = re.search(r'data-shape="([^"]*)"', html).group(1)
        self.assertEqual(html_unescape(shape), data["shape"])
        rows = dict((key, state) for state, key in re.findall(r'class="board-(\w+)" data-row="([^"]+)"', html))
        self.assertEqual(rows["s:FPT"], "ceil")
        self.assertEqual(data["states"]["s:FPT"], "ceil")

    def test_shape_changes_when_a_table_appears(self):
        with self.board():
            empty = self.client.get("/thi-truong.json").get_json()
        with self.full():
            full = self.client.get("/thi-truong.json").get_json()
        self.assertEqual(empty["shape"], "")
        self.assertNotEqual(empty["shape"], full["shape"])
        self.assertIn("stocks:ACB,FPT,VCB,HPG", full["shape"])

    def test_csp_only_allows_this_site(self):
        policy = self.client.get("/").headers["Content-Security-Policy"]
        self.assertIn("connect-src 'self';", policy)
        # Nơi ngoài duy nhất là trình phát Spotify, và chỉ ở dạng khung nhúng.
        self.assertEqual(re.findall(r"https?://[^\s;]+", policy), ["https://open.spotify.com"])
        self.assertIn("frame-src https://open.spotify.com;", policy)
        self.assertIn("default-src 'none'", policy)


def html_unescape(text):
    import html
    return html.unescape(text)
