#!/bin/bash
# Nhập khoá API cho Bảng tin thế giới. Chạy trên MacBook: bash the-gioi/nhap-khoa.sh
# Chỉ hỏi khoá miễn phí; thêm --claude để đổi khoá Claude (trả phí); ghi tên biến để chỉ hỏi biến đó, ví dụ:
#   bash the-gioi/nhap-khoa.sh EIA_API_KEY AISSTREAM_API_KEY
# Khoá gõ vào không hiện ra, không vào lịch sử lệnh, đi qua SSH (stdin). Chi tiết: nhap_khoa.py và README.md cùng thư mục.
set -euo pipefail
exec python3 "$(cd "$(dirname "$0")" && pwd)/nhap_khoa.py" "$@"
