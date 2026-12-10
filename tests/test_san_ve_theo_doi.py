"""Săn vé máy bay riêng (san_ve_theo_doi.py): đọc lệnh /sanve gõ tay, lưu và sửa theo dõi, vòng kiểm giá ở nền (dàn
đều, không báo trùng, báo lại, tự dừng khi qua ngày), nút bấm trên Telegram chỉ nhận từ chủ trang, trang /admin/san-ve
và mục vé trong bản tin sáng.

san_ve.py và san_bay.py do phần khác viết, ở đây thay bằng bản giả qua sys.modules. Không gọi mạng hay Telegram thật."""
import sqlite3
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import bangtin
import san_ve_theo_doi as sv
import telegram
from test_app import SiteTestCase, run_sql, site
import dich_vu
import viec_nen

OWNER = "123456"
NOW = datetime(2026, 11, 16, 1, 0, tzinfo=timezone.utc)  # 8:00 sáng 16/11/2026 giờ Việt Nam.
TODAY = date(2026, 11, 16)
LINK = "https://www.aviasales.com/search/HAN2212PQC1?marker=thu"

CITIES = {"HAN": "Hà Nội", "SGN": "TP. Hồ Chí Minh", "DAD": "Đà Nẵng", "PQC": "Phú Quốc", "CXR": "Nha Trang",
          "HUI": "Huế", "DLI": "Đà Lạt", "VCA": "Cần Thơ", "BKK": "Bangkok"}
NAMES = {"ha noi": "HAN", "hanoi": "HAN", "hn": "HAN", "tphcm": "SGN", "tp hcm": "SGN", "hcm": "SGN", "sai gon": "SGN",
         "saigon": "SGN", "ho chi minh": "SGN", "da nang": "DAD", "danang": "DAD", "phu quoc": "PQC",
         "nha trang": "CXR", "hue": "HUI", "da lat": "DLI", "can tho": "VCA", "bangkok": "BKK"}


def fake_bay():
    module = types.ModuleType("san_bay")

    def ma_san_bay(text):
        text = sv.fold(text).strip()
        return text.upper() if text.upper() in CITIES else NAMES.get(text)

    module.ma_san_bay = ma_san_bay
    module.ten = lambda code: f"{CITIES[code]} ({code})" if code in CITIES else code
    module.thanh_pho = lambda code: CITIES.get(code, code)
    module.hang_bay = lambda code: {"VJ": "Vietjet Air", "VN": "Vietnam Airlines", "QH": "Bamboo Airways"}.get(code, code)
    module.VIET_NAM = ["HAN", "SGN", "DAD", "PQC", "CXR", "HUI", "DLI", "VCA"]
    return module


def offer(depart="2026-12-22", price=1_450_000, ret=None, airline="VJ", transfers=0, origin="HAN", destination="PQC"):
    return {"origin": origin, "destination": destination, "depart": depart, "return": ret, "price": price,
            "currency": "VND", "airline": airline, "airline_name": "", "flight_number": "321", "transfers": transfers,
            "duration_min": 125, "found_at": "2026-11-16T00:00:00+00:00", "link": "/search/HAN2212PQC1",
            "source": "thu"}


class FakeEngine:
    """Bản giả của san_ve.py theo đúng giao diện đã hẹn."""

    def __init__(self, offers=(), on=True, deal=True, level="rat-tot", reason="Rẻ hơn 18% so với giá thường gặp."):
        self.offers, self.on, self.deal, self.level, self.reason = list(offers), on, deal, level, reason
        self.calls, self.scored, self.popular, self.link = [], [], [], LINK

    def enabled(self):
        return self.on

    def cheapest(self, origin, destination, depart_from, depart_to, return_from=None, return_to=None,
                 max_transfers=None, limit=20):
        self.calls.append({"origin": origin, "destination": destination, "depart_from": depart_from,
                           "depart_to": depart_to, "return_from": return_from, "return_to": return_to,
                           "max_transfers": max_transfers, "limit": limit})
        return [dict(item) if isinstance(item, dict) else item for item in self.offers]

    def popular_from(self, origin, month=None, limit=30):
        return [dict(item) if isinstance(item, dict) else item for item in self.popular]

    def score(self, offers, history, max_price=None):
        self.scored.append((list(offers), list(history), max_price))
        if not offers:
            return {"best": None, "is_deal": False, "level": "khong-co", "reason": "Chưa có giá.", "median": None,
                    "drop_pct": None}
        return {"best": offers[0], "is_deal": self.deal, "level": self.level if self.deal else "binh-thuong",
                "reason": self.reason, "median": 1_800_000, "drop_pct": 18.0}

    def booking_link(self, item):
        return self.link


