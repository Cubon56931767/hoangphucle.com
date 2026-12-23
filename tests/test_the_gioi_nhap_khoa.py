"""the-gioi/nhap_khoa.py với .env giả trong thư mục tạm; docker, node giả; không gọi mạng, không đụng máy thật."""
import io
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "the-gioi"))
import nhap_khoa  # noqa: E402

EIA = "A" * 40
ENV = "REDIS_TOKEN=rt\nFRED_API_KEY=cu-fred\nEIA_API_KEY=cu-eia\n# ghi chu\nLLM_MODEL=claude-sonnet-5-5\n"


class NhapKhoaTest(unittest.TestCase):
    def test_env_thay_dung_dong_giu_phan_con_lai_va_boc_nhay(self):
        moi = nhap_khoa.va_env(ENV, {"EIA_API_KEY": EIA, "ACLED_PASSWORD": 'mk $co "khoang" #1'})
        self.assertIn(f"EIA_API_KEY={EIA}\n", moi)
        self.assertNotIn("cu-eia", moi)
        self.assertIn("FRED_API_KEY=cu-fred\n# ghi chu\n", moi)
        self.assertIn("""ACLED_PASSWORD='mk $co "khoang" #1'""", moi)
        self.assertEqual(nhap_khoa.doc_env(moi)["ACLED_PASSWORD"], 'mk $co "khoang" #1')
        with tempfile.TemporaryDirectory() as t:  # sh nạp .env (run-seeders.sh) phải ra đúng nguyên văn
            f = Path(t) / ".env"
            f.write_text(moi, encoding="utf-8")
            ra = subprocess.run(["sh", "-c", f'set -a; . "{f}"; printf %s "$ACLED_PASSWORD"'], capture_output=True, text=True)
            self.assertEqual(ra.stdout, 'mk $co "khoang" #1')

    def test_claude_dien_ca_bo_llm(self):
        moi = nhap_khoa.doc_env(nhap_khoa.va_env(ENV, {"ANTHROPIC_API_KEY": "sk-ant-" + "x" * 30}))
        self.assertEqual((moi["LLM_API_KEY"], moi["LLM_MODEL"]), (moi["ANTHROPIC_API_KEY"], "claude-sonnet-5-5"))

    def test_dinh_dang(self):
        cac = nhap_khoa.bang()
        self.assertTrue(nhap_khoa.hop_le_dang(cac["EIA_API_KEY"], EIA))
        for ten, sai in (("EIA_API_KEY", "ngan"), ("EIA_API_KEY", EIA + "^[[A"), ("ENTSO_E_TOKEN", EIA),
                         ("ACLED_EMAIL", "khong-phai-email"), ("ACLED_PASSWORD", "co'nhay-don")):
            self.assertFalse(nhap_khoa.hop_le_dang(cac[ten], sai), (ten, sai))

    def test_hoi_bo_trong_giu_cu_sai_dang_thi_hoi_lai(self):
        tra = iter(["sai", "", ""])
        with mock.patch("sys.stdout", new_callable=io.StringIO) as ra:
            moi = nhap_khoa.hoi(False, {"EIA_API_KEY", "UCDP_ACCESS_TOKEN"}, nhap=lambda _: next(tra), da_co=("EIA_API_KEY",))
        self.assertEqual(moi, {})  # "sai" bị hỏi lại, rồi bỏ trống cả hai
        self.assertIn("Không đúng dạng", ra.getvalue())
        tra = iter([f"  {EIA}\n"])
        with mock.patch("sys.stdout", new_callable=io.StringIO) as ra:
            moi = nhap_khoa.hoi(False, {"EIA_API_KEY"}, nhap=lambda _: next(tra), da_co=("EIA_API_KEY",))
        self.assertEqual(moi, {"EIA_API_KEY": EIA})
        self.assertIn("đang có", ra.getvalue())
        self.assertNotIn(EIA, ra.getvalue())

    def test_chi_khoa_mien_phi_tru_khi_co_co_claude(self):
        self.assertNotIn("ANTHROPIC_API_KEY", nhap_khoa.bang())
        ten = [k["ten"] for k in nhap_khoa.KHOA]
        self.assertEqual(len(ten), len(set(ten)))
        for tra_phi in ("AVIATIONSTACK_API", "ICAO_API_KEY", "WINGBITS_API_KEY", "X_BEARER_TOKEN", "OPENROUTER_API_KEY"):
            self.assertNotIn(tra_phi, ten)

    def test_override_khong_chua_ten_run_seeders_loc(self):
        """run-seeders.sh xuất lại các tên này từ file override; chuỗi ${...} sẽ đè khoá thật."""
        yml = (ROOT / "the-gioi" / "docker-compose.override.yml").read_text(encoding="utf-8")
        loc = re.compile(r"^\s+(NASA_FIRMS|AISSTREAM|FRED|FINNHUB|EIA|ALPHA_VANTAGE_API_KEY|ACLED_|CLOUDFLARE|AVIATIONSTACK|OPENSKY_"
                         r"|UCDP_|OPENAQ|WAQI|OPENROUTER|LLM_API_URL|LLM_API_KEY|LLM_MODEL|OLLAMA_)[A-Z_]*:", re.M)
        self.assertIsNone(loc.search(yml))
        for ten in ("WINDY_API_KEY", "COINGECKO_DEMO_API_KEY"):
            self.assertIn(f'{ten}: "${{{ten}:-}}"', yml)

    def test_kiem_khoa_khong_lo_khoa(self):
        goi = []

        def mo(req, timeout):
            goi.append(req)
            if "eia.gov" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(b""))
            if "windy" in req.full_url:
                raise OSError("mat mang " + req.full_url)

            class R(io.BytesIO):
                status = 200

                def __enter__(s):
                    return s

                def __exit__(s, *a):
                    return False

            return R(b'{"status": "ok"}')

        moi = {t: "k" * 40 for t in nhap_khoa.bang()}
        self.assertIs(nhap_khoa.kiem_khoa("EIA_API_KEY", moi, mo), False)
        self.assertIsNone(nhap_khoa.kiem_khoa("WINDY_API_KEY", moi, mo))
        self.assertIs(nhap_khoa.kiem_khoa("USDA_FAS_PSD_API_KEY", moi, mo), True)
        self.assertIs(nhap_khoa.kiem_khoa("WAQI_API_KEY", moi, mo), True)
        for ten, k in nhap_khoa.bang().items():
            if k["kiem"] and k["kiem"] != "ais":
                self.assertIn(nhap_khoa.kiem_khoa(ten, moi, mo), (True, False, None), ten)


