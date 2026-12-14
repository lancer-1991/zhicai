"""Synthetic coverage of sort header and menu for both payment pickers."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget


def verify(button_class, app):
    state = {}
    data = [
        dict(id="A", date="2026-11-11", value=50000, src="b", cat="餐饮", note="东门"),
        dict(id="B", date="2026-10-22", value=8000, src="a", cat="居住", note="北门"),
        dict(id="C", date="2026-12-01", value=102000, src="c", cat="交通", note="南门"),
    ]
    accounts = {"a": "现金", "b": "银行卡", "c": "支付宝"}
    for income in [False, True]:
        button = button_class(state, income)
        labels = ["到账日" if income else "付款日", "金额 / 元", "账户", "分类", "对方 / 备注"]
        table = QTableWidget(0, len(labels))
        table.setHorizontalHeaderLabels(labels)
        view = []

        def refresh():
            view[:] = data
            button.arrange(view, accounts, lambda r: r["note"])

        button.bind(table, refresh)
        assert button.field == "同额优先" and view == data
        for col, name in enumerate(labels):
            button.opts[name].trigger()
            assert button.field == name and table.horizontalHeader().sortIndicatorSection() == col
            for descending in [True, False]:
                button.directions[descending].trigger()
                assert table.horizontalHeader().sortIndicatorOrder() == (
                    Qt.DescendingOrder if descending else Qt.AscendingOrder
                )
                keys = [(r["date"], r["value"], accounts[r["src"]], r["cat"], r["note"])[col] for r in view]
                assert keys == sorted(
                    keys, key=button.collator.sortKey if col >= 2 else None, reverse=descending
                )
            table.horizontalHeader().sectionClicked.emit(col)
            assert button.desc and button.field == name
        button.opts["同额优先"].trigger()
        assert view == data and not table.horizontalHeader().isSortIndicatorShown()
        table.horizontalHeader().sectionClicked.emit(1)
        assert [r["value"] for r in view] == [8000, 50000, 102000]
        assert button_class(state, income).field == "金额 / 元"
        table.deleteLater()
        button.deleteLater()
    return " | payment and receipt sorting by five columns"
