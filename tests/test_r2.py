"""Cloudflare R2: ký yêu cầu (r2.py), sao lưu mã hoá ra ngoài nhà (sao_luu_r2.py), trang dự phòng (du_phong.py),
tải Thư viện thẳng từ R2. Không gọi mạng thật: dùng một bucket giả trong bộ nhớ."""
import base64
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import du_an_khac
import du_phong
import loc_bot
import r2
import sao_luu
import sao_luu_r2
from test_app import site
from test_library import LibraryCase

KEY = bytes(range(32))
ENV = {"R2_ACCOUNT_ID": "a" * 32, "R2_ACCESS_KEY_ID": "AKIDTEST", "R2_SECRET_ACCESS_KEY": "secret/TEST+key",
       "R2_BUCKET": "hoangphucle-sao-luu", "R2_BACKUP_KEY": base64.b64encode(KEY).decode()}


class FakeBucket:
    def __init__(self, fail=False):
        self.files, self.fail, self.bucket = {}, fail, "gia"

    def put(self, key, body, content_type="application/octet-stream"):
        if self.fail:
            raise r2.R2Error("R2 trả lỗi 403 AccessDenied (khoá sai hoặc token không có quyền với bucket này).")
        self.files[key] = (bytes(body), content_type)

    def get(self, key):
        return self.files.get(key, (None,))[0]


class SigningTests(unittest.TestCase):
    """Chữ ký so với botocore (thư viện chính thức của AWS) ở cùng giờ, cùng khoá."""
    NOW = datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc)

    def client(self):
        return r2.Client.from_env(ENV)

    def test_put_signature_matches_botocore(self):
        body = b"xin chao"
        headers, _ = self.client().signed_headers(
            "PUT", "thu-vien/tài liệu.pdf.mahoa", None, hashlib.sha256(body).hexdigest(),
            {"content-type": "application/octet-stream"}, self.NOW)
        self.assertEqual(headers["authorization"], (
            "AWS4-HMAC-SHA256 Credential=AKIDTEST/20261209/auto/s3/aws4_request, "
            "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date, "
            "Signature=4f2920fdb27d61528f5bb0d13609e5e2d8d3058d0e603538df73ed90209c1668"))

    def test_presigned_url_matches_botocore(self):
        url = self.client().presigned_url("thu-vien-tai/abc.pdf", 300, now=self.NOW)
        self.assertTrue(url.startswith("https://" + "a" * 32 + ".r2.cloudflarestorage.com/hoangphucle-sao-luu/thu-vien-tai/abc.pdf?"))
        self.assertTrue(url.endswith("X-Amz-Signature=9b7f52ea1d5f26f885aec551bedd856ae79a500b5a5f28953a4da7c8513a7f27"))

    def test_missing_config_turns_everything_off(self):
        self.assertIsNone(r2.Client.from_env({}))
        self.assertEqual(r2.missing({"R2_BUCKET": "x"}), ["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"])
        self.assertFalse(sao_luu_r2.enabled({k: v for k, v in ENV.items() if k != "R2_BACKUP_KEY"}))
        self.assertTrue(sao_luu_r2.enabled(ENV))

    def test_secret_never_in_repr(self):
        self.assertNotIn("secret", repr(self.client()))


class EncryptionTests(unittest.TestCase):
    def test_round_trip_and_tamper(self):
        blob = sao_luu_r2.encrypt(KEY, b"loi nhan rieng")
        self.assertNotIn(b"loi nhan rieng", blob)
        self.assertEqual(sao_luu_r2.decrypt(KEY, blob), b"loi nhan rieng")
        with self.assertRaises(sao_luu_r2.OffsiteError):
            sao_luu_r2.decrypt(bytes(32), blob)
        with self.assertRaises(sao_luu_r2.OffsiteError):
            sao_luu_r2.decrypt(KEY, blob[:-1] + bytes([blob[-1] ^ 1]))

    def test_key_format(self):
        self.assertEqual(len(base64.b64decode(sao_luu_r2.new_key())), 32)
        self.assertEqual(sao_luu_r2.load_key(ENV), KEY)
        self.assertIsNone(sao_luu_r2.load_key({}))
        with self.assertRaises(sao_luu_r2.OffsiteError):
            sao_luu_r2.load_key({"R2_BACKUP_KEY": "ngan-qua"})


class PushTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=site.BASE_DIR / "tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "data" / "site.db"
        self.db.parent.mkdir()
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE t (x)")
        con.execute("INSERT INTO t VALUES ('xin chào')")
        con.commit()
        con.close()
        self.library = self.db.parent / "thu-vien"
        self.library.mkdir()
        (self.library / "abc").write_bytes(b"%PDF-1 test")
        self.target = self.tmp / "sao-luu"
        self.state = self.db.parent / sao_luu_r2.STATE_NAME
        self.now = datetime(2026, 12, 9, 0, 30)
        sao_luu.run(self.db, self.library, self.target, self.now)

    def test_daily_push_is_encrypted_and_restorable(self):
        bucket = FakeBucket()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("R2_THU_VIEN_TAI", None)
            summary = sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now)
            self.assertIn("cơ sở dữ liệu", summary)
            self.assertEqual(sorted(bucket.files), ["co-so-du-lieu/site-20261209-0030.db.mahoa", "thu-vien/abc.mahoa"])
            restored = self.tmp / "khoi-phuc.db"
            restored.write_bytes(sao_luu_r2.decrypt(KEY, bucket.files["co-so-du-lieu/site-20261209-0030.db.mahoa"][0]))
            self.assertEqual(sqlite3.connect(restored).execute("SELECT x FROM t").fetchone(), ("xin chào",))
            # Cùng ngày, không có gì mới: không gửi lại.
            bucket.files.clear()
            self.assertEqual(sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now.replace(hour=2)), "")
            self.assertEqual(bucket.files, {})
            # File Thư viện mới thì gửi riêng file đó.
            (self.library / "moi").write_bytes(b"%PDF-2")
            sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now.replace(hour=4))
            self.assertEqual(list(bucket.files), ["thu-vien/moi.mahoa"])

    def test_push_sends_new_and_changed_latex_files(self):
        bucket = FakeBucket()
        folder = self.db.parent / "latex" / "tep"
        folder.mkdir(parents=True)
        (folder / "7").write_bytes(b"\x89PNG hinh")
        (folder / ".tam").write_bytes(b"bo qua")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("R2_THU_VIEN_TAI", None)
            summary = sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now)
            self.assertIn("1 file LaTeX", summary)
            self.assertEqual(sao_luu_r2.decrypt(KEY, bucket.files["latex-tep/7.mahoa"][0]), b"\x89PNG hinh")
            self.assertNotIn("latex-tep/.tam.mahoa", bucket.files)
            bucket.files.clear()
            self.assertEqual(sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now.replace(hour=2)), "")
            # Ghi đè cùng tên (khách tải lại ảnh) thì gửi lại.
            os.utime(folder / "7", ns=(1, 1))
            sao_luu_r2.push(bucket, KEY, self.target, self.library, self.state, self.now.replace(hour=3))
            self.assertEqual(list(bucket.files), ["latex-tep/7.mahoa"])

    def test_loop_keeps_local_backup_and_alerts_when_r2_fails(self):
        records, alerts = [], []
        stop = mock.Mock()
        stop.is_set.return_value = False
        stop.wait.return_value = True

        def offsite(now):
            raise sao_luu_r2.OffsiteError("R2 trả lỗi 403 AccessDenied.")

        shutil.rmtree(self.target)
        sao_luu.loop(self.db, self.library, self.target, records.append, alerts.append, stop=stop, offsite=offsite)
        self.assertEqual(len(sao_luu.copy_times(self.target)), 1)
        self.assertIn("Sao lưu xong", records[0])
        self.assertIn("R2 LỖI: R2 trả lỗi 403", records[0])
        self.assertEqual(len(alerts), 1)
        self.assertIn("Bản trong máy vẫn lưu bình thường", alerts[0])

    def test_offsite_step_off_without_config(self):
        with mock.patch.dict(os.environ, {name: "" for name in (*ENV, "R2_BUCKET_DU_PHONG")}):
            self.assertIsNone(sao_luu_r2.offsite_step(self.tmp, self.db, self.library, self.target))

    def test_offsite_step_reports_failure_without_secrets(self):
        with mock.patch.dict(os.environ, {**ENV, "R2_BUCKET_DU_PHONG": ""}), \
                mock.patch.object(r2.Client, "put", side_effect=r2.R2Error("R2 trả lỗi 403 AccessDenied.")):
            step = sao_luu_r2.offsite_step(self.tmp, self.db, self.library, self.target)
            with self.assertRaises(sao_luu_r2.OffsiteError) as caught:
                step(self.now)
        self.assertNotIn(ENV["R2_SECRET_ACCESS_KEY"], str(caught.exception))
        self.assertNotIn(ENV["R2_BACKUP_KEY"], str(caught.exception))


