"""Sàn ảo (san_ao.py, /choi/san-ao). Không gọi mạng: giá là số giả, đặt sẵn bằng san_ao.remember."""
import re
import sqlite3
import unittest
from datetime import date, datetime
from unittest import mock

import san_ao
from test_app import SiteTestCase, patch_site, run_sql
import dich_vu
import trang.choi_san_ao

BROWSER_UA = "Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15"

TZ = san_ao.TIMEZONE
OPEN = datetime(2026, 11, 19, 10, 0, tzinfo=TZ)  # Thứ Năm, đang khớp liên tục.
NIGHT = datetime(2026, 11, 19, 20, 0, tzinfo=TZ)


def stock(code="FPT", ref=48_500.0, last=48_000.0, bids=((47_950.0, 1000), (47_900.0, 2000)),
          asks=((48_000.0, 500), (48_050.0, 1000), (48_100.0, 3000)), exchange="HOSE", kind="S"):
    return {"code": code, "label": code, "name": f"Công ty {code}", "kind": kind, "exchange": exchange,
            "ref": ref, "ceil": round(ref * 1.07, -2), "floor": round(ref * 0.93, -2), "last": last,
            "high": last, "low": last, "volume": 100_000,
            "bids": [{"price": p, "volume": v} for p, v in bids], "asks": [{"price": p, "volume": v} for p, v in asks]}


def future(code="41I1GC000", last=1808.0, maturity="2026-12-17"):
    quote = stock(code, ref=1834.0, last=last, bids=((last - 0.5, 50),), asks=((last, 50),), exchange="HNX", kind="D")
    quote.update(label="VN30F2612", ceil=1962.3, floor=1705.7, maturity=maturity, open_interest=6851)
    return quote


def new_db():
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript(san_ao.SCHEMA)
    return db


