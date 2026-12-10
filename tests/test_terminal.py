"""Dòng lệnh gõ được ở đầu mỗi trang (static/terminal.js, dong_lenh.py, /lenh/cat.json).

Hàm thuần trong terminal.js (tách lệnh, tự điền, so khớp không dấu, gợi ý) chạy bằng Node nếu máy có Node,
không có thì bỏ qua phần đó.
"""
import json
import re
import shutil
import subprocess
import unittest

import dong_lenh
from test_app import BASE_DIR, SiteTestCase, run_sql
from test_phan_tich import AnalysisCase, front

ROOT = BASE_DIR
SCRIPT = ROOT / "static" / "terminal.js"
STYLE = ROOT / "frontend" / "styles" / "pages" / "terminal.css"
NODE = shutil.which("node")
POST = "2026-11-10-lam-phat-thang-10"
DRAFT = "2026-11-12-ban-nhap-chua-dang"
NOTE_BODY = "Lãi kép là [[lai-suat|lãi]] chồng lên lãi ((chú thích bên lề)).\n\n## Ví dụ\n- Gửi 100 triệu, 6%/năm.\n"


def add_note(slug="lai-kep", title="Lãi kép", body=NOTE_BODY, stage="evergreen"):
    run_sql("INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            slug, title, body, stage, "2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00")


class CatEndpointTests(AnalysisCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM garden_notes")
        self.addCleanup(run_sql, "DELETE FROM garden_notes")
        body = "## Số liệu\n\nCPI tăng vì giá xăng.\n"
        self.write(front(slug=POST, day="2026-11-10", title="Lạm phát tháng 10: giá xăng kéo CPI lên",
                         summary="CPI tháng 10 tăng 0,4% so với tháng trước, phần lớn do giá xăng.") + body, slug=POST)
        self.write(front(slug=DRAFT, day="2026-11-12", title="Bản nháp", summary="Chưa đăng.", extra="nhap: true\n")
                   + body, slug=DRAFT)

    def cat(self, kind, slug, method="get"):
        return getattr(self.client, method)("/lenh/cat.json", query_string={"loai": kind, "slug": slug})

    def test_analysis_post_summary(self):
        response = self.cat("phan-tich", POST)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        data = response.get_json()
        self.assertEqual(data["title"], "Lạm phát tháng 10: giá xăng kéo CPI lên")
        self.assertEqual(data["kind"], "Phân tích")
        self.assertIn("10/11/2026", data["meta"])
        self.assertTrue(data["summary"].startswith("CPI tháng 10 tăng 0,4%"))
        self.assertEqual(data["url"], f"/phan-tich/{POST}")
        self.assertEqual(data["lang"], "vi")
        # Chỉ những trường này, không có HTML hay nguyên văn bài.
        self.assertEqual(set(data), {"kind", "title", "meta", "summary", "url", "lang"})

    def test_garden_note_summary_is_plain_text(self):
        add_note()
        data = self.cat("vuon", "lai-kep").get_json()
        self.assertEqual(data["title"], "Lãi kép")
        self.assertEqual(data["url"], "/vuon/lai-kep")
        self.assertEqual(data["meta"], "Ghi chú · Đã chín")
        self.assertIn("lãi chồng lên lãi", data["summary"])
        for syntax in ("[[", "((", "##", "<"):
            self.assertNotIn(syntax, data["summary"])

    def test_draft_missing_and_odd_requests_are_404(self):
        add_note()
        for kind, slug in [("phan-tich", DRAFT), ("phan-tich", "2026-01-01-khong-co"), ("vuon", "khong-co"),
                           ("vuon", "../app"), ("vuon", "Lai-Kep "), ("vuon", "LAI-KEP"), ("vuon", "a" * 200), ("phan-tich", "../../etc"),
                           ("thu-vien", "lai-kep"), ("", ""), ("vuon", "lai kep")]:
            with self.subTest(kind=kind, slug=slug):
                response = self.cat(kind, slug)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.mimetype, "application/json")
                self.assertIn("error", response.get_json())

    def test_head_request_for_ping_and_no_cookie_or_view_count(self):
        run_sql("DELETE FROM page_views")
        self.assertEqual(self.cat("vuon", "", method="head").status_code, 404)
        response = self.cat("phan-tich", POST)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM page_views WHERE path LIKE '/lenh%'")[0][0], 0)

    def test_long_summary_is_cut_at_a_word(self):
        self.assertEqual(dong_lenh.short("một hai  ba\nbốn"), "một hai ba bốn")
        cut = dong_lenh.short("chữ " * 200, limit=30)
        self.assertLessEqual(len(cut), 30)
        self.assertTrue(cut.endswith("…"))
        self.assertNotIn("  ", cut)


class TerminalHookTests(SiteTestCase):
    def test_script_tag_on_vietnamese_pages(self):
        for path in ["/", "/may-chu", "/trang", "/rieng-tu", "/khong-co-trang-nay"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                tag = re.search(r'<script src="/static/terminal\.js\?v=\d+" defer([^>]*)></script>', html)
                self.assertIsNotNone(tag)
                self.assertIn('data-index="/lenh.json"', tag.group(1))
                self.assertIn('data-cat="/lenh/cat.json"', tag.group(1))
                self.assertIn('data-live="/song.json"', tag.group(1))

    def test_english_pages_keep_their_own_scripts(self):
        # Lệnh và lời nhắn của dòng lệnh là tiếng Việt, nên trang tiếng Anh không gắn vào.
        self.assertNotIn("terminal.js", self.client.get("/en").get_data(as_text=True))

    def test_pages_have_the_prompt_line_the_script_turns_into_a_button(self):
        for path in ["/may-chu", "/trang", "/tim", "/rieng-tu"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                main = html[html.index('<main id="main">'):]
                self.assertRegex(main, r'<p class="prompt"><span class="prompt-host">visitor@hoangphucle\.com:~\$</span>')

    def test_static_file_is_served(self):
        response = self.client.get("/static/terminal.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("module.exports", response.get_data(as_text=True))
        response.close()

    def test_live_numbers_the_terminal_reads(self):
        # Lệnh may-mini và thoi-tiet đọc /song.json: chỉ những số đã hiện công khai ở /may-chu và trang chủ.
        data = self.client.get("/song.json").get_json()
        self.assertTrue({"hardware", "uptime", "busy", "cores", "disk"} <= set(data["server"]))
        self.assertTrue({"city", "temp_c", "desc"} <= set(data["weather"]))

    def test_privacy_page_mentions_the_history(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("Dòng lệnh ở đầu mỗi trang", html)
        self.assertIn("sessionStorage", html)


class TerminalSourceTests(unittest.TestCase):
    def setUp(self):
        self.code = SCRIPT.read_text(encoding="utf-8")
        self.style = STYLE.read_text(encoding="utf-8")

    def test_no_long_dash_anywhere(self):
        for path in [SCRIPT, STYLE, ROOT / "dong_lenh.py", ROOT / "tests" / "test_terminal.py"]:
            with self.subTest(path=path.name):
                self.assertNotIn(chr(0x2014), path.read_text(encoding="utf-8"))

    def test_text_never_becomes_html(self):
        for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(risky, self.code)
        self.assertIn("textContent", self.code)

    def test_every_command_has_a_handler(self):
        table = self.code[self.code.index("var COMMANDS = ["):self.code.index("var BY_NAME")]
        names = re.findall(r'\{ name: "([^"]+)"', table)
        self.assertIn("thoi-tiet", names)
        handlers = self.code[self.code.index("var handlers = {"):]
        for name in names:
            with self.subTest(name=name):
                self.assertRegex(handlers, rf'\n    "?{re.escape(name)}"?: function')

    def test_history_lives_in_session_storage_inside_try(self):
        self.assertIn("window.sessionStorage.getItem", self.code)
        self.assertNotIn("localStorage", self.code)
        for call in ("window.sessionStorage.getItem", "window.sessionStorage.setItem"):
            before = self.code[:self.code.index(call)]
            self.assertGreater(before.rfind("try {"), before.rfind("}\n"))

    def test_keyboard_and_screen_reader_basics(self):
        for piece in ('setAttribute("aria-live", "polite")', 'setAttribute("role", "log")', '"aria-expanded"',
                      'event.key === "Escape"', 'event.key !== "`"', "typing(event.target)", 'dialog[open]',
                      'setAttribute("enterkeyhint", "go")', 'setAttribute("autocapitalize", "none")'):
            self.assertIn(piece, self.code)

    def test_styles(self):
        index = (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8")
        self.assertEqual(index.count('@import "./pages/terminal.css";'), 1)
        # Ô gõ không nhỏ hơn 16px (iPhone tự phóng to trang), có cả hai giao diện, tắt chuyển động khi khách muốn.
        self.assertIn("font-size: max(16px, 1rem);", self.style)
        self.assertIn('html[data-theme="light"] .tty {', self.style)
        # Viên "Dòng lệnh" trên tiêu đề đã thành nút ›_ trên thanh trên cùng (tests/test_menu_gon.py).
        self.assertNotIn(".tty-pill", self.style)
        self.assertIn("@media (prefers-reduced-motion: no-preference)", self.style)
        self.assertIn(".tty[hidden]", self.style)


@unittest.skipUnless(NODE, "Máy không có Node")
class TerminalHelperTests(unittest.TestCase):
    """Chạy các hàm thuần của terminal.js trong Node, so kết quả ở đây."""

    CASES = r"""
const t = require(process.argv[1]);
const items = [
  { kind: "Trang", title: "Trang chủ", url: "/" },
  { kind: "Trang", title: "Thị trường", url: "/thi-truong" },
  { kind: "Trang", title: "Thị trường theo ngày", url: "/thi-truong/lich-su" },
  { kind: "Trang", title: "Vé máy bay rẻ", url: "/ve-re" },
  { kind: "Trang", title: "Bảng vĩ mô", url: "/vi-mo" },
  { kind: "Trang", title: "Việt Nam và ASEAN", url: "/vi-mo/asean" },
  { kind: "Trang", title: "Máy chủ", url: "/may-chu" },
  { kind: "Trang", title: "Trùng tên", url: "/ve-re" },
  { kind: "Trang", title: "Lạ", url: "javascript:alert(1)" },
  { kind: "Trang", title: "Trang khác", url: "//evil.example/x" },
  { kind: "Phân tích", title: "Lạm phát tháng 10: giá xăng kéo CPI", url: "/phan-tich/2026-11-10-lam-phat-thang-10", hint: "Tuần · 10/11/2026" },
  { kind: "Phân tích", title: "Vĩ mô tuần", url: "/phan-tich/2026-11-16-vi-mo-tuan" },
  { kind: "Vườn", title: "Lãi kép", url: "/vuon/lai-kep", hint: "Đã chín" },
  { kind: "Thư viện", title: "Tài liệu", url: "/thu-vien/abc" }
];
const pages = t.pagesFrom(items);
const posts = t.postsFrom(items);
const sources = { commands: t.visibleNames(), pages: pages, posts: posts };
const url = (found) => (found ? found.url : null);
const out = {
  pages: pages.map((p) => p.name),
  posts: posts.map((p) => p.name + ":" + p.kind),
  parse: ["  Thời   tiết ", "tro giup", "TRỢ-GIÚP", "sudo rm -rf /", "cd ~/ve-re", "", "lệnh-lạ abc"].map(t.parse),
  fold: [t.fold("Đường Lê Lợi"), t.squash("Ngẫu nhiên"), t.squash("thoi_tiet")],
  lookup: ["date", "NGÀY", "ngau nhien", "random", ":q", "?", "khong-co"].map(t.lookup),
  suggest: ["lss", "hlep", "sl", "thoitet", "ngauhien", "cdd", "w", "xyz", "", "wheather", "sudoo"].map((w) => t.suggest(w)),
  best: ["thi truong", "Thị Trường", "ve may bay", "vmb", "~/ve-re/", "asean", "vi mo", "trang chu", "may chu", "thi-truog", "xyz", ""]
    .map((q) => url(t.best(q, pages))),
  bestPost: ["lạm phát", "lam-phat-thang-10", "cpi", "lai kep", "vi-mo-tuan", "khong co bai nay"].map((q) => url(t.best(q, posts))),
  complete: ["c", "cd", "ng", "nga", "cd th", "cd Thị", "cd vmb", "cd vi", "cd zzz", "cat lam", "cat la", "cat 2026-11-1",
    "ls p", "theme s", "tim abc", "he", "zz", "", "   "].map((line) => t.complete(line, sources)),
  safe: ["/ve-re", "/tim?q=lãi", "//evil.example", "/\\evil", "javascript:alert(1)", "https://x.example", "/a b", null]
    .map(t.safeUrl),
  slug: ["/", "/ve-re", "/vi-mo/asean/", "https://hoangphucle.com/may-chu?x=1#y"].map(t.slugOf),
  postAt: ["/vuon/lai-kep", "/phan-tich/2026-11-10-lam-phat-thang-10/", "/vuon", "/ve-re"].map(t.postAt),
  parent: ["/phan-tich/bai-x", "/ve-re", "/", "/a/b/c?q=1"].map(t.parentPath),
  display: ["/", "/ve-re/", "/t%C3%ACm", "/%E0%A4"].map(t.displayPath),
  bar: [t.bar(38, 10), t.bar(150, 4), t.bar(-3, 4), t.bar("x", 4), t.bar(100)],
  hidden: t.COMMANDS.filter((c) => c.hidden).map((c) => c.name),
  visible: t.visibleNames()
};
process.stdout.write(JSON.stringify(out));
"""

    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "-e", cls.CASES, str(SCRIPT)], capture_output=True, text=True, timeout=30,
                              check=False)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.out = json.loads(done.stdout)

    def test_pages_and_posts_from_the_palette_index(self):
        # Trang lạ (javascript:, trang khác) bị bỏ, trang trùng tên chỉ giữ một, Thư viện không phải bài.
        self.assertEqual(self.out["pages"], ["~", "thi-truong", "thi-truong/lich-su", "ve-re", "vi-mo", "vi-mo/asean",
                                             "may-chu"])
        self.assertEqual(self.out["posts"], ["2026-11-10-lam-phat-thang-10:phan-tich", "2026-11-16-vi-mo-tuan:phan-tich",
                                             "lai-kep:vuon"])

    def test_parse(self):
        weather, help_split, help_accent, sudo, cd, empty, unknown = self.out["parse"]
        self.assertEqual((weather["name"], weather["args"], weather["raw"]), ("thoi-tiet", [], "Thời tiết"))
        self.assertEqual(help_split["name"], "help")
        self.assertEqual(help_accent["name"], "help")
        self.assertEqual((sudo["name"], sudo["args"]), ("sudo", ["rm", "-rf", "/"]))
        self.assertEqual((cd["name"], cd["args"]), ("cd", ["~/ve-re"]))
        self.assertEqual(empty["name"], "")
        self.assertEqual((unknown["name"], unknown["word"]), ("", "lệnh-lạ"))

    def test_accent_insensitive_names(self):
        self.assertEqual(self.out["fold"], ["duong le loi", "ngaunhien", "thoitiet"])
        self.assertEqual(self.out["lookup"], ["ngay", "ngay", "ngau-nhien", "ngau-nhien", "exit", "help", ""])

    def test_suggest_closest_command(self):
        self.assertEqual(self.out["suggest"], ["ls", "help", "ls", "thoi-tiet", "ngau-nhien", "cd", "", "", "", "weather",
                                               ""])

    def test_fuzzy_page_match(self):
        self.assertEqual(self.out["best"], ["/thi-truong", "/thi-truong", "/ve-re", "/ve-re", "/ve-re", "/vi-mo/asean",
                                            "/vi-mo", "/", "/may-chu", "/thi-truong", None, None])
        self.assertEqual(self.out["bestPost"], ["/phan-tich/2026-11-10-lam-phat-thang-10",
                                                "/phan-tich/2026-11-10-lam-phat-thang-10",
                                                "/phan-tich/2026-11-10-lam-phat-thang-10", "/vuon/lai-kep",
                                                "/phan-tich/2026-11-16-vi-mo-tuan", None])

    def test_tab_completion(self):
        done = [(item["value"], item["options"]) for item in self.out["complete"]]
        self.assertEqual(done, [
            ("c", ["cat", "cd", "clear"]),
            ("cd ", []),
            ("nga", []),
            ("nga", ["ngau-nhien", "ngay"]),
            ("cd thi-truong", []),
            ("cd thi-truong", []),
            ("cd ve-re", []),
            ("cd vi-mo", []),
            ("cd zzz", []),
            ("cat lam-phat-thang-10", []),
            ("cat la", ["lai-kep", "lam-phat-thang-10"]),
            ("cat 2026-11-1", ["2026-11-10-lam-phat-thang-10", "2026-11-16-vi-mo-tuan"]),
            ("ls phan-tich", []),
            ("theme sang", []),
            ("tim abc", []),
            ("help ", []),
            ("zz", []),
            ("", []),
            ("   ", []),
        ])

    def test_only_local_links(self):
        self.assertEqual(self.out["safe"], ["/ve-re", "/tim?q=lãi", "", "", "", "", "", ""])
        self.assertEqual(self.out["slug"], ["~", "ve-re", "vi-mo/asean", "may-chu"])

    def test_paths(self):
        self.assertEqual(self.out["postAt"], [{"kind": "vuon", "slug": "lai-kep"},
                                              {"kind": "phan-tich", "slug": "2026-11-10-lam-phat-thang-10"}, None, None])
        self.assertEqual(self.out["parent"], ["/phan-tich", "/", "/", "/a/b"])
        self.assertEqual(self.out["display"], ["~", "~/ve-re", "~/tìm", "~/%E0%A4"])

    def test_bar(self):
        self.assertEqual(self.out["bar"], ["████░░░░░░", "████", "░░░░", "░░░░", "██████████"])

    def test_secret_commands_stay_out_of_help(self):
        self.assertIn("sudo", self.out["hidden"])
        self.assertIn("rm", self.out["hidden"])
        for name in self.out["hidden"]:
            self.assertNotIn(name, self.out["visible"])
        for name in ("help", "ls", "cd", "cat", "tim", "ngau-nhien", "whoami", "may-mini", "thoi-tiet", "ngay", "clear",
                     "theme", "exit", "history"):
            self.assertIn(name, self.out["visible"])


if __name__ == "__main__":
    unittest.main()
