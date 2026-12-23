#!/usr/bin/env python3
"""Vá máy chủ World Monitor để dùng được model Claude: bỏ temperature và top_p khỏi body, nâng trần token tóm tắt.

Đường LLM "generic" (LLM_API_URL, tương thích OpenAI) của bản gốc luôn gửi temperature
(và bài tóm tắt còn gửi top_p). Claude 5.5 từ chối temperature, Claude 4.x từ chối khi có
cả temperature lẫn top_p, đều trả HTTP 400. Script tìm mọi chỗ dựng body chat/completions
trong mã đã build (JSON.stringify({... messages ... temperature ...})) và bọc bằng
hplBoNhiet(), hàm này bỏ hai trường đó khi tên model bắt đầu bằng "claude". Nhà cung cấp
khác giữ nguyên.
Thêm nữa: SUMMARY_MAX_TOKENS (100) quá thấp cho Claude, bản tóm tắt bị loại vì chạm trần; nâng lên 300 khi LLM_MODEL bắt đầu bằng claude.

Claude 5.5 mặc định "suy nghĩ" trước khi trả lời và phần đó tính vào max_tokens: bài tóm tắt chọn tin nên hết trần 300 mà
nội dung rỗng (finish_reason length, "Empty response"). Request tóm tắt trực tiếp thêm thinking {type: "between_tools"} (cách
API chỉ để tắt suy nghĩ trên model này) khi LLM_MODEL là claude: 108 token thay vì hơn 400.

Bản gốc quên đưa lang vào lời nhắc hệ thống của chế độ analysis (cả hai biến thể full và tech): `analysis` luôn ra tiếng
Anh dù khách chọn tiếng Việt; thêm ${langInstruction} vào cuối hai lời nhắc đó.

Bản tin quốc gia (get-country-intel-brief) trả rỗng cả tiếng Anh lẫn Việt vì cùng lỗi suy nghĩ của Claude 5.5: trần 1100 token
bị phần suy nghĩ ăn hết ("Token-limited completion"), nên nâng lên 4000 khi LLM_MODEL là claude; riêng bản tiếng Việt (lời nhắc
dài, không có bước kiểm) còn bị ngắt "upstream request idle-timed out" vì suy nghĩ quá lâu, nên callLlm với stage
"country-intel-brief" cũng gửi thinking {type: "between_tools"} (5 hàm callLlm giống nhau trong 5 file, chỉ stage này bị ảnh hưởng).

Khoá cache tóm tắt (CACHE_VERSION v13) nâng thành v13vi để bỏ các bản analysis tiếng Anh lỡ lưu dưới khoá vi.

Vá ngôn ngữ AI (khách xem tiếng Việt thì AI viết tiếng Việt báo tài chính, ?lang=en giữ nguyên):
- Tóm tắt bài (news, chế độ brief và analysis): bản gốc đã nhận `lang` từ giao diện, đưa vào prompt và khoá cache; chỉ thêm
  hplPhongVan(lang) sau câu "Write the summary in Vietnamese." để đặt văn phong, không dùng dấu gạch dài.
- Bản tin quốc gia (intelligence, get-country-intel-brief): client có gửi `lang` và khoá cache có `lang`, nhưng prompt chỉ
  có dòng riêng cho tiếng Pháp nên tiếng Việt ra tiếng Anh; thêm dòng cho tiếng Việt và nâng phiên bản khoá cache của
  ngôn ngữ khác tiếng Anh (v10 và v11, nay thành v10vi2 và v11vi2 sau khi thêm tiêu đề tiếng Việt) để bỏ bản tiếng Anh lỡ lưu dưới khoá vi.

Dùng: va_llm.py <thư mục api lấy từ image> <thư mục ghi file đã vá> [số chỗ dự kiến]
Chỉ ghi các file có sửa, giữ đường dẫn tương đối. Số chỗ khác dự kiến thì dừng, mã lỗi 1.
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 31  # 22 chỗ cũ cộng 9 chỗ của news/v1/list-feed-digest.js (bản 4d48782c gói lại mã tóm tắt của news). 22 chỗ cũ: temperature: news 2 (callLlm, tóm tắt), chat-analyst 2, intelligence 1, market 1, brief-why-matters 1; trần token tóm tắt: news 1; ngôn ngữ: tóm tắt 1, bản tin quốc gia 1, khoá cache bản tin quốc gia 2, tắt suy nghĩ của bản tóm tắt 1, chế độ analysis thiếu lang 2, phiên bản khoá cache tóm tắt 1, trần token bản tin quốc gia 1, tắt suy nghĩ của bản tin quốc gia 5 (mỗi file một callLlm)
HAM = (
    "\nfunction hplBoNhiet(b){if(b&&typeof b===\"object\"&&"
    "String(b.model||\"\").toLowerCase().startsWith(\"claude\")){"
    "const r={...b};delete r.temperature;delete r.top_p;return r}return b}\n"
)
MO = re.compile(r"JSON\.stringify\(\s*(?=\{)")
TRAN = re.compile(r"var SUMMARY_MAX_TOKENS = 100;")
TRAN_MOI = 'var SUMMARY_MAX_TOKENS = /^claude/i.test(process.env.LLM_MODEL || "") ? 300 : 100;'
# Văn phong tiếng Việt cho mọi lời nhắc AI có `lang`. Không dùng dấu gạch dài (U+2014) trong chữ AI sinh ra.
PHONG_VAN = (
    "Write entirely in natural Vietnamese, in the style of Vietnamese financial and business newspapers "
    "(CafeF, VnEconomy, Tuoi Tre Kinh te): short clear sentences, no word-for-word translation, no stiff machine phrasing. "
    "Keep every number, unit, date and proper name exactly as in the source; keep tickers and well-known terms "
    "(Fed, GDP, ETF) as they are. Never use the em dash character; use a comma or a period instead."
)
# Khung bản tin quốc gia do prompt gốc quy định (tiêu đề tiếng Anh in hoa). Với tiếng Việt, yêu cầu bộ tiêu đề này; client
# nhận ra chúng nhờ va_tieu_de.py (cùng bộ chữ, phải khớp).
TIEU_DE_VI = (
    "Translate the section headings into Vietnamese and use exactly these, each on its own line in capitals: "
    "SITUATION NOW becomes TÌNH HÌNH HIỆN TẠI; WHAT THIS MEANS FOR X becomes TÁC ĐỘNG ĐỐI VỚI X; "
    "KEY RISKS becomes RỦI RO CHÍNH; OUTLOOK becomes TRIỂN VỌNG; NEXT 24H: NEXT 48H: NEXT 72H: become "
    "24 GIỜ TỚI: 48 GIỜ TỚI: 72 GIỜ TỚI:; WATCH ITEMS becomes ĐIỂM CẦN THEO DÕI. Keep the bullets and the layout unchanged."
)
HAM_TIEU_DE_VI = '\nfunction hplTieuDeVi(l){return l==="vi"?"\\n- IMPORTANT: ' + TIEU_DE_VI + '":""}\n'
HAM_PHONG_VAN = (
    "\nfunction hplPhongVan(l,p){return l===\"vi\"?(p||\" \")+\"" + PHONG_VAN + "\":\"\"}\n"
)
TOM_TAT = re.compile(r"(Write the summary in \$\{translateLanguageName\(opts\.lang\)\}\.)(?!\$\{hplPhongVan)")
TOM_TAT_MOI = r"\1${hplPhongVan(opts.lang)}"
QUOC_GIA = re.compile(
    r'\$\{lang === "fr" \? ("\\n- IMPORTANT: You MUST respond ENTIRELY in French language\.") : ""\}'
)
QUOC_GIA_MOI = r'${lang === "fr" ? \1 : hplPhongVan(lang, "\\n- IMPORTANT: ") + hplTieuDeVi(lang)}'
CACHE_TT = re.compile(r'var CACHE_VERSION = "v13";(?=[\s\S]{0,8000}summary:\$\{CACHE_VERSION\})')
BRIEF_TOKEN = re.compile(r"maxTokens: 1100,(?=\s+timeoutMs: UPSTREAM_TIMEOUT_MS,\s+systemAppend: frameworkRaw)")
BRIEF_TOKEN_MOI = 'maxTokens: /^claude/i.test(process.env.LLM_MODEL || "") ? 4000 : 1100,'
NGHI_QG = re.compile(r"(max_tokens: maxTokens)(\n\s+\}\)\))")
NGHI_QG_MOI = r'max_tokens: maxTokens,\n              ...(opts.stage === "country-intel-brief" ? hplTomTatKhongNghi() : {})\2'
PHAN_TICH = re.compile(
    r"(- Lead with the insight, no filler or elaboration|"
    r"- If intelligence context is provided, use it only if it relates to your chosen headline)(`;)"
)
PHAN_TICH_MOI = r"\1${langInstruction}\2"
NGHI = re.compile(r"(?<![\w])(max_tokens: SUMMARY_MAX_TOKENS,)(?! \.\.\.hplTomTatKhongNghi)")
NGHI_MOI = r"\1 ...hplTomTatKhongNghi(),"
HAM_NGHI = (
    '\nfunction hplTomTatKhongNghi(){return /^claude/i.test(process.env.LLM_MODEL || "")'
    ' ? { thinking: { type: "between_tools" } } : {}}\n'
)
KHOA_CACHE = [
    (re.compile(r'(opts\.lang === "en" \? "v13" : )"v10"'), r'\1"v10vi2"'),
    (re.compile(r'(opts\.lang === "en" \? "v14" : )"v11"'), r'\1"v11vi2"'),
]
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
    out, so_tt = TOM_TAT.subn(TOM_TAT_MOI, out)
    out, so_qg = QUOC_GIA.subn(QUOC_GIA_MOI, out)
    out, so_ct = CACHE_TT.subn('var CACHE_VERSION = "v13vi";', out)
    out, so_bt = BRIEF_TOKEN.subn(BRIEF_TOKEN_MOI, out)
    out, so_pt = PHAN_TICH.subn(PHAN_TICH_MOI, out)
    out, so_nghi = NGHI.subn(NGHI_MOI, out)
    out, so_nqg = NGHI_QG.subn(NGHI_QG_MOI, out)
    if "hplTomTatKhongNghi(" in out and "function hplTomTatKhongNghi" not in out:
        out += HAM_NGHI
    so_khoa = 0
    for mau, moi in KHOA_CACHE:
        out, n = mau.subn(moi, out)
        so_khoa += n
    if (so_tt or so_qg) and "function hplPhongVan" not in out:
        out += HAM_PHONG_VAN
    if so_qg and "function hplTieuDeVi" not in out:
        out += HAM_TIEU_DE_VI
    return out, dem + so_tran + so_tt + so_qg + so_khoa + so_nghi + so_pt + so_ct + so_bt + so_nqg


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