class ParseTests(unittest.TestCase):
    def test_list_kinds_and_future_labels(self):
        items = san_ao.parse_list([
            {"stock_code": "FPT", "name_vn": "  Công ty  FPT ", "post_to": "HOSE", "type": "S"},
            {"stock_code": "41I1GC000", "name_vn": "VN30 Index Futures 122026", "post_to": "HNX", "type": "D"},
            {"stock_code": "VNINDEX", "name_vn": "chỉ số", "post_to": "HOSE", "type": "I"},
            {"stock_code": "BAD CODE", "type": "S"},
        ])
        self.assertEqual(set(items), {"FPT", "41I1GC000"})
        self.assertEqual(items["FPT"]["name"], "Công ty FPT")
        self.assertEqual(items["41I1GC000"]["label"], "VN30F2612")
        self.assertEqual(items["41I1GC000"]["name"], "Hợp đồng tương lai VN30 tháng 12/2026")

    def test_quote_units(self):
        info = {"code": "HPG", "label": "HPG", "name": "Hòa Phát", "kind": "S", "exchange": "HOSE"}
        quote = san_ao.parse_quote({"sym": "HPG", "r": 21, "c": 22.45, "f": 19.55, "lastPrice": 20.45, "lot": 2196720,
                                    "g1": "20.45|122260|d", "g2": "0.0|0|f", "g4": "20.5|2670|d"}, info)
        self.assertEqual((quote["ref"], quote["ceil"], quote["floor"], quote["last"]), (21000, 22450, 19550, 20450))
        self.assertEqual(quote["volume"], 21_967_200)
        self.assertEqual(quote["bids"], [{"price": 20450, "volume": 1_222_600}])
        self.assertEqual(quote["asks"], [{"price": 20500, "volume": 26_700}])

    def test_warrant_bond_and_future_fields(self):
        warrant = san_ao.parse_quote({"r": 0.46, "c": 1.27, "f": 0.01, "lastPrice": 0.39, "CWExcersisePrice": "22.419",
                                      "CWExerciseRatio": "1.7245:1", "CWLastTradingDate": "20261217",
                                      "CWMaturityDate": "20261221"},
                                     {"code": "CACB2603", "label": "CACB2603", "name": "CW ACB", "kind": "W", "exchange": "HOSE"})
        self.assertEqual((warrant["last"], warrant["strike"], warrant["underlying"]), (390, 22419, "ACB"))
        self.assertAlmostEqual(warrant["ratio"], 1.7245)
        self.assertEqual((warrant["last_day"], warrant["maturity"]), ("2026-12-17", "2026-12-21"))
        bond = san_ao.parse_quote({"r": 100, "c": 999999.999, "f": 0, "lastPrice": 0},
                                  {"code": "ASSC12601", "label": "ASSC12601", "name": "TP", "kind": "T", "exchange": "HNX"})
        self.assertEqual((bond["ref"], bond["ceil"], bond["floor"], bond["last"]), (100_000, 110_000, 90_000, None))
        fut = san_ao.parse_quote({"r": 1837.3, "c": 1965.9, "f": 1708.7, "lastPrice": 1815, "lot": 172252,
                                  "g1": "1814.5|2|d", "matureDate": "19/11/2026", "oi": "33294"},
                                 {"code": "41I1GB000", "label": "VN30F2611", "name": "HĐTL", "kind": "D", "exchange": "HNX"})
        self.assertEqual((fut["last"], fut["volume"], fut["maturity"]), (1815, 172252, "2026-11-19"))
        self.assertEqual(fut["bids"], [{"price": 1814.5, "volume": 2}])


    def test_foreign_rights_and_issuer(self):
        info = {"code": "FPT", "label": "FPT", "name": "FPT", "kind": "S", "exchange": "HOSE"}
        quote = san_ao.parse_quote({"r": 45.7, "lastPrice": 45.8, "openPrice": "45.6", "avePrice": "45.61", "fBVol": "8863",
                                    "fSVolume": "4742", "fRoom": "44828711.40",
                                    "rightInfos": [{"contentVi": "FPT - Trả cổ tức bằng tiền tỷ lệ 10%\\n Ngày giao dịch "
                                                                 "không hưởng quyền: 27/11/2026"}, None, {"contentVi": ""}]},
                                   info)
        self.assertEqual((quote["open"], quote["avg"]), (45_600, 45_610))
        self.assertEqual((quote["foreign_buy"], quote["foreign_sell"], quote["room"]), (88_630, 47_420, 44_828_711))
        self.assertEqual(quote["rights"], ["FPT - Trả cổ tức bằng tiền tỷ lệ 10%. Ngày giao dịch không hưởng quyền: 27/11/2026"])
        names = {"Chứng quyền TCB/LPBS/Call/EU/Cash/6M/27": "LPBS", "Chứng quyền FPT-HSC-MET18": "HSC",
                 "Chứng quyền.FPT.VNDS.M.CA.T.6T.2026.1": "VNDS", "Chứng quyền ACB/5M-1/SSI/2026-02": "SSI",
                 "Chứng quyền SHB.9M.SSV.C.EU.Cash.26.02": "SSV", "Chứng quyền STB/15M/KAFI/C/EU/CASH/2502": "KAFI",
                 "CHUNG QUYEN HPG/KIS/M/CA/T/12": "KIS", "CACB2207": "", "Chứng quyền HPG": ""}
        for name, issuer in names.items():
            under = re.search(r"(?:QUYEN|quyền)[ ./]*([A-Z]{3})", name)
            self.assertEqual(san_ao._issuer(name, under.group(1) if under else ""), issuer, name)

    def test_enrich_warrant_and_future(self):
        warrant = stock("CTCB2619", ref=530.0, last=520.0, kind="W")
        warrant.update(strike=21_349.0, ratio=2.0015, underlying="TCB", last_day="2027-02-11", maturity="2027-02-15")
        row = san_ao.enrich(san_ao.board_row(warrant), stock("TCB", ref=24_000.0, last=24_500.0), None, date(2026, 11, 20))
        self.assertEqual(row["breakeven"], round(21_349 + 520 * 2.0015, 2))
        self.assertEqual((row["base_price"], row["moneyness"]), (24_500.0, "ITM"))
        self.assertAlmostEqual(row["intrinsic"], (24_500 - 21_349) / 2.0015, places=1)
        cheap = san_ao.enrich(san_ao.board_row(warrant), stock("TCB", ref=20_000.0, last=None), None, date(2026, 11, 20))
        self.assertEqual((cheap["base_price"], cheap["moneyness"], cheap["intrinsic"]), (20_000.0, "OTM", 0.0))
        fut = san_ao.enrich(san_ao.board_row(future(last=1808.0)), None, 1812.5, date(2026, 11, 20))
        self.assertEqual((fut["index"], fut["basis"], fut["days_left"]), (1812.5, -4.5, 27))
        self.assertFalse(san_ao.still_trading(future(maturity="2026-11-19"), date(2026, 11, 20)))
        self.assertTrue(san_ao.still_trading(future(maturity="2026-11-20"), date(2026, 11, 20)))
        self.assertTrue(san_ao.still_trading(stock(), date(2026, 11, 20)))

    def test_list_is_fetched_again_each_morning(self):
        morning = datetime(2026, 11, 20, 9, 0, tzinfo=TZ)
        with mock.patch("san_ao.time.time", return_value=morning.timestamp()), \
                mock.patch("san_ao.datetime") as clock:
            clock.now.return_value = morning
            clock.combine = datetime.combine
            yesterday = datetime(2026, 11, 19, 20, 0, tzinfo=TZ).timestamp()
            self.assertTrue(san_ao._due(yesterday, yesterday, san_ao.LIST_TTL, 300))
            early = datetime(2026, 11, 20, 8, 40, tzinfo=TZ).timestamp()
            self.assertFalse(san_ao._due(early, early, san_ao.LIST_TTL, 300))
            failed = morning.timestamp() - 60
            self.assertFalse(san_ao._due(yesterday, failed, san_ao.LIST_TTL, 300))  # Vừa hỏi lỗi: chờ một lúc.


