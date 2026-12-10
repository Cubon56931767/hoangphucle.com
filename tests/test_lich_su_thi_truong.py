"""Kiểm thử lưu số toàn thị trường mỗi phiên (lich_su_thi_truong.py): bản lưu, ghi và đọc, lịch ghi, bù phiên cũ,
địa chỉ /thi-truong/lich-su.json. Không gọi mạng: mọi hàm lấy số đều được thay."""
import io
import json
import os
import sqlite3
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from unittest import mock

from test_app import SiteTestCase, run_sql, site  # noqa: F401 (đặt biến môi trường kiểm thử trước khi nạp app)

import co_phieu
import lich_su_thi_truong as ls

TZ = ls.TIMEZONE
MONDAY = date(2026, 11, 16)
BREADTH_KEYS = {"up", "down", "flat", "ceil", "bottom", "total", "value"}
SECTOR_KEYS = {"name", "change", "value", "net", "up", "down", "count"}


def price(code, floor, pct, value, close=10.0, ceil=10.7, bottom=9.3):
    return {"code": code, "floor": floor, "pctChange": pct, "nmValue": value, "close": close,
            "ceilingPrice": ceil, "floorPrice": bottom}


def market(day="2026-11-16"):
    rows = [price(f"A{i:02d}", "HOSE", 1.0, 1e9) for i in range(60)]
    rows += [price(f"B{i:02d}", "HOSE", -2.0, 3e9) for i in range(50)]
    rows += [price("CTR", "HNX", 6.9, 2e9, close=10.7), price("SAN", "UPCOM", -7.0, 1e9, close=9.3),
             price("NGU", "HOSE", 0.0, 0.0)]
    flows = [{"code": "A00", "floor": "HOSE", "netVal": 5e10}, {"code": "B00", "floor": "HOSE", "netVal": -8e10},
             {"code": "CTR", "floor": "HNX", "netVal": 1e9}, {"code": "A01", "floor": "HOSE", "netVal": 0.0},
             {"code": "SAN", "floor": "UPCOM", "netVal": 0.0}]
    return co_phieu.parse_market({"data": rows}, {"data": flows}, day)


SECTORS = [("Ngân hàng", ["A00", "A01", "B00"]), ("Hoá chất", ["CTR", "SAN"]), ("Trống", ["ZZZ"])]


def calendar(days):
    """Lịch phiên giả: mỗi ngày một giá VN-Index tăng dần."""
    return [(day, 1700.0 + index) for index, day in enumerate(days)]


def weekdays(start, count):
    found, day = [], start
    while len(found) < count:
        if day.weekday() < 5:
            found.append(day)
        day += timedelta(days=1)
    return found


def vn(day, hour, minute):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)


def memory_db():
    db = sqlite3.connect(":memory:")
    ls.ensure_table(db)
    return db


class NetworkGuard(unittest.TestCase):
    """Bật phần thị trường cho riêng các bài này, và chặn mọi lần gọi mạng thật lỡ lọt qua."""

    def setUp(self):
        for patcher in (mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}),
                        mock.patch.object(co_phieu, "_get_json", side_effect=AssertionError("gọi mạng thật")),
                        mock.patch.object(ls.log, "disabled", True)):  # Lỗi giả trong bài kiểm thử: không in ra.
            patcher.start()
            self.addCleanup(patcher.stop)


