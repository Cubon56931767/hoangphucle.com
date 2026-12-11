"""Kiểm tra bảng giá chạy dưới thanh menu (bang_chay.py, templates/_bang_chay.html, frontend/src/bang-chay.ts).

Số giả đặt thẳng vào peek() của từng nguồn, nên không bao giờ gọi mạng.
"""
import json
import math
import re
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import bang_chay
import market
import prices
from flask import render_template_string
from test_app import SiteTestCase, patch_site, run_sql, site
from test_market import CODES, COINGECKO, PNJ, VCB, VPS
import dich_vu

ROOT = site.BASE_DIR
VN_INDEX = {"value": "1.741,62", "change": "-0,80%", "direction": "down", "spark": "▁█", "date": "13/11/2026",
            "stamp": 0}
VN30 = {"value": "1.850,12", "change": "+0,85%", "direction": "up", "spark": "▁█", "date": "13/11/2026", "stamp": 0}
FETCHED = datetime(2026, 11, 16, 10, 38, 15, tzinfo=prices.TIMEZONE)


def filled(data):
    return {"data": data, "fetched_at": FETCHED}


class FakeFeed:
    """Nguồn giả: peek() trả số đã định, nudge() chỉ ghi lại lần được nhờ."""

    def __init__(self, value):
        self.value = value
        self.peeks = 0
        self.nudges = []

    def peek(self):
        self.peeks += 1
        return self.value

    def current(self):
        return self.value

    def nudge(self, at_least=0):
        self.nudges.append(at_least)


class BangChayCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        site.bang_chay_ticker.clear()
        self.addCleanup(site.bang_chay_ticker.clear)
        self.addCleanup(run_sql, "DELETE FROM macro_auto")

    def fakes(self, **parts):
        """Đặt số giả vào các nguồn. Không truyền phần nào thì nguồn đó coi như chưa có số."""
        board = dich_vu.price_board
        feeds = {name: FakeFeed(parts.get(name)) for name in ("index", "stocks", "fx", "gold", "crypto")}
        quote = parts.get("vnindex")
        self.market = FakeFeed({**quote, "stamp": time.time()} if quote else None)
        patches = [mock.patch.object(board, name, feed) for name, feed in feeds.items()]
        patches.append(mock.patch.object(dich_vu, "market_client", self.market))
        patches.append(patch_site("vn30_codes", lambda: list(CODES)))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.feeds = feeds
        return feeds

    def full(self):
        return self.fakes(
            vnindex=VN_INDEX,
            index=filled(VN30),
            stocks=filled(prices.parse_stocks(VPS, CODES)),
            fx=filled(prices.parse_fx(VCB)),
            gold=filled(prices.parse_gold(PNJ)),
            crypto=filled(prices.parse_crypto(COINGECKO)),
        )

    def bar_html(self, path="/", client=None):
        html = (client or self.client).get(path).get_data(as_text=True)
        match = re.search(r'<div class="bang-chay".*?</button>\s*</div>', html, re.S)
        return html, match.group(0) if match else None


