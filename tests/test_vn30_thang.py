"""Kiểm tra vn30_thang: giá cuối tháng VN30 cho trang khách nhiều file, không gọi mạng."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import vn30_thang as v
from gio import TIMEZONE


def phien(*ngay_gia):
    t = [int(datetime(*n, 9, tzinfo=TIMEZONE).timestamp()) for n, _ in ngay_gia]
    return {"s": "ok", "t": t, "c": [g for _, g in ngay_gia]}


class Vn30ThangCase(unittest.TestCase):
    def setUp(self):
        self.goc = Path(tempfile.mkdtemp())
        self.trang = self.goc / "lab12345"
        self.trang.mkdir()
        (self.trang / "vn30.js").write_text("window.VN30={};", "utf-8")
        (self.goc / "khac0001").mkdir()  # Không có vn30.js: không đụng tới.

    def tearDown(self):
        shutil.rmtree(self.goc, ignore_errors=True)

    def test_gia_cuoi_thang_la_phien_sau_cung(self):
        data = phien(((2015, 1, 5), 10), ((2015, 1, 30), 11), ((2015, 2, 2), 12), ((2014, 12, 31), 9))
        self.assertEqual(v.month_closes(data), {"2014-12": 9.0, "2015-01": 11.0, "2015-02": 12.0})
        self.assertIsNone(v.month_closes({"s": "no_data"}))
        self.assertIsNone(v.month_closes({"s": "ok", "t": [1], "c": [-1]}))

    def test_build_dung_dinh_dang_cua_trang(self):
        raw = {"FPT": {"2014-12": 1, "2015-01": 2.12345}, "E1VFVN30": {"2015-01": 3, "2015-02": 4}}
        d = v.build(raw, datetime(2026, 12, 11).date())
        self.assertEqual(d, {"asOf": "2026-12-11", "months": ["2015-01", "2015-02"],
                             "px": {"FPT": [2.123, None], "E1VFVN30": [3, 4]}})

    def lay(self, ma_loi=()):
        return lambda: {c: {"2015-01": 1.0, "2015-02": 2.0} for c in v.CODES if c not in ma_loi}

    def test_refresh_ghi_mot_lan_moi_ngay_sau_16_gio(self):
        sang = datetime(2026, 12, 11, 10, tzinfo=TIMEZONE)
        chieu = datetime(2026, 12, 11, 17, tzinfo=TIMEZONE)
        self.assertEqual(v.refresh(self.goc, now=sang, fetch=self.lay()), 0)
        self.assertEqual(v.refresh(self.goc, now=chieu, fetch=self.lay()), 1)
        d = json.loads((self.trang / "vn30.json").read_text("utf-8"))
        self.assertEqual(d["asOf"], "2026-12-11")
        self.assertEqual(len(d["px"]), len(v.CODES))
        self.assertFalse((self.goc / "khac0001" / "vn30.json").exists())
        self.assertEqual(v.refresh(self.goc, now=chieu, fetch=lambda: self.fail("không được lấy lại")), 0)

    def test_thieu_ma_thi_giu_ban_cu(self):
        cu = {"asOf": "2026-12-10", "months": ["2015-01", "2015-02"],
              "px": {c: [1.0, 2.0] for c in v.CODES}}
        (self.trang / "vn30.json").write_text(json.dumps(cu), "utf-8")
        chieu = datetime(2026, 12, 11, 17, tzinfo=TIMEZONE)
        self.assertEqual(v.refresh(self.goc, now=chieu, fetch=self.lay(ma_loi=("FPT",))), 0)
        self.assertEqual(json.loads((self.trang / "vn30.json").read_text("utf-8")), cu)
        self.assertEqual(v.refresh(self.goc, now=chieu, fetch=self.lay()), 1)

    def test_khong_co_quy_vn30_thi_khong_ghi(self):
        chieu = datetime(2026, 12, 11, 17, tzinfo=TIMEZONE)
        self.assertEqual(v.refresh(self.goc, now=chieu, fetch=self.lay(ma_loi=("E1VFVN30",))), 0)
        self.assertFalse((self.trang / "vn30.json").exists())


if __name__ == "__main__":
    unittest.main()
