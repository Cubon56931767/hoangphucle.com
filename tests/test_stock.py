"""Trang từng mã cổ phiếu (co_phieu.py và /thi-truong/<mã>). Không gọi VNDirect thật."""
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import co_phieu
from test_app import SiteTestCase, site
import dich_vu


def statements(model_income, model_balance, items, dates):
    """Giả câu trả lời financial_statements: items là {(mẫu, mã dòng): [số theo từng ngày]}."""
    rows = []
    for (model, item), numbers in items.items():
        for when, number in zip(dates, numbers):
            rows.append({"modelType": float(model), "itemCode": float(item), "numericValue": number, "fiscalDate": when})
    return co_phieu.parse_statements({"data": rows}, 5)


YEARS = ["2023-12-31", "2024-12-31", "2025-12-31"]
CORPORATE = statements(2, 1, {
    (2, 21001): [1000e9, 1200e9, 1500e9], (2, 23100): [400e9, 450e9, 600e9], (2, 23003): [150e9, 180e9, 240e9],
    (2, 23000): [140e9, 170e9, 230e9], (2, 23001): [1400, 1700, 2300],
    (1, 12700): [3000e9, 3500e9, 4000e9], (1, 13000): [1500e9, 1600e9, 1800e9], (1, 14000): [1500e9, 1900e9, 2200e9],
}, YEARS)
LABELS = {2: [(21001, 1, "Doanh thu thuần"), (23100, 1, "Lợi nhuận gộp"), (23003, 1, "Lợi nhuận sau thuế"),
              (23000, 1, "Lợi nhuận sau thuế của Công ty mẹ"), (23001, 1, "Lãi cơ bản trên cổ phiếu"), (99, 3, "Dòng con")],
          1: [(12700, 0, "TỔNG CỘNG TÀI SẢN"), (13000, 1, "Nợ phải trả"), (14000, 1, "Vốn chủ sở hữu")]}


def history(days=300, start=50.0):
    first = date(2025, 9, 1)
    return [(first + timedelta(days=i), start + i * 0.1, 1_000_000 + i) for i in range(days)]


class ParseTests(unittest.TestCase):
    def test_history_rows_and_bad_data(self):
        data = {"s": "ok", "t": [1762300800, 1762387200], "c": [52.9, 51.3], "v": [100, 200]}
        rows = co_phieu.parse_history(data, now=1762400000)
        self.assertEqual(rows[-1], (date(2025, 11, 6), 51.3, 200))
        for bad in [{"s": "no_data"}, {**data, "c": [52.9, -1]}, {**data, "c": [52.9]}, {**data, "c": [52.9, "x"]}, []]:
            with self.subTest(bad=bad):
                self.assertIsNone(co_phieu.parse_history(bad, now=1762400000))

    def test_ratios_keep_known_codes_only(self):
        data = {"data": [{"itemCode": "53007", "value": 5455.5}, {"itemCode": "51006", "value": 9.7},
                         {"itemCode": "99999", "value": 1}, {"itemCode": "52002", "value": "x"}]}
        self.assertEqual(co_phieu.parse_ratios(data), {"eps": 5455.5, "pe": 9.7})
        self.assertIsNone(co_phieu.parse_ratios({"data": []}))

    def test_period_ends(self):
        self.assertEqual(co_phieu.period_ends("quy", date(2026, 11, 6))[:2], [date(2026, 9, 30), date(2026, 6, 30)])
        self.assertEqual(co_phieu.period_ends("quy", date(2026, 2, 10))[0], date(2025, 12, 31))
        self.assertEqual(len(co_phieu.period_ends("quy", date(2026, 2, 10))), co_phieu.QUARTERS_SHOWN + 1)
        self.assertEqual(co_phieu.period_ends("nam", date(2026, 11, 6))[0], date(2025, 12, 31))
        self.assertEqual(co_phieu._period_name(date(2024, 12, 31), "quy"), "Q4/2024")
        self.assertEqual(co_phieu._period_name(date(2024, 12, 31), "quy", short=True), "Q4/24")

    def test_statements_pick_models_and_dates(self):
        self.assertEqual((CORPORATE["income"], CORPORATE["balance"]), (2, 1))
        self.assertEqual(CORPORATE["dates"], [date(2023, 12, 31), date(2024, 12, 31), date(2025, 12, 31)])


