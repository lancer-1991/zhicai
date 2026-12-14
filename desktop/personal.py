"""Local analytics and user-directed rules. Money is stored in fen."""

from collections import Counter, defaultdict
from datetime import date
import calendar
import breakdown as bd
import ownmoves as om
import recurring as rec
import credit
from engine import month, balance, TYPES


def actual(d, t):
    return (
        t["kind"] in ("收入", "支出")
        and not om.skip(d, t)
        and t.get("origin") != "adjustment"
        and not t.get("wallet_internal")
    )


def peer(t):
    return bd.party(t, {})


def clean(s):
    return "".join(s.split()).casefold()


def tags(d):
    values = (
        set(d.get("custom_tags", []))
        | {t["analysis_tag"] for t in d["tx"] if t.get("analysis_tag") and t["analysis_tag"] != "本人互转"}
        | {r["tag"] for r in d.get("smart_rules", []) if r.get("tag")}
    )
    return sorted(values | {s.partition(" / ")[0] for s in values if " / " in s})


def rename(d, old, new):
    def update(s):
        return new + s[len(old) :] if s == old or s.startswith(old + " / ") else s

    d["custom_tags"] = sorted({update(s) for s in tags(d)} | {new})
    for t in d["tx"]:
        if t.get("analysis_tag"):
            t["analysis_tag"] = update(t["analysis_tag"])
    for r in d.get("smart_rules", []):
        if r.get("tag"):
            r["tag"] = update(r["tag"])


def changes(d, rows, overwrite=False):
    rules = [(r, clean(r["word"])) for r in d.get("smart_rules", []) if r.get("enabled", True)]
    if not rules:
        return []
    changes = []
    for t in rows:
        if not actual(d, t):
            continue
        raw = peer(dict(t, recipient=""))
        fields = {"对方": raw, "备注": t.get("note", ""), "原分类": t["cat"]}
        patch = {}
        for r, term in rules:
            if r["direction"] not in ("全部", t["kind"]):
                continue
            text = clean(fields[r["field"]])
            if not term or not text or (term != text if r["match"] == "相同" else term not in text):
                continue
            for dest, key in (("analysis_tag", "tag"), ("recipient", "alias")):
                if not r.get(key) or dest in patch or (not overwrite and t.get(dest)):
                    continue
                if (dest == "recipient" and t.get("recipient_parts")) or (
                    dest == "analysis_tag" and t.get("refund")
                ):
                    continue
                patch[dest] = r[key]
        patch = {k: v for k, v in patch.items() if t.get(k) != v}
        if patch:
            changes.append((t, patch))
    return changes


def apply(d, rows):
    plan = changes(d, rows)
    for t, patch in plan:
        t.update(patch)
    return len(plan)


def cash(d):
    m = month()
    free = sum(
        v for k, v in balance(d).items() if k in {a["id"] for a in d["accounts"] if a["kind"] in TYPES[:3]}
    )
    fixed = [(x["rule"]["name"], x["left"], x["display_date"]) for x in rec.rows_for(d, m) if x["left"]]
    cards = [r for p, lines in credit.scheduled(d).items() if p <= m for r in lines]
    inv = d.get("investments", {}).get(m, {})
    reserve = d.get("reserves", {}).get(m, {})
    invest = max(0, inv.get("target", 0) - inv.get("paid", 0))
    saving = max(0, reserve.get("plan", 0) - reserve.get("done", 0))
    total = sum(x[1] for x in fixed + cards) + invest + saving
    adjustment = min(total, reserve.get("overlap", 0))
    return dict(
        cash=free,
        fixed=fixed,
        cards=cards,
        invest=invest,
        saving=saving,
        overlap=adjustment,
        available=free - total + adjustment,
    )


def wealth(d, m):
    y, n = map(int, m.split("-"))
    end = m + f"-{calendar.monthrange(y, n)[1]:02}"
    return sum(balance(d, end).values()) - sum(l["amount"] for l in d["loans"])


