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
rm -rf "$TAM"
# Image gốc để sẵn bản nén .br và .gz cạnh mỗi asset; nginx ưu tiên chúng nên bản đã sửa không được phục vụ.
# Vì vậy chép đè rồi xoá hai bản nén của đúng các file đã sửa (cần root, xong trả về appuser).
printf 'FROM ghcr.io/koala73/worldmonitor-selfhosted:main\nCOPY dashboard.html /usr/share/nginx/html/dashboard.html\nCOPY assets/ /tmp/hpl-assets/\nUSER root\nRUN cd /tmp/hpl-assets && for f in *; do cp "$f" /usr/share/nginx/html/assets/; rm -f "/usr/share/nginx/html/assets/$f.br" "/usr/share/nginx/html/assets/$f.gz"; done && rm -rf /tmp/hpl-assets\nUSER appuser\n' > tuy-bien/Dockerfile
docker compose up -d --build
echo "Xong, commit gốc $COMMIT"
