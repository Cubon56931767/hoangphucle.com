"""Trang 404 có gợi ý và trò chơi nhỏ (loi_404.py, templates/loi_404.html, static/loi-404.js).
Bài Phân tích nằm trong thư mục tạm, không đụng tới content/ thật."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import loi_404
from test_app import BASE_DIR, SiteTestCase, run_sql, site
from test_app import patch_site

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
CASA = "2026-11-12-casa-va-nim-ngan-hang"
HANH_LANG = "2026-11-10-hanh-lang-lai-suat-va-lai-suat-qua-dem"
DRAFT = "2026-11-14-ke-hoach-bi-mat-noi-bo"
NOTE = "lai-kep-cho-nguoi-moi"


def front(slug, title, extra=""):
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: tuan\nngay: {slug[:10]}\n'
            f'so_lieu_den: "hết phiên 11/11/2026"\ntom_tat: "Tóm tắt ngắn của bài."\nthe: [ngân hàng]\n{extra}---\n\n'
            "## Số liệu tuần\n\nVài dòng để bài có nội dung.\n")


def suggestion_block(html):
    """Phần gợi ý của trang (trước ô tìm kiếm), để không lẫn với menu và chân trang."""
    start = html.index("<h1>")
    return html[start:html.index('data-error-stage')]


class NotFoundCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.posts = root / "phan-tich"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": str(self.posts), "PHAN_TICH_ANH_DIR": str(root / "anh")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.write(CASA, "CASA và NIM: ngân hàng nào lời nhất")
        self.write(HANH_LANG, "Hành lang lãi suất và lãi suất qua đêm")
        self.write(DRAFT, "Kế hoạch bí mật nội bộ", extra="nhap: true\n")
        run_sql("DELETE FROM garden_notes")
        run_sql("INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) VALUES (?, ?, ?, 'seed', ?, ?)",
                NOTE, "Lãi kép cho người mới", "Tiền đẻ ra tiền.", site.utc_now(), site.utc_now())
        self.addCleanup(run_sql, "DELETE FROM garden_notes")

    def write(self, slug, title, extra=""):
        (self.posts / f"{slug}.md").write_text(front(slug, title, extra), encoding="utf-8")

    def lost(self, path, **kwargs):
        response = self.client.get(path, **kwargs)
        self.assertEqual(response.status_code, 404, path)
        return response

    def best_url(self, path):
        html = self.lost(path).get_data(as_text=True)
        match = re.search(r'<a class="l404-best-link" href="([^"]+)"', html)
        return match.group(1) if match else None

    def suggested(self, path):
        return re.findall(r'href="([^"]+)"', suggestion_block(self.lost(path).get_data(as_text=True)))


class PageTests(NotFoundCase):
    def test_html_404_keeps_status_noindex_and_page_rules(self):
        response = self.lost("/trang-khong-ton-tai")
        html = response.get_data(as_text=True)
        self.assertIn("text/html", response.content_type)
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("User-Agent", response.headers.get("Vary", ""))
        self.assertIn("Không tìm thấy", html)
        self.assertIn("error-404-stage", html)
        self.assertIn('action="/tim"', html)
        self.assertIn('href="/ngau-nhien"', html)
        self.assertIn('href="/trang"', html)
        self.assertNotIn("style=", html)
        self.assertNotIn("\u2014", html)
        self.assertRegex(html, r'<script src="/static/loi-404\.js\?v=\d+" defer></script>')
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        # Không có JavaScript thì trò chơi ẩn, chỉ còn gợi ý và các link chính.
        self.assertRegex(html, r'<section class="l404-tro" data-l404 [^>]*hidden>')
        self.assertEqual(response.headers["Content-Security-Policy"], site.CSP)

    def test_lost_path_is_escaped_and_cleaned(self):
        html = self.lost("/<b>x</b>%1b[31m").get_data(as_text=True)
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("cd /&lt;b&gt;x&lt;/b&gt;[31m", html)
        self.assertNotIn("\x1b", html[html.index("<main"):])

    def test_search_box_is_prefilled_with_words_from_the_path(self):
        html = self.lost("/phan-tich/casa-nim").get_data(as_text=True)
        self.assertIn('value="phan tich casa nim"', html)

    def test_game_targets_are_clean_paths(self):
        html = self.lost("/Phân-Tích-Mới").get_data(as_text=True)
        targets = json.loads(re.search(r"data-l404-dich='([^']*)'", html).group(1))
        self.assertEqual(targets[0], "/phan-tich-moi")
        for target in targets:
            self.assertRegex(target, r"^/[a-z0-9/-]{1,15}$")

    def test_other_errors_stay_as_before(self):
        response = self.client.put("/may-chu")
        self.assertEqual(response.status_code, 405)
        html = response.get_data(as_text=True)
        self.assertIn("Ôi, lỗi 405", html)
        self.assertIn(site.ERROR_MESSAGES[405], html)
        self.assertNotIn("l404", html)
        self.assertNotIn("X-Robots-Tag", response.headers)
        response = self.client.post("/so-luu-but", data={"name": "x"})
        self.assertEqual(response.status_code, 400)
        html = response.get_data(as_text=True)
        self.assertIn("Ôi, lỗi 400", html)
        self.assertNotIn("l404", html)

    def test_broken_404_page_falls_back_to_the_old_one(self):
        with mock.patch.object(loi_404, "suggest", side_effect=RuntimeError("hỏng")):
            response = self.client.get("/khong-co")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Ôi, lỗi 404", response.get_data(as_text=True))

    def test_database_error_still_shows_the_page(self):
        with patch_site("lost_page_candidates", side_effect=site.sqlite3.OperationalError("khoá")):
            html = self.lost("/phantich").get_data(as_text=True)
        self.assertIn("Mình chưa đoán ra", html)


class TextTests(NotFoundCase):
    def test_curl_gets_text_with_suggestions(self):
        response = self.lost("/thi-truongg", headers=CURL)
        text = response.get_data(as_text=True)
        self.assertTrue(response.content_type.startswith("text/plain"))
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("404", text)
        self.assertIn("Có phải bạn muốn tìm", text)
        self.assertIn("curl hoangphucle.com/thi-truong", text)
        self.assertNotIn("<html", text)

    def test_curl_text_without_suggestions(self):
        text = self.lost("/wp-login.php", headers=CURL).get_data(as_text=True)
        self.assertIn("Mình chưa đoán ra", text)
        self.assertIn("https://hoangphucle.com/trang", text)

    def test_curl_text_drops_control_characters_from_the_path(self):
        text = self.lost("/abc%1b[2J%1b]0;x%07", headers=CURL).get_data(as_text=True)
        self.assertNotIn("\x1b[2J", text)
        self.assertNotIn("\x07", text)

    def test_curl_over_http_gets_the_404_instead_of_an_empty_redirect(self):
        http = {**CURL, "CF-Visitor": '{"scheme":"http"}'}
        self.assertEqual(self.client.get("/phantich", headers=http).status_code, 404)
        # Trình duyệt vẫn được chuyển sang https như trước, và trang có thật vẫn vậy với curl.
        self.assertEqual(self.client.get("/phantich", headers={"CF-Visitor": '{"scheme":"http"}'}).status_code, 301)
        self.assertEqual(self.client.get("/may-chu", headers=http).status_code, 301)

    def test_post_with_text_page_prefix_gets_text_too(self):
        text = self.lost("/phan-tich/casa-nim", headers=CURL).get_data(as_text=True)
        self.assertIn(f"curl hoangphucle.com/phan-tich/{CASA}", text)


class SuggestionTests(NotFoundCase):
    def test_missing_hyphen(self):
        self.assertEqual(self.best_url("/phantich"), "/phan-tich")
        self.assertEqual(self.best_url("/thitruong"), "/thi-truong")

    def test_case(self):
        self.assertEqual(self.best_url("/Thi-Truong"), "/thi-truong")
        self.assertEqual(self.best_url("/VUON"), "/vuon")

    def test_accents(self):
        self.assertEqual(self.best_url("/thị-trường"), "/thi-truong")
        self.assertEqual(self.best_url("/s%E1%BB%95-l%C6%B0u-b%C3%BAt"), "/so-luu-but")  # /sổ-lưu-bút

    def test_typos(self):
        self.assertEqual(self.best_url("/thi-truonh"), "/thi-truong")
        self.assertEqual(self.best_url("/phan-tihc"), "/phan-tich")  # hai chữ đổi chỗ
        self.assertEqual(self.best_url("/vi-mo/aseam"), "/vi-mo/asean")
        self.assertEqual(self.best_url("/so-luu-butt"), "/so-luu-but")

    def test_analysis_post_by_words(self):
        self.assertEqual(self.best_url("/phan-tich/casa-nim"), f"/phan-tich/{CASA}")
        self.assertEqual(self.best_url("/phan-tich/lai-suat-qua-dem"), f"/phan-tich/{HANH_LANG}")
        self.assertEqual(self.best_url("/lai-suat-qua-dem"), f"/phan-tich/{HANH_LANG}")

    def test_garden_note(self):
        self.assertEqual(self.best_url("/vuon/lai-kep-cho-nguoi-moii"), f"/vuon/{NOTE}")
        self.assertIn(f"/vuon/{NOTE}", self.suggested("/lai-kep"))

    def test_trailing_slash_points_to_the_page(self):
        self.assertEqual(self.best_url("/phan-tich/"), "/phan-tich")

    def test_common_english_guesses(self):
        self.assertEqual(self.best_url("/contact"), "/lien-he")
        self.assertEqual(self.best_url("/about"), "/en")

    def test_at_most_five_and_nothing_for_junk(self):
        self.assertLessEqual(len(self.suggested("/phan-tich/2026")), 5)
        self.assertEqual(self.suggested("/wp-login.php"), [])
        self.assertEqual(self.suggested("/.env"), [])
        html = self.lost("/xq").get_data(as_text=True)
        self.assertIn("Mình chưa đoán ra", html)

    def test_unsure_matches_are_listed_without_a_best_pick(self):
        html = self.lost("/phan-tich/2026-11").get_data(as_text=True)
        self.assertNotIn("l404-best-link", html)
        self.assertIn("Có phải bạn muốn tìm...", html)
        self.assertIn(f"/phan-tich/{CASA}", suggestion_block(html))


class PrivacyTests(NotFoundCase):
    def test_draft_is_never_suggested(self):
        for path in ("/phan-tich/ke-hoach-bi-mat-noi-bo", "/ke-hoach-bi-mat", f"/phan-tich/{DRAFT}x"):
            html = self.lost(path).get_data(as_text=True)
            self.assertFalse([url for url in self.suggested(path) if DRAFT in url], path)
            self.assertNotIn("Kế hoạch bí mật nội bộ", html, path)
            targets = re.search(r"data-l404-dich='([^']*)'", html).group(1)
            self.assertNotIn("2026-11-14", targets, path)

    def test_draft_is_not_suggested_even_to_the_owner(self):
        self.login()
        html = self.lost("/phan-tich/ke-hoach-bi-mat-noi-bo").get_data(as_text=True)
        self.assertNotIn(DRAFT, suggestion_block(html))
        self.assertNotIn("Kế hoạch bí mật nội bộ", html)
        text = self.lost("/ke-hoach-bi-mat", headers=CURL).get_data(as_text=True)
        self.assertNotIn(DRAFT, text)

    def test_admin_is_never_suggested(self):
        for path in ("/admn", "/admin2", "/Admin", "/admin/thu-vienn", "/quan-tri"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, path)
            self.assertNotIn("/admin", suggestion_block(response.get_data(as_text=True)), path)
            text = self.client.get(path, headers=CURL).get_data(as_text=True)
            self.assertNotIn("hoangphucle.com/admin", text, path)

    def test_private_library_file_is_never_suggested(self):
        run_sql("DELETE FROM library_files")
        self.addCleanup(run_sql, "DELETE FROM library_files")
        run_sql("INSERT INTO library_files (token, stored, filename, ext, title, size, sha256, visibility, created_at) "
                "VALUES ('tokenriengtu123', 'luu.pdf', 'hop-dong.pdf', 'pdf', 'Hợp đồng riêng tư', 10, 'abc', 'link', ?)",
                site.utc_now())
        html = self.lost("/hop-dong-rieng-tu").get_data(as_text=True)
        self.assertNotIn("tokenriengtu123", html)
        self.assertNotIn("Hợp đồng riêng tư", html)

    def test_candidates_filter_private_prefixes(self):
        found = loi_404.suggest("/admin/xyz", [{"url": "/admin/xyz2", "title": "Quản trị", "kind": "Trang"},
                                               {"url": "/hen/abc", "title": "Hẹn", "kind": "Trang"},
                                               {"url": "/vuon", "title": "Vườn", "kind": "Trang"}])
        urls = [item["url"] for item in ([found["best"]] if found["best"] else []) + found["items"]]
        self.assertFalse([url for url in urls if url.startswith(("/admin", "/hen/"))])


class CacheTests(NotFoundCase):
    def test_index_is_built_once_and_rebuilt_when_posts_change(self):
        self.lost("/phantich")
        builds = loi_404.stats["builds"]
        self.lost("/thitruong")
        self.lost("/phan-tich/casa-nim")
        self.assertEqual(loi_404.stats["builds"], builds)
        self.assertNotEqual(self.best_url("/phan-tich/vang-sjc"), "/phan-tich/2026-11-15-vang-sjc-va-the-gioi")
        self.write("2026-11-15-vang-sjc-va-the-gioi", "Vàng SJC và vàng thế giới")
        self.assertEqual(self.best_url("/phan-tich/vang-sjc"), "/phan-tich/2026-11-15-vang-sjc-va-the-gioi")
        self.assertEqual(loi_404.stats["builds"], builds + 1)

    def test_same_path_is_remembered(self):
        candidates = [{"url": "/phan-tich", "title": "Phân tích", "kind": "Trang"}]
        first = loi_404.suggest("/phantichh", candidates)
        self.assertIs(loi_404.suggest("/phantichh", list(candidates)), first)

    def test_memo_stays_small(self):
        candidates = [{"url": "/phan-tich", "title": "Phân tích", "kind": "Trang"}]
        for number in range(loi_404.MEMO_MAX + 50):
            loi_404.suggest(f"/la-{number}", candidates)
        self.assertLessEqual(len(loi_404._memo), loi_404.MEMO_MAX)


class HelperTests(unittest.TestCase):
    def test_fold_and_compact(self):
        self.assertEqual(loi_404.fold("Đường Thị Trường"), "duong thi truong")
        self.assertEqual(loi_404.compact("/Phân-Tích/"), "phantich")

    def test_distance(self):
        self.assertEqual(loi_404.distance("phantich", "phantich", 3), 0)
        self.assertEqual(loi_404.distance("phantihc", "phantich", 3), 1)
        self.assertEqual(loi_404.distance("vuon", "vuonn", 3), 1)
        self.assertEqual(loi_404.distance("abc", "xyzxyzxyz", 2), 3)  # Dừng sớm: quá giới hạn thì trả limit + 1.
        self.assertAlmostEqual(loi_404.similarity("thitruonh", "thitruong"), 8 / 9)

    def test_shown_path(self):
        self.assertEqual(loi_404.shown_path("/abc\x1b[31m\x07"), "/abc[31m")
        self.assertEqual(len(loi_404.shown_path("/" + "a" * 500)), loi_404.DISPLAY_MAX)

    def test_game_word(self):
        self.assertEqual(loi_404.game_word("/Phân-Tích"), "/phan-tich")
        self.assertEqual(loi_404.game_word("/phan-tich/2026-11-06-nhnn-doi-tien"), "/nhnn-doi-tien")
        self.assertEqual(loi_404.game_word("/%%%"), "/404")
        self.assertLessEqual(len(loi_404.game_word("/" + "x" * 80)), 16)

    def test_new_files_have_no_long_dash(self):
        for name in ("loi_404.py", "templates/loi_404.html", "static/loi-404.js", "frontend/styles/pages/loi-404.css",
                     "tests/test_loi_404.py"):
            self.assertNotIn("\u2014", (BASE_DIR / name).read_text(encoding="utf-8"), name)


NODE_CHECKS = r"""
const core = require(process.argv[1]);
const out = {};
out.clean = [core.cleanTarget("/Phân-Tích"), core.cleanTarget("/"), core.cleanTarget("/phan-tich/2026-11-06-nhnn-doi-tien-ngan")];
out.overlaps = [core.overlaps(5, 5), core.overlaps(4, 5), core.overlaps(6, 5), core.overlaps(3, 5), core.overlaps(7, 5)];
let s = core.newGame({ targets: ["/ab"] });
for (let i = 0; i < 50; i++) core.move(s, -1);
out.leftmost = s.x;
for (let i = 0; i < 50; i++) core.move(s, 1);
out.rightmost = [s.x, s.cols];
// Đúng, sai, xoá, gom đủ một đường dẫn.
s = core.newGame({ targets: ["/ab", "/cd"] });
out.typing = ["/", "x", "a", "<", "<", "<", "a", "b"].map((ch) => {
  const e = core.catchChar(s, ch);
  return [e.kind, core.wanted(s), s.typed.length];
});
out.afterPath = [s.paths, s.target, s.pos, s.score];
s = core.newGame({ targets: ["/ab"] });
for (let i = 0; i < 6; i++) core.catchChar(s, "z");
out.typoCap = s.typed.length;
// Va chạm: chữ ở hàng cuối, trong 3 ô của Mac Mini thì hứng được, ngoài thì không.
s = core.newGame({ targets: ["/ab"] });
s.items = [{ x: s.x + 1, y: s.rows - 1, ch: "/" }, { x: s.x + 2, y: s.rows - 1, ch: "a" }];
out.collect = core.collect(s).map((e) => e.kind);
out.left = s.items.map((i) => i.ch);
// Bước sang trái là hứng được chữ đang nằm ở hàng cuối bên trái.
s = core.newGame({ targets: ["/ab"] });
s.items = [{ x: s.x - 2, y: s.rows - 1, ch: "/" }];
out.moveCatch = core.move(s, -1).map((e) => e.kind);
// Chữ cần hứng rơi qua đáy thì mất chuỗi.
s = core.newGame({ targets: ["/ab"] });
s.combo = 4;
s.items = [{ x: 0, y: s.rows - 1, ch: "/" }];
out.missed = [core.tick(s, core.makeRng(1)).map((e) => e.kind), s.combo];
// Một ván thường hết sau 60 giây, ván từng bước hết sau 150 bước.
function bot(stepMode, seed) {
  const rng = core.makeRng(seed);
  const g = core.newGame({ targets: ["/phantich"], stepMode });
  let loops = 0;
  while (!g.over && loops < 5000) {
    loops++;
    const need = core.wanted(g);
    const goal = g.items.filter((i) => i.ch === need).sort((a, b) => b.y - a.y)[0];
    const dir = goal ? Math.sign(goal.x - g.x) : 0;
    if (stepMode) core.step(g, dir, rng);
    else { core.move(g, dir); core.advance(g, 100, rng); }
    if (g.x < 1 || g.x > g.cols - 2) return { bad: true };
    if (g.items.some((i) => i.y < 0 || i.y >= g.rows || i.x < 0 || i.x >= g.cols)) return { bad: true };
  }
  return { over: g.over, loops, score: g.score, timeLeft: g.timeLeft, stepsLeft: g.stepsLeft, rows: g.rows,
           after: core.advance(g, 1000, rng).length + core.step(g, 1, rng).length };
}
out.timed = bot(false, 11);
out.timedAgain = bot(false, 11);
out.stepped = bot(true, 5);
s = core.scatter(core.newGame({ targets: ["/vuon"] }), core.makeRng(404));
const rows = core.grid(s);
out.grid = [rows.length, rows.every((r) => r.length === s.cols), rows[s.rows - 1].map((c) => c[0]).join("").trim()];
s = core.newGame({ targets: ["/ab"] });
s.items = [{ x: 0, y: 0, ch: "/" }, { x: 2, y: 0, ch: "<" }, { x: 4, y: 0, ch: "b" }];
out.kinds = [core.grid(s)[0][0][1], core.grid(s)[0][2][1], core.grid(s)[0][4][1]];
core.catchChar(s, "z");
out.kindsTypo = [core.grid(s)[0][0][1], core.grid(s)[0][2][1]];
out.points = [core.pointsFor(1), core.pointsFor(5), core.pointsFor(6), core.pointsFor(100)];
out.best = [core.betterBest(null, 5), core.betterBest("10", 5), core.betterBest("abc", 0), core.betterBest("7", 9)];
out.speed = [core.tickMs(0), core.tickMs(3), core.tickMs(50)];
const r1 = core.makeRng(42), r2 = core.makeRng(42);
out.rng = [r1(), r1()].join() === [r2(), r2()].join();
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "máy không có node")
class GameCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script = BASE_DIR / "static" / "loi-404.js"
        done = subprocess.run(["node", "-e", NODE_CHECKS, str(script)], capture_output=True, text=True, timeout=60)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.out = json.loads(done.stdout)

    def test_clean_target(self):
        clean = self.out["clean"]
        self.assertEqual(clean[0], "/phan-tich")
        self.assertEqual(clean[1], "")
        self.assertTrue(clean[2].startswith("/nhnn-doi-tien"))
        self.assertLessEqual(len(clean[2]), 16)

    def test_collision_and_bounds(self):
        self.assertEqual(self.out["overlaps"], [True, True, True, False, False])
        self.assertEqual(self.out["leftmost"], 1)
        self.assertEqual(self.out["rightmost"][0], self.out["rightmost"][1] - 2)
        self.assertEqual(self.out["collect"], ["dung"])
        self.assertEqual(self.out["left"], ["a"])
        self.assertEqual(self.out["moveCatch"], ["dung"])

    def test_typing_rules(self):
        self.assertEqual(self.out["typing"], [
            ["dung", "a", 0], ["sai", "<", 1], ["sai", "<", 2], ["xoa", "<", 1], ["xoa", "a", 0],
            ["trong", "a", 0], ["dung", "b", 0], ["xong", "/", 0],
        ])
        paths, target, pos, score = self.out["afterPath"]
        self.assertEqual((paths, target, pos), (1, "/cd", 0))
        self.assertEqual(score, 10 + 2 + 2 + 10 + 10 + 50)
        self.assertEqual(self.out["typoCap"], 3)

    def test_missing_the_needed_char_breaks_the_combo(self):
        self.assertEqual(self.out["missed"], [["lo"], 0])

    def test_rounds_end(self):
        timed, stepped = self.out["timed"], self.out["stepped"]
        self.assertTrue(timed["over"])
        self.assertEqual(timed["timeLeft"], 0)
        self.assertEqual(timed["loops"], 600)  # 60 giây, mỗi vòng 100 ms.
        self.assertGreater(timed["score"], 0)
        self.assertEqual(timed["after"], 0)
        self.assertTrue(stepped["over"])
        self.assertEqual(stepped["stepsLeft"], 0)
        self.assertEqual(stepped["loops"], 150)
        self.assertLess(stepped["rows"], 12)
        self.assertEqual(self.out["timedAgain"], timed)  # Cùng hạt giống thì cùng một ván.

    def test_grid_scores_and_speed(self):
        self.assertEqual(self.out["grid"], [12, True, "[·]"])
        self.assertEqual(self.out["kinds"], ["can", "xoa", "nhieu"])
        self.assertEqual(self.out["kindsTypo"], ["nhieu", "xoa"])  # Đang có lỗi gõ: chữ "/" thôi là chữ cần.
        self.assertEqual(self.out["points"], [10, 10, 20, 40])
        self.assertEqual(self.out["best"], [5, 10, 0, 9])
        fast, faster, fastest = self.out["speed"]
        self.assertGreater(fast, faster)
        self.assertEqual(fastest, 120)
        self.assertTrue(self.out["rng"])


if __name__ == "__main__":
    unittest.main()
