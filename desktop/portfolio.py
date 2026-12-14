"""Local holdings snapshot, independent of cash flows and bank balances."""

from decimal import Decimal, ROUND_HALF_UP
from datetime import date
import re
from engine import TODAY, adjustment_target
from spending import purpose

KINDS = ["基金", "股票", "ETF", "银行理财", "债券", "其他"]


def quantity(text):
    raw = text.strip()
    if not raw:
        return ""
    if not re.fullmatch(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,8})?", raw):
        raise ValueError("份额和净值请填非负数字，最多八位小数。")
    return raw.replace(",", "")


def valuation(units, price):
    if units and price:
        value = (Decimal(units) * Decimal(price) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        if value > 99999999999900:
            raise ValueError("市值过大，请检查份额和净值。")
        return int(value)
    return None


def parse(data):
    item = {k: v.strip() for k, v in data.items()}
    if not item["name"] or not item["platform"]:
        raise ValueError("请填写产品名称和持有平台。")
    if item["asof"] > TODAY():
        raise ValueError("估值日期不能晚于今天。")
    for k in ("units", "price"):
        item[k] = quantity(item[k])
    if item["price"] and not item["units"]:
        raise ValueError("按净值计算市值时请填写持有份额。")
    for k in ("cost", "market"):
        item[k] = adjustment_target(item[k]) if item[k] else None
        if item[k] is not None and item[k] < 0:
            raise ValueError("持仓成本和市值不能为负。")
    calculated = valuation(item["units"], item["price"])
    if calculated is not None:
        item["market"] = calculated
    return item


def profit(item):
    if item["market"] is None or item["cost"] is None:
        return None
    return item["market"] - item["cost"]


def validate(book):
    items = book.get("holdings", [])
    if not isinstance(items, list):
        raise ValueError("持仓格式错误。")
    used = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or any(
                not isinstance(item.get(k), str)
                for k in ("id", "name", "platform", "account", "code", "units", "price", "asof", "type", "note")
            )
            or item["id"] in used
            or item["type"] not in KINDS
            or not item["name"]
            or not item["platform"]
            or date.fromisoformat(item["asof"]).isoformat() != item["asof"]
        ):
            raise ValueError("持仓资料无效。")
        used.add(item["id"])
        for k in ("cost", "market"):
            v = item[k]
            if v is not None and (type(v) != int or not 0 <= v <= 99999999999900):
                raise ValueError("持仓金额无效。")
        price = quantity(item["price"])
        units = quantity(item["units"])
        if price and (not units or valuation(units, price) != item["market"]):
            raise ValueError("持仓估值无效。")


def activity(book):
    kinds = {a["id"]: a["kind"] for a in book["accounts"]}

    def related(t):
        if t.get("origin") == "adjustment" or t.get("wallet_internal"):
            return False
        return (
            kinds[t["src"]] == "投资"
            or purpose(t, kinds) == "投资理财"
            or any(
                s in t["cat"] + " " + t["note"]
                for s in ("基金", "银证", "申购", "赎回", "证券", "理财产品", "定投")
            )
        )

    return sorted(
        (t for t in book["tx"] if related(t)), key=lambda t: (t["date"], t.get("clock", "")), reverse=True
    )
