#!/usr/bin/env python3
"""Cho các biến thể của World Monitor (Tech, Finance, Hàng hoá, Năng lượng, Tin vui) chạy ngay trên the-gioi.hoangphucle.com.

Bản gốc chọn biến thể theo tên miền (tech.worldmonitor.app...), và nút chuyển biến thể trỏ sang các tên miền đó. Gói JS dựng sẵn
chứa đủ cấu hình mọi biến thể, nên chỉ cần đổi hai chỗ:
1. Chunk theme-colors (nơi tính SITE_VARIANT): sau bước đọc tên miền, đọc window.hplBienThe (do tuy_bien.py đặt từ ?variant=
   hay sessionStorage) và dùng nếu là một biến thể hợp lệ.
2. Chunk App (bảng URL của nút chuyển biến thể trên thanh trên, và đường dự phòng VARIANT_META của menu điện thoại): đổi các địa
   chỉ worldmonitor.app thành /?variant=<tên>, cùng tên miền.

Dùng: va_bien_the.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]
Ghi file đã vá (tên giữ nguyên) vào thư mục ghi; bam_ten.py sau đó đổi tên theo hash. Số chỗ khác dự kiến thì dừng, mã 1.
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import json
import re
import sys
from pathlib import Path

BIEN_THE = ["full", "tech", "finance", "commodity", "energy", "happy"]
DU_KIEN = 3  # hai chỗ ở chunk App, một chỗ ở chunk theme-colors
MAU_HOST = 'const e=(t=window.location)==null?void 0:t.hostname;if(!e)return U;'
MOI_HOST = MAU_HOST + "if(" + json.dumps(BIEN_THE) + ".includes(window.hplBienThe))return window.hplBienThe;"
MAU_URL = ("{full:\"https://www.worldmonitor.app/dashboard\",tech:\"https://tech.worldmonitor.app/dashboard\","
           "finance:\"https://finance.worldmonitor.app/dashboard\",commodity:\"https://commodity.worldmonitor.app/dashboard\","
           "energy:\"https://energy.worldmonitor.app/dashboard\",happy:\"https://happy.worldmonitor.app/dashboard\"}")
MOI_URL = "{" + ",".join(f'{b}:"/?variant={b}"' for b in BIEN_THE) + "}"


# Menu điện thoại gọi navigateToVariant không kèm href, nên app lấy URL từ VARIANT_META (worldmonitor.app); đổi thành /?variant=.
MAU_META = re.compile(r'(\w+)\.href\|\|\(\((\w+)=(\w+)\[(\w+)\]\)==null\?void 0:\2\.url\)')


def va(s):
    """Trả về (mã đã vá, số chỗ vá được: 0 hay 1 cho mỗi mẫu khớp đúng một lần)."""
    dem = 0
    for cu, moi in ((MAU_HOST, MOI_HOST), (MAU_URL, MOI_URL)):
        if s.count(cu) == 1 and moi not in s:
            s = s.replace(cu, moi)
            dem += 1
    if len(MAU_META.findall(s)) == 1:
        s = MAU_META.sub(lambda m: f'{m.group(1)}.href||"/?variant="+{m.group(4)}', s)
        dem += 1
    return s, dem


def main(argv):
    if len(argv) < 3:
        print("Dùng: va_bien_the.py <thư mục assets gốc> <thư mục ghi> [số chỗ dự kiến]", file=sys.stderr)
        return 2
    nguon, dich = Path(argv[1]), Path(argv[2])
    du_kien = int(argv[3]) if len(argv) > 3 else DU_KIEN
    tong, ghi = 0, []
    for f in sorted(nguon.glob("*.js")):
        if ".hpl-" in f.name:
            continue
        s = f.read_text(encoding="utf-8")
        if MAU_HOST not in s and MAU_URL not in s and not MAU_META.search(s):
            continue
        moi, dem = va(s)
        if dem:
            ghi.append((f.name, moi))
            tong += dem
    if tong != du_kien or len(ghi) != 2:
        print(f"LỖI va_bien_the: vá được {tong} chỗ trong {len(ghi)} file, dự kiến {du_kien}. Có thể bản gốc đã đổi cách "
              "chọn biến thể; cần xem lại trước khi dựng image.", file=sys.stderr)
        return 1
    dich.mkdir(parents=True, exist_ok=True)
    for ten, moi in ghi:
        (dich / ten).write_text(moi, encoding="utf-8")
        print(f"va_bien_the: đã vá {ten}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
