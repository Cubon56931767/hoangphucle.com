#!/bin/bash
# Nhập khoá API cho Bảng tin thế giới. Chạy trên MacBook: bash nhap-khoa.sh
# Khoá gõ vào không hiện ra, không vào lịch sử lệnh, đi qua SSH (stdin) rồi ghi vào .env trên Mac mini (quyền 600).
# Để trống khoá nào thì bỏ qua khoá đó.
set -euo pipefail
MINI="chumay@may-chu"
KEY="$HOME/.ssh/khoa_may_chu"
# Khoá miễn phí còn thiếu (rà soát 17/12/2026), mỗi khoá mở thêm dữ liệu cho bảng tin; đăng ký ở:
#   EIA_API_KEY            https://www.eia.gov/opendata/register.php   (tồn kho dầu, kho khí, giá xăng dầu Mỹ, ô Tồn kho dầu)
#   USDA_FAS_PSD_API_KEY   https://apps.fas.usda.gov/opendataweb/home  (dự trữ lương thực, điểm 5 yếu tố và lịch sử quốc gia)
#   OPENAQ_API_KEY         https://explore.openaq.org/register          (chất lượng không khí)
#   WAQI_API_KEY           https://aqicn.org/data-platform/token/       (chất lượng không khí, nguồn bổ sung)
#   DTM_API_KEY            https://dtm.iom.int/data-and-analysis/dtm-api (di dời dân của IOM)
#   ENTSO_E_TOKEN          https://transparency.entsoe.eu/              (giá điện châu Âu; đăng ký rồi xin token qua email)
#   CDSE_CLIENT_ID, CDSE_CLIENT_SECRET  https://dataspace.copernicus.eu (tạo OAuth client; thẻ "Hoạt động công nghiệp" NO2)
DONG=""
for TEN in ANTHROPIC_API_KEY FRED_API_KEY FINNHUB_API_KEY NASA_FIRMS_API_KEY EIA_API_KEY USDA_FAS_PSD_API_KEY OPENAQ_API_KEY \
           WAQI_API_KEY DTM_API_KEY ENTSO_E_TOKEN CDSE_CLIENT_ID CDSE_CLIENT_SECRET; do
  while true; do
    read -r -s -p "$TEN (dán bằng Cmd+V rồi Enter; Enter trống để bỏ qua): " GIA; echo
    GIA="$(printf '%s' "$GIA" | tr -d '[:space:]')"
    [[ -z "$GIA" || "$GIA" =~ ^[A-Za-z0-9_-]+$ ]] && break
    echo "  Khoá có ký tự lạ (có thể do bấm phím mũi tên). Dán lại nhé."
  done
  [ -n "$GIA" ] && DONG+="$TEN=$GIA"$'\n'
done
[ -z "$DONG" ] && { echo "Không có khoá nào, không làm gì."; exit 0; }
# Lệnh chạy trên Mac mini (không có khoá trong đó); khoá đi qua stdin.
REMOTE=$(cat <<'REMOTE'
set -euo pipefail
export PATH="$HOME/.local/bin:$HOME/bin:$HOME/the-gioi/node/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export DOCKER_HOST="unix://$HOME/.colima/the-gioi/docker.sock"
cd "$HOME/the-gioi/worldmonitor"
cp .env ".env.truoc-khoa-$(date +%Y%m%d-%H%M%S)"; chmod 600 .env.truoc-khoa-*
KHOA="$(cat)"
KHOA="$KHOA" python3 - <<'PY'
import os
moi = dict(l.split("=", 1) for l in os.environ["KHOA"].splitlines() if "=" in l)
# Khoá Claude dùng cho cả nhà cung cấp kiểu OpenAI (Sonnet) và bước nạp Phân tích AI trên máy (Opus).
if "ANTHROPIC_API_KEY" in moi:
    k = moi["ANTHROPIC_API_KEY"]
    moi.update({"LLM_API_URL": "https://api.anthropic.com/v1/chat/completions", "LLM_API_KEY": k,
                "LLM_MODEL": "claude-sonnet-5-5", "OLLAMA_API_URL": "https://api.anthropic.com",
                "OLLAMA_API_KEY": k, "OLLAMA_MODEL": "claude-opus-5-5"})
dong = [l for l in open(".env").read().splitlines() if l.split("=", 1)[0] not in moi]
dong += [f"{k}={v}" for k, v in moi.items()]
fd = os.open(".env.moi", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, ("\n".join(dong) + "\n").encode()); os.close(fd)
os.replace(".env.moi", ".env")
print("Đã ghi:", ", ".join(moi))
PY
docker compose up -d >/dev/null 2>&1 && echo "Đã khởi động lại container."
launchctl kickstart "gui/$(id -u)/com.hoangphucle.the-gioi-seed" 2>/dev/null \
  && echo "Đang nạp dữ liệu lại (log: ~/the-gioi/seed.log, vài phút)." \
  || echo "Chưa gọi được nạp dữ liệu; nó sẽ tự chạy trong vòng 1 giờ."
REMOTE
)
printf '%s' "$DONG" | ssh -i "$KEY" "$MINI" "$REMOTE"
