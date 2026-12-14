"""Link expense plans to posted payments and project reserved budget amounts."""

from collections import defaultdict, Counter
from datetime import date
import re
import unicodedata
import recurring as rec
import ownmoves as om
from engine import TODAY

TOTAL = "全部支出"
FOLLOW = "跟随支出分类"
OFF = "不预留"
AUTO = "自动关联"
MANUAL = "仅手动关联"


def owner(rule):
    return rule.get("loan", rule)


def category(rule):
    setting = owner(rule).get("budget_cat", FOLLOW)
    if setting == OFF:
        return None
    return rule["cat"] if setting == FOLLOW else setting


def norm(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", unicodedata.normalize("NFKC", str(text)).lower())


def usable(book, t):
    return (
        rec.eligible(t)
        and not om.skip(book, t)
        and not t.get("refund")
        and t["date"] <= TODAY()
        and t.get("origin") != "card_payment"
        and t["cat"] not in ("信用卡还款", "本人互转", "余额调整")
    )


def evidence(rule, t, dt):
    cfg = owner(rule)
    difference = abs((date.fromisoformat(dt) - date.fromisoformat(t["date"])).days)
    if difference > 7 or ("loan" in rule and not cfg.get("due_day")):
        return ""
    fields = [
        norm(t.get(k, ""))
        for k in ("note", "recipient", "recipient_source", "bank_peer", "analysis_tag", "cat", "bank_summary")
    ]
    keyword = norm(cfg.get("match_word", ""))
    name = norm(rule["name"])
    if keyword:
        return "关键词相符" if any(keyword in s for s in fields) else ""
    generic = {
        "其他",
        "转账",
        "消费",
        "支出",
        "付款",
        "还款",
        "银行",
        "月供",
        "费用",
        "购物",
        "转帐",
        "信用卡消费",
        "日常",
        "还贷",
        "快捷支付",
        "网上支付",
        "支付宝",
        "微信支付",
    }
    if len(name) >= 2 and name not in generic and any(name in s for s in fields):
        return "项目名相符"
    cat = norm(rule["cat"])
    if (
        difference <= 3
        and len(cat) >= 2
        and (cat not in generic or cat == "还贷")
        and cat in (norm(t["cat"]), norm(t.get("analysis_tag", "")))
    ):
        return "分类相符"
    return ""


def match(book):
    # Manual choices are authoritative. Re-evaluate automatic pairs as a batch so
    # that loading the same rows in a different order cannot resolve a tie.
    rules = rec.all_rules(book)
    fixed = {
        txid
        for r in rules
        for p in owner(r).get("paid", {}).values()
        if not p.get("auto")
        for txid in rec.link_ids(p)
    }
    index = defaultdict(lambda: defaultdict(list))
    for t in book["tx"]:
        if t["id"] not in fixed and usable(book, t):
            index[t["date"][:7]][t["value"]].append(t)
    options = []
    used = Counter()
    for rule in rules:
        cfg = owner(rule)
        if cfg.get("match_mode") == MANUAL:
            continue
        for period, amounts in index.items():
            link = cfg.get("paid", {}).get(period)
            if (link and not link.get("auto")) or period in cfg.get("paused", []):
                continue
            dt = rec.due(rule, period)
            if not dt:
                continue
            amount = rec.amount_for(rule, period)
            hits = [(t, why) for t in amounts.get(amount, []) if (why := evidence(rule, t, dt))]
            for t, why in hits:
                used[t["id"]] += 1
            if hits:
                options.append((rule, period, dt, amount, hits))
    return [
        (rule, period, dt, amount, hits, len(hits) == 1 and used[hits[0][0]["id"]] == 1)
        for rule, period, dt, amount, hits in options
    ]


def sync(book):
    rec.sync_partial(book)
    if not book.get("fixed") and not book.get("loans"):
        return
    options = match(book)
    for cfg in book.get("fixed", []) + book.get("loans", []):
        for m, link in list(cfg.get("paid", {}).items()):
            if link.get("auto"):
                del cfg["paid"][m]
    for rule, m, dt, amount, hits, unique in options:
        if unique:
            t, why = hits[0]
            owner(rule).setdefault("paid", {})[m] = dict(tx=t["id"], date=dt, amount=amount, auto=why)


def auto_ids(book):
    return {
        p["tx"]
        for cfg in book.get("fixed", []) + book.get("loans", [])
        for p in cfg.get("paid", {}).values()
        if p.get("auto")
    }


def pause(book, item):
    cfg = owner(item["rule"])
    cfg["paid"].pop(item["period"], None)
    if item["period"] not in cfg.setdefault("paused", []):
        cfg["paused"].append(item["period"])


def validate(book):
    for cfg in book.get("fixed", []) + book.get("loans", []):
        if (
            cfg.get("match_mode", AUTO) not in (AUTO, MANUAL)
            or not isinstance(cfg.get("match_word", ""), str)
            or not isinstance(cfg.get("budget_cat", FOLLOW), str)
            or cfg.get("budget_cat", FOLLOW) in ("", TOTAL)
            or not isinstance(cfg.get("paused", []), list)
            or not all(
                isinstance(m, str) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m) for m in cfg.get("paused", [])
            )
        ):
            raise ValueError("固定支出的预算或自动关联设置无效。")


def month_view(book, m):
    items = rec.rows_for(book, m)
    mapped = {}
    for rule in rec.all_rules(book):
        cat = category(rule)
        if cat:
            for entry in owner(rule).get("paid", {}).values():
                for txid in rec.link_ids(entry):
                    mapped[txid] = cat
    actual = Counter()
    pending = Counter()
    planned = Counter()
    for t in book["tx"]:
        if t["date"][:7] == m and (t["kind"] == "支出" or t.get("refund")) and not om.skip(book, t):
            actual[mapped.get(t["id"], t["cat"])] += -t["value"] if t.get("refund") else t["value"]
    for x in items:
        cat = category(x["rule"])
        if not cat:
            continue
        planned[cat] += x["amount"]
        pending[cat] += x["left"]
    for counts in (actual, pending, planned):
        counts[TOTAL] = sum(counts.values())
    records = {b["cat"]: b for b in book["budgets"] if b["month"] == m}
    categories = set(records) | set(planned)
    rows = []
    for cat in categories:
        entry = records.get(cat)
        if not entry and not planned[cat]:
            continue
        limit = entry["limit"] if entry else None
        occupied = actual[cat] + pending[cat]
        ratio = occupied / limit if limit else 0
        status = (
            "未设限额"
            if not limit
            else "已超支"
            if actual[cat] > limit
            else "预留后超额"
            if occupied > limit
            else "达到上限"
            if ratio == 1
            else "接近上限"
            if ratio >= entry["warn"] / 100
            else "正常"
        )
        rows.append(
            dict(
                cat=cat,
                entry=entry,
                limit=limit,
                actual=actual[cat],
                pending=pending[cat],
                plan=planned[cat],
                available=limit - occupied if limit else None,
                ratio=ratio,
                status=status,
            )
        )
    rows.sort(key=lambda r: (r["cat"] != TOTAL, -r["ratio"], -r["pending"], r["cat"]))
    return dict(
        rows=rows,
        items=items,
        actual=actual[TOTAL],
        pending=pending[TOTAL],
        plan=planned[TOTAL],
        total=records.get(TOTAL, {}).get("limit"),
    )


def limits(book, m):
    return sorted(
        [(r["entry"], r["actual"], r["ratio"], r["status"]) for r in month_view(book, m)["rows"] if r["entry"]],
        key=lambda x: (x[3] != "已超支", -x[2]),
    )
