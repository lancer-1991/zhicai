"""Goal schedules and progress. All monetary values are in fen."""

import calendar
from datetime import date
import engine as e

TIERS = (1, 5, 10, 20, 50, 100, 200)


def up(total, n):
    return (total + n - 1) // n if n else total


def end(p):
    m = e.month(p["start"], p["months"] - 1)
    return m + "-" + str(calendar.monthrange(int(m[:4]), int(m[5:]))[1])


def validate(g):
    p = g["savings_plan"]
    if not isinstance(p, dict):
        raise ValueError("储蓄计划格式错误")
    try:
        assert_date = date.fromisoformat(p["start"] + "-01")
        if assert_date.strftime("%Y-%m") != p["start"] or assert_date.year < 1900:
            raise ValueError()
        if any(type(p[k]) != int or p[k] < 0 for k in ("months", "initial", "budget")):
            raise ValueError()
        if not 1 <= p["months"] <= 600 or end(p) != g["end"] or p["initial"] > g["target"]:
            raise ValueError()
        running = p["initial"]
        for m, v in sorted(p["values"].items()):
            if e.month(m) != m or not p["start"] <= m <= g["end"][:7] or type(v) != int:
                raise ValueError()
            running += v
            if running < 0:
                raise ValueError()
        if running != g["saved"]:
            raise ValueError()
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError):
        raise ValueError("请核对计划起止时间、各月净存入和累计已存金额。") from None


def build(name, target, p):
    g = dict(
        name=name, target=target, end=end(p), saved=p["initial"] + sum(p["values"].values()), savings_plan=p
    )
    validate(g)
    return g


def need(g, now=None):
    now = now or e.month()
    p = g["savings_plan"]
    remaining = max(0, g["target"] - g["saved"])
    first = max(e.month(now, int(now in p["values"])), p["start"])
    n = max(0, e.gap(first, g["end"]) + 1)
    return remaining, n, up(remaining, n)


def recommend(d, exclude=None):
    periods = [e.month(None, i) for i in (-3, -2, -1)]
    totals = []
    for m in periods:
        inc, out = e.stats(d, m)
        if not inc and not out:
            return None
        totals.append(inc - out)
    other = sum(v for g in d["goals"] if g.get("id") != exclude for left, n, v in [e.goal(g)] if n)
    return dict(
        avg=round(sum(totals) / 3),
        other=other,
        available=max(0, sum(totals) * 4 // 15 - other),
        start=periods[0],
        end=periods[-1],
    )


def ledger(d, start, n, now=None):
    now = now or e.month()
    result = {}
    for i in range(n):
        m = e.month(start, i)
        if m > now:
            break
        inc, out = e.stats(d, m)
        if inc or out:
            result[m] = inc - out
    return result


def timeline(g, values=None, now=None):
    now = now or e.month()
    p = g["savings_plan"]
    values = p["values"] if values is None else values
    base = p["initial"]
    goal = base
    total = base
    rows = []
    missing = 0
    for i in range(1, p["months"] + 1):
        m = e.month(p["start"], i - 1)
        prev = goal
        goal = base + up((g["target"] - base) * i, p["months"])
        actual = values.get(m) if m <= now else None
        if m <= now and actual is None:
            missing += 1
        if actual is not None:
            total += actual
        rows.append(
            dict(
                m=m,
                plan=goal - prev,
                target=goal,
                actual=actual,
                total=total if actual is not None else None,
                delta=actual - (goal - prev) if actual is not None else None,
                gap=total - goal if actual is not None else None,
                missing=missing,
            )
        )
    return rows


def years(rows):
    for i in range(0, len(rows), 12):
        r = rows[i : i + 12]
        last = r[-1]
        vals = [x["actual"] for x in r if x["actual"] is not None]
        subtotal = sum(vals) if vals else None
        plan = sum(x["plan"] for x in r)
        yield dict(
            m=r[0]["m"] + " 至 " + last["m"],
            plan=plan,
            target=last["target"],
            actual=subtotal,
            total=last["total"],
            gap=last["gap"],
            delta=subtotal - plan if len(vals) == len(r) else None,
            count=len(vals),
            size=len(r),
            missing=last["missing"],
        )


def csv_data(g, rows, source):
    head = [
        "周期",
        "月份范围",
        "应存（元）",
        "计划累计",
        "当期实绩合计",
        "当期差额",
        "实际累计",
        "累计差额",
        "有记录月数",
        "实绩来源",
    ]
    out = []
    for label, items in [("年", years(rows)), ("月", rows)]:
        for i, r in enumerate(items, 1):
            out.append(
                [
                    f"第{i}{label}",
                    r["m"],
                    *[
                        f"{r[k] / 100:.2f}" if r[k] != None else ""
                        for k in ("plan", "target", "actual", "delta", "total", "gap")
                    ],
                    r.get("count", int(r["actual"] != None)),
                    source,
                ]
            )
    return head, out