class FeedTests(unittest.TestCase):
    def setUp(self):
        san_ao.forget_all()
        san_ao.remember(stock())

    def test_feed_error_pauses_calls(self):
        with mock.patch("nguon_ngoai.network_on", return_value=True), \
                mock.patch("nguon_ngoai.get_json", side_effect=ValueError("trang HTML")) as get:
            san_ao._fetch(["FPT"])
            self.assertTrue(san_ao._paused())
            san_ao._fetch(["FPT"])
            self.assertEqual(get.call_count, 1)
            self.assertEqual(san_ao.quotes(["FPT"], max_age=0)["FPT"]["last"], 48_000.0)  # Bản cũ vẫn dùng được.
            self.assertEqual(get.call_count, 1)


class RuleTests(unittest.TestCase):
    def test_ticks_and_lots(self):
        self.assertEqual(san_ao.tick(9_990, stock(exchange="HOSE")), 10)
        self.assertEqual(san_ao.tick(25_000, stock(exchange="HOSE")), 50)
        self.assertEqual(san_ao.tick(50_000, stock(exchange="HOSE")), 100)
        self.assertEqual(san_ao.tick(9_000, stock(exchange="HNX")), 100)
        self.assertEqual(san_ao.tick(32_560, stock(kind="E")), 10)
        self.assertEqual(san_ao.tick(1800, future()), 0.1)
        self.assertEqual((san_ao.lot(stock()), san_ao.lot(stock(kind="W")), san_ao.lot(future())), (100, 10, 1))
        self.assertFalse(san_ao.allows_market_order(stock(exchange="UPCOM")))

    def test_stages_and_sessions(self):
        hose, hnx, upcom = stock(), stock(exchange="HNX"), stock(exchange="UPCOM")
        at = lambda h, m, d=19: datetime(2026, 11, d, h, m, tzinfo=TZ)
        self.assertIsNone(san_ao.stage(at(9, 10), hose))
        self.assertEqual(san_ao.stage(at(9, 10), hnx), "lien_tuc")
        self.assertIsNone(san_ao.stage(at(12, 0), hose))
        self.assertIsNone(san_ao.stage(at(14, 40), hose))
        self.assertEqual(san_ao.stage(at(14, 40), upcom), "lien_tuc")
        self.assertEqual(san_ao.stage(at(14, 50), hose), "atc")
        self.assertEqual(san_ao.stage(at(14, 50), upcom), "lien_tuc")
        self.assertIsNone(san_ao.stage(at(15, 0), upcom))
        self.assertIsNone(san_ao.stage(at(10, 0, 21), hose))  # Thứ Bảy.
        self.assertEqual(san_ao.session_day(at(10, 0)), date(2026, 11, 19))
        self.assertEqual(san_ao.session_day(at(15, 30)), date(2026, 11, 20))
        self.assertEqual(san_ao.session_day(at(16, 0, 20)), date(2026, 11, 23))  # Thứ Sáu sau giờ: thứ Hai.
        self.assertEqual(san_ao.add_trading_days(date(2026, 11, 19), 2), date(2026, 11, 23))
        self.assertTrue(san_ao.market_status(OPEN)[0])
        self.assertIn("thứ Hai", san_ao.market_status(at(10, 0, 22))[1])

    def test_codes(self):
        code = san_ao.new_code()
        self.assertEqual(len(code), 12)
        self.assertEqual(san_ao.clean_code(san_ao.show_code(code).lower()), code)
        self.assertEqual(san_ao.clean_code("ABCD-EFGH-IJKL"), "")  # I không có trong bộ chữ.
        self.assertEqual(san_ao.show_code("ABCDEFGHJKLM"), "ABCD-EFGH-JKLM")


