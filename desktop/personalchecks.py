from engine import blank, month, uid, TODAY, encode, decode, balance, stats, assets
import personal as pi
import recurring as rec
import billbudget as bb
from copy import deepcopy


def verify():
    d = blank()
    acc = d["accounts"][0]
    acc["opening"] = 1000000
    p = month()
    day = TODAY()

    def tx(kind, value, **opts):
        t = dict(
            id=uid(),
            date=day,
            src=acc["id"],
            kind=kind,
            dst="",
            cat="转账",
            recipient_source="测试商户",
            note="话费",
            value=value,
        )
        t.update(opts)
        d["tx"].append(t)
        return t

    a = tx("支出", 12000, finger="x")
    b = tx("支出", 3000)
    r = tx("收入", 4000, refund=True, original="x", cat="退款")
    c = tx("收入", 54000)
    h = tx("支出", 12000, self_override="本人")
    d["smart_rules"] = [
        dict(
            field="对方",
            word="测试",
            match="包含",
            direction="支出",
            tag="生活 / 通讯",
            alias="话费代收",
            enabled=True,
        )
    ]
    original = deepcopy(d)
    assert len(pi.changes(d, d["tx"])) == 2 and original == d
    assert pi.apply(d, d["tx"]) == 2 and not pi.apply(d, d["tx"])
    assert not h.get("analysis_tag") and a["cat"] == "转账" and a["recipient"] == "话费代收"
    a["analysis_tag"] = "保留"
    assert not pi.changes(d, [a]) and pi.changes(d, [a], True)
    pi.apply(d, [b])
    pi.rename(d, "生活", "家庭")
    assert b["analysis_tag"] == d["smart_rules"][0]["tag"] == "家庭 / 通讯"
    assert "家庭" in pi.tags(d)
    links, used, spend = pi.refunds(d)
    assert links[0][1] is a and used[a["id"]] == 4000
    amounts = pi.expense_groups(d, p, "一级分类")[0]
    assert amounts["保留"] == 8000 and sum(amounts.values()) == stats(d, p)[1]
    r["refund_link"] = ""
    assert not pi.refunds(d)[0][0][1]
    r["refund_link"] = a["id"]
    rule = dict(
        id=uid(),
        name="水电",
        cat="居住",
        value=40000,
        first=day,
        count=0,
        cycle="每月",
        forecast=rec.INCLUDE,
        paid={},
        match_mode=bb.MANUAL,
    )
    d.update(fixed=[rule], fixed_income=[dict(rule, id=uid(), value=100000, forecast=rec.ADD_INCOME, paid={})])
    old = balance(d)
    rec.attach_many(d, rec.rows_for(d, p)[0], [a, b], partial=True)
    rec.attach_many(d, rec.rows_for(d, p, True)[0], [c], partial=True)
    bb.sync(d)
    assert rec.expected(d, p) == bb.month_view(d, p)["pending"] == 25000
    assert rec.expected_income(d, p) == 46000
    d["reserves"] = {p: dict(plan=10000, done=1000, overlap=500)}
    d["investments"] = {p: dict(target=55000, paid=12000)}
    assert pi.cash(d)["available"] == assets(d)[2] - 25000 - 9000 - 43000 + 500
    assert pi.wealth(d, p) == assets(d)[0] - assets(d)[1]
    assert old == balance(d)
    rec.unlink(d, a["id"])
    assert rec.expected(d, p) == 37000
    rec.attach_many(d, rec.rows_for(d, p)[0], [a, b], replace=True)
    assert rec.expected(d, p) == bb.month_view(d, p)["pending"] == 0
    assert decode(encode(d)) == d
    start = month(None, 1)
    d["loans"] = [
        dict(
            id=uid(),
            name="房贷",
            amount=1200000,
            rate=4.5,
            months=3,
            way="等额本金",
            first_month=start,
            due_day=31,
        )
    ]
    loan = next(x for x in rec.rows_for(d, start) if "loan" in x["rule"])
    extra = tx("支出", 3000)
    rec.attach_many(d, loan, [extra], partial=True)
    assert rec.outlook(d, 1)[0]["parts"][2] == loan["amount"] - 3000
    d["dealings"] = [
        dict(name="甲", kind="借出", value=3000, date=day, link=extra["id"]),
        dict(name="甲", kind="收回借款", value=1000, date=day),
    ]
    assert pi.contacts(d)[0]["甲"]["借出"] == 3000
    extra["value"] = 5000
    bb.sync(d)
    assert pi.contacts(d)[0]["甲"]["借出"] == 5000 and rec.loan_payments(d)[start][0][1] == loan["amount"] - 5000
    tx("支出", 5000)
    d["alert_config"] = dict(limit=10000, count=2)
    assert {"大额收入", "大额支出", "频繁转账", "疑似重复扣款"} <= {k for k, group in pi.alerts(d, p)}
    assert decode(encode(d)) == d
    return " | personal rules, partial bills, refunds, reports, cash and contacts"