class OtherProjectsTests(unittest.TestCase):
    """Sao lưu dữ liệu Đọc tin, Nhịp, trợ lý: nén, bỏ file bí mật, chụp SQLite an toàn, mã hoá."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.data = self.tmp / "nhip" / "data"
        (self.data / "con").mkdir(parents=True)
        db = sqlite3.connect(self.data / "nhip.db")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE ngay (buoc INTEGER)")
        db.execute("INSERT INTO ngay VALUES (8000)")
        db.commit()
        self.addCleanup(db.close)  # Để mở, như app đang chạy: dữ liệu mới còn nằm trong file -wal.
        (self.data / "device_key").write_text("bi mat")
        (self.data / "sync.lock").write_text("")
        (self.data / ".env").write_text("X=1")
        (self.data / "con" / "ghi-chu.json").write_text("{}")
        (self.data / "public_thumbs").mkdir()
        (self.data / "public_thumbs" / "a.jpg").write_bytes(b"x")
        (self.data / "nhip.log").write_text("chay")
        self.now = datetime(2026, 12, 10, 0, 30)
        self.env = {du_an_khac.ENV_NAME: f"nhip={self.data}; rss-reader={self.tmp / 'khong-co'}"}

    def unpack(self, blob):
        import tarfile

        with tarfile.open(fileobj=io.BytesIO(sao_luu_r2.decrypt(KEY, blob)), mode="r:gz") as archive:
            names = archive.getnames()
            (self.tmp / "ra").mkdir()
            (self.tmp / "ra" / "nhip.db").write_bytes(archive.extractfile("nhip.db").read())
        return names

    def test_sources_parse_and_reject_bad_lines(self):
        self.assertEqual([name for name, _ in du_an_khac.sources(self.env)], ["nhip", "rss-reader"])
        self.assertEqual(du_an_khac.sources({}), [])
        with self.assertRaises(du_an_khac.ProjectError):
            du_an_khac.sources({du_an_khac.ENV_NAME: "khong co dau bang"})

    def test_push_skips_secrets_snapshots_sqlite_and_keeps_going(self):
        bucket, state = FakeBucket(), {}
        summary, problems = du_an_khac.push(bucket, KEY, self.now, state, self.env)
        self.assertIn("nhip (2 file", summary)
        self.assertEqual(len(problems), 1)
        self.assertIn("rss-reader", problems[0])
        names = self.unpack(bucket.files["du-an-khac/nhip/nhip-20261210.tar.gz.mahoa"][0])
        self.assertEqual(sorted(names), ["con/ghi-chu.json", "nhip.db"])
        copy = sqlite3.connect(self.tmp / "ra" / "nhip.db")
        self.assertEqual(copy.execute("SELECT buoc FROM ngay").fetchone(), (8000,))
        copy.close()
        self.assertEqual(state["du-an-khac"], {"nhip": "20261210"})
        bucket.files.clear()
        du_an_khac.push(bucket, KEY, self.now, state, self.env)
        self.assertEqual(bucket.files, {})  # Hôm nay đã gửi rồi.

    def test_offsite_step_sends_projects(self):
        db = self.tmp / "site" / "site.db"
        db.parent.mkdir()
        target = self.tmp / "sao-luu"
        target.mkdir()
        sqlite3.connect(target / "site-20261210-0030.db").close()
        sent = {}
        with mock.patch.dict(os.environ, {**ENV, "R2_BUCKET_DU_PHONG": "", du_an_khac.ENV_NAME: f"nhip={self.data}"}), \
                mock.patch.object(r2.Client, "put", lambda client, key, body, *a, **k: sent.__setitem__(key, body)):
            summary = sao_luu_r2.offsite_step(self.tmp, db, self.tmp / "tv", target)(self.now)
        self.assertIn("du-an-khac/nhip/nhip-20261210.tar.gz.mahoa", sent)
        self.assertIn("dự án khác: nhip", summary)


class FallbackTests(unittest.TestCase):
    def test_object_keys_match_the_worker(self):
        self.assertEqual(du_phong.object_key("/"), "du-phong/index.html")
        self.assertEqual(du_phong.object_key("/phan-tich"), "du-phong/phan-tich/index.html")

    def test_snapshot_marks_pages_and_copies_assets(self):
        pages = {"/static/style.css": b"body{}"}

        def opener(request, timeout):
            path = request.full_url.replace(du_phong.ORIGIN, "")
            self.assertIn("bot", request.headers["User-agent"])
            body = pages.get(path, b'<html><body class="x"><link rel="stylesheet" href="/static/style.css?v=3"></body></html>')
            return io.BytesIO(body)

        bucket = FakeBucket()
        summary = du_phong.snapshot(bucket, datetime(2026, 12, 9, 0, 30), opener)
        self.assertIn(f"{len(du_phong.PAGES)} trang, 1 file tĩnh", summary)
        home = bucket.files["du-phong/index.html"][0].decode()
        self.assertIn('<body class="x"><div class="du-phong" role="status">', home)
        self.assertIn("00:30 ngày 09/12/2026", home)
        self.assertEqual(bucket.files["du-phong/static/style.css"], (b"body{}", "text/css; charset=utf-8"))
        self.assertFalse(any("admin" in key for key in bucket.files))

    def test_agent_is_a_valid_http_header_and_counts_as_bot(self):
        du_phong.AGENT.encode("latin-1")
        self.assertTrue(loc_bot.AGENT.search(du_phong.AGENT.lower()))

    def test_snapshot_pages_exist_and_are_public(self):
        client = site.app.test_client()
        for path in du_phong.PAGES:
            response = client.get(path, headers={"User-Agent": du_phong.AGENT, "Accept-Language": "vi"})
            self.assertEqual(response.status_code, 200, path)


class LibraryFromR2Tests(LibraryCase):
    def test_download_redirects_to_r2_only_when_mirrored(self):
        self.login()
        self.send()
        item = self.only()
        state = site.LIBRARY_DIR.parent / sao_luu_r2.STATE_NAME
        self.addCleanup(lambda: state.unlink(missing_ok=True))
        path = f"/thu-vien/{item['token']}/tai"
        with mock.patch.dict(os.environ, {**ENV, "R2_THU_VIEN_TAI": "1"}):
            state.unlink(missing_ok=True)
            self.assertEqual(self.client.get(path).status_code, 200)  # Chưa chép lên R2: gửi từ máy như cũ.
            size = (site.LIBRARY_DIR / item["stored"]).stat().st_size
            state.write_text(json.dumps({"thu-vien-tai": {item["stored"]: size}}))
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            location = response.headers["Location"]
            self.assertIn(".r2.cloudflarestorage.com/hoangphucle-sao-luu/thu-vien-tai/" + item["stored"], location)
            self.assertIn("filename%2A%3DUTF-8%27%27B%25C3%25A0i%2520gi%25E1%25BA%25A3ng.pdf", location)
            self.assertEqual(self.client.get(path + "?xem=1").status_code, 200)  # Xem trong trình duyệt vẫn qua trang.
        with mock.patch.dict(os.environ, {"R2_THU_VIEN_TAI": ""}):
            self.assertEqual(self.client.get(path).status_code, 200)


class PrivacyPageTests(LibraryCase):
    def test_mentions_r2_only_when_enabled(self):
        # Mac Mini có R2_BUCKET_DU_PHONG trong .env: tắt cả nó để trang không nhắc R2 ở mục LaTeX.
        with mock.patch.dict(os.environ, {"R2_BACKUP_KEY": "", "R2_BUCKET_DU_PHONG": ""}):
            self.assertNotIn("Cloudflare R2", self.client.get("/rieng-tu").get_data(as_text=True))
        with mock.patch.dict(os.environ, ENV):
            self.assertIn("Cloudflare R2", self.client.get("/rieng-tu").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
