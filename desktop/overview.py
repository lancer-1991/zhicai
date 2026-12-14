"""Read-only monthly overview with sparse loan and portfolio history. Amounts in fen."""

from datetime import date
from calendar import monthrange
import engine as e
import recurring as rec
import fixedassets as fa


def snapshot(book):
    holdings = book.get("holdings", [])
    priced = [h for h in holdings if h["market"] is not None]
    return dict(
        principal=sum(l["amount"] for l in book["loans"]),
        market=sum(h["market"] for h in priced) if priced else None,
        cost=sum(h["cost"] for h in holdings)
        if holdings and all(h["cost"] is not None for h in holdings)
        else None,
        count=len(holdings),
        priced=len(priced),
    )


def capture(book):
    if book.get("holdings") or book.get("loans") or book.get("overview_history"):
        book.setdefault("overview_history", {})[e.month()] = snapshot(book)


def validate(book):
    try:
        for m, row in book.get("overview_history", {}).items():
            if date.fromisoformat(m + "-01").isoformat()[:7] != m:
                raise ValueError()
            for key in ("principal", "market", "cost", "priced", "count"):
                x = row[key]
                if x is None and key in ("market", "cost"):
                    continue
                if type(x) is not int or x < 0:
                    raise ValueError()
            if row["priced"] > row["count"]:
                raise ValueError()
    except (AttributeError, TypeError, KeyError, ValueError):
        raise ValueError("月度资产记录有误。") from None


def periods(anchor, mode):
    start = (e.month(anchor, -11), e.month(anchor, -5), anchor[:4] + "-01", e.month(anchor, -5))[mode]
    return [
        e.month(start, i)
        for i in range(6 if mode == 1 else 12)
        if e.month(start, i) <= "9999-12" and len(e.month(start, i)) == 7
    ]


def series(book, months):
    now = e.month()
    current = snapshot(book)
    history = book.get("overview_history", {})
    earliest = min((t["date"][:7] for t in e.account_entries(book)), default=now)
    result = []
    for m in months:
        snap = current if m == now else history.get(m, {}) if m < now else {}
        row = dict(
            m=m,
            market=snap.get("market"),
            cost=snap.get("cost"),
            priced=snap.get("priced"),
            count=snap.get("count"),
            principal=snap.get("principal"),
        )
        if min(earliest, now) <= m <= now:
            last = m + "-%02d" % monthrange(int(m[:4]), int(m[5:]))[1]
            b = e.balance(book, last if m < now else None)
            sums = dict(cash=0, fixed=0, invested=0, other=0, card=0, negative=0)
            for a in book["accounts"]:
                x = b[a["id"]]
                if x < 0:
                    sums["card" if a["kind"] == "信用卡" else "negative"] -= x
                else:
                    key = (
                        "fixed"
                        if fa.kind(a)
                        else "invested"
                        if a["kind"] == "投资"
                        else "cash"
                        if a["kind"] in e.TYPES[:3]
                        else "other"
                    )
                    sums[key] += x
            row.update(sums)
            row["assets"] = sum(sums[k] for k in ("cash", "fixed", "invested", "other"))
            row["owed"] = sums["card"] + sums["negative"]
            if row["principal"] is not None:
                row["debt"] = row["owed"] + row["principal"]
            elif not book["loans"] and not any(h["principal"] for h in history.values()):
                row.update(debt=row["owed"], principal=0)
        income = rec.rows_for(book, m, True)
        if income:
            row["receipts"] = [(r["rule"]["name"], r["amount"], r["actual"]) for r in income]
            row["due"] = sum(r["amount"] for r in income)
            if m <= now or any(r["payments"] for r in income):
                row["received"] = sum(r["actual"] for r in income)
            row["unpaid"] = sum(r["left"] for r in income)
        inv = book.get("investments", {}).get(m, {})
        for k in ("target", "paid", "withdrawn", "profit"):
            if k in inv:
                row[k] = inv[k]
        if "paid" in inv or "withdrawn" in inv:
            row["net"] = inv.get("paid", 0) - inv.get("withdrawn", 0)
        result.append(row)
    return result
