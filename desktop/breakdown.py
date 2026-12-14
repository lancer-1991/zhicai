"""Attribution and user-defined purposes. Never infer a name from amount or time."""

from collections import defaultdict
import re

UNKNOWN = "待确认"
GENERIC = {
    "",
    "/",
    "-",
    "--",
    "无",
    "未知",
    "其他",
    "待确认",
    "转账",
    "微信转账",
    "支付宝转账",
    "对方",
    "商户消费",
    "收款方",
    "线上",
    "网上银行",
    "手机银行",
    "电子银行",
    "快捷支付",
    "银联",
    "微信支付",
    "支付宝",
    "微信",
    "跨行汇款",
    "银证转账",
    "第三方存管",
    "无卡支付",
    "财付通",
    "自助终端",
    "转支",
    "消费",
    "网转",
    "转账红包",
    "微信红包",
    "群红包",
    "银行转账",
    "个人",
    "个人账户",
}


def clean_party(v):
    name = re.sub(r"\s+", " ", re.sub(r"\d{7,}", "••••", v or "")).strip(" ·-")
    if name in GENERIC or not re.search(r"[a-zA-Z\u3400-\u9fff]", name):
        return ""
    return name[:90]


def source_info(row, linked, accounts):
    if row.get("repay") and row.get("kind") == "支出" and row["repay"] in accounts:
        return dict(recipient_source=accounts[row["repay"]]["account"])
    if linked:
        parts = [[clean_party(p.get("peer")), p["value"]] for p in linked]
        if len(parts) > 1 and sum(v for _, v in parts) == row["value"]:
            return dict(recipient_parts=parts)
        if len(parts) == 1 and parts[0][0]:
            return dict(recipient_source=parts[0][0])
    party = clean_party(row.get("bank_party"))
    return dict(recipient_source=party) if party else {}


def taggable(t):
    return (
        t["kind"] in ("支出", "转账", "收入")
        and t.get("origin") != "adjustment"
        and not t.get("wallet_internal")
    )


def party(t, names):
    if t["kind"] == "转账":
        return "转入 · " + names.get(t["dst"], "本人账户")
    if t.get("recipient"):
        return t["recipient"]
    if t.get("recipient_parts"):
        return "合单 · 多个订单"
    value = t.get("recipient_source") or t.get("payment", {}).get("peer", "")
    return clean_party(value) or UNKNOWN


def pieces(t, names):
    parts = t.get("recipient_parts")
    if not t.get("recipient") and t["kind"] != "转账" and parts and sum(p[1] for p in parts) == t["value"]:
        for label, amount in parts:
            yield clean_party(label) or UNKNOWN, amount
    else:
        yield party(t, names), t["value"]


def summarize(rows, names, by_account=False, moves=None):
    data = defaultdict(dict)
    for t in rows:
        entries = [(names[t["src"]], t["value"])] if by_account else pieces(t, names)
        if not by_account and moves and t["id"] in moves and t.get("self_override") != "外部":
            entries = [(moves[t["id"]]["peer"], t["value"])]
        for label, amount in entries:
            record = data[label].setdefault(t["id"], [t, 0])
            record[1] += amount
    summary = sorted(
        [(key, sum(v for _, v in group.values()), list(group.values())) for key, group in data.items()],
        key=lambda r: (-r[1], r[0]),
    )
    total = sum(row[1] for row in summary)
    units = [divmod(v * 1000, total or 1) for _, v, _ in summary]
    shares = [a for a, b in units]
    for i in sorted(range(len(units)), key=lambda i: -units[i][1])[: 1000 - sum(shares)]:
        shares[i] += 1
    return [(key, amount, items, share) for (key, amount, items), share in zip(summary, shares)]


def apply_labels(rows, key, value):
    if key not in ("analysis_tag", "recipient") or len(value) > 55:
        raise ValueError("标记最多 55 个字。")
    value = value.strip()
    if not rows or not all(taggable(t) and (key != "analysis_tag" or not t.get("refund")) for t in rows):
        raise ValueError("请选择可以标记的收支流水。")
    if key == "recipient" and any(t["kind"] == "转账" for t in rows):
        raise ValueError("本人账户互转按转入账户显示，请只选对外支出。")
    if key == "recipient" and any(t.get("recipient_parts") for t in rows):
        raise ValueError("合单包含多个订单，不能为整笔指定同一个对方。")
    for t in rows:
        if value:
            t[key] = value
        else:
            t.pop(key, None)
