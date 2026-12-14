"""Credit cycles and forecasts. Only ledger entries move money, in integer fen."""

import calendar
from datetime import date
from collections import defaultdict
from engine import TODAY, month, balance, uid, TYPES


def cards(book):
    return [a for a in book["accounts"] if a["kind"] == "信用卡"]


def day(m, n):
    y, mo = map(int, m.split("-"))
    return date(y, mo, min(n, calendar.monthrange(y, mo)[1])).isoformat()


def cycle(account, today=None):
    cfg = account.get("credit", {})
    if not cfg.get("cut") or not cfg.get("due"):
        return None
    today = today or TODAY()
    p = today[:7]
    if day(p, cfg["cut"]) > today:
        p = month(p, -1)
    issued = day(p, cfg["cut"])
    due = day(p, cfg["due"])
    if due <= issued:
        due = day(month(p, 1), cfg["due"])
    return issued, due


def installment(plan, n):
    principal, extra = divmod(plan["amount"], plan["count"])
    return principal + (n < extra), plan["fee"]


def plan_rows(account):
    for p in account.get("credit", {}).get("plans", []):
        for n in range(p["paid"], p["count"]):
            base, fee = installment(p, n)
            yield day(month(p["start"], n), p["day"]), p, n, base, fee


def incoming(t, aid):
    if t["kind"] == "转账":
        return t["dst"] == aid and t["src"] != aid
    return (
        t["src"] == aid
        and t["kind"] == "收入"
        and not t.get("refund")
        and t.get("origin") != "adjustment"
        and t.get("self_override") != "外部"
        and (
            t["cat"] in ("转帐", "转账", "还款", "信用卡还款", "约定还款", "网银还款")
            or "还款" in t.get("bank_summary", "")
        )
    )


def repayments(book, a):
    return [t for t in book["tx"] if incoming(t, a["id"])]


def bills(book, a):
    """Authoritative statements replace estimates. Every repayment is used at most once."""
    cfg = a.get("credit", {})
    result = [dict(x, estimated=False, paid=x.get("offset", 0)) for x in cfg.get("bills", [])]
    dates = cycle(a)
    if dates and all(r["cut"][:7] < dates[0][:7] and r["due"][:7] < dates[1][:7] for r in result):
        cut, due = dates
        debt = max(0, -balance(book, cut)[a["id"]])
        upcoming = list(plan_rows(a))
        future = sum(base for dt, p, n, base, fee in upcoming if dt[:7] > due[:7])
        current = sum(base + fee for dt, p, n, base, fee in upcoming if dt[:7] == due[:7])
        if debt or current:
            estimate = max(
                current, debt - future + sum(fee for dt, p, n, base, fee in upcoming if dt[:7] == due[:7])
            )
            result.append(dict(cut=cut, due=due, amount=estimate, estimated=True, paid=0))
    result.sort(key=lambda r: r["cut"])
    for t in repayments(book, a):
        if t["date"] > TODAY():
            continue
        for r in reversed(result):
            if t["date"] > r["cut"]:
                r["paid"] += t["value"]
                break
    for i, r in enumerate(result):
        r["left"] = max(0, r["amount"] - r["paid"])
        # Each new bank bill includes any carried balance. Older bills are reference only.
        r["history"] = i < len(result) - 1
        r["state"] = (
            "历史"
            if r["history"]
            else "已还清"
            if not r["left"]
            else "已逾期"
            if r["due"] < TODAY()
            else "今日到期"
            if r["due"] == TODAY()
            else "待还"
        )
    return result


def scheduled(book):
    result = defaultdict(list)
    for a in cards(book):
        cfg = a.get("credit")
        if not cfg or cfg.get("included", False):
            continue
        rows = bills(book, a)
        billed = {r["due"][:7] for r in rows}
        if rows and rows[-1]["left"]:
            r = rows[-1]
            result[r["due"][:7]].append(
                (a["name"] + (" · 估算" if r["estimated"] else " · 账单"), r["left"], r["due"])
            )
        for dt, p, n, base, fee in plan_rows(a):
            if dt[:7] not in billed:
                result[dt[:7]].append((a["name"] + " · " + p["name"] + f" {n + 1}/{p['count']}", base + fee, dt))
    return result


def validate(book):
    def check(ok):
        if not ok:
            raise ValueError("信用卡资料有误，请检查日期、金额、重复账期和分期期数。")

    def val(x):
        return type(x) == int and 0 <= x <= 99999999999900

    for a in book["accounts"]:
        if "credit" not in a:
            continue
        c = a["credit"]
        check(a["kind"] == "信用卡" and isinstance(c, dict))
        check(val(c.get("limit", 0)) and all(val(c.get(k, 0)) and c.get(k, 0) <= 31 for k in ("cut", "due")))
        check(isinstance(c.get("included", False), bool))
        for key in ("bills", "plans"):
            items = c.get(key, [])
            check(
                isinstance(items, list)
                and all(isinstance(r, dict) and isinstance(r.get("id"), str) for r in items)
            )
            check(len({r["id"] for r in items}) == len(items))
        bs = c.get("bills", [])
        for b in bs:
            check(all(date.fromisoformat(b[k]).isoformat() == b[k] for k in ("cut", "due")))
            check(
                date.fromisoformat(b["cut"]) < date.fromisoformat(b["due"])
                and val(b["amount"])
                and val(b.get("offset", 0))
                and b.get("offset", 0) <= b["amount"]
            )
        for k in ("due", "cut"):
            check(len(set(b[k][:7] for b in bs)) == len(bs))
        order = sorted(bs, key=lambda b: b["cut"])
        check(all(a["due"] < b["due"] for a, b in zip(order, order[1:])))
        for p in c.get("plans", []):
            check(
                isinstance(p["name"], str)
                and bool(p["name"].strip())
                and val(p["amount"])
                and val(p["fee"])
                and val(p["day"])
                and 1 <= p["day"] <= 31
            )
            check(
                val(p["paid"])
                and val(p["count"])
                and p["paid"] <= p["count"]
                and 1 <= p["count"] <= min(600, p["amount"])
            )
            check(date.fromisoformat(p["start"] + "-01").isoformat()[:7] == p["start"])
            day(month(p["start"], p["count"] - 1), p["day"])


def payment(book, a, src, amount, dt, note):
    if src not in {x["id"] for x in book["accounts"] if x["kind"] in TYPES[:3]} or amount <= 0 or dt > TODAY():
        raise ValueError("请检查还款账户、金额及还款日期。")
    return dict(
        id=uid(),
        kind="转账",
        src=src,
        dst=a["id"],
        date=dt,
        value=amount,
        cat="信用卡还款",
        note=note or "信用卡还款",
        exclude=True,
        origin="card_payment",
    )