class TradeTests(unittest.TestCase):
    def setUp(self):
        san_ao.forget_all()
        self.db = new_db()
        self.account = san_ao.new_account(self.db, "Lan", "khach-1", OPEN)
        self.quote = stock()
        san_ao.remember(self.quote)

    def place(self, side, qty, price=None, kind="LO", quote=None, now=OPEN, quotes=None):
        quote = quote or self.quote
        return san_ao.place(self.db, self.account, side, kind, price, qty, quote, now, quotes or {quote["code"]: quote})

    def cash(self):
        return san_ao.account_row(self.db, self.account)["tien"]

    def test_buy_walks_the_book_and_holds_until_t2(self):
        order_id, error = self.place("mua", 1000, 48_050.0)
        self.assertIsNone(error)
        order = san_ao.order_by_id(self.db, order_id)
        self.assertEqual((order["kl_khop"], order["trang_thai"]), (1000, "khop"))
        self.assertAlmostEqual(order["gia_khop"], 48_025.0)  # 500 ở 48.000 và 500 ở 48.050.
        self.assertAlmostEqual(self.cash(), san_ao.START_CASH - 48_025_000 * (1 + san_ao.FEE))
        held = san_ao.holdings(self.db, self.account, OPEN.date())["FPT"]
        self.assertEqual((held["qty"], held["sellable"]), (1000, 0))
        _, error = self.place("ban", 100, 47_950.0)
        self.assertIn("T+2", error)
        monday = datetime(2026, 11, 23, 10, 0, tzinfo=TZ)
        self.assertEqual(san_ao.holdings(self.db, self.account, monday.date())["FPT"]["sellable"], 1000)
        before = self.cash()
        order_id, error = self.place("ban", 1000, 47_950.0, now=monday)
        self.assertIsNone(error)
        self.assertAlmostEqual(self.cash() - before, 47_950_000 * (1 - san_ao.FEE - san_ao.SELL_TAX))
        self.assertEqual(san_ao.holdings(self.db, self.account, monday.date()), {})

    def test_partial_fill_and_used_levels(self):
        order_id, _ = self.place("mua", 1000, 48_000.0)
        order = san_ao.order_by_id(self.db, order_id)
        self.assertEqual((order["kl_khop"], order["trang_thai"]), (500, "cho"))
        other = san_ao.new_account(self.db, "Minh", "khach-2", OPEN)
        second, _ = san_ao.place(self.db, other, "mua", "LO", 48_000.0, 500, self.quote, OPEN, {"FPT": self.quote})
        self.assertEqual(san_ao.order_by_id(self.db, second)["kl_khop"], 0)  # 500 ở 48.000 đã có người lấy.
        fresh = stock(asks=((48_000.0, 800),))  # Sổ lệnh thật đổi: có thêm hàng.
        san_ao.match_pending(self.db, OPEN, {"FPT": fresh})
        self.assertEqual(san_ao.order_by_id(self.db, order_id)["kl_khop"], 1000)
        self.assertEqual(san_ao.order_by_id(self.db, second)["kl_khop"], 300)

    def test_rules_reject_bad_orders(self):
        self.assertIn("bội của 100", self.place("mua", 150, 48_000.0)[1])
        self.assertIn("bước giá 50", self.place("mua", 100, 48_020.0)[1])
        self.assertIn("biên độ", self.place("mua", 100, 60_000.0)[1])
        self.assertIn("bán khống", self.place("ban", 100, 48_000.0)[1])
        self.assertIn("sức mua", self.place("mua", 20_000, 48_000.0)[1])
        self.assertIn("giờ khớp liên tục", self.place("mua", 100, kind="MP", now=NIGHT)[1])
        upcom = stock("BSR", exchange="UPCOM")
        self.assertIn("chỉ nhận lệnh LO", self.place("mua", 100, kind="MP", quote=upcom)[1])

    def test_market_order_cancels_rest_and_night_orders_wait(self):
        order_id, _ = self.place("mua", 5000, kind="MP")
        order = san_ao.order_by_id(self.db, order_id)
        self.assertEqual((order["kl_khop"], order["trang_thai"]), (4500, "huy"))
        night_id, error = self.place("mua", 100, 48_000.0, now=NIGHT)
        self.assertIsNone(error)
        night = san_ao.order_by_id(self.db, night_id)
        self.assertEqual((night["trang_thai"], night["ngay"]), ("cho", "2026-11-20"))
        san_ao.expire_day(self.db, datetime(2026, 11, 20, 14, 0, tzinfo=TZ))
        self.assertEqual(san_ao.order_by_id(self.db, night_id)["trang_thai"], "cho")
        san_ao.expire_day(self.db, datetime(2026, 11, 20, 15, 0, tzinfo=TZ))
        self.assertEqual(san_ao.order_by_id(self.db, night_id)["trang_thai"], "het")

    def test_pending_buy_holds_cash(self):
        order_id, error = self.place("mua", 9000, 52_000.0 - 1_100, quote=stock(asks=()))
        self.assertIsNone(error)
        self.assertEqual(san_ao.order_by_id(self.db, order_id)["trang_thai"], "cho")
        self.assertIn("sức mua", self.place("mua", 2000, 48_000.0, quote=stock(asks=()))[1])
        self.assertTrue(san_ao.cancel(self.db, self.account, order_id))
        self.assertFalse(san_ao.cancel(self.db, self.account, order_id))
        self.assertIsNone(self.place("mua", 2000, 48_000.0, quote=stock(asks=()))[1])

    def test_atc_fill_at_close(self):
        order_id, _ = self.place("mua", 300, 48_500.0, quote=stock(asks=()))
        close = stock(last=48_300.0, asks=())
        san_ao.match_pending(self.db, datetime(2026, 11, 19, 14, 47, tzinfo=TZ), {"FPT": close})
        order = san_ao.order_by_id(self.db, order_id)
        self.assertEqual((order["trang_thai"], order["gia_khop"]), ("khop", 48_300.0))

    def test_bond_fills_at_reference_when_book_is_empty(self):
        bond = stock("ASSC12601", ref=100_000.0, last=None, bids=(), asks=(), exchange="HNX", kind="T")
        bond.update(ceil=110_000.0, floor=90_000.0)
        order_id, error = self.place("mua", 100, 100_000.0, quote=bond)
        self.assertIsNone(error)
        order = san_ao.order_by_id(self.db, order_id)
        self.assertEqual((order["kl_khop"], order["gia_khop"]), (100, 100_000.0))
        lot_day = self.db.execute("SELECT ve_ngay FROM san_ao_lo WHERE ma = 'ASSC12601'").fetchone()[0]
        self.assertEqual(lot_day, "2026-11-20")  # Trái phiếu T+1.

    def test_futures_long_short_and_realized_profit(self):
        fut = future()
        quotes = {fut["code"]: fut}
        _, error = self.place("mua", 2, 1808.0, quote=fut, quotes=quotes)
        self.assertIsNone(error)
        self.assertAlmostEqual(self.cash(), san_ao.START_CASH - 2 * san_ao.FUTURE_FEE)
        up = future(last=1818.0)
        value = san_ao.valuation(self.db, self.account, OPEN.date(), {fut["code"]: up})
        self.assertAlmostEqual(value["nav"] - self.cash(), 2 * 10 * san_ao.FUTURE_MULTIPLIER)
        self.assertAlmostEqual(value["margin"], 2 * 1818 * san_ao.FUTURE_MULTIPLIER * san_ao.FUTURE_MARGIN)
        down = future(last=1818.0)
        down["bids"] = [{"price": 1818.0, "volume": 50}]
        _, error = self.place("ban", 3, 1818.0, quote=down, quotes={fut["code"]: down})
        self.assertIsNone(error)
        held = san_ao.holdings(self.db, self.account, OPEN.date())[fut["code"]]
        self.assertEqual((held["qty"], held["avg"]), (-1, 1818.0))  # Đóng 2, bán trước 1.
        self.assertAlmostEqual(self.cash(), san_ao.START_CASH + 2 * 10 * san_ao.FUTURE_MULTIPLIER - 5 * san_ao.FUTURE_FEE)

    def test_futures_margin_limit_and_forced_close(self):
        fut = future()
        big = int(san_ao.START_CASH * san_ao.OPEN_RATIO / (1808 * san_ao.FUTURE_MULTIPLIER * san_ao.FUTURE_MARGIN))
        self.assertIn("ký quỹ", self.place("mua", big + 5, 1808.0, quote=fut)[1])
        fut["asks"] = [{"price": 1808.0, "volume": 500}]
        _, error = self.place("mua", big - 2, 1808.0, quote=fut)
        self.assertIsNone(error)
        crash = future(last=1650.0)
        self.assertEqual(san_ao.margin_calls(self.db, OPEN, {fut["code"]: crash}), 1)
        self.assertEqual(san_ao.holdings(self.db, self.account, OPEN.date()), {})
        note = self.db.execute("SELECT ghi_chu FROM san_ao_lenh WHERE kieu = 'TT'").fetchone()[0]
        self.assertIn("đóng vị thế", note)
        self.assertLess(self.cash(), san_ao.START_CASH)

    def test_settlement_of_futures_and_warrants(self):
        fut = future(maturity="2026-11-19")
        self.place("mua", 1, 1808.0, quote=fut, quotes={fut["code"]: fut})
        warrant = stock("CACB2603", ref=460.0, last=390.0, bids=((380.0, 1000),), asks=((390.0, 1000),), kind="W")
        warrant.update(ceil=1270.0, floor=10.0, strike=22_419.0, ratio=1.7245, underlying="ACB", last_day="2026-11-17",
                       maturity="2026-11-19")
        self.db.execute("INSERT INTO san_ao_lo (tk, ma, loai, kl, gia, ve_ngay, han, thuc_hien, ty_le, co_so) "
                        "VALUES (?, 'CACB2603', 'W', 1000, 400, '2026-11-01', '2026-11-19', 22419, 1.7245, 'ACB')",
                        (self.account,))
        acb = stock("ACB", ref=24_000.0, last=24_150.0)
        quotes = {fut["code"]: future(last=1820.0, maturity="2026-11-19"), "ACB": acb}
        self.assertEqual(san_ao.settle(self.db, datetime(2026, 11, 19, 14, 0, tzinfo=TZ), quotes), 0)
        before = self.cash()
        self.assertEqual(san_ao.settle(self.db, datetime(2026, 11, 19, 15, 5, tzinfo=TZ), quotes), 2)
        expected = 12 * san_ao.FUTURE_MULTIPLIER + 1000 * (24_150 - 22_419) / 1.7245
        self.assertAlmostEqual(self.cash() - before, expected, places=2)
        self.assertEqual(san_ao.holdings(self.db, self.account, OPEN.date()), {})

    def test_expired_warrant_value_uses_intrinsic(self):
        item = {"kind": "W", "base": "ACB", "strike": 22_000.0, "ratio": 2.0, "avg": 500.0}
        self.assertEqual(san_ao.mark(item, None, {"ACB": stock("ACB", last=24_000.0)}), 1000.0)
        self.assertEqual(san_ao.mark(item, None, {}), 500.0)

    def test_leaderboard_counts_only_traders(self):
        other = san_ao.new_account(self.db, "Minh", "khach-2", OPEN)
        san_ao.new_account(self.db, "Ngủ quên", "khach-3", OPEN)
        san_ao.place(self.db, other, "mua", "LO", 48_000.0, 100, self.quote, OPEN, {"FPT": self.quote})
        self.place("mua", 1000, 48_050.0)
        san_ao.refresh_navs(self.db, OPEN, {"FPT": stock(last=50_000.0)})
        board, mine, count = san_ao.leaderboard(self.db, self.account)
        self.assertEqual(count, 2)
        self.assertEqual([row["name"] for row in board], ["Lan", "Minh"])
        self.assertEqual(mine["rank"], 1)
        self.assertGreater(board[0]["gain"], board[1]["gain"])


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("san_ao_tk", "san_ao_lenh", "san_ao_lo"):
            run_sql(f"DELETE FROM {table}")
        san_ao.forget_all()
        san_ao.remember(stock())
        san_ao.remember(future())
        trang.choi_san_ao.SAN_AO_POLL.clear()
        self.client.environ_base["HTTP_USER_AGENT"] = BROWSER_UA

    def fresh_client(self):
        client = self.client.application.test_client()
        client.environ_base.update(HTTP_ACCEPT_LANGUAGE="vi-VN", HTTP_USER_AGENT=BROWSER_UA)
        return client

    def cookie(self, response):
        return next((line for line in response.headers.getlist("Set-Cookie") if line.startswith("san_ao=")), "")

    def page_token(self, client=None):
        html = (client or self.client).get("/choi/san-ao").get_data(as_text=True)
        return re.search(r'data-csrf="([^"]+)"', html).group(1)

    def open_account(self, name="Lan", client=None):
        client = client or self.client
        return client.post("/choi/san-ao/mo-tai-khoan", data={"csrf_token": self.page_token(client), "ten": name})

    def test_page_and_hub(self):
        html = self.client.get("/choi/san-ao").get_data(as_text=True)
        self.assertIn("Sàn ảo", html)
        self.assertIn("choi/san-ao.js", html)
        self.assertIn("Mở tài khoản", html)
        self.assertNotIn("style=", html)
        self.assertIn("/choi/san-ao", self.client.get("/choi").get_data(as_text=True))
        self.assertIn("/choi/san-ao", self.client.get("/sitemap.xml").get_data(as_text=True))

    def test_board_and_search_json(self):
        data = self.client.get("/choi/san-ao/bang.json?nhom=ma&ma=fpt,VN30F2612,KHONGCO").get_json()
        self.assertEqual([row["label"] for row in data["rows"]], ["FPT", "VN30F2612"])
        self.assertEqual(data["rows"][0]["lot"], 100)
        self.assertIn("status", data)
        found = self.client.get("/choi/san-ao/tim.json?q=vn30f").get_json()["items"]
        self.assertEqual(found[0]["label"], "VN30F2612")
        self.assertEqual(self.client.get("/choi/san-ao/tai-khoan.json").get_json(), {"account": None})

    def test_board_columns_of_each_group(self):
        warrant = stock("CFPT2601", ref=1_200.0, last=1_250.0, kind="W")
        warrant.update(name="Chứng quyền FPT/HSC/Call/EU/Cash/6M/01", strike=45_000.0, ratio=4.0, underlying="FPT",
                       last_day="2027-01-20", maturity="2027-01-22", issuer="HSC")
        san_ao.remember(warrant)
        san_ao.remember(future("41I1GB000", maturity="2026-11-19"))
        with san_ao._lock:
            san_ao._groups.update(cw=[("CFPT2601", "FPT", 1000)], at=san_ao.time.time(), tried=san_ao.time.time())
        now = datetime(2026, 11, 20, 10, 0, tzinfo=TZ)
        index = {"data": {"closes": [1830.0, 1812.5], "date": "20/11/2026"}, "fetched_at": now}
        with patch_site("datetime", wraps=datetime) as clock, \
                mock.patch.object(dich_vu.price_board.index, "current", return_value=index):
            clock.now.return_value = now
            cw = self.client.get("/choi/san-ao/bang.json?nhom=cw").get_json()
            ps = self.client.get("/choi/san-ao/bang.json?nhom=ps").get_json()
        row = cw["rows"][0]
        self.assertEqual((row["strike"], row["base_price"], row["moneyness"], row["issuer"]), (45_000.0, 48_000.0, "ITM", "HSC"))
        self.assertEqual(row["breakeven"], 50_000.0)
        self.assertEqual(cw["bases"], ["FPT"])
        self.assertEqual([row["label"] for row in ps["rows"]], ["VN30F2612"])  # Hợp đồng đáo hạn hôm qua đã ẩn.
        self.assertEqual((ps["rows"][0]["basis"], ps["index"]["value"]), (-4.5, 1812.5))
        self.assertIn("lấy lúc 10:00", ps["index"]["note"])
        html = self.client.get("/choi/san-ao").get_data(as_text=True)
        self.assertIn("data-sa-details", html)
        self.assertIn("data-sa-head", html)

    def test_open_trade_restore_and_leave(self):
        response = self.open_account("Lan")
        self.assertEqual(response.status_code, 200)
        code = response.get_json()["code"]
        cookie = self.cookie(response)
        self.assertIn("san_ao=", cookie)
        self.assertIn("Path=/choi/san-ao", cookie)
        self.assertIn("HttpOnly", cookie)
        me = self.client.get("/choi/san-ao/tai-khoan.json").get_json()
        self.assertEqual(me["account"]["name"], "Lan")
        self.assertEqual(me["money"]["nav"], san_ao.START_CASH)
        self.assertIn("Tài khoản của Lan", self.client.get("/choi/san-ao").get_data(as_text=True))
        with mock.patch("san_ao.stage", return_value="lien_tuc"):
            reply = self.client.post("/choi/san-ao/dat-lenh", data={
                "csrf_token": self.page_token(), "ma": "FPT", "chieu": "mua", "kieu": "LO", "gia": "48,05", "kl": "200"})
        self.assertEqual(reply.status_code, 200, reply.get_data(as_text=True))
        data = reply.get_json()
        self.assertIn("Đã khớp 200/200 FPT", data["message"])
        self.assertEqual(data["money"]["positions"][0]["qty"], 200)
        run_sql("UPDATE san_ao_tk SET nav = 510000000")
        board = self.client.get("/choi/san-ao").get_data(as_text=True)
        self.assertIn("+2,00% · 510,0 triệu", board)
        self.assertIn("choi-cua-ban", board)
        bad = self.client.post("/choi/san-ao/dat-lenh", data={
            "csrf_token": self.page_token(), "ma": "FPT", "chieu": "ban", "kieu": "LO", "gia": "48", "kl": "100"})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("T+2", bad.get_json()["loi"])
        other = self.fresh_client()
        wrong = other.post("/choi/san-ao/khoi-phuc", data={"csrf_token": self.page_token(other), "ma": "ABCD-EFGH-JKLM"})
        self.assertEqual(wrong.status_code, 404)
        right = other.post("/choi/san-ao/khoi-phuc", data={"csrf_token": self.page_token(other), "ma": code.lower()})
        self.assertEqual(right.status_code, 200)
        self.assertEqual(other.get("/choi/san-ao/tai-khoan.json").get_json()["account"]["code"], code)
        out = other.post("/choi/san-ao/thoat", data={"csrf_token": self.page_token(other)})
        self.assertTrue(self.cookie(out).startswith("san_ao=;"))

    def test_order_needs_account_and_csrf(self):
        reply = self.client.post("/choi/san-ao/dat-lenh", data={"csrf_token": self.page_token(), "ma": "FPT",
                                                                "chieu": "mua", "kieu": "LO", "gia": "48", "kl": "100"})
        self.assertEqual(reply.status_code, 401)
        self.assertEqual(self.client.post("/choi/san-ao/mo-tai-khoan", data={"ten": "x"}).status_code, 400)

    def test_cancel_pending_order(self):
        self.open_account()
        with mock.patch("san_ao.stage", return_value=None):
            data = self.client.post("/choi/san-ao/dat-lenh", data={
                "csrf_token": self.page_token(), "ma": "FPT", "chieu": "mua", "kieu": "LO", "gia": "47,5", "kl": "100"}).get_json()
        self.assertIn("đang chờ khớp", data["message"])
        order_id = data["orders"][0]["id"]
        done = self.client.post("/choi/san-ao/huy-lenh", data={"csrf_token": self.page_token(), "id": order_id}).get_json()
        self.assertEqual(done["orders"][0]["status"], "huy")
        again = self.client.post("/choi/san-ao/huy-lenh", data={"csrf_token": self.page_token(), "id": order_id})
        self.assertEqual(again.status_code, 400)

    def test_account_opening_is_limited(self):
        for _ in range(3):
            self.assertEqual(self.open_account(client=self.fresh_client()).status_code, 200)
        self.assertEqual(self.open_account().status_code, 429)


if __name__ == "__main__":
    unittest.main()
