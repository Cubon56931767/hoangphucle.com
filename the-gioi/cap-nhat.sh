#!/bin/sh
# Lấy bản World Monitor mới nhất rồi tùy biến lại. Chạy trên Mac mini: sh ~/personal-site/the-gioi/cap-nhat.sh
set -eu
export PATH="$HOME/.local/bin:$HOME/bin:$HOME/the-gioi/lima/bin:$HOME/the-gioi/node/bin:$PATH"
# Dùng chung máy ảo colima có sẵn (hồ sơ default, cùng Immich và Paperless).
[ -S "$HOME/.colima/default/docker.sock" ] && export DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"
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
printf 'FROM ghcr.io/koala73/worldmonitor-selfhosted:main\nCOPY dashboard.html /usr/share/nginx/html/dashboard.html\n' > tuy-bien/Dockerfile
docker compose up -d --build
echo "Xong, commit gốc $COMMIT"
