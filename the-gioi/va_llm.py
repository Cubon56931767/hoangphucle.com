#!/usr/bin/env python3
"""Vá máy chủ World Monitor để dùng được model Claude: bỏ temperature và top_p khỏi body, nâng trần token tóm tắt.

Đường LLM "generic" (LLM_API_URL, tương thích OpenAI) của bản gốc luôn gửi temperature
(và bài tóm tắt còn gửi top_p). Claude 5.5 từ chối temperature, Claude 4.x từ chối khi có
cả temperature lẫn top_p, đều trả HTTP 400. Script tìm mọi chỗ dựng body chat/completions
trong mã đã build (JSON.stringify({... messages ... temperature ...})) và bọc bằng
hplBoNhiet(), hàm này bỏ hai trường đó khi tên model bắt đầu bằng "claude". Nhà cung cấp
khác giữ nguyên.
Thêm nữa: SUMMARY_MAX_TOKENS (100) quá thấp cho Claude, bản tóm tắt bị loại vì chạm trần; nâng lên 300 khi LLM_MODEL bắt đầu bằng claude.

Dùng: va_llm.py <thư mục api lấy từ image> <thư mục ghi file đã vá> [số chỗ dự kiến]
Chỉ ghi các file có sửa, giữ đường dẫn tương đối. Số chỗ khác dự kiến thì dừng, mã lỗi 1.
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 8  # temperature: news 2 (callLlm, tóm tắt), chat-analyst 2, intelligence 1, market 1, brief-why-matters 1; trần token tóm tắt: news 1
HAM = (
    "\nfunction hplBoNhiet(b){if(b&&typeof b===\"object\"&&"
    "String(b.model||\"\").toLowerCase().startsWith(\"claude\")){"
    "const r={...b};delete r.temperature;delete r.top_p;return r}return b}\n"
)
MO = re.compile(r"JSON\.stringify\(\s*(?=\{)")
TRAN = re.compile(r"var SUMMARY_MAX_TOKENS = 100;")
TRAN_MOI = 'var SUMMARY_MAX_TOKENS = /^claude/i.test(process.env.LLM_MODEL || "") ? 300 : 100;'
KHOA = re.compile(r"(?<![\w.$])temperature\s*[,:}]")


def het_chuoi(s, i, q):
    """i ở sau dấu mở chuỗi q; trả về vị trí sau dấu đóng."""
    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if q == "`" and s[i : i + 2] == "${":
            i = het_ngoac(s, i + 1) + 1
            continue
        if c == q:
            return i + 1
        i += 1
    raise ValueError("chuỗi không đóng")


def het_ngoac(s, i):
    """s[i] là '{'; trả về vị trí của '}' tương ứng."""
    sau, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in "'\"`":
            i = het_chuoi(s, i + 1, c)
            continue
        if s[i : i + 2] == "//":
            i = s.find("\n", i)
            if i < 0:
                break
            continue
        if s[i : i + 2] == "/*":
            i = s.find("*/", i) + 2
            continue
        if c == "{":
            sau += 1
        elif c == "}":
            sau -= 1
            if sau == 0:
                return i
        i += 1
    raise ValueError("ngoặc không đóng")


def va(s):
    """Trả về (mã đã vá, số chỗ)."""
    ra, cuoi, dem = [], 0, 0
    for m in MO.finditer(s):
        if m.start() < cuoi:
            continue
        a = m.end()
        b = het_ngoac(s, a)
        lit = s[a : b + 1]
        if "messages" in lit and KHOA.search(lit):
            ra += [s[cuoi : m.start()], "JSON.stringify(hplBoNhiet(", lit, ")"]
            cuoi = b + 1
            while s[cuoi].isspace():
                cuoi += 1
            dem += 1
            if s[cuoi] != ")":
                raise ValueError("JSON.stringify không đóng ngay sau literal")
    ra.append(s[cuoi:])
    out = "".join(ra)
    if dem and "function hplBoNhiet" not in out:
        out += HAM
    # Claude trả lời dài hơn trần 100 token của bản tóm tắt nên bị loại; nâng lên 300 chỉ khi LLM_MODEL là claude.
    out, so_tran = TRAN.subn(TRAN_MOI, out)
    return out, dem + so_tran


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_llm.py <thư mục api> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    tong, ghi = 0, []
    for f in sorted(nguon.rglob("*")):
        if f.suffix not in (".js", ".mjs") or "node_modules" in f.parts or not f.is_file():
            continue
        s = f.read_text(encoding="utf-8")
        if "JSON.stringify(" not in s or "temperature" not in s:
            continue
        moi, dem = va(s)
        if dem:
            ghi.append((f.relative_to(nguon), moi, dem))
            tong += dem
    if tong != du_kien:
        print(
            f"LỖI va_llm: vá được {tong} chỗ, dự kiến {du_kien}. Có thể bản gốc đã đổi mã gọi LLM; "
            "cần xem lại trước khi dựng image.",
            file=sys.stderr,
        )
        return 1
    for rel, moi, dem in ghi:
        d = dich / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text(moi, encoding="utf-8")
        print(f"  {rel}: {dem} chỗ")
    print(f"va_llm: đã vá {tong} chỗ trong {len(ghi)} file")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
