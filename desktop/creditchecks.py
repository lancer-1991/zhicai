"""Synthetic checks for the portable self-test; no operations on personal data."""

from engine import blank, uid, stats, assets, balance, month, predict, encode, decode, TODAY
import credit as cc, recurring as rec
from datetime import date, timedelta
import reconcile as rc
from copy import deepcopy
import cardmail


def verify(root):
    d = blank()
    src = d["accounts"][0]
    src["opening"] = 300000
    cfg = dict(cut=31, due=25, limit=200000)
    a = dict(id=uid(), name="工行信用卡 · 1111", kind="信用卡", opening=-100000, credit=cfg)
    d["accounts"].append(a)
    assert cc.cycle(a, "2024-02-29") == ("2024-02-29", "2024-03-25")
    assert cc.cycle(a, "2025-03-01") == ("2025-02-28", "2025-03-25")
    assert cc.day("2026-04", 31) == "2026-04-30"
    assert cc.bills(d, a)[0]["left"] == 100000
    assert assets(d) == (300000, 100000, 300000)
    yesterday = (date.fromisoformat(TODAY()) - timedelta(days=1)).isoformat()
    cfg.update(cut=0, due=0)
    p = dict(id=uid(), name="测试", count=3, paid=0, amount=100000, fee=250, start=month(None, 1), day=25)
    cfg["plans"] = [p]
    assert [cc.installment(p, i)[0] for i in range(3)] == [33334, 33333, 33333]
    assert sum(r["total"] for r in rec.outlook(d, 4)) == 100750
    cfg["bills"] = [dict(id=uid(), cut=yesterday, due=month(None, 1) + "-25", amount=45000, offset=0)]
    assert rec.outlook(d, 1)[0]["parts"][3] == 45000 and predict(d)[0][3] == 45000
    d["tx"].append(cc.payment(d, a, src["id"], 20000, TODAY(), "测试"))
    assert cc.bills(d, a)[-1]["left"] == 25000 and stats(d, month()) == (0, 0)
    assert assets(d) == (280000, 80000, 280000) and rec.outlook(d, 1)[0]["total"] == 25000
    assert predict(d)[0][6] == 255000
    d["tx"].append(cc.payment(d, a, src["id"], 25000, TODAY(), "测试"))
    assert cc.bills(d, a)[-1]["state"] == "已还清" and predict(d)[0][3] == 0
    assert rec.outlook(d, 2)[1]["parts"][3] == 33583 and len(d["tx"]) == 2
    cfg["included"] = True
    assert sum(r["total"] for r in rec.outlook(d, 4)) == 0
    assert decode(encode(d, "test"), "test") == d
    for key, bad in [("due", 32), ("limit", -2), ("plans", [dict(p, paid=4)]), ("bills", cfg["bills"] * 2)]:
        try:
            cc.validate(dict(d, accounts=[dict(a, credit=dict(cfg, **{key: bad}))]))
        except ValueError:
            continue
        raise AssertionError(key)
    report = " | credit cycles, payments and installment forecast"
    base = root / "test-cards"
    if not base.is_dir():
        return report
    files = sorted(base.glob("*.eml"))
    docs = [x for f in files for x in cardmail.parse(f)]
    assert len(files) == 14 and len({i["bank"] for i, _ in docs}) == 11
    assert sum(i["ignored"] for i, _ in docs) == 4
    initial = blank()
    s = rc.Session(initial, docs)
    out = s.build()
    assert len(out["tx"]) == 94 and len(cc.cards(out)) == 15 and not initial["tx"]
    assert decode(encode(out)) == out
    assert len(rc.Session(out, docs).build()["tx"]) == 94
    assert len(rc.Session(initial, docs * 2).build()["tx"]) == 94
    abc = next(a for a in cc.cards(out) if a["name"].startswith("农行"))
    assert abc["credit"]["limit"] == 2300000 and abc["credit"]["bills"][0]["amount"] == 18770
    icbc = [x for x in docs if x[0]["bank"] == "工行"]
    row = next(r for r in s.banks if r["acct"] == "工行信用卡 · 1111" and r["amount"] == -3640)
    pay = dict(
        source="微信",
        acct=row["acct"],
        account=row["acct"],
        row=2,
        clock="13:00:00",
        date=row["date"],
        kind="支出",
        raw="支出",
        peer="商店",
        detail="测试",
        special="正常",
        status="成功",
        method="",
        order="",
        finger="wx-credit",
        cat="购物",
        value=3640,
    )
    merged = rc.Session(initial, icbc, [pay])
    assert merged.items[0]["action"] == "沿用银行" and len(merged.build()["tx"]) == 6
    amb = rc.Session(initial, icbc, [pay, dict(pay, finger="second")])
    assert not any(t["target"] for t in amb.items)
    alt = deepcopy(icbc[0][0])
    alt.update(email_card=False, rows=[dict(row, email_card=False, clock="13:00:00", finger="pdf-item")])
    assert len(rc.Session(initial, icbc + [(alt, alt["period"])]).build()["tx"]) == 6
    card_pay = next(t for t in s.banks if t["acct"] == row["acct"] and t["cat"] == "信用卡还款")
    debit = dict(
        alt,
        kind="借记卡",
        last="2222",
        opening=500000,
        rows=[
            dict(
                card_pay,
                clock="13:00:00",
                finger="debit-pay",
                amount=-card_pay["amount"],
                email_card=False,
                exclude=False,
            )
        ],
    )
    both = rc.Session(initial, icbc + [(debit, debit["period"])]).build()
    assert len(both["self_moves"]) == 2 and len(both["tx"]) == 7
    assert stats(both, "2030-03") == stats(rc.Session(initial, icbc).build(), "2030-03")
    return report + " | 11 issuers, 14 EML, 94 CNY entries, transfers and deduplication"
