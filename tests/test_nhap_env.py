import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import nhap_env


class UpdatedEnvTests(unittest.TestCase):
    def test_adds_new_key_and_keeps_other_lines(self):
        text, what = nhap_env.updated_env("# ghi chú\nSECRET_KEY=abc\n", "TRAVELPAYOUTS_TOKEN", "t0k3n")
        self.assertEqual(what, "thêm")
        self.assertEqual(text, "# ghi chú\nSECRET_KEY=abc\nTRAVELPAYOUTS_TOKEN=t0k3n\n")

    def test_replaces_in_place_and_merges_duplicates(self):
        old = "A=1\nexport TRAVELPAYOUTS_TOKEN=cu\nB=2\nTRAVELPAYOUTS_TOKEN = cu2\n"
        text, what = nhap_env.updated_env(old, "TRAVELPAYOUTS_TOKEN", "moi")
        self.assertEqual(what, "thay")
        self.assertEqual(text, "A=1\nTRAVELPAYOUTS_TOKEN=moi\nB=2\n")

    def test_similar_names_are_untouched(self):
        old = "TRAVELPAYOUTS_TOKEN_CU=x\n#TRAVELPAYOUTS_TOKEN=y\n"
        text, what = nhap_env.updated_env(old, "TRAVELPAYOUTS_TOKEN", "z")
        self.assertEqual(what, "thêm")
        self.assertIn("TRAVELPAYOUTS_TOKEN_CU=x\n#TRAVELPAYOUTS_TOKEN=y\n", text)

    def test_empty_file(self):
        self.assertEqual(nhap_env.updated_env("", "K1", "v"), ("K1=v\n", "thêm"))


class ProblemTests(unittest.TestCase):
    def test_rejects_empty_odd_characters_and_wrong_format(self):
        self.assertIsNotNone(nhap_env.problem("TRAVELPAYOUTS_TOKEN", ""))
        self.assertIsNotNone(nhap_env.problem("TRAVELPAYOUTS_TOKEN", "abc def ghi"))
        self.assertIsNotNone(nhap_env.problem("TRAVELPAYOUTS_TOKEN", "abc#defghij"))
        self.assertIsNotNone(nhap_env.problem("TRAVELPAYOUTS_TOKEN", "ngan"))
        self.assertIsNotNone(nhap_env.problem("PODCAST_EMAIL", "khong-phai-email"))

    def test_accepts_token_and_email(self):
        self.assertIsNone(nhap_env.problem("TRAVELPAYOUTS_TOKEN", "0123456789abcdef0123456789abcdef"))
        self.assertIsNone(nhap_env.problem("PODCAST_EMAIL", "ten@vi-du.com"))

    def test_serpapi_key_format(self):
        self.assertIsNone(nhap_env.problem("SERPAPI_KEY", "0123456789abcdef" * 4))
        self.assertIsNotNone(nhap_env.problem("SERPAPI_KEY", "ngan-qua"))
        self.assertIsNotNone(nhap_env.problem("SERPAPI_KEY", "0123456789abcdef" * 2 + "-x"))


class SerpApiAnswerTests(unittest.TestCase):
    def answer(self, body=None, error=None):
        import io
        import json
        import urllib.error
        from unittest import mock

        def fake(request, timeout=None, context=None):
            self.url = request.full_url
            if error:
                raise urllib.error.HTTPError(request.full_url, error, "loi", {}, io.BytesIO(b"{}"))
            return mock.MagicMock(__enter__=lambda s: io.BytesIO(json.dumps(body).encode()), __exit__=lambda *a: False)

        with mock.patch.object(nhap_env.urllib.request, "urlopen", fake):
            return nhap_env.serpapi_answer("k" * 64)

    def test_reads_only_the_two_numbers(self):
        body = {"account_email": "ai@do.com", "api_key": "k" * 64, "searches_per_month": 250,
                "plan_searches_left": 250, "total_searches_left": 249}
        self.assertEqual(self.answer(body), ("ok", 249, 250))
        self.assertTrue(self.url.startswith("https://serpapi.com/account.json?api_key="))

    def test_rejected_key(self):
        self.assertEqual(self.answer(error=401), ("sai",))
        self.assertEqual(self.answer({"error": "Invalid API key."}), ("sai",))

    def test_network_trouble(self):
        self.assertEqual(self.answer(error=503), ("loi",))


class RemoteCodeTests(unittest.TestCase):
    def run_remote(self, home, key, value):
        env = dict(os.environ, HOME=home)
        payload = '{"key": "%s", "value": "%s"}' % (key, value)
        return subprocess.run([sys.executable, "-c", nhap_env.remote_code()], input=payload,
                              capture_output=True, text=True, env=env, timeout=30)

    def test_remote_code_writes_env_with_private_mode_and_prints_no_value(self):
        with tempfile.TemporaryDirectory() as home:
            site = Path(home) / "personal-site"
            site.mkdir()
            env_file = site / ".env"
            env_file.write_text("SECRET_KEY=giu-nguyen\nTRAVELPAYOUTS_TOKEN=cu\n", encoding="utf-8")
            env_file.chmod(0o644)
            done = self.run_remote(home, "TRAVELPAYOUTS_TOKEN", "matokenmoi123")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), "thay")
            self.assertNotIn("matokenmoi123", done.stdout + done.stderr)
            self.assertEqual(env_file.read_text(encoding="utf-8"), "SECRET_KEY=giu-nguyen\nTRAVELPAYOUTS_TOKEN=matokenmoi123\n")
            self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
            self.assertEqual(sorted(p.name for p in site.iterdir()), [".env"])

    def test_remote_code_creates_missing_env(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "personal-site").mkdir()
            done = self.run_remote(home, "PODCAST_EMAIL", "a@b.vn")
            self.assertEqual(done.stdout.strip(), "thêm", done.stderr)
            self.assertEqual((Path(home) / "personal-site" / ".env").read_text(encoding="utf-8"), "PODCAST_EMAIL=a@b.vn\n")


if __name__ == "__main__":
    unittest.main()
