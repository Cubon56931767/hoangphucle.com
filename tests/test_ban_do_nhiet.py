"""Thẻ bốn chỉ số và bản đồ nhiệt cả thị trường ở trang Thị trường (ban_do_nhiet.py, co_phieu.market_caps).

Số mẫu viết theo đúng dạng VNDirect trả về (đã đối chiếu với nguồn thật ngày 17/11/2026: dchart cho VNINDEX, VN30,
HNX, UPCOM; api-finfo stock_prices, industry_classification, ratios/latest chỉ số 51003). Không gọi mạng.
"""
import json
import os
import re
import time
import unittest
from datetime import datetime
from itertools import combinations
from pathlib import Path
from unittest import mock

import ban_chu
import ban_do_nhiet as bdn
import co_phieu
import market
import prices
from test_app import SiteTestCase, run_sql
import dich_vu

ROOT = Path(__file__).resolve().parent.parent
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
LONG_DASH = chr(0x2014)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/142.0 Safari/537.36"}


def price(code, floor, pct, value, close=10.0, ceil=10.7, bottom=9.3):
    return {"code": code, "floor": floor, "pctChange": pct, "nmValue": value, "close": close,
            "ceilingPrice": ceil, "floorPrice": bottom}


def sample_market():
    """111 mã HOSE có khớp lệnh ở hai ngành (một mã chưa xếp ngành), một mã không khớp lệnh, một mã HNX, một mã UPCOM."""
    rows = [price(f"N{i:02d}", "HOSE", 1.5 - i * 0.05, 1e9 + i * 1e7) for i in range(60)]
    rows += [price(f"B{i:02d}", "HOSE", -0.5, 2e9) for i in range(48)]
    rows += [price("VIC", "HOSE", 6.98, 5e11, close=107.0, ceil=107.0, bottom=93.0),
             price("SAN", "HOSE", -6.99, 3e9, close=9.3),
             price("LE1", "HOSE", 0.004, 1e9),
             price("NGU", "HOSE", 0.0, 0.0),
             price("HN1", "HNX", 9.9, 1e9, close=11.0, ceil=11.0, bottom=9.0),
             price("UP1", "UPCOM", -2.0, 1e9)]
    data = co_phieu.parse_market({"data": rows}, {"data": []}, "2026-11-17")
    data["fetched"] = datetime(2026, 11, 17, 15, 12, tzinfo=bdn.TIMEZONE).timestamp()
    return data


SECTORS = [("Ngân hàng", [f"N{i:02d}" for i in range(60)] + ["VIC"]),
           ("Bất động sản", [f"B{i:02d}" for i in range(48)] + ["SAN", "NGU", "HN1", "UP1"])]


def caps_for(data, skip=()):
    return {code: (row["value"] * 50) for code, row in data["prices"].items() if code not in skip}


def dchart(symbol, sessions=40, start=1700.0, step=1.0, now=None):
    """Lịch sử ngày kiểu dchart: t là 0 giờ UTC mỗi phiên, c là giá đóng cửa."""
    now = int(now or time.time())
    day = now - now % 86400
    stamps = [day - (sessions - 1 - i) * 86400 for i in range(sessions)]
    closes = [round(start + i * step, 2) for i in range(sessions)]
    return json.dumps({"t": stamps, "c": closes, "o": closes, "h": closes, "l": closes, "v": [1] * sessions,
                       "s": "ok"}).encode()


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return max(0.0, min(ax + aw, bx + bw) - max(ax, bx)) * max(0.0, min(ay + ah, by + bh) - max(ay, by))


