"""Bidirectional counterparty statements, all amounts in integer fen."""

from collections import defaultdict
import breakdown as bd
import ownmoves as om


def statement(book, period=""):
    names = {a["id"]: a["name"] for a in book["accounts"]}
    by_name = defaultdict(dict)
    for t in book["tx"]:
        if (
            not t["date"].startswith(period)
            or t["kind"] not in ("收入", "支出")
            or t.get("origin") == "adjustment"
            or om.skip(book, t)
        ):
            continue
        kind = "退款" if t.get("refund") else t["kind"]
        for name, value in bd.pieces(t, names):
            row = by_name[name].setdefault(t["id"], [t, kind, 0])
            row[2] += value
    result = []
    for name, part in by_name.items():
        lines = sorted(part.values(), key=lambda r: (r[0]["date"], r[0].get("clock", "")), reverse=True)
        inc, spent, refund = amounts(lines)
        result.append(
            dict(
                name=name,
                lines=lines,
                inc=inc,
                spent=spent,
                refund=refund,
                net=inc - spent + refund,
                volume=inc + spent + refund,
            )
        )
    return sorted(result, key=lambda r: (-r["volume"], r["name"]))


def amounts(lines):
    return tuple(sum(v for _, kind, v in lines if kind == label) for label in ("收入", "支出", "退款"))


def ring(rows):
    # Keep the largest sources readable and make the remaining parties selectable as a group.
    chunks = [[r] for r in rows] if len(rows) <= 8 else [[r] for r in rows[:7]] + [rows[7:]]
    groups = [
        (
            chunk[0]["name"] if len(chunk) == 1 else f"其余 {len(chunk)} 组",
            sum(r["volume"] for r in chunk),
            chunk,
        )
        for chunk in chunks
    ]
    total = sum(r["volume"] for r in rows)
    return dict(
        contacts=True,
        groups=groups,
        total=total,
        shares=[round(v * 1000 / total) for label, v, chunk in groups],
        count=len(rows),
    )


SORT_KEYS = {
    "往来总额": lambda r: r["volume"],
    "收入": lambda r: r["inc"],
    "支出": lambda r: r["spent"],
    "净支出": lambda r: r["spent"] - r["refund"],
    "净额": lambda r: r["net"],
    "占比": lambda r: r["volume"],
    "笔数": lambda r: len(r["lines"]),
    "对方": lambda r: r["name"].casefold(),
}
