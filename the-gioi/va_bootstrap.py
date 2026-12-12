#!/usr/bin/env python3
"""Vá /api/bootstrap của World Monitor để có khoá insightsVi (bản tiếng Việt của ô "Tóm tắt thế giới").

api/bootstrap.js trong image là một bundle tự đủ. Ba chỗ cần sửa:
1. BOOTSTRAP_CACHE_KEYS: thêm insightsVi -> news:insights:v1:vi (khoá Redis do dich_insights.py ghi).
2. ON_DEMAND_KEY_NAMES: xếp insightsVi vào nhóm on-demand, nhờ đó URL /api/bootstrap?keys=insightsVi&public=1 là URL công khai
   hợp lệ (mỗi khoá một URL riêng, nên CDN không trộn lẫn bản Anh và bản Việt).
3. ON_DEMAND_CACHE_PROFILES: cache CDN và trình duyệt ngắn (60 giây) thay vì mặc định 2 giờ của nhóm slow.

Dùng: va_bootstrap.py <thư mục api lấy từ image> <thư mục ghi file đã vá> [số chỗ dự kiến]
Số chỗ khác dự kiến thì dừng, mã lỗi 1 (bản gốc đổi cấu trúc). Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 3
TEP = "bootstrap.js"
VA = [
    (re.compile(r'(\n  insights: "news:insights:v1",)(?!\n  insightsVi)'),
     r'\1\n  insightsVi: "news:insights:v1:vi",'),
    (re.compile(r'(var ON_DEMAND_KEY_NAMES = /\* @__PURE__ \*/ new Set\(\[)(?!\n  "insightsVi")'),
     r'\1\n  "insightsVi",'),
    (re.compile(r"(var ON_DEMAND_CACHE_PROFILES = \{)(?!\n  insightsVi)"),
     r'\1\n  insightsVi: {\n    browser: "max-age=60, stale-while-revalidate=60, stale-if-error=300",\n'
     r'    cdn: "public, s-maxage=60, stale-while-revalidate=60, stale-if-error=300"\n  },'),
]


def va(s):
    """Trả về (mã đã vá, số chỗ)."""
    dem = 0
    for mau, moi in VA:
        s, n = mau.subn(moi, s)
        dem += n
    return s, dem


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_bootstrap.py <thư mục api> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    f = nguon / TEP
    if not f.is_file():
        print(f"LỖI va_bootstrap: không có {TEP} trong {nguon}.", file=sys.stderr)
        return 1
    moi, dem = va(f.read_text(encoding="utf-8"))
    if dem != du_kien:
        print(f"LỖI va_bootstrap: vá được {dem} chỗ, dự kiến {du_kien}. Có thể bản gốc đã đổi cấu trúc bootstrap; "
              "cần xem lại trước khi dựng image.", file=sys.stderr)
        return 1
    dich.mkdir(parents=True, exist_ok=True)
    (dich / TEP).write_text(moi, encoding="utf-8")
    print(f"va_bootstrap: đã vá {dem} chỗ trong {TEP}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
