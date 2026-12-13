#!/usr/bin/env python3
"""Mở WM Analyst cho người đăng nhập bằng tài khoản hoangphucle.com mà chưa ở hạng Pro (Cơ bản, Bạn bè).

Hạng Thân thiết và Chủ trang mở mọi bảng Pro theo đúng đường bản gốc dành cho bản tự chạy: /api/selfhost-key (do
trang/the_gioi.py trả lời) báo "active" nên isSelfHostKeyUnlocked() đúng, không phải vá gì. Hạng thấp hơn chỉ được WM
Analyst (có hạn mức mỗi ngày, máy chủ kiểm), nên vá hai chỗ trong chunk App:
1. PanelLayoutManager.gateReasonFor: bảng "chat-analyst" coi như không khoá khi window.hplAnalyst là true.
2. Ô WM Analyst nổi (AnalystFloatingHud, isPro): như trên, để câu hỏi gợi ý gửi thẳng thay vì chỉ mở bảng.
window.hplAnalyst do tuy_bien.py đặt từ cookie hpl_tg_dn. Đây chỉ là chuyện vẽ giao diện: mọi lượt hỏi đi qua Flask, nơi
kiểm phiên, hạng và lượt còn lại; không đăng nhập thì 401.

Dùng: va_dang_nhap.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]
Chunk App đã được va_bien_the.py vá trước (ghi vào cùng thư mục ghi), nên nếu thư mục ghi đã có file cùng tên thì vá tiếp
lên bản đó. Số chỗ khác dự kiến thì dừng, mã 1. Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import re
import sys
from pathlib import Path

DU_KIEN = 2
DAU = "window.hplAnalyst===!0"
CONG = re.compile(r'(isDesktopApp&&([\w$]+)==="telegram-intel";let ([\w$]+)=[\w$]+\([\w$]+,[\w$]+\);)')
HUD = re.compile(r"(isPro:\(\)=>[\w$]+\([\w$]+\(\)\))(,getTier:)")


def va(s):
    """Trả về (mã đã vá, số chỗ). Mỗi mẫu phải khớp đúng một lần, đã vá rồi thì không vá nữa."""
    if DAU in s:
        return s, 0
    dem = 0
    if len(CONG.findall(s)) == 1:
        s = CONG.sub(lambda m: m.group(1) + f'if({m.group(2)}==="chat-analyst"&&{DAU}){m.group(3)}="none";', s)
        dem += 1
    if len(HUD.findall(s)) == 1:
        s = HUD.sub(lambda m: m.group(1) + f"||{DAU}" + m.group(2), s)
        dem += 1
    return s, dem


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_dang_nhap.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    tong, ghi = 0, []
    for f in sorted(nguon.glob("*.js")):
        if ".hpl-" in f.name:
            continue
        da_vá = dich / f.name
        s = (da_vá if da_vá.exists() else f).read_text(encoding="utf-8")
        if "telegram-intel" not in s or "isPro:" not in s:
            continue
        moi, dem = va(s)
        if dem:
            ghi.append((f.name, moi))
            tong += dem
    if tong != du_kien or len(ghi) != 1:
        print(f"LỖI va_dang_nhap: vá được {tong} chỗ trong {len(ghi)} file, dự kiến {du_kien} chỗ trong 1 file. Có thể bản "
              "gốc đã đổi cách khoá bảng Pro; cần xem lại trước khi dựng image.", file=sys.stderr)
        return 1
    dich.mkdir(parents=True, exist_ok=True)
    for ten, moi in ghi:
        (dich / ten).write_text(moi, encoding="utf-8")
        print(f"va_dang_nhap: đã vá {ten}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
