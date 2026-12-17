#!/bin/sh
# Lấy bản World Monitor mới nhất rồi tùy biến lại. Chạy trên Mac mini: sh ~/personal-site/the-gioi/cap-nhat.sh
set -eu
export PATH="$HOME/.local/bin:$HOME/bin:$HOME/the-gioi/lima/bin:$HOME/the-gioi/node/bin:$PATH"
# Máy ảo colima riêng (hồ sơ the-gioi), tách khỏi Immich và Paperless ở hồ sơ default.
# Không tự lùi về default: máy riêng chưa bật thì dừng với lỗi.
export DOCKER_HOST="unix://$HOME/.colima/the-gioi/docker.sock"
WM="$HOME/the-gioi/worldmonitor"
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$WM"
git pull --ff-only
COMMIT="$(git rev-parse HEAD)"
cp "$HERE/docker-compose.override.yml" "$WM/docker-compose.override.yml"
docker pull ghcr.io/koala73/worldmonitor-selfhosted:main
docker compose pull --ignore-buildable
mkdir -p tuy-bien
ID="$(docker create ghcr.io/koala73/worldmonitor-selfhosted:main)"
docker cp "$ID:/usr/share/nginx/html/dashboard.html" tuy-bien/dashboard.goc.html
docker rm "$ID" >/dev/null
python3 "$HERE/tuy_bien.py" tuy-bien/dashboard.goc.html tuy-bien/dashboard.html "$COMMIT"
# Sửa chữ tiếng Việt (dich_vi.py): lấy thư mục assets gốc ra, ghi các file đã sửa vào tuy-bien/assets.
TAM="$(mktemp -d)"
ID="$(docker create ghcr.io/koala73/worldmonitor-selfhosted:main)"
docker cp "$ID:/usr/share/nginx/html/assets" "$TAM/assets"
docker rm "$ID" >/dev/null
rm -rf tuy-bien/assets
python3 "$HERE/dich_vi.py" "$TAM/assets" "$HERE/vi-sua.json" tuy-bien/assets
# Tiêu đề tiếng Việt của bản tin quốc gia (va_tieu_de.py), ghi chung tuy-bien/assets; bam_ten.py bên dưới đổi tên theo hash.
python3 "$HERE/va_tieu_de.py" "$TAM/assets" tuy-bien/assets
# Biến thể (va_bien_the.py): chọn bằng ?variant= trên cùng tên miền, nút chuyển ở lại the-gioi.hoangphucle.com. Ghi chung tuy-bien/assets.
python3 "$HERE/va_bien_the.py" "$TAM/assets" tuy-bien/assets
# Đăng nhập bằng tài khoản hoangphucle.com (va_dang_nhap.py): mở WM Analyst cho hạng Cơ bản, Bạn bè. Vá tiếp lên chunk App
# mà va_bien_the.py vừa ghi, nên phải chạy sau nó.
python3 "$HERE/va_dang_nhap.py" "$TAM/assets" tuy-bien/assets
# Đăng nhập Clerk và nâng cấp Pro trỏ về worldmonitor.app (va_khach.py): chuyển sang /hpl/dang-nhap hay bỏ. Vá tiếp lên cùng thư mục.
python3 "$HERE/va_khach.py" "$TAM/assets" tuy-bien/assets
# Cloudflare giữ asset cũ (immutable một năm) nên file đã sửa được chép thêm bản tên có hậu tố hash nội dung, và
# dashboard.html có import map trỏ tên cũ sang tên mới (bam_ten.py). File tên cũ vẫn nằm trong image.
python3 "$HERE/bam_ten.py" tuy-bien/dashboard.html tuy-bien/assets "$TAM/assets"
rm -rf "$TAM"
# Vá đường LLM generic (va_llm.py): bỏ temperature và top_p khi model là Claude. Lấy thư mục api gốc ra, ghi file đã vá vào tuy-bien/api.
TAM="$(mktemp -d)"
ID="$(docker create ghcr.io/koala73/worldmonitor-selfhosted:main)"
docker cp "$ID:/app/api" "$TAM/api"
docker rm "$ID" >/dev/null
rm -rf tuy-bien/api
python3 "$HERE/va_llm.py" "$TAM/api" tuy-bien/api
# Vá bootstrap (va_bootstrap.py): thêm khoá insightsVi cho bản tiếng Việt của ô Tóm tắt thế giới. Ghi chung thư mục tuy-bien/api.
python3 "$HERE/va_bootstrap.py" "$TAM/api" tuy-bien/api
rm -rf "$TAM"
# Image gốc để sẵn bản nén .br và .gz cạnh mỗi asset; nginx ưu tiên chúng nên bản đã sửa không được phục vụ.
# Vì vậy chép đè rồi xoá hai bản nén của đúng các file đã sửa (cần root, xong trả về appuser).
printf 'FROM ghcr.io/koala73/worldmonitor-selfhosted:main\nCOPY dashboard.html /usr/share/nginx/html/dashboard.html\nCOPY assets/ /tmp/hpl-assets/\nCOPY api/ /tmp/hpl-api/\nUSER root\nRUN cd /tmp/hpl-assets && for f in *; do cp "$f" /usr/share/nginx/html/assets/; rm -f "/usr/share/nginx/html/assets/$f.br" "/usr/share/nginx/html/assets/$f.gz"; done && rm -rf /tmp/hpl-assets\nRUN cp -r /tmp/hpl-api/. /app/api/ && rm -rf /tmp/hpl-api\nUSER appuser\n' > tuy-bien/Dockerfile
docker compose up -d --build
echo "Xong, commit gốc $COMMIT"
