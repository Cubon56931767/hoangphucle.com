"""So sánh 2 đến 3 mã cổ phiếu (so_sanh.py và /thi-truong/so-sanh). Không gọi VNDirect thật."""
import re
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import co_phieu
import so_sanh
from test_app import SiteTestCase, site
from test_stock import CORPORATE, statements
import dich_vu

ROOT = Path(__file__).resolve().parent.parent
INFO = {"FPT": {"name": "Công ty Cổ phần FPT", "floor": "HOSE"}, "VNM": {"name": "Công ty Cổ phần Sữa Việt Nam", "floor": "HOSE"},
        "HPG": {"name": "Công ty Cổ phần Tập đoàn Hòa Phát", "floor": "HOSE"}}


def history(days=300, start=50.0, step=0.1, first=date(2025, 9, 1)):
    return [(first + timedelta(days=i), start + i * step, 1_000_000) for i in range(days)]


class ParseTests(unittest.TestCase):
    def test_codes_from_one_or_many_fields(self):
        self.assertEqual(so_sanh.parse_codes(["fpt, vnm;hpg"]), (["FPT", "VNM", "HPG"], [], []))
        self.assertEqual(so_sanh.parse_codes(["FPT", "vnm", ""]), (["FPT", "VNM"], [], []))
        self.assertEqual(so_sanh.parse_codes(["FPT,FPT,fpt"])[0], ["FPT"])
        self.assertEqual(so_sanh.parse_codes([]), ([], [], []))

    def test_bad_and_too_many_codes(self):
        codes, errors, notes = so_sanh.parse_codes(["FPT,<script>,AB"])
        self.assertEqual(codes, ["FPT"])
        self.assertEqual(len(errors), 2)
        self.assertIn('"<script>" không phải mã cổ phiếu', errors[0])
        codes, errors, notes = so_sanh.parse_codes(["FPT VNM HPG VCB"])
        self.assertEqual(codes, ["FPT", "VNM", "HPG"])
        self.assertIn("nhiều nhất 3 mã", notes[0])
        self.assertLessEqual(len(so_sanh.parse_codes(["A" * 5000])[1][0]), 120)

    def test_fields_show_what_was_typed(self):
        self.assertEqual(so_sanh.typed_fields(["fpt", "f@t", ""]), ["FPT", "F@T", ""])
        self.assertEqual(so_sanh.typed_fields(["a,b,c,d"]), ["A", "B", "C"])
        self.assertEqual(so_sanh.typed_fields(["x" * 50]), ["X" * 10, "", ""])


class ChartTests(unittest.TestCase):
    def test_lines_start_at_100_on_common_date(self):
        late = date(2025, 9, 11)
        # Khung 5 năm lấy hết lịch sử: FPT có giá từ 01/09, VNM từ 11/09, nên cả hai cùng bắt đầu ở 11/09.
        chart = so_sanh.chart([("FPT", history()), ("VNM", history(start=100.0, step=-0.05, first=late, days=290))], "5n")
        self.assertEqual([line["code"] for line in chart["lines"]], ["FPT", "VNM"])
        self.assertEqual(chart["first"], "11/09/2025")
        for line in chart["lines"]:
            self.assertTrue(line["path"].startswith(f"M{float(so_sanh.PLOT_LEFT)},"))
            self.assertAlmostEqual(line["points"][0][1], 100)
        fpt = history()
        expected = fpt[-1][1] / fpt[10][1] - 1
        self.assertAlmostEqual(chart["changes"]["FPT"], expected)
        self.assertEqual(chart["lines"][0]["direction"], "up")
        self.assertEqual(chart["lines"][1]["direction"], "down")
        self.assertTrue(any(tick["base"] for tick in chart["ticks"]))
        labels = sorted(line["label_y_narrow"] for line in chart["lines"])
        self.assertGreaterEqual(labels[1] - labels[0], so_sanh.LABEL_GAP - 0.01)
        for line in chart["lines"]:
            self.assertLessEqual(len(line["points"]), so_sanh.CHART_POINTS + 1)

    def test_color_slot_follows_the_code(self):
        chart = so_sanh.chart([("FPT", history()), ("VNM", None), ("HPG", history(start=20.0))], "3t")
        self.assertEqual([(line["code"], line["slot"]) for line in chart["lines"]], [("FPT", 1), ("HPG", 3)])
        self.assertIsNone(so_sanh.chart([("FPT", history()), ("VNM", None)], "1n"))

    def test_labels_never_overlap_when_lines_end_together(self):
        chart = so_sanh.chart([(code, history()) for code in ("FPT", "VNM", "HPG")], "6t")
        for key, gap in (("label_y", so_sanh.LABEL_GAP_WIDE), ("label_y_narrow", so_sanh.LABEL_GAP)):
            with self.subTest(key=key):
                labels = sorted(line[key] for line in chart["lines"])
                self.assertTrue(all(b - a >= gap - 0.01 for a, b in zip(labels, labels[1:])))
                self.assertLessEqual(labels[-1], so_sanh.PLOT_TOP + so_sanh.PLOT_H + 0.01)
                self.assertGreaterEqual(labels[0], so_sanh.PLOT_TOP - 0.01)


