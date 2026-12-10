"""Kiểm tra danh mục mô phỏng, báo giá qua Telegram, tìm kiếm toàn trang, trang CV và nút mạng xã hội."""
import sqlite3
import unittest
from datetime import datetime
from unittest import mock

import alerts
import portfolio
import prices
import search
import telegram
from test_app import SiteTestCase, run_sql, site
import dich_vu

TABLES = ("paper_trades", "price_alerts", "cv_entries", "contact_links", "garden_notes", "til", "picks", "books",
          "library_files", "settings")


def trade(day, code, side, qty, price, number=0):
    return {"id": number, "traded_on": day, "code": code, "side": side, "qty": qty, "price": price}


def quote(code, price, ref=None, matched=True):
    return {"code": code, "price": price, "ref": ref or price, "matched": matched, "state": "up"}


class PortfolioMathTests(unittest.TestCase):
    def test_buy_then_sell(self):
        trades = [
            trade("2026-10-01", "FPT", "buy", 100, 100.0, 1),
            trade("2026-10-02", "FPT", "buy", 100, 120.0, 2),
            trade("2026-10-03", "FPT", "sell", 100, 130.0, 3),
        ]
        state = portfolio.replay(trades, 100_000_000)
        holding = state["holdings"][0]
        # Giá vốn bình quân 110 nghìn, cộng phí mua 0,15%.
        self.assertAlmostEqual(holding.avg, 110 * 1.0015)
        self.assertEqual(holding.qty, 100)
        sell = 100 * 130_000
        self.assertAlmostEqual(state["realized"], sell * (1 - 0.0025) - 100 * 110_000 * 1.0015)
        self.assertAlmostEqual(state["cash"], 100_000_000 - 22_000_000 * 1.0015 + sell * 0.9975)

    def test_refuses_impossible_trades(self):
        with self.assertRaises(portfolio.TradeError):
            portfolio.replay([trade("2026-10-01", "FPT", "sell", 10, 100.0)], 100_000_000)
        with self.assertRaisesRegex(portfolio.TradeError, "Không đủ tiền"):
            portfolio.replay([trade("2026-10-01", "FPT", "buy", 10_000, 120.0)], 100_000_000)

    def test_summary_uses_quotes(self):
        trades = [trade("2026-10-01", "FPT", "buy", 100, 100.0), trade("2026-10-01", "XYZ", "buy", 100, 10.0)]
        result = portfolio.summary(trades, 100_000_000, {"FPT": quote("FPT", 110.0)})
        fpt, xyz = result["rows"]
        self.assertAlmostEqual(fpt["pnl"], 11_000_000 - 10_000_000 * 1.0015)
        self.assertIsNone(xyz["price"])
        self.assertTrue(result["unpriced"])
        self.assertGreater(result["return_pct"], 0)


class FinanceCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.clear()

    def tearDown(self):
        self.clear()
        super().tearDown()

    def clear(self):
        for table in TABLES:
            run_sql(f"DELETE FROM {table}")


class PortfolioPageTests(FinanceCase):
    def test_add_trades_and_page(self):
        self.login()
        self.assertEqual(self.client.get("/danh-muc").status_code, 200)
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-01", side="buy", code="fpt", qty="1.000", price="50,5",
                        note="Thử")
        self.assertEqual(run_sql("SELECT code, qty, price FROM paper_trades"), [("FPT", 1000, 50.5)])
        # Bán quá số đang có, mua quá tiền, ngày tương lai: đều bị từ chối.
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-02", side="sell", code="FPT", qty="2000", price="100")
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-02", side="buy", code="HPG", qty="99999", price="30")
        self.admin_post("/admin/danh-muc/lenh", traded_on="2099-01-01", side="buy", code="HPG", qty="1", price="30")
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-02", side="buy", code="<b>", qty="1", price="30")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM paper_trades")[0][0], 1)
        with mock.patch.object(dich_vu.price_board, "quotes", return_value={"FPT": quote("FPT", 110.0)}):
            html = self.client.get("/danh-muc").get_data(as_text=True)
        self.assertIn("110,00", html)
        self.assertIn("Thử", html)
        self.assertIn('href="/danh-muc"', self.client.get("/trang").get_data(as_text=True))

    def test_delete_keeps_history_valid(self):
        self.login()
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-01", side="buy", code="FPT", qty="100", price="100")
        self.admin_post("/admin/danh-muc/lenh", traded_on="2026-10-02", side="sell", code="FPT", qty="100", price="110")
        buy_id = run_sql("SELECT id FROM paper_trades WHERE side = 'buy'")[0][0]
        self.admin_post(f"/admin/danh-muc/lenh/{buy_id}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM paper_trades")[0][0], 2)

    def test_capital(self):
        self.login()
        saved = lambda: run_sql("SELECT value FROM settings WHERE key = 'portfolio_capital'")  # noqa: E731
        self.admin_post("/admin/danh-muc/von", capital="250,5")
        self.assertEqual(saved(), [("250500000",)])
        self.admin_post("/admin/danh-muc/von", capital="-5")
        self.assertEqual(saved(), [("250500000",)])

    def test_portfolio_codes_get_prices(self):
        run_sql("INSERT INTO paper_trades (traded_on, code, side, qty, price, created_at) "
                "VALUES ('2026-10-01', 'XYZ', 'buy', 10, 10, '2026-10-01')")
        with site.app.app_context():
            self.assertIn("XYZ", site.extra_codes(site.get_db()))


