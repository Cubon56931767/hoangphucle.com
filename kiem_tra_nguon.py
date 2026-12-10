"""Thử từng nguồn số liệu của trang Thị trường, in ra nguồn nào chạy, nguồn nào hỏng.

Chạy trên Mac Mini (hoặc MacBook), trong thư mục trang web:
    .venv/bin/python kiem_tra_nguon.py

Script chỉ đọc số liệu từ các nguồn, không ghi gì vào trang hay cơ sở dữ liệu.
"""
import json
import sys
import time
import urllib.parse

import co_phieu
import prices


def check(name, fetch, show, keep=None):
    """Thử một nguồn. keep: danh sách để giữ số lấy được, dùng lại mà không phải hỏi nguồn lần nữa."""
    started = time.monotonic()
    try:
        data = fetch()
    except Exception as error:  # Muốn thấy mọi lỗi, kể cả lỗi mạng.
        print(f"[HỎNG] {name}: {type(error).__name__}: {error}")
        return False
    seconds = time.monotonic() - started
    if keep is not None:
        keep.append(data)
    if data is None:
        print(f"[HỎNG] {name}: nguồn trả lời, nhưng định dạng khác với code đang đọc ({seconds:.1f} giây).")
        return False
    print(f"[ỔN]   {name} ({seconds:.1f} giây): {show(data)}")
    return True


def caps(codes):
    """Vốn hoá rổ VN30, đúng chỉ số và cách đọc của co_phieu._fetch_caps, nhưng hỏi một lần qua prices.http_get."""
    query = urllib.parse.urlencode({"filter": "itemCode:51003", "where": "code:" + ",".join(codes),
                                    "order": "reportDate", "fields": "code,value"}, safe=":~,/")
    return co_phieu.parse_caps(json.loads(prices.http_get(f"{co_phieu.FINFO}/ratios/latest?{query}"))) or None


def main():
    board = prices.Board(enabled=True)
    codes = board.codes()
    stocks = []
    results = [
        check("Chỉ số VN30 (VNDirect)", board._fetch_index,
              lambda data: f"{data['value']} ({data['change']}), phiên {data['date']}"),
        *[check(f"Chỉ số {name} (VNDirect)", lambda symbol=symbol: board._fetch_symbol(symbol),
                lambda data: f"{data['value']} ({data['change']}), phiên {data['date']}")
          for symbol, name in prices.INDICES if symbol != "VN30"],
        check("Vốn hoá cho bản đồ nhiệt (VNDirect)", lambda: caps(codes),
              lambda found: f"có {len(found)}/{len(codes)} mã VN30, ví dụ "
                            + ", ".join(f"{code} {co_phieu.billions(value)} tỷ" for code, value in list(found.items())[:3])),
        check(f"Giá {len(codes)} mã VN30 (VPS)", board._fetch_stocks,
              lambda rows: f"có {len(rows)}/{len(codes)} mã, ví dụ "
                           + ", ".join(f"{row['code']} {prices.money(row['price'], 2)}" for row in rows[:3]),
              keep=stocks),
        check("Giá vàng (PNJ)", board._fetch_gold,
              lambda data: f"{data['rows'][0]['name']}: mua {prices.money(data['rows'][0]['buy'])}, "
                           f"bán {prices.money(data['rows'][0]['sell'])}"),
        check("Tỷ giá Vietcombank", board._fetch_fx,
              lambda data: f"{len(data['rates'])} ngoại tệ, USD bán "
                           + next((prices.money(r["sell"], 2) for r in data["rates"] if r["code"] == "USD"), "không có")),
        check("Tiền điện tử (CoinGecko)", board._fetch_crypto,
              lambda rows: ", ".join(f"{row['symbol']} {prices.money(row['usd'], 2)} USD" for row in rows[:3])),
    ]
    # Dùng lại bảng giá vừa lấy. Hỏi VPS lần nữa thì lúc nguồn hỏng, lỗi mạng làm script dừng trước khi in tổng kết.
    rows = stocks[0] if stocks and stocks[0] else []
    missing = [code for code in codes if code not in {row["code"] for row in rows}]
    if rows and missing:
        print(f"Mã không có giá: {', '.join(missing)}. Kiểm tra lại danh sách VN30 trong /admin, mục Hồ sơ.")
    print()
    print(f"{sum(results)}/{len(results)} nguồn chạy được.")
    if not all(results):
        print("Nguồn hỏng thì trang chỉ ẩn phần đó. Gửi đoạn chữ ở trên cho Claude để sửa phần đọc dữ liệu.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
