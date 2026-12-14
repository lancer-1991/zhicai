"""Generate due dates on demand. Plans alone never create ledger transactions."""

from datetime import date
from calendar import monthrange
from engine import TODAY, month, gap, uid

CYCLES = {"每月": 1, "每季度": 3, "每半年": 6, "每年": 12}
INCLUDE = "另计固定支出"
IN_BASE = "已含在日常支出或月供"
ADD_INCOME = "另计固定收入"
BASE_INCOME = "已含在月收入中"


def remainder(rule, period):
    link = rule.get("paid", {}).get(period)
    return link.get("remaining", 0) if link else amount_for(rule, period)


def sync_partial(book):
    amounts = {t["id"]: t["value"] for t in book["tx"]}
    for owner in book.get("fixed", []) + book.get("fixed_income", []) + book["loans"]:
        for entry in owner.get("paid", {}).values():
            if "remaining" in entry:
                entry["remaining"] = max(0, entry["amount"] - sum(amounts[k] for k in link_ids(entry)))


def expected_income(book, period):
    return sum(
        remainder(r, period)
        for r in book.get("fixed_income", [])
        if r["forecast"] == ADD_INCOME and due(r, period)
    )


def loan_start(loan):
    return loan.get("first_month") or month(None, 1)


def loan_rule(loan):
    from engine import sheet

    payments = sheet(loan)
    return dict(
        loan=loan,
        id=loan["id"],
        name=loan["name"],
        cycle="每月",
        cat="还贷",
        first=loan_start(loan) + "-01",
        count=len(payments),
        payments=payments,
        value=payments[0][0],
        paid=loan.get("paid", {}),
        forecast=IN_BASE,
    )


def all_rules(book):
    return list(book.get("fixed", [])) + [loan_rule(l) for l in book.get("loans", [])]


def display_date(rule, dt):
    if not dt:
        return "—"
    if rule.get("loan") and not rule["loan"].get("due_day"):
        return dt[:7] + " 待设置"
    return dt


def amount_for(rule, period):
    if "loan" in rule:
        return rule["payments"][gap(rule["first"][:7], period)][0]
    return rule["value"]


def loan_payments(book):
    """Unpaid installments by calendar month. Do not add these to expected() a second time."""
    result = {}
    for loan in book.get("loans", []):
        r = loan_rule(loan)
        for i, row in enumerate(r["payments"]):
            period = month(r["first"], i)
            if remainder(r, period):
                result.setdefault(period, []).append(
                    (loan["name"], remainder(r, period), display_date(r, due(r, period)))
                )
    return result


