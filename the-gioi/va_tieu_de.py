#!/usr/bin/env python3
"""Cho client hiểu tiêu đề tiếng Việt của bản tin quốc gia (chunk format-intel-brief của World Monitor).

Bản tin quốc gia có khung cố định do lời nhắc quy định: SITUATION NOW, WHAT THIS MEANS FOR <nước>, KEY RISKS, OUTLOOK
(NEXT 24H/48H/72H), WATCH ITEMS. Client nhận ra tiêu đề bằng chuỗi tiếng Anh đúng chữ nên tiêu đề tiếng Việt sẽ hiện như
đoạn văn thường nếu không vá. va_llm.py bắt AI dùng bộ tiêu đề Việt bên dưới khi lang=vi; script này dạy client bộ đó:
1. Tập tiêu đề cố định: thêm TÌNH HÌNH HIỆN TẠI, RỦI RO CHÍNH, TRIỂN VỌNG, ĐIỂM CẦN THEO DÕI.
2. Tiêu đề "TÁC ĐỘNG ĐỐI VỚI <nước>" (in hoa) là tiêu đề mục, và hiện thành "Tác động đối với <tên nước>".
3. Dòng "24 GIỜ TỚI: ..." (48, 72) là dòng triển vọng như "NEXT 24H: ...".

Dùng: va_tieu_de.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]
Ghi file đã vá (tên giữ nguyên) vào thư mục ghi; bam_ten.py sau đó đổi tên theo hash. Số chỗ khác dự kiến thì dừng, mã 1.
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 4
VA = [
    ('new Set(["SITUATION NOW","KEY RISKS","OUTLOOK","WATCH ITEMS"])',
     'new Set(["SITUATION NOW","KEY RISKS","OUTLOOK","WATCH ITEMS",'
     '"TÌNH HÌNH HIỆN TẠI","RỦI RO CHÍNH","TRIỂN VỌNG","ĐIỂM CẦN THEO DÕI"])'),
    ("/^WHAT THIS MEANS FOR \\S/.test(",
     "/^(?:WHAT THIS MEANS FOR|TÁC ĐỘNG ĐỐI VỚI) \\S/.test("),
    ("e&&/^WHAT THIS MEANS FOR\\b/i.test(r)?`What this means for ${l(e)}`:u(r)",
     "e&&/^TÁC ĐỘNG ĐỐI VỚI /i.test(r)?`Tác động đối với ${l(e)}`:"
     "e&&/^WHAT THIS MEANS FOR\\b/i.test(r)?`What this means for ${l(e)}`:u(r)"),
    ('n.startsWith("NEXT ")', '/^(?:NEXT |\\d+ GIỜ TỚI:)/.test(n)'),
]


def va(s):
    """Mỗi mẫu phải khớp đúng một lần. Trả về (mã đã vá, số chỗ)."""
    if "TÁC ĐỘNG ĐỐI VỚI" in s:  # đã vá rồi
        return s, 0
    dem = 0
    for cu, moi in VA:
        if s.count(cu) == 1:
            s = s.replace(cu, moi)
            dem += 1
    return s, dem


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_tieu_de.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    files = [f for f in sorted(nguon.glob("format-intel-brief-*.js")) if "SITUATION NOW" in f.read_text(encoding="utf-8")]
    if len(files) != 1:
        print(f"LỖI va_tieu_de: tìm thấy {len(files)} chunk format-intel-brief, cần đúng 1.", file=sys.stderr)
        return 1
    moi, dem = va(files[0].read_text(encoding="utf-8"))
    if dem != du_kien:
        print(f"LỖI va_tieu_de: vá được {dem} chỗ, dự kiến {du_kien}. Có thể bản gốc đã đổi cách hiện bản tin quốc gia; "
              "cần xem lại trước khi dựng image.", file=sys.stderr)
        return 1
    dich.mkdir(parents=True, exist_ok=True)
    (dich / files[0].name).write_text(moi, encoding="utf-8")
    print(f"va_tieu_de: đã vá {dem} chỗ trong {files[0].name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