class SnapshotTests(unittest.TestCase):
    def test_shape_matches_schema_exactly(self):
        index = {"VNINDEX": {"close": 1740.73, "pct": -0.12}}
        data = ls.snapshot(market(), SECTORS, index)
        self.assertEqual(set(data), {"breadth", "sectors", "foreign", "index"})
        self.assertEqual(set(data["breadth"]), {"HOSE", "HNX", "UPCOM"})
        for floor, row in data["breadth"].items():
            self.assertEqual(set(row), BREADTH_KEYS, floor)
            self.assertTrue(all(isinstance(value, (int, float)) for value in row.values()))
        self.assertEqual(data["breadth"]["HOSE"], {"up": 60, "down": 50, "flat": 0, "ceil": 0, "bottom": 0,
                                                    "total": 110, "value": 60e9 + 150e9})
        self.assertEqual((data["breadth"]["HNX"]["ceil"], data["breadth"]["UPCOM"]["bottom"]), (1, 1))
        for group in data["sectors"]:
            self.assertEqual(set(group), SECTOR_KEYS)
        self.assertEqual([group["name"] for group in data["sectors"]], ["Hoá chất", "Ngân hàng"])
        bank = data["sectors"][1]
        self.assertAlmostEqual(bank["change"], (1 * 1e9 * 2 - 2 * 3e9) / 5e9)
        self.assertEqual((bank["value"], bank["net"], bank["up"], bank["down"], bank["count"]), (5e9, -3e10, 2, 1, 3))
        self.assertEqual(set(data["foreign"]), {"totals", "codes"})
        self.assertEqual(data["foreign"]["totals"], {"HOSE": -3e10, "HNX": 1e9, "UPCOM": 0.0})
        self.assertEqual(data["foreign"]["codes"], {"A00": 5e10, "B00": -8e10, "CTR": 1e9})  # Chỉ mã có ròng khác 0.
        self.assertEqual(data["index"], index)
        json.dumps(data, allow_nan=False)  # Toàn số thật, ghi được thành JSON.

    def test_index_omitted_when_missing_and_empty_market_gives_none(self):
        self.assertNotIn("index", ls.snapshot(market(), SECTORS))
        self.assertIsNone(ls.snapshot(None, SECTORS))
        quiet = co_phieu.parse_market({"data": [price(f"Q{i:03d}", "HOSE", 0.0, 0.0) for i in range(120)]}, {}, "2026-11-16")
        self.assertIsNone(ls.snapshot(quiet, SECTORS))

    def test_same_numbers_as_market_page(self):
        data, view = ls.snapshot(market(), SECTORS), co_phieu.market_view(market(), SECTORS)
        self.assertEqual([(b["floor"], b["up"], b["down"], b["total"]) for b in view["breadth"]],
                         [(floor, row["up"], row["down"], row["total"]) for floor, row in data["breadth"].items()])
        self.assertEqual([(g["name"], g["change"], g["net"]) for g in view["sectors"]],
                         [(g["name"], g["change"], g["net"]) for g in data["sectors"]])

    def test_index_from_calendar(self):
        days = [date(2026, 11, 12), date(2026, 11, 13), date(2026, 11, 16)]
        cal = [(days[0], 1700.0), (days[1], 1734.75), (days[2], 1734.93)]
        found = ls.index_on(cal, days[2])["VNINDEX"]
        self.assertEqual(found["close"], 1734.93)
        self.assertAlmostEqual(found["pct"], (1734.93 - 1734.75) / 1734.75 * 100)
        self.assertIsNone(ls.index_on(cal, days[0]))  # Không có phiên trước để so.
        self.assertIsNone(ls.index_on(cal, date(2026, 11, 14)))
        self.assertIsNone(ls.index_on(None, days[2]))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = memory_db()
        self.data = ls.snapshot(market(), SECTORS)

    def test_round_trip_oldest_first_and_upsert(self):
        ls.record(self.db, "2026-11-16", self.data)
        ls.record(self.db, "2026-11-13", self.data)
        changed = dict(self.data, index={"VNINDEX": {"close": 1.0, "pct": 2.0}})
        ls.record(self.db, "2026-11-16", changed)
        found = ls.load(self.db)
        self.assertEqual([day for day, _ in found], [date(2026, 11, 13), date(2026, 11, 16)])
        self.assertEqual(found[0][1], json.loads(json.dumps(self.data)))
        self.assertEqual(found[1][1]["index"], {"VNINDEX": {"close": 1.0, "pct": 2.0}})
        self.assertEqual(self.db.execute("SELECT count(*) FROM thi_truong_ngay").fetchone()[0], 2)
        self.assertEqual([day for day, _ in ls.load(self.db, 1)], [date(2026, 11, 16)])
        text = self.db.execute("SELECT data FROM thi_truong_ngay WHERE day = '2026-11-13'").fetchone()[0]
        self.assertIn("Ngân hàng", text)  # ensure_ascii=False: chữ Việt giữ nguyên.

    def test_bad_rows_skipped_and_bad_input_refused(self):
        ls.record(self.db, "2026-11-16", self.data)
        self.db.execute("INSERT INTO thi_truong_ngay VALUES ('2026-11-13', 'x', '{hỏng')")
        self.db.execute("INSERT INTO thi_truong_ngay VALUES ('2026-11-12', 'x', '[1, 2]')")
        self.db.execute("INSERT INTO thi_truong_ngay VALUES ('ngay-la', 'x', '{}')")
        self.assertEqual([day for day, _ in ls.load(self.db)], [date(2026, 11, 16)])
        for day, data in (("16/11/2026", self.data), ("2026-02-30", self.data), ("2026-11-16", {}),
                          ("2026-11-16", None)):
            with self.assertRaises(ValueError):
                ls.record(self.db, day, data)

    def test_record_is_atomic(self):
        ls.record(self.db, "2026-11-16", self.data)
        with self.assertRaises(ValueError):
            ls.record(self.db, "2026-11-16", dict(self.data, index=float("nan")))
        self.assertNotIn("index", ls.load(self.db)[0][1])  # Bản cũ còn nguyên.

    def test_days_param(self):
        self.assertEqual([ls.days_param(text) for text in (None, "", "abc", "-5", "0", "30", "999", "1e3", "99999")],
                         [60, 60, 60, 60, 1, 30, 250, 60, 60])


