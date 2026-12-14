"""Read-only monthly analysis. All monetary values are integer fen."""

from collections import defaultdict
from engine import month
import ownmoves as om

SPEND = set(
    (
        "消费支出 餐饮 交通 购物 居住 生活用品 娱乐 教育 医疗 旅行 保险 餐饮美食 消费 商户消费 扫二维码付款 "
        "日用百货 美团支付 充值缴费 爱车养车 文化休闲 交通出行 缴费 家居家装 生活服务 母婴亲子 数码电器 "
        "运动户外 医疗健康 酒店旅游 服饰装扮 美容美发 教育培训 宠物 生活缴费 住房 出行 零食 水电燃气"
    ).split()
)


def purpose(t, destinations):
    if t["kind"] == "转账":
        dest = destinations.get(t["dst"])
        return {"信用卡": "还款", "其他负债": "还款", "投资": "投资理财"}.get(dest, "转账")
    cat = t["cat"].strip()
    if cat in ("银证", "银证转账", "银行理财申购扣款", "投资理财", "理财", "基金", "证券", "投资", "理财购买"):
        return "投资理财"
    if cat in ("还贷", "贷款", "房贷", "车贷", "信用借还", "信用卡还款", "还款", "贷款还款"):
        return "还款"
    if cat in ("转账", "转帐", "转支", "跨行汇款", "跨行转账", "网转", "转出", "汇款", "银行转账"):
        return "转账"
    if cat == "人情" or "红包" in cat:
        return "红包与人情"
    if cat in ("提现", "微信零钱提现", "ATM取款", "取现", "卡取", "充值", "取款", "零钱充值"):
        return "充值与取现"
    if cat in ("手续费", "小额账管", "服务费", "年费"):
        return "手续费"
    if t.get("exclude"):
        return "其他余额变动"
    if cat in SPEND:
        return "消费支出"
    return "其他支出"


def analysis(book, period, detail=False, exclude_own=False, exclude_card=False):
    excluded_count = excluded_amount = 0
    destinations = {a["id"]: a["kind"] for a in book["accounts"]}
    grouped = defaultdict(list)
    refunds = []
    gross = 0
    previous = str(int(period) - 1).zfill(4) if len(period) == 4 else month(period, -1)
    prior = 0
    for t in book["tx"]:
        if t.get("origin") == "adjustment":
            continue
        if t["kind"] == "转账" and t["dst"] == t["src"]:
            continue
        m = t["date"][: len(period)]
        if m not in (period, previous):
            continue
        expense = t["kind"] == "支出" and not om.skip(book, t)
        if m == period:
            if expense:
                gross += t["value"]
            if t["kind"] == "收入" and t.get("refund") and not om.skip(book, t):
                refunds.append(t)
        if not (expense if detail else t["kind"] in ("支出", "转账")):
            continue
        if not detail and (exclude_own or exclude_card):
            # Imported pairs and explicit account transfers use different representations.
            if t["kind"] == "转账":
                dest = destinations.get(t["dst"])
                card = dest == "信用卡"
                own = purpose(t, destinations) == "转账"
            else:
                label = om.label(book, t)
                card = label == "信用卡还款"
                own = label == "本人互转"
            if (exclude_own and own) or (exclude_card and card):
                if m == period:
                    excluded_count += 1
                    excluded_amount += t["value"]
                continue
        if m == previous:
            prior += t["value"]
            continue
        group = (t["cat"].strip() or "未分类") if detail else purpose(t, destinations)
        if om.internal(book, t):
            group = "还款" if om.label(book, t) == "信用卡还款" else "本人互转"
        else:
            group = t.get("analysis_tag") or group
        grouped[group].append(t)
    result = distribution(grouped, prior, gross, refunds)
    result.update(excluded_count=excluded_count, excluded_amount=excluded_amount)
    return result


def distribution(grouped, prior, gross, refunds):
    entries = [(k, sum(t["value"] for t in rows), rows) for k, rows in grouped.items()]
    entries.sort(key=lambda r: (-r[1], r[0]))
    total = sum(x[1] for x in entries)
    # Display tenths of a percent, distributing rounding residuals by largest remainder.
    parts = [divmod(v * 1000, total or 1) for _, v, _ in entries]
    shares = [q for q, _ in parts]
    for i in sorted(range(len(parts)), key=lambda i: -parts[i][1])[: 1000 - sum(shares)]:
        if total:
            shares[i] += 1
    return dict(
        groups=entries,
        total=total,
        shares=shares,
        previous=prior,
        gross=gross,
        refunds=refunds,
        refunded=sum(t["value"] for t in refunds),
        count=sum(len(r) for _, _, r in entries),
    )
