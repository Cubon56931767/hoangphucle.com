"""Kiểm thử Phòng mô hình (/mo-hinh): công thức theo ví dụ sách, đọc số khách gõ, số đã lưu, và trang."""
import json
import re
import sqlite3
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import mo_hinh
import vi_mo
from test_app import SiteTestCase, run_sql
import dich_vu

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 16)
AUTO = {
    "sbv": {"central": 25600.0, "day": "2026-11-10", "buy": 24370.0, "sell": 26830.0},
    "fx": {"close": 25856.0, "day": "2026-11-10", "percent": 0.5},
    "fed": {"effr": {"rate": 3.88, "day": "2026-11-09", "target_low": 3.75, "target_high": 4.0},
            "sofr": {"rate": 3.9, "day": "2026-11-09"}},
    "ust": {"day": "2026-11-09", "rates": {"3 Mo": 4.24, "2 Yr": 4.56, "10 Yr": 4.88, "30 Yr": 5.26},
            "bills": {"1 Mo": 4.04, "3 Mo": 4.24, "6 Mo": 4.3, "1 Yr": 4.35},
            "changes": {}},
}
MANUAL = {
    "lnh_1m": ("5,10%", "2026-11-12", "Thời báo Ngân hàng", "https://example.com/lnh"),
    "huy_dong_12t": ("4,8%", "2026-11-10", "Các ngân hàng lớn", ""),
    "cpi": ("3,26% (tháng 10)", "2026-11-06", "Cục Thống kê", ""),
    "omo_ls": ("4,00%", "2026-10-01", "NHNN", ""),
}
VCB = {"data": {"rates": [{"code": "EUR", "sell": 30000.0}, {"code": "USD", "sell": 26380.0, "buy": 26080.0}]},
       "fetched_at": datetime(2026, 11, 16, 14, 5)}


def facts():
    return mo_hinh.du_kien(AUTO, MANUAL, VCB)


