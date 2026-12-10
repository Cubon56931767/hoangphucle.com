"""Tiền điện của Mac Mini (dien_nang.py): công suất theo độ bận, cộng điện theo thời gian, giá bậc thang và thuế,
cách viết số, thẻ "Tiền điện" ở /may-chu, câu trong Nhật ký máy và lệnh in số. Không gọi mạng, không đọc máy thật."""
import contextlib
import io
import os
import re
import sqlite3
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import dien_nang
from test_app import SiteTestCase, patch_site, run_sql, site
import viec_nen

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
# 12 giờ trưa 16/11/2026 giờ Việt Nam.
NOW = datetime(2026, 11, 16, 5, 0, tzinfo=timezone.utc).timestamp()
TODAY = date(2026, 11, 16)
SLOT = dien_nang.SLOT_SECONDS


def slot_of(moment):
    return int(moment // SLOT)


def add_samples(start, end, busy):
    """Một dòng mỗi ô 5 phút trong [start, end) (giây UTC), cùng một độ bận."""
    db = sqlite3.connect(site.DB_PATH)
    try:
        with db:
            db.executemany("INSERT OR REPLACE INTO dien_nang_mau (slot, busy) VALUES (?, ?)",
                           [(slot, busy) for slot in range(slot_of(start), slot_of(end))])
    finally:
        db.close()


def open_db():
    db = sqlite3.connect(site.DB_PATH)
    db.row_factory = sqlite3.Row
    return db


class PowerModel(unittest.TestCase):
    def test_watts_interpolate_between_apple_idle_and_max(self):
        # 4 W nghỉ và 65 W tối đa của Apple, cộng 1 W luôn bật.
        self.assertEqual(dien_nang.watts(0), 5)
        self.assertEqual(dien_nang.watts(100), 66)
        self.assertAlmostEqual(dien_nang.watts(50), 35.5)
        self.assertAlmostEqual(dien_nang.watts(10), 11.1)
        self.assertEqual(dien_nang.watts(-20), 5)  # Số lạ thì kẹp vào 0 tới 100.
        self.assertEqual(dien_nang.watts(250), 66)

    def test_energy_from_count_and_sum_equals_adding_every_slot(self):
        samples = [0, 3, 7, 12, 55, 100, 4]
        by_slot = sum(dien_nang.watts(busy) * SLOT / 3600 for busy in samples)
        self.assertAlmostEqual(dien_nang.energy_wh(len(samples), sum(samples)), by_slot)
        self.assertEqual(dien_nang.energy_wh(0, 0), 0)
        # Một giờ nghỉ hẳn là 5 Wh, một ngày rảnh là 0,12 kWh.
        self.assertAlmostEqual(dien_nang.energy_wh(12, 0), 5)
        self.assertAlmostEqual(dien_nang.energy_wh(288, 0) / 1000, 0.12)


class Pricing(unittest.TestCase):
    def test_tariff_in_force_by_day(self):
        self.assertIn("1279/QĐ-BCT", dien_nang.tariff_on(date(2026, 10, 31))["van_ban"])
        self.assertIn("2892/QĐ-BCT", dien_nang.tariff_on(date(2026, 11, 1))["van_ban"])
        self.assertEqual(len(dien_nang.tariff_on(TODAY)["bac"]), 5)
        self.assertEqual(len(dien_nang.tariff_on(date(2025, 1, 1))["bac"]), 6)  # Trước mục đầu: lấy mục đầu.

    def test_vat_is_eight_percent_until_end_of_2026_then_ten(self):
        self.assertEqual(dien_nang.vat_on(TODAY)[0], 8)
        self.assertEqual(dien_nang.vat_on(date(2026, 12, 31))[0], 8)
        self.assertEqual(dien_nang.vat_on(date(2027, 1, 1))[0], 10)
        self.assertEqual(dien_nang.vat_on(date(2025, 6, 30))[0], 10)
        self.assertIn("204/2025/QH15", dien_nang.vat_on(TODAY)[1])

    def test_marginal_tier_from_env(self):
        rate = dien_nang.price(TODAY, env={})
        self.assertEqual((rate["tier"], rate["before_vat"], rate["vat"]), (3, 2894, 8))
        self.assertAlmostEqual(rate["per_kwh"], 2894 * 1.08)
        self.assertAlmostEqual(rate["low"], 1901 * 1.08)
        self.assertAlmostEqual(rate["high"], 3844 * 1.08)
        self.assertEqual(rate["tier_label"], "201 tới 400 kWh")
        self.assertEqual(dien_nang.price(TODAY, env={"DIEN_BAC": "1"})["before_vat"], 1901)
        self.assertEqual(dien_nang.price(TODAY, env={"DIEN_BAC": " 5 "})["tier_label"], "từ 701 kWh")
        self.assertEqual(dien_nang.price(TODAY, env={"DIEN_BAC": "1"})["tier_label"], "tới 100 kWh")
        # Lớn hơn số bậc thì lấy bậc cuối; trống, số 0, chữ hay số âm thì về mặc định.
        self.assertEqual(dien_nang.price(TODAY, env={"DIEN_BAC": "9"})["tier"], 5)
        for bad in ("", "0", "ba", "-2", "2.5"):
            self.assertEqual(dien_nang.price(TODAY, env={"DIEN_BAC": bad})["tier"], 3, bad)
        # Biểu cũ 6 bậc vẫn chọn được bậc 6.
        self.assertEqual(dien_nang.price(date(2026, 10, 1), env={"DIEN_BAC": "6"})["before_vat"], 3460)

    def test_cost_with_vat_after_reduction_ends(self):
        rate = dien_nang.price(date(2027, 3, 1), env={})
        self.assertEqual(rate["vat"], 10)
        self.assertAlmostEqual(dien_nang.cost(10, rate["per_kwh"]), 10 * 2894 * 1.1)


class Formatting(unittest.TestCase):
    def test_kwh(self):
        self.assertEqual(dien_nang.kwh_text(0.123), "0,12 kWh")
        self.assertEqual(dien_nang.kwh_text(4.5), "4,50 kWh")
        self.assertEqual(dien_nang.kwh_text(12.345), "12,3 kWh")
        self.assertEqual(dien_nang.kwh_text(1234.6), "1.235 kWh")
        self.assertEqual(dien_nang.kwh_text(0.001), "chưa tới 0,01 kWh")
        self.assertEqual(dien_nang.kwh_text(0), "0 kWh")

    def test_money_keeps_two_leading_digits(self):
        self.assertEqual(dien_nang.money_text(15_634), "16.000 đồng")
        self.assertEqual(dien_nang.money_text(1_234_567), "1.200.000 đồng")
        self.assertEqual(dien_nang.money_text(384), "380 đồng")
        self.assertEqual(dien_nang.money_text(995), "1.000 đồng")
        self.assertEqual(dien_nang.money_text(57.4), "57 đồng")
        self.assertEqual(dien_nang.money_text(0.4), "chưa tới 1 đồng")
        self.assertEqual(dien_nang.about("380 đồng"), "khoảng 380 đồng")
        self.assertEqual(dien_nang.about("chưa tới 1 đồng"), "chưa tới 1 đồng")

    def test_other_numbers(self):
        self.assertEqual(dien_nang.co2_text(0.74), "740 g")
        self.assertEqual(dien_nang.co2_text(3.14), "3,1 kg")
        self.assertEqual(dien_nang.co2_text(42.4), "42 kg")
        self.assertEqual(dien_nang.unit_price_text(2894 * 1.08), "3.126 đồng/kWh")
        self.assertEqual(dien_nang.short_kwh(4.93), "4,9")
        self.assertEqual(dien_nang.short_kwh(12.6), "13")


class Storage(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM dien_nang_mau")
        run_sql("DELETE FROM page_views")

    def tearDown(self):
        run_sql("DELETE FROM dien_nang_mau")
        run_sql("DELETE FROM page_views")

    def test_record_keeps_first_sample_of_a_slot_and_drops_old_rows(self):
        dien_nang.record(site.DB_PATH, now=NOW, busy=12)
        dien_nang.record(site.DB_PATH, now=NOW + 30, busy=90)  # Cùng ô 5 phút: giữ lần đầu.
        dien_nang.record(site.DB_PATH, now=NOW + SLOT, busy=140)  # Kẹp còn 100.
        self.assertEqual(run_sql("SELECT slot, busy FROM dien_nang_mau ORDER BY slot"),
                         [(slot_of(NOW), 12), (slot_of(NOW) + 1, 100)])
        run_sql("INSERT INTO dien_nang_mau (slot, busy) VALUES (?, 5)", slot_of(NOW - 401 * 86400))
        run_sql("INSERT INTO dien_nang_mau (slot, busy) VALUES (?, 5)", slot_of(NOW - 399 * 86400))
        dien_nang.record(site.DB_PATH, now=NOW + 2 * SLOT, busy=3)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM dien_nang_mau")[0][0], 4)
        self.assertEqual(run_sql("SELECT MIN(slot) FROM dien_nang_mau")[0][0], slot_of(NOW - 399 * 86400))

    def test_busy_now_uses_the_five_minute_load(self):
        with mock.patch.object(dien_nang.os, "getloadavg", return_value=(9.0, 2.5, 1.0)), \
                mock.patch.object(dien_nang.os, "cpu_count", return_value=10):
            self.assertEqual(dien_nang.busy_now(), 25)
        with mock.patch.object(dien_nang.os, "getloadavg", return_value=(40.0, 30.0, 1.0)), \
                mock.patch.object(dien_nang.os, "cpu_count", return_value=10):
            self.assertEqual(dien_nang.busy_now(), 100)

    def test_heartbeat_loop_records_a_sample(self):
        steps = ("record_heartbeat", "record_portfolio_day", "record_diary", "check_disk", "purge_old_views")
        with contextlib.ExitStack() as stack:
            for name in steps:
                stack.enter_context(patch_site(name))
            stack.enter_context(mock.patch.object(dien_nang, "busy_now", return_value=7))
            stack.enter_context(mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt))
            with self.assertRaises(KeyboardInterrupt):
                viec_nen.heartbeat_loop()
        self.assertEqual(run_sql("SELECT busy FROM dien_nang_mau"), [(7,)])

    def test_failing_record_is_logged_and_the_loop_goes_on(self):
        steps = ("record_heartbeat", "record_portfolio_day", "record_diary", "check_disk", "purge_old_views")
        with contextlib.ExitStack() as stack:
            mocks = [stack.enter_context(patch_site(name)) for name in steps]
            stack.enter_context(mock.patch.object(dien_nang, "record", side_effect=sqlite3.OperationalError("locked")))
            stack.enter_context(mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt))
            with self.assertLogs("site.uptime", "WARNING") as logs, self.assertRaises(KeyboardInterrupt):
                viec_nen.heartbeat_loop()
        self.assertIn("tính điện", logs.output[0])
        for step in mocks:
            step.assert_called_once()

    def test_gaps_count_as_nothing_not_as_busy(self):
        # Ba ô bận hết sức, rồi máy tắt (hay trang không chạy) một giờ, rồi hai ô rảnh.
        start = slot_of(NOW) * SLOT
        add_samples(start, start + 3 * SLOT, 100)
        add_samples(start + 15 * SLOT, start + 17 * SLOT, 0)
        with contextlib.closing(open_db()) as db:
            count, total = dien_nang.totals(db, start, start + 17 * SLOT)
            self.assertEqual((count, total), (5, 300))
            wh = dien_nang.wh_between(db, start, start + 17 * SLOT)
            # Chỉ năm ô có số: 3 ô x 66 W + 2 ô x 5 W, mỗi ô 5 phút. Khoảng vắng không được tính là bận.
            self.assertAlmostEqual(wh, (3 * 66 + 2 * 5) * SLOT / 3600)
            self.assertLess(wh, 17 * 66 * SLOT / 3600 / 4)
            # Khoảng chỉ toàn ô vắng thì là 0.
            self.assertEqual(dien_nang.wh_between(db, start + 4 * SLOT, start + 14 * SLOT), 0)
            # Ô bắt đầu đúng ở mép cuối không thuộc khoảng [start, end).
            self.assertEqual(dien_nang.totals(db, start, start + 2 * SLOT)[0], 2)
            self.assertEqual(dien_nang.totals(db, start + 1, start + 3 * SLOT)[0], 2)

    def test_days_follow_vietnam_time(self):
        midnight = dien_nang.day_start(TODAY)
        add_samples(midnight - 2 * SLOT, midnight + 2 * SLOT, 0)
        with contextlib.closing(open_db()) as db:
            days = dien_nang.by_day(db, midnight - 86400, midnight + 86400)
        self.assertEqual(days, {TODAY - timedelta(days=1): (2, 0), TODAY: (2, 0)})


