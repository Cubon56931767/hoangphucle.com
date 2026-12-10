"""Kiểm tra đợt nâng cấp giao diện Studio + Terminal 2026 và các tính năng tương tác mới."""
import json
from pathlib import Path
from unittest import mock

import og_image
import prices
import spotify
import weather
from test_app import SiteTestCase, run_sql, site
from test_market import CODES, VPS, filled
from flask import get_template_attribute
import dich_vu

ROOT = site.BASE_DIR


class RedesignTests(SiteTestCase):
    def test_self_hosted_fonts_and_csp(self):
        fonts_dir = ROOT / "static" / "fonts"
        self.assertTrue((fonts_dir / "LICENSE.txt").is_file())
        woffs = list(fonts_dir.glob("*.woff2"))
        self.assertGreaterEqual(len(woffs), 6)
        total_bytes = sum(f.stat().st_size for f in woffs)
        self.assertLess(total_bytes, 120 * 1024)
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn("font-family: \"Be Vietnam Pro\"", css)
        self.assertIn("font-family: \"JetBrains Mono\"", css)
        self.assertIn("font-src 'self';", site.CSP)
        for woff in woffs:
            res = self.client.get(f"/static/fonts/{woff.name}")
            self.assertEqual(res.status_code, 200)
            res.close()

    def test_design_archive_switches_to_2026_terminal_and_back(self):
        archived_css = ROOT / "static" / "luu-tru" / "2026-terminal.css"
        self.assertTrue(archived_css.is_file())
        archive_html = self.client.get("/luu-tru").get_data(as_text=True)
        self.assertIn("Dùng lại giao diện Terminal", archive_html)
        self.assertIn('href="/luu-tru/2026-terminal"', archive_html)
        self.client.get("/luu-tru/2026-terminal")
        home_old = self.client.get("/").get_data(as_text=True)
        self.assertIn("/static/luu-tru/2026-terminal.css", home_old)
        self.assertIn("Về giao diện hiện tại", home_old)
        self.client.get("/luu-tru/hien-tai")
        home_new = self.client.get("/").get_data(as_text=True)
        self.assertIn("/static/style.css", home_new)

    def test_theme_tokens_and_display_settings_dialog(self):
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn("@view-transition", css)
        self.assertIn('html[data-accent="emerald"]', css)
        self.assertIn('html[data-font-size="lg"]', css)
        self.assertIn('html[data-motion="reduce"]', css)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-settings-dialog", html)
        self.assertIn('data-accent-choice="emerald"', html)
        self.assertIn('data-fontsize-choice="lg"', html)
        self.assertIn("data-motion-toggle", html)
        self.assertIn("data-sound-toggle", html)
        self.assertIn("data-mobile-nav", html)
        code = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn('return THEME_MODES.indexOf(saved) === -1 ? "dark" : saved;', code)

    def test_theme_button_toggles_two_states_and_auto_lives_in_settings(self):
        html = self.client.get("/").get_data(as_text=True)
        for mode in ("dark", "light", "auto"):
            self.assertIn(f'data-theme-choice="{mode}"', html)
        code = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        # Nút chỉ đổi giữa tối và sáng theo màu đang hiện, nên lần bấm nào cũng thấy đổi.
        self.assertIn('var targetMode = showing === "light" ? "dark" : "light";', code)
        # Hiệu ứng chạy trễ vẫn đổi theo lần bấm mới nhất, không đè lên nó.
        self.assertIn("setTheme(requestedTheme || targetMode);", code)
        # Bấm khi hiệu ứng lần trước chưa xong thì đổi ngay, không bị nuốt mất.
        self.assertIn('var busy = document.documentElement.classList.contains("vt-theme-circle");', code)
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"::view-transition\s*\{\s*pointer-events:\s*none;")
        # Chế độ tự động được lưu lại, tải lại trang không quay về tối.
        self.assertIn("remember(THEME_KEY, mode);", code)

    def test_status_hub_and_song_json(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-status-hub", html)
        self.assertIn('data-hub-url="/song.json"', html)
        self.assertIn("facts-timeline", html)
        res = self.client.get("/song.json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["Cache-Control"], "no-store")
        data = res.get_json()
        self.assertIn("listening", data)
        self.assertIn("server", data)
        self.assertIn("weather", data)
        self.assertIn("vn_time", data)
        self.assertNotIn("spotify", res.get_data(as_text=True).lower())

    def test_weather_module_and_coordinates(self):
        self.assertEqual(weather.normalize_coords(None, None), (10.82, 106.63, "TP.HCM"))
        self.assertEqual(weather.normalize_coords("21.0285", "105.8542"), (21.03, 105.85, "Vị trí của bạn"))
        self.assertEqual(weather.normalize_coords("999", "0"), (10.82, 106.63, "TP.HCM"))
        sample = json.dumps({"current": {"temperature_2m": 31.44, "weather_code": 2}})
        parsed = weather.parse_open_meteo(sample, label="TP.HCM")
        self.assertEqual(parsed, {"city": "TP.HCM", "temp_c": 31.4, "code": 2, "desc": "Mây rải rác", "live": True})
        self.assertIsNone(weather.parse_open_meteo("khong phai json"))

    def test_spotify_progress_bar_when_present(self):
        payload = json.dumps({
            "is_playing": True,
            "currently_playing_type": "track",
            "progress_ms": 42000,
            "item": {
                "type": "track",
                "name": "Diễm Xưa",
                "duration_ms": 180000,
                "artists": [{"name": "Khánh Ly"}],
                "external_urls": {"spotify": "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC"},
            },
        })
        track = spotify.parse_track(payload)
        self.assertEqual(track["progress_ms"], 42000)
        self.assertEqual(track["duration_ms"], 180000)
        with site.app.test_request_context("/"):
            rendered = str(get_template_attribute("_spotify.html", "now_playing")(track))
        self.assertIn('<progress class="spotify-progress" value="42000" max="180000"></progress>', rendered)
        self.assertIn('class="eq-bars"', rendered)
        self.assertNotIn("style=", rendered)

    def test_guestbook_reactions_and_rate_limit(self):
        run_sql(
            "INSERT INTO messages (name, body, status, created_at) VALUES ('Lan', 'Trang đẹp quá', 'approved', ?)",
            site.utc_now(),
        )
        msg_id = self.only_message_id()
        html = self.client.get("/so-luu-but").get_data(as_text=True)
        self.assertIn(f'action="/so-luu-but/{msg_id}/tha-tim"', html)
        self.assertIn("tilt-1", html)
        token = self.token("/so-luu-but")
        res = self.client.post(
            f"/so-luu-but/{msg_id}/tha-tim",
            data={"csrf_token": token},
            headers={"Accept": "application/json", "CF-Connecting-IP": "198.51.100.88"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"id": msg_id, "likes": 1})
        # Gửi kiểu form thường (không JS) thì chuyển hướng về lời nhắn.
        res2 = self.client.post(
            f"/so-luu-but/{msg_id}/tha-tim",
            data={"csrf_token": token},
            headers={"CF-Connecting-IP": "198.51.100.88"},
        )
        self.assertEqual(res2.status_code, 302)
        self.assertEqual(run_sql("SELECT likes FROM messages WHERE id = ?", msg_id)[0][0], 2)

    def test_market_heatmap_and_bookshelf_and_server_and_404(self):
        snapshot = {
            "index": None,
            "stocks": filled(prices.parse_stocks(VPS, CODES)),
            "codes": CODES,
            "gold": None,
            "fx": None,
            "crypto": None,
            "live": True,
        }
        with mock.patch.object(dich_vu.price_board, "snapshot", return_value=snapshot):
            market_html = self.client.get("/thi-truong").get_data(as_text=True)
        # Lưới ô VN30 cũ đã gộp vào bản đồ nhiệt thị trường (chip VN30, tests/test_ban_do_nhiet.py); bảng VN30 vẫn tô màu trần.
        self.assertIn('<tr class="board-ceil" data-row="s:FPT">', market_html)
        self.assertNotIn("style=", market_html)

        run_sql(
            "INSERT INTO books (title, author, status, score, created_at) VALUES ('Tâm lý học tiền bạc', 'Morgan Housel', 'read', 9, ?)",
            site.utc_now(),
        )
        books_html = self.client.get("/tu-sach").get_data(as_text=True)
        self.assertIn("bookshelf-rack", books_html)
        self.assertIn("book-spine spine-1", books_html)
        self.assertNotIn("style=", books_html)

        server_html = self.client.get("/may-chu").get_data(as_text=True)
        self.assertIn("ecg-svg", server_html)
        self.assertIn("commit-graph", server_html)
        self.assertNotIn("style=", server_html)

        err_html = self.client.get("/trang-khong-ton-tai").get_data(as_text=True)
        self.assertIn("error-404-stage", err_html)
        self.assertIn('action="/tim"', err_html)
        self.assertIn('href="/ngau-nhien"', err_html)
        self.assertNotIn("style=", err_html)

    def test_og_image_section_accents(self):
        self.assertEqual(og_image._accent_for("cd thi-truong", "Thị trường"), (16, 219, 139))
        self.assertEqual(og_image._accent_for("cat vuon/a.txt", "Vườn ghi chú"), (45, 212, 191))
        self.assertEqual(og_image._accent_for("cat README.txt", ""), (61, 255, 122))

    def test_no_em_dash_or_inline_style_anywhere(self):
        for tpl in (ROOT / "templates").glob("*.html"):
            text = tpl.read_text(encoding="utf-8")
            self.assertNotIn("—", text, tpl.name)
            self.assertNotIn("style=", text, tpl.name)
        for f in (
            ROOT / "weather.py",
            ROOT / "spotify.py",
            ROOT / "og_image.py",
            ROOT / "static" / "site.js",
            ROOT / "static" / "style.css",
        ):
            self.assertNotIn("—", f.read_text(encoding="utf-8"), f.name)

    def test_nav_pill_shape_and_glow(self):
        css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
        # --r-pill đổi thành --radius-pill ngày 17/11/2026 (tests/test_don_css.py); chấp nhận cả bản build cũ.
        self.assertRegex(css, r"\.nav-glow\s*\{[^}]*border-radius:\s*var\(--(r|radius)-pill\)")
        self.assertRegex(css, r"\.site-nav\s+a\s*\{[^}]*border-radius:\s*var\(--(r|radius)-pill\)")
        self.assertRegex(css, r"\.theme-toggle,\n\.palette-open \{\n  border-radius: var\(--(r|radius)-pill\);")