class StatementsViewTests(unittest.TestCase):
    def test_corporate_key_rows_and_ratios(self):
        view = co_phieu.statements_view(CORPORATE, LABELS, "nam")
        self.assertEqual(view["periods"], ["2023", "2024", "2025"])
        rows = {row["label"]: row["cells"] for row in view["rows"] + view["ratios"]}
        self.assertEqual(rows["Doanh thu thuần"], ["1.000", "1.200", "1.500"])
        self.assertEqual(rows["Lãi cơ bản trên cổ phiếu (đồng)"], ["1.400", "1.700", "2.300"])
        self.assertEqual(rows["Biên lợi nhuận gộp"], ["40,0%", "37,5%", "40,0%"])
        self.assertEqual(rows["Nợ phải trả / vốn chủ sở hữu"], ["1,00", "0,84", "0,82"])
        self.assertIn("ROE (lợi nhuận công ty mẹ / vốn chủ sở hữu cuối năm)", rows)
        self.assertEqual([chart["key"] for chart in view["charts"]], ["revenue", "parent"])
        self.assertEqual([bar["step"] for bar in view["charts"][0]["bars"]], [11, 13, 16])
        full = {part["title"]: [line["label"] for line in part["lines"]] for part in view["full"]}
        self.assertNotIn("Dòng con", full["Kết quả kinh doanh"])

    def test_bank_uses_operating_income_and_drops_empty_rows(self):
        bank = statements(102, 101, {
            (102, 421701): [50e9, 60e9, 70e9], (102, 23003): [20e9, 25e9, 30e9], (102, 23001): [0, 0, 0],
            (101, 12700): [900e9, 1000e9, 1100e9], (101, 412000): [600e9, 650e9, 700e9],
        }, YEARS)
        labels = {102: [(421701, 1, "Tổng thu nhập hoạt động")], 101: [(412000, 1, "Cho vay khách hàng")]}
        view = co_phieu.statements_view(bank, labels, "nam")
        labels_shown = [row["label"] for row in view["rows"]]
        self.assertIn("Tổng thu nhập hoạt động", labels_shown)
        self.assertIn("Cho vay khách hàng", labels_shown)
        self.assertFalse(any(label.startswith("eps") or "cổ phiếu" in label for label in labels_shown))
        self.assertEqual(view["charts"][0]["title"], "Tổng thu nhập hoạt động")

    def test_insurer_has_no_gross_margin(self):
        insurer = statements(412, 411, {(412, 21001): [100e9, 110e9, 120e9], (412, 23100): [-5e9, 2e9, 3e9]}, YEARS)
        view = co_phieu.statements_view(insurer, {}, "nam")
        self.assertNotIn("Biên lợi nhuận gộp", [row["label"] for row in view["ratios"]])

    def test_chart_draws_line_and_volume(self):
        chart = co_phieu.chart(history(), "3t")
        self.assertTrue(chart["line"].startswith("M0.0,"))
        self.assertEqual(chart["direction"], "up")
        self.assertEqual(len(chart["volumes"]), co_phieu.SPANS["3t"][1])
        long = co_phieu.chart(history(1300), "5n")
        self.assertLessEqual(len(long["volumes"]), co_phieu.CHART_POINTS)


class LimitTests(unittest.TestCase):
    def test_fetch_budget_runs_out(self):
        with mock.patch.object(co_phieu, "_spent", []), mock.patch.object(co_phieu, "FETCH_BUDGET", 2):
            self.assertEqual([co_phieu._take_budget() for _ in range(3)], [True, True, False])

    def test_market_switch_off_means_no_network(self):
        loader = mock.Mock(side_effect=AssertionError("không được gọi mạng"))
        self.assertIsNone(co_phieu._cached(("ratios", "FPT"), loader))
        loader.assert_not_called()


class StockPageTests(SiteTestCase):
    def fake_load(self, code):
        return {"history": history(), "ratios": {"eps": 5455.5, "pe": 9.7, "roe": 0.243, "market_cap": 9.97e13},
                "nam": CORPORATE, "quy": None, "labels": LABELS}

    def test_page_shows_chart_ratios_and_statements(self):
        with mock.patch.object(co_phieu, "company", return_value={"name": "Công ty Cổ phần FPT", "floor": "HOSE"}), \
                mock.patch.object(co_phieu, "load", side_effect=self.fake_load):
            response = self.client.get("/thi-truong/FPT")
            quarterly = self.client.get("/thi-truong/FPT?ky=quy&khung=5n").get_data(as_text=True)
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        for text in ["Công ty Cổ phần FPT", 'class="stock-line"', "EPS 4 quý gần nhất", "5.456 đồng", "9,70", "24,3%",
                     "Doanh thu thuần", "Biên lợi nhuận gộp", "Kết quả kinh doanh đầy đủ", "không phải lời khuyên đầu tư"]:
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertIn("Chưa lấy được báo cáo tài chính", quarterly)

    def test_lowercase_redirects_and_unknown_code_is_404(self):
        response = self.client.get("/thi-truong/fpt?ky=quy")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response.headers["Location"].endswith("/thi-truong/FPT?ky=quy"))
        with mock.patch.object(co_phieu, "company", return_value=None):
            self.assertEqual(self.client.get("/thi-truong/ZZZ").status_code, 404)
        self.assertEqual(self.client.get("/thi-truong/khong-phai-ma").status_code, 301)

    def test_without_listing_only_board_codes_are_accepted(self):
        with mock.patch.object(co_phieu, "_cached", return_value=None):
            self.assertIsNotNone(co_phieu.company("FPT", fallback_codes={"FPT"}))
            self.assertIsNone(co_phieu.company("ABC", fallback_codes={"FPT"}))
            self.assertIsNone(co_phieu.company("<script>", fallback_codes={"<script>"}))

    def test_board_links_to_stock_pages(self):
        board = {"index": None, "stocks": {"data": [{"code": "FPT", "price": 52.9, "ref": 53.9, "ceiling": 57.6, "floor": 50.2,
                                                     "change": -1.0, "percent": -1.86, "volume": 100, "matched": True,
                                                     "state": "down"}], "fetched_at": datetime.now(site.TIMEZONE)},
                 "codes": ["FPT"], "gold": None, "fx": None, "crypto": None, "live": False}
        with mock.patch.object(dich_vu.price_board, "snapshot", return_value=board):
            html = self.client.get("/thi-truong").get_data(as_text=True)
        self.assertIn('href="/thi-truong/FPT"', html)


if __name__ == "__main__":
    unittest.main()
