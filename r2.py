"""Nói chuyện với Cloudflare R2 (kho chứa file của Cloudflare) qua cổng S3, chỉ dùng thư viện có sẵn của Python.

Cấu hình trong .env (thiếu dòng nào thì mọi tính năng R2 tự tắt, trang vẫn chạy như cũ):
    R2_ACCOUNT_ID         mã tài khoản Cloudflare (32 ký tự, xem ở trang R2 trên dashboard)
    R2_ACCESS_KEY_ID      mã khoá của API token R2
    R2_SECRET_ACCESS_KEY  khoá bí mật của API token R2 (chỉ hiện một lần lúc tạo token)
    R2_BUCKET             tên bucket, ví dụ hoangphucle-sao-luu

Ký từng yêu cầu theo chuẩn AWS Signature V4 (R2 dùng vùng "auto"). Không cần cài boto3.
Không bao giờ ghi khoá ra nhật ký hay thông báo lỗi.
"""
import hashlib
import hmac
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from spotify import tls_context

REGION = "auto"
SERVICE = "s3"
TIMEOUT = 120
NEEDED = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
EMPTY_HASH = hashlib.sha256(b"").hexdigest()


class R2Error(Exception):
    """Lý do bằng tiếng Việt. Không chứa khoá."""


def missing(environ=None):
    """Tên các dòng cấu hình còn thiếu."""
    environ = os.environ if environ is None else environ
    return [name for name in NEEDED if not environ.get(name, "").strip()]


def quote(text):
    return urllib.parse.quote(text, safe="-_.~")


def quote_key(key):
    return "/".join(quote(part) for part in key.split("/"))


def _sign(key, text):
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


class Client:
    def __init__(self, account_id, access_key, secret_key, bucket, endpoint=None):
        # endpoint chỉ để kiểm thử với một máy chủ S3 giả trong máy, ví dụ http://127.0.0.1:5555.
        self.scheme, self.host = endpoint.split("://", 1) if endpoint else ("https", f"{account_id}.r2.cloudflarestorage.com")
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = bucket

    @classmethod
    def from_env(cls, environ=None):
        """Client từ .env, hay None nếu thiếu cấu hình."""
        environ = os.environ if environ is None else environ
        if missing(environ):
            return None
        return cls(*(environ[name].strip() for name in NEEDED))

    def __repr__(self):  # Không để khoá lọt vào nhật ký khi ai đó in đối tượng ra.
        return f"<R2 bucket={self.bucket}>"

    # --- Ký ---

    def _signing_key(self, day):
        key = _sign(("AWS4" + self.secret_key).encode("utf-8"), day)
        for part in (REGION, SERVICE, "aws4_request"):
            key = _sign(key, part)
        return key

    def _path(self, key=""):
        return f"/{quote(self.bucket)}" + (f"/{quote_key(key)}" if key else "")

    def signed_headers(self, method, key="", query=None, payload_hash=EMPTY_HASH, headers=None, now=None):
        now = now or datetime.now(timezone.utc)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        all_headers = {"host": self.host, "x-amz-content-sha256": payload_hash, "x-amz-date": stamp}
        all_headers.update({name.lower(): str(value).strip() for name, value in (headers or {}).items()})
        names = sorted(all_headers)
        canonical_query = "&".join(f"{quote(k)}={quote(v)}" for k, v in sorted((query or {}).items()))
        canonical = "\n".join([
            method, self._path(key), canonical_query,
            "".join(f"{name}:{all_headers[name]}\n" for name in names), ";".join(names), payload_hash,
        ])
        scope = f"{day}/{REGION}/{SERVICE}/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        signature = hmac.new(self._signing_key(day), to_sign.encode(), hashlib.sha256).hexdigest()
        all_headers["authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{scope}, SignedHeaders={';'.join(names)}, Signature={signature}"
        )
        del all_headers["host"]
        return all_headers, canonical_query

    def presigned_url(self, key, expires=300, query=None, now=None):
        """Đường dẫn tải tạm thời (mặc định 5 phút) cho một file trong bucket, không cần công khai bucket."""
        now = now or datetime.now(timezone.utc)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        scope = f"{day}/{REGION}/{SERVICE}/aws4_request"
        params = dict(query or {})
        params.update({
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{self.access_key}/{scope}",
            "X-Amz-Date": stamp, "X-Amz-Expires": str(int(expires)), "X-Amz-SignedHeaders": "host",
        })
        canonical_query = "&".join(f"{quote(k)}={quote(v)}" for k, v in sorted(params.items()))
        canonical = "\n".join(["GET", self._path(key), canonical_query, f"host:{self.host}\n", "host", "UNSIGNED-PAYLOAD"])
        to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        signature = hmac.new(self._signing_key(day), to_sign.encode(), hashlib.sha256).hexdigest()
        return f"{self.scheme}://{self.host}{self._path(key)}?{canonical_query}&X-Amz-Signature={signature}"

    # --- Gọi ---

    def _call(self, method, key="", query=None, body=b"", headers=None):
        payload_hash = hashlib.sha256(body).hexdigest()
        signed, canonical_query = self.signed_headers(method, key, query, payload_hash, headers)
        url = f"{self.scheme}://{self.host}{self._path(key)}" + (f"?{canonical_query}" if canonical_query else "")
        request = urllib.request.Request(url, data=body if method == "PUT" else None, method=method, headers=signed)
        try:
            context = tls_context() if self.scheme == "https" else None
            with urllib.request.urlopen(request, timeout=TIMEOUT, context=context) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            code = _error_code(error)
            if error.code == 404 and method in ("GET", "HEAD"):
                return 404, b""
            hint = {401: "khoá sai", 403: "khoá sai hoặc token không có quyền với bucket này"}.get(error.code, "")
            raise R2Error(f"R2 trả lỗi {error.code} {code}{(' (' + hint + ')') if hint else ''}.".replace("  ", " ")) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise R2Error(f"Không nối được tới R2: {type(reason).__name__}.") from None

    def put(self, key, body, content_type="application/octet-stream"):
        self._call("PUT", key, body=body, headers={"content-type": content_type})

    def get(self, key):
        """Nội dung file, hay None nếu không có."""
        status, data = self._call("GET", key)
        return None if status == 404 else data

    def delete(self, key):
        self._call("DELETE", key)

    def list(self, prefix="", limit=1000):
        """Danh sách (tên, cỡ byte, ngày sửa) của các file bắt đầu bằng prefix."""
        found, token = [], None
        while len(found) < limit:
            query = {"list-type": "2", "prefix": prefix, "max-keys": str(min(1000, limit - len(found)))}
            if token:
                query["continuation-token"] = token
            _, data = self._call("GET", query=query)
            root = ET.fromstring(data)
            space = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
            for item in root.iter(space + "Contents"):
                found.append((item.findtext(space + "Key"), int(item.findtext(space + "Size") or 0),
                              item.findtext(space + "LastModified") or ""))
            token = root.findtext(space + "NextContinuationToken")
            if root.findtext(space + "IsTruncated") != "true" or not token:
                break
        return found


def _error_code(error):
    try:
        text = error.read(2000).decode("utf-8", "replace")
        return ET.fromstring(text).findtext("Code") or ""
    except Exception:
        return ""
