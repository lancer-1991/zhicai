"""Budget and recurring link regression checks on an in-memory ledger."""

from engine import blank, month, uid, TODAY, decode, encode, stats, assets, sheet, budgets
import recurring as rec
import billbudget as bb
from copy import deepcopy


def verify():
    d = blank()
    p = month()
    r = dict(
        id=uid(),
        name="车位费",
        cat="交通",
        value=35000,
        cycle="每月",
        first=TODAY(),
        count=0,
        forecast=rec.INCLUDE,
        paid={},
    )
    d["fixed"] = [r]
    before = assets(d)
    data = bb.month_view(d, p)
    assert data["plan"] == data["pending"] == 35000 and not data["total"] and len(data["rows"]) == 2
    d["budgets"] = [
        dict(id=uid(), month=p, cat=cat, limit=amount, warn=80)
        for cat, amount in [(bb.TOTAL, 100000), ("交通", 40000), ("购物", 80000)]
    ]

    def view():
        return {x["cat"]: x for x in bb.month_view(d, p)["rows"]}

    assert view()["交通"]["available"] == 5000 and budgets(d, p)[0][3] == "接近上限"

    def tx(**opt):
        t = dict(
            id=uid(),
            src=d["accounts"][0]["id"],
            dst="",
            kind="支出",
            date=TODAY(),
            cat="购物",
            value=35000,
            note="车位费",
        )
        t.update(opt)
        d["tx"].append(t)
        bb.sync(d)
        return t

    t = tx()
    assert len(bb.auto_ids(d)) == 1 and len(d["tx"]) == 1 and t["cat"] == "购物"
    assert view()["交通"]["actual"] == 35000 and view()["交通"]["pending"] == 0 and view()["购物"]["actual"] == 0
    assert view()[bb.TOTAL]["available"] == 65000 and stats(d, p) == (0, 35000)
    assert decode(encode(d, "test"), "test") == d and rec.expected(d, p) == 0
    extra = tx()
    assert not bb.auto_ids(d)
    d["tx"].remove(extra)
    bb.sync(d)
    bb.pause(d, rec.rows_for(d, p)[0])
    bb.sync(d)
    assert not rec.linked(d)
    rec.attach(d, rec.rows_for(d, p)[0], t)
    assert not bb.auto_ids(d) and len(rec.linked(d)) == 1
    r["budget_cat"] = "购物"
    assert view()["购物"]["actual"] == 35000 and view()["交通"]["actual"] == 0
    rec.unlink(d, t["id"])
    r["paused"] = []
    r["match_word"] = "停车场"
    bb.sync(d)
    assert not rec.linked(d)
    t["recipient_source"] = "甲停车场收费处"
    bb.sync(d)
    assert bb.auto_ids(d) == {t["id"]}
    t["value"] = 36000
    bb.sync(d)
    assert not rec.linked(d)
    t["value"] = 35000
    t["exclude"] = True
    bb.sync(d)
    assert not rec.linked(d)
    t["exclude"] = False
    d["fixed"].append(dict(deepcopy(r), id=uid(), name="车位二"))
    bb.sync(d)
    assert not rec.linked(d)
    d["fixed"].pop()
    r["budget_cat"] = bb.OFF
    r["match_mode"] = bb.MANUAL
    bb.sync(d)
    assert bb.month_view(d, p)["plan"] == 0 and not bb.auto_ids(d)
    d["fixed"] = []
    l = dict(
        id=uid(),
        name="车贷",
        amount=500000,
        months=12,
        rate=3.0,
        way="等额本金",
        first_month=p,
        due_day=int(TODAY()[-2:]),
    )
    d["loans"] = [l]
    amount = sheet(l)[0][0]
    assert bb.month_view(d, p)["pending"] == amount
    loan_tx = tx(value=amount, cat="还贷", note="车贷")
    assert bb.auto_ids(d) == {loan_tx["id"]} and bb.month_view(d, p)["pending"] == 0
    assert bb.month_view(d, month(None, 1))["pending"] == sheet(l)[1][0]
    assert decode(encode(d)) == d
    return " | reserved budgets, automatic and manual payment links"
