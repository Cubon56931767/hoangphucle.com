"""Máy dự phòng (may_du_phong.py), chế độ chỉ đọc (app.STANDBY), bản xuất LaTeX cho Worker (latex_du_phong.py).
Không gọi mạng thật, không chạy launchctl hay rsync."""
import base64
import gzip
import io
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from test_app import SiteTestCase, run_sql, site
import test_latex
from test_r2 import ENV, KEY, FakeBucket

import latex_du_phong
import may_du_phong
import r2
import sao_luu_r2


class LatexHelpers(SiteTestCase):
    """Dùng lại các hàm giúp của test_latex mà không chạy lại các bài kiểm của nó."""
    csrf, dang_ky, khach_moi = test_latex.LatexCase.csrf, test_latex.LatexCase.dang_ky, test_latex.LatexCase.khach_moi
    tao, post = test_latex.LatexCase.tao, test_latex.LatexCase.post

    def setUp(self):
        super().setUp()
        for bang in ("latex_nguoi", "latex_phien", "latex_du_an", "latex_thanh_vien", "latex_tep", "latex_dich",
                     "tk_du_an", "tk_nguon", "tk_thanh_vien"):
            run_sql(f"DELETE FROM {bang}")
        shutil.rmtree(site.LATEX_DIR, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"TEX_KHONG_CACH_LY": "1", "TEX_KHONG_BWRAP": "1"})
        env.start()
        self.addCleanup(env.stop)


class Bucket(FakeBucket):
    def list(self, prefix="", limit=1000):
        return [(k, len(v[0]), "") for k, v in sorted(self.files.items()) if k.startswith(prefix)]


class HotCopyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=site.BASE_DIR / "tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "site.db"
        con = sqlite3.connect(self.db)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE t (x)")
        con.execute("INSERT INTO t VALUES ('xin chào')")
        con.commit()
        self.con = con
        self.addCleanup(con.close)

    def test_off_without_flag(self):
        # Mac Mini có MAY_DU_PHONG_GUI=1 trong .env thật: tắt hẳn nó ở đây.
        with mock.patch.dict(os.environ, {**ENV, "MAY_DU_PHONG_GUI": ""}):
            self.assertFalse(may_du_phong.sending_enabled())
        with mock.patch.dict(os.environ, {**ENV, "MAY_DU_PHONG_GUI": "1"}):
            self.assertTrue(may_du_phong.sending_enabled())

    def test_tick_sends_heartbeat_and_encrypted_copy_only_when_changed(self):
        bucket = Bucket()
        state = self.tmp / "state.json"
        environ = {**ENV, "MAY_DU_PHONG_GUI": "1"}
        with mock.patch.dict(os.environ, environ):
            self.assertEqual(may_du_phong.tick(self.db, self.tmp, state, 10_000, environ, {"sao-luu": bucket}), [])
        self.assertIn(may_du_phong.HEARTBEAT_KEY, bucket.files)
        blob = bucket.files[may_du_phong.DB_KEY][0]
        self.assertNotIn(b"xin ch", blob)  # Đã mã hoá.
        restored = self.tmp / "ra.db"
        restored.write_bytes(gzip.decompress(sao_luu_r2.decrypt(KEY, blob)))
        self.assertEqual(sqlite3.connect(restored).execute("SELECT x FROM t").fetchone()[0], "xin chào")
        # Chưa đủ 15 phút: chỉ nhịp tim.
        del bucket.files[may_du_phong.DB_KEY]
        self.con.execute("INSERT INTO t VALUES ('mới')")
        self.con.commit()
        may_du_phong.tick(self.db, self.tmp, state, 10_060, environ, {"sao-luu": bucket})
        self.assertNotIn(may_du_phong.DB_KEY, bucket.files)
        may_du_phong.tick(self.db, self.tmp, state, 10_000 + 901, environ, {"sao-luu": bucket})
        self.assertIn(may_du_phong.DB_KEY, bucket.files)
        # Đủ giờ mà dữ liệu không đổi: không gửi lại.
        del bucket.files[may_du_phong.DB_KEY]
        may_du_phong.tick(self.db, self.tmp, state, 10_000 + 2000, environ, {"sao-luu": bucket})
        self.assertNotIn(may_du_phong.DB_KEY, bucket.files)

    def test_tick_reports_r2_failure_without_secrets(self):
        environ = {**ENV, "MAY_DU_PHONG_GUI": "1"}
        with mock.patch.dict(os.environ, environ):
            problems = may_du_phong.tick(self.db, self.tmp, self.tmp / "s.json", 1, environ,
                                         {"sao-luu": Bucket(fail=True)})
        self.assertEqual(len(problems), 1)
        self.assertNotIn(ENV["R2_SECRET_ACCESS_KEY"], problems[0])

    def test_restore_db_prefers_hot_copy_and_falls_back_to_daily(self):
        bucket = Bucket()
        mirror = self.tmp / "ban-sao"
        may_du_phong.hot_copy(bucket, KEY, self.db)
        may_du_phong.restore_db(bucket, KEY, mirror)
        self.assertEqual(sqlite3.connect(mirror / "data" / "site.db").execute("SELECT COUNT(*) FROM t").fetchone()[0], 1)
        del bucket.files[may_du_phong.DB_KEY]
        bucket.put(sao_luu_r2.DB_PREFIX + "site-20261210-0030.db.mahoa", sao_luu_r2.encrypt(KEY, self.db.read_bytes()))
        may_du_phong.restore_db(bucket, KEY, mirror)
        self.assertTrue((mirror / "data" / "site.db").is_file())
        bucket.files.clear()
        with self.assertRaises(sao_luu_r2.OffsiteError):
            may_du_phong.restore_db(bucket, KEY, mirror)