class DuePassTests(unittest.TestCase):
    def test_schedule(self):
        saved_1516 = vn(MONDAY, 15, 16)
        saved_1546 = vn(MONDAY, 15, 46)
        cases = [
            (vn(MONDAY, 14, 59), None, None),
            (vn(MONDAY, 15, 14), None, None),
            (vn(MONDAY, 15, 15), None, 1),
            (vn(MONDAY, 15, 30), saved_1516, None),
            (vn(MONDAY, 15, 45), saved_1516, 2),
            (vn(MONDAY, 15, 50), saved_1546, None),
            (vn(MONDAY, 20, 0), None, 2),  # Khởi động lại buổi tối, chưa có phiên hôm nay.
            (vn(date(2026, 11, 21), 16, 0), None, None),  # Thứ Bảy.
            (vn(date(2026, 11, 22), 16, 0), None, None),  # Chủ Nhật.
        ]
        for now, saved, expected in cases:
            self.assertEqual(ls.due_pass(now, saved), expected, (now, saved))


class Clock:
    def __init__(self, start=1000.0):
        self.now = start
        self.waits = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


class LoopTests(NetworkGuard):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(os.path.dirname(site.DB_PATH), "lich-su-loop.db")
        db = sqlite3.connect(self.path)
        ls.ensure_table(db)
        db.execute("DELETE FROM thi_truong_ngay")
        db.commit()
        db.close()
        self.latest = MONDAY.isoformat()
        self.calls = {"latest": 0, "day": [], "calendar": 0}
        self.clock = Clock()
        self.state = ls.State()
        self.state.backfill_at = float("inf")  # Riêng phần bù phiên cũ có bài kiểm thử khác.
        days = weekdays(date(2026, 11, 2), 11)  # 2/11 tới 16/11

        def latest():
            self.calls["latest"] += 1
            return self.latest

        def fetch_day(day):
            self.calls["day"].append(day)
            return market(day)

        def fetch_calendar(_days):
            self.calls["calendar"] += 1
            return calendar(days)

        for name, fake in (("fetch_latest_day", latest), ("fetch_day", fetch_day),
                           ("fetch_calendar", fetch_calendar), ("fetch_sectors", lambda: SECTORS)):
            patcher = mock.patch.object(ls, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tick(self, now):
        return ls.tick(self.state, self.path, now=now, clock=self.clock)

    def rows(self):
        db = sqlite3.connect(self.path)
        try:
            return {day: (saved, json.loads(data)) for day, saved, data in db.execute("SELECT * FROM thi_truong_ngay")}
        finally:
            db.close()

    def test_weekday_after_close_records_twice_then_stops(self):
        self.assertIsNone(self.tick(vn(MONDAY, 15, 0)))
        self.assertEqual(self.calls["latest"], 0)
        self.assertEqual(self.tick(vn(MONDAY, 15, 16)), ls.SAVED)
        saved, data = self.rows()["2026-11-16"]
        self.assertEqual(saved, "2026-11-16T08:16:00+00:00")
        self.assertEqual(data["index"]["VNINDEX"]["close"], 1710.0)
        self.assertIsNone(self.tick(vn(MONDAY, 15, 30)))
        self.assertEqual(self.tick(vn(MONDAY, 15, 46)), ls.SAVED)
        self.assertEqual(self.rows()["2026-11-16"][0], "2026-11-16T08:46:00+00:00")
        for minute in (47, 50, 59):
            self.assertIsNone(self.tick(vn(MONDAY, 15, minute)))
        self.assertEqual(self.calls["day"], ["2026-11-16", "2026-11-16"])

    def test_weekend_records_nothing(self):
        self.latest = "2026-11-20"
        for day in (date(2026, 11, 21), date(2026, 11, 22)):
            for hour in (10, 15, 16, 21):
                self.assertIsNone(self.tick(vn(day, hour, 20)))
        self.assertEqual((self.calls["latest"], self.calls["day"], self.rows()), (0, [], {}))

    def test_holiday_never_records_under_today(self):
        tuesday = MONDAY + timedelta(days=1)
        db = sqlite3.connect(self.path)
        ls.record(db, "2026-11-16", ls.snapshot(market(), SECTORS))
        db.close()
        self.assertEqual(self.tick(vn(tuesday, 15, 20)), ls.NO_SESSION)
        self.assertIsNone(self.tick(vn(tuesday, 15, 25)))  # Đã biết hôm nay nghỉ: không hỏi lại mỗi phút.
        self.assertEqual(self.tick(vn(tuesday, 15, 50)), ls.NO_SESSION)
        self.assertIsNone(self.tick(vn(tuesday, 16, 30)))
        self.assertEqual(self.calls["latest"], 2)
        self.assertEqual(self.calls["day"], [])
        self.assertEqual(set(self.rows()), {"2026-11-16"})

    def test_holiday_fills_missing_previous_session_under_its_own_day(self):
        tuesday = MONDAY + timedelta(days=1)
        self.assertEqual(self.tick(vn(tuesday, 15, 20)), ls.OTHER_DAY)
        self.assertEqual(set(self.rows()), {"2026-11-16"})
        self.assertEqual(self.calls["day"], ["2026-11-16"])

    def test_startup_catch_up_after_close(self):
        self.assertEqual(self.tick(vn(MONDAY, 20, 5)), ls.SAVED)
        self.assertIsNone(self.tick(vn(MONDAY, 20, 6)))
        self.assertEqual(self.calls["latest"], 1)
        # Máy khởi động lại lần nữa: đã có bản ghi sau 15:45 nên không ghi lại.
        self.state = ls.State()
        self.state.backfill_at = float("inf")
        self.assertIsNone(self.tick(vn(MONDAY, 21, 0)))
        self.assertEqual(self.calls["latest"], 1)
        self.assertIn((MONDAY, 2), self.state.done)

    def test_startup_between_passes_waits_for_second(self):
        db = sqlite3.connect(self.path)
        ls.record(db, "2026-11-16", ls.snapshot(market(), SECTORS), vn(MONDAY, 15, 16))
        db.close()
        self.assertIsNone(self.tick(vn(MONDAY, 15, 30)))
        self.assertEqual(self.calls["latest"], 0)
        self.assertEqual(self.tick(vn(MONDAY, 15, 45)), ls.SAVED)

    def test_failure_retries_later_with_backoff(self):
        ls.fetch_day.side_effect = lambda day: None
        self.assertEqual(self.tick(vn(MONDAY, 15, 16)), ls.FAILED)
        self.clock.now += ls.RETRY_SECONDS - 1
        self.assertIsNone(self.tick(vn(MONDAY, 15, 21)))
        self.assertEqual(self.calls["latest"], 1)
        self.clock.now += 1
        self.assertEqual(self.tick(vn(MONDAY, 15, 22)), ls.FAILED)
        self.assertEqual(self.state.retry_at - self.clock.now, ls.RETRY_SECONDS * 2)
        ls.fetch_day.side_effect = lambda day: market(day)
        self.clock.now += ls.RETRY_SECONDS * 2
        self.assertEqual(self.tick(vn(MONDAY, 15, 32)), ls.SAVED)
        self.assertEqual(self.state.fails, 0)

    def test_index_missing_still_records(self):
        ls.fetch_calendar.side_effect = TimeoutError
        self.assertEqual(self.tick(vn(MONDAY, 15, 16)), ls.SAVED)
        self.assertNotIn("index", self.rows()["2026-11-16"][1])

    def test_no_sectors_or_odd_day_does_not_record(self):
        ls.fetch_sectors.side_effect = lambda: None
        self.assertEqual(self.tick(vn(MONDAY, 15, 16)), ls.FAILED)
        ls.fetch_sectors.side_effect = lambda: SECTORS
        self.latest = "2026-11-17"  # Ngày sau hôm nay: lạ, không ghi.
        self.clock.now += ls.RETRY_MAX
        self.assertEqual(self.tick(vn(MONDAY, 15, 30)), ls.FAILED)
        self.assertEqual(self.rows(), {})

    def test_market_disabled_does_nothing(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}):
            self.assertIsNone(self.tick(vn(MONDAY, 15, 16)))
        self.assertEqual(self.calls["latest"], 0)

    def test_connection_closed_every_tick(self):
        opened = []
        real_connect = sqlite3.connect

        def tracking(*args, **kwargs):
            opened.append(real_connect(*args, **kwargs))
            return opened[-1]

        ls.fetch_day.side_effect = TimeoutError  # Lỗi mạng: tính là một lần lỗi, chờ rồi thử lại.
        with mock.patch.object(ls.sqlite3, "connect", side_effect=tracking):
            self.assertEqual(self.tick(vn(MONDAY, 15, 16)), ls.FAILED)
            self.assertGreater(self.state.retry_at, self.clock.now)
            self.state.backfill_at = 0
            with mock.patch.object(ls, "backfill", side_effect=RuntimeError("hỏng")):
                with self.assertRaises(RuntimeError):  # loop() bắt lỗi này; kết nối vẫn phải đóng.
                    self.tick(vn(MONDAY, 10, 0))
            ls.fetch_day.side_effect = market
            self.clock.now = self.state.retry_at
            self.assertEqual(self.tick(vn(MONDAY, 15, 30)), ls.SAVED)
        self.assertEqual(len(opened), 3)
        for db in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")

    def test_loop_survives_errors_and_respects_switch(self):
        class Stop(Exception):
            pass

        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) >= 3:
                raise Stop

        with mock.patch.object(ls, "tick", side_effect=[RuntimeError("hỏng"), ValueError("lạ"), None]) as tick, \
                mock.patch.object(ls.log, "disabled", False), self.assertLogs("site.lich_su_thi_truong", "WARNING") as logs:
            with self.assertRaises(Stop):
                ls.loop(self.path, sleep=sleep)
        self.assertEqual((tick.call_count, sleeps), (3, [ls.CHECK_SECONDS] * 3))
        self.assertEqual(len(logs.output), 2)
        sleeps.clear()
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}), mock.patch.object(ls, "tick") as tick:
            with self.assertRaises(Stop):
                ls.loop(self.path, sleep=sleep)
        tick.assert_not_called()


