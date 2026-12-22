"""Kiểm tra /trang-khach/luyen-code/: trang luyện code, khung hộp cát và file Pyodide."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_app import BASE_DIR, SiteTestCase, site

import lay_pyodide
from trang import luyen_code

GOC = "/trang-khach/luyen-code/"


class LuyenCodeCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.thu_muc = luyen_code.PYODIDE_DIR / luyen_code.BAN
        self.thu_muc.mkdir(parents=True, exist_ok=True)
        (self.thu_muc / "goi.json").write_text("{}", "utf-8")
        (self.thu_muc / "a-1.0.whl.bin").write_bytes(b"PK")

    def tearDown(self):
        shutil.rmtree(luyen_code.PYODIDE_DIR, ignore_errors=True)
        super().tearDown()

    def test_trang_chinh(self):
        r = self.client.get(GOC)
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('sandbox="allow-scripts"', html)
        self.assertNotIn("<style", html)
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("unsafe", csp)
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertIn("noindex", r.headers["X-Robots-Tag"])

    def test_khung_hop_cat_khong_mang_khong_cung_nguon(self):
        r = self.client.get(GOC + "hop-cat")
        self.assertEqual(r.status_code, 200)
        csp = r.headers["Content-Security-Policy"]
        self.assertIn("sandbox allow-scripts", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("connect-src", csp)
        self.assertNotIn("'self' blob:", csp)
        self.assertNotIn("'unsafe-inline'", csp)
        self.assertNotIn("'unsafe-eval'", csp)
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertEqual(r.headers["X-Frame-Options"], "SAMEORIGIN")
        nonce = csp.split("'nonce-")[1].split("'")[0]
        self.assertIn(f'nonce="{nonce}"', r.get_data(as_text=True))
        self.assertNotIn(nonce, self.client.get(GOC + "hop-cat").headers["Content-Security-Policy"])

    def test_trang_khac_van_cam_nhung(self):
        self.assertEqual(self.client.get("/").headers["X-Frame-Options"], "DENY")

    def test_file_pyodide(self):
        goc = f"{GOC}py/{luyen_code.BAN}/"
        r = self.client.get(goc + "a-1.0.whl.bin")
        self.assertEqual(r.status_code, 200)
        self.assertIn("immutable", r.headers["Cache-Control"])
        self.assertEqual(self.client.get(goc + "goi.json").headers["Cache-Control"], "no-cache")
        for sai in (goc + "khong-co.bin", goc + "..%2fgoi.json", goc + ".an.bin", f"{GOC}py/0.0.1/goi.json"):
            self.assertEqual(self.client.get(sai).status_code, 404, sai)
        ngoai = luyen_code.PYODIDE_DIR / "bi-mat"
        ngoai.write_text("x", "utf-8")
        (self.thu_muc / "lk.bin").symlink_to(ngoai)
        self.assertEqual(self.client.get(goc + "lk.bin").status_code, 404)

    def test_bai_du_truong_va_ma_khong_trung(self):
        bai = json.loads((BASE_DIR / "static/luyen-code/bai.json").read_text("utf-8"))
        self.assertTrue(bai)
        self.assertEqual(len({b["ma"] for b in bai}), len(bai))
        for b in bai:
            for k in ("ma", "muc", "dang", "ten", "de", "goi_y", "phai_co", "kieu", "bat_dau", "dap_an"):
                self.assertTrue(b[k], f"{b['ma']}: thiếu {k}")
            self.assertNotIn("\u2014", json.dumps(b, ensure_ascii=False))
            compile(b["dap_an"], b["ma"], "exec")
            gon = b["dap_an"].replace(" ", "")
            for m in b["phai_co"]:
                self.assertTrue(any(c.replace(" ", "") in gon for c in m.split("|")), f"{b['ma']}: {m}")

    def test_tro_giup_dung_cu_phap(self):
        compile((BASE_DIR / "static/luyen-code/tro-giup.py").read_text("utf-8"), "tro-giup.py", "exec")


class LayPyodideCase(unittest.TestCase):
    def _tam(self, tam, sai=None):
        goi = {}
        for ten in ("numpy", "pandas", "matplotlib", "scikit-learn", "six"):
            tep = f"{ten}.whl"
            (tam / tep).write_bytes(ten.encode())
            ma = "0" * 64 if ten == sai else hashlib.sha256(ten.encode()).hexdigest()
            goi[ten] = {"file_name": tep, "sha256": ma, "depends": ["six"] if ten in ("pandas", "scikit-learn") else []}
        for ten in lay_pyodide.LOI:
            (tam / ten).write_text("x", "utf-8")
        (tam / "pyodide-lock.json").write_text(json.dumps({"packages": goi}), "utf-8")

    def test_dung_chia_nhom_va_kiem_ma(self):
        with tempfile.TemporaryDirectory() as t:
            tam, ra = Path(t) / "tam", Path(t) / "ra"
            tam.mkdir()
            self._tam(tam)
            lay_pyodide.dung(tam, ra)
            nhom = json.loads((ra / "goi.json").read_text("utf-8"))["nhom"]
            self.assertEqual([f["ten"] for f in nhom["sklearn"]], ["scikit-learn.whl"])
            self.assertIn("six.whl", [f["ten"] for f in nhom["nen"]])
            for f in nhom["nen"] + nhom["sklearn"]:
                self.assertEqual((ra / f["tep"]).stat().st_size, f["byte"])
                self.assertTrue(luyen_code.TEP_PYODIDE.fullmatch(f["tep"]))
            self._tam(tam, sai="pandas")
            with self.assertRaises(SystemExit):
                lay_pyodide.dung(tam, Path(t) / "ra2")


if __name__ == "__main__":
    unittest.main()
