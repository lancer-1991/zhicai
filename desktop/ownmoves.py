"""Cross-account reconciliation. Keep both balance movements without double counting cash flow."""

from collections import defaultdict
from datetime import datetime
from breakdown import clean_party


def difference(a, b):
    if not a.get("clock") or not b.get("clock"):
        return 999999

    def when(t):
        return datetime.fromisoformat(t["date"] + "T" + t["clock"])

    return abs((when(a) - when(b)).total_seconds())


def subwallet(p):
    if p.get("special") != "中性" or not p["value"] or p.get("acct"):
        return ""
    if p["source"] == "微信":
        if "转入零钱通" in p["cat"] and "来自零钱" in p["cat"]:
            return "零钱 → 零钱通"
        if "零钱通转出" in p["cat"] and "到零钱" in p["cat"]:
            return "零钱通 → 零钱"
    if (
        p["source"] == "支付宝"
        and p["method"] in ("账户余额", "余额", "支付宝余额")
        and p["detail"].startswith("余额宝-")
        and "转入" in p["detail"]
    ):
        return "支付宝余额 → 余额宝"
    if p["source"] == "支付宝" and p["method"] == "余额宝" and "转出到余额" in p["detail"]:
        return "余额宝 → 支付宝余额"
    return ""


def payment_route(p):
    if p["special"] in ("充值", "提现"):
        return p["special"]
    if (
        p["source"] == "支付宝"
        and p["special"] == "中性"
        and p.get("acct")
        and p["detail"].startswith("余额宝-")
    ):
        if "转出" in p["detail"] and "银行卡" in p["detail"]:
            return "提现"
        if "转入" in p["detail"] or "理财" in p["detail"]:
            return "充值"
    return ""