class WatchTests(unittest.TestCase):
    """MacBook: nhận khách chỉ khi nhịp tim cũ VÀ trang thật hỏng hai lần liền; trả khách khi nhịp tim mới lại."""

    def setUp(self):
        self.mirror = Path(tempfile.mkdtemp(dir=site.BASE_DIR / "tmp"))
        self.addCleanup(shutil.rmtree, self.mirror, True)
        self.bucket = Bucket()
        self.calls = []
        self.down = True
        self.now = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        tell = mock.patch.object(may_du_phong, "_tell_owner", lambda text: self.calls.append("nhan"))
        tell.start()
        self.addCleanup(tell.stop)

    def beat(self, seconds_ago):
        may_du_phong.heartbeat(self.bucket, self.now - timedelta(seconds=seconds_ago))

    def watch(self, sync=lambda: True, running=()):
        def stop(label):
            self.calls.append("stop " + label)
            return label in running

        return may_du_phong.watch_once(
            self.now.timestamp(), self.bucket, KEY, self.mirror, down=lambda: self.down, sync=sync,
            take=lambda: self.calls.append("take"), give=lambda: self.calls.append("give"),
            stop=stop, loaded=lambda label: label in running)

    def test_takes_over_after_two_failures_and_gives_back(self):
        self.beat(600)
        self.watch()
        self.assertNotIn("take", self.calls)
        self.watch()
        self.assertIn("take", self.calls)
        self.watch()
        self.assertEqual(self.calls.count("take"), 1)
        self.beat(30)
        self.watch()
        self.assertIn("give", self.calls)

    def test_stray_site_and_tunnel_are_stopped_while_not_serving(self):
        # 18/12/2026: plist trong ~/Library/LaunchAgents tự bật tunnel lúc đăng nhập dù Mac Mini vẫn chạy.
        self.beat(20)
        self.watch(running=(may_du_phong.LABEL_SITE, may_du_phong.LABEL_TUNNEL))
        stops = [call for call in self.calls if call.startswith("stop")]
        self.assertEqual(stops, ["stop " + may_du_phong.LABEL_TUNNEL, "stop " + may_du_phong.LABEL_SITE])
        self.bucket.get = mock.Mock(side_effect=r2.R2Error("Không nối được tới R2: URLError."))
        self.calls.clear()
        self.watch()  # Kể cả khi không vào được R2.
        self.assertIn("stop " + may_du_phong.LABEL_TUNNEL, self.calls)

    def test_never_stops_its_own_agents_while_serving(self):
        self.beat(600)
        self.watch()
        self.watch()
        self.calls.clear()
        running = (may_du_phong.LABEL_SITE, may_du_phong.LABEL_TUNNEL)
        self.assertIn("đang nhận khách", self.watch(running=running))
        self.assertEqual(self.calls, [])

    def test_serving_but_tunnel_gone_starts_over(self):
        # MacBook khởi động lại giữa lúc nhận khách: trang và tunnel không tự bật lại nữa, máy canh nhận lại từ đầu.
        self.beat(600)
        self.watch()
        self.watch()
        self.assertEqual(self.calls.count("take"), 1)
        self.watch()  # Vừa nhận xong, tunnel chưa kịp nạp: chưa tính là mất.
        self.assertEqual(self.calls.count("take"), 1)
        self.now += timedelta(minutes=10)
        self.beat(1200)
        self.watch()
        self.assertEqual(self.calls.count("take"), 1)
        self.watch()
        self.watch()
        self.assertEqual(self.calls.count("take"), 2)

    def test_stale_heartbeat_but_site_up_does_nothing(self):
        self.beat(600)
        self.down = False
        for _ in range(3):
            self.watch()
        self.assertNotIn("take", self.calls)

    def test_r2_unreachable_does_nothing(self):
        self.bucket.fail = True
        self.bucket.get = mock.Mock(side_effect=r2.R2Error("Không nối được tới R2: URLError."))
        for _ in range(3):
            self.assertIn("Giữ nguyên", self.watch())
        self.assertNotIn("take", self.calls)
        self.assertNotIn("give", self.calls)

    def test_syncs_every_15_minutes_while_mini_is_up(self):
        synced = []
        self.beat(20)
        self.watch(sync=lambda: synced.append(1) or True)
        self.watch(sync=lambda: synced.append(1) or True)
        self.assertEqual(len(synced), 1)

    def test_tunnel_config_points_to_mirror(self):
        (self.mirror / "tunnel").mkdir()
        (self.mirror / "tunnel" / "config.yml").write_text(
            "tunnel: abc\ncredentials-file: /Users/chumay/personal-site/tunnel/abc.json\n")
        text = may_du_phong.tunnel_config(self.mirror).read_text()
        self.assertIn(f"credentials-file: {self.mirror}/tunnel/abc.json", text)

    def test_rsync_never_deletes_and_skips_live_database(self):
        seen = {}

        def run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stderr="")

        self.assertFalse(may_du_phong.sync_from_mini(self.mirror, run=run))  # Chép xong mà thiếu file cần: báo lỗi.
        for name in may_du_phong.NEEDED_FILES:
            (self.mirror / name).parent.mkdir(parents=True, exist_ok=True)
            (self.mirror / name).write_text("x")
        self.assertTrue(may_du_phong.sync_from_mini(self.mirror, run=run))
        self.assertNotIn("--delete", seen["command"])
        self.assertIn("/data/site.db", seen["command"])
        self.assertIn("/.venv", seen["command"])

    def test_plists_only_watcher_runs_on_its_own(self):
        # launchd nạp mọi plist trong ~/Library/LaunchAgents mỗi lần đăng nhập: ở đó chỉ được có máy canh.
        import plistlib

        home = self.mirror / "nha"
        agents_dir = home / "Library" / "LaunchAgents"
        agents_dir.mkdir(parents=True)
        for label in (may_du_phong.LABEL_SITE, may_du_phong.LABEL_TUNNEL):  # Bản cài cũ để cả ba ở đây.
            (agents_dir / f"{label}.plist").write_text("cũ")
        (agents_dir / "com.khac.plist").write_text("của app khác")
        with mock.patch("pathlib.Path.home", return_value=home):
            may_du_phong.write_plists(self.mirror)
            site_path = may_du_phong._plist_path(may_du_phong.LABEL_SITE, self.mirror)
            seen = []
            may_du_phong.start_agent(may_du_phong.LABEL_TUNNEL, self.mirror,
                                     run=lambda command, **kwargs: seen.append(command))
        self.assertEqual(sorted(p.name for p in agents_dir.iterdir()),
                         ["com.hoangphucle.du-phong.canh.plist", "com.khac.plist"])
        watch = plistlib.loads((agents_dir / f"{may_du_phong.LABEL_WATCH}.plist").read_bytes())
        self.assertEqual(watch["StartInterval"], 60)
        self.assertTrue(site_path.is_relative_to(self.mirror))
        site_agent = plistlib.loads(site_path.read_bytes())
        self.assertEqual(site_agent["EnvironmentVariables"], {"CHE_DO_DU_PHONG": "1"})
        tunnel_path = may_du_phong._plist_path(may_du_phong.LABEL_TUNNEL, self.mirror)
        self.assertTrue(plistlib.loads(tunnel_path.read_bytes())["KeepAlive"])
        self.assertEqual(seen[0][:2], ["launchctl", "bootstrap"])
        self.assertEqual(seen[0][-1], str(tunnel_path))  # Nhận khách thì nạp từ thư mục bản sao.


