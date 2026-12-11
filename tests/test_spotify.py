"""Kiểm tra Spotify bằng dữ liệu giả. Không bao giờ gọi Spotify thật."""
import base64
import email.message
import hashlib
import io
import json
import re
import socket
import ssl
import threading
import time
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

from markupsafe import escape
from unittest import mock

from test_app import SiteTestCase, _tmp, run_sql, site

import spotify
import spotify_login
import dich_vu

ACCESS = "ma-truy-cap-gia-abcdef"
REFRESH = "ma-dang-nhap-gia-1234567890"
ROTATED = "ma-dang-nhap-moi-0987654321"
TRACK_URL = "https://open.spotify.com/track/ma-bai-hat"


def playing_body(**changes):
    body = {
        "is_playing": True,
        "currently_playing_type": "track",
        "item": {
            "type": "track",
            "name": "Diễm Xưa",
            "artists": [{"name": "Khánh Ly"}, {"name": "Trịnh Công Sơn"}],
            "album": {"name": "TEN-ALBUM-BI-MAT", "images": [{"url": "https://i.scdn.co/anh-bia.jpg"}]},
            "external_urls": {"spotify": TRACK_URL},
        },
        "device": {"name": "TEN-THIET-BI-BI-MAT"},
    }
    body.update(changes)
    return json.dumps(body).encode()


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status = status
        self.headers = headers or {}
        self._body = body

    def read(self, _limit=None):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def http_error(url, status, body=b"", headers=None):
    message = email.message.Message()
    for key, value in (headers or {}).items():
        message[key] = value
    return urllib.error.HTTPError(url, status, "loi", message, io.BytesIO(body))


class FakeSpotify:
    """Đóng vai máy chủ Spotify, ghi lại mọi yêu cầu nhận được."""

    def __init__(self):
        self.calls = []
        self.contexts = []
        self.token_reply = lambda: FakeResponse(200, json.dumps({"access_token": ACCESS, "expires_in": 3600}).encode())
        self.player_reply = lambda: FakeResponse(200, playing_body())

    def __call__(self, request, timeout=None, context=None):
        self.contexts.append(context)
        self.calls.append((request.full_url, dict(request.headers), request.data, timeout))
        reply = self.token_reply if request.full_url == spotify.TOKEN_URL else self.player_reply
        result = reply()
        if isinstance(result, Exception):
            raise result
        return result

    def count(self, url):
        return sum(1 for call in self.calls if call[0] == url)


class SpotifyTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSpotify()
        patcher = mock.patch.object(spotify.urllib.request, "urlopen", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state_path = Path(_tmp.name) / f"token-{self.id()}.json"
        self.addCleanup(lambda: self.state_path.exists() and self.state_path.unlink())

    def client(self, client_id="id-gia", token=REFRESH):
        return spotify.Spotify(client_id, token, self.state_path)


class TrackTests(SpotifyTestCase):
    def test_playing_gives_only_song_artist_and_link(self):
        self.assertEqual(
            self.client().current_track(),
            {"song": "Diễm Xưa", "artist": "Khánh Ly, Trịnh Công Sơn", "url": TRACK_URL, "live": True, "paused": False},
        )

    def test_track_without_a_real_spotify_link_is_hidden(self):
        # Quy định của Spotify: không có link về bài thì không được hiện tên bài. Nhạc trong máy thuộc loại này.
        bad_links = [
            {},
            None,
            {"spotify": None},
            {"spotify": ""},
            {"spotify": "http://open.spotify.com/track/a"},
            {"spotify": "https://open.spotify.com.gia.example/track/a"},
            {"spotify": "https://gia.example/open.spotify.com/track/a"},
            {"spotify": "javascript:alert(1)"},
            {"spotify": "https://open.spotify.com/" + "a" * 600},
        ]
        for urls in bad_links:
            with self.subTest(urls=str(urls)[:60]):
                item = {"type": "track", "name": "Bài", "artists": [{"name": "Ca sĩ"}], "external_urls": urls}
                self.fake.player_reply = lambda i=item: FakeResponse(200, playing_body(item=i))
                self.assertIsNone(self.client().current_track())

    def test_long_names_are_not_cut_short(self):
        name = "Tên bài rất dài " * 20
        item = {"type": "track", "name": name, "artists": [{"name": "Ca sĩ"}], "external_urls": {"spotify": TRACK_URL}}
        self.fake.player_reply = lambda: FakeResponse(200, playing_body(item=item))
        self.assertEqual(self.client().current_track()["song"], name.strip())

    def test_paused_song_stays_instead_of_an_old_one(self):
        # Bài dừng giữa chừng chưa có trong danh sách vừa nghe của Spotify, nên không được nhảy sang bài cũ.
        self.fake.player_reply = lambda: FakeResponse(200, playing_body(is_playing=False))
        self.assertEqual(
            self.client().current_track(),
            {"song": "Diễm Xưa", "artist": "Khánh Ly, Trịnh Công Sơn", "url": TRACK_URL, "live": False, "paused": True},
        )
        self.assertEqual(self.fake.count(spotify.RECENT_URL), 0)

    def use_recent(self, reply):
        fake = self.fake

        def route(request, timeout=None, context=None):
            if request.full_url != spotify.RECENT_URL:
                return fake(request, timeout, context)
            fake.calls.append((request.full_url, dict(request.headers), request.data, timeout))
            result = reply()
            if isinstance(result, Exception):
                raise result
            return result

        patcher = mock.patch.object(spotify.urllib.request, "urlopen", route)
        patcher.start()
        self.addCleanup(patcher.stop)

    def recent_body(self, **track):
        item = {"type": "track", "name": "Hạ Trắng", "artists": [{"name": "Khánh Ly"}],
                "external_urls": {"spotify": TRACK_URL}, **track}
        return json.dumps({"items": [{"track": item, "played_at": "2026-10-31T01:02:03.000Z"}]}).encode()

    def test_nothing_playing_falls_back_to_the_last_song(self):
        self.fake.player_reply = lambda: FakeResponse(204)
        self.use_recent(lambda: FakeResponse(200, self.recent_body()))
        self.assertEqual(self.client().current_track(), {
            "song": "Hạ Trắng", "artist": "Khánh Ly", "url": TRACK_URL, "live": False,
            "played_at": "2026-10-31T01:02:03+00:00",
        })

    def test_last_song_without_a_link_is_hidden(self):
        self.fake.player_reply = lambda: FakeResponse(204)
        self.use_recent(lambda: FakeResponse(200, self.recent_body(external_urls={})))
        self.assertIsNone(self.client().current_track())

    def test_old_token_without_the_new_permission_only_warns_once(self):
        self.fake.player_reply = lambda: FakeResponse(204)
        self.use_recent(lambda: http_error(spotify.RECENT_URL, 403))
        client = self.client()
        with self.assertLogs("site.spotify", level="WARNING") as logs:
            self.assertIsNone(client.current_track())
        self.assertIn("spotify_login.py", logs.output[0])
        self.assertTrue(client.enabled)
        client._cache_until = 0
        self.assertIsNone(client.current_track())
        self.assertEqual(self.fake.count(spotify.RECENT_URL), 1)

    def test_odd_recent_replies_are_hidden(self):
        for body in [b"", b"[]", b"null", b'{"items": []}', b'{"items": [1]}', b'{"items": [{"track": {}}]}',
                     json.dumps({"items": [{"played_at": "khong-phai-gio", "track": {}}]}).encode()]:
            with self.subTest(body=body[:30]):
                self.assertIsNone(spotify.parse_recent(body))

    def test_podcast_and_ad_are_hidden(self):
        for kind in ["episode", "ad", "unknown"]:
            with self.subTest(kind=kind):
                self.fake.player_reply = lambda k=kind: FakeResponse(200, playing_body(currently_playing_type=k))
                self.assertIsNone(self.client().current_track())
        self.fake.player_reply = lambda: FakeResponse(200, playing_body(item={"type": "episode", "name": "x", "artists": []}))
        self.assertIsNone(self.client().current_track())

    def test_private_session_is_hidden(self):
        self.fake.player_reply = lambda: FakeResponse(200, playing_body(device={"is_private_session": True}))
        self.assertIsNone(self.client().current_track())

    def test_nothing_playing_is_hidden(self):
        self.fake.player_reply = lambda: FakeResponse(204)
        self.assertIsNone(self.client().current_track())

    def test_odd_replies_are_hidden(self):
        for body in [b"", b"khong phai json", b"[]", b"null", playing_body(item=None), playing_body(is_playing="true"),
                     playing_body(item={"type": "track", "name": "", "artists": [{"name": "A"}]}),
                     playing_body(item={"type": "track", "name": "B", "artists": []}),
                     playing_body(item={"type": "track", "name": "B", "artists": "A"}),
                     playing_body(item={"type": "track", "name": 5, "artists": [{"name": 6}]})]:
            with self.subTest(body=body[:40]):
                self.fake.player_reply = lambda b=body: FakeResponse(200, b)
                self.assertIsNone(self.client().current_track())

    def test_network_errors_never_raise(self):
        for error in [urllib.error.URLError("mat mang"), socket.timeout("het gio"), TimeoutError(), ConnectionResetError(),
                      OSError("loi khac")]:
            with self.subTest(error=type(error).__name__):
                self.fake.player_reply = lambda e=error: e
                with self.assertLogs("site.spotify", level="WARNING"):
                    self.assertIsNone(self.client().current_track())

    def test_token_endpoint_network_error_keeps_feature_on(self):
        self.fake.token_reply = lambda: urllib.error.URLError("mat mang")
        client = self.client()
        with self.assertLogs("site.spotify", level="WARNING"):
            self.assertIsNone(client.current_track())
        self.assertTrue(client.enabled)

    def test_every_request_has_a_five_second_timeout(self):
        self.client().current_track()
        self.assertEqual(len(self.fake.calls), 2)
        self.assertTrue(all(call[3] == 5 for call in self.fake.calls))

    def test_token_request_uses_pkce_without_a_secret(self):
        self.client().current_track()
        url, headers, data, _ = self.fake.calls[0]
        self.assertEqual(url, "https://accounts.spotify.com/api/token")
        form = urllib.parse.parse_qs(data.decode())
        self.assertEqual(form, {"grant_type": ["refresh_token"], "refresh_token": [REFRESH], "client_id": ["id-gia"]})
        self.assertEqual(headers["Content-type"], "application/x-www-form-urlencoded")
        self.assertNotIn("Authorization", headers)

    def test_player_request_uses_bearer_token(self):
        self.client().current_track()
        url, headers, _, _ = self.fake.calls[1]
        self.assertEqual(url, "https://api.spotify.com/v1/me/player/currently-playing")
        self.assertEqual(headers["Authorization"], f"Bearer {ACCESS}")

    def test_result_is_cached_for_a_few_seconds(self):
        client = self.client()
        with mock.patch.object(spotify.time, "monotonic", return_value=1000.0):
            client.current_track()
            client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 1)
        with mock.patch.object(spotify.time, "monotonic", return_value=1004.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 1)
        with mock.patch.object(spotify.time, "monotonic", return_value=1006.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 2)
        self.assertEqual(self.fake.count(spotify.TOKEN_URL), 1)

    def test_song_stays_no_longer_than_privacy_page_says(self):
        # Trang /rieng-tu ghi là không quá 30 giây.
        self.assertLessEqual(max(spotify.CACHE_SECONDS, spotify.IDLE_SECONDS) + spotify.STALE_SECONDS, 30)

    def test_network_blip_keeps_the_song_for_a_moment(self):
        client = self.client()
        with mock.patch.object(spotify.time, "monotonic", return_value=1000.0):
            self.assertIsNotNone(client.current_track())
        self.fake.player_reply = lambda: urllib.error.URLError("mat mang")
        with mock.patch.object(spotify.time, "monotonic", return_value=1006.0):
            with self.assertLogs("site.spotify", level="WARNING"):
                self.assertIsNotNone(client.current_track())
        late = 1000.0 + spotify.CACHE_SECONDS + spotify.STALE_SECONDS + 1
        with mock.patch.object(spotify.time, "monotonic", return_value=late):
            self.assertIsNone(client.current_track())

    def test_changed_song_shows_after_the_cache_ends(self):
        client = self.client()
        with mock.patch.object(spotify.time, "monotonic", return_value=1000.0):
            first = client.current_track()
        item = json.loads(playing_body())["item"]
        item["name"] = "Bài mới"
        self.fake.player_reply = lambda: FakeResponse(200, playing_body(item=item))
        with mock.patch.object(spotify.time, "monotonic", return_value=1006.0):
            self.assertNotEqual(client.current_track()["song"], first["song"])

    def test_empty_result_is_cached_too(self):
        self.fake.player_reply = lambda: FakeResponse(204)
        client = self.client()
        client.current_track()
        client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 1)

    def test_rate_limit_waits_as_long_as_spotify_asks(self):
        self.fake.player_reply = lambda: http_error(spotify.PLAYING_URL, 429, headers={"Retry-After": "120"})
        client = self.client()
        with mock.patch.object(spotify.time, "monotonic", return_value=1000.0):
            self.assertIsNone(client.current_track())
        with mock.patch.object(spotify.time, "monotonic", return_value=1100.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 1)
        with mock.patch.object(spotify.time, "monotonic", return_value=1121.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 2)

    def test_forbidden_is_hidden_and_keeps_feature_on(self):
        self.fake.player_reply = lambda: http_error(spotify.PLAYING_URL, 403)
        client = self.client()
        with self.assertLogs("site.spotify", level="WARNING") as logs:
            self.assertIsNone(client.current_track())
        self.assertIn("403", logs.output[0])
        self.assertNotIn(ACCESS, logs.output[0])
        self.assertTrue(client.enabled)

    def test_every_request_checks_the_certificate_against_a_real_list(self):
        self.client().current_track()
        self.assertEqual(len(self.fake.contexts), 2)
        for context in self.fake.contexts:
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
        if Path(spotify.SYSTEM_CERTS).exists():
            self.assertTrue(self.fake.contexts[0].get_ca_certs())

    def test_slow_spotify_does_not_hold_the_page(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def slow():
            release.wait(5)
            return FakeResponse(200, playing_body())

        self.fake.player_reply = slow
        with mock.patch.object(spotify, "PAGE_WAIT_SECONDS", 0.05):
            started = time.monotonic()
            self.assertIsNone(self.client().current_track())
            self.assertLess(time.monotonic() - started, 1)


class TokenTests(SpotifyTestCase):
    def test_expired_access_token_is_refreshed_once(self):
        replies = [http_error(spotify.PLAYING_URL, 401), FakeResponse(200, playing_body())]
        self.fake.player_reply = lambda: replies.pop(0)
        self.assertEqual(self.client().current_track()["song"], "Diễm Xưa")
        self.assertEqual(self.fake.count(spotify.TOKEN_URL), 2)
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 2)

    def test_still_unauthorized_after_refresh_gives_up_quietly(self):
        self.fake.player_reply = lambda: http_error(spotify.PLAYING_URL, 401)
        self.assertIsNone(self.client().current_track())
        self.assertEqual(self.fake.count(spotify.PLAYING_URL), 2)

    def test_access_token_is_reused_until_it_expires(self):
        client = self.client()
        with mock.patch.object(spotify.time, "monotonic", return_value=1000.0):
            client.current_track()
        with mock.patch.object(spotify.time, "monotonic", return_value=1100.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.TOKEN_URL), 1)
        with mock.patch.object(spotify.time, "monotonic", return_value=4600.0):
            client.current_track()
        self.assertEqual(self.fake.count(spotify.TOKEN_URL), 2)

    def test_rejected_refresh_token_switches_off_and_logs_one_line_without_token(self):
        self.fake.token_reply = lambda: http_error(spotify.TOKEN_URL, 400, json.dumps({"error": "invalid_grant"}).encode())
        client = self.client()
        with self.assertLogs("site.spotify", level="WARNING") as logs:
            self.assertIsNone(client.current_track())
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn(REFRESH, logs.output[0])
        self.assertFalse(client.enabled)
        calls = len(self.fake.calls)
        self.assertIsNone(client.current_track())
        self.assertEqual(len(self.fake.calls), calls)

    def test_temporary_token_errors_do_not_switch_off(self):
        for status in [500, 503, 429]:
            with self.subTest(status=status):
                self.fake.token_reply = lambda s=status: http_error(spotify.TOKEN_URL, s)
                client = self.client()
                self.assertIsNone(client.current_track())
                self.assertTrue(client.enabled)

    def test_rotated_refresh_token_is_used_and_saved_privately(self):
        self.fake.token_reply = lambda: FakeResponse(200, json.dumps(
            {"access_token": ACCESS, "expires_in": 3600, "refresh_token": ROTATED}
        ).encode())
        self.client().current_track()
        self.assertEqual(self.state_path.stat().st_mode & 0o777, 0o600)
        self.fake.calls.clear()
        self.client().current_track()
        form = urllib.parse.parse_qs(self.fake.calls[0][2].decode())
        self.assertEqual(form["refresh_token"], [ROTATED])

    def test_new_login_overrides_the_saved_token(self):
        self.fake.token_reply = lambda: FakeResponse(200, json.dumps(
            {"access_token": ACCESS, "expires_in": 3600, "refresh_token": ROTATED}
        ).encode())
        self.client().current_track()
        self.fake.calls.clear()
        self.client(token="ma-dang-nhap-lai-sau-6-thang").current_track()
        form = urllib.parse.parse_qs(self.fake.calls[0][2].decode())
        self.assertEqual(form["refresh_token"], ["ma-dang-nhap-lai-sau-6-thang"])

    def test_tokens_never_reach_the_log(self):
        self.fake.player_reply = lambda: OSError(f"loi co chua {ACCESS} va {REFRESH}")
        with self.assertLogs("site.spotify", level="WARNING") as logs:
            self.client().current_track()
        joined = "\n".join(logs.output)
        self.assertNotIn(ACCESS, joined)
        self.assertNotIn(REFRESH, joined)


