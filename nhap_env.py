"""Ghi một mã bí mật vào .env trên Mac Mini. Mã không hiện ra màn hình, không nằm trong lịch sử lệnh hay danh sách tiến trình.

Chạy trên laptop, trong thư mục personal-site:
    python3 nhap_env.py                      (mặc định TRAVELPAYOUTS_TOKEN)
    python3 nhap_env.py TRAVELPAYOUTS_MARKER

Chữ dán vào không hiện ra. Với TRAVELPAYOUTS_TOKEN, mã được thử với Travelpayouts trước; bị từ chối thì không ghi.
Mã đi qua SSH bằng stdin, thay dòng cũ cùng tên (nếu có) trong .env, file giữ quyền 600, rồi trang tự khởi động lại.
Không bao giờ in giá trị, kể cả giá trị cũ.
"""
import getpass
import inspect
import json
import os
import re
import shlex
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MINI = "chumay@may-chu"
SSH = ["ssh", "-o", "ConnectTimeout=20", "-i", os.path.expanduser("~/.ssh/khoa_may_chu"), "-o", "IdentitiesOnly=yes", MINI]
SITE = "https://hoangphucle.com"
BROWSER = {"User-Agent": "Mozilla/5.0", "Accept": "text/html"}
# Python của uv không tự dùng kho chứng chỉ của macOS: chỉ thẳng tới file chứng chỉ gốc của máy.
SYSTEM_CERTS = "/etc/ssl/cert.pem"

KEY = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
# Chỉ nhận chữ không cần đặt trong ngoặc ở .env: mã, email, đường dẫn. Không dấu cách, không #, không ngoặc.
VALUE = re.compile(r"[A-Za-z0-9_.@:/+=,-]{1,256}")
FORMATS = {
    "TRAVELPAYOUTS_TOKEN": re.compile(r"[A-Za-z0-9_-]{8,128}"),
    "TRAVELPAYOUTS_MARKER": re.compile(r"[A-Za-z0-9_.-]{1,64}"),
    "PODCAST_EMAIL": re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}"),
    "SERPAPI_KEY": re.compile(r"[A-Za-z0-9]{32,128}"),
    # Cloudflare R2 (r2.py, sao_luu_r2.py, du_phong.py). Bắt dạng để lỡ dán nhầm ô thì biết ngay.
    "R2_ACCOUNT_ID": re.compile(r"[0-9a-f]{32}"),
    "R2_ACCESS_KEY_ID": re.compile(r"[0-9a-f]{32}"),
    "R2_SECRET_ACCESS_KEY": re.compile(r"[0-9a-f]{64}"),
    "R2_BUCKET": re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"),
    "R2_BUCKET_DU_PHONG": re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"),
    "R2_BACKUP_KEY": re.compile(r"[A-Za-z0-9+/]{43}="),
    "R2_THU_VIEN_TAI": re.compile(r"[01]"),
    # Nhận bài qua email (nhan_bai.py): khoá API của Resend và địa chỉ gửi trên tên miền đã xác minh ở Resend.
    "NHAN_BAI_RESEND_KEY": re.compile(r"re_[A-Za-z0-9_]{16,120}"),
    "NHAN_BAI_GUI_TU": re.compile(r"[A-Za-z0-9._%+-]+@hoangphucle\.com"),
    "NHAN_BAI_TRA_LOI": re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}"),
}
CHECK_PAGE = {"TRAVELPAYOUTS_TOKEN": "/ve-re", "TRAVELPAYOUTS_MARKER": "/ve-re"}


def updated_env(text, key, value):
    """Trả (nội dung .env mới, "thêm" hay "thay"). Giữ nguyên mọi dòng khác; các dòng cũ cùng tên gộp lại làm một."""
    same = re.compile(r"\s*(?:export\s+)?" + re.escape(key) + r"\s*=")
    out, found = [], False
    for line in text.splitlines():
        if same.match(line):
            if not found:
                out.append(f"{key}={value}")
                found = True
            continue
        out.append(line)
    if not found:
        out.append(f"{key}={value}")
    return "\n".join(out) + "\n", ("thay" if found else "thêm")


def problem(key, value):
    """Lý do không nhận giá trị, hay None nếu nhận được."""
    if not value:
        return "Chưa dán gì."
    if not VALUE.fullmatch(value):
        return "Có ký tự lạ (dấu cách, ngoặc, #...). Kiểm tra lại chỗ vừa chép."
    rule = FORMATS.get(key)
    if rule and not rule.fullmatch(value):
        return "Không đúng dạng của " + key + "."
    return None


# Đoạn chạy trên Mac Mini. Đọc {"key", "value"} từ stdin, ghi .env qua file tạm (quyền 600) rồi thay một lần.
REMOTE_MAIN = '''
import json, os, sys, tempfile
data = json.loads(sys.stdin.read())
path = os.path.expanduser("~/personal-site/.env")
try:
    with open(path, encoding="utf-8") as f:
        old = f.read()
except FileNotFoundError:
    old = ""
new, what = updated_env(old, data["key"], data["value"])
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".env.moi.")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(new)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
except BaseException:
    os.unlink(tmp)
    raise
print(what)
'''

# Khởi động lại: tắt tiến trình trang, launchd tự bật lại. Chờ tới khi trang trả lời.
REMOTE_RESTART = '''
old=$(pgrep -f "personal-site/.venv/bin/python serve.py" | head -1)
[ -n "$old" ] && kill "$old"
for i in $(seq 1 30); do
  sleep 1
  new=$(pgrep -f "personal-site/.venv/bin/python serve.py" | head -1)
  if [ -n "$new" ] && [ "$new" != "$old" ] && curl -sf -o /dev/null --max-time 5 http://127.0.0.1:8090/; then
    echo "ok"; exit 0
  fi
done
echo "cham"
'''


