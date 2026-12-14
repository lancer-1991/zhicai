import engine as e
import overview as ov
import recurring as rec
from copy import deepcopy


def verify():
    d = e.demo()
    now = e.month()
    prev = e.month(None, -1)
    nextm = e.month(None, 1)
    assert len(ov.periods(now, 0)) == 12 and len(ov.periods(now, 1)) == 6
    assert ov.periods("2026-12", 3)[-1] == "2027-06"
    d["fixed_income"] = [
        dict(
            id=e.uid(),
            name="工资",
            cycle="每月",
            first=prev + "-10",
            count=0,
            cat="工资",
            forecast=rec.ADD_INCOME,
            value=100000,
            paid={},
        )
    ]
    t = dict(
        id=e.uid(),
        date=now + "-01",
        kind="收入",
        value=45000,
        cat="工资",
        src=d["accounts"][0]["id"],
        dst="",
        note="",
    )
    d["tx"].append(t)
    d["fixed_income"][0]["paid"][now] = dict(tx=t["id"], date=t["date"], amount=100000, remaining=55000)
    d["investments"][now] = dict(target=400000, paid=300000, withdrawn=53000, profit=-5400)
    original = deepcopy(d)
    a, b, c = ov.series(d, [prev, now, nextm])
    assert d == original
    assert b["assets"] == e.assets(d)[0] and b["debt"] == e.assets(d)[1]
    assert b["assets"] == sum(b[k] for k in ("fixed", "cash", "invested", "other"))
    assert b["debt"] == sum(b[k] for k in ("negative", "card", "principal"))
    assert b["market"] == sum(h["market"] or 0 for h in d["holdings"])
    assert b["profit"] == -5400 and b["net"] == 247000
    assert a["received"] == 0 and b["received"] == 45000 and b["unpaid"] == 55000
    assert c["due"] == 100000 and "received" not in c and "assets" not in c
    assert "debt" not in a and a.get("market") is None
    ov.capture(d)
    d["overview_history"][prev] = dict(d["overview_history"][now], principal=34567, market=123456)
    a = ov.series(d, [prev])[0]
    assert a["debt"] == a["owed"] + 34567 and a["market"] == 123456
    d = e.demo()
    ov.capture(d)
    assert e.decode(e.encode(d))["overview_history"] == d["overview_history"]
    d["overview_history"][now]["market"] = -123
    try:
        ov.validate(d)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid history")
    return " | monthly overview, breakdowns and valuation history"
