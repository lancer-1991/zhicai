"""Personal real property and equipment. An asset is an existing ledger account, never a second balance."""

from datetime import date
from collections import Counter

KINDS = ("房产", "车辆", "车位", "设备", "其他固定资产")
MAX = 99999999999900


def kind(account):
    meta = account.get("asset")
    if meta is not None:
        return meta["type"]
    if account["kind"] in KINDS[:2]:
        return account["kind"]
    return ""


def account_type(label):
    return label if label in KINDS[:2] else "其他资产"


def entries(book):
    """Non-cash adjustments stay with the asset and never become income or spending."""
    for account in book["accounts"]:
        for mark in account.get("asset", {}).get("marks", []):
            diff = mark["value"] - mark["before"]
            if not diff:
                continue
            yield dict(
                date=mark["date"],
                src=account["id"],
                dst="",
                kind="收入" if diff > 0 else "支出",
                value=abs(diff),
                origin="valuation",
                exclude=True,
                cat="固定资产估值",
                note=mark["note"],
            )


def _day(s):
    try:
        return isinstance(s, str) and date.fromisoformat(s).isoformat() == s
    except ValueError:
        return False


def check(account):
    a = account["asset"]

    def valid_amount(v):
        return type(v) is int and 0 <= v <= MAX

    if (
        not isinstance(a, dict)
        or a.get("type") not in KINDS
        or account_type(a["type"]) != account["kind"]
        or not isinstance(a.get("note"), str)
        or not isinstance(a.get("loan_id"), str)
        or not (a.get("cost") is None or valid_amount(a["cost"]))
        or not isinstance(a.get("marks"), list)
        or not a["marks"]
    ):
        raise ValueError("固定资产资料或金额无效。")
    prev = a.get("acquired")
    if prev != "" and not _day(prev):
        raise ValueError("购入日期请按年-月-日填写，例如 2024-06-15。")
    for v in a["marks"]:
        if (
            not isinstance(v, dict)
            or not _day(v.get("date"))
            or not valid_amount(v.get("value"))
            or type(v.get("before")) is not int
            or not isinstance(v.get("note"), str)
        ):
            raise ValueError("估值日期或金额无效。")
        if v["date"] < prev:
            raise ValueError("估值日期不能早于购入日期或上一次估值。")
        prev = v["date"]


def validate(book):
    loans = {l["id"] for l in book["loans"]}
    for account in book["accounts"]:
        if "asset" not in account:
            continue
        check(account)
        key = account["asset"]["loan_id"]
        if key:
            if key not in loans:
                raise ValueError("固定资产关联的贷款不存在或已被其他资产关联。")
            loans.remove(key)


def unlink(book, loan_id):
    for a in book["accounts"]:
        if a.get("asset", {}).get("loan_id") == loan_id:
            a["asset"]["loan_id"] = ""


def updated(book, old, *, name, label, cost, value, acquired, day, loan_id, note, reason="", record=False):
    """Prepare an atomic account replacement. Dates refer to the value, not cash settlement."""
    from engine import balance, uid, TODAY

    if old is not None and (
        not any(a is old for a in book["accounts"]) or old["kind"] not in ("房产", "车辆", "其他资产")
    ):
        raise ValueError("请重新选择房产、车辆或其他资产账户。")
    name = name.strip()
    if not name or any(
        a is not old and a["name"].strip().casefold() == name.casefold() for a in book["accounts"]
    ):
        raise ValueError("请输入唯一的资产名称。已有资产请在清单中编辑。")
    if not _day(day) or day > TODAY():
        raise ValueError("估值日期不能晚于今天。")
    if type(value) is not int or not 0 <= value <= MAX:
        raise ValueError("当前估值应为非负金额。")
    account = dict(old) if old else dict(id=uid(), opening=0)
    before = balance(book)[account["id"]] if old else 0
    marks = list(account.get("asset", {}).get("marks", []))
    if not marks or before != value or record:
        last = max((t["date"] for t in book["tx"] if account["id"] in (t["src"], t["dst"])), default="")
        if day < last:
            raise ValueError("请用最近一次账户变动当日或之后的日期核对当前估值。")
        marks.append(
            dict(
                date=day,
                before=before,
                value=value,
                note=reason.strip() or ("更新估值" if marks else "首次登记"),
            )
        )
    account.update(
        name=name,
        kind=account_type(label),
        asset=dict(type=label, acquired=acquired, cost=cost, note=note.strip(), loan_id=loan_id, marks=marks),
    )
    validate(dict(book, accounts=[a for a in book["accounts"] if a is not old] + [account]))
    return account


def summary(book):
    from engine import balance

    b = balance(book)
    loans = {l["id"]: l for l in book["loans"]}
    rows = []
    groups = Counter()
    for a in book["accounts"]:
        label = kind(a)
        if not label:
            continue
        v = b[a["id"]]
        meta = a.get("asset", {})
        cost = meta.get("cost")
        loan = loans.get(meta.get("loan_id"))
        debt = loan["amount"] if loan else 0
        groups[label] += v
        rows.append(
            dict(
                account=a,
                label=label,
                name=a["name"],
                value=v,
                cost=cost,
                change=v - cost if cost is not None else None,
                loan=loan,
                debt=debt,
                equity=v - debt,
                marks=meta.get("marks", []),
            )
        )
    total = sum(r["value"] for r in rows)
    debt = sum(r["debt"] for r in rows)
    known = [r for r in rows if r["cost"] is not None]
    return dict(
        rows=sorted(rows, key=lambda r: (-r["value"], r["name"])),
        groups=groups,
        total=total,
        debt=debt,
        equity=total - debt,
        cost=sum(r["cost"] for r in known),
        change=sum(r["change"] for r in known),
        known=len(known),
    )


def valuation(book, old, value, day, note=""):
    meta = old.get("asset", {})
    return updated(
        book,
        old,
        name=old["name"],
        label=kind(old),
        cost=meta.get("cost"),
        value=value,
        acquired=meta.get("acquired", ""),
        day=day,
        loan_id=meta.get("loan_id", ""),
        note=meta.get("note", ""),
        reason=note,
        record=True,
    )