class SquarifyTests(unittest.TestCase):
    VALUES = [500, 60, 60, 33, 21, 13, 8, 5, 3, 2, 1, 1, 0.5]

    def check(self, values, x, y, w, h, **options):
        rects = bdn.squarify(values, x, y, w, h, **options)
        self.assertEqual(len(rects), len(values))
        total = sum(v for v in values if v > 0)
        for value, rect in zip(values, rects):
            with self.subTest(value=value):
                if value <= 0:
                    self.assertEqual(rect[2:], (0.0, 0.0))
                    continue
                # Diện tích tỷ lệ với giá trị.
                self.assertAlmostEqual(rect[2] * rect[3] / (w * h), value / total, places=9)
                # Nằm trong khung.
                self.assertGreaterEqual(rect[0], x - 1e-9)
                self.assertGreaterEqual(rect[1], y - 1e-9)
                self.assertLessEqual(rect[0] + rect[2], x + w + 1e-9)
                self.assertLessEqual(rect[1] + rect[3], y + h + 1e-9)
        # Không ô nào chồng lên ô nào.
        for (i, a), (j, b) in combinations(enumerate(rects), 2):
            self.assertLess(overlap(a, b), 1e-6, (i, j))
        # Phủ kín khung.
        self.assertAlmostEqual(sum(r[2] * r[3] for r in rects), w * h, places=6)
        return rects

    def test_wide_tall_and_offset_frames(self):
        for frame in ((0, 0, 960, 560), (0, 0, 340, 600), (12.5, 40, 100, 30), (0, 0, 1, 1)):
            with self.subTest(frame=frame):
                self.check(self.VALUES, *frame)

    def test_input_order_kept_and_largest_top_left(self):
        values = [3, 10, 1, 6]
        rects = self.check(values, 0, 0, 400, 300)
        self.assertEqual(rects[1][:2], (0, 0))  # Ô lớn nhất ở góc trên bên trái.

    def test_keep_order_puts_the_last_value_last(self):
        values = [10, 6, 3, 30]  # Ô "Khác" lớn nhưng vẫn nằm cuối.
        rects = self.check(values, 0, 0, 400, 300, keep_order=True)
        self.assertEqual(rects[0][:2], (0, 0))
        self.assertAlmostEqual(rects[3][0] + rects[3][2], 400)
        self.assertAlmostEqual(rects[3][1] + rects[3][3], 300)

    def test_zero_negative_and_empty(self):
        self.check([5, 0, -3, 5], 0, 0, 100, 100)
        self.assertEqual(bdn.squarify([], 0, 0, 10, 10), [])
        self.assertEqual(bdn.squarify([1, 2], 0, 0, 0, 10), [(0, 0, 0.0, 0.0)] * 2)

    def test_equal_values_give_near_squares(self):
        rects = self.check([1] * 16, 0, 0, 400, 400)
        for rect in rects:
            self.assertLess(max(rect[2] / rect[3], rect[3] / rect[2]), 1.5)


