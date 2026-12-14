"""Portable ledger. Monetary values in integer fen, rate inputs in percent."""

import ownmoves as om
from datetime import date, timedelta
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import os, json, hashlib, tempfile, uuid, math, subprocess, csv, io, calendar
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

TODAY = lambda: date.today().isoformat()


def month(d=None, n=0):
    y, m = map(int, (d or TODAY())[:7].split("-"))
    y, m = divmod(y * 12 + m - 1 + n, 12)
    return f"{y:04d}-{m + 1:02d}"


def gap(start, end):
    return (int(end[:4]) - int(start[:4])) * 12 + int(end[5:7]) - int(start[5:7])


def fen(s):
    try:
        x = Decimal(str(s).replace(",", "").replace("¥", "").replace("￥", "").strip())
        if not x.is_finite() or abs(x) > Decimal("999999999999"):
            raise ValueError()
        return int((x * 100).to_integral_value(rounding=ROUND_HALF_UP))
    except Exception:
        raise ValueError("请填写有效金额（最多 12 位整数）")


def money(x):
    return f"{x / 100:,.2f}"


def uid():
    return uuid.uuid4().hex


CATS = [
    "餐饮",
    "交通",
    "购物",
    "居住",
    "生活用品",
    "娱乐",
    "教育",
    "医疗",
    "旅行",
    "人情",
    "保险",
    "还贷",
    "其他",
    "工资",
    "奖金",
    "投资收益",
]
TYPES = ["现金", "银行卡", "支付钱包", "投资", "房产", "车辆", "其他资产", "信用卡", "其他负债"]


def blank():
    return dict(
        schema=1,
        accounts=[dict(id=uid(), name="现金", kind="现金", opening=0)],
        tx=[],
        loans=[],
        goals=[],
        budgets=[],
        events=[],
        plan=dict(income=0, cost=0, growth=0.0, inflation=2.0, years=5),
        fire=dict(capital=0, saving=0, annual=0, rate=4.0, returns=5.0, inflation=2.0),
    )


def account_entries(d):
    import fixedassets

    yield from d["tx"]
    yield from fixedassets.entries(d)


def balance(d, cut=None):
    b = {a["id"]: a["opening"] for a in d["accounts"]}
    for t in account_entries(d):
        if cut and t["date"] > cut:
            continue
        b[t["src"]] += t["value"] * (1 if t["kind"] == "收入" else -1)
        if t["kind"] == "转账":
            b[t["dst"]] += t["value"]
    return b


def earned(book, t):
    return (
        t["kind"] == "收入" and not t.get("refund") and t.get("origin") != "adjustment" and not om.skip(book, t)
    )


def stats(d, m):
    tx = [t for t in d["tx"] if t["date"][:7] == m and not om.skip(d, t)]
    inc = sum(t["value"] for t in tx if earned(d, t))
    out = sum((-1 if t.get("refund") else 1) * t["value"] for t in tx if t["kind"] == "支出" or t.get("refund"))
    return inc, out


def budgets(d, m):
    import billbudget

    return billbudget.limits(d, m)


def sheet(l, extra=0):
    # Fixed rate, payments rounded to fen, final instalment reconciles the principal.
    p = l["amount"] - extra
    if p <= 0:
        return []
    r = l["rate"] / 1200
    n = l["months"]
    fixed = round(p * r / (-math.expm1(-n * math.log1p(r)))) if r else round(p / n)
    rem = p
    rows = []
    for i in range(n):
        interest = round(rem * r)
        part = round(p * (i + 1) / n) - round(p * i / n) if l["way"] == "等额本金" or not r else fixed - interest
        part = min(rem, max(0, part)) if i < n - 1 else rem
        rem -= part
        rows.append((part + interest, part, interest, rem))
        if rem == 0:
            break
    return rows


def goal(g):
    if "savings_plan" in g:
        from savings import need

        return need(g)
    left = max(0, g["target"] - g["saved"])
    periods = max(0, gap(month(), g["end"]) + 1) if g["end"] >= TODAY() else 0
    return left, periods, math.ceil(left / periods) if periods else left


