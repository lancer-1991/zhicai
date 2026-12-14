"""Report actual receipts by category, payer and receiving account."""

from collections import defaultdict
import breakdown as bd
import ownmoves as om
from engine import earned, month
from spending import distribution

GROUPS = ("收入分类", "付款方", "入账账户")
CATEGORIES = [
    "工资",
    "奖金",
    "兼职收入",
    "经营收入",
    "租金",
    "投资收益",
    "利息",
    "转账收入",
    "红包",
    "其他收入",
]


def category(t, linked):
    if t.get("analysis_tag"):
        return t["analysis_tag"]
    if t.get("id") in linked:
        return linked[t["id"]]
    name = t["cat"].strip()
    if name in ("转账", "网转", "转存", "他行汇入", "跨行转入", "转入", "汇入", "转帐"):
        return "转账收入"
    if name in ("结息", "利息", "活期结息"):
        return "利息"
    if "红包" in name:
        return "红包"
    if name in ("代发工资", "工资代发", "薪资"):
        return "工资"
    return name if name not in ("", "其他", "收入") else "其他收入"


def report(book, period, mode=0):
    names = {a["id"]: a["name"] for a in book["accounts"]}
    from recurring import link_ids

    linked = {
        txid: r["cat"]
        for r in book.get("fixed_income", [])
        for p in r.get("paid", {}).values()
        for txid in link_ids(p)
    }
    groups = defaultdict(list)
    previous = str(int(period) - 1).zfill(4) if len(period) == 4 else month(period, -1)
    prior = total = fixed = 0
    pending = []
    for t in book["tx"]:
        m = t["date"][: len(period)]
        if m not in (period, previous) or not earned(book, t):
            continue
        if m == previous:
            prior += t["value"]
            continue
        if t.get("id") in linked:
            fixed += t["value"]
        if om.pending(book, t):
            pending.append(t)
        label = category(t, linked) if mode == 0 else bd.party(t, names) if mode == 1 else names[t["src"]]
        groups[label].append(t)
        total += t["value"]
    data = distribution(groups, prior, total, [])
    data.update(income=True, fixed=fixed, pending=pending)
    return data