class EndpointTests(BangChayCase):
    def test_shape_from_cached_numbers(self):
        self.full()
        today = date.today().isoformat()
        run_sql("INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES ('goods', ?, 1, 1)",
                json.dumps({"GEN1ST_BRENT_OIL": {"close": 74.12, "day": today, "percent": -0.85}}))
        response = self.client.get("/bang-chay.json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        data = response.get_json()
        self.assertEqual(set(data), {"items", "live", "status", "refresh", "generated_at"})
        self.assertIsInstance(data["live"], bool)
        self.assertIn(data["refresh"], (bang_chay.REFRESH_LIVE, bang_chay.REFRESH_IDLE))
        items = {item["key"]: item for item in data["items"]}
        self.assertEqual(list(items), ["vnindex", "vn30", "usd", "sjc", "btc", "tang", "giam", "brent"])
        for item in data["items"]:
            with self.subTest(key=item["key"]):
                self.assertEqual(set(item), {"key", "label", "note", "value", "change", "direction", "word",
                                             "as_of", "href"})
                self.assertIn(item["direction"], ("up", "down", "flat"))
                self.assertTrue(item["href"].startswith("/") and not item["href"].startswith("//"))
                self.assertTrue(item["as_of"])
        self.assertEqual(items["vnindex"], {**items["vnindex"], "label": "VN-Index", "value": "1.741,62",
                                            "change": "-0,80%", "direction": "down", "word": "giảm",
                                            "href": "/thi-truong"})
        self.assertEqual(items["vn30"]["as_of"], "2026-11-16T10:38:15+07:00")
        self.assertEqual(items["vn30"]["href"], "/thi-truong#vn30")
        self.assertEqual((items["usd"]["value"], items["usd"]["note"], items["usd"]["change"]), ("26.340", "VCB bán", ""))
        self.assertEqual(items["sjc"]["value"], "86,5 triệu")
        self.assertEqual((items["btc"]["value"], items["btc"]["change"], items["btc"]["direction"]),
                         ("101.234 USD", "+1,23%", "up"))
        # FPT kịch trần (+7%) là mã tăng nhất; VCB chưa khớp lệnh nên không tính; HPG giảm nhất.
        self.assertEqual((items["tang"]["label"], items["tang"]["change"], items["tang"]["direction"],
                          items["tang"]["href"]), ("FPT", "+7,00%", "up", "/thi-truong/FPT"))
        self.assertEqual((items["giam"]["label"], items["giam"]["value"], items["giam"]["direction"]),
                         ("HPG", "26,50", "down"))
        self.assertEqual((items["brent"]["value"], items["brent"]["change"], items["brent"]["as_of"],
                          items["brent"]["href"]), ("74,12 USD", "-0,85%", today, "/vi-mo#hang-hoa"))

    def test_out_of_hours(self):
        self.full()
        with mock.patch("prices.in_session", return_value=False):
            data = self.client.get("/bang-chay.json").get_json()
            site.bang_chay_ticker.clear()
            _, bar = self.bar_html()
        self.assertEqual((data["live"], data["status"], data["refresh"]), (False, "Ngoài giờ", bang_chay.REFRESH_IDLE))
        self.assertIn('data-live="0"', bar)
        self.assertIn(">Ngoài giờ<", bar)
        with mock.patch("prices.in_session", return_value=True):
            site.bang_chay_ticker.clear()
            data = self.client.get("/bang-chay.json").get_json()
        self.assertEqual((data["live"], data["status"], data["refresh"]), (True, "Đang giao dịch", bang_chay.REFRESH_LIVE))

    def test_answer_is_kept_a_few_seconds(self):
        self.full()
        first = self.client.get("/bang-chay.json").get_data()
        second = self.client.get("/bang-chay.json").get_data()
        self.assertEqual(first, second)
        self.assertEqual(self.feeds["gold"].peeks, 1)
        site.bang_chay_ticker._cached_at -= bang_chay.CACHE_SECONDS + 1
        self.client.get("/bang-chay.json")
        self.assertEqual(self.feeds["gold"].peeks, 2)

    def test_viewer_nudges_sources_but_page_views_do_not(self):
        self.full()
        self.client.get("/so-luu-but")
        # Vẽ trang chỉ được nhờ nguồn chưa hỏi lần nào (math.inf), không bao giờ nhờ theo nhịp.
        self.assertEqual(self.feeds["stocks"].nudges, [math.inf])
        self.assertEqual(self.market.nudges, [math.inf])
        for _ in range(3):
            self.client.get("/lien-he")
        self.assertEqual(self.feeds["stocks"].nudges, [math.inf])
        self.client.get("/bang-chay.json")
        self.assertEqual(self.feeds["stocks"].nudges, [math.inf, bang_chay.MIN_AGE])
        for name in ("index", "fx", "gold", "crypto"):
            self.assertEqual(self.feeds[name].nudges[-1], bang_chay.MIN_AGE, name)
        # Khách khác hỏi ngay sau đó: không nhờ thêm, dùng câu trả lời đã giữ.
        self.client.get("/bang-chay.json")
        self.assertEqual(self.feeds["stocks"].nudges, [math.inf, bang_chay.MIN_AGE])

    def test_missing_or_broken_parts_are_skipped(self):
        self.fakes(gold=filled({"rows": [{"name": "Nhẫn Trơn PNJ 999.9", "buy": 83e6, "sell": 84.8e6}], "time": ""}),
                   crypto={"data": "hỏng", "fetched_at": FETCHED}, fx=filled(prices.parse_fx(VCB)))
        with self.assertLogs("site.bang_chay", "WARNING"):
            data = self.client.get("/bang-chay.json").get_json()
        # Không có dòng SJC thì không lấy dòng vàng khác; tiền điện tử lỗi thì bỏ, tỷ giá vẫn còn.
        self.assertEqual([item["key"] for item in data["items"]], ["usd"])

    def test_usd_falls_back_to_macro_table_and_hides_stale_numbers(self):
        self.fakes()
        today = date.today()
        run_sql("INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES ('fx', ?, 1, 1)",
                json.dumps({"close": 25400.0, "day": today.isoformat(), "percent": 0.12}))
        run_sql("INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES ('goods', ?, 1, 1)",
                json.dumps({"GEN1ST_BRENT_OIL": {"close": 74.0, "day": (today - timedelta(days=30)).isoformat(),
                                                 "percent": 1.0}}))
        items = self.client.get("/bang-chay.json").get_json()["items"]
        self.assertEqual([item["key"] for item in items], ["usd"])
        self.assertEqual((items[0]["value"], items[0]["note"], items[0]["change"], items[0]["href"]),
                         ("25.400", "thị trường", "+0,12%", "/vi-mo#ty-gia"))


class NoNetworkTests(BangChayCase):
    def test_no_network_when_market_disabled(self):
        self.assertFalse(dich_vu.price_board.stocks.enabled)
        self.assertFalse(dich_vu.market_client.enabled)
        with mock.patch("prices.http_get", side_effect=AssertionError("gọi mạng")) as http_get, \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("gọi mạng")) as urlopen, \
                mock.patch.object(threading.Thread, "start", side_effect=AssertionError("mở luồng")) as start:
            data = self.client.get("/bang-chay.json").get_json()
            site.bang_chay_ticker.clear()
            html = self.client.get("/").get_data(as_text=True)
        self.assertEqual(data["items"], [])
        self.assertNotIn('class="bang-chay"', html)
        http_get.assert_not_called()
        urlopen.assert_not_called()
        start.assert_not_called()

    def test_peek_never_fetches(self):
        called = []
        feed = prices.Feed("thử", lambda: called.append(1) or {"so": 1}, lambda: 0, 60)
        self.assertIsNone(feed.peek())
        self.assertIsNone(feed._worker)
        self.assertEqual(called, [])
        disabled = prices.Feed("thử", lambda: called.append(1), lambda: 0, 60, enabled=False)
        disabled.nudge(0)
        self.assertIsNone(disabled._worker)
        client = market.Market(enabled=True)
        with mock.patch.object(client, "_fetch", side_effect=AssertionError("gọi mạng")):
            self.assertIsNone(client.peek())
        self.assertIsNone(client._worker)

    def test_nudge_follows_the_feed_rhythm(self):
        called = []
        feed = prices.Feed("thử", lambda: called.append(1) or {"so": len(called)}, lambda: 10, 60)

        def settle():
            for _ in range(200):
                if feed._worker and not feed._worker.is_alive():
                    return
                time.sleep(0.01)

        feed.nudge(math.inf)  # Chưa hỏi lần nào: được hỏi một lần.
        settle()
        self.assertEqual(called, [1])
        self.assertEqual(feed.peek()["data"], {"so": 1})
        checked = feed._checked_at
        with mock.patch("prices.time.monotonic", return_value=checked + 30):
            feed.nudge(math.inf)  # Đã hỏi rồi: không hỏi nữa.
            feed.nudge(60)  # Mới 30 giây, dải giá chạy chờ ít nhất 60 giây.
            self.assertEqual(called, [1])
            feed.nudge(0)  # Quá nhịp 10 giây của nguồn.
            settle()
        self.assertEqual(called, [1, 1])