class AlertTests(FinanceCase):
    def board(self, stocks=None, gold=None, fx=None, crypto=None, index=None):
        board = prices.Board(enabled=False)
        filled = lambda data: {"data": data, "fetched_at": datetime.now(prices.TIMEZONE)} if data else None  # noqa: E731
        board.quotes = lambda: stocks or {}
        board.gold.current = lambda: filled(gold)
        board.fx.current = lambda: filled(fx)
        board.crypto.current = lambda: filled(crypto)
        board.index.current = lambda: filled(index)
        return board

    def db(self):
        db = sqlite3.connect(site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def test_fires_once(self):
        self.login()
        self.admin_post("/admin/bao-gia", kind="stock", symbol="fpt", op="above", threshold="120", note="Chốt lời")
        self.admin_post("/admin/bao-gia", kind="gold", op="below", threshold="85")
        self.admin_post("/admin/bao-gia", kind="crypto", symbol="BTC", op="below", threshold="90000")
        self.admin_post("/admin/bao-gia", kind="crypto", symbol="DOGE", op="below", threshold="1")
        self.admin_post("/admin/bao-gia", kind="stock", symbol="", op="above", threshold="1")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM price_alerts")[0][0], 3)
        sent = []
        board = self.board(
            stocks={"FPT": quote("FPT", 121.0)},
            gold={"rows": [{"name": "Nhẫn", "buy": 1, "sell": 80_000_000}, {"name": "Vàng miếng SJC", "buy": 1, "sell": 86_000_000}]},
            crypto=[{"symbol": "BTC", "usd": 95_000.0}],
        )
        db = self.db()
        self.assertEqual(alerts.check(db, board, sent.append), 1)
        self.assertIn("FPT lên từ 120", sent[0])
        self.assertIn("Chốt lời", sent[0])
        # Vàng SJC 86 triệu chưa xuống 85, BTC chưa xuống 90.000. Lần sau FPT không nhắn lại.
        self.assertEqual(alerts.check(db, board, sent.append), 0)
        alert_id = run_sql("SELECT id FROM price_alerts WHERE kind = 'stock'")[0][0]
        self.admin_post(f"/admin/bao-gia/{alert_id}/bat-lai")
        self.assertEqual(alerts.check(db, board, sent.append), 1)

    def test_send_failure_retries_later(self):
        run_sql("INSERT INTO price_alerts (kind, symbol, op, threshold, created_at) VALUES ('index', '', 'above', 1, 'x')")
        board = self.board(index={"value": "1.850,12"})

        def broken(text):
            raise telegram.TelegramError("không kết nối được tới Telegram")

        with self.assertLogs("site.alerts", "WARNING"):
            self.assertEqual(alerts.check(self.db(), board, broken), 0)
        self.assertIsNone(run_sql("SELECT fired_at FROM price_alerts")[0][0])

    def test_values(self):
        board = self.board(fx={"rates": [{"code": "USD", "sell": 26340.0}]}, index={"value": "1.850,12"})
        self.assertEqual(alerts.current_value("fx", "USD", board), 26340.0)
        self.assertEqual(alerts.current_value("index", "", board), 1850.12)
        self.assertIsNone(alerts.current_value("fx", "EUR", board))
        self.assertIsNone(alerts.current_value("gold", "", board))

    def test_admin_page_needs_login(self):
        self.assertEqual(self.client.get("/admin/tai-chinh").status_code, 302)
        self.admin_post("/admin/bao-gia", kind="index", op="above", threshold="1")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM price_alerts")[0][0], 0)

    def test_serve_starts_alert_loop(self):
        source = (site.BASE_DIR / "serve.py").read_text(encoding="utf-8")
        self.assertIn("threading.Thread(target=alert_loop, daemon=True).start()", source)


class SearchTests(FinanceCase):
    def test_fold_keeps_length(self):
        for text in ["Lãi kép Đường ĐI", "Ừ ừ ạ", "ﬁ ligature"]:
            self.assertEqual(len(search.fold(text)), len(text))
        self.assertEqual(search.fold("Đường lãi KÉP"), "duong lai kep")

    def test_finds_without_marks_and_highlights(self):
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Quy tắc 72 cho lãi kép', '2026-10-31T00:00:00+00:00')")
        run_sql("INSERT INTO books (title, author, created_at) VALUES ('Nhà đầu tư thông minh', 'Graham', '2026-10-31')")
        run_sql("INSERT INTO library_files (token, stored, filename, ext, title, size, sha256, visibility, created_at) "
                "VALUES ('bimat123', 'a', 'kep.pdf', 'pdf', 'Lãi kép bí mật', 1, 'x', 'link', '2026')")
        html = self.client.get("/tim?q=lai+kep").get_data(as_text=True)
        self.assertIn("<mark>lãi</mark> <mark>kép</mark>", html)
        self.assertIn("Câu hỏi", html)
        self.assertNotIn("bí mật", html)  # Tài liệu chỉ người có link không hiện trong tìm kiếm.
        self.assertIn("Graham", self.client.get("/tim?q=GRAHAM").get_data(as_text=True))
        self.assertIn("Không tìm thấy", self.client.get("/tim?q=khongcogi").get_data(as_text=True))

    def test_escapes_query_and_results(self):
        run_sql("INSERT INTO til (body, created_at) VALUES ('<script>x</script> lãi', '2026-10-31T00:00:00+00:00')")
        html = self.client.get("/tim?q=<script>").get_data(as_text=True)
        self.assertNotIn("<script>x", html)
        self.assertIn("&lt;", html)
        self.assertEqual(self.client.get("/tim?q=" + "a" * 5000).status_code, 200)


class CvTests(FinanceCase):
    def test_cv_page(self):
        self.assertIn("đang được cập nhật", self.client.get("/cv").get_data(as_text=True))
        self.login()
        self.admin_post("/admin/cv", section="Học vấn", title="Quản trị Kinh doanh", org="Trường thử", period="2023 - 2027",
                        position="1")
        self.admin_post("/admin/cv", section="Không có", title="Sai")
        self.admin_post("/admin/cv", section="Kỹ năng", title="")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM cv_entries")[0][0], 1)
        html = self.client.get("/cv").get_data(as_text=True)
        self.assertIn("Quản trị Kinh doanh", html)
        self.assertIn("2023 - 2027", html)
        self.assertIn('href="/cv"', self.client.get("/trang").get_data(as_text=True))
        # Link liên hệ phải có chữ và địa chỉ thật (từng bị menu trong base.html đè mất).
        run_sql("INSERT INTO contact_links (label, url) VALUES ('GitHub', 'https://github.com/thu')")
        html = self.client.get("/cv").get_data(as_text=True)
        self.assertIn('href="https://github.com/thu" rel="noopener me" class="cv-social">', html)
        self.assertNotIn('<a href="" rel="noopener me">', html)

    def test_cv_file_must_exist(self):
        self.login()
        self.admin_post("/admin/cv/file", token="khong-co")
        self.assertEqual(site.get_setting.__name__, "get_setting")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key = 'cv_file'")[0][0], 0)


class SocialTests(FinanceCase):
    def test_detects_networks(self):
        self.assertEqual(site.social_of("https://www.facebook.com/a"), "facebook")
        self.assertEqual(site.social_of("https://m.facebook.com/a"), "facebook")
        self.assertEqual(site.social_of("https://github.com/a"), "github")
        self.assertEqual(site.social_of("https://vn.linkedin.com/in/a"), "linkedin")
        self.assertEqual(site.social_of("https://evilfacebook.com/a"), "")
        self.assertEqual(site.social_of("https://facebook.com.evil.example/a"), "")
        self.assertEqual(site.social_of("mailto:a@b.vn"), "")

    def test_save_buttons(self):
        self.login()
        self.admin_post("/admin/mang-xa-hoi", facebook="facebook.com/thu", github="https://github.com/thu", linkedin="")
        self.assertEqual(sorted(run_sql("SELECT label, url FROM contact_links")), [
            ("Facebook", "https://facebook.com/thu"), ("GitHub", "https://github.com/thu"),
        ])
        html = self.client.get("/lien-he").get_data(as_text=True)
        self.assertIn('class="social-btn social-github" href="https://github.com/thu"', html)
        self.assertIn("icons/github.svg", html)
        # Sai tên miền thì không lưu gì, link cũ giữ nguyên.
        self.admin_post("/admin/mang-xa-hoi", facebook="https://evil.example/fb", github="", linkedin="")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM contact_links")[0][0], 2)
        # Để trống thì bỏ nút.
        self.admin_post("/admin/mang-xa-hoi", facebook="", github="https://github.com/moi", linkedin="")
        self.assertEqual(run_sql("SELECT label, url FROM contact_links"), [("GitHub", "https://github.com/moi")])

    def test_icons_exist_and_are_plain_svg(self):
        for name in ("facebook", "github", "linkedin"):
            svg = (site.BASE_DIR / "static" / "icons" / f"{name}.svg").read_text(encoding="utf-8")
            self.assertTrue(svg.startswith("<svg"))
            self.assertNotIn("<script", svg)


if __name__ == "__main__":
    unittest.main()
