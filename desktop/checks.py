"""Portable build diagnostics run entirely on synthetic data."""

from engine import *


def check(tool):
    from spending import analysis

    import incomes
    import recurring as rc_income
    import breakdown as income_labels

    ledger = blank()
    account = ledger["accounts"][0]["id"]
    m = month()
    nxt = month(None, 1)
    ledger["plan"]["income"] = 210000
    base = dict(
        id=uid(),
        name="月薪",
        cat="工资",
        value=330000,
        first=m + "-01",
        cycle="每月",
        count=2,
        forecast=rc_income.ADD_INCOME,
    )
    bonus = dict(base, id=uid(), name="季度奖金", cat="奖金", cycle="每季度", forecast=rc_income.BASE_INCOME)
    ledger["fixed_income"] = [base, bonus]
    assert predict(ledger)[0][1] == 540000 and predict(ledger)[1][1] == 210000
    assert rc_income.expected_income(ledger, m) == 330000 and rc_income.expected(ledger, m) == 0
    assert not rc_income.rows_for(ledger, m) and not incomes.report(ledger, m)["total"]
    deposit = dict(
        id=uid(),
        date=TODAY(),
        kind="收入",
        src=account,
        dst="",
        value=335000,
        cat="网转",
        recipient_source="示例单位",
        note="",
    )
    ledger["tx"] = [deposit]
    item = next(r for r in rc_income.rows_for(ledger, m, True) if r["rule"] is base)
    rc_income.attach(ledger, item, deposit)
    assert rc_income.expected_income(ledger, m) == 0 and len(ledger["tx"]) == 1
    other = next(r for r in rc_income.rows_for(ledger, m, True) if r["rule"] is bonus)
    try:
        rc_income.attach(ledger, other, deposit)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate receipt")
    for params in (
        dict(exclude=True),
        dict(refund=True),
        dict(self_override="本人"),
        dict(origin="adjustment"),
    ):
        ignored = dict(deposit, id=uid(), **params)
        ledger["tx"].append(ignored)
        try:
            rc_income.attach(ledger, other, ignored)
        except ValueError:
            pass
        else:
            raise AssertionError("ineligible receipt")
    assert stats(ledger, m)[0] == 335000
    for mode, label in enumerate(("工资", "示例单位", "现金")):
        report = incomes.report(ledger, m, mode)
        assert (
            report["total"] == report["fixed"] == 335000
            and report["groups"][0][0] == label
            and sum(report["shares"]) == 1000
        )
    assert incomes.report(ledger, m[:4])["count"] == 1
    income_labels.apply_labels([deposit], "analysis_tag", "项目收入")
    assert incomes.report(ledger, m)["groups"][0][0] == "项目收入"
    assert decode(encode(ledger, "receipt"), "receipt") == ledger
    rc_income.unlink(ledger, deposit["id"])
    assert incomes.report(ledger, m)["fixed"] == 0 and rc_income.expected_income(ledger, m) == 330000
    rc_income.attach(ledger, rc_income.rows_for(ledger, nxt, True)[0], deposit)
    assert predict(ledger)[0][1] == 210000 and rc_income.rows_for(ledger, nxt, True)[0]["status"] == "已收"
    import contacts

    book = blank()
    account = book["accounts"][0]["id"]
    for kind, amt, name in (
        ("收入", 500, "甲"),
        ("支出", 800, "甲"),
        ("退款", 120, "甲"),
        ("支出", 600, "乙"),
        ("收入", 100, "乙"),
    ):
        book["tx"].append(
            dict(
                id=uid(),
                src=account,
                dst="",
                kind="收入" if kind == "退款" else kind,
                refund=kind == "退款",
                value=amt,
                cat="转账",
                date=TODAY(),
                note="",
                recipient_source=name,
            )
        )
    book["tx"][-1]["self_override"] = "本人"
    book["tx"][-2]["recipient_parts"] = [["甲", 150], ["甲", 150], ["乙", 300]]
    people = contacts.statement(book, month())
    assert len(people) == 2 and len(people[0]["lines"]) == 4 and people[0]["net"] == -480
    assert contacts.ring(people)["total"] == 2020 and sum(r["net"] for r in people) == -780
    assert contacts.SORT_KEYS["支出"](people[0]) == 1100 and contacts.SORT_KEYS["净支出"](people[0]) == 980
    opposite = [dict(spent=1000, refund=700), dict(spent=800, refund=0)]
    assert sorted(opposite, key=contacts.SORT_KEYS["支出"], reverse=True) == opposite
    assert sorted(opposite, key=contacts.SORT_KEYS["净支出"], reverse=True) == opposite[::-1]
    assert contacts.statement(book, month(None, -1)) == []
    import ownmoves

    bank = blank()
    bank["accounts"] = [dict(id=k, name=k, kind="银行卡", opening=0) for k in ("a", "b")]
    day = month() + "-01"
    bank["tx"] = [
        dict(
            id=k,
            finger=k,
            src=k,
            dst="",
            kind=direction,
            card=card,
            origin="bank",
            date=day,
            clock="11:10:00",
            cat="转账",
            value=9900,
            note="",
            recipient_source="测试甲",
        )
        for k, direction, card in (("a", "支出", "工行0001"), ("b", "收入", "农行0002"))
    ]
    bank["tx"][0].update(own_name=True, other_last="0002", bank_peer="测试甲", bank_summary="跨行汇款")
    items = [
        dict(
            source="微信",
            cat="转入零钱通来自零钱",
            date=day,
            clock="11:10:00",
            special="中性",
            finger="w",
            value=100,
        ),
        dict(
            source="支付宝",
            method="账户余额",
            detail="余额宝-自动转入",
            special="中性",
            date=day,
            clock="11:15:00",
            finger="p",
            value=100,
        ),
    ]
    for _ in range(2):
        ownmoves.refresh(bank, {}, items)
    assert len(ownmoves.history(bank, month())) == 3 and stats(bank, month()) == (0, 0)
    assert balance(bank) == {"a": -9900, "b": 9900} and analysis(bank, month(), True)["total"] == 0
    assert analysis(bank, month())["groups"][0][:2] == ("本人互转", 9900)
    bank["tx"][1]["clock"] = "18:00:00"
    ownmoves.refresh(bank, {}, items)
    assert (
        not bank["self_moves"]
        and bank["self_check"] == {"a": "同名待核对"}
        and stats(bank, month()) == (9900, 9900)
    )
    import recurring as rec

    loans = blank()
    start = month(None, 1)
    loan = dict(
        id=uid(), name="车贷", amount=1200000, rate=4.5, months=3, way="等额本金", first_month=start, due_day=31
    )
    loans["loans"] = [loan]
    table = sheet(loan)
    assert rec.due(rec.loan_rule(dict(loan, first_month="2028-01")), "2028-02") == "2028-02-29"
    assert rec.due(rec.loan_rule(dict(loan, first_month="2027-02")), "2027-03") == "2027-03-31"
    assert rec.rows_for(loans, month()) == [] and rec.rows_for(loans, month(start, 3)) == []
    for i in range(3):
        m = month(start, i)
        x = rec.rows_for(loans, m)[0]
        assert x["amount"] == table[i][0] == predict(loans)[i][3] == rec.outlook(loans, 3)[i]["parts"][2]
        assert rec.expected(loans, m) == 0 and x in rec.rows_for(loans, m[:4])
    item = rec.rows_for(loans, start)[0]
    tx = dict(
        id=uid(),
        kind="支出",
        date=TODAY(),
        src=loans["accounts"][0]["id"],
        dst="",
        value=item["amount"],
        cat="还贷",
        note="",
    )
    rec.attach(loans, item, tx, True)
    assert rec.rows_for(loans, start)[0]["tx"] == tx and tx["id"] in rec.linked(loans, True)
    assert predict(loans)[0][3] == rec.outlook(loans, 1)[0]["parts"][2] == 0 and len(loans["tx"]) == 1
    assert decode(encode(loans)) == loans
    rec.unlink(loans, tx["id"])
    assert predict(loans)[0][3] == table[0][0] and loans["tx"] == [tx]
    loan.update(first_month=month(), way="等额本息", due_day=0)
    assert rec.rows_for(loans, month())[0]["status"] == "日期待设置"
    assert predict(loans)[0][3] == sheet(loan)[1][0] and predict(loans)[2][3] == 0
    loans["loans"] = []
    assert rec.rows_for(loans, start) == [] and predict(loans)[0][3] == 0
    wallets = blank()
    wallets["accounts"] = [
        dict(id=n, name=n, kind="支付钱包", opening=v)
        for n, v in [("微信零钱", 100), ("零钱通", 300), ("支付宝余额", 500), ("余额宝", 200)]
    ]
    wallets["tx"] = [
        dict(
            id=uid(),
            kind="转账",
            value=50,
            src="微信零钱",
            dst="零钱通",
            date=month() + "-01",
            cat="转账",
            note="",
        ),
        dict(id=uid(), kind="支出", value=60, src="余额宝", dst="", date=month() + "-01", cat="餐饮", note=""),
    ]
    merge_wallets(wallets)
    assert [a["name"] for a in wallets["accounts"]] == ["微信", "支付宝"]
    assert list(balance(wallets).values()) == [400, 640]
    assert analysis(wallets, month())["total"] == 60 and len(wallets["tx"]) == 2
    assert account_locations(wallets, month())["change"] == -60
    assert merge_wallets(decode(encode(wallets, "test16"), "test16")) == wallets
    probe = blank()
    aid = probe["accounts"][0]["id"]
    for target in (110050, 0, -35000, 12478):
        entry = balance_adjustment(probe, aid, target, "check")
        probe["tx"].append(entry)
        assert balance(probe)[aid] == target and balance_adjustment(probe, aid, target) is None
        assert stats(probe, month()) == (0, 0) and not analysis(probe, month())["total"]
        assert account_locations(probe, month())["end"] == target
        assert account_locations(probe, month(None, -1))["end"] == 0
    assert decode(encode(probe, "check-adjustment"), "check-adjustment") == probe
    assert adjustment_target("1,234.56") == 123456 and adjustment_target("-500") == -50000
    for invalid in ("", "1,2", "1.005", "--2", "1e5"):
        try:
            adjustment_target(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("bad balance accepted")
    import recurring as rec

    plan = blank()
    rule = dict(
        name="车位费",
        cat="交通",
        id=uid(),
        value=30000,
        first="2024-01-31",
        cycle="每月",
        count=3,
        forecast=rec.INCLUDE,
    )
    assert rec.due(rule, "2024-02") == "2024-02-29" and rec.due(rule, "2024-03") == "2024-03-31"
    assert rec.due(rule, "2024-04") is None
    assert rec.due(dict(rule, first="2024-02-29", cycle="每年"), "2025-02") == "2025-02-28"
    assert rec.due(dict(rule, cycle="每季度"), "2024-04") == "2024-04-30"
    rule["first"] = month(None, 1) + "-01"
    plan["fixed"] = [rule, dict(rule, id=uid(), name="车贷", forecast=rec.IN_BASE)]
    plan["events"] = [dict(id=uid(), month=month(None, 1), value=v, name="单次") for v in (30000, -5000)]
    assert rec.outlook(plan, 12)[0]["total"] == 35000 and predict(plan)[0][-2] == -5000
    upcoming = rec.rows_for(plan, month(None, 1))
    item = next(r for r in upcoming if r["rule"] is rule)
    t = dict(
        id=uid(),
        date=TODAY(),
        src=plan["accounts"][0]["id"],
        dst="",
        kind="支出",
        value=30000,
        cat="交通",
        note="",
    )
    rec.attach(plan, item, t, True)
    assert rec.outlook(plan, 12)[0]["total"] == 5000 and len(plan["tx"]) == 1
    try:
        rec.attach(plan, upcoming[0], t)
    except ValueError:
        pass
    else:
        raise AssertionError("same transaction linked twice")
    assert decode(encode(plan, "test-fixed"), "test-fixed") == plan
    rec.unlink(plan, t["id"])
    assert rec.expected(plan, month(None, 1)) == 30000 and len(plan["tx"]) == 1
    import portfolio as pf

    sample = pf.parse(
        dict(
            name="示例",
            code="000101",
            platform="A",
            account="",
            units="1000.25",
            price="1.2001",
            market="",
            cost="1300",
            asof=TODAY(),
            type="基金",
            note="",
        )
    )
    assert sample["market"] == 120040 and pf.profit(sample) == -9960
    assert pf.valuation("2.5", "1.018") == 255 and pf.profit(dict(sample, cost=None)) is None
    import breakdown as bd

    tagged = blank()
    key = tagged["accounts"][0]["id"]
    for name, amount in [("甲", 300), ("乙", 500), ("甲", 200), ("", 1000)]:
        tagged["tx"].append(
            dict(
                id=uid(),
                src=key,
                dst="",
                date=TODAY(),
                kind="支出",
                value=amount,
                cat="转账",
                note="",
                recipient_source=name,
            )
        )
    tagged["tx"][-1]["recipient_parts"] = [["乙", 500], ["丙", 500]]
    rows = tagged["tx"]
    summary = bd.summarize(rows, {key: "现金"})
    assert summary[0][0] == "乙" and summary[0][1] == 1000 and sum(x[-1] for x in summary) == 1000
    bd.apply_labels(rows[:2], "analysis_tag", "材料支出")
    bd.apply_labels([rows[2]], "analysis_tag", "彩票支出")
    bd.apply_labels([rows[0]], "recipient", "丁")
    for bycat in [True, False]:
        result = analysis(tagged, month(), bycat)
        assert result["total"] == 2000 and any(k == "材料支出" and a == 800 for k, a, _ in result["groups"])
    assert stats(tagged, month()) == (0, 2000) and balance(tagged)[key] == -2000 and rows[0]["cat"] == "转账"
    assert decode(encode(tagged, "labels"), "labels") == tagged
    bd.apply_labels(rows[:2], "analysis_tag", "")
    bd.apply_labels([rows[0]], "recipient", "")
    assert bd.party(rows[0], {}) == "甲" and "analysis_tag" not in rows[0]
    import fixedassets as fa

    d = demo()
    table = fa.summary(d)
    assert (table["total"], table["debt"], table["equity"], table["change"]) == (
        142800000,
        48200000,
        94600000,
        11300000,
    )
    assert decode(encode(d, "synthetic"), "synthetic") == d
    case = blank()
    car = dict(id=uid(), name="旧车", kind="车辆", opening=9000000)
    case["accounts"].append(car)
    debt = dict(
        id=uid(), name="车贷", amount=3000000, months=18, rate=3.0, way="等额本金", first_month=nxt, due_day=12
    )
    case["loans"].append(debt)
    initial = assets(case)
    assert fa.summary(case)["total"] == 9000000
    opts = dict(
        name="家用车",
        label="车辆",
        cost=9500000,
        value=9000000,
        acquired="",
        day="2020-01-01",
        loan_id=debt["id"],
        note="",
    )
    car = case["accounts"][-1] = fa.updated(case, car, **opts)
    assert assets(case) == initial and fa.summary(case)["equity"] == 6000000
    for change in (
        dict(name="第二辆车"),
        dict(loan_id=""),
        dict(name="A", loan_id="", value=-1),
        dict(name="B", loan_id="", acquired="2020-02-01"),
    ):
        try:
            fa.updated(case, None, **dict(opts, **change))
        except ValueError:
            continue
        raise AssertionError("accepted invalid asset")
    car = case["accounts"][-1] = fa.valuation(case, car, 8000000, TODAY(), "估值")
    assert balance(case, "2020-01-01")[car["id"]] == 9000000
    assert assets(case) == (initial[0] - 1000000, initial[1], initial[2]) and not case["tx"]
    loc_car = next(r for r in account_locations(case, month())["rows"] if r["id"] == car["id"])
    assert loc_car["other"] == -1000000 and loc_car["net"] == 0 and loc_car["end"] == 8000000
    debt["amount"] = 2000000
    assert fa.summary(case)["equity"] == 6000000
    fa.unlink(case, case["loans"].pop()["id"])
    assert fa.summary(case)["equity"] == 8000000 and decode(encode(case)) == case
    loc = account_locations(d, month())
    assert loc["net"] == stats(d, month())[0] - stats(d, month())[1] and loc["end"] == assets(d)[2]
    assert loc["gap"] == -226000 and sum(r.get("share", 0) for r in loc["rows"]) == 1000
    sample = blank()
    sample["accounts"] = [
        dict(id=k, name=k, kind=category, opening=start)
        for k, category, start in [
            ("a", "银行卡", 11000),
            ("b", "支付钱包", 0),
            ("c", "信用卡", -7000),
            ("d", "现金", 0),
        ]
    ]
    sample["tx"] = [
        dict(date="2026-01-31", kind="支出", value=100, src="a"),
        dict(date="2026-02-01", kind="转账", src="a", dst="b", value=2500),
        dict(date="2026-02-02", kind="支出", src="d", value=300),
        dict(date="2026-02-03", kind="收入", src="b", value=120, refund=True),
        dict(date="2026-02-03", kind="支出", src="a", value=7000, exclude=True),
        dict(date="2026-02-04", kind="收入", src="c", value=7000, exclude=True),
        dict(date="2026-03-01", kind="收入", src="d", value=20000),
    ]
    loc = account_locations(sample, "2026-02")
    assert loc["start"] == 10900 and loc["net"] == -180 and loc["end"] == 3720 and loc["gap"] == -7000
    assert all(r["end"] == r["start"] + r["net"] + r["other"] for r in loc["rows"])
    assert sum(r.get("share", 0) for r in loc["rows"]) == 1000
    assert account_locations(blank(), month())["positive"] == 0
    ledger = blank()
    m = month()
    for kind, cat, val, exclude, refund in [
        ("支出", "餐饮", 2000, False, False),
        ("转账", "转账", 1000, False, False),
        ("支出", "还款", 7000, True, False),
        ("收入", "工资", 8800, False, False),
        ("收入", "餐饮", 2250, False, True),
    ]:
        ledger["tx"].append(
            dict(date=m + "-01", kind=kind, cat=cat, value=val, exclude=exclude, refund=refund, src="a", dst="x")
        )
    flow = analysis(ledger, m)
    detail = analysis(ledger, m, True)
    assert flow["shares"] == [700, 200, 100] and flow["total"] == 10000
    assert detail["total"] == 2000 and detail["shares"] == [1000]
    assert detail["total"] - detail["refunded"] == stats(ledger, m)[1] == -250
    assert analysis(ledger, month(m, 1))["previous"] == 10000
    assert analysis(blank(), m)["shares"] == []
    ledger["tx"].append(dict(date=str(int(m[:4]) - 1) + "-12-30", kind="支出", cat="购物", value=810))
    yearview = analysis(ledger, m[:4])
    assert yearview["previous"] == 810 and yearview["total"] == 10000
    schedule = blank()
    set_investment(schedule, "2025-12", dict(target=20000, paid=12000, profit=-500))
    set_investment(schedule, "2026-01", dict(target=10000, paid=8000, withdrawn=700, profit=-900))
    set_investment(schedule, "2026-02", dict(profit=500))
    set_investment(schedule, "2026-03", dict(profit=0))
    set_targets(schedule, "2026-01", "2026-12", 30000)
    assert investment_year(schedule, "2026")[1]["target"] == 340000
    set_targets(schedule, "2026-01", "2026-12", 30000, True)
    summary = investment_year(schedule, "2026")[1]
    assert summary["profit"] == -400 and summary["months"] == 3 and summary["net"] == 7300
    assert summary["target"] == 360000 and investment_year(schedule, "2025")[1]["profit"] == -500
    assert decode(encode(schedule, "check-plan"), "check-plan") == schedule and not schedule["tx"]
    d["events"] = [dict(id=uid(), name="单次", month=month(None, 1), value=-10000)]
    assert len(predict(d)) == 60
    assert predict(d)[0][-1] == assets(d)[2] + 980000 - sheet(d["loans"][0])[0][0] - 10000 - rec.expected(
        d, month(None, 1)
    )
    assert budgets(d, month())[0][-1] == "已超支"
    assert goal(d["goals"][0])[2] == 200000
    assert stats(d, month()) == (1680000, 674000)
    for rate in [0, 3.1, 5, 12]:
        for way in ["等额本息", "等额本金"]:
            l = dict(way=way, months=120, amount=12000000, rate=rate)
            a = sheet(l)
            assert len(a) == 120 and a[-1][-1] == 0 and sum(x[1] for x in a) == 12000000
            assert sum(x[2] for x in sheet(l, 3000000)) <= sum(x[2] for x in a)
            assert a[0][2] == round(12000000 * rate / 1200)
    assert freedom(dict(capital=0, annual=480000, rate=4, saving=100000, returns=2, inflation=2))[1] == 120
    assert decode(encode(d, "测试 87654321"), "测试 87654321") == d
    try:
        decode(encode(d, "private123"), "wrong")
    except ValueError:
        pass
    else:
        raise AssertionError("Bad password accepted")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "演示 明细.csv"
        file.write_text(
            "微信支付账单明细,,,,\n微信昵称：[xxx],,,,\n起始时间：[2024-01-01 00:00:00] 终止时间：[2024-09-01 23:59:59],,,,\n,,,,\n----------------------微信支付账单明细列表--------------------,,,,\n交易时间,交易类型,收/支,金额(元),当前状态\n2024-09-01 01:23:45,二维码收款,收入,￥0.12,已收钱\n2024-09-01 12:34:56,商户消费,支出,￥123.45,支付成功\n",
            encoding="utf-8",
        )
        r = imports(tool, file, "wx")
        good, skip, dup = candidates(d, r, d["accounts"][0]["id"], "wx")
        assert len(good) == 2 and good[1]["value"] == 12345
        d["tx"].extend(good)
        assert candidates(d, r, d["accounts"][0]["id"], "wx")[2] == 2
        b = Path(folder) / "备份.ezpf"
        save(b, encode(d, "portable"))
        assert decode(b.read_bytes(), "portable") == d
        file.write_text("日期,类型,金额,分类,备注\n2024-12-01,支出,505.88,住房,\n", encoding="utf-8-sig")
        assert imports(tool, file, "csv")[0]["value"] == 50588
        import reconcile as rc

        file.write_text(
            "交易时间,交易分类,交易对方,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号\n"
            "2026-01-03 10:55:48,餐饮,模拟,模拟,支出,10.00,农业银行储蓄卡(0001),交易成功,1234\n"
            "2026-01-03 10:55:48,餐饮,模拟,模拟,支出,8.80,农业银行储蓄卡(0001),交易成功,1235\n",
            encoding="gb18030",
        )
        p = rc.payments(file)
        assert len(p) == 2 and p[0]["acct"] == "农行借记卡 · 0001"
        b = dict(
            finger="b",
            acct=p[0]["acct"],
            date="2026-01-03",
            clock="10:55:50",
            value=1880,
            kind="支出",
            cat="支付宝",
            note="",
        )
        rc.reconcile([b], p, {})
        assert all(t["match"] == "合单扣款" for t in p)
    return "OK | fixed assets | two-way statements | income reports & recurring receipts | loan calendar | internal transfers and merged wallet history | recurring and outlook | balance adjustments | wallets | investments | annual and monthly spending | Alipay & matching"