class Case(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.engine = FakeEngine([offer()])
        patcher = mock.patch.dict(sys.modules, {"san_ve": self.engine, "san_bay": fake_bay()})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clear()
        self.addCleanup(self.clear)

    def clear(self):
        run_sql("DELETE FROM ve_theo_doi")
        run_sql("DELETE FROM ve_gia")

    def db(self):
        db = sqlite3.connect(site.DB_PATH, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def add(self, db=None, **changes):
        watch = {"origin": "HAN", "destination": "PQC", "date_from": "2026-12-20", "date_to": "2026-12-31",
                 "return_from": None, "return_to": None, "max_price": 2_000_000, "max_transfers": None, "note": ""}
        watch.update(changes)
        return sv.create(db or self.db(), watch, changes.pop("now", NOW))

    def row(self, watch_id):
        return sv.get(self.db(), watch_id)

    def command(self, text, now=NOW):
        return bangtin.handle(self.db(), text, now=now, commands=viec_nen.owner_commands())


# --- Đọc lệnh gõ tay ---


class ParseTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(sys.modules, {"san_bay": fake_bay()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def parsed(self, text, today=TODAY):
        watch, error = sv.parse_watch(text, today)
        self.assertIsNone(error, text)
        return (watch["origin"], watch["destination"], watch["date_from"], watch["date_to"], watch["return_from"],
                watch["return_to"], watch["max_price"], watch["max_transfers"])

    def test_examples_in_the_help(self):
        self.assertEqual(self.parsed("HAN SGN 12/2026 1tr5"),
                         ("HAN", "SGN", "2026-12-01", "2026-12-31", None, None, 1_500_000, None))
        self.assertEqual(self.parsed("ha noi - phu quoc 20/12-31/12 2tr"),
                         ("HAN", "PQC", "2026-12-20", "2026-12-31", None, None, 2_000_000, None))
        self.assertEqual(self.parsed("ha noi - phu quoc 20/12-31/12 ve 2/1-5/1 3tr"),
                         ("HAN", "PQC", "2026-12-20", "2026-12-31", "2027-01-02", "2027-01-05", 3_000_000, None))

    def test_many_ways_to_write_it(self):
        cases = [
            ("Hà Nội đi Phú Quốc 20/12 - 31/12 về 2/1 - 5/1 dưới 3 triệu",
             ("HAN", "PQC", "2026-12-20", "2026-12-31", "2027-01-02", "2027-01-05", 3_000_000, None)),
            ("tphcm ra ha noi tháng 12 bay thẳng 1.500k", ("SGN", "HAN", "2026-12-01", "2026-12-31", None, None, 1_500_000, 0)),
            ("han-dad t1 1500000", ("HAN", "DAD", "2027-01-01", "2027-01-31", None, None, 1_500_000, None)),
            ("HAN SGN 12/2026", ("HAN", "SGN", "2026-12-01", "2026-12-31", None, None, None, None)),
            ("ha noi phu quoc 20-31/12 2tr", ("HAN", "PQC", "2026-12-20", "2026-12-31", None, None, 2_000_000, None)),
            ("từ hà nội tới đà nẵng 1/12 tối đa 2tr", ("HAN", "DAD", "2026-12-01", "2026-12-01", None, None, 2_000_000, None)),
            ("hanoi danang bay thang 20/12 2tr", ("HAN", "DAD", "2026-12-20", "2026-12-20", None, None, 2_000_000, 0)),
            ("ha noi da nang 20/12 bay thang 2tr", ("HAN", "DAD", "2026-12-20", "2026-12-20", None, None, 2_000_000, 0)),
            ("HAN SGN thẳng tháng 12 2tr", ("HAN", "SGN", "2026-12-01", "2026-12-31", None, None, 2_000_000, 0)),
            ("HAN SGN, 12/2026, 1tr5", ("HAN", "SGN", "2026-12-01", "2026-12-31", None, None, 1_500_000, None)),
            ("HAN SGN thang 12 2026 2tr", ("HAN", "SGN", "2026-12-01", "2026-12-31", None, None, 2_000_000, None)),
            ("HAN SGN 20/12 đến 31/12 2 triệu", ("HAN", "SGN", "2026-12-20", "2026-12-31", None, None, 2_000_000, None)),
            ("HAN SGN 2/1/2027 1tr250", ("HAN", "SGN", "2027-01-02", "2027-01-02", None, None, 1_250_000, None)),
            ("HAN BKK 5/1-10/1 ve 15/1 4tr", ("HAN", "BKK", "2027-01-05", "2027-01-10", "2027-01-15", "2027-01-15", 4_000_000, None)),
            ("Sài Gòn → Huế tháng 1 giá 900k", ("SGN", "HUI", "2027-01-01", "2027-01-31", None, None, 900_000, None)),
            ("hcm > hn 24/12-26/12 khứ hồi về 1/1-3/1 4,5tr",
             ("SGN", "HAN", "2026-12-24", "2026-12-26", "2027-01-01", "2027-01-03", 4_500_000, None)),
            ("HAN SGN 20/12/2026-5/1/2027", ("HAN", "SGN", "2026-12-20", "2027-01-05", None, None, None, None)),
            ("HAN SGN 25/12-3/1 1.800.000đ", ("HAN", "SGN", "2026-12-25", "2027-01-03", None, None, 1_800_000, None)),
            ("can tho - ha noi ngay 12/12 2 tr", ("VCA", "HAN", "2026-12-12", "2026-12-12", None, None, 2_000_000, None)),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(self.parsed(text), expected)

    def test_past_part_of_range_starts_today(self):
        self.assertEqual(self.parsed("HAN SGN 10/11-20/11")[2:4], ("2026-11-16", "2026-11-20"))
        self.assertEqual(self.parsed("HAN SGN thang 11")[2:4], ("2026-11-16", "2026-11-30"))

    def test_missing_year_means_the_next_one(self):
        late = date(2026, 12, 28)
        self.assertEqual(self.parsed("HAN SGN 5/1", late)[2:4], ("2027-01-05", "2027-01-05"))
        self.assertEqual(self.parsed("HAN SGN tháng 1", late)[2:4], ("2027-01-01", "2027-01-31"))
        self.assertEqual(self.parsed("HAN SGN 20/12-5/1", late)[2:4], ("2026-12-28", "2027-01-05"))
        self.assertEqual(self.parsed("HAN SGN 10/11", late)[2:4], ("2027-11-10", "2027-11-10"))

    def test_mistakes_get_a_friendly_answer(self):
        cases = {
            "": "Cách thêm chặng",
            "HAN SGN": "Thiếu ngày đi",
            "HAN SGN 20/12 2/1": "Chỉ ghi một khoảng ngày đi",
            "HAN SGN 1500": "thấp quá",
            "HAN SGN 12/2026 1tr 2tr": "Chỉ ghi một mức giá",
            "HAN HAN 12/2026": "trùng nhau",
            "HAN SGN 31/2": "không có thật",
            "HAN SGN thang 13": "Tháng phải từ 1 đến 12",
            "HAN SGN 20/12 khu hoi 2tr": "ngày về",
            "HAN SGN 20/12 ve": "ngày về",
            "ve 2/1": "Thiếu chặng bay",
            "xin chao ban 12/2026": "Chưa hiểu chặng bay",
            "ha noi - atlantis 12/2026": "atlantis",
            "HAN SGN 12/2026 nhanh": 'Chưa hiểu chữ "nhanh"',
            "HAN SGN 1/1/2030": "366 ngày",
            "HAN SGN 1/12-31/3": "92 ngày",
            "HAN SGN 20/12 ve 10/12": "Ngày về phải sau ngày đi",
            "HAN SGN 12/2026 999tr": "Giá tối đa phải",
        }
        for text, hint in cases.items():
            with self.subTest(text=text):
                watch, error = sv.parse_watch(text, TODAY)
                self.assertIsNone(watch)
                self.assertIn(hint, error)
                self.assertNotIn("\u2014", error)

    def test_prices(self):
        for text, value in [("1tr5", 1_500_000), ("1,5tr", 1_500_000), ("1.5tr", 1_500_000), ("1.500k", 1_500_000),
                            ("1500000", 1_500_000), ("1.500.000", 1_500_000), ("1.500.000 đ", 1_500_000),
                            ("2 triệu", 2_000_000), ("1tr250", 1_250_000), ("900k", 900_000), ("2TR", 2_000_000)]:
            with self.subTest(text=text):
                self.assertEqual(sv.parse_price(text), value)
        for text in ["", "abc", "1tr5tr", "-2tr"]:
            with self.subTest(text=text):
                self.assertIsNone(sv.parse_price(text))

    def test_without_the_airport_table_codes_still_work(self):
        with mock.patch.dict(sys.modules, {"san_bay": None}):
            self.assertEqual(self.parsed("han sgn 12/2026")[:2], ("HAN", "SGN"))
            watch, error = sv.parse_watch("ha noi - phu quoc 12/2026", TODAY)
            self.assertIsNone(watch)
            self.assertIn("ha noi", error)
            self.assertEqual(sv.place("HAN"), "HAN")
            self.assertEqual(sv.vn_airports(), [])

    def test_broken_airport_table_does_not_break_parsing(self):
        broken = types.ModuleType("san_bay")
        broken.ma_san_bay = mock.Mock(side_effect=RuntimeError("hỏng"))
        with mock.patch.dict(sys.modules, {"san_bay": broken}):
            self.assertEqual(self.parsed("HAN SGN 12/2026")[:2], ("HAN", "SGN"))
            self.assertEqual(sv.place("HAN"), "HAN")


# --- Lưu, sửa, xoá ---


class CrudTests(Case):
    def test_create_get_pause_resume_delete(self):
        db = self.db()
        watch_id = self.add(db, note="Tết")
        row = sv.get(db, watch_id)
        self.assertEqual((row["origin"], row["destination"], row["active"], row["note"]), ("HAN", "PQC", 1, "Tết"))
        self.assertEqual(row["created_at"], "2026-11-16T01:00:00+00:00")
        self.assertTrue(sv.set_active(db, watch_id, False))
        self.assertEqual(sv.get(db, watch_id)["active"], 0)
        db.execute("UPDATE ve_theo_doi SET last_checked = '2026-11-16T00:00:00+00:00' WHERE id = ?", (watch_id,))
        self.assertTrue(sv.set_active(db, watch_id, True))
        self.assertEqual((sv.get(db, watch_id)["active"], sv.get(db, watch_id)["last_checked"]), (1, None))
        run_sql("INSERT INTO ve_gia (watch_id, checked_at, depart, price) VALUES (?, 'x', '2026-12-22', 1)", watch_id)
        self.assertTrue(sv.delete(db, watch_id))
        self.assertIsNone(sv.get(db, watch_id))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_gia"), [(0,)])
        self.assertFalse(sv.delete(db, watch_id))
        self.assertFalse(sv.set_active(db, 999, True))

    def test_editing_forgets_the_last_alert_and_drops_history_only_when_the_search_changes(self):
        db = self.db()
        watch_id = self.add(db)
        db.execute("UPDATE ve_theo_doi SET last_checked = 'a', last_alert_price = 1, last_alert_at = 'b' WHERE id = ?",
                   (watch_id,))
        run_sql("INSERT INTO ve_gia (watch_id, checked_at, depart, price) VALUES (?, 'x', '2026-12-22', 1)", watch_id)
        same = dict(sv.get(db, watch_id))
        same.update(max_price=1_000_000, note="rẻ hơn nữa")
        self.assertTrue(sv.update(db, watch_id, same))
        row = sv.get(db, watch_id)
        self.assertEqual((row["max_price"], row["note"], row["last_checked"], row["last_alert_price"]),
                         (1_000_000, "rẻ hơn nữa", None, None))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_gia"), [(1,)])
        direct = dict(row)
        direct["max_transfers"] = 0  # 0 khác "không giới hạn": lịch sử cũ không còn so được.
        sv.update(db, watch_id, direct)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_gia"), [(0,)])
        self.assertFalse(sv.update(db, 999, direct))

    def test_expire_and_purge(self):
        db = self.db()
        old = self.add(db, date_from="2026-11-10", date_to="2026-11-15")
        today = self.add(db, date_from="2026-11-16", date_to="2026-11-16")
        self.assertEqual(sv.expire(db, TODAY), 1)
        self.assertEqual((sv.get(db, old)["active"], sv.get(db, today)["active"]), (0, 1))
        for days in (179, 181):
            run_sql("INSERT INTO ve_gia (watch_id, checked_at, depart, price) VALUES (?, ?, '2026-12-22', 1)", today,
                    sv.stamp(NOW - timedelta(days=days)))
        self.assertEqual(sv.purge(db, NOW), 1)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_gia"), [(1,)])

    def test_tables_exist_after_start(self):
        tables = {row[0] for row in run_sql("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"ve_theo_doi", "ve_gia"} <= tables)


# --- Vòng kiểm giá ở nền ---


class LoopTests(Case):
    def tick(self, now=NOW, send="default"):
        self.sent = getattr(self, "sent", [])
        sender = (lambda text, keyboard: self.sent.append((text, keyboard))) if send == "default" else send
        return sv.tick(self.db(), self.engine, sender, now)

    def test_checks_stores_cheapest_and_alerts_once(self):
        self.engine.offers = [offer("2026-12-22", 1_450_000), offer("2026-12-22", 1_600_000),
                              offer("2026-12-25", 1_500_000, airline="VN", transfers=1), offer("2027-01-02", 900_000),
                              offer("2026-12-23", "lạ"), {"không": "phải vé"}, "chữ",
                              offer("2026-12-24", 1_490_000, ret="2027-01-02")]
        watch_id = self.add()
        self.assertEqual(self.tick(), [watch_id])
        call = self.engine.calls[0]
        self.assertEqual((call["depart_from"], call["depart_to"], call["return_from"], call["limit"]),
                         ("2026-12-20", "2026-12-31", None, sv.ENGINE_LIMIT))
        rows = run_sql("SELECT depart, price, airline, transfers, link FROM ve_gia ORDER BY price")
        # Mỗi ngày bay một vé, vé ngoài khoảng ngày, giá lạ, vé khứ hồi cho theo dõi một chiều thì bỏ.
        self.assertEqual(rows, [("2026-12-22", 1_450_000, "VJ", 0, LINK), ("2026-12-25", 1_500_000, "VN", 1, LINK)])
        self.assertEqual(len(self.sent), 1)
        text, keyboard = self.sent[0]
        self.assertIn("Hà Nội (HAN) → Phú Quốc (PQC)", text)
        self.assertIn("Đi Thứ Ba 22/12/2026", text)
        self.assertIn("1.450.000 đ", text)
        self.assertIn("Vietjet Air", text)
        self.assertIn("chuyến VJ321", text)
        self.assertIn("bay thẳng", text)
        self.assertIn("2 giờ 5 phút", text)
        self.assertIn("Rẻ hơn 18%", text)
        self.assertNotIn("\u2014", text)
        self.assertEqual(keyboard[0], [{"text": "Mở trang đặt vé", "url": LINK}])
        self.assertEqual(keyboard[1], [{"text": "Tạm dừng", "callback_data": f"sanve:dung:{watch_id}"},
                                       {"text": "Bỏ theo dõi", "callback_data": f"sanve:bo:{watch_id}"}])
        row = self.row(watch_id)
        self.assertEqual((row["last_checked"], row["last_alert_price"], row["last_alert_at"]),
                         (sv.stamp(NOW), 1_450_000, sv.stamp(NOW)))
        # Chưa tới 3 giờ thì không kiểm lại; tới rồi thì kiểm nhưng cùng giá không báo lại.
        self.assertEqual(self.tick(NOW + timedelta(hours=2)), [])
        self.assertEqual(self.tick(NOW + timedelta(hours=3)), [watch_id])
        self.assertEqual(len(self.sent), 1)
        # Lần chấm sau có lịch sử là giá rẻ nhất của lần kiểm trước.
        self.assertEqual(self.engine.scored[-1][1], [1_450_000])
        self.assertEqual(self.engine.scored[-1][2], 2_000_000)

    def test_round_trip_and_transfer_limits_reach_the_engine_and_filter_offers(self):
        self.engine.offers = [offer("2026-12-22", 2_500_000, ret="2027-01-03"), offer("2026-12-23", 2_400_000),
                              offer("2026-12-24", 2_300_000, ret="2027-01-09"),
                              offer("2026-12-26", 2_200_000, ret="2027-01-04", transfers=2)]
        watch_id = self.add(return_from="2027-01-02", return_to="2027-01-05", max_transfers=1, max_price=3_000_000)
        self.tick()
        call = self.engine.calls[0]
        self.assertEqual((call["return_from"], call["return_to"], call["max_transfers"]), ("2027-01-02", "2027-01-05", 1))
        self.assertEqual(run_sql("SELECT depart, ret, price FROM ve_gia"), [("2026-12-22", "2027-01-03", 2_500_000)])
        self.assertIn("về Chủ nhật 03/01/2027", self.sent[0][0])
        self.assertEqual(self.row(watch_id)["last_alert_price"], 2_500_000)

    def test_spreads_checks_over_ticks(self):
        ids = [self.add(date_from=f"2026-12-{day:02d}", date_to="2026-12-31") for day in range(10, 15)]
        self.engine.deal = False
        self.assertEqual(self.tick(), ids[:sv.PER_TICK])
        self.assertEqual(self.tick(NOW + timedelta(minutes=5)), ids[2:4])
        self.assertEqual(self.tick(NOW + timedelta(minutes=10)), ids[4:])
        self.assertEqual(self.tick(NOW + timedelta(minutes=15)), [])
        # Kiểm lâu nhất trước.
        self.assertEqual(self.tick(NOW + timedelta(hours=3)), ids[:2])
        self.assertEqual(self.sent, [])

    def test_realert_rules(self):
        watch_id = self.add(max_price=None)
        steps = [
            (0, 1_000_000, True),     # Lần đầu: báo.
            (3, 970_000, False),      # Rẻ thêm 3%: chưa đủ 5%.
            (6, 950_000, True),       # Rẻ thêm 5% so với lần báo trước (1.000.000): báo.
            (9, 940_000, False),      # Chưa đủ 5% so với 950.000, chưa quá 48 giờ.
            (54, 960_000, False),     # Quá 48 giờ nhưng đắt hơn lần báo trước.
            (57, 949_000, True),      # Quá 48 giờ và rẻ hơn lần báo trước: báo.
            (60, 949_000, False),     # Cùng giá: không báo trùng.
        ]
        for hours, price, alerted in steps:
            with self.subTest(hours=hours, price=price):
                before = len(getattr(self, "sent", []))
                self.engine.offers = [offer(price=price)]
                self.assertEqual(self.tick(NOW + timedelta(hours=hours)), [watch_id])
                self.assertEqual(len(self.sent) - before, 1 if alerted else 0)
        self.assertEqual(self.row(watch_id)["last_alert_price"], 949_000)

    def test_should_alert_alone(self):
        base = {"last_alert_price": None, "last_alert_at": None}
        self.assertTrue(sv.should_alert(base, 1_000_000, NOW))
        sent = {"last_alert_price": 1_000_000, "last_alert_at": sv.stamp(NOW)}
        self.assertTrue(sv.should_alert(sent, 950_000, NOW + timedelta(minutes=1)))
        self.assertFalse(sv.should_alert(sent, 951_000, NOW + timedelta(hours=47)))
        self.assertTrue(sv.should_alert(sent, 999_999, NOW + timedelta(hours=48)))
        self.assertFalse(sv.should_alert(sent, 1_000_000, NOW + timedelta(days=30)))

    def test_no_alert_above_max_price_or_when_not_a_deal(self):
        self.engine.offers = [offer(price=2_100_000)]
        watch_id = self.add(max_price=2_000_000)
        self.tick()
        self.assertEqual(self.sent, [])
        self.engine.offers = [offer(price=1_900_000)]
        self.engine.deal = False
        self.tick(NOW + timedelta(hours=3))
        self.assertEqual(self.sent, [])
        self.assertIsNone(self.row(watch_id)["last_alert_price"])

    def test_without_telegram_still_checks_but_never_marks_an_alert(self):
        watch_id = self.add()
        self.assertEqual(self.tick(send=None), [watch_id])
        row = self.row(watch_id)
        self.assertEqual((row["last_checked"], row["last_alert_price"]), (sv.stamp(NOW), None))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_gia"), [(1,)])

    def test_failed_send_is_retried_at_the_next_check(self):
        watch_id = self.add()
        broken = mock.Mock(side_effect=telegram.TelegramError("không kết nối được tới Telegram"))
        with self.assertLogs("site.san_ve", "WARNING"):
            self.tick(send=broken)
        self.assertIsNone(self.row(watch_id)["last_alert_price"])
        self.tick(NOW + timedelta(hours=3))
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.row(watch_id)["last_alert_price"], 1_450_000)

    def test_expired_watches_stop_and_are_not_checked(self):
        old = self.add(date_from="2026-11-01", date_to="2026-11-15")
        self.assertEqual(self.tick(), [])
        self.assertEqual(self.row(old)["active"], 0)
        self.assertEqual(self.engine.calls, [])
        # Khoảng ngày đã bắt đầu: chỉ hỏi từ hôm nay.
        running = self.add(date_from="2026-11-10", date_to="2026-11-30")
        self.engine.offers = [offer("2026-11-20")]
        self.assertEqual(self.tick(), [running])
        self.assertEqual(self.engine.calls[0]["depart_from"], "2026-11-16")

    def test_engine_off_or_missing_checks_nothing(self):
        watch_id = self.add()
        self.engine.on = False
        self.assertEqual(self.tick(), [])
        self.assertIsNone(self.row(watch_id)["last_checked"])
        self.assertEqual(sv.tick(self.db(), None, None, NOW), [])
        self.engine.enabled = mock.Mock(side_effect=RuntimeError("hỏng"))
        self.assertEqual(self.tick(), [])

    def test_engine_errors_do_not_stop_the_round(self):
        first, second = self.add(), self.add(origin="SGN", destination="HAN")
        self.engine.cheapest = mock.Mock(side_effect=[RuntimeError("hỏng"), [offer(origin="SGN", destination="HAN")]])
        with self.assertLogs("site.san_ve", "WARNING"):
            self.assertEqual(self.tick(), [first, second])
        self.assertEqual(self.row(first)["last_checked"], sv.stamp(NOW))
        self.assertEqual(len(self.sent), 1)
        self.engine.cheapest = mock.Mock(return_value=[offer()])
        self.engine.score = mock.Mock(side_effect=ValueError("hỏng"))
        with self.assertLogs("site.san_ve", "WARNING"):
            self.tick(NOW + timedelta(hours=3))
        self.assertEqual(len(self.sent), 1)

    def test_text_from_the_engine_never_brings_a_long_dash(self):
        self.engine.reason = "Rẻ hơn thường lệ — nên mua—ngay"
        self.add()
        self.tick()
        self.assertIn("Rẻ hơn thường lệ, nên mua-ngay", self.sent[0][0])
        root = sv.__file__.rsplit("/", 1)[0]
        for name in ("san_ve_theo_doi.py", "templates/_san_ve_form.html", "templates/admin_san_ve.html",
                     "templates/admin_san_ve_chi_tiet.html", "frontend/styles/pages/san-ve-admin.css"):
            with open(f"{root}/{name}", encoding="utf-8") as source:
                self.assertNotIn("—", source.read(), name)

    def test_unsafe_booking_links_are_dropped(self):
        self.engine.link = "javascript:alert(1)"
        self.add()
        self.tick()
        self.assertEqual(run_sql("SELECT link FROM ve_gia"), [("",)])
        keyboard = self.sent[0][1]
        self.assertEqual(len(keyboard), 1)
        self.assertNotIn("url", str(keyboard))

    def test_check_failure_still_marks_checked(self):
        watch_id = self.add()
        with mock.patch.object(sv, "check_watch", side_effect=sqlite3.OperationalError("database is locked")), \
                self.assertLogs("site.san_ve", "WARNING"):
            self.assertEqual(self.tick(), [watch_id])
        self.assertEqual(self.row(watch_id)["last_checked"], sv.stamp(NOW))

    def test_loop_survives_errors_and_closes_every_connection(self):
        opened = []
        real_connect = sqlite3.connect

        class Tracking(sqlite3.Connection):
            closed = False

            def close(self):
                self.closed = True
                super().close()

        def connect(*args, **kwargs):
            connection = real_connect(*args, factory=Tracking, **kwargs)
            opened.append(connection)
            return connection

        class Stopper:
            def __init__(self):
                self.waits = []

            def is_set(self):
                return False

            def wait(self, seconds):
                self.waits.append(seconds)
                return len(self.waits) >= 3

        loads = [RuntimeError("lạ"), self.engine, self.engine]

        def load():
            item = loads.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        watch_id = self.add()
        stop = Stopper()
        sent = []
        with mock.patch.object(sv.sqlite3, "connect", side_effect=connect), self.assertLogs("site.san_ve", "WARNING"):
            sv.loop(site.DB_PATH, lambda text, keyboard: sent.append(text), stop=stop, load=load, clock=lambda: NOW)
        self.assertEqual(stop.waits, [sv.TICK_SECONDS] * 3)
        self.assertEqual(len(opened), 3)
        self.assertTrue(all(connection.closed for connection in opened))
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.row(watch_id)["last_alert_price"], 1_450_000)

    def test_app_loop_sends_only_when_telegram_is_set_up(self):
        with mock.patch.object(sv, "loop") as loop, mock.patch.object(dich_vu, "telegram_client", telegram.Notifier()):
            viec_nen.flight_loop()
        self.assertIsNone(loop.call_args[0][1])
        with mock.patch.object(sv, "loop") as loop, \
                mock.patch.object(dich_vu, "telegram_client", telegram.Notifier("1:ma", OWNER)):
            viec_nen.flight_loop()
        self.assertIs(loop.call_args[0][1], viec_nen.flight_alert)
        self.assertEqual(loop.call_args[0][0], site.DB_PATH)

    def test_flight_alert_sends_buttons(self):
        calls = []
        with mock.patch.object(dich_vu, "telegram_client", telegram.Notifier("1:ma", OWNER)), \
                mock.patch.object(site.telegram, "call", side_effect=lambda *args: calls.append(args)):
            viec_nen.flight_alert("Vé rẻ", [[{"text": "Mở trang đặt vé", "url": LINK}]])
        token, method, params = calls[0]
        self.assertEqual(method, "sendMessage")
        self.assertEqual(params["chat_id"], OWNER)
        self.assertEqual(params["reply_markup"], {"inline_keyboard": [[{"text": "Mở trang đặt vé", "url": LINK}]]})

    def test_serve_starts_the_loop(self):
        import serve
        self.assertIs(serve.flight_loop, viec_nen.flight_loop)


# --- Lệnh Telegram ---


class CommandTests(Case):
    def test_help_lists_the_commands(self):
        for name in ("/sanve", "/bove", "/dungsan", "/chaylai", "/vere"):
            self.assertIn(name, bangtin.HELP)
        self.assertNotIn("\u2014", bangtin.HELP)

    def test_add_list_detail_pause_resume_remove(self):
        self.assertIn("Chưa săn chặng nào", self.command("/sanve"))
        reply = self.command("/sanve ha noi - phu quoc 20/12-31/12 ve 2/1-5/1 3tr")
        self.assertIn("Đã thêm theo dõi số", reply)
        self.assertIn("Hà Nội (HAN) → Phú Quốc (PQC), đi 20/12 đến 31/12/2026, về 02/01 đến 05/01/2027, "
                      "dưới 3.000.000 đ", reply)
        watch_id = run_sql("SELECT id FROM ve_theo_doi")[0][0]
        self.assertIn(f"Đã có theo dõi số {watch_id}", self.command("/sanve ha noi - phu quoc 20/12-31/12 ve 2/1-5/1 2tr"))
        self.assertIn("Chưa kiểm giá lần nào", self.command("/sanve"))
        self.engine.offers = [offer("2026-12-22", 2_450_000, ret="2027-01-03")]
        sv.tick(self.db(), self.engine, None, NOW)
        listing = self.command("/sanve")
        self.assertIn("Rẻ nhất 2.450.000 đ, đi 22/12 về 03/01, Vietjet Air, bay thẳng (rất tốt)", listing)
        detail = self.command(f"/sanve {watch_id}")
        self.assertIn("mức giá: rất tốt. Rẻ hơn 18%", detail)
        self.assertIn("1. 2.450.000 đ, đi Thứ Ba 22/12/2026, về Chủ nhật 03/01/2027, Vietjet Air, bay thẳng", detail)
        self.assertIn(LINK, detail)
        self.assertIn("Đã tạm dừng", self.command(f"/dungsan {watch_id}"))
        self.assertIn("đang tạm dừng rồi", self.command(f"/dungsan {watch_id}"))
        self.assertIn("(tạm dừng)", self.command("/sanve"))
        self.assertIn("Đã chạy lại", self.command(f"/chaylai {watch_id}"))
        self.assertIn("vẫn đang chạy", self.command(f"/chaylai {watch_id}"))
        self.assertIn("Đã bỏ theo dõi số", self.command(f"/bove {watch_id}"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_theo_doi"), [(0,)])
        self.assertIn("Không có theo dõi", self.command(f"/bove {watch_id}"))

    def test_bad_input_never_crashes(self):
        for text in ["/sanve hôm nay", "/sanve HAN", "/sanve ?", "/sanve 99", "/bove", "/bove abc", "/bove ²",
                     "/dungsan", "/dungsan 99999999999999999999", "/chaylai x", "/vere", "/vere atlantis xyz",
                     "/sanve 12/2026", "/sanve " + "a" * 3000]:
            with self.subTest(text=text):
                reply = self.command(text)
                self.assertTrue(reply)
                self.assertNotIn("\u2014", reply)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_theo_doi"), [(0,)])

    def test_expired_watch_cannot_be_resumed(self):
        watch_id = self.add(date_from="2026-11-01", date_to="2026-11-10")
        sv.expire(self.db(), TODAY)
        self.assertIn("đã qua ngày", self.command("/sanve"))
        self.assertIn("đã qua hết ngày đi", self.command(f"/chaylai {watch_id}"))

    def test_limit_and_unknown_airport_note(self):
        reply = self.command("/sanve HAN XYZ 12/2026")
        self.assertIn("chưa có XYZ", reply)
        run_sql("DELETE FROM ve_theo_doi")
        for day in range(1, sv.WATCHES_MAX + 1):
            self.add(date_from=f"2026-12-{day:02d}", date_to=f"2026-12-{day:02d}")
        self.assertIn("nhiều nhất rồi", self.command("/sanve HAN SGN 1/1"))

    def test_without_the_price_engine(self):
        self.engine.on = False
        self.assertIn("TRAVELPAYOUTS_TOKEN", self.command("/sanve HAN SGN 12/2026"))
        self.assertIn("TRAVELPAYOUTS_TOKEN", self.command("/vere HAN"))
        with mock.patch.dict(sys.modules, {"san_ve": None}):
            self.assertIn("TRAVELPAYOUTS_TOKEN", self.command("/sanve"))
            self.assertIn("TRAVELPAYOUTS_TOKEN", self.command("/sanve HAN DAD 12/2026"))

    def test_cheap_destinations_from_a_city(self):
        self.engine.popular = [offer("2026-12-05", 1_200_000, destination="PQC"),
                               offer("2026-12-09", 990_000, destination="PQC"),
                               offer("2026-12-10", 650_000, destination="DAD", airline="VN"),
                               offer("2026-12-12", 800_000, destination="SGN", ret="2026-12-15", transfers=1),
                               offer("2026-12-12", 0, destination="CXR"), {"destination": "HUI"}, "lạ"]
        reply = self.command("/vere ha noi")
        lines = reply.splitlines()
        self.assertEqual(lines[0], "Bay rẻ từ Hà Nội (HAN) (giá lưu sẵn, có thể đã đổi):")
        self.assertEqual(lines[1], "1. Đà Nẵng (DAD): 650.000 đ, đi 10/12, Vietnam Airlines, bay thẳng")
        self.assertEqual(lines[2], "2. TP. Hồ Chí Minh (SGN): 800.000 đ, đi 12/12 về 15/12, Vietjet Air, 1 điểm dừng")
        self.assertEqual(lines[3], "3. Phú Quốc (PQC): 990.000 đ, đi 09/12, Vietjet Air, bay thẳng")
        self.assertEqual(len(lines), 5)
        self.assertIn("/sanve HAN DAD", lines[4])
        self.engine.popular = []
        self.assertIn("Chưa có giá vé nào từ Hà Nội (HAN)", self.command("/vere HAN"))
        self.engine.popular_from = mock.Mock(side_effect=RuntimeError("hỏng"))
        with self.assertLogs("site.san_ve", "WARNING"):
            self.assertIn("Chưa có giá vé", self.command("/vere HAN"))


# --- Nút bấm trên Telegram ---


def press(data, sender=OWNER, chat_id=OWNER, kind="private", update_id=1):
    return {"update_id": update_id, "callback_query": {
        "id": f"cb{update_id}", "from": {"id": int(sender)}, "data": data,
        "message": {"message_id": 5, "text": "✈️ Vé rẻ: Hà Nội (HAN) → Phú Quốc (PQC)",
                    "chat": {"id": int(chat_id), "type": kind},
                    "reply_markup": {"inline_keyboard": [
                        [{"text": "Mở trang đặt vé", "url": LINK}],
                        [{"text": "Tạm dừng", "callback_data": "sanve:dung:1"},
                         {"text": "Bỏ theo dõi", "callback_data": "sanve:bo:1"}]]}}}}


class ButtonTests(Case):
    def press(self, *updates):
        calls = []
        bangtin.process_updates(self.db(), list(updates), OWNER, mock.Mock(), decide=site.decide_meeting,
                                api=lambda method, params: calls.append((method, params)),
                                buttons={"sanve": sv.button})
        return calls

    def test_owner_pauses_from_the_alert_and_keeps_the_booking_button(self):
        watch_id = self.add()
        calls = self.press(press(f"sanve:dung:{watch_id}"))
        self.assertEqual(self.row(watch_id)["active"], 0)
        self.assertEqual([method for method, _ in calls], ["answerCallbackQuery", "editMessageText"])
        self.assertIn(f"Đã tạm dừng theo dõi số {watch_id}", calls[0][1]["text"])
        edit = calls[1][1]
        self.assertIn("Đã tạm dừng", edit["text"])
        self.assertEqual(edit["reply_markup"], {"inline_keyboard": [[{"text": "Mở trang đặt vé", "url": LINK}]]})
        self.assertIn("đang tạm dừng rồi", self.press(press(f"sanve:dung:{watch_id}", update_id=2))[0][1]["text"])

    def test_owner_removes_from_the_alert(self):
        watch_id = self.add()
        calls = self.press(press(f"sanve:bo:{watch_id}"))
        self.assertIsNone(self.row(watch_id))
        self.assertIn("Đã bỏ theo dõi", calls[0][1]["text"])
        self.assertIn("Không còn theo dõi", self.press(press(f"sanve:bo:{watch_id}", update_id=2))[0][1]["text"])

    def test_buttons_from_anyone_else_are_ignored(self):
        watch_id = self.add()
        for update in (press(f"sanve:bo:{watch_id}", sender="999"),
                       press(f"sanve:bo:{watch_id}", chat_id="-100200", kind="group"),
                       press(f"sanve:bo:{watch_id}", sender="999", chat_id="999"),
                       {"update_id": 9, "callback_query": {"id": "x", "from": {"id": int(OWNER)},
                                                           "data": f"sanve:bo:{watch_id}"}}):
            with self.subTest(update=update):
                self.assertEqual(self.press(update), [])
                self.assertIsNotNone(self.row(watch_id))

    def test_unknown_or_tampered_data(self):
        watch_id = self.add()
        for data in ("sanve:xoa:1", "sanve:dung:abc", "sanve:", "khac:dung:1", f"sanve:dung:{watch_id}:them"):
            with self.subTest(data=data):
                calls = self.press(press(data))
                self.assertEqual(calls[0][1]["text"], "Nút này không còn dùng được.")
        self.assertEqual(self.row(watch_id)["active"], 1)

    def test_meeting_buttons_still_work_without_flight_buttons(self):
        calls = []
        bangtin.process_updates(self.db(), [press("sanve:dung:1")], OWNER, mock.Mock(),
                                api=lambda method, params: calls.append((method, params)))
        self.assertEqual(calls[0][1]["text"], "Nút này không còn dùng được.")

    def test_inbox_loop_gets_the_buttons(self):
        with mock.patch.object(bangtin, "inbox_loop") as inbox:
            viec_nen.board_inbox_loop()
        self.assertIs(inbox.call_args.kwargs["buttons"]["sanve"], sv.button)
        for name in ("sanve", "bove", "dungsan", "chaylai", "vere"):
            self.assertIn(name, inbox.call_args.kwargs["commands"])


# --- Bản tin sáng ---


class BriefTests(Case):
    def test_section_with_best_price_and_deal_flag(self):
        db = self.db()
        self.engine.offers = [offer(), offer("2027-01-10", 1_300_000, origin="SGN", destination="DAD")]
        deal = self.add(db)
        self.add(db, origin="SGN", destination="DAD", date_from="2027-01-01", date_to="2027-01-31")
        paused = self.add(db, origin="HAN", destination="SGN")
        sv.set_active(db, paused, False)
        sv.tick(db, self.engine, None, NOW)
        text = viec_nen.compose_brief(db, now=NOW)
        self.assertIn("Vé đang săn:\n- Hà Nội → Phú Quốc (20/12 đến 31/12/2026): 1.450.000 đ, đi 22/12. Đáng mua!", text)
        self.assertIn("- TP. Hồ Chí Minh → Đà Nẵng (tháng 1/2027): 1.300.000 đ, đi 10/01. Đáng mua!", text)
        self.assertNotIn("Hà Nội → TP. Hồ Chí Minh", text)
        self.assertNotIn("\u2014", text)
        self.assertEqual(deal, sv.running(db, TODAY)[0]["id"])

    def test_no_section_without_running_watches_and_never_breaks_the_brief(self):
        db = self.db()
        self.assertNotIn("Vé đang săn", viec_nen.compose_brief(db, now=NOW))
        self.add(db)
        self.assertIn("- Hà Nội → Phú Quốc (20/12 đến 31/12/2026): chưa có giá", viec_nen.compose_brief(db, now=NOW))
        with mock.patch.object(sv, "brief_lines", side_effect=RuntimeError("hỏng")), \
                self.assertLogs("site.san_ve", "WARNING"):
            text = viec_nen.compose_brief(db, now=NOW)
        self.assertIn("Bản tin sáng", text)
        self.assertNotIn("Vé đang săn", text)

    def test_notes_missing_token(self):
        self.add()
        self.engine.on = False
        self.assertIn("thiếu TRAVELPAYOUTS_TOKEN", "\n".join(sv.brief_lines(self.db(), NOW)))


# --- Trang /admin/san-ve ---


class AdminTests(Case):
    def setUp(self):
        super().setUp()
        self.today = site.today_vn()
        self.start = (self.today + timedelta(days=20)).isoformat()
        self.end = (self.today + timedelta(days=30)).isoformat()

    def form(self, **changes):
        data = {"origin": "HAN", "origin_text": "", "destination": "PQC", "destination_text": "",
                "date_from": self.start, "date_to": self.end, "return_from": "", "return_to": "",
                "max_price": "2tr", "max_transfers": "", "note": "Tết"}
        data.update(changes)
        return data

    def test_needs_login(self):
        watch_id = self.add(date_from=self.start, date_to=self.end)
        for path in ("/admin/san-ve", f"/admin/san-ve/{watch_id}"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response.headers["Location"].endswith("/admin"))
        token = self.token("/admin")
        for path in ("/admin/san-ve", f"/admin/san-ve/{watch_id}", f"/admin/san-ve/{watch_id}/trang-thai",
                     f"/admin/san-ve/{watch_id}/xoa"):
            response = self.client.post(path, data={"csrf_token": token, "active": "0", **self.form()})
            self.assertEqual(response.status_code, 302, path)
        row = self.row(watch_id)
        self.assertEqual((row["active"], run_sql("SELECT COUNT(*) FROM ve_theo_doi")[0][0]), (1, 1))

    def test_needs_csrf(self):
        self.login()
        watch_id = self.add(date_from=self.start, date_to=self.end)
        for path in ("/admin/san-ve", f"/admin/san-ve/{watch_id}/xoa", f"/admin/san-ve/{watch_id}/trang-thai"):
            self.assertEqual(self.client.post(path, data=self.form()).status_code, 400, path)
            self.assertEqual(self.client.post(path, data={**self.form(), "csrf_token": "sai"}).status_code, 400, path)
        self.assertIsNotNone(self.row(watch_id))

    def test_add_edit_pause_delete(self):
        self.login()
        self.assertIn('href="/admin/san-ve"', self.client.get("/admin").get_data(as_text=True))
        response = self.admin_post("/admin/san-ve", **self.form(destination="", destination_text="bangkok",
                                                                 return_from=self.end, return_to=self.end,
                                                                 max_transfers="0"))
        self.assertEqual(response.status_code, 302)
        row = run_sql("SELECT id, origin, destination, return_from, max_price, max_transfers, note FROM ve_theo_doi")[0]
        watch_id = row[0]
        self.assertEqual(row[1:], ("HAN", "BKK", self.end, 2_000_000, 0, "Tết"))
        html = self.client.get("/admin/san-ve").get_data(as_text=True)
        self.assertIn("Đã thêm theo dõi số", html)
        self.assertIn("Hà Nội (HAN) → Bangkok (BKK)", html)
        self.assertIn("Chưa kiểm", html)
        detail = self.client.get(f"/admin/san-ve/{watch_id}").get_data(as_text=True)
        self.assertIn('name="destination_text" type="text" maxlength="60" autocomplete="off" value="BKK"', detail)
        self.assertIn('value="2.000.000"', detail)
        response = self.admin_post(f"/admin/san-ve/{watch_id}", **self.form(max_price="1tr5", note="đi sớm"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT destination, max_price, note FROM ve_theo_doi"), [("PQC", 1_500_000, "đi sớm")])
        self.admin_post(f"/admin/san-ve/{watch_id}/trang-thai", active="0", back="chi-tiet")
        self.assertEqual(self.row(watch_id)["active"], 0)
        page = self.client.get(f"/admin/san-ve/{watch_id}").get_data(as_text=True)
        self.assertIn("Đã tạm dừng theo dõi số", page)
        self.assertIn("Chạy lại", page)
        self.admin_post(f"/admin/san-ve/{watch_id}/trang-thai", active="1")
        self.assertEqual(self.row(watch_id)["active"], 1)
        self.admin_post(f"/admin/san-ve/{watch_id}/xoa")
        self.assertIsNone(self.row(watch_id))
        self.admin_post(f"/admin/san-ve/{watch_id}/xoa")
        self.assertIn("Không còn theo dõi đó", self.client.get("/admin/san-ve").get_data(as_text=True))
        self.assertEqual(self.client.get(f"/admin/san-ve/{watch_id}").status_code, 404)

    def test_mistakes_keep_what_was_typed(self):
        self.login()
        cases = [
            (self.form(origin="", origin_text=""), "Điểm đi: chọn một sân bay"),
            (self.form(destination_text="atlantis"), "atlantis"),
            (self.form(destination="HAN"), "trùng nhau"),
            (self.form(date_to=""), "Chọn cả ngày đi đầu"),
            (self.form(date_from="20/12/2026"), "Chọn ngày trên lịch"),
            (self.form(date_from=self.end, date_to=self.start), "phải sau ngày đi đầu"),
            (self.form(return_from=self.end), "cần cả ngày về đầu và ngày về cuối"),
            (self.form(max_price="rẻ"), "Giá tối đa chưa đúng"),
            (self.form(max_price="50k"), "Giá tối đa phải"),
            (self.form(max_transfers="9"), "Số điểm dừng chưa đúng"),
            (self.form(note="x" * (sv.NOTE_MAX + 1)), "Ghi chú tối đa"),
        ]
        for data, hint in cases:
            with self.subTest(hint=hint):
                response = self.admin_post("/admin/san-ve", **data)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(hint, html)
                self.assertIn("Chưa lưu gì cả.", html)
                if data["note"] == "Tết":
                    self.assertIn('value="Tết"', html)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM ve_theo_doi"), [(0,)])
        watch_id = self.add(date_from=self.start, date_to=self.end)
        response = self.admin_post(f"/admin/san-ve/{watch_id}", **self.form(max_price="rẻ"))
        self.assertEqual(response.status_code, 400)
        self.assertIn('value="rẻ"', response.get_data(as_text=True))

    def test_expired_watch_needs_new_dates_before_resuming(self):
        self.login()
        watch_id = self.add(date_from="2020-01-01", date_to="2020-01-02")
        sv.expire(self.db(), self.today)
        html = self.client.get("/admin/san-ve").get_data(as_text=True)
        self.assertIn("Đã qua ngày", html)
        self.admin_post(f"/admin/san-ve/{watch_id}/trang-thai", active="1")
        self.assertEqual(self.row(watch_id)["active"], 0)
        self.assertIn("đã qua hết ngày đi", self.client.get("/admin/san-ve").get_data(as_text=True))

    def test_detail_shows_chart_offers_and_level(self):
        self.login()
        now = datetime.now(timezone.utc)
        watch_id = self.add(date_from=self.start, date_to=self.end, max_price=2_000_000)
        for days, price in ((3, 1_900_000), (2, 1_700_000), (1, 1_600_000)):
            run_sql("INSERT INTO ve_gia (watch_id, checked_at, depart, price, airline, transfers, link) "
                    "VALUES (?, ?, ?, ?, 'VJ', 0, ?)", watch_id, sv.stamp(now - timedelta(days=days)), self.start,
                    price, LINK)
        latest = sv.stamp(now - timedelta(hours=1))
        for depart, price in ((self.start, 1_450_000), (self.end, 1_550_000)):
            run_sql("INSERT INTO ve_gia (watch_id, checked_at, depart, price, airline, transfers, link) "
                    "VALUES (?, ?, ?, ?, 'VN', 1, ?)", watch_id, latest, depart, price, LINK)
        run_sql("UPDATE ve_theo_doi SET last_checked = ?, last_alert_price = 1450000, last_alert_at = ? WHERE id = ?",
                latest, latest, watch_id)
        html = self.client.get(f"/admin/san-ve/{watch_id}").get_data(as_text=True)
        self.assertIn('class="pt-bd-svg pt-bd-rong"', html)
        self.assertIn("Giá trần của bạn", html)
        self.assertIn("1.450.000 đ", html)
        self.assertIn("Vietnam Airlines", html)
        self.assertIn(f'href="{LINK}"', html)
        self.assertIn('class="sv-muc sv-muc-rat-tot">Rất tốt', html)
        self.assertIn("Rẻ hơn 18%", html)
        self.assertIn("Đã báo Telegram lần gần nhất: 1.450.000 đ", html)
        # Lịch sử cho lần chấm là các lần kiểm trước lần gần nhất.
        self.assertEqual(self.engine.scored[-1][1], [1_900_000, 1_700_000, 1_600_000])
        listing = self.client.get("/admin/san-ve").get_data(as_text=True)
        self.assertIn("1.450.000 đ", listing)
        self.assertIn("sv-muc-rat-tot", listing)
        for page in (html, listing):
            self.assertNotIn("style=", page)
            self.assertNotIn("<script>", page)
            self.assertNotIn("\u2014", page)

    def test_one_day_of_prices_has_no_chart_yet(self):
        self.login()
        watch_id = self.add(date_from=self.start, date_to=self.end)
        self.assertIn("Cần ít nhất hai ngày", self.client.get(f"/admin/san-ve/{watch_id}").get_data(as_text=True))

    def test_notice_without_token_never_shows_secrets(self):
        self.login()
        self.engine.on = False
        with mock.patch.dict(site.os.environ, {"TRAVELPAYOUTS_TOKEN": "ma-bi-mat-khong-duoc-hien"}):
            html = self.client.get("/admin/san-ve").get_data(as_text=True)
        self.assertIn("Chưa bật nguồn giá vé", html)
        self.assertIn("TRAVELPAYOUTS_TOKEN", html)
        self.assertNotIn("ma-bi-mat-khong-duoc-hien", html)
        with mock.patch.dict(sys.modules, {"san_ve": None, "san_bay": None}):
            html = self.client.get("/admin/san-ve").get_data(as_text=True)
        self.assertIn("Chưa bật nguồn giá vé", html)
        self.assertNotIn("<select id=\"moi-origin\"", html)  # Thiếu bảng sân bay: chỉ còn ô gõ mã.
        self.engine.on = True
        self.assertNotIn("Chưa bật nguồn giá vé", self.client.get("/admin/san-ve").get_data(as_text=True))

    def test_delete_route_is_not_the_generic_one(self):
        adapter = site.app.url_map.bind("hoangphucle.com")
        self.assertEqual(adapter.match("/admin/san-ve/3/xoa", method="POST")[0], "admin_delete_san_ve")

    def test_watched_routes_stay_private(self):
        self.add(date_from=self.start, date_to=self.end, note="chuyến bí mật")
        for path in ("/", "/trang", "/lenh.json", "/sitemap.xml", "/feed.xml", "/tim?q=Phu+Quoc"):
            response = self.client.get(path)
            body = response.get_data(as_text=True)
            self.assertNotIn("chuyến bí mật", body, path)
            self.assertNotIn("san-ve", body, path)
        self.assertEqual(self.client.get("/admin/san-ve").headers["X-Robots-Tag"], "noindex, nofollow")


if __name__ == "__main__":
    unittest.main()
