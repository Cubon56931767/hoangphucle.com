"""Lịch âm (/lich-am, am_lich.py): đổi ngày, Can Chi, tiết khí, ngày lễ, trang và bản chữ. Không gọi mạng.

Mọi ngày ghi cứng ở đây đã đối chiếu với nguồn bên ngoài (ngày 16/11/2026):
- Ngày Tết 2020 tới 2043: bảng "Dates in the Vietnamese calendar" của bài Tết trên Wikipedia tiếng Anh.
- Tết Ất Sửu 1985 ở Việt Nam là 21/1/1985, Trung Quốc là 20/2/1985, rồi hai lịch khớp lại nhờ tháng nhuận năm 1985:
  bài "Vietnamese calendar" trên Wikipedia tiếng Anh.
- Tết Mậu Thân 1968: miền Bắc đổi sang UTC+7 ngày 8/8/1967, nên hai miền ăn Tết khác ngày (Wikipedia, như trên).
  Trăng mới lúc 16:29 UT ngày 29/1/1968 (bảng pha Mặt Trăng của NASA, eclipse.gsfc.nasa.gov), tức 23:29 ngày 29/1
  giờ UTC+7 và 00:29 ngày 30/1 giờ UTC+8: miền Bắc ăn Tết 29/1, miền Nam (UTC+8) ngày 30/1.
- Tết Đinh Hợi 2007 ở Việt Nam là 17/2, trước Trung Quốc một ngày: VnExpress "Lịch sai do dịch sách Trung Quốc",
  dẫn ông Trần Tiến Bình, Ban lịch Nhà nước.
- 2023 nhuận tháng 2 (mùng 1 là 22/3/2023), 2025 nhuận tháng 6 (mùng 1 là 25/7/2025, năm âm dài 384 ngày):
  các trang lịch Việt Nam (xemlicham.com, baohatinh.vn, nguoiquansat.vn).
- Ngày mẫu: lưới tháng của xemlicham.com (dựng từ bảng lịch của Hồ Ngọc Đức).
- Xuân phân, Hạ chí, Thu phân, Đông chí 2026: giờ UTC của Đài Thiên văn Hải quân Mỹ (USNO, qua weather.gov) cộng 7 giờ.
"""
import re
import sys
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import am_lich  # noqa: E402
import ban_chu  # noqa: E402
from am_lich import LunarDate, lunar_to_solar, solar_to_lunar  # noqa: E402

TODAY = date(2026, 11, 16)
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}

# Bảng của Wikipedia (bài Tết), 2020 tới 2043.
TET = {
    2020: date(2020, 1, 25), 2021: date(2021, 2, 12), 2022: date(2022, 2, 1), 2023: date(2023, 1, 22),
    2024: date(2024, 2, 10), 2025: date(2025, 1, 29), 2026: date(2026, 2, 17), 2027: date(2027, 2, 6),
    2028: date(2028, 1, 26), 2029: date(2029, 2, 13), 2030: date(2030, 2, 2), 2031: date(2031, 1, 23),
    2032: date(2032, 2, 11), 2033: date(2033, 1, 31), 2034: date(2034, 2, 19), 2035: date(2035, 2, 8),
    2036: date(2036, 1, 28), 2037: date(2037, 2, 15), 2038: date(2038, 2, 4), 2039: date(2039, 1, 24),
    2040: date(2040, 2, 12), 2041: date(2041, 2, 1), 2042: date(2042, 1, 22), 2043: date(2043, 2, 10),
}
# Lưới tháng của xemlicham.com: ngày dương -> (ngày âm, tháng âm, năm âm, nhuận).
SAMPLES = {
    date(1945, 9, 2): (26, 7, 1945, False),
    date(1945, 9, 6): (1, 8, 1945, False),
    date(1975, 4, 11): (1, 3, 1975, False),
    date(1975, 4, 29): (19, 3, 1975, False),
    date(1975, 4, 30): (20, 3, 1975, False),
    date(2023, 3, 22): (1, 2, 2023, True),
    date(2025, 7, 25): (1, 6, 2025, True),
    date(2026, 11, 9): (1, 10, 2026, False),
    date(2026, 11, 16): (8, 10, 2026, False),
    date(2026, 11, 23): (15, 10, 2026, False),
    # Trăng mới sát nửa đêm, lưới của xemlicham.com vẫn khớp cách tính này.
    date(1944, 6, 21): (1, 5, 1944, False),
    date(1967, 7, 8): (1, 6, 1967, False),
    date(2085, 10, 18): (1, 9, 2085, False),
}