def assets(d):
    b = balance(d)
    total = sum(max(0, x) for x in b.values())
    owed = sum(max(0, -x) for x in b.values()) + sum(l["amount"] for l in d["loans"])
    liquid = sum(b[a["id"]] for a in d["accounts"] if a["kind"] in TYPES[:3])
    return total, owed, liquid


def predict(d):
    from recurring import expected, loan_payments, expected_income

    p = d["plan"]
    cash = assets(d)[2]
    loans = loan_payments(d)
    import credit

    card_due = credit.scheduled(d)
    bymonth = {}
    for e in d["events"]:
        bymonth[e["month"]] = bymonth.get(e["month"], 0) + e["value"]
    rows = []
    for i in range(p["years"] * 12):
        m = month(None, i + 1)
        inc = round(p["income"] * (1 + p["growth"] / 100) ** (i // 12)) + expected_income(d, m)
        exp = round(p["cost"] * (1 + p["inflation"] / 100) ** (i // 12))
        pay = sum(value for name, value, dt in loans.get(m, [])) + sum(
            value for _, value, _ in card_due.get(m, [])
        )
        once = bymonth.get(m, 0)
        exp += expected(d, m)
        net = inc - exp - pay + once
        cash += net
        rows.append((m, inc, exp, pay, once, net, cash))
    return rows


def freedom(f):
    target = round(f["annual"] * 100 / f["rate"])
    r = ((1 + f["returns"] / 100) / (1 + f["inflation"] / 100)) ** (1 / 12) - 1
    series = [f["capital"]]
    for i in range(1200):
        series.append(round(series[-1] * (1 + r) + f["saving"]))
    hit = next((i for i, x in enumerate(series) if x >= target), None) if target else None
    return target, hit, series


MAGIC = b"EZPF1"


def encode(d, password=""):
    blob = json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()
    if not password:
        return blob
    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = hashlib.scrypt(password.encode(), salt=salt, dklen=32, n=32768, r=8, p=1, maxmem=67108864)
    return MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, blob, MAGIC)


def decode(blob, password=""):
    if blob.startswith(MAGIC):
        key = hashlib.scrypt(password.encode(), salt=blob[5:21], dklen=32, n=32768, r=8, p=1, maxmem=67108864)
        try:
            blob = AESGCM(key).decrypt(blob[21:33], blob[33:], MAGIC)
        except InvalidTag:
            raise ValueError("密码不正确或账本已损坏。")
    d = json.loads(blob)
    if not isinstance(d, dict) or d.get("schema") != 1:
        raise ValueError("不支持的账本版本。")
    import overview

    overview.validate(d)
    for k in ["accounts", "tx", "loans", "goals", "budgets", "events"]:
        if not isinstance(d[k], list) or len({r["id"] for r in d[k]}) != len(d[k]):
            raise ValueError("账本格式有误。")
    if (
        not d["accounts"]
        or not 1 <= d["plan"]["years"] <= 30
        or any(not 1 <= l["months"] <= 600 for l in d["loans"])
    ):
        raise ValueError("参数超出范围。")

    def integer(x):
        if type(x) != int:
            raise ValueError("损坏的金额或期数。")

    def number(x):
        if type(x) not in (int, float) or not math.isfinite(x):
            raise ValueError("参数格式不正确。")

    def checktext(t, k):
        if not isinstance(t[k], str):
            raise ValueError("记录格式不正确。")

    invest = d.get("investments", {})
    if not isinstance(invest, dict):
        raise ValueError("投资计划格式不正确。")
    for period, record in invest.items():
        if (
            len(period) != 7
            or date.fromisoformat(period + "-01").isoformat()[:7] != period
            or not isinstance(record, dict)
        ):
            raise ValueError("投资月份无效。")
        for key in ("target", "paid", "withdrawn", "profit"):
            if key in record:
                integer(record[key])
                if key != "profit" and record[key] < 0:
                    raise ValueError("计划与投入、取出金额不能为负。")
        if "note" in record:
            checktext(record, "note")
    ids = {a["id"] for a in d["accounts"]}
    if len({a["name"] for a in d["accounts"]}) != len(ids):
        raise ValueError("账户名称重复。")
    for a in d["accounts"]:
        checktext(a, "name")
        integer(a["opening"])
        if a["kind"] not in TYPES:
            raise ValueError("账户类型未知。")
    for t in d["tx"]:
        date.fromisoformat(t["date"])
        integer(t["value"])
        checktext(t, "note")
        checktext(t, "cat")
        for key in ("analysis_tag", "recipient", "recipient_source"):
            if key in t:
                checktext(t, key)
        if "recipient_parts" in t:
            parts = t["recipient_parts"]
            if not isinstance(parts, list) or not all(
                isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and type(x[1]) == int and x[1] > 0
                for x in parts
            ):
                raise ValueError("合单对方记录格式错误。")
        if (
            t["kind"] not in ("收入", "支出", "转账")
            or t["src"] not in ids
            or t["value"] <= 0
            or (t["dst"] not in ids if t["kind"] == "转账" else t["dst"] != "")
        ):
            raise ValueError("流水账户或金额不正确。")
    for a in d["loans"]:
        checktext(a, "name")
        integer(a["months"])
        integer(a["amount"])
        number(a["rate"])
        if a["way"] not in ("等额本金", "等额本息") or a["amount"] <= 0 or not 0 <= a["rate"] <= 100:
            raise ValueError("贷款参数无效。")
    for e in d["events"] + d["budgets"]:
        date.fromisoformat(e["month"] + "-01")
    for e in d["events"]:
        checktext(e, "name")
        integer(e["value"])
    for e in d["budgets"]:
        checktext(e, "cat")
        integer(e["warn"])
        integer(e["limit"])
    for g in d["goals"]:
        checktext(g, "name")
        date.fromisoformat(g["end"])
        integer(g["target"])
        integer(g["saved"])
        if "savings_plan" in g:
            from savings import validate as validate_savings

            validate_savings(g)
        if g["target"] <= 0:
            raise ValueError("目标金额不能为零。")
    for area in ("plan", "fire"):
        for k, x in blank()[area].items():
            v = d[area][k]
            if isinstance(x, int):
                integer(v)
            else:
                number(v)
    if d["fire"]["rate"] <= 0 or d["fire"]["returns"] <= -100 or d["fire"]["inflation"] < 0:
        raise ValueError("测算参数无效。")
    for g in d["goals"]:
        goal(g)
    for b in d["budgets"]:
        if b["limit"] <= 0:
            raise ValueError("预算不能为零。")
    from recurring import validate as validate_fixed

    validate_fixed(d)
    import billbudget

    billbudget.validate(d)
    import fixedassets

    fixedassets.validate(d)
    import portfolio

    portfolio.validate(d)
    import credit

    credit.validate(d)
    predict(d)
    freedom(d["fire"])
    return d


def save(path, blob):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def imports(tool, file, mode):
    file = Path(file)
    if file.stat().st_size > 30 * 1024 * 1024:
        raise ValueError("请分批导入 30 MB 以内的文件。")
    if mode == "wx" and file.suffix.lower() == ".xlsx":
        mode = "xlsx"
    if mode == "ez" and file.suffix.lower() == ".tsv":
        mode = "tsv"
    if mode == "csv":
        data = file.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("gb18030")
        rows = []
        for i, r in enumerate(csv.DictReader(io.StringIO(text)), 2):
            try:
                rows.append(
                    dict(
                        date=r["日期"],
                        kind={"收入": 2, "支出": 3, "转账": 4}[r["类型"].strip()],
                        value=fen(r["金额"]),
                        cat=r.get("分类", ""),
                        note=r.get("备注", ""),
                        src="",
                        dst="",
                    )
                )
            except Exception:
                raise ValueError(f"请核对第 {i} 行。表头为 日期,类型,金额,分类,备注，类型填收入或支出。")
    else:
        p = subprocess.run(
            [str(tool), mode, str(file)],
            capture_output=True,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if p.returncode:
            raise ValueError(
                "解析失败，请检查账单来源和文件类型。请使用解压后的原始文件，支付宝 App 与网页版格式不同。"
            )
        rows = json.loads(p.stdout.decode("utf-8").splitlines()[-1])
    return rows


def candidates(d, rows, account, mode):
    seen = {t.get("finger") for t in d["tx"]}
    occ = {}
    good = []
    skip = dups = 0
    for r in rows:
        if r["kind"] not in (2, 3) or r["value"] <= 0 or r.get("currency") not in ("CNY", "", None):
            skip += 1
            continue
        dt = date.fromisoformat(r["date"][:10]).isoformat()
        if dt > TODAY():
            skip += 1
            continue
        s = json.dumps([mode, r], sort_keys=True, ensure_ascii=False)
        occ[s] = occ.get(s, 0) + 1
        f = hashlib.sha256((s + str(occ[s])).encode()).hexdigest()
        if f in seen:
            dups += 1
            continue
        good.append(
            dict(
                id=uid(),
                date=dt,
                kind="收入" if r["kind"] == 2 else "支出",
                value=r["value"],
                cat=r["cat"] or "其他",
                note=r["note"] or "",
                src=account,
                dst="",
                _src=r.get("src", ""),
                clock=r["date"][11:19],
                origin={"xlsx": "wx", "web": "ali"}.get(mode, mode),
                finger=f,
            )
        )
    return good, skip, dups


def demo():
    d = blank()
    d["accounts"] = [
        dict(id=uid(), name=n, kind=k, opening=v * 100)
        for n, k, v in [
            ("日常银行卡", "银行卡", 26800),
            ("微信", "支付钱包", 2600),
            ("指数基金", "投资", 136000),
            ("自住房", "房产", 1300000),
            ("信用卡", "信用卡", -2600),
            ("支付宝", "支付钱包", 1750),
            ("手头现金", "现金", 450),
            ("储蓄卡 · 0008", "银行卡", 9000),
        ]
    ]
    for j in range(-5, 1):
        for day, cat, v in [
            (1, "工资", 16800 + 300 * j),
            (2, "餐饮", 1560 - 45 * j),
            (3, "交通", 690 + 40 * j),
            (5, "购物", 2230 + 120 * j),
            (7, "居住", 1800),
            (9, "娱乐", 460 - 22 * j),
        ]:
            d["tx"].append(
                dict(
                    id=uid(),
                    date=min(month(None, j) + f"-{day:02}", TODAY()),
                    kind="收入" if day == 1 else "支出",
                    cat=cat,
                    value=v * 100,
                    src=d["accounts"][0]["id"],
                    dst="",
                    note="",
                )
            )
    for tx in list(d["tx"]):
        if tx["cat"] == "居住":
            d["tx"].remove(tx)
            for target, value in [
                ("陈先生", 800),
                ("陈先生", 100),
                ("南城建材", 500),
                ("林师傅", 250),
                ("许女士", 150),
            ]:
                d["tx"].append(
                    dict(tx, id=uid(), cat="转账", recipient_source=target, value=value * 100, note="示例转账")
                )
        elif tx["kind"] == "支出":
            tx["recipient_source"] = {
                "餐饮": "河畔小馆",
                "交通": "公共交通",
                "娱乐": "星光影院",
                "购物": "社区超市",
            }.get(tx["cat"], "")
    for idx, amount in [(1, 1000), (4, 1860), (2, 400)]:
        d["tx"].append(
            dict(
                id=uid(),
                date=TODAY(),
                kind="转账",
                cat="转账",
                value=amount * 100,
                src=d["accounts"][0]["id"],
                dst=d["accounts"][idx]["id"],
                note={1: "钱包转入", 4: "信用卡还款", 2: "投资转入"}[idx],
            )
        )
    for cat, v in [("全部支出", 8000), ("餐饮", 1800), ("购物", 2000), ("交通", 1200)]:
        d["budgets"].append(dict(id=uid(), month=month(), cat=cat, limit=v * 100, warn=80))
    d["loans"] = [dict(id=uid(), name="住房贷款", amount=48200000, rate=3.1, months=180, way="等额本息")]
    for n, a, b, i in [("应急储备", 60000, 46000, 6), ("旅行基金", 20000, 7800, 8)]:
        d["goals"].append(dict(id=uid(), name=n, target=a * 100, saved=b * 100, end=month(None, i) + "-28"))
    d["investments"] = {}
    for j, profit in enumerate([96, -55, 140, 66, -38, 23, 110, -86, 75, 145, -65, 122], 1):
        m = month()[:4] + f"-{j:02}"
        entry = d["investments"][m] = dict(target=100000)
        if m <= month():
            entry.update(paid=100000 if j % 3 else 80000, profit=profit * 100)
    from recurring import INCLUDE

    d["fixed"] = [
        dict(
            id=uid(),
            name=name,
            cat=cat,
            value=value,
            first=month()[:4] + start,
            cycle=cycle,
            count=count,
            forecast=INCLUDE,
            paid={},
        )
        for name, cat, value, start, cycle, count in [
            ("车贷", "还贷", 280000, "-01-15", "每月", 36),
            ("车位费", "交通", 35000, "-01-05", "每月", 0),
            ("汽车保险", "保险", 350000, "-12-25", "每年", 0),
        ]
    ]
    d["events"] = [dict(id=uid(), name="车辆保养", month=month(None, 3), value=-80000)]
    set_targets(d, month()[:4] + "-01", month()[:4] + "-12", 100000)
    set_targets(d, str(int(month()[:4]) + 1) + "-01", str(int(month()[:4]) + 1) + "-12", 100000)
    d["holdings"] = [
        dict(
            id=uid(),
            name=name,
            code="",
            platform=platform,
            account=account,
            units=units,
            price=price,
            cost=cost,
            market=market,
            asof=TODAY(),
            type=kind,
            note="虚拟持仓示例",
        )
        for name, platform, account, kind, units, price, cost, market in [
            ("宽基指数基金", "支付宝", "长期投资", "基金", "10000", "1.2785", 1120000, 1278500),
            ("短债基金", "微信理财通", "备用金", "基金", "5000", "1.0240", 500000, 512000),
            ("行业指数 ETF", "示例证券", "证券账户", "ETF", "8000", "0.9600", 820000, 768000),
        ]
    ]
    d["plan"].update(income=1680000, cost=700000, growth=3.0)
    d["fire"].update(capital=18000000, saving=500000, annual=8400000)
    import fixedassets as fa

    home = next(i for i, a in enumerate(d["accounts"]) if a["kind"] == "房产")
    d["accounts"][home] = fa.updated(
        d,
        d["accounts"][home],
        name="自住房",
        label="房产",
        cost=115000000,
        value=130000000,
        acquired=month(None, -60) + "-01",
        day=month(None, -6) + "-01",
        loan_id=d["loans"][0]["id"],
        note="示例房产",
    )
    car = fa.updated(
        d,
        None,
        name="家庭用车",
        label="车辆",
        cost=16500000,
        value=15200000,
        acquired=month(None, -16) + "-01",
        day=month(None, -12) + "-01",
        loan_id="",
        note="示例车辆",
    )
    d["accounts"].append(car)
    d["accounts"][-1] = fa.valuation(d, car, 12800000, TODAY(), "二手车参考价")
    # Demo-only credit data is already covered by the sample's monthly plan.
    d["accounts"][4]["credit"] = dict(
        limit=3000000,
        cut=5,
        due=25,
        included=True,
        plans=[
            dict(
                id=uid(),
                name="电脑分期",
                amount=360000,
                count=12,
                paid=3,
                fee=900,
                start=month(None, -3),
                day=25,
            )
        ],
    )
    return d


def review_matches(book, incoming, mode):
    """Match across sources without silently deleting or merging ambiguous records."""
    import re
    from collections import Counter, defaultdict

    direction = {"wx": ("微信", "财付通", "Wechat", "WeChat"), "ali": ("支付宝", "Alipay")}
    bykey = defaultdict(list)

    def clock(t):
        m = re.match(r"^(\d\d):(\d\d):(\d\d)", t.get("clock") or t.get("note", ""))
        return 3600 * int(m[1]) + 60 * int(m[2]) + int(m[3]) if m else None

    def key(t):
        return t["date"], t["kind"], t["value"]

    for t in book["tx"]:
        bykey[key(t)].append(t)
    result = []
    for item in incoming:
        same = bykey[key(item)]
        matches = []
        for prior in same:
            bank, other = (item, prior) if mode == "bank" else (prior, item)
            if bank.get("origin") != "bank" or other.get("origin") not in direction:
                continue
            if not any(x in (bank["cat"] + " " + bank["note"]) for x in direction[other["origin"]]):
                continue
            a, b = clock(prior), clock(item)
            if a is not None and b is not None and abs(a - b) <= 120:
                matches.append(prior["id"])
        result.append((same, matches))
    hits = Counter(i for _, m in result for i in m)
    return [
        ("疑似跨平台", True) if len(m) == 1 and hits[m[0]] == 1 else ("同日同额", False) if same else ("", False)
        for same, m in result
    ]


def investment_year(book, year):
    entries = book.get("investments", {})
    rows = [(f"{year}-{i:02}", entries.get(f"{year}-{i:02}", {})) for i in range(1, 13)]
    totals = {k: sum(r.get(k, 0) for _, r in rows) for k in ("target", "paid", "withdrawn", "profit")}
    totals["months"] = sum("profit" in r for _, r in rows)
    totals["paid_months"] = sum("paid" in r for _, r in rows)
    totals["net"] = totals["paid"] - totals["withdrawn"]
    return rows, totals


def set_targets(book, start, end, value, overwrite=False):
    if start[:4] != end[:4] or start > end or value < 0:
        raise ValueError("请检查起止月份和计划金额。")
    entries = book.setdefault("investments", {})
    for i in range(gap(start, end) + 1):
        item = entries.setdefault(month(start, i), {})
        if overwrite or "target" not in item:
            item["target"] = value


def set_investment(book, period, record):
    entries = book.setdefault("investments", {})
    if record:
        entries[period] = record
    else:
        entries.pop(period, None)


def account_locations(book, period):
    """Reconcile monthly income minus expenses with changes in available balances."""
    first = date.fromisoformat(period + "-01")
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1]).isoformat()
    before = balance(book, (first - timedelta(days=1)).isoformat())
    entries = {}
    for account in book["accounts"]:
        aid = account["id"]
        entries[aid] = dict(
            id=aid,
            name=account["name"],
            kind=account["kind"],
            start=before[aid],
            end=before[aid],
            net=0,
            other=0,
            liquid=account["kind"] in TYPES[:3],
            tx=[],
        )
    for t in account_entries(book):
        if t["date"][:7] != period:
            continue
        transfer = t["kind"] == "转账"
        if transfer and t["src"] == t["dst"]:
            entries[t["src"]]["tx"].append((t, 0))
            continue
        legs = [(t["src"], t["value"] if t["kind"] == "收入" else -t["value"])]
        if transfer:
            legs.append((t["dst"], t["value"]))
        for aid, change in legs:
            r = entries[aid]
            r["end"] += change
            r["other" if transfer or om.skip(book, t) else "net"] += change
            r["tx"].append((t, change))
    rows = sorted(entries.values(), key=lambda r: (not r["liquid"], -r["end"], r["name"]))
    liquid = [r for r in rows if r["liquid"]]
    net = sum(r["net"] for r in rows)
    start = sum(r["start"] for r in liquid)
    end = sum(r["end"] for r in liquid)
    positive = sum(max(0, r["end"]) for r in liquid)
    if positive:
        weights = [(r, divmod(r["end"] * 1000, positive)) for r in liquid if r["end"] > 0]
        rest = 1000 - sum(part[0] for _, part in weights)
        for i, (r, (whole, _)) in enumerate(sorted(weights, key=lambda item: -item[1][1])):
            r["share"] = whole + int(i < rest)
    return dict(
        rows=rows,
        start=start,
        end=end,
        positive=positive,
        last=min(last, TODAY()) if period == month() else last,
        net=net,
        change=end - start,
        gap=end - start - net,
    )


WALLET_NAMES = {
    "微信": ("微信", "微信零钱", "零钱通", "微信零钱通", "微信钱包", "微信（钱包）"),
    "支付宝": ("支付宝", "支付宝余额", "余额宝", "支付宝余额宝", "支付宝（钱包）"),
}


def wallet_group(name):
    return next((group for group, aliases in WALLET_NAMES.items() if name in aliases), "")


def wallet_title(accounts, name):
    group = wallet_group(name)
    if not group:
        return name
    if any(a["name"] == group and a["kind"] != "支付钱包" for a in accounts):
        group += "（钱包）"
        if any(a["name"] == group and a["kind"] != "支付钱包" for a in accounts):
            raise ValueError("钱包名称被其他类型账户占用，请先修改同名账户。")
    return group


def merge_wallets(book):
    """Normalize legacy wallet accounts in a newly read book, retaining transaction IDs and original labels."""
    accounts = book["accounts"]
    remap = {}
    removed = set()
    for group, names in WALLET_NAMES.items():
        parts = [a for a in accounts if a["kind"] == "支付钱包" and a["name"] in names]
        if not parts:
            continue
        title = wallet_title(accounts, group)
        target = next((a for a in parts if a["name"] == title), parts[0])
        for a in parts:
            if a["name"] != title or a is not target:
                remap[a["id"]] = (target["id"], a["name"])
            if a is not target:
                target["opening"] += a["opening"]
                removed.add(a["id"])
        target["name"] = title
    if not remap:
        return book
    book["accounts"] = [a for a in accounts if a["id"] not in removed]
    for t in book["tx"]:
        for field, key in (("src", "wallet_from"), ("dst", "wallet_to")):
            if t[field] in remap:
                t[field], t[key] = remap[t[field]]
        if t["kind"] == "转账" and t["src"] == t["dst"]:
            t["wallet_internal"] = True
    return book


def wallet_note(t):
    origins = " → ".join(v for v in (t.get("wallet_from"), t.get("wallet_to")) if v)
    note = t.get("note", "")
    peer = t.get("bank_peer")
    if peer and peer not in note:
        note += " · " + peer
    return ("【" + origins + "】 " if origins else "") + note


def adjustment_target(text):
    import re

    s = text.strip().replace("−", "-").replace("－", "-").replace("，", ",")
    if not re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?", s):
        raise ValueError("请输入实际余额，最多两位小数。清零请填 0。")
    return fen(s)


def balance_adjustment(book, aid, target, note=""):
    """Return a balance-only journal entry; the caller decides when to save."""
    before = balance(book)[aid]
    if type(target) != int or abs(target) > 99999999999900:
        raise ValueError("请核对实际余额。")
    diff = target - before
    if not diff:
        return None
    return dict(
        id=uid(),
        src=aid,
        dst="",
        date=TODAY(),
        kind="收入" if diff > 0 else "支出",
        value=abs(diff),
        cat="余额调整",
        exclude=True,
        origin="adjustment",
        old_balance=before,
        new_balance=target,
        note=f"{money(before)} → {money(target)}" + (" · " + note.strip() if note.strip() else ""),
    )
