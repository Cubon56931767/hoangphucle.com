#!/usr/bin/env python3
"""Đổi tên asset đã sửa bằng hậu tố hash nội dung để qua mặt bản cache cũ của Cloudflare.

Image gốc đặt asset tên có hash (locale-vi-D6EI_c03.js) và phục vụ với cache-control immutable một năm, nên khi dich_vi.py
sửa chữ mà giữ tên, Cloudflare vẫn trả bản cũ cho tới khi hết hạn. Script làm ba việc:
1. Với mỗi file JS đã sửa trong <thư mục đã sửa>, chép sang tên mới <tên>.hpl-<8 ký tự sha256 nội dung>.js (giữ cả file tên cũ
   để trình duyệt đang mở không vỡ).
2. Dùng import map (một thẻ script type=importmap có nonce của trang) trong dashboard.html ánh xạ URL cũ sang URL mới.
   Import map áp cho cả import tĩnh và import() động, theo URL đã được giải ra, nên các chunk khác vẫn viết tên cũ mà
   không phải đổi nội dung (đổi nội dung chunk khác sẽ kéo theo đổi tên cả chuỗi tới main, mà các chunk import vòng nhau
   nên không có hash ổn định). dashboard.html là no-store nên luôn mới.
3. Báo lỗi (mã 1) nếu không có file nào, nếu dashboard.html đã có import map, hay nếu không chunk gốc nào tham chiếu tên cũ
   (bản gốc đổi cách nạp, import map sẽ vô tác dụng).

Cách dùng:  bam_ten.py <dashboard.html> <thư mục asset đã sửa> <thư mục asset gốc>
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

NONCE = "wm-static-bootstrap"


def ten_moi(path):
    h = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    return f"{path.stem}.hpl-{h}{path.suffix}"


def chen_import_map(html, cap):
    """Chèn import map ngay sau <head>, trước mọi script module. Trả về html mới."""
    if re.search(r'<script[^>]*type=["\']importmap', html):
        raise SystemExit("LỖI bam_ten: dashboard.html đã có import map, cần gộp tay.")
    thẻ = f'<script type="importmap" nonce="{NONCE}">{json.dumps({"imports": cap}, separators=(",", ":"))}</script>\n'
    out, n = re.subn(r"(<head[^>]*>)", lambda m: m.group(1) + "\n" + thẻ, html, count=1)
    if n != 1:
        raise SystemExit("LỖI bam_ten: dashboard.html không có thẻ <head>.")
    return out


def lam(html, da_sua, goc, tien_to="/assets/"):
    """Chép file tên mới trong thư mục da_sua; trả về (html mới, danh sách (tên cũ, tên mới))."""
    files = sorted(p for p in da_sua.glob("*.js") if ".hpl-" not in p.name)
    if not files:
        raise SystemExit("LỖI bam_ten: không có file JS đã sửa nào để đổi tên.")
    cap, ds = {}, []
    for p in files:
        co_tham_chieu = any(
            p.name in q.read_text(encoding="utf-8", errors="ignore")
            for q in goc.glob("*.js") if q.name != p.name
        )
        if not co_tham_chieu:
            raise SystemExit(f"LỖI bam_ten: không chunk gốc nào tham chiếu {p.name}; import map sẽ vô tác dụng.")
        moi = ten_moi(p)
        shutil.copyfile(p, da_sua / moi)
        cap[tien_to + p.name] = tien_to + moi
        ds.append((p.name, moi))
    return chen_import_map(html, cap), ds


def main(argv):
    if len(argv) != 4:
        raise SystemExit(__doc__)
    html_path = Path(argv[1])
    html, ds = lam(html_path.read_text(encoding="utf-8"), Path(argv[2]), Path(argv[3]))
    html_path.write_text(html, encoding="utf-8")
    for cu, moi in ds:
        print(f"bam_ten: {cu} -> {moi}")
    print(f"bam_ten: đã đổi tên {len(ds)} file, import map đã chèn vào {html_path.name}")


if __name__ == "__main__":
    main(sys.argv)