class Card(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM dien_nang_mau")
        run_sql("DELETE FROM page_views")

    def tearDown(self):
        run_sql("DELETE FROM dien_nang_mau")
        run_sql("DELETE FROM page_views")

    def card(self, now=NOW, env=None):
        with contextlib.closing(open_db()) as db:
            return dien_nang.card(db, now, env={} if env is None else env)

    def test_no_samples_no_card(self):
        self.assertIsNone(self.card())
        html = self.client.get("/may-chu").get_data(as_text=True)
        self.assertIn("Tiền điện", html)
        self.assertIn("Chưa có số để tính tiền điện", html)

    def test_numbers_for_half_a_day(self):
        # Từ 0 giờ tới 12 giờ trưa hôm nay, bận 10%: 11,1 W x 12 giờ = 133,2 Wh.
        add_samples(dien_nang.day_start(TODAY), NOW, 10)
        run_sql("INSERT INTO page_views (day, path, views) VALUES (?, '/', 500)", TODAY.isoformat())
        run_sql("INSERT INTO page_views (day, path, views) VALUES (?, '/', 9000)", (TODAY - timedelta(days=3)).isoformat())
        view = self.card()
        self.assertEqual(view["today"]["kwh"], "0,13 kWh")
        self.assertEqual(view["today"]["cost"], "khoảng 420 đồng")  # 0,1332 x 3.125,52 = 416.
        self.assertEqual(view["month"]["name"], "Tháng 11")
        self.assertEqual(view["month"]["kwh"], "0,13 kWh")
        # Dự kiến: mức 266,4 Wh mỗi ngày kéo cho cả 30 ngày của tháng 11 (kể cả phần trước khi bắt đầu ghi).
        projected = view["projected"]
        self.assertAlmostEqual(projected["raw_kwh"], 0.1332 * 60)
        self.assertEqual((projected["kwh"], projected["cost"]), ("7,99 kWh", "khoảng 25.000 đồng"))
        self.assertEqual((projected["low"], projected["high"]), ("16.000 đồng", "33.000 đồng"))
        self.assertEqual(projected["co2"], "4,9 kg")
        self.assertEqual(view["avg_watts"], "11,1 W")
        # Mới ghi từ hôm nay, nên chỉ chia cho lượt xem của hôm nay: 416 đồng / 500 lượt x 1.000.
        self.assertEqual((view["per_views"], view["views_days"]), ("khoảng 830 đồng", 1))
        self.assertEqual(view["since"], "16/11/2026")
        bars = view["chart"]["bars"]
        self.assertEqual([bar["label"] for bar in bars],
                         ["T12", "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "T11"])
        self.assertTrue(all(bar["empty"] for bar in bars[:-1]))
        self.assertTrue(bars[-1]["current"])
        self.assertEqual(bars[-1]["value"], "0,1")
        self.assertIn("ghost_h", bars[-1])
        self.assertEqual(bars[0]["title"], "Tháng 12/2025: chưa ghi")

    def test_months_after_recording_started_are_zero_not_missing(self):
        # Ghi một ngày hồi tháng 8, tháng 9 và 10 máy tắt hẳn, tháng 11 có lại.
        add_samples(dien_nang.day_start(date(2026, 8, 10)), dien_nang.day_start(date(2026, 8, 11)), 0)
        add_samples(dien_nang.day_start(TODAY), NOW, 0)
        bars = {bar["label"]: bar for bar in self.card()["chart"]["bars"]}
        self.assertTrue(bars["T7"]["empty"])
        self.assertEqual(bars["T8"]["value"], "0,1")
        self.assertFalse(bars["T9"]["empty"])
        self.assertEqual((bars["T9"]["value"], bars["T9"]["h"]), ("0,0", "0.0"))

    def test_server_page_shows_the_card_without_inline_styles(self):
        now = time.time()
        add_samples(now - 3 * 3600, now, 4)
        run_sql("INSERT INTO page_views (day, path, views) VALUES (?, '/', 1234)", site.today_vn().isoformat())
        response = self.client.get("/may-chu")
        html = response.get_data(as_text=True)
        section = html[html.index('<section class="dien-nang"'):html.index("</section>", html.index('class="dien-nang"'))]
        for part in ("Tiền điện", "Hôm nay tới giờ", "Dự kiến cả tháng", "ước tính", "Mỗi 1.000 lượt xem trang tốn",
                     "2892/QĐ-BCT", "11232/BNNMT-BĐKH", "Mình tính thế nào", "kWh"):
            self.assertIn(part, section)
        self.assertRegex(section, r"cộng thuế GTGT (8|10)% thành")  # 10% từ 2027, nếu không gia hạn.
        self.assertEqual(section.count('<g class="dien-thang'), 12)
        self.assertNotIn("style=", section)
        self.assertNotIn("<script", section)
        self.assertNotIn("\u2014", section)
        self.assertIn("style-src 'self'", response.headers["Content-Security-Policy"])

    def test_tier_from_env_reaches_the_page(self):
        add_samples(time.time() - 3600, time.time(), 4)
        with mock.patch.dict(os.environ, {"DIEN_BAC": "5"}):
            html = self.client.get("/may-chu").get_data(as_text=True)
        self.assertIn("Mình tính ở bậc 5 (từ 701 kWh)", html)


class Diary(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("dien_nang_mau", "heartbeats", "page_views", "daily_log"):
            run_sql(f"DELETE FROM {table}")

    def tearDown(self):
        run_sql("DELETE FROM dien_nang_mau")

    def test_sentence_for_today_and_for_a_past_day(self):
        add_samples(dien_nang.day_start(TODAY), NOW, 10)
        add_samples(dien_nang.day_start(TODAY - timedelta(days=1)), dien_nang.day_start(TODAY), 0)
        with contextlib.closing(open_db()) as db:
            self.assertEqual(dien_nang.diary_sentence(db, TODAY, NOW, True, env={}),
                             "Hôm nay mình tốn khoảng 0,13 kWh, chừng 420 đồng tiền điện.")
            # Cả ngày rảnh: 5 W x 24 giờ = 0,12 kWh, 375 đồng.
            self.assertEqual(dien_nang.diary_sentence(db, TODAY - timedelta(days=1), NOW, False, env={}),
                             "Mình tốn khoảng 0,12 kWh, chừng 380 đồng tiền điện.")
            self.assertIsNone(dien_nang.diary_sentence(db, TODAY - timedelta(days=2), NOW, False, env={}))

    def test_sentence_goes_right_after_the_busy_sentence(self):
        add_samples(dien_nang.day_start(TODAY), NOW, 10)
        view = {"day": TODAY, "is_today": True, "live": {"busy_max": 39},
                "lines": ["Có 3 lượt xem trang.", "Lúc bận nhất mình dùng 39% sức.", "Chủ đăng bài mới: A."]}
        with contextlib.closing(open_db()) as db:
            dien_nang.add_to_diary(view, db, NOW, env={})
            self.assertEqual(view["lines"][2], "Hôm nay mình tốn khoảng 0,13 kWh, chừng 420 đồng tiền điện.")
            view = {"day": TODAY, "is_today": True, "live": {}, "lines": ["Có 3 lượt xem trang."]}
            dien_nang.add_to_diary(view, db, NOW, env={})
            self.assertEqual(len(view["lines"]), 2)
            view = {"day": TODAY - timedelta(days=5), "is_today": False, "live": {}, "lines": []}
            dien_nang.add_to_diary(view, db, NOW, env={})
            self.assertEqual(view["lines"], [])  # Ngày chưa ghi: không có câu nào.

    def test_diary_page_and_its_plain_text_have_the_sentence(self):
        now = time.time()
        add_samples(now - 3600, now + SLOT, 4)
        html = self.client.get("/nhat-ky-may").get_data(as_text=True)
        self.assertRegex(html, r"Hôm nay mình tốn (khoảng|chưa tới) [0-9,]+ kWh, chừng [0-9.]+ đồng tiền điện\.")
        text = self.client.get("/nhat-ky-may", headers=CURL).get_data(as_text=True)
        self.assertIn("tiền điện", re.sub(r"\s+", " ", text))
        day = self.client.get(f"/ngay/{site.today_vn().isoformat()}").get_data(as_text=True)
        self.assertIn("tiền điện.", day)


class CommandLine(SiteTestCase):
    def tearDown(self):
        run_sql("DELETE FROM dien_nang_mau")

    def run_main(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"SITE_DB_PATH": str(site.DB_PATH)}), \
                mock.patch("dotenv.load_dotenv"), contextlib.redirect_stdout(out):
            os.environ.pop("DIEN_BAC", None)
            code = dien_nang.main()
        return code, out.getvalue()

    def test_prints_the_current_estimate_and_writes_nothing(self):
        run_sql("DELETE FROM dien_nang_mau")
        code, text = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("Chưa có số liệu", text)
        add_samples(time.time() - 2 * 3600, time.time(), 6)
        before = run_sql("SELECT COUNT(*), SUM(busy) FROM dien_nang_mau")
        code, text = self.run_main()
        self.assertEqual(code, 0)
        for part in ("Tiền điện của Mac Mini (ước tính)", "Hôm nay tới giờ", "Dự kiến cả tháng", "kWh", "đồng",
                     "bậc 3/5", "2892/QĐ-BCT", "DIEN_BAC", "0,6187 kg/kWh"):
            self.assertIn(part, text)
        self.assertNotIn("\u2014", text)
        self.assertEqual(run_sql("SELECT COUNT(*), SUM(busy) FROM dien_nang_mau"), before)

    def test_missing_database(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"SITE_DB_PATH": str(site.DB_PATH) + ".khong-co"}), \
                mock.patch("dotenv.load_dotenv"), contextlib.redirect_stdout(out):
            self.assertEqual(dien_nang.main(), 1)
        self.assertIn("Không thấy cơ sở dữ liệu", out.getvalue())


class NoLongDash(unittest.TestCase):
    def test_new_files_have_no_long_dash(self):
        for name in ("dien_nang.py", "templates/_dien_nang.html", "frontend/styles/pages/dien-nang.css"):
            path = site.BASE_DIR / name
            self.assertNotIn("\u2014", path.read_text(encoding="utf-8"), name)
