"""In-memory checks for multi-row recurring payments and payee selections."""

from copy import deepcopy
from engine import blank, month, uid, TODAY, encode, decode, balance
import recurring as rec
import billbudget as bb
import ownmoves as om
import incomes
import breakdown as bd


def verify(dialog):
    book = blank()
    period = month()
    rule = dict(
        id=uid(),
        name="水电支出",
        cat="居住",
        value=40000,
        first=TODAY(),
        count=0,
        cycle="每月",
        forecast=rec.INCLUDE,
        paid={},
    )
    book["fixed"] = [rule]

    def add(value, income=False):
        t = dict(
            id=uid(),
            src=book["accounts"][0]["id"],
            kind="收入" if income else "支出",
            value=value,
            cat="转账",
            date=TODAY(),
            note="测试",
            dst="",
        )
        book["tx"].append(t)
        return t

    a, b, c = add(14974), add(8100), add(3600)
    a["recipient_parts"] = [["商户甲", 10000], ["商户乙", 4974]]
    b["recipient_source"] = "商户乙"
    c["recipient_source"] = "商户丙"
    original = balance(book)
    item = rec.rows_for(book, period)[0]
    rec.attach_many(book, item, [a, b])
    bb.sync(book)
    assert rec.linked(book, True) == {a["id"], b["id"]}
    assert decode(encode(book)) == book
    view = bb.month_view(book, period)
    assert view["pending"] == 0 and next(x["actual"] for x in view["rows"] if x["cat"] == "居住") == 23074
    assert rec.rows_for(book, period)[0]["actual"] == 23074 and not rec.expected(book, period)
    other = dict(rule, id=uid(), name="另一计划", value=b["value"], match_word="测试", paid={})
    book["fixed"].append(other)
    bb.sync(book)
    assert not bb.auto_ids(book)
    other_item = next(x for x in rec.rows_for(book, period) if x["rule"] is other)
    snapshot = deepcopy(book)
    for invalid in ([c, b], [c, c], []):
        try:
            rec.attach_many(book, other_item, invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Repeated link accepted")
        assert book == snapshot
    try:
        om.set_manual(book, [b], "own")
    except ValueError:
        pass
    else:
        raise AssertionError("Manual link to secondary payment lost")
    book["fixed"].pop()
    rec.unlink(book, a["id"])
    assert rec.rows_for(book, period)[0]["actual"] == b["value"]
    rec.attach_many(book, rec.rows_for(book, period)[0], [a, c], replace=True)
    bb.pause(book, rec.rows_for(book, period)[0])
    assert not rec.linked(book) and balance(book) == original and bb.month_view(book, period)["pending"] == 40000
    assert len(book["tx"]) == 3
    book["fixed_income"] = [dict(rule, id=uid(), name="工资", cat="工资", forecast=rec.ADD_INCOME, paid={})]
    r, s = add(50000, True), add(70000, True)
    rec.attach_many(book, rec.rows_for(book, period, True)[0], [r, s])
    assert incomes.report(book, period)["fixed"] == 120000 and not rec.expected_income(book, period)
    assert decode(encode(book)) == book
    start = month(None, 1)
    book["loans"] = [
        dict(
            id=uid(),
            name="车贷",
            amount=1200000,
            rate=4.5,
            months=3,
            way="等额本金",
            first_month=start,
            due_day=31,
        )
    ]
    loan = next(x for x in rec.rows_for(book, start) if "loan" in x["rule"])
    rec.attach_many(book, loan, [a, b])
    assert start not in rec.loan_payments(book) and decode(encode(book)) == book
    dlg = dialog(None, book, period, "消费支出", [a, b, c], 26674, True)
    index = {g[0]: i for i, g in enumerate(dlg.group_data)}
    for key in ("商户甲", "商户乙"):
        dlg.summary.cellClicked.emit(index[key], 5)
    assert len(dlg.chosen()) == 2 and dlg.group_tag.isEnabled()
    assert sum(t["value"] for t in dlg.chosen()) == 23074
    bd.apply_labels(dlg.chosen(), "analysis_tag", "水电")
    assert a["analysis_tag"] == b["analysis_tag"] == "水电" and not c.get("analysis_tag")
    dlg.group_clear.click()
    assert not dlg.chosen()
    dlg.mode(True)
    dlg.summary.cellClicked.emit(0, 5)
    assert len(dlg.chosen()) == 3
    dlg.deleteLater()
    dlg = dialog(None, book, period, "工资", [r, s], 120000, True, income=True)
    dlg.summary.cellClicked.emit(0, 5)
    assert len(dlg.chosen()) == 2
    dlg.deleteLater()
    return " | batch payee selection and multi-payment links"
