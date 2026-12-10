"""Kiểm tra ô Duolingo và YouTube. Không gọi mạng thật."""
import threading
import time
from unittest import mock

import public_profiles as pp
from test_app import SiteTestCase, run_sql, site

DUO = {"users": [{
    "username": "PhucTest", "streak": 12, "totalXp": 15230, "currentCourseId": "DUOLINGO_JA_EN",
    "streakData": {"currentStreak": {"length": 12, "startDate": "2026-10-23", "endDate": "2026-11-03"}},
    "courses": [
        {"id": "DUOLINGO_FR_EN", "learningLanguage": "fr", "title": "French", "xp": 9000},
        {"id": "DUOLINGO_JA_EN", "learningLanguage": "ja", "title": "Japanese", "xp": 6230},
    ],
    "email": "khong-duoc-lay@example.com",
}]}
PLAYLIST = "PLabcdefghijklmnopqrstuvwxyz012345"
FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
 <title>Hay &amp; nên xem</title>
 <entry><yt:videoId>bad</yt:videoId><title>Thiếu mã</title></entry>
 <entry>
  <yt:videoId>dQw4w9WgXcQ</yt:videoId>
  <title>Bài giảng &lt;Kinh tế&gt; vĩ mô</title>
  <author><name>Kênh Học Tốt</name></author>
 </entry>