class MetricTests(unittest.TestCase):
    def test_yearly_growth_and_margin(self):
        result = so_sanh.yearly(CORPORATE)
        self.assertEqual(result["year"], 2025)
        self.assertAlmostEqual(result["revenue_growth"], 1500 / 1200 - 1)
        self.assertAlmostEqual(result["profit_growth"], 230 / 170 - 1)
        self.assertAlmostEqual(result["net_margin"], 240 / 1500)
        self.assertEqual(so_sanh.yearly(None), {})

    def test_growth_from_a_loss_is_not_shown(self):
        report = statements(2, 1, {(2, 21001): [100e9, 120e9], (2, 23000): [-5e9, 10e9], (2, 23003): [-5e9, 10e9]},
                            ["2024-12-31", "2025-12-31"])
        result = so_sanh.yearly(report)
        self.assertIsNone(result["profit_growth"])
        self.assertAlmostEqual(result["revenue_growth"], 0.2)

    def test_best_rules(self):
        self.assertEqual(so_sanh._best([9.7, 15.0, -3.0], "low"), 0)  # P/E âm không tính là rẻ nhất.
        self.assertEqual(so_sanh._best([0.1, 0.3, None], "high"), 1)
        self.assertIsNone(so_sanh._best([0.2, 0.2], "high"))
        self.assertIsNone(so_sanh._best([0.2, None, None], "high"))

    def test_view_builds_rows_and_marks_best(self):
        data = {
            "FPT": {"history": history(), "ratios": {"pe": 20.0, "pb": 5.0, "roe": 0.28, "eps": 5000.0, "market_cap": 1.5e14,
                                                      "beta": 1.1}, "nam": CORPORATE},
            "VNM": {"history": history(start=60.0, step=0.02), "ratios": {"pe": 15.0, "pb": -1.0, "roe": 0.25,
                                                                           "dividend_yield": 0.06}, "nam": None},
        }
        with mock.patch.object(so_sanh, "load_all", return_value=data):
            result = so_sanh.view([("FPT", INFO["FPT"]), ("VNM", INFO["VNM"])], "1n", live={"FPT": {"price": 99.5}})
        rows = {row["label"]: row["cells"] for row in result["rows"]}
        self.assertEqual(rows["Giá (nghìn đồng)"][0]["text"], "99,50")
        self.assertEqual([cell["best"] for cell in rows["P/E"]], [False, True])
        self.assertEqual([cell["best"] for cell in rows["P/B"]], [False, False])  # Chỉ một số dương: không so.
        self.assertEqual([cell["best"] for cell in rows["ROE"]], [True, False])
        self.assertEqual([cell["best"] for cell in rows["Vốn hoá (tỷ đồng)"]], [False, False])
        self.assertEqual(rows["Tăng trưởng doanh thu"][0]["text"], "+25,0%")
        self.assertEqual(rows["Tăng trưởng doanh thu"][1]["text"], "")
        self.assertNotIn("ROA", rows)  # Không mã nào có số thì bỏ cả hàng.
        self.assertEqual(result["years"], ["2025", ""])
        self.assertIsNotNone(result["chart"])
        self.assertEqual(result["missing"], [])


