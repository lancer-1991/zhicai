"""Offline tests using generated bank samples, never the user's ledger."""


def verify(root):
    import bankpdf, extra_banks
    from engine import blank, encode, decode, balance
    from reconcile import Session, card_name

    fixtures = {
        "ccb.xls": ("建设银行", 8, 488280),
        "bocom.xls": ("交通银行", 7, 448320),
        "cib.xls": ("兴业银行", 7, 556340),
        "cncb.xls": ("中信银行", 6, 395410),
        "cmb.csv": ("招商银行", 11, 229460),
        "mybank.xlsx": ("网商银行", 9, 135997),
        "pab.xlsx": ("平安银行", 7, 524430),
        "cmbc.pdf": ("民生银行", 9, 718760),
        "spdb.pdf": ("浦发银行", 9, 869220),
        "webank.pdf": ("微众银行", 6, 94377),
    }
    docs = []
    for filename, (bank, count, end) in fixtures.items():
        f = root / filename
        info = bankpdf.parse_statement(bankpdf.read_pages(f)) if f.suffix == ".pdf" else extra_banks.sheet(f)
        assert info["bank"] == bank and len(info["rows"]) == count and info["closing"] == end
        assert info["opening"] + sum(r["amount"] for r in info["rows"]) == end
        docs.append((info, info["period"]))
        try:
            extra_banks.finish(
                bank,
                "1234567890123456",
                [dict(r, balance=r["balance"] + (i == 1)) for i, r in enumerate(info["rows"])],
            )
        except ValueError:
            pass
        else:
            raise AssertionError("bad statement balance")
    for filename in ("webank.pdf", "cmbc.pdf"):
        try:
            bankpdf.parse_statement(bankpdf.read_pages(root / filename)[:1])
        except ValueError:
            pass
        else:
            raise AssertionError("missing page")
    book = blank()
    preview = Session(book, docs)
    assert len(preview.banks) == 79 and len(book["tx"]) == 0
    assert any(preview.missing_info(r) for r in preview.rows)
    first = next(r for r in preview.rows if preview.missing_info(r))
    first["memo"] = "材料款"
    nxt = Session(book, docs + docs)
    nxt.keep_memos(preview)
    assert nxt.repeat == 79 and nxt.index[first["finger"]]["memo"] == "材料款"
    out = nxt.build()
    assert len(out["tx"]) == 79 and not book["tx"]
    assert any("材料款" in t["note"] for t in out["tx"]) and any("【待补备注】" in t["note"] for t in out["tx"])
    assert decode(encode(out)) == out
    b = balance(out)
    for key, (bank, _, closing) in fixtures.items():
        a = next(a for a in out["accounts"] if a["name"].startswith(bank + "借记卡"))
        assert b[a["id"]] == closing
    again = Session(out, docs)
    assert again.repeat == 79 and len(again.build()["tx"]) == 79
    assert card_name("中国建设银行储蓄卡(1234)") == "建设银行借记卡 · 1234"
    pays = []
    for r in preview.banks:
        if r["kind"] == "支出" and r["value"] in (3800, 45000, 7894):
            pays.append(
                dict(
                    source="微信" if r["value"] != 3800 else "支付宝",
                    acct=r["acct"],
                    account=r["acct"],
                    row=2,
                    clock=r["clock"] or "10:12:11",
                    date=r["date"],
                    kind="支出",
                    raw="支出",
                    peer="商户",
                    detail="测试",
                    special="正常",
                    status="成功",
                    method="",
                    order="",
                    finger="pay" + str(r["value"]),
                    cat="购物",
                    value=r["value"],
                )
            )
    s = Session(book, docs, pays)
    assert (
        len(s.items) == 3
        and sum(p["action"] == "沿用银行" for p in s.items) == 2
        and sum(p["action"] == "待确认" for p in s.items) == 1
    )
    assert len(s.build()["tx"]) == 79
    return " | 10 additional banks, 79 rows, reimport, matching, memos, integrity"