def alerts(d, m):
    cfg = d.get("alert_config", {})
    threshold = cfg.get("limit", 300000)
    count = cfg.get("count", 5)
    result = []
    groups = defaultdict(list)
    freq = defaultdict(list)
    for t in d["tx"]:
        if not t["date"].startswith(m) or not actual(d, t) or t.get("refund"):
            continue
        who = peer(t)
        if t["value"] >= threshold:
            result.append(("大额" + t["kind"], [t]))
        if t["kind"] == "支出":
            groups[
                t["date"], who if who != bd.UNKNOWN else t.get("note") or t["cat"], t["value"], t["src"]
            ].append(t)
        if (
            t["cat"]
            in ("转账", "汇款", "跨行汇款", "转支", "网转", "跨行转账", "银行转账", "转入", "转出", "转帐")
            and who != bd.UNKNOWN
        ):
            freq[t["date"], who].append(t)
    for label, items, n in (("疑似重复扣款", groups, 2), ("频繁转账", freq, count)):
        for rows in items.values():
            if len(rows) >= n:
                result.append((label, rows))
    return sorted(result, key=lambda x: x[1][0]["date"], reverse=True)


def refunds(d):
    expenses = {t["id"]: t for t in d["tx"] if actual(d, t) and t["kind"] == "支出"}
    refs = {key: t for t in expenses.values() for key in [t.get("finger"), *t.get("matched", [])] if key}
    by_party = defaultdict(list)
    for t in expenses.values():
        if peer(t) != bd.UNKNOWN:
            by_party[t["src"], peer(t)].append(t)
    rows = [r for r in d["tx"] if actual(d, r) and r.get("refund") and r["kind"] == "收入"]
    used = Counter()
    result = []
    for r in sorted(rows, key=lambda t: ("refund_link" not in t, not bool(t.get("original")), t["date"])):

        def ok(t):
            return t and t["date"] <= r["date"] and used[t["id"]] + r["value"] <= t["value"]

        p = None
        state = "待核对"
        if "refund_link" in r:
            p = expenses.get(r["refund_link"])
            if ok(p):
                state = "手动关联"
            else:
                p = None
        else:
            original = refs.get(r.get("original"))
            if ok(original):
                p = original
                state = "原单匹配"
            else:
                hits = [
                    t
                    for t in by_party[r["src"], peer(r)]
                    if ok(t)
                    and t["value"] == r["value"]
                    and (date.fromisoformat(r["date"]) - date.fromisoformat(t["date"])).days <= 90
                ]
                if len(hits) == 1:
                    p = hits[0]
                    state = "同商户同额"
        if p:
            used[p["id"]] += r["value"]
        result.append((r, p, state))
    return sorted(result, key=lambda x: x[0]["date"], reverse=True), used, expenses


EVENTS = {
    "借出": "支出",
    "收回借款": "收入",
    "借入": "收入",
    "归还借款": "支出",
    "代付": "支出",
    "收回代付": "收入",
    "报销垫付": "支出",
    "收到报销": "收入",
    "随礼": "支出",
    "收礼": "收入",
}
PAIRS = {"借出": "收回借款", "借入": "归还借款", "代付": "收回代付", "报销垫付": "收到报销"}


def contacts(d):
    people = defaultdict(Counter)
    entries = []
    index = {t["id"]: t for t in d["tx"]}
    for r in d.get("dealings", []):
        t = index.get(r.get("link"))
        valid = not r.get("link") or bool(t and t["kind"] == EVENTS[r["kind"]] and actual(d, t))
        event = dict(r)
        if t:
            event.update(date=t["date"], value=t["value"])
        if valid:
            people[r["name"]][r["kind"]] += event["value"]
        entries.append((event, valid, r))
    return people, sorted(entries, key=lambda e: e[0]["date"], reverse=True)


def expense_groups(d, m, mode):
    amounts = Counter()
    daily = Counter()
    detail = defaultdict(list)
    matched = {r["id"]: p for r, p, state in refunds(d)[0] if p}
    for t in d["tx"]:
        if not (t["date"].startswith(m) and actual(d, t) and (t["kind"] == "支出" or t.get("refund"))):
            continue
        day = t["date"]
        value = t["value"] * (-1 if t.get("refund") else 1)
        daily[day] += value
        if mode == "对方":
            source = matched.get(t["id"])
            parts = (
                [(peer(source), t["value"])]
                if source and not source.get("recipient_parts")
                else bd.pieces(t, {})
            )
            for key, x in parts:
                amounts[key] += -x if t.get("refund") else x
                detail[key].append(t)
        else:
            origin = matched.get(t["id"], t)
            name = origin.get("analysis_tag") or origin["cat"]
            key = name.split(" / ")[0] if mode == "一级分类" else name
            amounts[key] += value
            detail[key].append(t)
    return amounts, daily, detail