class BarTests(BangChayCase):
    def test_hidden_without_numbers(self):
        self.fakes()
        html, bar = self.bar_html()
        self.assertIsNone(bar)
        self.assertNotIn("Bảng giá chạy", html)

    def test_on_normal_pages(self):
        self.full()
        for path in ["/", "/so-luu-but", "/lien-he", "/vuon", "/khong-co-trang-nay"]:
            with self.subTest(path=path):
                html, bar = self.bar_html(path)
                self.assertIsNotNone(bar)
                # Ngay dưới thanh menu, trước nội dung chính.
                self.assertLess(html.index("</header>"), html.index('class="bang-chay"'))
                self.assertLess(html.index('class="bang-chay"'), html.index('<main id="main">'))

    def test_markup_is_accessible(self):
        self.full()
        _, bar = self.bar_html()
        self.assertIn('role="region" aria-label="Bảng giá chạy"', bar)
        self.assertIn('data-bang-chay="/bang-chay.json"', bar)
        self.assertRegex(bar, r'data-refresh="\d+"')
        static = re.search(r'<ul class="bc-ds" data-bc-list>(.*?)</ul>', bar, re.S).group(1)
        moving = re.search(r'<div class="bc-chay" aria-hidden="true" data-bc-track>(.*?)</div>', bar, re.S).group(1)
        # Danh sách đứng yên: mỗi ô một lần, có chữ tăng giảm cho trình đọc màn hình, bấm Tab tới được.
        self.assertEqual(static.count("data-bc-key="), 7)
        self.assertNotIn("tabindex", static)
        self.assertIn('<span class="sr-only" data-f="spoken">giảm 0,80%</span>', static)
        self.assertIn('href="/thi-truong/FPT"', static)
        # Bản chạy: hai bản giống hệt nhau, bị aria-hidden, không nhận Tab.
        copies = re.findall(r'<ul class="bc-day">(.*?)</ul>', moving, re.S)
        self.assertEqual(len(copies), 2)
        self.assertEqual(copies[0], copies[1])
        self.assertEqual(copies[0].count('tabindex="-1"'), 7)
        self.assertNotIn("sr-only", moving)
        # Nút ẩn chỉ hiện khi có JavaScript.
        self.assertIn('<button class="bc-an" type="button" data-bc-hide hidden aria-label="Ẩn bảng giá chạy"', bar)
        self.assertIn('<a class="bc-tt" href="/thi-truong">', bar)

    def test_no_inline_style_or_script(self):
        self.full()
        html, bar = self.bar_html()
        self.assertIsNotNone(bar)
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script"), 6)  # dau-trang, site, rain, anim, terminal.js (dòng lệnh) và choi/con-tro.js
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotRegex(bar, r"\son[a-z]+=")
        self.assertNotIn("\u2014", bar)

    def test_text_is_escaped(self):
        self.fakes(vnindex={**VN_INDEX, "value": "<b>1</b>", "change": '"><script>x</script>'})
        _, bar = self.bar_html()
        self.assertNotIn("<b>1</b>", bar)
        self.assertNotIn("<script>x", bar)
        self.assertIn("&lt;b&gt;1&lt;/b&gt;", bar)

    def test_absent_on_admin_english_and_offline_pages(self):
        self.full()
        for path in ["/admin", "/en", "/offline"]:
            with self.subTest(path=path):
                html, bar = self.bar_html(path)
                self.assertIsNone(bar)
                self.assertNotIn("bang-chay", html)
        self.login()
        _, bar = self.bar_html("/admin")
        self.assertIsNone(bar)
        _, bar = self.bar_html("/so-luu-but")
        self.assertIsNotNone(bar, "Chủ trang xem trang công khai vẫn thấy dải.")

    def test_absent_with_an_old_design(self):
        self.full()
        self.client.get("/luu-tru/2026-terminal")
        _, bar = self.bar_html("/so-luu-but")
        self.assertIsNone(bar, "CSS của giao diện cũ không có kiểu cho dải.")

    def test_a_page_can_switch_it_off(self):
        self.full()
        page = '{% extends "base.html" %}{% block bang_chay %}{% endblock %}{% block content %}Trình chiếu{% endblock %}'
        with site.app.test_request_context("/trinh-chieu"):
            html = render_template_string(page)
        self.assertIn("Trình chiếu", html)
        self.assertNotIn("bang-chay", html)


