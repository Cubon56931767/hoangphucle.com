import unittest

import co_phieu


def price(code, floor, pct, value, close=10.0, ceil=10.7, bottom=9.3):
    return {"code": code, "floor": floor, "pctChange": pct, "nmValue": value, "close": close,
            "ceilingPrice": ceil, "floorPrice": bottom}


def market():
    rows = [price(f"A{i:02d}", "HOSE", 1.0, 1e9) for i in range(60)]
    rows += [price(f"B{i:02d}", "HOSE", -2.0, 3e9) for i in range(50)]
    rows += [price("CTR", "HNX", 6.9, 2e9, close=10.7), price("SAN", "UPCOM", -7.0, 1e9, close=9.3),
             price("NGU", "HOSE", 0.0, 0.0), {"code": "x!", "floor": "HOSE"}]
    flows = [{"code": "A00", "floor": "HOSE", "netVal": 5e10}, {"code": "B00", "floor": "HOSE", "netVal": -8e10},
             {"code": "CTR", "floor": "HNX", "netVal": 1e9}]
    return co_phieu.parse_market({"data": rows}, {"data": flows}, "2026-11-16")


class WholeMarketTests(unittest.TestCase):
    def test_breadth_counts_only_traded_and_finds_ceiling_floor(self):
        view = co_phieu.market_view(market(), [("Ngân hàng", ["A00", "A01", "B00"]), ("Trống", ["ZZZ"])])
        hose = view["breadth"][0]
        self.assertEqual((hose["floor"], hose["up"], hose["down"], hose["flat"], hose["total"]), ("HOSE", 60, 50, 0, 110))
        hnx = next(b for b in view["breadth"] if b["floor"] == "HNX")
        self.assertEqual(hnx["ceil"], 1)
        upcom = next(b for b in view["breadth"] if b["floor"] == "UPCOM")
        self.assertEqual(upcom["bottom"], 1)
        self.assertEqual(view["day"], "16/11/2026")

    def test_sector_change_is_value_weighted_and_empty_sector_hidden(self):
        view = co_phieu.market_view(market(), [("Ngân hàng", ["A00", "A01", "B00"]), ("Trống", ["ZZZ"])])
        self.assertEqual([g["name"] for g in view["sectors"]], ["Ngân hàng"])
        bank = view["sectors"][0]
        self.assertAlmostEqual(bank["change"], (1 * 1e9 * 2 - 2 * 3e9) / 5e9)
        self.assertEqual(bank["change_text"], "-0,80%")
        self.assertEqual(bank["net_text"], "-30,0")

    def test_foreign_top_lists_and_totals(self):
        view = co_phieu.market_view(market(), [])
        self.assertEqual([r["code"] for r in view["buy"]], ["A00", "CTR"])
        self.assertEqual([r["code"] for r in view["sell"]], ["B00"])
        self.assertEqual(view["buy"][0]["net"], "+50,0")
        # Thanh trong hai danh sách đều tính từ mép trái, mã lớn nhất dài hết cỡ.
        self.assertEqual((view["sell"][0]["w"], view["buy"][0]["w"]), (100.0, 62.5))
        self.assertEqual({t["floor"]: t["net"] for t in view["foreign_totals"]}, {"HOSE": "-30,0", "HNX": "+1,0"})

    def test_bad_or_thin_data_gives_none(self):
        self.assertIsNone(co_phieu.parse_market({"data": [price("AAA", "HOSE", 1, 1)]}, {}, "2026-11-16"))
        self.assertIsNone(co_phieu.market_view(None, None))
        self.assertIsNone(co_phieu.parse_sectors({"data": [{"vietnameseName": "X", "codeList": None}]}))


class ForeignTests(unittest.TestCase):
    def test_sessions_sorted_room_and_bars(self):
        data = co_phieu.parse_foreign({"data": [
            {"tradingDate": "2026-11-16", "netVal": -8.4e10, "buyVal": 1e10, "sellVal": 9.4e10, "currentRoom": 4e8, "totalRoom": 1e9},
            {"tradingDate": "2026-11-13", "netVal": 2e10, "buyVal": 3e10, "sellVal": 1e10},
            {"tradingDate": "bad", "netVal": 1},
        ]})
        self.assertEqual([day.day for day, *_ in data["sessions"]], [13, 16])
        self.assertAlmostEqual(data["room"], 0.4)
        view = co_phieu.foreign_view(data)
        self.assertEqual((view["buy_days"], view["sell_days"], view["room"], view["total"]), (1, 1, "40,0%", "-64,0"))
        self.assertEqual([b["dir"] for b in view["bars"]], ["up", "down"])
        self.assertIsNone(co_phieu.foreign_view(None))


if __name__ == "__main__":
    unittest.main()