</feed>""".encode("utf-8")


class ParseTests(SiteTestCase):
    def test_clean_account(self):
        self.assertEqual(pp.clean_account("duolingo", "  @PhucTest "), "PhucTest")
        self.assertEqual(pp.clean_account("duolingo", "duolingo.com/profile/Phuc.Le/courses"), "Phuc.Le")
        self.assertEqual(pp.clean_account("duolingo", "a/b"), "")
        self.assertEqual(pp.clean_account("duolingo", "<script>"), "")
        link = f"https://www.youtube.com/playlist?list={PLAYLIST}&si=abc"
        self.assertEqual(pp.clean_account("youtube", link), PLAYLIST)
        self.assertEqual(pp.clean_account("youtube", f"https://youtu.be/dQw4w9WgXcQ?list={PLAYLIST}"), PLAYLIST)
        self.assertEqual(pp.clean_account("youtube", PLAYLIST), PLAYLIST)
        for bad in ("https://www.youtube.com/playlist?list=WL", "LL", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "abc"):
            self.assertEqual(pp.clean_account("youtube", bad), "", bad)
        self.assertEqual(pp.profile_url("duolingo", "PhucTest"), "https://www.duolingo.com/profile/PhucTest")
        self.assertEqual(pp.profile_url("youtube", PLAYLIST), f"https://www.youtube.com/playlist?list={PLAYLIST}")

    def test_duolingo_profile(self):
        data = pp.parse_duolingo(DUO)
        self.assertEqual(data, {"streak": 12, "last_day": "2026-11-03", "course": "tiếng Nhật", "xp": 15230})
        self.assertIsNone(pp.parse_duolingo({"users": []}))
        self.assertIsNone(pp.parse_duolingo([]))

    def test_youtube_feed(self):
        self.assertEqual(pp.parse_youtube(FEED), {
            "video": "Bài giảng <Kinh tế> vĩ mô",
            "channel": "Kênh Học Tốt",
            "playlist": "Hay & nên xem",
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        })
        self.assertIsNone(pp.parse_youtube(b"<feed xmlns='http://www.w3.org/2005/Atom'></feed>"))
        self.assertIsNone(pp.parse_youtube(b"khong phai xml"))

    def test_lookup_fetches_in_background_and_keeps_old_numbers(self):
        calls = []
        done = threading.Event()

        def fake(account):
            calls.append(account)
            done.set()
            return {"video": "A", "channel": "B", "playlist": "C", "url": "u"} if len(calls) == 1 else None

        def wait_idle(key):
            self.assertTrue(done.wait(2))
            for _ in range(100):
                if key not in pp._workers:
                    return
                time.sleep(0.01)

        key = ("youtube", PLAYLIST)
        with mock.patch.dict(pp.FETCHERS, {"youtube": fake}), mock.patch.dict(pp._cache, clear=True):
            self.assertIsNone(pp.lookup("youtube", ""))
            self.assertEqual(pp.lookup("youtube", PLAYLIST), {"pending": True})
            wait_idle(key)
            self.assertEqual(pp.lookup("youtube", PLAYLIST, allow_network=False)["video"], "A")
            # Mã danh sách phân biệt hoa thường, nên chữ khác là danh sách khác.
            self.assertEqual(pp.lookup("youtube", PLAYLIST.upper(), allow_network=False), {"pending": True})
            # Hết hạn mà lần hỏi sau bị lỗi thì vẫn giữ số cũ.
            pp._cache[key] = (0, pp._cache[key][1])
            done.clear()
            pp.lookup("youtube", PLAYLIST)
            wait_idle(key)
            self.assertEqual(pp.lookup("youtube", PLAYLIST, allow_network=False)["video"], "A")
            self.assertEqual(calls, [PLAYLIST, PLAYLIST])


class PageTests(SiteTestCase):
    def tearDown(self):
        run_sql("DELETE FROM settings WHERE key IN ('duolingo_username', 'youtube_playlist')")

    def fake_lookup(self, kind, account, allow_network=True):
        if not account:
            return None
        return pp.parse_duolingo(DUO) if kind == "duolingo" else pp.parse_youtube(FEED)

    def test_hidden_until_owner_adds_accounts(self):
        with mock.patch.object(pp, "lookup", wraps=pp.lookup) as spy:
            html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("data-hub-app=", html)
        self.assertFalse(any(call.args[1] for call in spy.call_args_list))
        self.assertEqual(self.client.get("/song.json").get_json()["apps"], {})
        self.assertNotIn("Ngoài giờ", self.client.get("/dang-dien-ra").get_data(as_text=True))

    def test_cards_on_home_now_and_song_json(self):
        run_sql("INSERT INTO settings (key, value) VALUES ('duolingo_username', 'PhucTest'), ('youtube_playlist', ?)", PLAYLIST)
        with mock.patch.object(pp, "lookup", side_effect=self.fake_lookup):
            home = self.client.get("/").get_data(as_text=True)
            now = self.client.get("/dang-dien-ra").get_data(as_text=True)
            apps = self.client.get("/song.json").get_json()["apps"]
        self.assertIn('data-hub-app="duolingo"', home)
        self.assertIn("Chuỗi 12 ngày học tiếng Nhật", home)
        self.assertIn("15.230 XP", home)
        self.assertIn('href="https://www.duolingo.com/profile/PhucTest"', home)
        self.assertIn('data-hub-app="youtube"', home)
        self.assertIn("Bài giảng &lt;Kinh tế&gt; vĩ mô", home)
        self.assertIn('href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"', home)
        self.assertNotIn("example.com", home)
        self.assertNotIn("style=", home)
        self.assertNotIn("<iframe", home)
        self.assertIn("Ngoài giờ", now)
        self.assertIn("Kênh Học Tốt", now)
        self.assertEqual(apps["duolingo"]["badge"], "12 ngày")
        self.assertEqual(apps["youtube"]["value"], "Bài giảng <Kinh tế> vĩ mô")

    def test_pending_card_waits_on_home_only(self):
        run_sql("INSERT INTO settings (key, value) VALUES ('duolingo_username', 'PhucTest')")
        with mock.patch.object(pp, "lookup", return_value={"pending": True}):
            home = self.client.get("/").get_data(as_text=True)
            now = self.client.get("/dang-dien-ra").get_data(as_text=True)
            apps = self.client.get("/song.json").get_json()["apps"]
        self.assertIn('data-hub-app="duolingo" data-pending', home)
        self.assertNotIn("Ngoài giờ", now)
        self.assertEqual(apps, {})
        with mock.patch.object(pp, "lookup", return_value=None):
            self.assertNotIn("data-hub-app=", self.client.get("/").get_data(as_text=True))

    def test_admin_saves_accounts(self):
        self.login()
        with mock.patch.object(pp, "lookup") as warm:
            self.admin_post("/admin/tai-khoan-app", duolingo="PhucTest", youtube="https://www.youtube.com/playlist?list=WL")
            self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key IN ('duolingo_username', 'youtube_playlist')")[0][0], 0)
            self.admin_post("/admin/tai-khoan-app", duolingo="@phuc.le", youtube=f"https://www.youtube.com/playlist?list={PLAYLIST}")
        rows = dict(run_sql("SELECT key, value FROM settings WHERE key IN ('duolingo_username', 'youtube_playlist')"))
        self.assertEqual(rows, {"duolingo_username": "phuc.le", "youtube_playlist": PLAYLIST})
        warm.assert_any_call("youtube", PLAYLIST)
        html = self.client.get("/admin/ho-so").get_data(as_text=True)
        self.assertIn('value="phuc.le"', html)
        self.assertIn(f"list={PLAYLIST}", html)
        with mock.patch.object(pp, "lookup"):
            self.admin_post("/admin/tai-khoan-app", duolingo="", youtube="")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key IN ('duolingo_username', 'youtube_playlist')")[0][0], 0)

    def test_privacy_page_mentions_sources(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("Duolingo", html)
        self.assertIn("YouTube", html)
        self.assertNotIn("Chess.com", html)