class BucketTests(unittest.TestCase):
    def test_steps_and_vietnamese_convention(self):
        cases = {0.5: "u1", 0.99: "u1", 1.0: "u2", 2.99: "u2", 3.0: "u3", 6.5: "u3",
                 -0.5: "d1", -1.0: "d2", -2.99: "d2", -3.0: "d3", -6.9: "d3", 0.0: "0", 0.004: "0", -0.004: "0"}
        for pct, expected in cases.items():
            with self.subTest(pct=pct):
                self.assertEqual(bdn.bucket(pct), expected)

    def test_ceiling_and_floor(self):
        self.assertEqual(bdn.bucket(6.98, close=107.0, ceiling=107.0, floor=93.0), "c")
        self.assertEqual(bdn.bucket(-6.99, close=93.0, ceiling=107.0, floor=93.0), "f")
        self.assertEqual(bdn.bucket(6.5, close=106.5, ceiling=107.0, floor=93.0), "u3")
        # Số lạ: đóng cửa bằng giá trần mà không tăng thì không tô tím.
        self.assertEqual(bdn.bucket(0.0, close=10.0, ceiling=10.0, floor=10.0), "0")
        self.assertEqual(bdn.bucket(2.0, close=10.2, ceiling=None, floor=None), "u2")

    def test_every_bucket_has_a_colour_in_the_stylesheet(self):
        css = (ROOT / "frontend" / "styles" / "pages" / "ban-do-nhiet.css").read_text(encoding="utf-8")
        tokens = {"c": "ceil", "f": "floor", "0": "flat", "u1": "up-1", "u2": "up-2", "u3": "up-3",
                  "d1": "down-1", "d2": "down-2", "d3": "down-3"}
        for cls, _ in bdn.SCALE:
            with self.subTest(cls=cls):
                ink = "--s-heat-ink-strong" if cls in ("c", "f") else "--s-heat-ink,"
                rule = re.search(r"\.bdn-" + re.escape(cls) + r" \{([^}]*)\}", css).group(1)
                self.assertIn(f"var(--s-heat-{tokens[cls]},", rule)
                self.assertIn(ink, rule)


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.market = sample_market()

    def test_floor_filter_traded_only_sectors_and_unsorted(self):
        groups, by = bdn.groups_for(self.market, SECTORS, caps_for(self.market), "hose")
        self.assertEqual(by, "cap")
        names = [name for name, _ in groups]
        self.assertEqual(set(names), {"Ngân hàng", "Bất động sản", bdn.UNSORTED})
        codes = {item["code"] for _, items in groups for item in items}
        self.assertNotIn("NGU", codes)  # Không khớp lệnh.
        self.assertNotIn("HN1", codes)  # Sàn khác.
        self.assertIn("LE1", dict(groups)[bdn.UNSORTED][0]["code"])
        # Ngành lớn trước, mã lớn trước.
        totals = [sum(item["size"] for item in items) for _, items in groups]
        self.assertEqual(totals, sorted(totals, reverse=True))
        bank = dict(groups)["Ngân hàng"]
        self.assertEqual(bank[0]["code"], "VIC")
        self.assertEqual(bank[0]["cls"], "c")
        self.assertEqual(next(i for i in dict(groups)["Bất động sản"] if i["code"] == "SAN")["cls"], "f")

    def test_other_floors_and_vn30(self):
        groups, _ = bdn.groups_for(self.market, SECTORS, caps_for(self.market), "hnx")
        self.assertEqual([[i["code"] for i in items] for _, items in groups], [["HN1"]])
        groups, _ = bdn.groups_for(self.market, SECTORS, caps_for(self.market), "upcom")
        self.assertEqual([[i["code"] for i in items] for _, items in groups], [["UP1"]])
        groups, _ = bdn.groups_for(self.market, SECTORS, caps_for(self.market), "vn30", ["VIC", "B01", "XXX", "VIC"])
        self.assertEqual(sorted(i["code"] for _, items in groups for i in items), ["B01", "VIC"])

    def test_size_by_cap_falls_back_to_trading_value(self):
        groups, by = bdn.groups_for(self.market, SECTORS, None, "hose")
        self.assertEqual(by, "value")
        self.assertEqual(dict(groups)["Ngân hàng"][0]["size"], 5e11)
        # Thiếu vốn hoá hơn 10% số mã: cũng chia theo giá trị khớp lệnh.
        many = [code for code in self.market["prices"] if code.startswith("B")][:20]
        _, by = bdn.groups_for(self.market, SECTORS, caps_for(self.market, skip=many), "hose")
        self.assertEqual(by, "value")
        # Thiếu vài mã lẻ: vẫn theo vốn hoá, mã thiếu không có ô.
        groups, by = bdn.groups_for(self.market, SECTORS, caps_for(self.market, skip=["B00"]), "hose")
        self.assertEqual(by, "cap")
        self.assertNotIn("B00", {i["code"] for _, items in groups for i in items})

    def test_choice_of(self):
        self.assertEqual(bdn.choice_of("HNX"), "hnx")
        self.assertEqual(bdn.choice_of("<b>"), "hose")
        self.assertEqual(bdn.choice_of(None), "hose")


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.market = sample_market()
        self.groups, _ = bdn.groups_for(self.market, SECTORS, caps_for(self.market), "hose")

    def test_split_small_keeps_biggest_and_groups_the_rest(self):
        items = [{"code": f"M{i}", "size": size} for i, size in enumerate([100, 50, 20, 5, 2, 1])]
        spec = {"per_sector": 3, "min_area": 10}
        kept, rest = bdn.split_small(items, 178, spec)
        self.assertEqual([i["code"] for i in kept], ["M0", "M1", "M2"])
        self.assertEqual([i["code"] for i in rest], ["M3", "M4", "M5"])
        # Theo diện tích: ô dưới min_area thì gom.
        kept, rest = bdn.split_small(items, 178, {"per_sector": 10, "min_area": 15})
        self.assertEqual([i["code"] for i in kept], ["M0", "M1", "M2"])
        # Chỉ còn một mã nhỏ: không gom thành "Khác 1 mã".
        kept, rest = bdn.split_small(items[:4], 175, {"per_sector": 3, "min_area": 1})
        self.assertEqual((len(kept), rest), (4, []))
        # Mã lớn nhất luôn có ô riêng.
        kept, _ = bdn.split_small(items, 1, {"per_sector": 3, "min_area": 1000})
        self.assertEqual([i["code"] for i in kept], ["M0"])

    def test_tiles_inside_bounds_without_overlap(self):
        for name, spec in bdn.LAYOUTS.items():
            drawn = bdn.layout(self.groups, spec)
            rects = [(t["x"], t["y"], t["w"], t["h"]) for t in drawn["tiles"]]
            with self.subTest(layout=name):
                self.assertTrue(rects)
                for x, y, w, h in rects:
                    self.assertGreaterEqual(x, 0)
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(x + w, spec["width"] + 0.15)
                    self.assertLessEqual(y + h, spec["height"] + 0.15)
                for a, b in combinations(rects, 2):
                    self.assertLess(overlap(a, b), 0.5)

    def test_other_tile_on_phones_is_last_and_not_a_link(self):
        drawn = bdn.layout(self.groups, bdn.LAYOUTS["hep"])
        others = [t for t in drawn["tiles"] if t["other"]]
        self.assertTrue(others)
        for tile in others:
            self.assertIsNone(tile["href"])
            self.assertIn("mã", tile["title"])
        bank = [t for t in drawn["tiles"] if "Ngân hàng" in t["title"]]
        self.assertTrue(bank[-1]["other"])  # Ô "Khác" của ngành nằm cuối.
        self.assertEqual(bank[-1]["code"], bdn.OTHER)
        self.assertLessEqual(len(bank), bdn.LAYOUTS["hep"]["per_sector"] + 1)
        # Mọi mã vẫn có ô riêng ở bản danh sách.
        listed = {i["code"] for g in bdn._list_view(self.groups) for i in g["items"]}
        self.assertEqual(listed, {i["code"] for _, items in self.groups for i in items})

    def test_areas_follow_size_within_a_sector(self):
        drawn = bdn.layout(self.groups, bdn.LAYOUTS["rong"])
        bank = {t["code"]: t for t in drawn["tiles"] if not t["other"] and "Ngân hàng" in t["title"]}
        sizes = {i["code"]: i["size"] for i in dict(self.groups)["Ngân hàng"]}
        gap = bdn.TILE_GAP
        # Diện tích trước khi chừa khoảng trống 2 đơn vị, chia cho cỡ, gần như bằng nhau giữa các mã.
        ratios = [(t["w"] + gap) * (t["h"] + gap) / sizes[code] for code, t in bank.items()]
        self.assertLess(max(ratios) / min(ratios), 1.05)

    def test_labels_only_where_they_fit(self):
        for name, spec in bdn.LAYOUTS.items():
            for tile in bdn.layout(self.groups, spec)["tiles"]:
                label = tile.get("label")
                with self.subTest(layout=name, code=tile["code"]):
                    if not label:
                        continue
                    self.assertGreaterEqual(label["code_size"], spec["min_font"])
                    self.assertLessEqual(label["code_size"], spec["max_font"])
                    self.assertLessEqual(len(tile["code"]) * bdn.MONO_CHAR * label["code_size"], tile["w"] - 2 * bdn.LABEL_PAD + 0.2)
                    if label["pct_size"]:
                        self.assertGreaterEqual(label["pct_size"], spec["min_font"] - 1)
                        self.assertLessEqual(len(tile["pct"]) * bdn.MONO_CHAR * label["pct_size"], tile["w"] - 2 * bdn.LABEL_PAD + 0.2)
        self.assertIsNone(bdn.fit_label("VCB", "+1,00%", 12, 12, bdn.LAYOUTS["rong"]))
        self.assertEqual(bdn.fit_label("VCB", "+1,00%", 40, 20, bdn.LAYOUTS["rong"])[1], 0)  # Chỉ đủ chỗ cho mã.

    def test_sector_label_is_clipped(self):
        self.assertEqual(bdn.clip_text("Ngân hàng", 200, 11), "Ngân hàng")
        clipped = bdn.clip_text("Hàng hóa và dịch vụ công nghiệp", 80, 11)
        self.assertTrue(clipped.endswith("…"))
        self.assertLessEqual(len(clipped) * bdn.SANS_CHAR * 11, 80)
        self.assertEqual(bdn.clip_text("Hàng hóa và dịch vụ công nghiệp", 15, 11), "")


