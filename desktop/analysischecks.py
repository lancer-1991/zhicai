"""Regression checks for selection, analysis filters and amount denominators."""

from copy import deepcopy
from PySide6.QtCore import Qt, QItemSelectionModel
import breakdown as bd
from engine import demo
from spending import analysis


def verify(dialog):
    book = demo()
    bank, wallet, investment, _, credit = [a["id"] for a in book["accounts"][:5]]
    rows = book["tx"] = []

    def add(name, amount, date="2026-12-12", **data):
        t = dict(
            id=name,
            date=date,
            kind="支出",
            value=amount,
            src=bank,
            dst="",
            cat="转账",
            recipient_source="示例商户",
            note=name,
        )
        t.update(data)
        rows.append(t)
        return t

    add("A", 1000, kind="转账", dst=wallet)
    add("B", 2000, self_override="本人")
    add("C", 3000)
    add("D", 4000, kind="收入", src=wallet)
    add("E", 5000, kind="转账", dst=credit)
    add("F", 6000)
    add("G", 7000, kind="转账", dst=investment)
    add("H", 8000, self_override="外部")
    add("I", 9000)
    add("J", 10000, "2026-11-01", self_override="本人")
    add("K", 11000, "2026-11-02")
    add("L", 12000, "2025-12-01", self_override="本人")
    add("M", 13000, "2025-11-02")
    book["self_moves"] = {
        "C": dict(label="本人互转", other="D"),
        "D": dict(label="本人互转", other="C"),
        "F": dict(label="信用卡还款"),
        "H": dict(label="本人互转"),
    }
    book["self_check"] = {"I": "同名待核对"}
    original = deepcopy(book)
    base = analysis(book, "2026-12")
    for own, card, ids in (
        (False, False, "ABCEFGHI"),
        (True, False, "EFGHI"),
        (False, True, "ABCGHI"),
        (True, True, "GHI"),
    ):
        result = analysis(book, "2026-12", False, own, card)
        assert sorted(t["id"] for _, _, part in result["groups"] for t in part) == list(ids)
        assert result["previous"] == (11000 if own else 21000)
        assert result["total"] + result["excluded_amount"] == base["total"]
        assert result["count"] + result["excluded_count"] == base["count"]
        assert result["gross"] == base["gross"] and sum(result["shares"]) == 1000
        annual = analysis(book, "2026", False, own, card)
        assert annual["previous"] == (13000 if own else 25000)
        assert annual["total"] == result["total"] + result["previous"]
    assert analysis(book, "2026", True) == analysis(book, "2026", True, True, True)
    assert book == original
    for income in (False, True):
        items = [
            dict(
                rows[8],
                id=str(i),
                date=f"2026-12-0{i + 1}",
                kind="收入" if income else "支出",
                note="A" if i % 2 else "B",
            )
            for i in range(4)
        ]
        dlg = dialog(None, book, "2026-12", "示例", items, 36000, True, income=income)
        grid = dlg.grid
        assert not dlg.chosen() and not dlg.tag_btn.isEnabled()
        model = grid.selectionModel()
        for i in [0, 2]:
            model.select(grid.model().index(i, 0), QItemSelectionModel.Toggle | QItemSelectionModel.Rows)
        assert len(dlg.chosen()) == 2 and dlg.tag_btn.text().startswith("批量")
        assert [grid.item(i, 0).checkState() == Qt.Checked for i in range(4)] == [True, False, True, False]
        dlg.search.setText("B")
        assert not dlg.chosen()
        dlg.select_visible()
        assert len(dlg.chosen()) == 2
        bd.apply_labels(dlg.chosen(), "analysis_tag", "示例标记")
        assert [t["id"] for t in items if t.get("analysis_tag")] == ["0", "2"]
        dlg.clear_btn.click()
        assert not dlg.chosen() and not dlg.tag_btn.isEnabled()
        dlg.deleteLater()
    check_manual_moves()
    return " | batch labels and own transfer filters | manual move classification and restore"


def check_manual_moves():
    import ownmoves as om
    import incomes
    from engine import stats, balance, decode, encode

    book = demo()
    book["tx"] = []
    m = "2026-12"
    for n, (kind, index, amt) in enumerate([("收入", 0, 50000), ("支出", 1, 50000), ("支出", 1, 20000)]):
        book["tx"].append(
            dict(
                id=str(n),
                src=book["accounts"][index]["id"],
                kind=kind,
                cat="转账",
                dst="",
                value=amt,
                date=m + "-03",
                note="",
                origin="bank",
                finger="manual" + str(n),
                analysis_tag="本人互转" if n < 2 else "交通",
            )
        )
    a, b, c = book["tx"]
    original = balance(book)
    assert stats(book, m) == (50000, 70000) and om.counterpart(book, a) is b
    om.set_manual(book, [a], "own")
    assert stats(book, m) == (0, 70000) and not om.internal(book, b)
    assert om.counterpart(book, b) is a
    om.set_manual(book, [b, a], "pair")
    assert balance(book) == original and len(book["tx"]) == 3
    assert stats(book, m) == (0, 20000)
    assert len(om.history(book, m)) == 1 and om.history(book, m)[0][-1] is b
    assert not incomes.report(book, m)["total"]
    assert analysis(book, m, True)["total"] == 20000
    assert analysis(book, m, False, True)["total"] == 20000
    assert analysis(book, m)["total"] == 70000
    book = decode(encode(book))
    om.refresh(book, {}, [])
    a, b, c = book["tx"]
    assert om.active(book, a)["other"] == b["id"] and balance(book) == original
    om.set_manual(book, [a], "restore")
    assert not om.history(book, m) and stats(book, m) == (50000, 70000)
    assert not a.get("analysis_tag") and not b.get("analysis_tag")
    om.set_manual(book, [b, c], "own")
    assert stats(book, m) == (50000, 0) and c["analysis_tag"] == "交通"
    om.set_manual(book, [b, c], "restore")
    assert balance(book) == original and stats(book, m) == (50000, 70000)
    book["tx"].append(dict(b, id="other"))
    assert om.counterpart(book, a) is None
    book["fixed_income"] = [dict(paid={m: dict(tx=a["id"])})]
    old = deepcopy(book)
    for batch, action in [([b, a], "own"), ([a, c], "pair"), ([c], "restore")]:
        try:
            om.set_manual(book, batch, action)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid move accepted")
        assert old == book
