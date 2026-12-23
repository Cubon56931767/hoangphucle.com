#!/usr/bin/env python3
"""Bỏ các đường dẫn về worldmonitor.app và hộp đăng nhập Clerk trong mã client (bản tự chạy không có Clerk, không có gói Pro).

1. clerk-*.js, openClerkSurface: khi không có khoá Clerk, bản gốc hiện thông báo "Sign-in is not available in this build."
   Thay bằng chuyển sang /hpl/dang-nhap (đăng nhập bằng tài khoản hoangphucle.com, trang/the_gioi.py). Mọi nơi gọi
   openSignIn, openSignUp (nút Follow, ô Bản tin tình báo, cài đặt...) đều đi qua hàm này nên cùng được dẫn đúng.
2. Dự phòng "nâng cấp" mở worldmonitor.app/pro trong tab mới (bảng quốc gia, thanh Pro, App): bỏ, thành không làm gì. Trang này
   không bán gói Pro; hạng do tài khoản hoangphucle.com quyết định.
3. Ngôi sao theo dõi nước (ô Chỉ số bất ổn quốc gia) chỉ lưu trong trình duyệt nhưng bản gốc chặn ở 3 nước rồi đẩy sang đăng nhập,
   nâng cấp Pro. Bản tự chạy không có gói Pro nên nâng trần lên 1000.
4. Liên kết chia sẻ bài viết (StoryModal) trỏ về api.worldmonitor.app/api/story (dữ liệu của trang chính thức; trên bản tự chạy
   đường /api/story trả 502). Đổi thành mở đúng bảng quốc gia trên trang đang xem: /?country=XX.

Dùng: va_khach.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]
Chunk App đã được va_bien_the.py và va_dang_nhap.py vá trước (ghi vào cùng thư mục ghi), nên file đã có ở thư mục ghi thì vá tiếp
lên bản đó. Số chỗ khác dự kiến thì dừng, mã 1. Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 8
# Hộp đăng nhập Clerk: tên hàm báo (j, J...) đổi theo mỗi bản dựng, và kết câu có hai dạng ("...;return}" hay "return ...,Promise.resolve()").
CLERK = re.compile(r'typeof document<"u"&&[\w$]+\("Sign-in is not available in this build\.",6e3\)(?:;return\}|,Promise\.resolve\(\))')
TRAN_SAO = re.compile(r'((?:const |,)[\w$]+=)3(,[\w$]+="wm-followed-countries-v1")')
CHIA_SE = re.compile(r"`\$\{[\w$]+\(\)\}/api/story\?\$\{([\w$]+)\.toString\(\)\}`")
VA = [
    ('window.open("https://worldmonitor.app/pro","_blank","noopener,noreferrer")', "void 0"),
    ('window.open("https://www.worldmonitor.app/pro#pricing","_blank","noopener,noreferrer")', "void 0"),
]


def va(s):
    """Trả về (mã đã vá, số chỗ). Mẫu đã vá rồi thì không còn nên không đếm lại."""
    dem = 0
    s, n = CLERK.subn(lambda m: 'location.href="/hpl/dang-nhap"' + (";return}" if m.group(0).endswith("}") else ",Promise.resolve()"), s)
    dem += n
    s, n = TRAN_SAO.subn(r"\g<1>1000\2", s)
    dem += n
    s, n = CHIA_SE.subn(r'location.origin+"/?country="+\1.get("c")', s)
    dem += n
    for cu, moi in VA:
        n = s.count(cu)
        if n:
            s = s.replace(cu, moi)
            dem += n
    return s, dem


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_khach.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    tong, ghi, clerk = 0, [], 0
    for f in sorted(nguon.glob("*.js")):
        if ".hpl-" in f.name:
            continue
        da_va = dich / f.name
        moi, dem = va((da_va if da_va.exists() else f).read_text(encoding="utf-8"))
        if dem:
            ghi.append((f.name, moi))
            tong += dem
            clerk += 1 if "hpl/dang-nhap" in moi and "Sign-in is not available" not in moi and f.name.startswith("clerk") else 0
    if tong != du_kien or not clerk:
        print(f"LỖI va_khach: vá được {tong} chỗ trong {len(ghi)} file, dự kiến {du_kien}. Có thể bản gốc đã đổi mã đăng nhập "
              "hay nâng cấp (bắt buộc vá được hộp đăng nhập Clerk); cần xem lại trước khi dựng image.", file=sys.stderr)
        return 1
    dich.mkdir(parents=True, exist_ok=True)
    for ten, moi in ghi:
        (dich / ten).write_text(moi, encoding="utf-8")
        print(f"va_khach: đã vá {ten}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