class ComparePageTests(SiteTestCase):
    def fake_load(self, codes):
        return {code: {"history": history(start=10.0 * (index + 1)), "ratios": {"pe": 10.0 + index, "roe": 0.2 - index / 100},
                       "nam": CORPORATE} for index, code in enumerate(codes)}

    def company(self, code, fallback_codes=()):
        return INFO.get(code)

    def test_empty_page_shows_form_and_examples(self):
        response = self.client.get("/thi-truong/so-sanh")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('<form class="ss-form" method="get" action="/thi-truong/so-sanh">', html)
        self.assertEqual(html.count('name="ma"'), 3)
        self.assertIn('rel="nofollow" href="/thi-truong/so-sanh?ma=VCB,BID,CTG"', html)
        self.assertNotIn("X-Robots-Tag", response.headers)

    def test_route_is_not_taken_as_a_stock_code(self):
        with mock.patch.object(co_phieu, "view", side_effect=AssertionError("không được vào trang từng mã")):
            self.assertEqual(self.client.get("/thi-truong/so-sanh").status_code, 200)
            self.assertEqual(self.client.get("/thi-truong/so-sanh/").status_code, 404)
        rule = next(rule for rule in site.app.url_map.iter_rules() if rule.rule == "/thi-truong/so-sanh")
        self.assertEqual(rule.endpoint, "stock_compare")

    def test_form_input_is_cleaned_up(self):
        response = self.client.get("/thi-truong/so-sanh?ma=fpt&ma=vnm&ma=&khung=zz")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/thi-truong/so-sanh?ma=FPT,VNM&khung=1n"))

    def test_compare_two_codes(self):
        with mock.patch.object(co_phieu, "company", side_effect=self.company), \
                mock.patch.object(so_sanh, "load_all", side_effect=self.fake_load):
            response = self.client.get("/thi-truong/so-sanh?ma=FPT,VNM&khung=6t")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("noindex", response.headers.get("X-Robots-Tag", ""))
        for text in ['class="ss-line ss-s1"', 'class="ss-line ss-s2"', '<text class="ss-label ss-label-wide"', "Công ty Cổ phần FPT",
                     'href="/thi-truong/FPT"', 'aria-current="page">6 tháng', 'class="ss-best"', "không phải lời khuyên",
                     "Tăng trưởng doanh thu", "+25,0%"]:
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertNotIn("\u2014", html)
        self.assertEqual(html.count('value="FPT"') + html.count('value="VNM"'), 2)

    def test_unknown_and_bad_codes_get_a_friendly_message(self):
        with mock.patch.object(co_phieu, "company", side_effect=self.company), \
                mock.patch.object(so_sanh, "load_all", side_effect=AssertionError("không được lấy số")):
            unknown = self.client.get("/thi-truong/so-sanh?ma=FPT,ZZZ&khung=1n")
            bad = self.client.get("/thi-truong/so-sanh?ma=%3Cscript%3E,FPT")
            one = self.client.get("/thi-truong/so-sanh?ma=FPT&khung=1n")
        with mock.patch.object(co_phieu, "company", side_effect=self.company), \
                mock.patch.object(so_sanh, "load_all", side_effect=self.fake_load):
            many = self.client.get("/thi-truong/so-sanh?ma=FPT,VNM,HPG,VCB")
        self.assertEqual(unknown.status_code, 200)
        self.assertIn("Không tìm thấy mã ZZZ", unknown.get_data(as_text=True))
        self.assertEqual(bad.status_code, 200)
        self.assertNotIn("<script>", bad.get_data(as_text=True))
        self.assertNotIn("<SCRIPT>", bad.get_data(as_text=True))
        self.assertIn('value="&lt;SCRIPT&gt;"', bad.get_data(as_text=True))
        self.assertIn("không phải mã cổ phiếu", bad.get_data(as_text=True))
        self.assertIn("Nhập thêm 1 hoặc 2 mã nữa để so sánh với FPT.", one.get_data(as_text=True))
        self.assertEqual(many.status_code, 200)
        self.assertIn("nhiều nhất 3 mã", many.get_data(as_text=True))

    def test_missing_prices_do_not_break_the_page(self):
        def no_prices(codes):
            return {code: {"history": None, "ratios": None, "nam": None} for code in codes}

        with mock.patch.object(co_phieu, "company", side_effect=self.company), \
                mock.patch.object(so_sanh, "load_all", side_effect=no_prices):
            html = self.client.get("/thi-truong/so-sanh?ma=FPT,VNM&khung=1n").get_data(as_text=True)
        self.assertIn("Chưa lấy được giá của FPT, VNM", html)
        self.assertIn("Chưa lấy được chỉ số", html)

    def test_links_from_market_and_stock_pages(self):
        board = {"index": None, "stocks": None, "codes": [], "gold": None, "fx": None, "crypto": None, "live": False}
        with mock.patch.object(dich_vu.price_board, "snapshot", return_value=board):
            self.assertIn('href="/thi-truong/so-sanh"', self.client.get("/thi-truong").get_data(as_text=True))
        with mock.patch.object(co_phieu, "company", side_effect=self.company), \
                mock.patch.object(co_phieu, "load", return_value={"history": history(), "ratios": None, "nam": None,
                                                                  "quy": None, "labels": {}}):
            html = self.client.get("/thi-truong/FPT").get_data(as_text=True)
        self.assertIn('href="/thi-truong/so-sanh?ma=FPT"', html)
        self.assertRegex(html, r"So sánh FPT với mã khác")

    def test_new_files_have_no_long_dash(self):
        for path in ["so_sanh.py", "templates/stock_compare.html"]:
            with self.subTest(path=path):
                self.assertNotIn("\u2014", (ROOT / path).read_text(encoding="utf-8"))
        self.assertIsNone(re.search(r"\sstyle=", (ROOT / "templates" / "stock_compare.html").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