def refresh(book, raw, items):
    stored = {t["finger"]: t for t in book["tx"] if t.get("finger")}
    banks = [t for t in stored.values() if t.get("origin") == "bank"]
    for b in banks:
        r = raw.get(b["finger"])
        if (
            not r
            or not (r.get("detailed_icbc") or r.get("detailed_boc") or r.get("detailed_extra"))
            or (r["kind"], r["value"]) != (b["kind"], b["value"])
        ):
            continue
        b.update(
            bank_peer=r["bank_party"] if r["named_party"] else "",
            other_last=r["other_last"],
            own_name=r["own_name"],
            bank_summary=r["cat"],
            page=r["page"],
            inferred_balance=r["inferred_balance"],
        )
        peer = clean_party(b["bank_peer"])
        if peer and not b.get("matched"):
            b["recipient_source"] = peer
    index = {t["id"]: t for t in book["tx"]}
    names = {a["id"]: a["name"] for a in book["accounts"]}
    from recurring import link_ids

    confirmed = {
        txid
        for r in book.get("fixed_income", [])
        for entry in r.get("paid", {}).values()
        for txid in link_ids(entry)
    }
    moves = {k: v for k, v in book.get("self_moves", {}).items() if k in index and v.get("kind") != "配对"}
    check = {i: v for i, v in book.get("self_check", {}).items() if i in index and "差额" in v}
    log = book.get("wallet_log", {}).copy()

    def pair(a, b, label, kind):
        for t, other in ((a, b), (b, a)):
            moves[t["id"]] = dict(label=label, kind=kind, other=other["id"], peer=names[other["src"]])

    candidates = defaultdict(set)
    byvalue = defaultdict(list)
    for b in banks:
        byvalue[b["value"]].append(b)
    for b in banks:
        if (
            b.get("manual_change")
            or b["id"] in confirmed
            or b.get("self_override") in ("本人", "外部")
            or not b.get("own_name")
            or not b.get("other_last")
            or b.get("bank_summary")
            not in (
                "跨行汇款",
                "跨行转账",
                "他行汇入",
                "转账",
                "转帐",
                "还款",
                "跨行转入",
                "跨行转出",
                "转账汇入",
                "转账存入",
                "转出到他行",
            )
        ):
            continue
        for a in byvalue[b["value"]]:
            if (
                a.get("manual_change")
                or a["id"] in confirmed
                or a.get("self_override") in ("本人", "外部")
                or a["src"] == b["src"]
                or a["kind"] == b["kind"]
                or difference(a, b) > 300
            ):
                continue
            if a.get("card", "")[-4:] != b["other_last"]:
                continue
            if a.get("other_last") and a["other_last"] != b.get("card", "")[-4:]:
                continue
            if a.get("bank_summary", a["cat"]) not in (
                "跨行转入",
                "跨行转出",
                "转账汇入",
                "转账存入",
                "转出到他行",
                "转支",
                "转存",
                "转帐",
                "转账",
                "汇款",
                "还款",
                "信用卡还款",
                "他行汇入",
                "跨行汇款",
                "跨行转账",
            ):
                continue
            same = a.get("own_name") or (
                a.get("recipient_source") and a["recipient_source"] == b.get("bank_peer")
            )
            if not same:
                continue
            candidates[b["id"]].add(a["id"])
            candidates[a["id"]].add(b["id"])
    for aid, ids in candidates.items():
        if len(ids) != 1:
            continue
        bid = next(iter(ids))
        if len(candidates[bid]) != 1 or aid > bid:
            continue
        a, b = index[aid], index[bid]
        pay = any("信用卡" in t.get("card", "") for t in (a, b))
        pair(a, b, "信用卡还款" if pay else "本人互转", "配对")
    for p in items:
        direction = subwallet(p)
        if direction:
            log[p["finger"]] = dict(
                date=p["date"], clock=p["clock"], route=direction, value=p["value"], source=p["source"]
            )
        route = payment_route(p)
        b = stored.get(p.get("target"))
        if not route or (
            b and (b["id"] in confirmed or b.get("manual_change") or b.get("self_override") in ("本人", "外部"))
        ):
            continue
        if not b or b.get("origin") != "bank":
            continue
        if (
            b.get("card") != p.get("acct")
            or difference(b, p) > 300
            or b["id"] in moves
            and moves[b["id"]]["kind"] == "配对"
        ):
            continue
        if b["kind"] != ("收入" if route == "提现" else "支出"):
            continue
        if p["value"] != b["value"] and not stored.get(p["finger"]):
            if p.get("match") != "提现差额":
                continue
            check[b["id"]] = "提现差额待确认"
            continue
        if not b.get("exclude"):
            continue
        check.pop(b["id"], None)
        wallet = stored.get(p["finger"])
        if wallet and (
            wallet["id"] in confirmed
            or wallet.get("manual_change")
            or wallet.get("self_override") in ("本人", "外部")
        ):
            continue
        if wallet and wallet["kind"] != b["kind"] and wallet["value"] == b["value"]:
            pair(b, wallet, "本人互转", "钱包")
        else:
            moves[b["id"]] = dict(kind="单边", label="本人互转", peer=p["source"])
    for t in banks:
        if t.get("own_name") and t["id"] not in moves and t["id"] not in check:
            check[t["id"]] = "同名待核对"
    book["self_moves"] = moves
    book["wallet_log"] = log
    book["self_check"] = check


def active(book, t):
    return book.get("self_moves", {}).get(t.get("id")) if t.get("self_override") != "外部" else None


def internal(book, t):
    return t.get("self_override") == "本人" or bool(active(book, t))


def label(book, t):
    if t.get("self_override") == "本人":
        return "本人互转"
    m = active(book, t)
    if m:
        return m["label"]
    if t["kind"] == "转账":
        return "本人互转"
    return ""


def skip(book, t):
    return t.get("exclude") or internal(book, t)


def drop(book, txid):
    moves = book.get("self_moves", {})
    link = moves.pop(txid, {})
    if link.get("other"):
        moves.pop(link["other"], None)
    book.get("self_check", {}).pop(txid, None)


def pending(book, t):
    return "" if t.get("self_override") or internal(book, t) else book.get("self_check", {}).get(t.get("id"), "")


def manual(book, t):
    return t.get("self_override") == "本人" and (
        not active(book, t) or active(book, t).get("kind") == "手动配对"
    )


def can_change(book, t):
    return (
        t["kind"] in ("收入", "支出")
        and t.get("origin") not in ("adjustment", "card_payment", "valuation")
        and not t.get("wallet_internal")
        and not internal(book, t)
        and t["id"] not in book.get("self_moves", {})
    )


def opposite(a, b):
    return (
        a["date"] == b["date"]
        and a["value"] == b["value"]
        and a["src"] != b["src"]
        and {a["kind"], b["kind"]} == {"收入", "支出"}
    )


