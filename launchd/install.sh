#!/bin/sh
# Chạy một lần bằng sudo trên Mac Mini. Việc làm:
# - cài hai dịch vụ (trang web và tunnel) để tự chạy khi bật máy và khi bị lỗi;
# - tắt chế độ tự ngủ của máy và của ổ đĩa. Màn hình vẫn tắt sau 30 phút.
set -eu

SITE_DIR="/Users/chumay/personal-site"
install -d -o chumay -g staff -m 700 "$SITE_DIR/logs"

for name in com.hoangphucle.site com.hoangphucle.tunnel; do
  install -o root -g wheel -m 644 "$SITE_DIR/launchd/$name.plist" "/Library/LaunchDaemons/$name.plist"
  launchctl bootout "system/$name" 2>/dev/null || true
  launchctl bootstrap system "/Library/LaunchDaemons/$name.plist"
done

pmset -a sleep 0 disksleep 0
echo "Xong. Trang web và tunnel sẽ tự chạy khi bật máy."
