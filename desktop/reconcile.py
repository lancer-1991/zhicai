"""智财 1.3 本地对账。所有比较均使用分，时间为账单上记录的本地时间。"""

from collections import Counter, defaultdict
from breakdown import source_info
from datetime import datetime, date, timedelta
from pathlib import Path
from itertools import groupby
from hashlib import sha256
import csv, io, re, zipfile, xml.etree.ElementTree as ET, copy
from engine import fen, money, uid, balance, wallet_title, wallet_group, merge_wallets


def digest(*parts):
    return sha256("|".join(map(str, parts)).encode("utf8")).hexdigest()


def clean(s):
    return re.sub(r"\d{7,}", "••••", s.strip().replace("\n", " "))[:130]


def dt(t):
    return datetime.fromisoformat(t["date"] + " " + (t.get("clock") or "00:00:00"))


def delta(a, b):
    return int((dt(b) - dt(a)).total_seconds())


def xlsx_rows(path):
    # Read cached values only. No formula evaluation, macros or external references.
    with zipfile.ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) > 100 * 1024**2:
            raise ValueError("表格过大，请分段导出。")

        def xml(n):
            buf = z.read(n)
            if b"<!DOCTYPE" in buf or b"<!ENTITY" in buf:
                raise ValueError("不支持此文档结构。")
            return ET.fromstring(buf)

        def text(e):
            return "".join(x.text or "" for x in e.findall(".//{*}t"))

        ss = [text(x) for x in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        for r in xml("xl/worksheets/sheet1.xml").findall(".//{*}row"):
            cells = [""] * 24
            for c in r.findall("{*}c"):
                col = re.sub("[0-9]", "", c.get("r", ""))
                if len(col) != 1 or not "A" <= col <= "X":
                    continue
                v = c.findtext("{*}v", "") or ""
                if c.get("t") == "s":
                    v = ss[int(v)]
                if c.get("t") == "inlineStr":
                    v = text(c)
                cells[ord(col) - 65] = v.strip()
            yield int(r.get("r")), cells


def csv_rows(path):
    data = path.read_bytes()
    try:
        s = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = data.decode("gb18030")
    for n, row in enumerate(csv.reader(io.StringIO(s)), 1):
        yield n, [x.strip() for x in row]


def card_name(method):
    m = re.search(
        r"(工商银行|农业银行|中国银行|[\u4e00-\u9fff]{2,9}银行)(储蓄卡|借记卡|信用卡|贷记卡)?[(（](\d{4})[)）]",
        method,
    )
    if not m:
        return ""
    bank, typ, last = m.groups()
    bank = {
        "中国工商银行": "工商银行",
        "中国农业银行": "农业银行",
        "中国建设银行": "建设银行",
        "中国民生银行": "民生银行",
        "上海浦东发展银行": "浦发银行",
        "浦东发展银行": "浦发银行",
        "深圳前海微众银行": "微众银行",
        "浙江网商银行": "网商银行",
    }.get(bank, bank)
    return (
        {"工商银行": "工行", "农业银行": "农行", "中国银行": "中行"}.get(bank, bank)
        + ("信用卡" if typ in ("信用卡", "贷记卡") else "借记卡")
        + " · "
        + last
    )


def payments(path, expected=""):
    path = Path(path)
    if path.stat().st_size > 30 * 1024 * 1024:
        raise ValueError("请分段导出支付账单。")
    rows = xlsx_rows(path) if path.suffix.lower() == ".xlsx" else csv_rows(path)
    declared = None
    for n, h in rows:
        total = re.search(r"共\s*(\d+)\s*笔记录", " ".join(h))
        if total:
            declared = int(total[1])
        if "交易时间" in h and "收/支" in h:
            break
    else:
        raise ValueError("没有找到支付账单表头，请选择原始微信 XLSX / CSV 或支付宝 App CSV。")
    wx = "支付方式" in h and "交易类型" in h
    source = "微信" if wx else "支付宝"
    if expected and expected != source:
        raise ValueError("检测到" + source + "格式，请核对文件来源。")
    fields = [
        "交易时间",
        "交易类型" if wx else "交易分类",
        "交易对方",
        "商品" if wx else "商品说明",
        "收/支",
        "金额(元)" if wx else "金额",
        "支付方式" if wx else "收/付款方式",
        "当前状态" if wx else "交易状态",
        "交易单号" if wx else "交易订单号",
    ]
    h = [s.replace("（", "(").replace("）", ")") for s in h]
    if not all(k in h for k in fields):
        raise ValueError(source + "账单缺少必要列，请用原始导出文件。")
    indices = [h.index(k) for k in fields]
    result = []
    oc = Counter()
    for row, data in rows:
        if not any(data):
            continue
        try:
            stamp, cat, peer, desc, k, amt, method, status, order = [data[i].strip() for i in indices]
            if stamp.replace(".", "", 1).isdigit() and len(stamp.split(".")[0]) == 5:
                when = datetime(1899, 12, 30) + timedelta(seconds=round(float(stamp) * 86400))
            else:
                when = datetime.fromisoformat(stamp.replace("/", "-"))
            val = fen(amt)
            if val < 0 or k not in ("收入", "支出", "/", "不计收支", "中性", "不计收支交易"):
                raise ValueError()
        except Exception:
            raise ValueError(f"{source}第 {row} 行无法解析，已取消本文件，未跳过明细。") from None
        refund = ("退款" in cat or status == "退款成功" or "退费" in cat) and k != "支出"
        neutral = k not in ("收入", "支出")
        direction = (
            k
            if not neutral
            else (
                "收入"
                if refund or "提现" in cat or "放款" in status
                else "支出"
                if "还款" in status or "充值" in cat
                else ""
            )
        )
        special = (
            "退款"
            if refund
            else "提现"
            if neutral and "提现" in cat
            else "充值"
            if neutral and "充值" in cat
            else "组合还款"
            if "还款" in status and "余额宝" in method and card_name(method)
            else "还款"
            if "还款" in status
            else "中性"
            if neutral
            else "正常"
        )
        if "失败" in status or "关闭" in status or val == 0:
            special = "未完成"
        acct = card_name(method)
        fallback = "微信零钱" if wx else "支付宝余额"
        wallet = method.split("&")[0]
        if wallet in ("零钱通", "余额宝", "花呗", "浙商银行信用购"):
            fallback = wallet
        elif wallet == "零钱":
            fallback = "微信零钱"
        elif "零钱通" in cat and neutral:
            fallback = "零钱通"
        when = when.replace(microsecond=0)
        sig = digest("pay-v2", source, order or (peer + desc), when, k, val)
        oc[sig] += 1
        result.append(
            dict(
                source=source,
                row=row,
                date=when.date().isoformat(),
                clock=when.strftime("%H:%M:%S"),
                value=val,
                kind=direction,
                raw=k,
                acct=acct,
                account=acct or fallback,
                cat=clean(cat),
                peer=clean(peer),
                detail=clean(desc),
                method=clean(method),
                status=clean(status),
                order=digest(source, order.split("_")[0]) if order else "",
                finger=digest(sig, oc[sig]),
                special=special,
            )
        )
    if declared is not None and declared != len(result):
        raise ValueError(f"文件写明 {declared} 条，实际读取 {len(result)} 条。请检查原文件。")
    if not result:
        raise ValueError("账单中没有记录。")
    return result


def statement(info):
    name = info["bank"] + info["kind"] + " · " + info["last"]
    rows = []
    for r in info["rows"]:
        rows.append(
            dict(
                r,
                account=name,
                acct=name,
                source="银行",
                kind="支出" if r["amount"] < 0 else "收入",
                value=abs(r["amount"]),
            )
        )
    return rows


def period(info, pages):
    if info.get("period"):
        return list(info["period"])
    text = "".join(s for y, words in pages[0][1][:6] for _, _, s in words)
    dates = re.search(r"起止日期:(\d{4}-?\d\d-?\d\d)[—至-](\d{4}-?\d\d-?\d\d)", text)
    if dates:
        return [datetime.strptime(s.replace("-", ""), "%Y%m%d").date().isoformat() for s in dates.groups()]
    return [info["rows"][0]["date"], info["rows"][-1]["date"]] if info["rows"] else []


def bank_from_ledger(d):
    names = {a["id"]: a["name"] for a in d["accounts"]}
    entries = []
    for t in d["tx"]:
        if t.get("origin") != "bank" or t["kind"] == "转账":
            continue
        name = t.get("card") or names[t["src"]]
        clock = t.get("clock") or (t["note"][:8] if re.match(r"\d\d:\d\d:\d\d", t["note"]) else "")
        entries.append(
            dict(t, acct=name, account=name, clock=clock, source="银行", old=t["id"], page=t.get("page", "—"))
        )
    return entries


def link_refunds(items):
    by_order = defaultdict(list)
    by_peer = defaultdict(list)
    for p in items:
        if p["raw"] == "支出":
            if p["order"]:
                by_order[p["order"]].append(p)
            by_peer[p["source"], p["peer"]].append(p)
    used = Counter()
    for r in sorted(items, key=dt):
        if r["special"] != "退款":
            continue

        def possible(p):
            return dt(p) <= dt(r) and p["value"] - used[p["finger"]] >= r["value"]

        hits = [p for p in by_order[r["order"]] if possible(p)]
        method = "订单号"
        if not hits:
            method = "商户及退款状态"
            hits = [
                p
                for p in by_peer[r["source"], r["peer"]]
                if possible(p)
                and 0 <= delta(p, r) <= 90 * 86400
                and "退" in p["status"]
                and (p["value"] == r["value"] or money(r["value"]).replace(",", "") in p["status"])
            ]
        if len(hits) == 1:
            p = hits[0]
            used[p["finger"]] += r["value"]
            r.update(
                original=p["finger"],
                reference=f"{method} · 原交易 {p['date']} 第 {p['row']} 行",
                origcat=p["cat"],
            )
            p.setdefault("returns", []).append(r["finger"])


def reconcile(banks, items, ranges):
    """Return one bank allocation per payment group. Never use one debit twice."""
    by = defaultdict(list)
    for b in banks:
        if b["clock"]:
            by[b["acct"], b["date"]].append(b)
    for p in items:
        p["match"] = ""
        p["why"] = ""
        p["target"] = ""
        if p.get("acct"):
            p["near"] = [
                b
                for b in by[p["acct"], p["date"]]
                if abs(delta(p, b)) <= 120 and p["kind"] == b["kind"] and p["special"] != "未完成"
            ]
        else:
            p["near"] = []
    used = set()

    def bind(group, b, tag, reason):
        assert b["finger"] not in used
        used.add(b["finger"])
        for p in group:
            p.update(match=tag, why=reason + f" · 时间差 {delta(p, b):+d} 秒", target=b["finger"])
        b["links"] = [p["finger"] for p in group]

    candidates = {p["finger"]: [b for b in p["near"] if b["value"] == p["value"]] for p in items}
    for p in items:
        if p.get("source") == "微信" and p["special"] == "充值" and p.get("acct", "").startswith("中行借记卡"):
            exact = [
                b
                for b in candidates[p["finger"]]
                if delta(p, b) == 0
                and (p["finger"] in b.get("matched", []) or ("财付通" in b["note"] and "充值" in b["note"]))
            ]
            if len(exact) == 1:
                candidates[p["finger"]] = exact
    use = Counter(b["finger"] for matches in candidates.values() for b in matches)
    for p in items:
        hits = candidates[p["finger"]]
        if len(hits) == 1 and use[hits[0]["finger"]] == 1:
            bind([p], hits[0], "逐笔匹配", "卡尾号、金额及时间相符")
    # No timestamp in mail: require one-to-one match, bank/card, day, amount and explicit platform.
    mail_hits = {}
    for p in items:
        if p["match"] or p["special"] != "正常" or not p.get("acct") or candidates[p["finger"]]:
            continue
        tags = ("财付通", "微信") if p["source"] == "微信" else ("支付宝",)
        mail_hits[p["finger"]] = [
            b
            for b in banks
            if b.get("email_card")
            and not b.get("possible_copy")
            and b["finger"] not in used
            and b["acct"] == p["acct"]
            and b["date"] == p["date"]
            and b["kind"] == p["kind"]
            and b["value"] == p["value"]
            and any(t in b["note"] for t in tags)
            and not any(t in b["note"] for t in (("支付宝",) if p["source"] == "微信" else ("财付通", "微信")))
        ]
    usage = Counter(b["finger"] for group in mail_hits.values() for b in group)
    for p in items:
        matches = mail_hits.get(p["finger"], [])
        if len(matches) == 1 and usage[matches[0]["finger"]] == 1:
            b = matches[0]
            used.add(b["finger"])
            p.update(
                match="邮件匹配", why="同卡同日、金额方向与支付渠道唯一对应，邮件无具体时间", target=b["finger"]
            )
            b["links"] = [p["finger"]]
    # Same amount, multiple occurrences: split into connected groups and compare in sequence.
    groups = defaultdict(list)
    for p in items:
        if not p["match"] and candidates[p["finger"]]:
            groups[p["acct"], p["date"], p["kind"], p["value"]].append(p)
    for group in groups.values():
        bs = sorted({b["finger"]: b for p in group for b in candidates[p["finger"]]}.values(), key=dt)
        ps = sorted(group, key=dt)
        if len(ps) == len(bs) and all(
            b["finger"] not in used and b in candidates[p["finger"]] for p, b in zip(ps, bs)
        ):
            for p, b in zip(ps, bs):
                bind([p], b, "同额多笔", "同额交易按时间排序，需复核")
    combined = defaultdict(list)
    for p in items:
        if p["acct"] and p["kind"] == "支出" and not p["match"] and p["special"] == "正常":
            combined[p["acct"], p["source"], dt(p)].append(p)
    for g in combined.values():
        if len(g) < 2:
            continue
        total = sum(p["value"] for p in g)
        hits = [b for b in g[0]["near"] if b["finger"] not in used and b["value"] == total]
        if len(hits) == 1:
            bind(g, hits[0], "合单扣款", f"同秒 {len(g)} 条合计 ¥{money(total)}")
    for p in items:
        if p["match"]:
            continue
        if p["special"] in ("提现", "组合还款"):
            bs = [
                b
                for b in p["near"]
                if b["finger"] not in used and abs(delta(p, b)) <= 10 and 0 < b["value"] < p["value"]
            ]
            if len(bs) == 1:
                b = bs[0]
                diff = p["value"] - b["value"]
                if p["special"] == "组合还款" or diff <= max(100, p["value"] * 0.005):
                    tag = "组合还款" if p["special"] == "组合还款" else "提现差额"
                    p["diff"] = diff
                    bind(
                        [p],
                        b,
                        tag,
                        ("余额宝分摊待核实" if tag == "组合还款" else "疑似手续费") + " ¥" + money(diff),
                    )
    for p in items:
        # A closed order or a neutral investment can be a clue, never a confirmed payment.
        if p.get("acct") and (p["special"] == "未完成" or not p["kind"]):
            hits = [
                b
                for b in by[p["acct"], p["date"]]
                if b["finger"] not in used
                and p["value"] == b["value"]
                and abs(delta(p, b)) <= 120
                and (not p["kind"] or p["kind"] == b["kind"])
            ]
            if len(hits) == 1:
                closed = p["special"] == "未完成"
                bind(
                    [p],
                    hits[0],
                    "关闭后扣款" if closed else "方向待核",
                    "订单未完成，需核实同额银行流水" if closed else "平台未标方向，请核实资金用途",
                )
        p.pop("near", None)
        if not p["match"]:
            if p["special"] == "未完成":
                p.update(match="未完成", why="交易关闭、失败或金额为零")
            elif not p["acct"]:
                p.update(match="平台独立", why="未标明银行卡扣款")
            elif p["acct"] not in ranges:
                p.update(match="缺少账单", why="未提供该卡银行明细")
            elif not any(a <= p["date"] <= z for a, z in ranges[p["acct"]]):
                p.update(match="账期之外", why="日期超出已提供银行清单")
            else:
                p.update(match="待核对", why="当前账期内无唯一对应，或已筛选部分银行记录")
    link_refunds(items)
    repay = defaultdict(list)
    for c in banks:
        if (
            "信用卡" in c["acct"]
            and c["kind"] == "收入"
            and c["cat"] in ("还款", "转帐", "转账", "信用卡还款")
            and (c["clock"] or c.get("email_card"))
            and not c.get("possible_copy")
        ):
            hits = [
                b
                for b in banks
                if b["kind"] == "支出"
                and "信用卡" not in b["acct"]
                and b["value"] == c["value"]
                and not b.get("possible_copy")
                and (
                    (b["clock"] and c["clock"] and abs(delta(c, b)) <= 120)
                    or (c.get("email_card") and b["date"] == c["date"] and "还款" in b["cat"])
                )
                and b["finger"] not in used
                and any(x in b["cat"] for x in ("转", "还款"))
            ]
            if len(hits) == 1:
                repay[hits[0]["finger"]].append((hits[0], c))
    for g in repay.values():
        if len(g) == 1:
            b, c = g[0]
            b["repay"] = c["finger"]
            c["repay"] = b["finger"]


EXACT = ("逐笔匹配", "同额多笔", "合单扣款", "邮件匹配")
DIFF = ("提现差额", "组合还款")


def fullkey(t):
    return t["date"], t.get("clock", ""), t["kind"], t["value"]


def pretty(t):
    return f"{t['date']} {t.get('clock', '')}  {t.get('kind') or '中性'} ¥{money(t['value'])}  {t['cat']}"


class Session:
    """Build a non-persistent proposal. Only materialize entries after explicit confirmation."""

    def __init__(self, book, docs=(), pays=()):
        self.book = book
        import engine

        self.basehash = sha256(engine.encode(book)).digest()
        self.account_names = {a["name"]: a for a in book["accounts"]}
        self.ranges = defaultdict(list, copy.deepcopy(book.get("ranges", {})))
        self.openings = {}
        self.bank_details = {}
        self.repeat = 0
        self.zeros = 0
        self.rawbank = 0
        self.mail_count = sum(bool(info.get("email_card")) for info, _ in docs)
        self.mail_bills = {}
        ignored = sum(info.get("ignored", 0) for info, _ in docs)
        self.mail_notice = f"信用卡邮件仅导入人民币明细，已略过 {ignored} 笔外币。未列当期欠款的邮件新卡期初按 0，请核对余额，再到信用卡管理补录账单。"

        existing = {t["finger"]: t for t in book["tx"] if t.get("finger")}
        seen = {t["finger"]: t for t in bank_from_ledger(book)}
        old = set(seen)
        loaded = set()
        for info, periods in docs:
            self.zeros += info.get("zeros", 0)
            rows = statement(info)
            if not rows:
                continue
            acct = rows[0]["acct"]
            if (
                info.get("email_card")
                and acct in self.account_names
                and self.account_names[acct]["kind"] != "信用卡"
            ):
                raise ValueError("已有同名的非信用卡账户，请先核对账户名称。")
            if info.get("email_card") and info.get("bill"):
                self.mail_bills[(acct, info["bill"]["cut"])] = info
            if periods and periods not in self.ranges[acct]:
                self.ranges[acct].append(periods)
            if acct not in self.openings or dt(rows[0]) < self.openings[acct][0]:
                self.openings[acct] = dt(rows[0]), info["opening"]
            self.rawbank += len(rows)
            for r in rows:
                finger = r["finger"]
                if r.get("detailed_icbc") or r.get("detailed_boc") or r.get("detailed_extra"):
                    self.bank_details[finger] = r
                if finger in seen:
                    self.repeat += 1
                    # Previously imported records may be associated with a renamed account.
                    seen[finger]["acct"] = acct
                    seen[finger]["page"] = r["page"]
                    if r.get("sheet_line"):
                        seen[finger]["sheet_line"] = True
                else:
                    seen[finger] = r
                loaded.add(finger)
        self.banks = list(seen.values())
        # Same-day conflicts between a card email and a detailed export stay out until reviewed.
        overlap = defaultdict(list)
        for b in self.banks:
            if "信用卡" in b["acct"]:
                overlap[b["acct"], b["date"], b["kind"], b["value"]].append(b)
        for group in overlap.values():
            if len({bool(b.get("email_card")) for b in group}) > 1:
                for b in group:
                    if not b.get("old") and (b.get("email_card") or any(x.get("old") for x in group)):
                        b["possible_copy"] = True
        manual = set()
        names = {a["id"]: a["name"] for a in book["accounts"]}
        for t in book["tx"]:
            if t["kind"] == "转账" and t.get("origin") == "card_payment":
                for k, direction in (("src", "支出"), ("dst", "收入")):
                    manual.add((names[t[k]], t["date"], direction, t["value"]))
        for b in self.banks:
            if (b["acct"], b["date"], b["kind"], b["value"]) in manual and (
                "还款" in b["cat"] or "转" in b["cat"]
            ):
                b["possible_copy"] = True
        for b in self.banks:
            b.pop("links", None)
            b.pop("repay", None)
            if b["acct"] not in self.ranges:
                self.ranges[b["acct"]] = []
        for a in list(self.ranges):
            if not self.ranges[a]:
                days = [b["date"] for b in self.banks if b["acct"] == a]
                if days:
                    self.ranges[a] = [[min(days), max(days)]]
        self.items = []
        self.already = set()
        legacy = defaultdict(list)
        for t in book["tx"]:
            if t.get("origin") in ("wx", "ali") and not t.get("payment"):
                legacy[(t["origin"], *fullkey(t))].append(t)
            for k in t.get("matched", []):
                self.already.add(k)
        provided = set()
        for p in pays:
            f = p["finger"]
            if f in provided:
                self.repeat += 1
                continue
            provided.add(f)
            q = copy.deepcopy(p)
            if f in existing:
                q["old"] = existing[f]["id"]
            elif f in self.already:
                q["done"] = True
            elif legacy.get(("wx" if q["source"] == "微信" else "ali", *fullkey(q))):
                q["legacy"] = True
            self.items.append(q)
        # Include earlier wallet imports for bank-last reconciliation.
        for t in book["tx"]:
            if t.get("payment") and t["finger"] not in provided:
                self.items.append(dict(copy.deepcopy(t["payment"]), old=t["id"]))
        reconcile(self.banks, self.items, self.ranges)
        self.index = {r["finger"]: r for r in self.banks + self.items}
        self.cover = Counter()
        for p in self.items:
            if p["acct"] and (
                p["acct"] not in self.ranges or not any(a <= p["date"] <= z for a, z in self.ranges[p["acct"]])
            ):
                self.cover[p["acct"]] += 1
        for r in self.banks:
            r["label"] = "银行明细"
            r["why"] = r["note"]
            r["action"] = "仅余额" if r.get("exclude") else "计收支"
            links = [self.index[k] for k in r.get("links", [])]
            r["review"] = False
            if r.get("repay"):
                r.update(
                    label="信用卡还款",
                    action="仅余额",
                    review=True,
                    why="跨账户同额反向，还款候选 · " + pretty(self.index[r["repay"]]),
                )
            elif links:
                p = links[0]
                r["label"] = p["match"]
                r["why"] = (
                    " / ".join(x["source"] + "第" + str(x["row"]) + "行 " + money(x["value"]) for x in links)
                    + " · "
                    + p["why"]
                )
                r["review"] = p["match"] != "逐笔匹配"
                if p["special"] in ("提现", "充值", "还款", "组合还款", "中性"):
                    r["action"] = "仅余额"
                elif p["special"] == "退款" and r["kind"] == "收入":
                    r.update(label="退款", action="冲减支出", review=not bool(p.get("reference")))
                elif p["special"] == "未完成":
                    r.update(label="关闭后扣款", review=True)
                if any(x.get("old") or x.get("legacy") for x in links):
                    r.update(
                        action="跳过",
                        review=True,
                        label="平台已入账",
                        why="平台已记账，默认不再入账。核对原账户后再改动。",
                    )
            elif (
                r["cat"] in ("退货", "退款", "门诊退费", "网上快捷退款")
                or (r.get("detailed_extra") and "退款" in r["cat"])
            ) and r["kind"] == "收入":
                r.update(label="退款", action="冲减支出", review=True)
            elif r.get("detailed_extra") and (r.get("exclude") or "转" in r["cat"] or not r["clock"]):
                r.update(label="核对用途", review=True)
                if not r["clock"]:
                    r["why"] = "银行仅提供日期，未自动匹配支付平台。" + r["why"]
            elif r["cat"] in (
                "还款",
                "转帐",
                "银证转账",
                "银证",
                "转账",
                "转支",
                "转存",
                "跨行转账",
                "网上快捷提现",
                "银行理财申购扣款",
                "提现",
                "微信零钱提现",
            ):
                r.update(label="核对用途", review=True)
            if r.get("possible_copy"):
                r.update(
                    action="跳过",
                    label="疑似重复",
                    review=True,
                    why="同日同卡同额已有另一来源或手动还款，默认跳过，请核对。",
                )
            if r.get("old"):
                r.update(action="已入账")
        for p in self.items:
            p["label"] = p["match"]
            if p["special"] == "退款":
                p["label"] = "退款"
            if p["special"] == "未完成":
                p["label"] = "未完成"
            p["review"] = (
                p["match"] not in ("逐笔匹配", "平台独立")
                or p["special"] not in ("正常", "退款")
                or (p["special"] == "退款" and not p.get("reference"))
            )
            if p.get("old") or p.get("done"):
                p["action"] = "已入账"
            elif p.get("legacy"):
                p.update(action="跳过", label="疑似旧记录", review=True)
            elif p["match"] in ("关闭后扣款", "方向待核"):
                p["action"] = "跳过"
            elif p["target"]:
                p["action"] = "沿用银行" if p["match"] in EXACT else "待确认"
            elif p["special"] in ("未完成", "中性") or not p["kind"]:
                p["action"] = "跳过"
            elif p["acct"] or p["special"] in ("还款", "提现", "充值"):
                p["action"] = "待确认"
            elif p["special"] == "退款":
                p["action"] = "冲减支出"
            else:
                p["action"] = "计收支"
        import ownmoves

        for p in self.items:
            if ownmoves.subwallet(p) and p["action"] == "跳过":
                p.update(label="钱包内部划转", why="只在本人互转中保留明细，合并钱包余额不变。")
        self.rows = self.items + [
            b for b in self.banks if b["finger"] in loaded or b.get("links") or b.get("repay")
        ]
        self.rows.sort(key=lambda x: (x["date"], x["clock"]), reverse=True)
        self.defaults = {r["finger"]: r["action"] for r in self.rows}
        self.decided = set()

    def options(self, r):
        if r.get("old") or r.get("done"):
            return ["已入账"]
        if r.get("match") in EXACT:
            return ["沿用银行", "跳过"]
        if r.get("match") in DIFF:
            return ["待确认", "确认差额", "跳过"]
        if not r["kind"] or r.get("special") == "未完成":
            return ["跳过"]
        opts = ["计收支", "仅余额", "跳过"]
        if r["kind"] == "收入":
            opts.insert(1, "冲减支出")
        if r.get("acct") and r["source"] != "银行":
            opts.append("待确认")
        return opts

    def memo_target(self, r):
        if r.get("target") and r["action"] in ("沿用银行", "确认差额"):
            return self.index[r["target"]]
        return r

    def missing_info(self, r):
        if (
            r.get("old")
            or r.get("done")
            or r.get("memo")
            or r["action"] in ("跳过", "已入账", "沿用银行", "确认差额")
        ):
            return ""
        if r["source"] != "银行":
            return "" if r.get("peer") or r.get("detail") else "缺少对方信息"
        missing = []
        if not r["clock"]:
            missing.append("无交易时间")
        linked = any(
            self.index[k].get("peer") and self.index[k]["action"] in ("沿用银行", "确认差额")
            for k in r.get("links", [])
        )
        if (
            not linked
            and r.get("bank_party", "") in ("", "-", "--", "未知", "其他", "/")
            and not any(t in r["cat"] for t in ("息", "管理费", "手续费"))
        ):
            missing.append("未列对方")
        if not linked and r["cat"] in (
            "",
            "其他",
            "转账",
            "转支",
            "转存",
            "跨行转出",
            "跨行转入",
            "跨行转账",
            "转账汇款",
            "转账汇入",
            "无卡自助交易",
            "账户扣划",
        ):
            missing.append("用途待核")
        return "、".join(missing)

    def keep_memos(self, previous):
        if not previous:
            return
        for f, row in self.index.items():
            memo = previous.index.get(f, {}).get("memo")
            if memo and not row.get("old") and not row.get("done"):
                self.memo_target(row)["memo"] = memo

    def choose(self, r, action):
        if action not in self.options(r):
            raise ValueError("当前记录不能使用此操作")
        r["action"] = action
        self.decided.add(r["finger"])

    def detail(self, r):
        if r["source"] == "银行":
            unit = "行" if r.get("sheet_line") else "页"
            lines = [f"{r['account']}  ·  第 {r.get('page', '—')} {unit}    {pretty(r)}", r["note"], r["why"]]
            for k in r.get("links", []):
                p = self.index[k]
                lines.append(p["source"] + "  " + p["peer"] + "  " + p["detail"] + "  " + p.get("reference", ""))
            if r.get("repay"):
                lines.append(self.index[r["repay"]]["acct"])
        else:
            lines = [
                f"{r['source']}  ·  原表第 {r['row']} 行    {pretty(r)}",
                r["method"] + "  " + r["status"],
                r["peer"] + "  " + r["detail"],
                r["why"],
                r.get("reference", ""),
            ]
            if r["target"]:
                b = self.index[r["target"]]
                lines.append(
                    "银行对应  "
                    + b["acct"]
                    + "  第 "
                    + str(b.get("page", "—"))
                    + (" 行  " if b.get("sheet_line") else " 页  ")
                    + pretty(b)
                    + "  "
                    + b["action"]
                )
            if r.get("returns"):
                lines.append("对应退款  " + "；".join(pretty(self.index[k]) for k in r["returns"]))
            if r["match"] in DIFF:
                lines.append(
                    "确认差额后，另记微信零钱提现转出和手续费，或余额宝还款分摊。银行侧已记账时请先核对其统计方式。"
                )
        if self.missing_info(r):
            lines.append("可补备注 · " + self.missing_info(r))
        if self.memo_target(r).get("memo"):
            lines.append("备注 · " + self.memo_target(r)["memo"])
        return "\n".join(x for x in lines if x)

    def build(self):
        d = copy.deepcopy(self.book)
        byname = {a["name"]: a for a in d["accounts"]}
        byid = {a["id"]: a for a in d["accounts"]}
        bound = {b["acct"]: byid[b["src"]] for b in self.banks if b.get("old")}

        def account(name):
            name = wallet_title(d["accounts"], name)
            if name in bound:
                return bound[name]["id"]
            if name not in byname:
                kind = (
                    "信用卡"
                    if "信用卡" in name or name in ("花呗", "浙商银行信用购")
                    else "银行卡"
                    if "借记卡" in name
                    else "支付钱包"
                )
                a = dict(id=uid(), name=name, kind=kind, opening=self.openings.get(name, (None, 0))[1])
                d["accounts"].append(a)
                byname[name] = a
            return byname[name]["id"]

        def add(r, name, k, v, cat, note, exclude, f, **meta):
            if wallet_group(name) and name != wallet_group(name):
                meta["wallet_from"] = name
            d["tx"].append(
                dict(
                    id=uid(),
                    src=account(name),
                    dst="",
                    date=r["date"],
                    clock=r["clock"],
                    kind=k,
                    value=v,
                    cat=cat or "其他",
                    note=(
                        (r.get("memo") or ("【待补备注】" if self.missing_info(r) else "")) + " " + clean(note)
                    ).strip()[:145],
                    exclude=exclude,
                    finger=f,
                    **meta,
                )
            )

        def effective(r):
            return r["action"] in ("计收支", "仅余额", "冲减支出")

        for r in self.banks:
            if not effective(r):
                continue
            linked = [
                self.index[k] for k in r.get("links", []) if self.index[k]["action"] in ("沿用银行", "确认差额")
            ]
            note = r["clock"] + " " + (" / ".join(p["peer"] + " " + p["detail"] for p in linked) or r["note"])
            cat = r["cat"]
            if linked and len(linked) == 1:
                cat = linked[0].get("origcat", linked[0]["cat"])
            if r.get("repay"):
                cat = "信用卡还款"
            add(
                r,
                r["account"],
                r["kind"],
                r["value"],
                cat,
                note,
                r["action"] == "仅余额",
                r["finger"],
                origin="bank",
                **({"email_card": True} if r.get("email_card") else {}),
                card=r["acct"],
                page=r["page"],
                refund=r["action"] == "冲减支出",
                matched=[p["finger"] for p in linked],
                **source_info(r, linked, self.index),
                rule=r["label"],
            )
        for p in self.items:
            if effective(p):
                payload = {
                    k: p[k]
                    for k in (
                        "source",
                        "row",
                        "date",
                        "clock",
                        "value",
                        "kind",
                        "raw",
                        "acct",
                        "account",
                        "cat",
                        "peer",
                        "detail",
                        "method",
                        "status",
                        "order",
                        "finger",
                        "special",
                    )
                }
                add(
                    p,
                    p["account"],
                    p["kind"],
                    p["value"],
                    p.get("origcat", p["cat"]),
                    p["peer"] + " " + p["detail"],
                    p["action"] == "仅余额",
                    p["finger"],
                    origin="wx" if p["source"] == "微信" else "ali",
                    payment=payload,
                    refund=p["action"] == "冲减支出",
                    original=p.get("original", ""),
                )
            if (
                p["action"] == "沿用银行"
                and p["special"] in ("提现", "充值")
                and p["source"] == "微信"
                and self.index[p["target"]]["action"] in ("已入账", "仅余额")
            ):
                add(
                    p,
                    "微信零钱",
                    "支出" if p["special"] == "提现" else "收入",
                    p["value"],
                    p["special"],
                    "与" + p["acct"] + "互转",
                    True,
                    p["finger"],
                )
            if p["action"] != "确认差额":
                continue
            b = self.index[p["target"]]
            if b["action"] not in ("已入账", "仅余额"):
                raise ValueError("差额处理需保留对应银行流水，并将其设置为仅余额。")
            if p["match"] == "提现差额":
                add(p, "微信零钱", "支出", b["value"], "提现", "提现至" + p["acct"], True, p["finger"])
                add(
                    p,
                    "微信零钱",
                    "支出",
                    p["diff"],
                    "手续费",
                    "微信零钱提现手续费",
                    False,
                    digest(p["finger"], "fee"),
                )
            else:
                add(p, "余额宝", "支出", p["diff"], "还款", "余额宝分摊还款", True, p["finger"])
        for (name, cut), info in self.mail_bills.items():
            if not all(effective(self.index[r["finger"]]) for r in info["rows"]):
                continue
            a = byid.get(account(name)) or byname[name]
            cfg = a.setdefault("credit", {})
            bs = cfg.setdefault("bills", [])
            if not any(x["cut"][:7] == cut[:7] or x["due"][:7] == info["bill"]["due"][:7] for x in bs):
                bs.append(dict(info["bill"], id=uid(), offset=0))
            if not cfg.get("limit"):
                cfg["limit"] = info["limit"]
        d["ranges"] = dict(self.ranges)
        import ownmoves

        merge_wallets(d)
        ownmoves.refresh(d, self.bank_details, self.items)
        lookup = {t.get("finger"): t for t in d["tx"] if t.get("origin") == "bank"}
        for b in self.banks:
            if not b.get("repay") or (
                b.get("old")
                and self.index[b["repay"]].get("old")
                and not self.book.get("self_moves", {}).get(b["old"])
            ):
                continue
            left, right = lookup.get(b["finger"]), lookup.get(b["repay"])
            if (
                left
                and right
                and all(
                    t.get("exclude")
                    and not t.get("manual_change")
                    and not t.get("self_override")
                    and t["id"] not in d["self_moves"]
                    for t in (left, right)
                )
            ):
                for t, other in ((left, right), (right, left)):
                    d["self_moves"][t["id"]] = dict(
                        kind="配对",
                        label="信用卡还款",
                        other=other["id"],
                        peer=other.get("card", byid.get(other["src"], {}).get("name", "")),
                    )
        return d
