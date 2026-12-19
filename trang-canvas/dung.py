"""Dựng trang khách nhiều file từ một artboard Design canvas (project/Main.dc.html của artifact) để chạy dưới CSP 'self'.

    python3 trang-canvas/dung.py <Main.dc.html> <thu-muc-ra> [--day-du]

Runtime của canvas cần eval và thuộc tính style viết tại chỗ, đều bị CSP_THU_MUC chặn. Script này tách khuôn <x-dc> ra
mau.js, lớp Component ra trang.js, CSS trong <helmet> ra trang.css (font Be Vietnam Pro, JetBrains Mono lấy từ
static/fonts thay cho Google Fonts), và dùng dc-mini.js (sc-for, sc-if, {{lỗ}}, sự kiện, setState) để vẽ.
Không có --day-du thì bỏ các hằng THEORY, BOOK (nguyên văn sách) và mục Lý thuyết: chỉ dùng --day-du cho trang có khoá
.chi-cho (xem trang/trang_khach.py), không bao giờ cho trang công khai.
"""
import json
import re
import shutil
import sys
from pathlib import Path

nguon, ra = Path(sys.argv[1]), Path(sys.argv[2])
repo = Path(__file__).resolve().parent.parent
day_du = "--day-du" in sys.argv
s = nguon.read_text(encoding="utf-8")

# 1. Khuôn giao diện: phần trong <x-dc> sau </helmet>
x = s[s.index("<x-dc>") + 6 : s.index("</x-dc>")]
helmet = x[x.index("<helmet>") : x.index("</helmet>")]
mau = x[x.index("</helmet>") + 9 :].strip()
css_goc = helmet[helmet.index("<style>") + 7 : helmet.index("</style>")]

# Thuộc tính sự kiện kiểu onClick đổi thành data-su-kien-*, để trình duyệt không coi là mã chạy tại chỗ (CSP).
mau = __import__("re").sub(r'\bon([A-Z][a-z]+)="', lambda m: f'data-su-kien-{m.group(1).lower()}="', mau)

# 2. Logic: lớp Component
js = s[s.index("data-dc-script") :]
js = js[js.index(">") + 1 : js.index("</script>")]
js = js.replace("class Component extends DCLogic", "class Component extends DCMini", 1)

if not day_du:
    dong = js.split("\n")
    giu = []
    bo_khoi = False
    for d in dong:
        t = d.strip()
        if t.startswith("const THEORY = ") or t.startswith("const BOOK = "):
            continue
        if t.startswith("this._d.forEach((c) => {") and not bo_khoi:
            bo_khoi = True
            giu.append("    this._d.forEach((c) => { c.theory = []; });")
            continue
        if bo_khoi:
            if t == "});":
                bo_khoi = False
            continue
        giu.append(d)
    js = "\n".join(giu)
    assert "THEORY" not in js and "BOOK" not in js and "bk." not in js, "còn sót nguyên văn sách"
    # Bỏ mục Lý thuyết nguyên văn trong khuôn
    a = mau.index('<h2 style="font-size: 20px; margin: 32px 0 8px; line-height: 1.3">{{h.theory}}</h2>')
    b = mau.index('<h2 style="font-size: 20px; margin: 32px 0 12px; line-height: 1.3">{{h.concepts}}</h2>')
    mau = mau[:a] + mau[b:]
    thay = {
        "L('Thuật ngữ chính (định nghĩa nguyên văn sách)', 'Key terms (book definitions)')": "L('Thuật ngữ chính', 'Key terms')",
        "L('Tóm tắt cuối chương (nguyên văn sách)', 'Chapter summary (book text)')": "L('Ý chính của chương', 'Chapter takeaways')",
    }
    for cu, moi in thay.items():
        assert cu in js, cu
        js = js.replace(cu, moi)
    i = js.index("footNote: L(")
    j = js.index("\n", i)
    js = js[:i] + (
        "footNote: L('Nguồn: Madura, J. (2020) Personal Finance, 7th edn, Pearson. Trang này là ghi chú ôn tập tự soạn: "
        "phần giải thích, công thức, mẹo nhớ, bẫy hay gặp và câu hỏi tự kiểm tra được viết lại bằng lời của người soạn "
        "(có Claude hỗ trợ), không chép nguyên văn sách. Số liệu thuế và hưu trí là số năm 2018 theo sách.', "
        "'Source: Madura, J. (2020) Personal Finance, 7th edn, Pearson. These are self-made revision notes: explanations, "
        "formulas, memory tricks, traps and practice questions are written in our own words (with help from Claude), not "
        "quoted from the book. Tax and retirement figures are the book\\'s 2018 numbers.')"
    ) + js[j:]
    # Còn nhắc tới "nguyên văn" ở chỗ nào khác thì báo
    for m in re.finditer(r"nguyên văn|from the book\)|book text|book definitions", js + mau):
        print("CẢNH BÁO còn chữ:", (js + mau)[max(0, m.start() - 60) : m.end() + 20])

ra.mkdir(parents=True, exist_ok=True)
(ra / "fonts").mkdir(exist_ok=True)

# 3. CSS: font tự lưu + CSS gốc
fonts_css = (repo / "frontend/styles/tokens.css").read_text(encoding="utf-8")
khoi = re.findall(r"/\*[^*]*\*/\s*@font-face\s*\{[^}]*\}", fonts_css)
font_out = []
for k in khoi:
    if "800" in k:
        continue
    k = k.replace("/static/fonts/", "fonts/")
    k = k.replace("font-weight: 400;", "font-weight: 400 500;").replace("font-weight: 600;", "font-weight: 600 700;")
    font_out.append(k)
    for ten in re.findall(r"fonts/([\w.-]+\.woff2)", k):
        shutil.copy(repo / "static/fonts" / ten, ra / "fonts" / ten)
assert len(font_out) == 6, len(font_out)
shutil.copy(repo / "static/fonts/LICENSE.txt", ra / "fonts/LICENSE.txt")
(ra / "trang.css").write_text("\n".join(font_out) + "\n" + css_goc.strip() + "\n", encoding="utf-8")

# 4. JS
(ra / "mau.js").write_text("window.MAU_TRANG = " + json.dumps(mau, ensure_ascii=False) + ";\n", encoding="utf-8")
(ra / "trang.js").write_text(js.strip() + "\nDCMini.gan(Component, document.getElementById('goc'));\n", encoding="utf-8")
shutil.copy(Path(__file__).with_name("dc-mini.js"), ra / "dc-mini.js")

tieu_de = re.search(r"<title>(.*?)</title>", s).group(1)
(ra / "index.html").write_text(
    f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{tieu_de}</title>
<link rel="stylesheet" href="trang.css">
</head>
<body>
<div id="goc"><noscript>Trang cần JavaScript để chạy.</noscript></div>
<script src="mau.js"></script>
<script src="dc-mini.js"></script>
<script src="trang.js"></script>
</body>
</html>
""",
    encoding="utf-8",
)
print("xong", ra, "day_du" if day_du else "ban-gon", sum(p.stat().st_size for p in ra.rglob("*") if p.is_file()), "byte")
