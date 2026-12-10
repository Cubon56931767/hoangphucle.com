#!/bin/bash
# Đưa bản mới từ thư mục chờ (personal-site-moi) sang trang thật (personal-site).
# Chạy trên Mac Mini. Sai ở đâu là dừng ở đó, và tự quay lại bản cũ nếu đã chép file.
set -euo pipefail

MOI="${MOI:-/Users/chumay/personal-site-moi}"
THAT="${THAT:-/Users/chumay/personal-site}"
BASE="http://127.0.0.1:8090"
DICH_VU="system/com.hoangphucle.site"
GIO=$(date +%Y%m%d-%H%M%S)
SAO_LUU="backups/truoc-giao-dien-moi-$GIO"
CSDL_SAO_LUU="backups/site-$GIO.db"
# Mã nguồn ngoài templates và static, để quay lại được đúng bản cũ: mọi file .py ở thư mục gốc,
# cùng requirements.txt và changelog.json. Thiếu file nào trong số này thì danh sách tự bỏ qua.
FILE_CODE="$(cd "$THAT" && { ls *.py requirements.txt changelog.json 2>/dev/null || true; } | tr '\n' ' ')"

buoc() {
  echo
  echo "=== $1"
}

khoi_dong_lai() {
  sudo launchctl kickstart -k "$DICH_VU"
}

ma_http() {
  curl -s -o /dev/null --max-time 10 -w '%{http_code}' "$BASE$1" || true
}

cho_trang_len() {
  local lan
  for lan in $(seq 1 30); do
    [ "$(ma_http /)" = "200" ] && return 0
    sleep 1
  done
  return 1
}

kiem_tra() {
  # Danh sách đường dẫn phải trả 200 được truyền vào làm tham số.
  local dat=0 trang_chu duong_dan ma
  cho_trang_len || dat=1
  # curl không xin text/html thì trang trả bản chữ cho Terminal, bản đó không có chữ whoami.
  trang_chu=$(curl -s --max-time 10 -H "Accept: text/html" "$BASE/" || true)
  if grep -q "whoami" <<<"$trang_chu"; then
    echo "Đạt: trang chủ có chữ whoami"
  else
    echo "SAI: trang chủ không có chữ whoami"
    dat=1
  fi
  for duong_dan in "$@"; do
    ma=$(ma_http "$duong_dan")
    if [ "$ma" = "200" ]; then
      echo "Đạt: $duong_dan trả 200"
    else
      echo "SAI: $duong_dan trả $ma"
      dat=1
    fi
  done
  return "$dat"
}

xem_log() {
  echo
  echo "20 dòng cuối của logs/site.log:"
  tail -20 logs/site.log 2>/dev/null || echo "(chưa có log)"
}

tra_lai_file() {
  # Chép đè bản cũ lên. File mới không bị xoá, và bản cũ không dùng tới chúng.
  cp -Rp "$SAO_LUU/templates/." templates/
  cp -Rp "$SAO_LUU/static/." static/
  cp -Rp "$SAO_LUU/tests/." tests/
  local ten
  for ten in $FILE_CODE; do
    if [ -f "$SAO_LUU/$ten" ]; then cp -p "$SAO_LUU/$ten" "$ten"; fi
  done
}

cd "$THAT"

buoc "a) Việc script sẽ làm"
cat <<THONGBAO
Script này đưa bản mới từ $MOI sang $THAT.
Thứ tự: sao lưu, chép file, chạy kiểm thử, điền ô còn trống, khởi động lại trang, kiểm tra.
Sai ở bước nào thì dừng ở bước đó. Bản cũ sẽ được trả lại nếu file đã bị chép đè.
Không đụng tới .env, data/, tunnel/, logs/ và launchd.

Máy sẽ hỏi mật khẩu của Mac Mini một lần. Chữ không hiện khi gõ, đó là bình thường.
THONGBAO
# Hỏi mật khẩu ngay từ đầu, để lúc chép file xong là khởi động lại được luôn, trang không lệch giao diện lâu.
sudo -v
[ -f "$MOI/app.py" ] || { echo "SAI: không thấy bản mới ở $MOI. Chưa đổi gì cả."; exit 1; }
[ -f .env ] || { echo "SAI: không thấy .env ở $THAT. Chưa đổi gì cả."; exit 1; }