class PageViewTests(unittest.TestCase):
    def test_page_has_age_both_layouts_and_list(self):
        data = sample_market()
        heat = bdn.page(data, SECTORS, caps_for(data), "HOSE", names={"VIC": {"short": "Tập đoàn VINGROUP"}})
        self.assertEqual(heat["choice"], "hose")
        self.assertEqual(heat["age"], "Dữ liệu phiên 17/11, cập nhật 15:12")
        self.assertEqual(set(heat["maps"]), {"rong", "hep"})
        vic = next(t for t in heat["maps"]["rong"]["tiles"] if t["code"] == "VIC")
        self.assertEqual(vic["href"], "/thi-truong/VIC")
        self.assertEqual(vic["title"].split("\n")[:3], ["VIC +6,98%, giá trần", "Tập đoàn VINGROUP, ngành Ngân hàng",
                                                       "Giá 107,00 nghìn đồng"])
        self.assertEqual(heat["count"], 111)

    def test_no_market_or_nothing_traded(self):
        self.assertIsNone(bdn.page(None, SECTORS, None, "hose"))
        heat = bdn.page(sample_market(), SECTORS, None, "vn30", vn30=["ZZZ"])
        self.assertEqual((heat["count"], heat["maps"], heat["list"]), (0, {}, []))