def remote_code():
    return "import re\n" + inspect.getsource(updated_env) + REMOTE_MAIN


def tls():
    return ssl.create_default_context(cafile=SYSTEM_CERTS if os.path.exists(SYSTEM_CERTS) else None)


def token_answer(token):
    """Thử token với Travelpayouts: "ok", "sai" (bị từ chối) hay "loi" (mạng hay lỗi khác)."""
    url = ("https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
           "?origin=HAN&destination=SGN&currency=usd&limit=1&one_way=true")
    request = urllib.request.Request(url, headers={"X-Access-Token": token, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15, context=tls()) as response:
            return "ok" if response.status == 200 else "loi"
    except urllib.error.HTTPError as error:
        return "sai" if error.code in (401, 403) else "loi"
    except Exception:
        return "loi"


def serpapi_answer(key):
    """Thử khoá với SerpApi (trang tài khoản, không tính vào số lượt): ("ok", còn lại, mỗi tháng), ("sai",) hay ("loi",).
    SerpApi chỉ nhận khoá trong địa chỉ, nên khoá đi thẳng tới serpapi.com qua HTTPS và không ghi ra đâu cả.
    Trang tài khoản còn có email và chính khoá: chỉ đọc hai con số, không in gì khác."""
    url = "https://serpapi.com/account.json?" + urllib.parse.urlencode({"api_key": key})
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "hoangphucle.com"})
    try:
        with urllib.request.urlopen(request, timeout=15, context=tls()) as response:
            data = json.loads(response.read(200_000))
    except urllib.error.HTTPError as error:
        return ("sai",) if error.code in (400, 401, 403) else ("loi",)
    except Exception:
        return ("loi",)
    if not isinstance(data, dict) or data.get("error"):
        return ("sai",)

    def number(name):
        value = data.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    left = number("total_searches_left")
    return ("ok", number("plan_searches_left") if left is None else left, number("searches_per_month"))


def page_text(path):
    request = urllib.request.Request(SITE + path, headers=BROWSER)
    try:
        with urllib.request.urlopen(request, timeout=20, context=tls()) as response:
            return response.status, response.read(400_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except Exception:
        return 0, ""


def main(argv):
    key = argv[1] if len(argv) > 1 else "TRAVELPAYOUTS_TOKEN"
    if not KEY.fullmatch(key):
        print("Tên không hợp lệ:", key)
        return 2
    value = "".join(getpass.getpass(f"Dán {key} rồi bấm Enter (chữ sẽ không hiện ra): ").split())
    reason = problem(key, value)
    if reason:
        print(reason, "Chưa ghi gì.")
        return 1

    if key == "TRAVELPAYOUTS_TOKEN":
        print("Đang thử token với Travelpayouts...")
        answer = token_answer(value)
        if answer == "sai":
            print("Travelpayouts từ chối token này. Chép lại đúng mục API token trong Profile. Chưa ghi gì.")
            return 1
        print("Travelpayouts nhận token." if answer == "ok" else "Chưa thử được (mạng hay Travelpayouts lỗi), vẫn ghi vào.")

    if key == "SERPAPI_KEY":
        print("Đang thử khoá với SerpApi...")
        answer = serpapi_answer(value)
        if answer[0] == "sai":
            print("SerpApi từ chối khoá này. Chép lại đúng ô Your Private API Key ở serpapi.com/manage-api-key. Chưa ghi gì.")
            return 1
        if answer[0] == "ok":
            left, per_month = answer[1], answer[2]
            print("SerpApi nhận khoá." + (f" Tháng này còn {left} lượt" if left is not None else "")
                  + (f" trên {per_month}." if per_month else "."))
        else:
            print("Chưa thử được (mạng hay SerpApi lỗi), vẫn ghi vào.")

    remote = "/usr/local/bin/python3 -c " + shlex.quote(remote_code())
    done = subprocess.run(SSH + [remote], input=json.dumps({"key": key, "value": value}),
                          capture_output=True, text=True, timeout=60)
    if done.returncode != 0 or done.stdout.strip() not in ("thêm", "thay"):
        print("Không ghi được vào Mac Mini (mã lỗi", done.returncode, "). Chưa đổi gì.")
        return 1
    print(("Đã thêm " if done.stdout.strip() == "thêm" else "Đã thay ") + key + " trong .env trên Mac Mini.")

    print("Đang khởi động lại trang...")
    restart = subprocess.run(SSH + [REMOTE_RESTART], capture_output=True, text=True, timeout=90)
    if restart.stdout.strip() != "ok":
        print("Trang khởi động lại chậm hơn thường lệ. Đợi một phút rồi mở", SITE)
        return 1
    print("Trang đã chạy lại.")

    path = CHECK_PAGE.get(key)
    if path:
        time.sleep(2)
        status, text = page_text(path)
        if status != 200:
            print("Mở", SITE + path, "chưa được (mã", status, ").")
            return 1
        if path == "/ve-re" and "Khi máy chủ bắt đầu gom" in text:
            print(SITE + path, "vẫn chưa bật săn vé. Kiểm tra lại token.")
            return 1
        if path == "/ve-re" and "chưa gom được" in text:
            print("Săn vé đã bật. Máy chủ đang gom giá, vài phút nữa", SITE + path, "sẽ có vé.")
            return 0
        print("Đã kiểm", SITE + path, ": chạy được.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