buoc "b) Sao lưu bản đang chạy"
umask 077
mkdir -p "$SAO_LUU"
cp -Rp templates static tests "$SAO_LUU"/
for ten in $FILE_CODE; do
  cp -p "$ten" "$SAO_LUU/$ten"
done
sqlite3 data/site.db ".backup '$CSDL_SAO_LUU'"
umask 022
echo "Giao diện và code cũ: $THAT/$SAO_LUU"
echo "Cơ sở dữ liệu cũ: $THAT/$CSDL_SAO_LUU"

buoc "c) Chép bản mới sang trang thật"
# Liệt kê thẳng từng --exclude ở đây, không để trong biến: zsh và bash xử lý biến khác nhau, từng làm chép nhầm .venv và data (6/11).
# content/phan-tich và static/phan-tich là bài và ảnh đã đăng tự động trên Mac Mini, không được chép đè.
rsync -a --exclude .git --exclude .venv --exclude tmp --exclude .claude --exclude .vscode --exclude __pycache__ \
  --exclude .env --exclude data --exclude tunnel --exclude logs --exclude backups --exclude bin \
  --exclude node_modules --exclude frontend/node_modules \
  --exclude content/phan-tich --exclude static/phan-tich --exclude content/phan-tich-the --exclude content/phan-tich-am-thanh \
  --exclude content/phan-tich-cho --exclude content/phan-tich-loi --exclude content/phan-tich-da-dang --exclude content/phan-tich-cu \
  --exclude content/tuong-pixel \
  "$MOI"/ "$THAT"/
echo "Đã chép xong."

buoc "c2) Cài thư viện Python còn thiếu (theo requirements.txt)"
# Không bắt buộc: thiếu Pillow thì trang vẫn chạy, chỉ dùng ảnh chia sẻ chung thay cho ảnh riêng từng trang.
# Gọi pip qua python: file .venv/bin/pip có thể trỏ nhầm đường dẫn (sau sự cố 6/11).
if .venv/bin/python -m pip install -q -r requirements.txt; then
  echo "Đã cài đủ."
else
  echo "CẢNH BÁO: chưa cài được thư viện (có thể do mạng). Trang vẫn chạy, làm tiếp."
fi

buoc "d) Chạy kiểm thử"
if ! .venv/bin/python -W ignore::ResourceWarning -m unittest discover -s tests; then
  echo
  echo "KIỂM THỬ CÓ LỖI. Không khởi động lại trang."
  # Trang đang chạy vẫn là bản cũ. Trả lại file cũ để giao diện của nó không bị lệch.
  tra_lai_file
  echo "Đã trả lại file cũ. Khách vẫn thấy bản cũ, không có gì hỏng."
  exit 1
fi

buoc "e) Điền các ô còn trống của trang Đang diễn ra"
if ! .venv/bin/python seed_now.py; then
  echo "SAI: seed_now.py báo lỗi. Không khởi động lại trang."
  tra_lai_file
  echo "Đã trả lại file cũ. Khách vẫn thấy bản cũ, không có gì hỏng."
  exit 1
fi

buoc "f) Khởi động lại trang"
khoi_dong_lai
sleep 2

buoc "g) Kiểm tra sau khi khởi động lại"
if kiem_tra /static/rain.js /doc-tin /dang-dien-ra /so-luu-but; then
  xem_log
  echo
  echo "=== XONG. Bản mới đã chạy."
  echo "Bản sao lưu nằm ở: $THAT/$SAO_LUU"
  exit 0
fi

xem_log

buoc "h) BẢN MỚI KHÔNG CHẠY ĐÚNG. Đang quay lại bản cũ"
tra_lai_file
khoi_dong_lai
sleep 2
# Cơ sở dữ liệu giữ nguyên: bản mới không đổi cấu trúc, và làm vậy thì không mất lời nhắn mới.
if kiem_tra /dang-dien-ra /so-luu-but; then
  echo
  echo "=== ĐÃ QUAY LẠI BẢN CŨ, trang đang chạy bình thường."
  echo "Bản mới chưa được đưa lên. Hãy xem phần log ở trên để biết lý do."
else
  echo
  echo "=== ĐÃ TRẢ LẠI FILE CŨ NHƯNG TRANG VẪN KHÔNG LÊN."
  echo "Bản sao lưu nằm ở: $THAT/$SAO_LUU và $THAT/$CSDL_SAO_LUU"
  xem_log
fi
exit 1