class GhiTrenMiniTest(unittest.TestCase):
    """Chạy --ghi thật với HOME giả: .env giả, docker và node giả."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.nha = Path(self.t.name)
        self.wm = self.nha / "the-gioi" / "worldmonitor"
        (self.wm / "scripts").mkdir(parents=True)
        (self.wm / ".env").write_text(ENV, encoding="utf-8")
        for s in ("eia-petroleum", "fuel-prices", "oil-trade-series", "electricity-prices", "economy"):
            (self.wm / "scripts" / f"seed-{s}.mjs").write_text("", encoding="utf-8")
        self.nhat_ky = self.nha / "goi.log"
        for duong, than in ((".local/bin/docker", 'echo "docker $* host=$DOCKER_HOST pwd=$(pwd)" >> "$HOME/goi.log"'),
                            ("the-gioi/node/bin/node", 'echo "node $(basename "$1") url=$UPSTASH_REDIS_REST_URL eia=${#EIA_API_KEY}" >> "$HOME/goi.log"')):
            f = self.nha / duong
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"#!/bin/sh\n{than}\n", encoding="utf-8")
            f.chmod(0o755)

    def tearDown(self):
        self.t.cleanup()

    def chay(self, vao):
        return subprocess.run([sys.executable, str(ROOT / "the-gioi" / "nhap_khoa.py"), "--ghi"], input=vao, text=True,
                              capture_output=True, env={"HOME": str(self.nha), "PATH": "/usr/bin:/bin", "NHAP_KHOA_KHONG_KIEM": "1",
                                                        "PYTHONDONTWRITEBYTECODE": "1"})

    def test_sao_luu_ghi_khoi_dong_lai_chay_seeder_khong_in_khoa(self):
        r = self.chay(f"EIA_API_KEY={EIA}\nTEN_LA=abcdefgh123\nUCDP_ACCESS_TOKEN=x'y\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(EIA, r.stdout + r.stderr)
        self.assertNotIn("abcdefgh123", r.stdout)
        sao = list(self.wm.glob(".env.truoc-khoa-*"))
        self.assertEqual(len(sao), 1)
        self.assertEqual(sao[0].read_text(encoding="utf-8"), ENV)
        for f in (sao[0], self.wm / ".env"):
            self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        env = nhap_khoa.doc_env((self.wm / ".env").read_text(encoding="utf-8"))
        self.assertEqual((env["EIA_API_KEY"], env["FRED_API_KEY"]), (EIA, "cu-fred"))
        self.assertNotIn("UCDP_ACCESS_TOKEN", env)
        for _ in range(100):
            if self.nhat_ky.is_file() and self.nhat_ky.read_text().count("node ") == 5:
                break
            time.sleep(0.1)
        goi = self.nhat_ky.read_text()
        self.assertIn(f"docker compose up -d host=unix://{self.nha}/.colima/the-gioi/docker.sock", goi)
        self.assertIn("node seed-fuel-prices.mjs url=http://localhost:8079 eia=40", goi)
        for _ in range(100):
            log = (self.nha / "the-gioi" / "khoa-nap.log").read_text()
            if log.count(": xong") == 5:
                break
            time.sleep(0.1)
        self.assertEqual(log.count(": xong"), 5, log)
        self.assertNotIn(EIA, log)

    def test_khong_co_khoa_thi_khong_dong_gi(self):
        r = self.chay("\n")
        self.assertEqual(r.returncode, 0)
        self.assertEqual((self.wm / ".env").read_text(encoding="utf-8"), ENV)
        self.assertFalse(list(self.wm.glob(".env.truoc-khoa-*")))
        self.assertFalse(self.nhat_ky.exists())


if __name__ == "__main__":
    unittest.main()