class TextTests(unittest.TestCase):
    def test_text_lists_movers_per_sector_within_width(self):
        data = sample_market()
        heat = bdn.page(data, SECTORS, caps_for(data), "hose")
        lines = bdn.text_lines(heat)
        self.assertEqual(lines[0], "Bản đồ nhiệt HOSE. Dữ liệu phiên 17/11, cập nhật 15:12.")
        self.assertIn("?san=hnx", lines[2])
        text = "\n".join(lines)
        self.assertIn("Ngân hàng (61 mã, bình quân", text)
        self.assertIn("VIC +6,98% trần", text)
        self.assertIn("SAN -6,99% sàn", text)
        self.assertIn("  Tăng: VIC", text)
        self.assertLessEqual(max(len(line) for line in lines), bdn.TEXT_WIDTH)
        self.assertEqual(bdn.text_lines(None), [])

    def test_index_text(self):
        board = {"index": None, "indices": {symbol: {"data": market.parse_history(dchart(symbol)),
                                                       "fetched_at": datetime.now(prices.TIMEZONE)}
                                              for symbol in ("VNINDEX", "HNX", "UPCOM")},
                 "stocks": None, "codes": [], "gold": None, "fx": None, "crypto": None, "live": False}
        lines = bdn.index_text(prices.view(board))
        self.assertEqual([line.split()[0] for line in lines], ["VN-Index", "HNX-Index", "UPCoM-Index"])
        self.assertIn("▲ +1,00", lines[0])
        self.assertTrue(lines[0].endswith("+0,06%"))


class IndexTests(unittest.TestCase):
    def test_parse_each_symbol(self):
        for symbol, start in (("VNINDEX", 1700.0), ("VN30", 1850.0), ("HNX", 250.0), ("UPCOM", 120.0)):
            with self.subTest(symbol=symbol):
                quote = market.parse_history(dchart(symbol, start=start, step=-0.5))
                self.assertEqual(len(quote["closes"]), market.SPARK_POINTS)
                self.assertEqual(len(quote["days"]), market.SPARK_POINTS)
                self.assertRegex(quote["days"][0], r"^\d{2}/\d{2}/\d{4}$")
                self.assertEqual(quote["days"][-1], quote["date"])
                self.assertEqual(quote["diff"], "-0,50")
                self.assertEqual(quote["before"], round(start + 9 * -0.5, 2))
                self.assertEqual(quote["direction"], "down")
        short = market.parse_history(dchart("HNX", sessions=5))
        self.assertIsNone(short["before"])
        self.assertEqual(len(short["days"]), 5)

    def test_board_fetches_each_symbol_from_dchart(self):
        board = prices.Board(enabled=True)
        asked = []

        def fake(url):
            asked.append(url)
            symbol = re.search(r"symbol=(\w+)", url).group(1)
            return dchart(symbol)

        with mock.patch.object(prices, "http_get", side_effect=fake):
            for symbol, _ in prices.INDICES:
                quote = board._fetch_index() if symbol == "VN30" else board._fetch_symbol(symbol)
                self.assertEqual(quote["value"], "1.739,00")
        self.assertEqual([re.search(r"symbol=(\w+)", url).group(1) for url in asked], ["VNINDEX", "VN30", "HNX", "UPCOM"])
        self.assertTrue(all(url.startswith("https://dchart-api.vndirect.com.vn/dchart/history?") for url in asked))
        self.assertEqual(set(board.indices), {"VNINDEX", "HNX", "UPCOM"})

    def test_index_feeds_are_cached_between_refreshes(self):
        board = prices.Board(enabled=True)
        feed = board.indices["HNX"]
        calls = []
        feed.fetch = lambda: calls.append(1) or market.parse_history(dchart("HNX"))
        feed._update()
        with mock.patch.object(threading_module(), "Thread") as thread:
            for _ in range(5):
                self.assertEqual(feed.current()["data"]["value"], "1.739,00")
            thread.assert_not_called()  # Chưa tới hạn làm mới: không hỏi lại dchart.
        self.assertEqual(len(calls), 1)
        with mock.patch.object(threading_module(), "Thread"):  # Các nguồn khác của Board không được gọi mạng.
            self.assertEqual(board.snapshot([])["indices"]["HNX"]["data"]["value"], "1.739,00")

    def test_view_cells_states_and_shape(self):
        now = datetime.now(prices.TIMEZONE)
        quotes = {s: market.parse_history(dchart(s, step=1 if s != "HNX" else -1)) for s, _ in prices.INDICES}
        board = {"index": {"data": quotes["VN30"], "fetched_at": now},
                 "indices": {s: {"data": quotes[s], "fetched_at": now} for s in ("VNINDEX", "HNX", "UPCOM")},
                 "stocks": None, "codes": [], "gold": None, "fx": None, "crypto": None, "live": True}
        view = prices.view(board, now)
        self.assertEqual(view["cells"]["x:VNINDEX:value"], "1.739,00")
        self.assertEqual(view["cells"]["x:VNINDEX:change"], "▲ +1,00")
        self.assertEqual(view["cells"]["x:HNX:change"], "▼ -1,00")
        self.assertEqual(view["cells"]["x:HNX:pct"], "-0,06%")
        self.assertEqual(view["states"]["x:HNX"], "down")
        self.assertIn("x:VNINDEX,VN30,HNX,UPCOM", view["shape"])
        self.assertTrue(view["cells"]["m:chi-so"].startswith("Lấy lúc"))
        cards = bdn.index_cards(board, view)
        self.assertEqual([c["name"] for c in cards], ["VN-Index", "VN30", "HNX-Index", "UPCoM-Index"])
        self.assertEqual(cards[2]["chart"]["dir"], "down")

    def test_mini_chart_geometry(self):
        quote = market.parse_history(dchart("VNINDEX", start=100.0, step=2.0))
        chart = bdn.mini_chart("VN-Index", quote)
        points = [tuple(map(float, pair.split(","))) for pair in chart["line"].split()]
        self.assertEqual(len(points), 30)
        self.assertEqual((points[0][0], points[-1][0]), (0.0, bdn.CHART_W))
        self.assertEqual(chart["base"], points[0][1])  # Nét đứt đúng mức phiên đầu.
        self.assertEqual(chart["dir"], "up")
        self.assertLess(points[-1][1], points[0][1])  # Cao hơn thì nằm trên (y nhỏ hơn).
        for _, y in points:
            self.assertTrue(bdn.CHART_PAD - 0.05 <= y <= bdn.CHART_H - bdn.CHART_PAD + 0.05)
        self.assertEqual(len(chart["days"].split("|")), 30)
        self.assertEqual(chart["before"], f"{quote['before']:.2f}")
        self.assertIn("30 phiên gần nhất", chart["title"])
        self.assertTrue(chart["area"].startswith(f"M0,{bdn.CHART_H} L") and chart["area"].endswith("Z"))
        # Số cũ (trước khi có "days") hay quá ít phiên: không vẽ.
        self.assertIsNone(bdn.mini_chart("X", {"closes": [1, 2], "value": "2"}))
        flat = bdn.mini_chart("X", {"closes": [5, 5, 5], "days": ["a", "b", "c"]})
        self.assertEqual(flat["dir"], "flat")