def due(rule, period):
    offset = gap(rule["first"][:7], period)
    step = CYCLES[rule["cycle"]]
    if offset < 0 or offset % step or (rule["count"] and offset // step >= rule["count"]):
        return None
    y, m = map(int, period.split("-"))
    day = (rule["loan"].get("due_day") or 31) if "loan" in rule else int(rule["first"][-2:])
    return period + "-%02d" % min(day, monthrange(y, m)[1])


def next_due(rule):
    step = CYCLES[rule["cycle"]]
    start = rule["first"][:7]
    index = max(0, (gap(start, month()) + step - 1) // step)
    for j in range(index, index + len(rule.get("paid", {})) + 2):
        if rule["count"] and j >= rule["count"]:
            return None
        period = month(start, j * step)
        if len(period) != 7:
            return None
        dt = due(rule, period)
        if dt and dt >= TODAY() and remainder(rule, period):
            return dt
    return None


def link_ids(entry):
    extras = entry.get("extra_tx", [])
    if not isinstance(extras, list) or (extras and entry.get("auto")):
        raise ValueError("固定收支关联格式无效。")
    return [entry["tx"], *extras]


def set_ids(entry, ids):
    entry["tx"] = ids[0]
    if len(ids) > 1:
        entry["extra_tx"] = ids[1:]
    else:
        entry.pop("extra_tx", None)


def linked(book, forecast_only=False):
    return {
        txid
        for rule in book.get("fixed", []) + book.get("loans", []) + book.get("fixed_income", [])
        if not forecast_only or rule.get("forecast", INCLUDE) in (INCLUDE, ADD_INCOME)
        for entry in rule.get("paid", {}).values()
        for txid in link_ids(entry)
    }


def unlink(book, txid):
    for rule in book.get("fixed", []) + book.get("loans", []) + book.get("fixed_income", []):
        for period, item in list(rule.get("paid", {}).items()):
            ids = link_ids(item)
            if txid in ids:
                ids.remove(txid)
                if ids:
                    set_ids(item, ids)
                    sync_partial(book)
                else:
                    del rule["paid"][period]


def eligible(t):
    return t["kind"] == "支出" and t.get("origin") != "adjustment"


def rows_for(book, period, income=False):
    items = []
    txmap = {t["id"]: t for t in book["tx"]}
    months = [period] if len(period) == 7 else [f"{period}-{n:02}" for n in range(1, 13)]
    for rule in book.get("fixed_income", []) if income else all_rules(book):
        for m in months:
            link = rule.get("paid", {}).get(m)
            dt = link["date"] if link else due(rule, m)
            if not dt:
                continue
            payments = [txmap[k] for k in link_ids(link)] if link else []
            tx = payments[0] if payments else None
            unknown = "loan" in rule and not rule["loan"].get("due_day")
            left = remainder(rule, m)
            status = (
                ("部分收款" if income else "部分付款")
                if tx and left
                else ("已收" if income else "已付")
                if tx
                else "日期待设置"
                if unknown and m >= month()
                else "逾期未核对"
                if dt < TODAY()
                else "今日到期"
                if dt == TODAY()
                else ("待收" if income else "待付")
            )
            items.append(
                dict(
                    date=dt,
                    rule=rule,
                    period=m,
                    tx=tx,
                    payments=payments,
                    left=left,
                    actual=sum(t["value"] for t in payments),
                    status=status,
                    amount=link["amount"] if link else amount_for(rule, m),
                    display_date=display_date(rule, dt),
                    income=income,
                )
            )
    return sorted(items, key=lambda x: (x["date"], x["rule"]["name"]))


def attach(book, item, tx, create=False):
    attach_many(book, item, [tx], create=create)


def attach_many(book, item, rows, create=False, replace=False, partial=False):
    """Validate the complete selection before changing an installment or its ledger."""
    from engine import earned

    rule = item["rule"]
    m = item["period"]
    owner = rule.get("loan", rule)
    income = item.get("income", False)
    plans = book["loans"] if "loan" in rule else book.get("fixed_income" if income else "fixed", [])
    current = owner.get("paid", {}).get(m)
    previous = link_ids(current) if current else []
    if (
        not any(x is owner for x in plans)
        or (previous and not replace)
        or previous != [t["id"] for t in item.get("payments", [])]
        or (not current and not due(rule, m))
    ):
        raise ValueError("计划已变化或本期已核对，请重新查看。")
    ids = [t["id"] for t in rows]
    if not ids or len(set(ids)) != len(ids) or (create and (current or len(ids) != 1)):
        raise ValueError("请选择流水，每笔流水只能关联一次。")
    used = linked(book) - set(previous)
    ledger = {t["id"]: t for t in book["tx"]}
    for t in rows:
        if not (earned(book, t) if income else eligible(t)) or t["id"] in used or t["date"] > TODAY():
            raise ValueError("流水已关联或无法使用，请重新核对。")
        if (create and t["id"] in ledger) or (not create and ledger.get(t["id"]) is not t):
            raise ValueError("流水已变化，请重新核对。")
    entry = dict(date=item["date"], amount=item["amount"])
    set_ids(entry, ids)
    if partial:
        entry["remaining"] = max(0, item["amount"] - sum(t["value"] for t in rows))
    if create:
        book["tx"].append(rows[0])
    owner.setdefault("paid", {})[m] = entry


def expected(book, period):
    return sum(
        remainder(r, period) for r in book.get("fixed", []) if r["forecast"] == INCLUDE and due(r, period)
    )


def validate(book):
    from engine import earned

    income = book.get("fixed_income", [])
    expenses = book.get("fixed", [])
    if not isinstance(expenses, list) or not isinstance(income, list):
        raise ValueError("固定收支格式错误。")
    rules = expenses + income
    sources = {id(r) for r in income}
    received = {t["id"] for t in book["tx"] if earned(book, t)}
    ids = set()
    used = set()
    allowed = {t["id"] for t in book["tx"] if eligible(t)}
    for l in book["loans"]:
        start = loan_start(l)
        day = l.get("due_day", 0)
        if (
            not isinstance(start, str)
            or date.fromisoformat(start + "-01").isoformat()[:7] != start
            or type(day) != int
            or not 0 <= day <= 31
            or len(month(start, l["months"] - 1)) != 7
            or not isinstance(l.get("paid", {}), dict)
        ):
            raise ValueError("贷款日期或付款记录无效。")
    for r in rules:
        if (
            not isinstance(r, dict)
            or any(not isinstance(r.get(k), str) or not r[k].strip() for k in ("id", "name", "cat", "first"))
            or r["id"] in ids
            or r.get("cycle") not in CYCLES
            or r.get("forecast") not in ((ADD_INCOME, BASE_INCOME) if id(r) in sources else (INCLUDE, IN_BASE))
            or type(r.get("value")) is not int
            or r["value"] <= 0
            or type(r.get("count")) is not int
            or not 0 <= r["count"] <= 1200
            or not isinstance(r.get("paid", {}), dict)
            or date.fromisoformat(r["first"]).isoformat() != r["first"]
        ):
            raise ValueError("固定收支计划无效。")
        ids.add(r["id"])
    for r in rules + book["loans"]:
        for m, p in r.get("paid", {}).items():
            keys = link_ids(p)
            if (
                any(
                    not isinstance(k, str) or k in used or k not in (received if id(r) in sources else allowed)
                    for k in keys
                )
                or len(set(keys)) != len(keys)
                or date.fromisoformat(p["date"]).isoformat()[:7] != m
                or type(p.get("remaining", 0)) is not int
                or not 0 <= p.get("remaining", 0) <= p["amount"]
                or type(p["amount"]) is not int
                or p["amount"] <= 0
            ):
                raise ValueError("固定收支关联无效。")
            used.update(keys)


def outlook(book, count):
    """Gross outflows from next month. Never net one-off income against costs."""
    schedules = loan_payments(book)
    import credit

    card_due = credit.scheduled(book)
    plan = book["plan"]
    result = []
    for j in range(count):
        period = month(None, j + 1)
        daily = round(plan["cost"] * (1 + plan["inflation"] / 100) ** (j // 12))
        detail = [("日常预估", "现金流参数中的月支出", daily, "按年调整")]
        for name, value, dt in schedules.get(period, []):
            detail.append(("贷款月供", name, value, dt))
        for name, value, dt in card_due.get(period, []):
            detail.append(("信用卡还款", name, value, dt))
        for rule in book.get("fixed", []):
            dt = due(rule, period)
            if dt and remainder(rule, period):
                separate = rule["forecast"] == INCLUDE
                detail.append(
                    (
                        "固定支出" if separate else "已含提醒",
                        rule["name"],
                        remainder(rule, period),
                        dt if separate else dt + " · 不另加",
                    )
                )
        for e in book["events"]:
            if e["month"] == period and e["value"] < 0:
                detail.append(("单次支出", e["name"], -e["value"], "现金流预测"))
        parts = [
            sum(v for k, n, v, info in detail if k == category)
            for category in ("日常预估", "固定支出", "贷款月供", "信用卡还款", "单次支出")
        ]
        investment = book.get("investments", {}).get(period, {}).get("target", 0)
        result.append(dict(period=period, parts=parts, total=sum(parts), detail=detail, investment=investment))
    return result