class Formulas(unittest.TestCase):
    def test_cip_textbook_numbers(self):
        # S = 25.000, lãi đồng 5%/năm (ACT/365), lãi USD 4%/năm (ACT/360), 90 ngày:
        # F = 25.000 × (1 + 0,05 × 90/365) / (1 + 0,04 × 90/360) = 25.000 × 1,0123288 / 1,01 = 25.057,64.
        result = mo_hinh.cip(25000, 5, 4, 90)
        self.assertAlmostEqual(result["usd_growth"], 1.01, places=12)
        self.assertAlmostEqual(result["vnd_growth"], 1 + 0.05 * 90 / 365, places=12)
        self.assertAlmostEqual(result["forward"], 25057.6428, places=3)
        self.assertAlmostEqual(result["points"], 57.6428, places=3)
        self.assertAlmostEqual(result["premium"], 57.642750576 / 25000 * 365 / 90 * 100, places=9)
        # Lãi bằng nhau nhưng khác cách tính ngày: USD chia 360 nên lãi USD nhiều hơn, F thấp hơn S.
        self.assertLess(mo_hinh.cip(25000, 4, 4, 90)["forward"], 25000)

    def test_cip_market_gap_and_implied_rate(self):
        fair = mo_hinh.cip(25000, 5, 4, 90)["forward"]
        gap = mo_hinh.so_voi_thi_truong(25000, fair, fair + 50, 4, 90)
        self.assertAlmostEqual(gap["gap"], 50, places=9)
        self.assertAlmostEqual(gap["gap_annual"], 50 / 25000 * 365 / 90 * 100, places=9)
        self.assertAlmostEqual(gap["profit_per_usd"], 50 * 1.01, places=9)
        # Đúng bằng giá hợp lý thì lãi đồng ngầm định trở lại đúng 5%.
        self.assertAlmostEqual(mo_hinh.so_voi_thi_truong(25000, fair, fair, 4, 90)["implied_vnd"], 5, places=9)

    def test_fisher(self):
        result = mo_hinh.fisher(10, 5)
        self.assertAlmostEqual(result["exact"], 4.761904762, places=8)  # 1,10 / 1,05 - 1
        self.assertAlmostEqual(result["approx"], 5)
        self.assertAlmostEqual(mo_hinh.fisher(3, 4)["exact"], (1.03 / 1.04 - 1) * 100, places=12)

    def test_bond_at_par_five_years(self):
        # Sách: coupon 10%/năm, 5 năm, lợi suất 10%: giá 100, duration Macaulay 4,1699 năm, sửa đổi 3,7908.
        result = mo_hinh.trai_phieu(100, 10, 1, 5, 10)
        self.assertAlmostEqual(result["dirty"], 100, places=9)
        self.assertAlmostEqual(result["macaulay"], 4.1699, places=4)
        self.assertAlmostEqual(result["modified"], 3.7908, places=4)
        self.assertAlmostEqual(result["convexity"], 19.3683, places=4)
        self.assertEqual((result["accrued"], result["payments"]), (0, 5))

    def test_bond_semiannual_discount(self):
        # Sách: coupon 8%/năm trả nửa năm một lần, 10 năm, lợi suất 10%: giá 87,5378 trên mệnh giá 100.
        result = mo_hinh.trai_phieu(100, 8, 2, 10, 10)
        self.assertAlmostEqual(result["dirty"], 87.5378, places=4)
        self.assertAlmostEqual(result["macaulay"], 6.8404, places=4)
        self.assertAlmostEqual(result["modified"], 6.8404 / 1.05, places=4)
        # Lợi suất lên 1 điểm %: tính lại giảm ít hơn ước theo duration; cộng độ lồi thì sát hơn.
        up, down = result["shocks"]
        self.assertAlmostEqual(up["price"], mo_hinh.gia_trai_phieu(100, 8, 2, 10, 11), places=9)
        self.assertLess(up["duration"], up["exact"])
        self.assertLess(abs(up["convexity"] - up["exact"]), abs(up["duration"] - up["exact"]))
        self.assertGreater(down["exact"], -up["exact"])  # Giá lên nhiều hơn giá xuống.

    def test_zero_coupon_duration_is_maturity(self):
        result = mo_hinh.trai_phieu(100, 0, 1, 10, 5)
        self.assertAlmostEqual(result["dirty"], 100 / 1.05 ** 10, places=9)
        self.assertAlmostEqual(result["macaulay"], 10, places=9)
        self.assertAlmostEqual(result["convexity"], 110 / 1.05 ** 2, places=9)

    def test_bond_between_coupons_has_accrued_interest(self):
        # Còn 4,5 năm, coupon 5% mỗi năm: kỳ đang chạy đã qua một nửa, lãi dồn 2,5.
        result = mo_hinh.trai_phieu(100, 5, 1, 4.5, 5)
        self.assertAlmostEqual(result["accrued"], 2.5, places=9)
        self.assertAlmostEqual(result["dirty"], 100 * 1.05 ** 0.5, places=9)
        self.assertAlmostEqual(result["clean"], result["dirty"] - 2.5, places=9)
        self.assertEqual(result["payments"], 5)

    def test_uip(self):
        result = mo_hinh.uip(25000, 5, 4, 2)
        self.assertAlmostEqual(result["exact"], (1.05 / 1.04 - 1) * 100, places=12)
        self.assertAlmostEqual(result["end"], 25000 * (1.05 / 1.04) ** 2, places=6)
        self.assertEqual([year for year, _ in result["path"]], [1, 2])

    def test_maturity_dates(self):
        self.assertEqual(mo_hinh.ngay_dao_han(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(mo_hinh.ngay_dao_han(date(2026, 11, 16), 3), date(2027, 2, 16))
        self.assertEqual(mo_hinh.ngay_dao_han(date(2028, 2, 29), 12), date(2029, 2, 28))


class Reading(unittest.TestCase):
    def test_numbers_typed_in_many_ways(self):
        cases = {"4.5": 4.5, "4,5": 4.5, "4,5%": 4.5, " 25600 ": 25600, "1.234.567": 1234567, "1.234,5": 1234.5,
                 "1,234.5": 1234.5, "−3,2": -3.2, "-0.25": -0.25}
        for text, value in cases.items():
            self.assertEqual(mo_hinh.doc_so(text), value, text)
        self.assertEqual(mo_hinh.doc_so("25.600", thousands=True), 25600)
        self.assertEqual(mo_hinh.doc_so("25.600"), 25.6)
        for text in ("", "abc", "1e5", "nan", "inf", "1,2,3", "4..5", "9" * 40, "１２" * 100, None, 12):
            self.assertIsNone(mo_hinh.doc_so(text), text)
        self.assertEqual(mo_hinh.so_trong_chu("3,26% (tháng 10)"), 3.26)
        self.assertIsNone(mo_hinh.so_trong_chu("chưa có"))

    def test_bad_input_falls_back_with_a_message(self):
        view = mo_hinh.trang({"s": "abc", "i_vnd": "500", "mg": "-1", "uip_nam": "2.5", "ls": "1" * 200,
                              "ky_han": "7", "tan_suat": "<b>", "f": "zzz", "s_nguon": "khong-co"}, facts(), TODAY)
        errors = {name: field["error"] for name, field in view["fields"].items() if field["error"]}
        self.assertEqual(set(errors), {"s", "i_vnd", "mg", "uip_nam", "ls", "f"})
        self.assertIn("-10 đến 100", errors["i_vnd"])
        self.assertEqual(view["fields"]["s"]["value"], "25600")  # Về số theo nguồn.
        self.assertEqual((view["values"]["ky_han"], view["values"]["tan_suat"], view["values"]["s_nguon"]), ("3", "2", "nhnn"))
        self.assertIsNone(view["cip"]["compare"])

    def test_extreme_but_allowed_inputs_do_not_crash(self):
        for args in ({"mg": "1000000000000", "cp": "50", "tan_suat": "12", "nam": "100", "ls": "50"},
                     {"mg": "0.01", "cp": "0", "nam": "0.01", "ls": "-5"},
                     {"s": "0.0001", "i_vnd": "-10", "i_usd": "100", "ky_han": "12", "f": "-5", "f_kieu": "diem"},
                     {"dn": "-10", "cpi": "-20", "uip_nam": "10"}):
            view = mo_hinh.trang(args, {}, TODAY)
            self.assertTrue(view["trai_phieu"]["dirty"])
        view = mo_hinh.trang({"s": "0.0001", "f": "-5", "f_kieu": "diem"}, {}, TODAY)
        self.assertIn("lớn hơn 0", view["fields"]["f"]["error"])


class Prefill(unittest.TestCase):
    def test_saved_numbers_become_facts(self):
        found = facts()
        self.assertEqual(found["s_nhnn"]["value"], 25600)
        self.assertEqual((found["s_vcb"]["value"], found["s_vcb"]["when"]), (26380, "14:05 16/11/2026"))
        self.assertEqual(found["cpi"]["value"], 3.26)
        self.assertEqual(found["tbill_6"]["value"], 4.3)
        # Bảng lưu trước khi có "bills" vẫn có tín phiếu 3 tháng.
        old = dict(AUTO, ust={"day": "2026-11-09", "rates": {"3 Mo": 4.24, "10 Yr": 4.88}})
        self.assertEqual(set(key for key in mo_hinh.du_kien(old, {}) if key.startswith("tbill")), {"tbill_3"})
        # Số lạ thì bỏ, không làm hỏng trang.
        broken = mo_hinh.du_kien({"sbv": {"central": "abc", "day": "x"}, "fed": [], "ust": "lạ"},
                                 {"cpi": ("không rõ", "2026-11-01", "x", ""), "la": ("1", "2", "3", "4")}, {"data": None})
        self.assertEqual(broken, {})

    def test_defaults_follow_the_sources(self):
        view = mo_hinh.trang({}, facts(), TODAY)
        fields = view["fields"]
        self.assertEqual(fields["s"]["value"], "25600")
        self.assertEqual(fields["s"]["note"]["text"], "Tỷ giá trung tâm, NHNN")
        self.assertEqual(fields["s"]["note"]["when"], "10/11/2026")
        self.assertEqual(fields["i_vnd"]["value"], "5.1")  # 3 tháng: tạm dùng liên ngân hàng 1 tháng, có ghi rõ.
        self.assertIn("tạm dùng", fields["i_vnd"]["note"]["text"])
        self.assertEqual(fields["i_usd"]["value"], "4.1819")  # 4,24% × 360/365
        self.assertIn("360/365", fields["i_usd"]["note"]["text"])
        self.assertEqual(fields["dn"]["value"], "4.8")
        self.assertEqual(fields["ls"]["value"], "4.88")
        self.assertEqual(view["cip"]["days"], 92)
        # OMO nhập ngày 01/10, quá 7 ngày: ghi "số cũ".
        stale = mo_hinh.trang({"dn_nguon": "omo"}, facts(), TODAY)["fields"]["dn"]
        self.assertEqual((stale["value"], stale["note"]["stale"]), ("4", True))

    def test_changing_tenor_or_source_moves_untouched_numbers(self):
        first = mo_hinh.trang({}, facts(), TODAY)
        args = dict(first["values"], ky_han="12", usd_nguon="sofr", s_nguon="vcb")
        second = mo_hinh.trang(args, facts(), TODAY)
        self.assertEqual(second["fields"]["s"]["value"], "26380")
        self.assertEqual(second["fields"]["i_vnd"]["value"], "4.8")  # 12 tháng: lãi huy động 12 tháng.
        self.assertEqual(second["fields"]["i_usd"]["value"], "3.9")
        self.assertFalse(second["fields"]["s"]["own"])
        # Số khách tự gõ thì giữ nguyên, kể cả khi đổi nguồn.
        third = mo_hinh.trang(dict(second["values"], s="26000", s_nguon="nhnn"), facts(), TODAY)
        self.assertEqual(third["fields"]["s"]["value"], "26000")
        self.assertTrue(third["fields"]["s"]["own"])
        self.assertIsNone(third["fields"]["s"]["note"])

    def test_no_saved_numbers_uses_labelled_fallbacks(self):
        view = mo_hinh.trang({}, {}, TODAY)
        for name in ("s", "i_vnd", "i_usd", "dn", "cpi", "ls"):
            self.assertTrue(view["fields"][name]["note"]["fallback"], name)
            self.assertIn("Số để thử", view["fields"][name]["note"]["text"])
        self.assertEqual(view["options"]["s_nguon"], [])

    def test_market_forward_comparison(self):
        base = mo_hinh.trang({}, facts(), TODAY)
        fair = mo_hinh.cip(25600, 5.1, 4.1819, 92)["forward"]
        view = mo_hinh.trang({"f": str(round(fair + 100))}, facts(), TODAY)
        compare = view["cip"]["compare"]
        self.assertEqual(compare["state"], "cao")
        self.assertIn("vay đồng, mua USD giao ngay", compare["lines"][-1])
        points = mo_hinh.trang({"f": "-50", "f_kieu": "diem"}, facts(), TODAY)["cip"]["compare"]
        self.assertEqual(points["state"], "thap")
        self.assertIn("vay USD", points["lines"][-1])
        near = mo_hinh.trang({"f": f"{fair:.2f}"}, facts(), TODAY)["cip"]["compare"]
        self.assertEqual(near["state"], "khop")
        self.assertIsNone(base["cip"]["compare"])

    def test_steps_are_vietnamese_sentences_without_long_dash(self):
        view = mo_hinh.trang({"nam": "4.5", "cp": "5", "tan_suat": "1"}, facts(), TODAY)
        steps = [step for key in ("cip", "fisher", "trai_phieu", "uip") for step in view[key]["steps"]]
        self.assertGreaterEqual(len(steps), 15)
        for step in steps:
            self.assertNotIn("\u2014", step)
            self.assertTrue(step.endswith("."), step)
        self.assertIn("ACT/360", view["cip"]["steps"][1])
        self.assertIn("ACT/365", view["cip"]["steps"][2])
        self.assertTrue(view["trai_phieu"]["has_accrued"])
        self.assertIn("lãi dồn", " ".join(view["trai_phieu"]["steps"]))


class History(unittest.TestCase):
    def test_real_rate_history_needs_enough_points(self):
        rows = [("cpi", "2026-08-06", "3,1%"), ("cpi", "2026-10-06", "3,3%"), ("omo_ls", "2026-09-01", "4,0%"),
                ("omo_ls", "2026-10-01", "4,0%"), ("omo_ls", "2026-11-01", "4,25%"), ("omo_ls", "2026-07-01", "4%"),
                ("lnh_on", "x", "4"), ("omo_ls", "2026-11-02", "chưa có")]
        key, points = mo_hinh.lich_su_lai_thuc(rows)
        self.assertEqual(key, "omo_ls")
        self.assertEqual([day.isoformat() for day, *_ in points], ["2026-09-01", "2026-10-01", "2026-11-01"])
        self.assertEqual(points[-1][2], 3.3)
        self.assertAlmostEqual(points[-1][3], (1.0425 / 1.033 - 1) * 100, places=9)
        self.assertEqual(mo_hinh.lich_su_lai_thuc(rows[:4]), (None, []))
        view = mo_hinh.trang({}, facts(), TODAY, rows)
        self.assertIn("pt-bieu-do", view["fisher"]["chart"])
        self.assertIsNone(mo_hinh.trang({}, facts(), TODAY, rows[:4])["fisher"]["chart"])

    def test_manual_numbers_are_logged_for_history(self):
        db = sqlite3.connect(":memory:")
        db.executescript(vi_mo.SCHEMA)
        for value, day in (("4,00%", "2026-10-01"), ("4,10%", "2026-10-01"), ("4,25%", "2026-11-01")):
            row, error = vi_mo.check_manual("omo_ls", value, day, "NHNN", "", TODAY)
            vi_mo.save_manual(db, row, "x")
        self.assertEqual(db.execute("SELECT as_of, value FROM macro_manual_log ORDER BY as_of").fetchall(),
                         [("2026-10-01", "4,10%"), ("2026-11-01", "4,25%")])
        self.assertEqual(db.execute("SELECT value FROM macro_manual").fetchall(), [("4,25%",)])
        found, history = mo_hinh.nguon(db)
        self.assertEqual(found["omo_ls"]["value"], 4.25)
        self.assertEqual(len(history), 2)
        db.executescript(vi_mo.SCHEMA)  # Chạy lại lúc khởi động: không nhân đôi dòng.
        self.assertEqual(db.execute("SELECT COUNT(*) FROM macro_manual_log").fetchone()[0], 2)

    def test_old_database_without_log_table(self):
        db = sqlite3.connect(":memory:")
        db.executescript(vi_mo.SCHEMA)
        db.execute("DROP TABLE macro_manual_log")
        self.assertEqual(mo_hinh.nguon(db)[1], [])

    def test_treasury_bills_are_parsed(self):
        body = ('Date,"1 Mo","3 Mo","6 Mo","1 Yr","2 Yr","10 Yr","30 Yr"\n'
                "11/09/2026,4.04,4.24,4.30,N/A,4.56,4.88,5.26\n11/06/2026,4.02,4.19,4.28,4.33,4.51,4.86,5.26\n")
        found = vi_mo.parse_ust(body)
        self.assertEqual(found["bills"], {"1 Mo": 4.04, "3 Mo": 4.24, "6 Mo": 4.3})
        self.assertEqual(found["rates"]["10 Yr"], 4.88)


class Glossary(unittest.TestCase):
    def test_model_names_link_to_glossary(self):
        entries = [
            {"term": "CIP", "aliases": ["Ngang giá lãi suất có phòng ngừa"], "anchor": "cip", "short": "Ngang giá..."},
            {"term": "Swap points", "aliases": ["forward points"], "anchor": "swap-points", "short": "F trừ S"},
            {"term": "Duration", "aliases": [], "anchor": "duration", "short": "Độ nhạy giá"},
        ]
        found = mo_hinh.thuat_ngu(entries)
        self.assertEqual(found["cip"]["title"]["anchor"], "cip")
        self.assertEqual([item["anchor"] for item in found["cip"]["related"]], ["swap-points"])
        self.assertEqual(found["trai_phieu"]["related"][0]["anchor"], "duration")
        self.assertIsNone(found["uip"]["title"])
        self.assertEqual(mo_hinh.thuat_ngu([])["fisher"], {"title": None, "related": []})


def fill_macro():
    run_sql("DELETE FROM macro_auto")
    run_sql("DELETE FROM macro_manual")
    run_sql("DELETE FROM macro_manual_log")
    for name, value in AUTO.items():
        run_sql("INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES (?, ?, 1, 1)", name, json.dumps(value))
    for key, (value, as_of, source, link) in MANUAL.items():
        run_sql("INSERT INTO macro_manual (key, value, as_of, source, link, updated_at) VALUES (?, ?, ?, ?, ?, 'x')",
                key, value, as_of, source, link)


class Page(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(run_sql, "DELETE FROM macro_auto")
        self.addCleanup(run_sql, "DELETE FROM macro_manual")
        self.addCleanup(run_sql, "DELETE FROM macro_manual_log")

    def test_page_without_saved_numbers(self):
        run_sql("DELETE FROM macro_auto")
        run_sql("DELETE FROM macro_manual")
        response = self.client.get("/mo-hinh")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for part in ("Phòng mô hình", "Số để thử", "Ngang giá lãi suất có phòng ngừa", "Định giá trái phiếu",
                     "không phải lời khuyên đầu tư", "UIP, tham khảo", 'class="pt-bd-svg'):
            self.assertIn(part, html)
        self.assertNotIn("style=", html)
        self.assertNotIn("\u2014", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertRegex(html, r'<script src="/static/mo-hinh\.js\?v=\d+" defer></script>')

    def test_page_with_saved_numbers(self):
        fill_macro()
        with mock.patch.object(dich_vu.price_board.fx, "current", return_value=VCB):
            html = self.client.get("/mo-hinh").get_data(as_text=True)
        for part in ("Tỷ giá trung tâm, NHNN", "10/11/2026", "Vietcombank bán ra (26.380", "value=\"25600\"",
                     "Lợi suất tín phiếu Mỹ 3 tháng, Bộ Tài chính Mỹ", "CPI so với cùng kỳ, Cục Thống kê",
                     'name="s_goc" value="25600"', "data-mh-ban-sao", 'href="#trai-phieu"'):
            self.assertIn(part, html)
        self.assertEqual(html.count("data-mh-form"), 4)
        self.assertIn('<option value="3" selected>3 tháng</option>', html)
        with mock.patch.object(dich_vu.price_board.fx, "current", return_value=VCB):
            html = self.client.get("/mo-hinh", query_string={"s_nguon": "vcb", "tan_suat": "4"}).get_data(as_text=True)
        self.assertIn('<option value="vcb" selected>', html)
        self.assertIn('<option value="4" selected>', html)
        self.assertIn('value="26380"', html)

    def test_visitor_input_and_bad_input_never_500(self):
        fill_macro()
        good = self.client.get("/mo-hinh", query_string={"s": "26000", "s_goc": "25600", "f": "26200", "ky_han": "6"})
        html = good.get_data(as_text=True)
        self.assertEqual(good.status_code, 200)
        self.assertIn("Số bạn tự nhập", html)
        self.assertIn("So với giá kỳ hạn bạn nhập", html)
        for query in ({"s": "x" * 5000}, {"i_vnd": "1e308"}, {"mg": "<script>"}, {"ky_han": ["1", "3"]},
                      {"nam": "1000"}, {"uip_nam": "-1"}, {"dang": "json", "ls": "nan"}, {"f": "0", "f_kieu": "diem"}):
            with self.subTest(query=query):
                response = self.client.get("/mo-hinh", query_string=query)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("<script>", response.get_data(as_text=True))

    def test_json_parts_for_live_update(self):
        fill_macro()
        response = self.client.get("/mo-hinh", query_string={"dang": "json", "ky_han": "1", "f": "abc"})
        self.assertEqual(response.mimetype, "application/json")
        data = response.get_json()
        self.assertEqual(data["values"]["ky_han"], "1")
        self.assertEqual(data["values"]["i_vnd"], "5.1")
        self.assertIn("Lãi suất liên ngân hàng 1 tháng, Thời báo Ngân hàng", data["parts"]["nguon-i_vnd"])
        self.assertIn("Không đọc được", data["parts"]["nguon-f"])
        self.assertIn("Tỷ giá kỳ hạn hợp lý", data["parts"]["kq-cip"])
        self.assertIn("pt-bd-svg", data["parts"]["kq-trai_phieu"])
        self.assertTrue(data["parts"]["noi-uip"].startswith("Theo UIP"))
        before = run_sql("SELECT COUNT(*) FROM visits WHERE path = '/mo-hinh'")[0][0]
        self.client.get("/mo-hinh", query_string={"dang": "json"})
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits WHERE path = '/mo-hinh'")[0][0], before)

    def test_listed_and_linked(self):
        self.assertIn("/mo-hinh", self.client.get("/trang").get_data(as_text=True))
        self.assertIn("/mo-hinh", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/mo-hinh"', self.client.get("/vi-mo").get_data(as_text=True))

    def test_new_files_have_no_long_dash(self):
        for name in ("mo_hinh.py", "templates/mo_hinh.html", "templates/mo_hinh_phan.html", "static/mo-hinh.js",
                     "frontend/styles/pages/mo-hinh.css", "tests/test_mo_hinh.py"):
            with self.subTest(name=name):
                self.assertNotIn("\u2014", (ROOT / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