def threading_module():
    import threading
    return threading


class CapsTests(unittest.TestCase):
    def tearDown(self):
        with co_phieu._lock:
            co_phieu._store.pop(("caps",), None)
            co_phieu._busy.discard(("caps",))

    def test_parse_caps_skips_odd_rows(self):
        caps = co_phieu.parse_caps({"data": [
            {"code": "FPT", "value": 9.3e13}, {"code": "VNM", "value": 0}, {"code": "x!", "value": 1e12},
            {"code": "HPG", "value": "1e14"}, {"code": "VCB", "value": True}, "lạ"]})
        self.assertEqual(caps, {"FPT": 9.3e13})
        self.assertEqual(co_phieu.parse_caps(None), {})

    def test_fetch_in_chunks_and_reject_mostly_missing(self):
        codes = [f"A{i:02d}" for i in range(co_phieu.CAPS_CHUNK + 30)]
        asked = []

        def fake(path, **params):
            asked.append((path, params))
            wanted = params["where"].removeprefix("code:").split(",")
            return {"data": [{"code": code, "value": 1e12} for code in wanted]}

        with mock.patch.object(co_phieu, "_finfo", side_effect=fake):
            caps = co_phieu._fetch_caps(codes)
        self.assertEqual(len(caps), len(codes))
        self.assertEqual(len(asked), 2)
        self.assertEqual(asked[0][0], "ratios/latest")
        self.assertEqual(asked[0][1]["filter"], "itemCode:51003")
        self.assertEqual(asked[0][1]["order"], "reportDate")
        with mock.patch.object(co_phieu, "_finfo", return_value={"data": [{"code": "A00", "value": 1e12}]}):
            self.assertIsNone(co_phieu._fetch_caps(codes))

    def test_caps_never_block_the_page_and_are_kept_a_day(self):
        data = sample_market()
        self.assertEqual(co_phieu._ttl(("caps",)), 24 * 3600)
        self.assertIsNone(co_phieu.market_caps(data))  # MARKET_ENABLED=0 khi kiểm thử: không gọi gì.
        self.assertIsNone(co_phieu.market_caps(None))
        loaded = {"FPT": 1.0}
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}), \
                mock.patch.object(co_phieu, "_fetch_caps", return_value=loaded) as fetch, \
                mock.patch.object(threading_module(), "Thread") as thread:
            # Lần đầu: lấy ở nền (luồng riêng), trang nhận None ngay.
            self.assertIsNone(co_phieu.market_caps(data))
            thread.assert_called_once()
            target, args = thread.call_args.kwargs["target"], thread.call_args.kwargs["args"]
            target(*args)  # Chạy luồng nền ngay tại đây.
            fetch.assert_called_once_with(sorted(data["prices"]))
            thread.reset_mock()
            # Lần sau trong ngày: trả số đã giữ, không gọi lại.
            self.assertEqual(co_phieu.market_caps(data), loaded)
            self.assertEqual(co_phieu.market_caps(data), loaded)
            thread.assert_not_called()
            self.assertEqual(fetch.call_count, 1)

    def test_market_records_fetch_time(self):
        with mock.patch.object(co_phieu, "latest_market_day", return_value="2026-11-17"), \
                mock.patch.object(co_phieu, "fetch_market_day", return_value={"day": "2026-11-17", "prices": {}}):
            got = co_phieu._fetch_market()
        self.assertAlmostEqual(got["fetched"], time.time(), delta=5)


