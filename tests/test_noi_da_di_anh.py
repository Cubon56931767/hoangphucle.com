"""Nơi đã đến lấy từ vị trí ảnh (noi_da_di.py anh): chỉ đọc toạ độ và giờ chụp, bỏ ảnh xoá, ảnh ẩn, ảnh không vị trí."""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import noi_da_di

EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
HANOI = (21.0285, 105.8542)
DALAT = (11.9404, 108.4583)
HOME = (10.7769, 106.7009)  # TP.HCM: nơi chụp nhiều nhất


def make_db(path, rows, table="ZASSET"):
    con = sqlite3.connect(path)
    con.execute(f"CREATE TABLE {table} (Z_PK INTEGER PRIMARY KEY, ZLATITUDE FLOAT, ZLONGITUDE FLOAT, "
                "ZDATECREATED TIMESTAMP, ZTRASHEDSTATE INTEGER, ZHIDDEN INTEGER)")
    for lat, lon, when, trashed, hidden in rows:
        con.execute(f"INSERT INTO {table} (ZLATITUDE, ZLONGITUDE, ZDATECREATED, ZTRASHEDSTATE, ZHIDDEN) VALUES (?,?,?,?,?)",
                    (lat, lon, (when - EPOCH).total_seconds(), trashed, hidden))
    con.commit()
    con.close()


def at(day, hour):
    return datetime(2019, 7, day, hour, tzinfo=timezone.utc)


class PhotosTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = Path(self.dir.name) / "Photos.sqlite"
        rows = [(*HOME, at(1, h), 0, 0) for h in range(1, 23)]          # ở nhà rất nhiều ảnh
        rows += [(*HANOI, at(5, 2), 0, 0), (*HANOI, at(5, 6), 0, 0)]     # Hà Nội: 2 ảnh một ngày, tính
        rows += [(*DALAT, at(9, 3), 0, 0)]                                # Đà Lạt: 1 ảnh, chưa đủ
        rows += [(*DALAT, at(10, 3), 1, 0), (*DALAT, at(10, 4), 1, 0)]   # đã xoá
        rows += [(*DALAT, at(11, 3), 0, 1), (*DALAT, at(11, 4), 0, 1)]   # đã ẩn
        rows += [(-180.0, -180.0, at(12, 3), 0, 0)]                       # không có vị trí
        make_db(self.db, rows)

    def tearDown(self):
        self.dir.cleanup()

    def test_reads_only_visible_located_photos(self):
        stays = noi_da_di.stays_from_photos(self.db)
        self.assertEqual(len(stays), 22 + 2 + 1)
        self.assertTrue(all(stay["end"] - stay["start"] == timedelta(minutes=noi_da_di.PHOTO_MINUTES) for stay in stays))

    def test_summary_needs_two_photos_per_day_and_skips_home(self):
        stays = noi_da_di.stays_from_photos(self.db)
        now = datetime(2026, 11, 17, tzinfo=timezone.utc)
        places, stats = noi_da_di.summarize(stays, now, noi_da_di.PHOTO_MINUTES * noi_da_di.PHOTOS_PER_DAY)
        names = [place["city"] for place in places]
        self.assertIn("Hà Nội", names)
        self.assertNotIn("Đà Lạt", names)
        self.assertEqual(stats["home"], 22)
        self.assertEqual([place["years"] for place in places if place["city"] == "Hà Nội"], [[2019]])

    def test_older_table_name_and_folder_argument(self):
        old = Path(self.dir.name) / "cu"
        old.mkdir()
        make_db(old / "Photos.sqlite", [(*HANOI, at(5, 2), 0, 0)], table="ZGENERICASSET")
        self.assertEqual(len(noi_da_di.stays_from_photos(old / "Photos.sqlite")), 1)

    def test_command_writes_a_separate_review_file_and_explains_permission(self):
        out = Path(self.dir.name) / "xem-lai-anh.csv"
        original = noi_da_di.PHOTOS_REVIEW_FILE
        noi_da_di.PHOTOS_REVIEW_FILE = out
        try:
            code = noi_da_di.main(["anh", "--thu-vien", self.dir.name], now=datetime(2026, 11, 17, tzinfo=timezone.utc))
        finally:
            noi_da_di.PHOTOS_REVIEW_FILE = original
        self.assertEqual(code, 0)
        text = out.read_text(encoding="utf-8-sig")
        self.assertIn("Hà Nội", text)
        self.assertEqual(oct(out.stat().st_mode & 0o777), "0o600")
        missing = noi_da_di.main(["anh", "--thu-vien", str(Path(self.dir.name) / "khong-co")])
        self.assertEqual(missing, 1)


if __name__ == "__main__":
    unittest.main()