class NotConfiguredTests(SpotifyTestCase):
    def test_not_configured_never_calls_the_network(self):
        for client_id, token in [("", ""), ("id", ""), ("", "token"), (None, None)]:
            with self.subTest(client_id=client_id, token=token):
                client = spotify.Spotify(client_id, token, self.state_path)
                self.assertFalse(client.enabled)
                self.assertIsNone(client.current_track())
        self.assertEqual(self.fake.calls, [])

    def test_from_env_reads_both_values(self):
        with mock.patch.dict(spotify.os.environ, {"SPOTIFY_CLIENT_ID": " id ", "SPOTIFY_REFRESH_TOKEN": " ma "}):
            client = spotify.from_env(self.state_path)
        self.assertTrue(client.enabled)
        self.assertEqual(client.client_id, "id")


TRACK = {"song": "Diễm Xưa", "artist": "Khánh Ly", "url": TRACK_URL, "live": True}
RECENT_TRACK = {"song": "Hạ Trắng", "artist": "Khánh Ly", "url": TRACK_URL, "live": False,
                "played_at": "2020-01-01T00:00:00+00:00"}


class NowPageTests(SiteTestCase):
    def use(self, track):
        client = mock.Mock()
        client.current_track.return_value = track
        patcher = mock.patch.object(dich_vu, "spotify_client", client)
        patcher.start()
        self.addCleanup(patcher.stop)

    def type_listening(self, text):
        run_sql("UPDATE now_fields SET value = ?, updated_at = ? WHERE key = 'listening'", text, site.utc_now())

    def page(self):
        response = self.client.get("/dang-dien-ra")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_real_app_has_spotify_off_in_tests(self):
        self.assertFalse(dich_vu.spotify_client.enabled)

    def test_playing_replaces_the_typed_text(self):
        self.type_listening("Chữ tôi đã gõ")
        self.use(TRACK)
        html = self.page()
        self.assertIn("Diễm Xưa - Khánh Ly", html)
        self.assertIn('<span class="live-tag">đang phát</span>', html)
        self.assertNotIn("Chữ tôi đã gõ", html)

    def test_last_song_shows_when_the_box_is_empty(self):
        self.use(RECENT_TRACK)
        html = self.page()
        self.assertIn("Hạ Trắng - Khánh Ly", html)
        self.assertIn("vừa nghe, ", html)
        self.assertIn("ngày trước", html)
        self.assertNotIn(">đang phát<", html)
        self.assertIn("spotify-logo.svg", html)
        self.assertIn("LISTEN ON SPOTIFY", html)

    def test_typed_text_wins_over_the_last_song_but_not_the_live_song(self):
        self.type_listening("Chữ tôi đã gõ")
        self.use(RECENT_TRACK)
        html = self.page()
        self.assertIn("Chữ tôi đã gõ", html)
        self.assertNotIn("Hạ Trắng", html)
        self.use(TRACK)
        self.assertNotIn("Chữ tôi đã gõ", self.page())

    def test_not_playing_shows_the_typed_text(self):
        self.type_listening("Chữ tôi đã gõ")
        self.use(None)
        html = self.page()
        self.assertIn("Chữ tôi đã gõ", html)
        self.assertNotIn("live-tag", html)
        self.assertNotIn("spotify", html.lower())

    def test_not_configured_page_is_the_same_as_before(self):
        self.type_listening("Chữ tôi đã gõ")
        html = self.page()
        self.assertIn("Chữ tôi đã gõ", html)
        self.assertNotIn("đang phát", html)
        self.assertNotIn("spotify", html.lower())

    def test_empty_box_still_says_not_updated(self):
        self.use(None)
        self.assertIn("Chưa cập nhật", self.page())

    def test_song_text_is_escaped(self):
        self.use({"song": "<script>alert(1)</script>", "artist": "<b>Ca sĩ</b>", "url": TRACK_URL, "live": True})
        html = self.page()
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<b>Ca sĩ", html)

    def test_only_song_artist_and_link_reach_the_page(self):
        fake = FakeSpotify()
        with mock.patch.object(spotify.urllib.request, "urlopen", fake):
            client = spotify.Spotify("id-gia", REFRESH, Path(_tmp.name) / "khong-luu.json")
            with mock.patch.object(dich_vu, "spotify_client", client):
                html = self.page()
        self.assertIn("Diễm Xưa - Khánh Ly, Trịnh Công Sơn", html)
        self.assertIn(TRACK_URL, html)
        for secret in ["TEN-ALBUM-BI-MAT", "anh-bia", "TEN-THIET-BI-BI-MAT", "scdn.co", ACCESS, REFRESH]:
            self.assertNotIn(secret, html)

    def test_song_comes_with_spotify_logo_and_link_on_both_pages(self):
        self.use(TRACK)
        for path in ["/", "/dang-dien-ra"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn("Diễm Xưa - Khánh Ly", html)
                self.assertEqual(html.count(f'href="{TRACK_URL}" target="_blank" rel="noopener nofollow"'), 2)
                self.assertIn("/static/spotify-logo.svg", html)
                self.assertIn('alt="Spotify"', html)
                self.assertIn("LISTEN ON SPOTIFY", html)
                width = int(re.search(r'spotify-logo\.svg[^>]*width="(\d+)"', html).group(1))
                self.assertGreaterEqual(width, 70)

    def test_paused_song_has_its_own_label_logo_and_link(self):
        self.use({**TRACK, "live": False, "paused": True})
        html = self.page()
        self.assertIn("Diễm Xưa - Khánh Ly", html)
        self.assertIn('<span class="live-tag live-tag-past">tạm dừng</span>', html)
        self.assertNotIn(">đang phát<", html)
        self.assertNotIn("vừa nghe", html)
        self.assertIn("spotify-logo.svg", html)
        self.assertIn("LISTEN ON SPOTIFY", html)

    def test_typed_text_wins_over_a_paused_song(self):
        self.type_listening("Chữ tôi đã gõ")
        self.use({**TRACK, "live": False, "paused": True})
        html = self.page()
        self.assertIn("Chữ tôi đã gõ", html)
        self.assertNotIn("tạm dừng", html)

    def test_pausing_changes_the_key_so_the_label_updates(self):
        self.use(TRACK)
        playing = self.client.get("/dang-nghe.json").get_json()
        self.use({**TRACK, "live": False, "paused": True})
        paused = self.client.get("/dang-nghe.json").get_json()
        self.assertNotEqual(playing["key"], paused["key"])
        self.assertIn("tạm dừng", paused["html"])

    def test_live_address_gives_the_same_block_as_the_page(self):
        self.use(TRACK)
        response = self.client.get("/dang-nghe.json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        data = response.get_json()
        self.assertTrue(data["playing"])
        self.assertIn("Diễm Xưa - Khánh Ly", data["html"])
        self.assertIn("spotify-logo.svg", data["html"])
        self.assertIn("LISTEN ON SPOTIFY", data["html"])
        self.assertEqual(data["html"].count(f'href="{TRACK_URL}"'), 2)
        for path in ["/", "/dang-dien-ra"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn('data-listening="/dang-nghe.json"', html)
                self.assertIn(f'data-listening-key="{escape(data["key"])}"', html)

    def test_live_address_changes_key_when_the_song_changes(self):
        self.use(TRACK)
        first = self.client.get("/dang-nghe.json").get_json()["key"]
        self.use({**TRACK, "url": TRACK_URL + "?doi=1"})
        self.assertNotEqual(self.client.get("/dang-nghe.json").get_json()["key"], first)

    def test_live_address_falls_back_to_typed_text_and_escapes(self):
        self.type_listening("<b>Chữ tôi đã gõ</b>")
        self.use(None)
        data = self.client.get("/dang-nghe.json").get_json()
        self.assertFalse(data["playing"])
        self.assertIn("&lt;b&gt;Chữ tôi đã gõ", data["html"])
        self.assertNotIn("spotify", data["html"].lower())

    def test_live_address_escapes_song_names(self):
        self.use({"song": "<script>alert(1)</script>", "artist": "<b>Ca sĩ</b>", "url": TRACK_URL, "live": True})
        html = self.client.get("/dang-nghe.json").get_json()["html"]
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<b>Ca sĩ", html)

    def test_pages_do_not_ask_again_when_spotify_is_off(self):
        for path in ["/", "/dang-dien-ra"]:
            with self.subTest(path=path):
                self.assertNotIn("data-listening", self.client.get(path).get_data(as_text=True))

    def test_logo_file_is_the_official_green_shape_with_nothing_extra(self):
        response = self.client.get("/static/spotify-logo.svg")
        self.addCleanup(response.close)
        svg = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(svg.count("<path"), 4)
        self.assertEqual(re.findall(r'fill="([^"]+)"', svg), ["#1ed760"])
        for banned in ["<script", "<style", "href", "onload"]:
            self.assertNotIn(banned, svg)

    def test_logo_sits_on_solid_black_with_clear_space(self):
        css = (Path(site.__file__).parent / "static" / "style.css").read_text(encoding="utf-8")
        block = re.search(r"\.spotify-credit \{(.*?)\}", css, re.S).group(1)
        self.assertIn("background: #000;", block)
        self.assertIn("padding: 14px;", block)
        self.assertIn("gap: 14px;", block)

    def test_no_new_script_and_csp_is_unchanged(self):
        self.use(TRACK)
        response = self.client.get("/dang-dien-ra")
        html = response.get_data(as_text=True)
        scripts = sorted(name for name in ["site.js", "rain.js", "anim.js"] if f"/static/{name}" in html)
        self.assertEqual(scripts, ["anim.js", "rain.js", "site.js"])
        self.assertEqual(html.count("<script"), 5)  # dau-trang, site, rain, anim và terminal.js (dòng lệnh)
        # Spotify chỉ được phép làm khung nhúng (trình phát), không được chạy script hay tải ảnh trên trang.
        policy = response.headers["Content-Security-Policy"]
        self.assertEqual(policy.count("spotify"), 1)
        self.assertIn("frame-src https://open.spotify.com;", policy)
        self.assertNotIn("style=", html)


class PrivacyPageTests(SiteTestCase):
    def page(self):
        response = self.client.get("/rieng-tu")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_every_page_links_to_it(self):
        for path in ["/", "/dang-dien-ra", "/doc-tin", "/so-luu-but", "/rieng-tu", "/khong-co-trang-nay"]:
            with self.subTest(path=path):
                self.assertIn('href="/rieng-tu"', self.client.get(path).get_data(as_text=True))

    def test_it_says_what_spotify_requires(self):
        html = self.page()
        for wording in [
            "user-read-currently-playing",  # Xin quyền gì
            "https://www.spotify.com/account/apps/",  # Cách ngắt kết nối
            "site_session",  # Cookie gì
            "Cloudflare",  # Ai xử lý dữ liệu
            "bên thụ hưởng thứ ba",
            "không được dịch ngược",
            "không được sửa đổi",
            "tự chịu trách nhiệm",
            "khả năng thương mại",
        ]:
            with self.subTest(wording=wording):
                self.assertIn(wording, html)

    def test_it_is_written_without_the_long_dash(self):
        self.assertNotIn("\u2014", self.page())


class LoginScriptTests(unittest.TestCase):
    def test_only_the_two_scopes_are_requested(self):
        self.assertEqual(spotify_login.SCOPE, "user-read-currently-playing user-read-recently-played")
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(spotify_login.authorize_link("id", "thu", "st")).query)
        self.assertEqual(query["scope"], ["user-read-currently-playing user-read-recently-played"])
        self.assertEqual(query["redirect_uri"], ["http://127.0.0.1:8888/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["response_type"], ["code"])
        self.assertNotIn("client_secret", query)

    def test_redirect_uses_a_loopback_address_not_localhost(self):
        self.assertNotIn("localhost", spotify_login.REDIRECT_URI)

    def test_pkce_values_match_the_rules(self):
        verifier = spotify_login.make_verifier()
        self.assertTrue(43 <= len(verifier) <= 128)
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(spotify_login.make_challenge(verifier), expected)

    def test_token_goes_through_stdin_not_the_command_line(self):
        done = mock.Mock(returncode=0, stdout="2\n")
        with mock.patch.object(spotify_login.subprocess, "run", return_value=done) as run:
            spotify_login.write_env_on_mini("ma-app", REFRESH)
        command = run.call_args.args[0]
        self.assertNotIn(REFRESH, " ".join(command))
        self.assertEqual(run.call_args.kwargs["input"], f"SPOTIFY_CLIENT_ID=ma-app\nSPOTIFY_REFRESH_TOKEN={REFRESH}\n")
        self.assertIn("IdentitiesOnly=yes", command)

    def test_restart_needs_no_sudo_and_reports_failure(self):
        self.assertNotIn("sudo", spotify_login.REMOTE_RESTART)
        done = mock.Mock(returncode=0)
        with mock.patch.object(spotify_login.subprocess, "run", return_value=done) as run:
            self.assertTrue(spotify_login.restart_site_on_mini())
        self.assertIn("IdentitiesOnly=yes", run.call_args.args[0])
        with mock.patch.object(spotify_login.subprocess, "run", return_value=mock.Mock(returncode=1)):
            self.assertFalse(spotify_login.restart_site_on_mini())
        with mock.patch.object(spotify_login.subprocess, "run", side_effect=OSError):
            self.assertFalse(spotify_login.restart_site_on_mini())

    def test_failed_write_stops_without_showing_the_token(self):
        for done in [mock.Mock(returncode=1, stdout=""), mock.Mock(returncode=0, stdout="0\n")]:
            with mock.patch.object(spotify_login.subprocess, "run", return_value=done):
                with self.assertRaises(SystemExit) as stopped:
                    spotify_login.write_env_on_mini("ma-app", REFRESH)
            self.assertNotIn(REFRESH, str(stopped.exception))


if __name__ == "__main__":
    unittest.main()


REAL_ID = "4uLU6hMCjMI75M1A2tKUQC"


class SpotifyPlayerTests(SiteTestCase):
    def tearDown(self):
        run_sql("UPDATE now_fields SET value = ''")
        super().tearDown()

    def page(self, url, path="/dang-dien-ra"):
        track = {"song": "Diễm Xưa", "artist": "Khánh Ly", "url": url, "live": True}
        with mock.patch.object(dich_vu.spotify_client, "current_track", return_value=track):
            return self.client.get(path).get_data(as_text=True)

    def test_embed_link_only_for_real_track_links(self):
        self.assertEqual(site.spotify_embed(f"https://open.spotify.com/track/{REAL_ID}"),
                         f"https://open.spotify.com/embed/track/{REAL_ID}?theme=0")
        self.assertEqual(site.spotify_embed(f"https://open.spotify.com/track/{REAL_ID}?si=abc"),
                         f"https://open.spotify.com/embed/track/{REAL_ID}?theme=0")
        self.assertEqual(site.spotify_embed(f"https://open.spotify.com/intl-vi/track/{REAL_ID}"),
                         f"https://open.spotify.com/embed/track/{REAL_ID}?theme=0")
        for bad in ["", TRACK_URL, f"https://open.spotify.com/album/{REAL_ID}",
                    f"https://evil.example/track/{REAL_ID}", f"http://open.spotify.com/track/{REAL_ID}",
                    f'https://open.spotify.com/track/{REAL_ID}"><script>']:
            with self.subTest(url=bad):
                self.assertEqual(site.spotify_embed(bad), "")

    def test_button_but_no_player_until_clicked(self):
        for path in ["/dang-dien-ra", "/"]:
            with self.subTest(path=path):
                html = self.page(f"https://open.spotify.com/track/{REAL_ID}", path)
                self.assertIn(f'data-spotify-play="https://open.spotify.com/embed/track/{REAL_ID}?theme=0"', html)
                self.assertIn("Nghe bài này", html)
                # Chưa bấm thì không có khung Spotify nào, nên không tải gì từ Spotify.
                self.assertNotIn("<iframe", html)
                self.assertNotIn("style=", html)
                self.assertIn("LISTEN ON SPOTIFY", html)

    def test_no_button_for_odd_link(self):
        self.assertNotIn("data-spotify-play", self.page(TRACK_URL))

    def test_script_only_embeds_spotify(self):
        code = (site.BASE_DIR / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn('url.indexOf("https://open.spotify.com/embed/track/") !== 0', code)
        self.assertIn("function setupSpotifyPlayer()", code)