class SourceTests(unittest.TestCase):
    def test_css_is_wired_and_respects_settings(self):
        index = (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8")
        self.assertIn('@import "./pages/bang-chay.css";', index)
        css = (ROOT / "frontend" / "styles" / "pages" / "bang-chay.css").read_text(encoding="utf-8")
        for rule in ("@media (prefers-reduced-motion: reduce)", 'html[data-motion="reduce"] .bc-chay',
                     "html.reader .bang-chay", 'html[data-bang-chay="an"] .bang-chay', "@media print",
                     "var(--board-up)", "var(--board-down)", "var(--board-ref)", "animation-play-state: paused",
                     "translate3d(-50%, 0, 0)"):
            self.assertIn(rule, css)
        # Chỉ chạy bằng transform, không đổi left hay margin (đỡ tốn máy, không giật trang).
        keyframes = re.search(r"@keyframes bc-chay \{(.*?)\n\}", css, re.S).group(1)
        self.assertNotRegex(keyframes, r"\b(left|margin|width)\s*:")

    def test_script_is_safe(self):
        source = (ROOT / "frontend" / "src" / "bang-chay.ts").read_text(encoding="utf-8")
        # Mọi chữ đi qua textContent: không dựng HTML từ chuỗi, không gắn style vào thẻ.
        self.assertIsNone(re.search(r"\.(innerHTML|outerHTML|insertAdjacentHTML)\b|setAttribute\(\"style\"", source))
        self.assertIn("try {\n    if (hidden) localStorage.setItem(HIDE_KEY", source)
        self.assertIn('document.visibilityState === "visible"', source)
        self.assertIn("IntersectionObserver", source)
        self.assertIn("2 ** failures", source)
        self.assertNotIn("\u2014", source)
        main = (ROOT / "frontend" / "src" / "main.tsx").read_text(encoding="utf-8")
        self.assertIn('import { setupBangChay } from "./bang-chay";', main)
        # Số tự nhảy không phải hiệu ứng: chạy cả khi khách giảm chuyển động.
        self.assertLess(main.index("run(setupBangChay);"), main.index("if (!reduce) {"))
        # site.js ẩn dải ngay trong <head> nếu khách đã bấm ẩn, để trang không giật.
        self.assertIn('if (recall("an-bang-chay") === "1") document.documentElement.dataset.bangChay = "an";',
                      (ROOT / "static" / "site.js").read_text(encoding="utf-8"))

    def test_no_long_dash(self):
        for path in [ROOT / "bang_chay.py", ROOT / "templates" / "_bang_chay.html",
                     ROOT / "frontend" / "styles" / "pages" / "bang-chay.css", ROOT / "tests" / "test_bang_chay.py"]:
            with self.subTest(path=path.name):
                self.assertNotIn("\u2014", path.read_text(encoding="utf-8"))