class StandbyModeTests(LatexHelpers):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(site, "STANDBY", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reading_works_with_banner(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("máy dự phòng", response.get_data(as_text=True))
        self.assertEqual(response.headers["X-May-Du-Phong"], "1")

    def test_writes_and_admin_are_closed(self):
        response = self.post_entry()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages")[0][0], 0)
        self.assertEqual(self.client.get("/admin").status_code, 503)
        self.assertEqual(self.client.post("/latex/api/1/tep-moi", json={}).status_code, 503)

    def test_latex_login_and_zip_download_still_work(self):
        with mock.patch.object(site, "STANDBY", False):
            self.dang_ky()
            du_an = self.tao()
            self.client.post("/latex/dang-xuat", data={"csrf_token": self.csrf()})
        response = self.client.post("/latex/dang-nhap", data={"csrf_token": self.csrf(), "ten_dang_nhap": "minhanh",
                                                               "mat_khau": "matkhau123"})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(f"/latex/du-an/{du_an}/tai-ve.zip")
        self.assertEqual(response.status_code, 200)
        self.assertIn("main.tex", zipfile.ZipFile(io.BytesIO(response.data)).namelist())


class LatexExportTests(LatexHelpers):
    def test_password_check_round_trip(self):
        stored = latex_du_phong.tao_xac_minh("matkhau123")
        self.assertTrue(latex_du_phong.kiem_xac_minh(stored, "matkhau123"))
        self.assertFalse(latex_du_phong.kiem_xac_minh(stored, "sai"))
        self.assertFalse(latex_du_phong.kiem_xac_minh("", "matkhau123"))

    def test_signup_login_and_password_change_store_check(self):
        self.dang_ky()
        first = run_sql("SELECT mat_khau_du_phong FROM latex_nguoi")[0][0]
        self.assertTrue(latex_du_phong.kiem_xac_minh(first, "matkhau123"))
        self.post("/latex/tai-khoan", viec="mat-khau", cu="matkhau123", moi="matkhau456")
        second = run_sql("SELECT mat_khau_du_phong FROM latex_nguoi")[0][0]
        self.assertTrue(latex_du_phong.kiem_xac_minh(second, "matkhau456"))
        run_sql("UPDATE latex_nguoi SET mat_khau_du_phong = ''")
        self.client.post("/latex/dang-xuat", data={"csrf_token": self.csrf()})
        self.client.post("/latex/dang-nhap", data={"csrf_token": self.csrf(), "ten_dang_nhap": "minhanh",
                                                    "mat_khau": "matkhau456"})
        self.assertTrue(latex_du_phong.kiem_xac_minh(run_sql("SELECT mat_khau_du_phong FROM latex_nguoi")[0][0],
                                                     "matkhau456"))

    def test_export_sends_changed_projects_and_people(self):
        self.dang_ky()
        du_an = self.tao(ten="Luận văn")
        other = self.khach_moi("nguoikhac", "203.0.113.21")
        self.tao(ten="Bí mật", client=other)
        bucket, state = Bucket(), {}
        summary = latex_du_phong.xuat(bucket, site.DB_PATH, site.LATEX_DIR, state)
        self.assertIn("2 dự án, 0 danh mục tham khảo, 2 người", summary)
        zip_bytes = bucket.files[f"latex/du-an/{du_an}.zip"][0]
        self.assertIn("main.tex", zipfile.ZipFile(io.BytesIO(zip_bytes)).namelist())
        person = json.loads(bucket.files[f"latex/nguoi/{latex_du_phong.ma_nguoi('minhanh')}.json"][0])
        self.assertEqual([d["ten"] for d in person["du_an"]], ["Luận văn"])  # Không thấy dự án của người khác.
        self.assertTrue(latex_du_phong.kiem_xac_minh(person["xac_minh"], "matkhau123"))
        self.assertGreater(len(person["ma"]), 20)
        self.assertNotIn("minhanh", "".join(bucket.files))  # Tên đăng nhập không lộ trong tên file.
        self.assertEqual(latex_du_phong.xuat(bucket, site.DB_PATH, site.LATEX_DIR, state), "")  # Không đổi: không gửi.
        nguoi_id = run_sql("SELECT id FROM latex_nguoi WHERE ten_dang_nhap = 'minhanh'")[0][0]
        run_sql(f"INSERT INTO tk_du_an (chu, ten, tao, sua) VALUES ({nguoi_id}, 'Bài luận', 'x', '2026-12-10T08:00')")
        tk_id = run_sql("SELECT MAX(id) FROM tk_du_an")[0][0]
        run_sql(f"INSERT INTO tk_nguon (du_an, du_lieu, nguoi, tao, sua) VALUES ({tk_id}, '{{\"title\": \"A\"}}', "
                f"{nguoi_id}, 'x', 'x')")
        self.assertIn("1 danh mục tham khảo", latex_du_phong.xuat(bucket, site.DB_PATH, site.LATEX_DIR, state))
        self.assertEqual(json.loads(bucket.files[f"latex/tham-khao/{tk_id}.json"][0]), [{"title": "A"}])
        person = json.loads(bucket.files[f"latex/nguoi/{latex_du_phong.ma_nguoi('minhanh')}.json"][0])
        self.assertEqual(person["tham_khao"][0]["so"], 1)
        run_sql("UPDATE latex_nguoi SET khoa = 1 WHERE ten_dang_nhap = 'minhanh'")
        latex_du_phong.xuat(bucket, site.DB_PATH, site.LATEX_DIR, state)
        self.assertEqual(json.loads(bucket.files[f"latex/nguoi/{latex_du_phong.ma_nguoi('minhanh')}.json"][0]),
                         {"khoa": True})


if __name__ == "__main__":
    unittest.main()
