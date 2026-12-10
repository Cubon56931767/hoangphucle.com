"""Danh mục đầu tư mô phỏng: bạn ghi lệnh mua bán thử, trang tính lãi lỗ theo giá thị trường.

Không có tiền thật. Cách tính theo thói quen ở Việt Nam:
- Giá cổ phiếu tính bằng nghìn đồng, như bảng giá. Tiền tính bằng đồng.
- Phí giao dịch FEE_RATE mỗi lần mua hoặc bán, thuế SELL_TAX khi bán (thuế thu nhập cá nhân 0,1%).
- Giá vốn là giá bình quân, đã gồm phí mua. Bán thì lãi lỗ = tiền bán (trừ phí, thuế) - giá vốn của phần bán.
"""
from dataclasses import dataclass

FEE_RATE = 0.0015
SELL_TAX = 0.001
THOUSAND = 1000


class TradeError(Exception):
    """Lý do bằng tiếng Việt, hiện thẳng cho bạn trong /admin."""


@dataclass
class Holding:
    code: str
    qty: int = 0
    cost: float = 0.0  # Tổng giá vốn còn lại, đồng.

    @property
    def avg(self):
        """Giá vốn bình quân, nghìn đồng một cổ phiếu."""
        return self.cost / self.qty / THOUSAND if self.qty else 0.0


def replay(trades, capital):
    """Chạy lại các lệnh theo thứ tự. Lệnh sai (bán quá số đang có, không đủ tiền) thì báo TradeError."""
    cash = float(capital)
    realized = 0.0
    fees = 0.0
    holdings = {}
    for trade in trades:
        code, qty, price = trade["code"], int(trade["qty"]), float(trade["price"])
        gross = qty * price * THOUSAND
        holding = holdings.setdefault(code, Holding(code))
        if trade["side"] == "buy":
            fee = gross * FEE_RATE
            if gross + fee > cash + 0.5:
                need = f"{gross + fee:,.0f}".replace(",", ".")
                raise TradeError(f"Không đủ tiền mua {qty} {code} ngày {trade['traded_on']}: cần {need} đồng.")
            cash -= gross + fee
            holding.qty += qty
            holding.cost += gross + fee
        else:
            if qty > holding.qty:
                raise TradeError(f"Bán {qty} {code} ngày {trade['traded_on']} nhưng lúc đó chỉ có {holding.qty}.")
            fee = gross * (FEE_RATE + SELL_TAX)
            part = holding.cost * qty / holding.qty
            holding.cost -= part
            holding.qty -= qty
            cash += gross - fee
            realized += gross - fee - part
        fees += fee
    return {
        "cash": cash,
        "realized": realized,
        "fees": fees,
        "holdings": [holding for holding in holdings.values() if holding.qty],
    }


def summary(trades, capital, quotes):
    """Kết quả để hiện trên trang. quotes: {mã: dòng giá từ bảng giá}, giá nghìn đồng."""
    state = replay(trades, capital)
    rows = []
    market_value = 0.0
    unpriced = False
    for holding in sorted(state["holdings"], key=lambda item: item.code):
        quote = quotes.get(holding.code)
        price = quote["price"] if quote else None
        value = holding.qty * price * THOUSAND if price else None
        if value is None:
            unpriced = True
            # Chưa có giá thì tạm tính bằng giá vốn, để tổng tài sản không bị hụt.
            market_value += holding.cost
        else:
            market_value += value
        rows.append({
            "code": holding.code,
            "qty": holding.qty,
            "avg": holding.avg,
            "price": price,
            "value": value,
            "pnl": value - holding.cost if value is not None else None,
            "pnl_pct": (value - holding.cost) / holding.cost * 100 if value is not None and holding.cost else None,
            "state": quote["state"] if quote else "ref",
        })
    total = state["cash"] + market_value
    for row in rows:
        row["weight"] = (row["value"] if row["value"] is not None else 0) / total * 100 if total else 0
    return {
        "rows": rows,
        "cash": state["cash"],
        "realized": state["realized"],
        "fees": state["fees"],
        "total": total,
        "capital": float(capital),
        "return_pct": (total - capital) / capital * 100 if capital else 0,
        "unpriced": unpriced,
    }