class BackfillTests(NetworkGuard):
    def setUp(self):
        super().setUp()
        self.db = memory_db()
        self.days = weekdays(date(2026, 11, 2), 11)  # 2/11 tới 16/11 (hôm nay, phiên đang diễn ra)
        self.fetched = []
        self.clock = Clock()
        self.fail = set()

        def fetch_day(day):
            self.fetched.append(day)
            self.clock.now += 0.4  # Mỗi phiên lấy mất một chút.
            return None if day in self.fail else market(day)

        for name, fake in (("fetch_day", fetch_day), ("fetch_sectors", lambda: SECTORS)):
            patcher = mock.patch.object(ls, name, side_effect=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_backfill(self, sessions=90, **options):
        options.setdefault("calendar", calendar(self.days))
        return ls.backfill(self.db, sessions, now=vn(MONDAY, 10, 0), sleep=self.clock.sleep, clock=self.clock,
                           **options)

    def test_skips_stored_days_and_today_newest_first(self):
        data = ls.snapshot(market(), SECTORS)
        for day in ("2026-11-13", "2026-11-05"):
            ls.record(self.db, day, data)
        result = self.run_backfill(5)  # 5 phiên trước hôm nay: 9, 10, 11, 12, 13/11
        self.assertEqual(self.fetched, ["2026-11-12", "2026-11-11", "2026-11-10", "2026-11-09"])
        self.assertEqual((result["missing"], len(result["saved"]), result["failed"], result["stopped"]), (4, 4, [], ""))
        stored = dict(ls.load(self.db))
        self.assertNotIn(MONDAY, stored)
        self.assertEqual(stored[date(2026, 11, 12)]["index"]["VNINDEX"]["close"], 1700.0 + self.days.index(date(2026, 11, 12)))
        self.fetched.clear()
        again = self.run_backfill(5)
        self.assertEqual((self.fetched, again["missing"], again["saved"]), ([], 0, []))

    def test_pacing_one_session_per_three_seconds(self):
        self.run_backfill(6)
        self.assertEqual(len(self.fetched), 6)
        self.assertEqual(len(self.clock.waits), 5)
        for wait in self.clock.waits:
            self.assertAlmostEqual(wait, ls.PACE_SECONDS - 0.4)

    def test_resumable_and_stops_after_failures_in_a_row(self):
        self.fail = {"2026-11-12", "2026-11-11", "2026-11-10"}
        result = self.run_backfill(8)
        self.assertEqual(self.fetched, ["2026-11-13", "2026-11-12", "2026-11-11", "2026-11-10"])
        self.assertTrue(result["stopped"])
        self.assertEqual(len(result["failed"]), 3)
        self.fail = set()
        self.fetched.clear()
        result = self.run_backfill(8)
        self.assertEqual(self.fetched, ["2026-11-12", "2026-11-11", "2026-11-10", "2026-11-09", "2026-11-06",
                                        "2026-11-05", "2026-11-04"])
        self.assertEqual(len(ls.load(self.db)), 8)

    def test_limit_skip_and_switches(self):
        result = self.run_backfill(5, limit=1, skip={date(2026, 11, 13)})
        self.assertEqual((self.fetched, result["missing"]), (["2026-11-12"], 5))
        ls.fetch_sectors.side_effect = lambda: None
        self.assertEqual(self.run_backfill(5)["stopped"], "chưa lấy được nhóm ngành")
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}):
            self.assertIsNone(self.run_backfill(5))
        with mock.patch.object(ls, "fetch_calendar", return_value=None):
            self.assertIsNone(ls.backfill(self.db, 5, now=vn(MONDAY, 10, 0), sleep=self.clock.sleep, clock=self.clock))
        self.assertEqual(self.fetched, ["2026-11-12"])

    def test_calendar_window_and_cap(self):
        asked = []

        def fetch_calendar(days):
            asked.append(days)
            return calendar(self.days)

        with mock.patch.object(ls, "fetch_calendar", side_effect=fetch_calendar):
            ls.backfill(self.db, 10_000, limit=0, now=vn(MONDAY, 10, 0))
        self.assertEqual(asked, [ls.calendar_days(ls.MAX_SESSIONS)])
        self.assertGreaterEqual(ls.calendar_days(90) * 5 / 7, 90 + 10)  # Đủ cả Tết và một phiên trước đó.

    def test_loop_backfills_slowly_in_background(self):
        path = os.path.join(os.path.dirname(site.DB_PATH), "lich-su-bu.db")
        db = sqlite3.connect(path)
        ls.ensure_table(db)
        db.execute("DELETE FROM thi_truong_ngay")
        db.commit()
        db.close()
        state, saturday = ls.State(), date(2026, 11, 21)
        self.days = weekdays(date(2026, 11, 2), 15)  # tới thứ Sáu 20/11
        with mock.patch.object(ls, "fetch_calendar", return_value=calendar(self.days)) as fetch_calendar:
            self.assertEqual(ls.tick(state, path, now=vn(saturday, 9, 0), clock=self.clock), "backfill")
            self.assertIsNone(ls.tick(state, path, now=vn(saturday, 9, 1), clock=self.clock))
            self.clock.now += ls.BACKFILL_EVERY
            self.fail = {"2026-11-19"}
            self.assertEqual(ls.tick(state, path, now=vn(saturday, 9, 16), clock=self.clock), "backfill")
            self.clock.now += ls.BACKFILL_EVERY
            self.fail = set()
            self.assertEqual(ls.tick(state, path, now=vn(saturday, 9, 31), clock=self.clock), "backfill")
            self.assertEqual(fetch_calendar.call_count, 1)  # Lịch phiên giữ trong ngày, không xin lại mỗi lần.
        # Phiên 19/11 lỗi thì để sau, bù tiếp phiên cũ hơn.
        self.assertEqual(self.fetched, ["2026-11-20", "2026-11-19", "2026-11-18"])
        db = sqlite3.connect(path)
        try:
            self.assertEqual({day for day, in db.execute("SELECT day FROM thi_truong_ngay")}, {"2026-11-20", "2026-11-18"})
        finally:
            db.close()