class ConversionTests(unittest.TestCase):
    def test_tet_dates(self):
        for year, day in TET.items():
            with self.subTest(year=year):
                self.assertEqual(am_lich.tet(year), day)
                self.assertEqual(solar_to_lunar(day), LunarDate(1, 1, year))
        # Năm đề bài nêu riêng.
        self.assertEqual([am_lich.tet(year) for year in range(2024, 2029)],
                         [date(2024, 2, 10), date(2025, 1, 29), date(2026, 2, 17), date(2027, 2, 6), date(2028, 1, 26)])

    def test_leap_months(self):
        self.assertEqual(am_lich.leap_month(2023), 2)
        self.assertEqual(am_lich.leap_month(2025), 6)
        for year in (2024, 2026, 2027):
            self.assertEqual(am_lich.leap_month(year), 0)
        self.assertEqual(lunar_to_solar(1, 2, 2023, leap=True), date(2023, 3, 22))
        self.assertEqual(lunar_to_solar(1, 6, 2025, leap=True), date(2025, 7, 25))
        self.assertEqual((am_lich.tet(2026) - am_lich.tet(2025)).days, 384)
        self.assertEqual(solar_to_lunar(date(2025, 7, 24)), LunarDate(30, 6, 2025))
        with self.assertRaises(ValueError):
            lunar_to_solar(1, 6, 2024, leap=True)

    def test_years_where_vietnam_differs_from_china(self):
        # 1985: Việt Nam ăn Tết sớm hơn Trung Quốc (20/2/1985) cả tháng, rồi năm đó có tháng nhuận nên hai lịch khớp lại.
        self.assertEqual(am_lich.tet(1985), date(1985, 1, 21))
        self.assertNotEqual(am_lich.leap_month(1985), 0)
        self.assertEqual(am_lich.can_chi_year(1985), "Ất Sửu")
        # 1968: theo UTC+7 (miền Bắc) là 29/1, miền Nam và Trung Quốc (UTC+8) là 30/1.
        self.assertEqual(am_lich.tet(1968), date(1968, 1, 29))
        self.assertEqual(solar_to_lunar(date(1968, 1, 30)), LunarDate(2, 1, 1968))
        # 2007: Việt Nam 17/2, Trung Quốc 18/2.
        self.assertEqual(am_lich.tet(2007), date(2007, 2, 17))

    def test_sample_dates_from_conversion_table(self):
        for solar, (day, month, year, leap) in SAMPLES.items():
            with self.subTest(solar=solar):
                self.assertEqual(solar_to_lunar(solar), LunarDate(day, month, year, leap))
                self.assertEqual(lunar_to_solar(day, month, year, leap), solar)
        # Ngày cuối tháng trước của hai lần trăng mới sát nửa đêm.
        self.assertEqual(solar_to_lunar(date(1944, 6, 20)).day, 30)
        self.assertEqual(solar_to_lunar(date(1967, 7, 7)).day, 30)

    def test_can_chi(self):
        self.assertEqual(am_lich.can_chi_year(2026), "Bính Ngọ")
        self.assertEqual(am_lich.can_chi_year(2027), "Đinh Mùi")
        self.assertEqual(am_lich.can_chi_year(2024), "Giáp Thìn")
        self.assertEqual(am_lich.can_chi_year(2023), "Quý Mão")  # Việt Nam là năm Mão (con mèo).
        self.assertEqual(am_lich.can_chi_year(1945), "Ất Dậu")
        self.assertEqual(am_lich.can_chi_year(1968), "Mậu Thân")
        self.assertEqual(am_lich.can_chi_day(date(1945, 9, 2)), "Giáp Tuất")
        self.assertEqual(am_lich.can_chi_day(date(1975, 4, 30)), "Bính Ngọ")
        self.assertEqual(am_lich.can_chi_month(3, 1975), "Canh Thìn")
        self.assertEqual(am_lich.can_chi_day(TODAY), "Giáp Ngọ")
        self.assertEqual(am_lich.can_chi_month(10, 2026), "Kỷ Hợi")
        # Can Chi ngày lặp lại sau 60 ngày.
        self.assertEqual(am_lich.can_chi_day(TODAY + timedelta(days=60)), "Giáp Ngọ")
        self.assertNotEqual(am_lich.can_chi_day(TODAY + timedelta(days=30)), "Giáp Ngọ")

    def test_can_chi_hour(self):
        # Ngày Giáp: giờ Tý là Giáp Tý, rồi Ất Sửu, Bính Dần... tới Tân Mùi lúc 13h-15h.
        self.assertEqual(am_lich.can_chi_hour(TODAY, 0), "Giáp Tý")
        self.assertEqual(am_lich.can_chi_hour(TODAY, 1), "Ất Sửu")
        self.assertEqual(am_lich.can_chi_hour(TODAY, 14), "Tân Mùi")
        # Từ 23h đã là giờ Tý của ngày hôm sau.
        self.assertEqual(am_lich.can_chi_hour(TODAY - timedelta(days=1), 23), am_lich.can_chi_hour(TODAY, 0))
        self.assertEqual([am_lich.hour_span(am_lich.hour_branch(hour)) for hour in (23, 0, 1, 13)],
                         ["23h-1h", "23h-1h", "1h-3h", "13h-15h"])

    def test_solar_terms(self):
        terms = am_lich.terms_between(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(len(terms), 24)
        found = {name: day for day, name in terms}
        self.assertEqual(found["Xuân phân"], date(2026, 3, 20))  # 14:46 UTC
        self.assertEqual(found["Hạ chí"], date(2026, 6, 21))  # 08:24 UTC
        self.assertEqual(found["Thu phân"], date(2026, 9, 23))  # 00:05 UTC 23/9
        self.assertEqual(found["Đông chí"], date(2026, 12, 22))  # 20:50 UTC 21/12, tức 3:50 sáng 22/12 giờ Việt Nam
        self.assertEqual([name for _, name in terms][:3], ["Tiểu hàn", "Đại hàn", "Lập xuân"])
        self.assertEqual(am_lich.tiet_khi(TODAY), "Lập đông")
        self.assertEqual(am_lich.tiet_khi(date(2026, 12, 22)), "Đông chí")
        self.assertEqual(am_lich.tiet_khi(date(2026, 12, 21)), "Đại tuyết")

    def test_every_day_1900_to_2100_round_trips_quickly(self):
        started = time.perf_counter()
        day, last, before, count = date(1900, 1, 1), date(2100, 12, 31), None, 0
        while day <= last:
            lunar = solar_to_lunar(day)
            self.assertEqual(lunar_to_solar(*lunar), day)
            if before:
                if lunar.day == 1:
                    self.assertIn(before.day, (29, 30))
                else:
                    self.assertEqual((lunar.day, lunar.month, lunar.year, lunar.leap),
                                     (before.day + 1, before.month, before.year, before.leap))
            before, day, count = lunar, day + timedelta(days=1), count + 1
        self.assertEqual(count, 73414)
        self.assertLess(time.perf_counter() - started, 5)

    def test_calendar_rules_hold_every_year(self):
        major = set(am_lich.TIET_KHI[::2])  # Trung khí: kinh độ mặt trời chia hết cho 30°.
        for year in range(1900, 2101):
            with self.subTest(year=year):
                tet = am_lich.tet(year)
                self.assertTrue(date(year, 1, 21) <= tet <= date(year, 2, 20))
                # Ngày Đông chí nằm trong tháng 11 âm.
                solstice = next(day for day, name in am_lich.terms_between(date(year, 12, 15), date(year, 12, 25))
                                if name == "Đông chí")
                self.assertEqual(solar_to_lunar(solstice).month, 11)
                self.assertFalse(solar_to_lunar(solstice).leap)
                leap = am_lich.leap_month(year)
                if year < 2100:
                    length = (am_lich.tet(year + 1) - tet).days
                    self.assertIn(length, (353, 354, 355, 383, 384, 385))
                    self.assertEqual(length > 365, bool(leap))
                if leap:
                    start = lunar_to_solar(1, leap, year, leap=True)
                    end = start + timedelta(days=am_lich.month_length(leap, year, leap=True) - 1)
                    self.assertFalse(major & {name for _, name in am_lich.terms_between(start, end)})

    def test_invalid_dates(self):
        self.assertEqual(am_lich.month_length(12, 2025), 29)  # Tháng Chạp Ất Tỵ thiếu, giao thừa là ngày 29.
        with self.assertRaises(ValueError):
            lunar_to_solar(30, 12, 2025)
        for args in ((0, 1, 2026), (31, 1, 2026), (1, 13, 2026), (1, 1, 1898), (1, 1, 2101), (1, 5, 1899)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                lunar_to_solar(*args)
        for day in (date(1899, 12, 31), date(2101, 1, 1)):
            with self.assertRaises(ValueError):
                solar_to_lunar(day)
        self.assertEqual(solar_to_lunar(date(1900, 1, 1)), LunarDate(1, 12, 1899))

    def test_holidays(self):
        def names(day):
            return am_lich.holidays(day)

        self.assertEqual(names(date(2026, 2, 17)), ["Tết Nguyên Đán (mùng 1 Tết)"])
        self.assertEqual(names(date(2026, 2, 16)), ["Giao thừa"])
        self.assertEqual(names(date(2027, 2, 5)), ["Giao thừa"])
        self.assertIn("Mùng 3 Tết", names(date(2027, 2, 8)))
        self.assertEqual(names(lunar_to_solar(10, 3, 2026)), ["Giỗ Tổ Hùng Vương"])
        self.assertEqual(lunar_to_solar(15, 8, 2026), date(2026, 9, 25))
        self.assertIn("Tết Trung thu", names(date(2026, 9, 25)))
        self.assertIn("Ông Công Ông Táo về trời", names(lunar_to_solar(23, 12, 2026)))
        self.assertEqual(names(date(2026, 11, 20)), ["Ngày Nhà giáo Việt Nam"])
        self.assertEqual(names(date(2026, 9, 2)), ["Quốc khánh"])
        self.assertEqual(names(date(2026, 4, 30)), ["Ngày Giải phóng miền Nam, thống nhất đất nước"])
        self.assertEqual(names(TODAY), [])
        # Tháng nhuận không lặp lại ngày lễ: rằm tháng 4 nhuận năm 2020 không phải Phật đản.
        self.assertEqual(am_lich.leap_month(2020), 4)
        self.assertEqual(names(lunar_to_solar(15, 4, 2020, leap=True)), [])
        self.assertEqual(names(lunar_to_solar(15, 4, 2020)), ["Lễ Phật đản"])

    def test_words_and_countdown(self):
        self.assertEqual(am_lich.full_text(LunarDate(8, 10, 2026)), "ngày mùng 8 tháng 10 năm Bính Ngọ")
        self.assertEqual(am_lich.full_text(LunarDate(15, 6, 2025, True)), "ngày 15 tháng 6 nhuận năm Ất Tỵ")
        self.assertEqual(am_lich.tet_countdown(TODAY)[:2], (82, "Còn 82 ngày nữa là Tết Đinh Mùi"))
        self.assertEqual(am_lich.tet_countdown(date(2027, 2, 5))[:2], (1, "Đêm nay giao thừa, mai là Tết Đinh Mùi rồi"))
        days, text, short = am_lich.tet_countdown(date(2027, 2, 6))
        self.assertEqual((days, short), (0, "Mùng 1 Tết Đinh Mùi"))
        self.assertIn("năm mới", text)
        self.assertEqual(am_lich.tet_countdown(date(2027, 2, 9))[0], (date(2028, 1, 26) - date(2027, 2, 9)).days)
        line = am_lich.home_line(TODAY)
        self.assertEqual((line["date"], line["countdown_short"]), ("8/10 Bính Ngọ", "Tết còn 82 ngày"))
        self.assertIsNone(am_lich.home_line(date(2101, 1, 1)))
        self.assertEqual(am_lich.moon_mark(date(2026, 11, 23))["text"], "Rằm")
        self.assertEqual(am_lich.moon_mark(date(2025, 7, 25)), {"text": "1/6N", "label": "mùng 1 tháng 6 nhuận âm lịch"})
        self.assertIsNone(am_lich.moon_mark(TODAY))

    def test_no_long_dash_in_module(self):
        source = Path(am_lich.__file__).read_text(encoding="utf-8")
        self.assertNotIn("\u2014", source)


class ViewTests(unittest.TestCase):
    def test_month_grid(self):
        view = am_lich.page({}, TODAY, hour=14)
        self.assertEqual(view["title"], "Tháng 11/2026")
        self.assertTrue(all(len(week) == 7 for week in view["weeks"]))
        first_week = view["weeks"][0]
        self.assertEqual(first_week[:6], [None] * 6)  # 1/11/2026 là Chủ nhật, thứ Hai đứng đầu hàng.
        cells = [cell for week in view["weeks"] for cell in week if cell]
        self.assertEqual(len(cells), 30)
        self.assertEqual(cells[0]["lunar_mark"], "23/9")  # Ngày đầu tháng ghi cả tháng âm.
        new_moon = next(cell for cell in cells if cell["number"] == 9)
        self.assertEqual((new_moon["lunar_mark"], new_moon["moon"]), ("1/10", "moi"))
        self.assertEqual(next(cell for cell in cells if cell["number"] == 23)["moon"], "ram")
        today = [cell for cell in cells if cell["today"]]
        self.assertEqual([cell["number"] for cell in today], [16])
        self.assertIn("âm lịch ngày mùng 8 tháng 10 năm Bính Ngọ", today[0]["label"])
        self.assertEqual([(item["date"], item["name"]) for item in view["events"]], [("20/11", "Ngày Nhà giáo Việt Nam")])
        self.assertEqual([(item["date"], item["name"]) for item in view["terms"]],
                         [("07/11", "Lập đông"), ("22/11", "Tiểu tuyết")])
        self.assertEqual(view["prev"]["value"], "2026-10")
        self.assertEqual(view["next"], {"value": "2026-12", "label": "Tháng 12/2026"})
        self.assertEqual(view["today"]["hour"], {"chi": "Mùi", "span": "13h-15h", "name": "Tân Mùi"})
        self.assertIn("không có tháng nhuận", view["year_note"])

    def test_leap_month_and_picked_day(self):
        view = am_lich.page({"thang": "2025-07", "ngay": "2025-07-25"}, TODAY)
        cells = [cell for week in view["weeks"] for cell in week if cell]
        self.assertEqual(next(cell for cell in cells if cell["number"] == 25)["lunar_mark"], "1/6N")
        self.assertTrue(next(cell for cell in cells if cell["number"] == 25)["picked"])
        self.assertEqual(view["picked"]["full"], "ngày mùng 1 tháng 6 nhuận năm Ất Tỵ")
        self.assertIn("tháng 6 nhuận năm Ất Tỵ (29 ngày)", view["lunar_months"])
        self.assertIn("nhuận tháng 6", view["year_note"])
        # Ngày chọn ngoài tháng đang xem thì bỏ qua. Chỉ có ?ngay= thì mở đúng tháng đó.
        self.assertIsNone(am_lich.page({"thang": "2025-08", "ngay": "2025-07-25"}, TODAY)["picked"])
        self.assertEqual(am_lich.page({"ngay": "2030-02-02"}, TODAY)["value"], "2030-02")
        self.assertEqual(am_lich.page({"nam": "2027", "th": "2"}, TODAY)["value"], "2027-02")

    def test_odd_params_fall_back(self):
        for args in ({"thang": "abc"}, {"thang": "2026-13"}, {"thang": "1899-12"}, {"thang": "2101-01"},
                     {"thang": "2026-1"}, {"ngay": "2026-02-30"}, {"ngay": "x" * 500}, {"nam": "abc", "th": "1"},
                     {"am-ngay": "abc"}, {"am-ngay": "30", "am-thang": "12", "am-nam": "2025"}):
            with self.subTest(args=args):
                view = am_lich.page(args, TODAY)
                self.assertGreaterEqual(len(view["weeks"]), 4)
        self.assertEqual(am_lich.page({"thang": "2026-13"}, TODAY)["value"], "2026-11")
        self.assertIsNone(am_lich.page({"thang": "1900-01"}, TODAY)["prev"])
        self.assertIsNone(am_lich.page({"thang": "2100-12"}, TODAY)["next"])

    def test_convert_form(self):
        self.assertIsNone(am_lich.convert_form({}))
        found = am_lich.convert_form({"am-ngay": "15", "am-thang": "8", "am-nam": "2026"})
        self.assertEqual(found["result"]["solar"], "Thứ Sáu, 25/09/2026")
        self.assertEqual(found["result"]["lunar"], "Ngày 15 tháng 8 năm Bính Ngọ")
        self.assertEqual(found["result"]["href"], "?thang=2026-09&ngay=2026-09-25#ngay-chon")
        leap = am_lich.convert_form({"am-ngay": "1", "am-thang": "6", "am-nam": "2025", "nhuan": "1"})
        self.assertEqual(leap["result"]["iso"], "2025-07-25")
        self.assertIn("Năm đó nhuận tháng 6", am_lich.convert_form(
            {"am-ngay": "1", "am-thang": "5", "am-nam": "2025", "nhuan": "1"})["error"])
        self.assertIn("không có tháng nhuận", am_lich.convert_form(
            {"am-ngay": "1", "am-thang": "5", "am-nam": "2026", "nhuan": "1"})["error"])
        self.assertIn("chỉ có 29 ngày", am_lich.convert_form({"am-ngay": "30", "am-thang": "12", "am-nam": "2025"})["error"])
        self.assertIn("từ 1 tới 30", am_lich.convert_form({"am-ngay": "40", "am-thang": "1", "am-nam": "2026"})["error"])

    def test_curl_text(self):
        view = am_lich.page({}, TODAY, hour=14)
        text = am_lich.text(ban_chu.Pen("Wget/1.21"), view)
        for part in ("Lịch âm tháng 11/2026", "Âm lịch: ngày mùng 8 tháng 10 năm Bính Ngọ", "Tiết khí: Lập đông",
                     "Giờ Mùi (13h-15h): Tân Mùi", "Còn 82 ngày nữa là Tết Đinh Mùi.", "16 8*", "9 1/10",
                     "T6 20/11 (âm 12/10): Ngày Nhà giáo Việt Nam", "CN 22/11 (âm 14/10): Tiểu tuyết",
                     "curl 'hoangphucle.com/lich-am?thang=2026-12'"):
            self.assertIn(part, text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\u2014", text)
        self.assertTrue(all(len(line) <= 80 for line in text.splitlines()))
        self.assertIn("\x1b[32m", am_lich.text(ban_chu.Pen("curl/8"), view))


from test_app import SiteTestCase, patch_site  # noqa: E402


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch_site("today_vn", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_page(self):
        response = self.client.get("/lich-am")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for part in ("<h1>Lịch âm</h1>", 'id="hom-nay"', "Ngày mùng 8 tháng 10 năm Bính Ngọ",
                     'Còn <strong class="la-dem-so">82</strong> ngày nữa là Tết Đinh Mùi', "Lập đông",
                     'aria-current="date"', "Ngày Nhà giáo Việt Nam", "Tiểu tuyết", 'rel="next"',
                     'href="?thang=2026-12#thang"', "Hồ Ngọc Đức", "21/1", "<caption", '<th scope="col"',
                     'id="doi-ngay"'):
            self.assertIn(part, html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("\u2014", html)
        self.assertNotIn("Ngày bạn chọn", html)

    def test_tet_month_picked_day_and_converter(self):
        html = self.client.get("/lich-am?thang=2027-02&ngay=2027-02-10&am-ngay=15&am-thang=8&am-nam=2027"
                               ).get_data(as_text=True)
        for part in ("Tháng 2/2027", "Tết Nguyên Đán (mùng 1 Tết)", "Giao thừa", "Rằm tháng Giêng", "Lập xuân",
                     'id="ngay-chon"', "Ngày mùng 5 tháng 1 năm Đinh Mùi", "Ngày 15 tháng 8 năm Đinh Mùi là",
                     "Thứ Tư, 15/09/2027", "Về tháng này"):
            self.assertIn(part, html)
        error = self.client.get("/lich-am?am-ngay=1&am-thang=5&am-nam=2026&nhuan=1").get_data(as_text=True)
        self.assertIn("không có tháng 5 nhuận", error)

    def test_odd_params_never_fail(self):
        for query in ("?thang=%3Cscript%3E", "?thang=9999-99", "?ngay=2026-11-31", "?nam=&th=", "?th=13&nam=2026",
                      "?am-ngay=&am-thang=&am-nam=", "?am-ngay=1&am-thang=1&am-nam=1899", "?thang=2026-11&thang=x",
                      "?ngay=" + "9" * 3000):
            with self.subTest(query=query):
                response = self.client.get("/lich-am" + query)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("<script>", response.get_data(as_text=True))

    def test_curl_gets_text(self):
        response = self.client.get("/lich-am?thang=2027-02", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertIn("User-Agent", response.headers.get("Vary", ""))
        body = response.get_data(as_text=True)
        self.assertIn("Lịch âm tháng 2/2027", body)
        self.assertIn("Tết Nguyên Đán", body)

    def test_listed_everywhere(self):
        self.assertIn("https://hoangphucle.com/lich-am<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/lich-am"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/lich-am"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertIn("curl hoangphucle.com/lich-am", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_home_and_on_this_day_lines(self):
        home = self.client.get("/").get_data(as_text=True)
        self.assertRegex(home, r'<p class="hub-am"><a href="/lich-am"><span class="sr-only">Âm lịch hôm nay: </span>'
                               r'8/10 Bính Ngọ</a> · Tết còn 82 ngày</p>')
        day = self.client.get("/ngay-nay").get_data(as_text=True)
        self.assertIn("Âm lịch hôm nay là ngày mùng 8 tháng 10 năm Bính Ngọ. Còn 82 ngày nữa là Tết Đinh Mùi.", day)
        self.assertIn('href="/lich-am">Xem lịch âm</a>', day)

    def test_event_calendar_marks_new_and_full_moon(self):
        html = self.client.get("/lich").get_data(as_text=True)
        self.assertRegex(html, r'class="lich-o-am"[^>]*>Rằm<')  # 23/11/2026, rằm tháng 10.
        self.assertIn("rằm tháng 10 âm lịch", html)
        self.assertRegex(html, r'class="lich-o-am"[^>]*>1/11<')  # 9/12/2026, mùng 1 tháng 11.


if __name__ == "__main__":
    unittest.main()