def counterpart(book, t):
    hits = [
        b
        for b in book["tx"]
        if opposite(t, b)
        and (can_change(book, b) or (manual(book, b) and not active(book, b)))
        and not b.get("refund")
        and not b.get("exclude")
    ]
    if len(hits) == 1 and not t.get("refund") and not t.get("exclude"):
        return hits[0]


def manual_rows(book, rows, action):
    # Expand both sides only for a confirmed manual pair. Never infer missing ledger entries.
    index = {t["id"]: t for t in book["tx"]}
    if not rows or any(index.get(t["id"]) is not t for t in rows):
        raise ValueError("请先选择流水。")
    chosen = {t["id"]: t for t in rows}
    if action == "restore":
        for t in rows:
            if not manual(book, t):
                raise ValueError("只能恢复手动指定的本人互转。")
            other = (active(book, t) or {}).get("other")
            if other:
                other_tx = index.get(other)
                if (
                    not other_tx
                    or not manual(book, other_tx)
                    or (active(book, other_tx) or {}).get("other") != t["id"]
                ):
                    raise ValueError("配对信息不完整，请先核对两端流水。")
                chosen[other] = other_tx
    elif action in ("own", "pair"):
        if action == "pair" and (len(rows) != 2 or not opposite(*rows)):
            raise ValueError("配对需要同日同额、账户不同的一笔支出和一笔收入。")
        if any(
            not can_change(book, t) and not (action == "pair" and manual(book, t) and not active(book, t))
            for t in rows
        ):
            raise ValueError("请选择未配对的收入或支出。请勿混选余额调整、本人互转或信用卡还款。")
        from recurring import link_ids

        for plan in book.get("fixed", []) + book.get("fixed_income", []) + book.get("loans", []):
            if any(
                not link.get("auto") and any(k in chosen for k in link_ids(link))
                for link in plan.get("paid", {}).values()
            ):
                raise ValueError("所选流水已手动关联固定计划或贷款。请先在对应计划中解除关联。")
    else:
        raise ValueError("未知的归属操作。")
    return list(chosen.values())


def set_manual(book, rows, action):
    entries = manual_rows(book, rows, action)
    names = {a["id"]: a["name"] for a in book["accounts"]}
    for t in entries:
        if action == "restore":
            drop(book, t["id"])
            t["self_override"] = "外部"
        else:
            t["self_override"] = "本人"
        if t.get("analysis_tag", "").strip() == "本人互转":
            t.pop("analysis_tag", None)
    if action == "pair":
        a, b = entries
        for t, other in ((a, b), (b, a)):
            book.setdefault("self_moves", {})[t["id"]] = dict(
                kind="手动配对", label="本人互转", other=other["id"], peer=names[other["src"]]
            )


def history(book, period):
    names = {a["id"]: a["name"] for a in book["accounts"]}
    byid = {t["id"]: t for t in book["tx"]}
    result = []
    for t in book["tx"]:
        m = active(book, t) or {}
        dest = byid.get(m.get("other"))
        if not t["date"].startswith(period) or (dest and t["kind"] == "收入"):
            continue
        reason = pending(book, t)
        category = label(book, t)
        if not category and not reason:
            continue
        src = names[t["src"]]
        peer = names.get(t.get("dst")) or (names[dest["src"]] if dest else m.get("peer"))
        if not peer:
            peer = (
                "微信"
                if "差额" in reason
                else (
                    "尾号 " + t["other_last"]
                    if t.get("other_last")
                    else t.get("recipient") or t.get("bank_peer") or "未指定"
                )
            )
        if t["kind"] == "收入":
            src, peer = peer, src
        status = reason or (
            "手动配对"
            if m.get("kind") == "手动配对"
            else "双边已配对"
            if dest
            else "仅银行侧"
            if m
            else "手动标记"
            if t.get("self_override")
            else "手工转账"
        )
        result.append((t["date"], t.get("clock", ""), category or "待核对", src, peer, t["value"], status, t))
    for p in book.get("wallet_log", {}).values():
        if p["date"].startswith(period):
            src, peer = p["route"].split(" → ")
            result.append((p["date"], p["clock"], "钱包内部", src, peer, p["value"], "合并余额不变", None))
    return sorted(result, key=lambda x: x[:2], reverse=True)
