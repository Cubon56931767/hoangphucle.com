#!/usr/bin/env python3
"""Dịch ô "Tóm tắt thế giới" (AI Insights) của Bảng tin thế giới sang tiếng Việt.

seed-insights.mjs ghi một bản duy nhất, tiếng Anh, vào khoá Redis news:insights:v1 (bọc trong {"_seed":..., "data":...}).
Script này chạy sau run-seeders (LaunchAgent com.hoangphucle.the-gioi-seed): đọc khoá đó qua Redis REST
(http://localhost:8079), dịch worldBrief và từng briefStoryLines[].text bằng API Anthropic /v1/messages
(claude-sonnet-5-5, không temperature, tắt suy nghĩ), ghi bản sao có chữ Việt vào khoá riêng news:insights:v1:vi
(sống 6 giờ). Khách xem tiếng Việt đọc khoá này qua bootstrap key insightsVi (va_llm.py và tuy_bien.py lo phần đó);
khoá gốc không bao giờ bị đụng. Mọi lỗi (mạng, bản dịch sai số liệu hay mất dấu trích [n]) chỉ in một dòng
và thoát mã 0: khách khi đó thấy bản tiếng Anh như cũ.

Kiểm bản dịch trước khi ghi: cùng số dòng, cùng các dấu trích [n], cùng dãy chữ số (4.2 thành 4,2 vẫn khớp), không dấu gạch dài.

Cách dùng: dich_insights.py [đường dẫn .env, mặc định ~/the-gioi/worldmonitor/.env]
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import json
import os
import re
import sys
import time
import urllib.request

KHOA_GOC = "news:insights:v1"
KHOA_VI = "news:insights:v1:vi"
SONG = 6 * 3600
MODEL = "claude-sonnet-5-5"
REDIS = "http://localhost:8079"
GACH_DAI = chr(0x2014)

LOI_NHAC = (
    "Bạn là biên tập viên tin quốc tế của một tờ báo tài chính Việt Nam (kiểu CafeF, VnEconomy, Tuổi Trẻ Kinh tế). "
    "Dịch các câu tiếng Anh dưới đây sang tiếng Việt tự nhiên, câu ngắn rõ, không dịch từng chữ, không giọng máy. "
    "Giữ chính xác mọi con số, đơn vị, ngày tháng và tên riêng (người, tổ chức, địa danh dùng tên tiếng Việt quen thuộc "
    "như Liên minh châu Âu, Dải Gaza, Hàn Quốc; tên lạ giữ nguyên). Giữ nguyên mọi dấu trích dẫn dạng [1], [2][4] đúng vị trí. "
    "Số thập phân dùng dấu phẩy (4,2%). Không bao giờ dùng dấu gạch dài; dùng dấu phẩy hoặc dấu chấm thay. "
    "Không thêm ý, không bớt ý, không ghi chú. Trả về DUY NHẤT một đối tượng JSON dạng "
    '{"worldBrief": "...", "lines": ["...", "..."]} với đúng số phần tử của "lines" như đầu vào.'
)


def doc_env(duong_dan):
    """Đọc file .env kiểu KEY=VALUE (bỏ ngoặc kép bao ngoài); không in gì."""
    out = {}
    try:
        with open(duong_dan, encoding="utf-8") as f:
            for dong in f:
                dong = dong.strip()
                if not dong or dong.startswith("#") or "=" not in dong:
                    continue
                k, v = dong.split("=", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                out[k.strip()] = v
    except OSError:
        pass
    return out


def chu_so(s):
    return sorted(re.findall(r"\d", s))


def dau_trich(s):
    return sorted(re.findall(r"\[\d+\]", s))


def kiem_ban_dich(goc_brief, goc_dong, ra):
    """Trả về (brief, dòng) đã làm sạch nếu bản dịch đạt, ngược lại ném ValueError với lý do."""
    if not isinstance(ra, dict) or not isinstance(ra.get("worldBrief"), str) or not isinstance(ra.get("lines"), list):
        raise ValueError("sai dạng JSON")
    if len(ra["lines"]) != len(goc_dong) or not all(isinstance(x, str) and x.strip() for x in ra["lines"]):
        raise ValueError("sai số dòng")
    brief = ra["worldBrief"].replace(GACH_DAI, ", ").strip()
    dong = [x.replace(GACH_DAI, ", ").strip() for x in ra["lines"]]
    for g, m in [(goc_brief, brief)] + list(zip(goc_dong, dong)):
        if not m:
            raise ValueError("bản dịch rỗng")
        if dau_trich(g) != dau_trich(m):
            raise ValueError("mất hoặc đổi dấu trích [n]")
        if chu_so(g) != chu_so(m):
            raise ValueError("chữ số không khớp bản gốc")
    return brief, dong


def lay_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("không thấy JSON trong trả lời")
    return json.loads(m.group(0))


def lap_ban_vi(goc, brief, dong):
    """goc là toàn bộ giá trị Redis (có _seed và data); trả về bản sao có chữ Việt."""
    ban = json.loads(json.dumps(goc))
    data = ban["data"]
    data["worldBrief"] = brief
    for muc, text in zip(data.get("briefStoryLines") or [], dong):
        muc["text"] = text
    data["language"] = "vi"
    return ban


def goi_redis(lenh, token, hop_le=True):
    req = urllib.request.Request(
        REDIS + "/", data=json.dumps(lenh).encode(), method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())["result"]


def dich(khoa_api, brief, dong, model=MODEL):
    body = {
        "model": model, "max_tokens": 4000, "thinking": {"type": "between_tools"},
        "system": LOI_NHAC,
        "messages": [{"role": "user", "content": json.dumps({"worldBrief": brief, "lines": dong}, ensure_ascii=False)}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(), method="POST",
        headers={"x-api-key": khoa_api, "anthropic-version": "2023-06-01", "content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        res = json.loads(r.read().decode())
    if res.get("stop_reason") == "max_tokens":
        raise ValueError("bản dịch bị cắt do hết max_tokens")
    return lay_json("".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text"))


def chay(env):
    token, khoa_api = env.get("REDIS_TOKEN"), env.get("ANTHROPIC_API_KEY")
    if not token or not khoa_api:
        print("dich_insights: thiếu REDIS_TOKEN hoặc ANTHROPIC_API_KEY trong .env, bỏ qua")
        return 0
    raw = goi_redis(["GET", KHOA_GOC], token)
    if not raw:
        print("dich_insights: chưa có news:insights:v1, bỏ qua")
        return 0
    goc = json.loads(raw)
    data = goc.get("data") if isinstance(goc, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("worldBrief"), str) or not data["worldBrief"].strip():
        print("dich_insights: bản gốc không có worldBrief, bỏ qua")
        return 0
    cu = goi_redis(["GET", KHOA_VI], token)
    if cu:
        try:
            if json.loads(cu)["data"]["generatedAt"] == data.get("generatedAt"):
                print("dich_insights: bản tiếng Việt đã khớp bản gốc, không dịch lại")
                return 0
        except (ValueError, KeyError, TypeError):
            pass
    dong_goc = [str(m.get("text", "")) for m in (data.get("briefStoryLines") or [])]
    ly_do = ""
    for lan in (1, 2):
        try:
            brief, dong = kiem_ban_dich(data["worldBrief"], dong_goc, dich(khoa_api, data["worldBrief"], dong_goc, env.get("DICH_MODEL") or MODEL))
            ban = lap_ban_vi(goc, brief, dong)
            goi_redis(["SET", KHOA_VI, json.dumps(ban, ensure_ascii=False), "EX", SONG], token)
            print(f"dich_insights: đã ghi {KHOA_VI} ({len(dong)} dòng, generatedAt {data.get('generatedAt')})")
            return 0
        except Exception as e:  # mạng, API, hay bản dịch không đạt: thử lại một lần rồi bỏ
            ly_do = f"{type(e).__name__}: {e}"
            time.sleep(2)
    print(f"dich_insights: không dịch được ({ly_do}), giữ bản tiếng Anh")
    return 0


def main(argv):
    env = doc_env(argv[1] if len(argv) > 1 else os.path.expanduser("~/the-gioi/worldmonitor/.env"))
    try:
        return chay(env)
    except Exception as e:
        print(f"dich_insights: lỗi {type(e).__name__}: {e}, giữ bản tiếng Anh")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