class MarketPageTests(SiteTestCase):
    def patched(self, caps=True, indices=True):
        data = sample_market()
        now = datetime.now(prices.TIMEZONE)
        quotes = {s: {"data": market.parse_history(dchart(s)), "fetched_at": now} for s, _ in prices.INDICES}
        snapshot = {"index": quotes["VN30"] if indices else None,
                    "indices": {s: quotes[s] for s in ("VNINDEX", "HNX", "UPCOM")} if indices else {},
                    "stocks": None, "codes": prices.DEFAULT_VN30, "gold": None, "fx": None, "crypto": None,
                    "live": False}
        stack = [mock.patch.object(dich_vu.price_board, "snapshot", return_value=snapshot),
                 mock.patch.object(co_phieu, "market_raw", return_value=(data, SECTORS)),
                 mock.patch.object(co_phieu, "market_caps", return_value=caps_for(data) if caps else None),
                 mock.patch.object(co_phieu, "listing_soft", return_value={"VIC": {"short": "Tập đoàn VINGROUP"}})]
        return stack

    def get(self, path, headers=BROWSER, **options):
        patches = self.patched(**options)
        for patch in patches:
            patch.start()
        try:
            return self.client.get(path, headers=headers)
        finally:
            for patch in patches:
                patch.stop()

    def test_index_cards_and_heat_map_on_the_page(self):
        html = self.get("/thi-truong").get_data(as_text=True)
        for name in ("VN-Index", "VN30", "HNX-Index", "UPCoM-Index"):
            self.assertIn(f'<p class="cs-ten">{name}</p>', html)
        self.assertIn('data-k="x:VNINDEX:value">1.739,00<', html)
        self.assertIn('class="cs-doi board-up" data-row="x:HNX"', html)
        self.assertIn("30 phiên gần nhất", html)
        self.assertIn('stroke-dasharray', (ROOT / "frontend/styles/pages/ban-do-nhiet.css").read_text(encoding="utf-8"))
        self.assertIn('<title>VN-Index, giá đóng cửa 30 phiên gần nhất', html)
        self.assertNotIn("board-spark", html)  # Dải ký tự ▁..█ cũ đã thay bằng biểu đồ thật.
        self.assertNotIn("heatmap-grid", html)  # Ô VN30 cũ gộp vào bản đồ nhiệt (chip VN30).
        self.assertIn('<section id="ban-do-nhiet"', html)
        self.assertIn("<h2>Bản đồ nhiệt thị trường</h2>", html)
        self.assertIn('<a href="#ban-do-nhiet">Bản đồ nhiệt</a>', html)
        self.assertIn("Dữ liệu phiên 17/11, cập nhật 15:12.", html)
        self.assertIn('<a class="bdn-o bdn-c" href="/thi-truong/VIC"><title>VIC +6,98%, giá trần', html)
        self.assertIn('class="bdn-hinh bdn-hinh-rong"', html)
        self.assertIn('class="bdn-hinh bdn-hinh-hep"', html)
        self.assertIn("Ô càng to thì vốn hoá thị trường càng lớn", html)
        self.assertIn('href="/thi-truong/B01">B01', html)  # Bản danh sách.
        self.assertIn('static/ban-do-nhiet.js', html)
        self.assertNotIn("style=", html)
        self.assertNotIn(LONG_DASH, html)
        # Chip sàn: link thật (chạy không cần JavaScript), sàn đang chọn có aria-current.
        self.assertIn('href="/thi-truong#ban-do-nhiet" data-bdn-san="hose" aria-current="true">HOSE</a>', html)
        for key in ("hnx", "upcom", "vn30"):
            self.assertIn(f'href="/thi-truong?san={key}#ban-do-nhiet" data-bdn-san="{key}">', html)

    def test_every_stock_tile_links_to_its_page(self):
        html = self.get("/thi-truong").get_data(as_text=True)
        heat = html[html.index('<section id="ban-do-nhiet"'):html.index('<section id="vn30"')]
        links = re.findall(r'<a class="bdn-o bdn-\w+" href="([^"]+)">', heat)
        self.assertTrue(links)
        self.assertTrue(all(re.fullmatch(r"/thi-truong/[A-Z0-9]{3,10}", link) for link in links))
        groups = re.findall(r'<g class="bdn-o bdn-khac', heat)
        self.assertTrue(groups)

    def test_other_floor_and_value_fallback(self):
        html = self.get("/thi-truong?san=hnx", caps=False).get_data(as_text=True)
        self.assertIn('data-bdn-san="hnx" aria-current="true"', html)
        self.assertIn('href="/thi-truong/HN1"', html)
        self.assertNotIn('href="/thi-truong/VIC"', html[html.index('<section id="ban-do-nhiet"'):html.index('<section id="vn30"')])
        self.assertIn("Ô càng to thì giá trị khớp lệnh trong phiên càng lớn", html)

    def test_json_fragment_for_switching_floor(self):
        views = "SELECT COALESCE(SUM(views), 0) FROM page_views WHERE path = '/thi-truong/ban-do-nhiet.json'"
        before = run_sql(views)[0][0]
        response = self.get("/thi-truong/ban-do-nhiet.json?san=upcom")
        self.assertEqual(response.mimetype, "application/json")
        data = response.get_json()
        self.assertEqual(data["san"], "upcom")
        self.assertNotIn("{#", data["html"])
        self.assertIn('<section id="ban-do-nhiet"', data["html"])
        self.assertIn('data-bdn-san="upcom" aria-current="true"', data["html"])
        self.assertIn('href="/thi-truong/UP1"', data["html"])
        self.assertIn("public, max-age=60", response.headers["Cache-Control"])
        self.assertEqual(run_sql(views)[0][0], before)  # Không đếm như một lượt xem trang.

    def test_page_without_market_data_hides_heat_map(self):
        html = self.client.get("/thi-truong", headers=BROWSER).get_data(as_text=True)
        self.assertNotIn('id="ban-do-nhiet"', html)
        self.assertNotIn('class="cs"', html)
        data = self.client.get("/thi-truong/ban-do-nhiet.json").get_json()
        self.assertEqual(data, {"html": "", "san": ""})

    def test_curl_text_has_indices_and_heat_map(self):
        text = ANSI.sub("", self.get("/thi-truong?san=hose", headers=CURL).get_data(as_text=True))
        self.assertIn("VN-Index", text)
        self.assertIn("UPCoM-Index", text)
        self.assertIn("Bản đồ nhiệt HOSE. Dữ liệu phiên 17/11, cập nhật 15:12.", text)
        self.assertIn("VIC +6,98% trần", text)
        self.assertNotIn("▁", text)
        self.assertNotIn("<", text)
        hnx = self.get("/thi-truong?san=hnx", headers=CURL).get_data(as_text=True)
        self.assertIn("Bản đồ nhiệt HNX.", hnx)

    def test_ban_chu_without_heat_still_works(self):
        view = prices.view({"index": None, "stocks": None, "codes": [], "gold": None, "fx": None, "crypto": None,
                            "live": False})
        text = ban_chu.market_page(ban_chu.Pen(""), {}, view)
        self.assertIn("Chưa lấy được số liệu thị trường", text)

    def test_reading_page_links_vn_index_to_market(self):
        quote = market.parse_history(dchart("VNINDEX"))
        with mock.patch.object(dich_vu, "market_client", mock.Mock(current=lambda: quote)):
            html = self.client.get("/doc-tin", headers=BROWSER).get_data(as_text=True)
        self.assertIn('<a class="market-link" href="/thi-truong">', html)
        self.assertIn("Xem chỉ số và bản đồ nhiệt", html)
        self.assertNotIn("market-spark", html)


class SourceTests(unittest.TestCase):
    def test_stylesheet_imported_before_motion(self):
        index = (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8")
        self.assertLess(index.index('@import "./pages/ban-do-nhiet.css";'), index.index('@import "./motion.css";'))

    def test_no_long_dash_and_script_is_safe(self):
        for path in ("ban_do_nhiet.py", "templates/_ban_do_nhiet.html", "static/ban-do-nhiet.js",
                     "frontend/styles/pages/ban-do-nhiet.css", "tests/test_ban_do_nhiet.py"):
            with self.subTest(path=path):
                self.assertNotIn(LONG_DASH, (ROOT / path).read_text(encoding="utf-8"))
        script = (ROOT / "static" / "ban-do-nhiet.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", script)
        self.assertNotIn(".style.", script.replace(".style.setProperty", ""))
        self.assertIn("textContent", script)


if __name__ == "__main__":
    unittest.main()