class CommandTests(NetworkGuard):
    def test_usage_and_switch(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(ls.main([]), 2)
            self.assertEqual(ls.main(["bu", "nhieu"]), 2)
            with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}):
                self.assertEqual(ls.main(["bu", "5"]), 1)
        self.assertIn("Cách dùng", out.getvalue())

    def test_backfill_command(self):
        path = os.path.join(os.path.dirname(site.DB_PATH), "lich-su-lenh.db")
        if os.path.exists(path):
            os.remove(path)
        days = weekdays(date(2026, 11, 2), 11)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"SITE_DB_PATH": path}), \
                mock.patch.object(ls, "fetch_calendar", return_value=calendar(days)), \
                mock.patch.object(ls, "fetch_day", side_effect=market), \
                mock.patch.object(ls, "fetch_sectors", return_value=SECTORS), \
                mock.patch.object(ls, "PACE_SECONDS", 0), redirect_stdout(out):
            self.assertEqual(ls.main(["bu", "3"]), 0)
            self.assertEqual(ls.main(["bu", "3"]), 0)
        text = out.getvalue()
        self.assertIn("Thiếu 3 phiên: đã lưu 3", text)
        self.assertIn("Đã có đủ 3 phiên gần nhất", text)
        self.assertNotIn(chr(0x2014), text)  # Không có dấu gạch dài.


class EndpointTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM thi_truong_ngay")
        self.addCleanup(run_sql, "DELETE FROM thi_truong_ngay")
        db = sqlite3.connect(site.DB_PATH)
        try:
            for day in ("2026-11-12", "2026-11-16", "2026-11-13"):
                ls.record(db, day, ls.snapshot(market(day), SECTORS, {"VNINDEX": {"close": 1740.73, "pct": -0.12}}))
        finally:
            db.close()

    def test_returns_stored_days_oldest_first(self):
        response = self.client.get("/thi-truong/lich-su.json?ngay=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=300")
        days = response.get_json()["days"]
        self.assertEqual([item["day"] for item in days], ["2026-11-13", "2026-11-16"])
        self.assertEqual(set(days[0]), {"day", "breadth", "sectors", "foreign", "index"})
        self.assertEqual(days[0]["breadth"]["HOSE"]["up"], 60)
        self.assertEqual(days[0]["foreign"]["codes"]["B00"], -8e10)

    def test_default_and_new_rows_show_up(self):
        self.assertEqual(len(self.client.get("/thi-truong/lich-su.json?ngay=abc").get_json()["days"]), 3)
        db = sqlite3.connect(site.DB_PATH)
        try:
            ls.record(db, "2026-11-17", ls.snapshot(market(), SECTORS))
        finally:
            db.close()
        days = self.client.get("/thi-truong/lich-su.json").get_json()["days"]
        self.assertEqual(days[-1]["day"], "2026-11-17")
        self.assertNotIn("index", days[-1])

    def test_empty_table(self):
        run_sql("DELETE FROM thi_truong_ngay")
        self.assertEqual(self.client.get("/thi-truong/lich-su.json?ngay=250").get_json(), {"days": []})


if __name__ == "__main__":
    unittest.main()
