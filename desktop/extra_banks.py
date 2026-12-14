"""Read-only import of additional CNY debit statements. No network or formula evaluation."""

from pathlib import Path
import re, hashlib, unicodedata
from datetime import datetime
from decimal import Decimal
from bankpdf import cell, mask

HEADERS = {
    "建设银行": "记账日 交易日期 交易时间 支出 收入 账户余额 币种 摘要 对方账号 对方户名 交易地点",
    "交通银行": "记账日期 交易时间 交易地点 交易方式 支出金额 收入金额 余额 对方户名 对方账户 对方开户行 摘要",
    "兴业银行": "交易时间 记账日 支出 收入 账户余额 摘要 对方户名 对方银行 对方账号 用途 交易渠道 备注",
    "中信银行": "交易日期 交易时间 收入金额 支出金额 账户余额 对方名称 对方账号 受理机构 摘要 交易流水号 交易卡号 状态",
    "招商银行": "交易日期 交易时间 收入 支出 余额 交易类型 交易备注",
    "平安银行": "交易时间 付款方姓名 付款方账号 收款方姓名 收款方账号 交易类型 交易金额 账户余额 摘要 备注 交易流水号",
    "网商银行": "交易时间 交易金额 余额 对方户名 对方账号 对方机构名称 交易流水号 交易名称",
}
TITLES = {
    "建设银行": ("ChinaConstructionBank", "建设银行"),
    "交通银行": ("交通银行银行卡交易明细",),
    "兴业银行": ("兴业银行交易明细",),
    "中信银行": ("起始日期:",),
    "招商银行": ("招商银行交易记录",),
    "平安银行": ("账户流水明细",),
    "网商银行": ("网商银行账户收支明细",),
}


def require(ok, why):
    if not ok:
        raise ValueError(why + "，请使用未筛选、未编辑的完整人民币流水。")


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def money(s):
    s = compact(s).replace("−", "-")
    require(re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?", s), "金额格式异常")
    v = int(Decimal(s.replace(",", "")) * 100)
    require(abs(v) <= 99999999999900, "金额超出范围")
    return v


def stamp(s, dayonly=False):
    s = re.sub(r"[/:\s-]", "", s)
    require(bool(re.fullmatch(r"\d{8}" if dayonly else r"\d{14}", s)), "日期或时间不完整")
    dt = datetime.strptime(s, "%Y%m%d" if dayonly else "%Y%m%d%H%M%S")
    return dt.date().isoformat(), "" if dayonly else dt.time().isoformat()


def entry(where, ts, amount, bal, cat, peer="", other="", memo="", owner="", dayonly=False):
    day, clock = stamp(ts, dayonly)
    bal = money(bal)
    peer = mask(peer.strip()) if peer not in ("--", "0") else ""
    cat = mask(re.sub(r"\d{8,}$", "", cat.strip()))[:40] or "其他"
    last = re.search(r"\d{4}$", compact(other)) if len(compact(other)) >= 8 else None
    note = mask(" · ".join(dict.fromkeys(x for x in (peer, memo) if x and x not in ("0", "--", cat)))) or cat
    internal = any(
        k in cat + " " + note
        for k in ("信用卡还款", "基金申购", "购买理财", "朝朝宝购买", "余利宝转出", "理财子转出", "微信零钱提现")
    )
    return dict(
        date=day,
        clock=clock,
        amount=amount,
        balance=bal,
        cat=cat,
        note=note,
        bank_party=peer,
        named_party=bool(peer),
        other_last=last[0] if last else "",
        own_name=bool(owner and "*" not in owner and owner == peer),
        inferred_balance=False,
        detailed_extra=True,
        exclude=internal,
        page=where,
    )


def finish(bank, card, rows, pages=1, span=None):
    require(re.fullmatch(r"[\d*Xx]{8,20}\d{4}", card), "无法确认账号尾号")
    require(any(r["amount"] for r in rows), bank + "没有可入账的交易")

    def continuous(seq):
        return all(
            a["date"] <= b["date"] and a["balance"] + b["amount"] == b["balance"] for a, b in zip(seq, seq[1:])
        )

    if not continuous(rows):
        rows.reverse()
    require(continuous(rows), bank + "逐笔余额或日期不连续")
    if span:
        require(span[0] <= rows[0]["date"] <= rows[-1]["date"] <= span[1], bank + "交易超出账期")
    seen = set()
    for r in rows:
        key = "|".join(["extra-v1", bank, card[-4:], r["date"], r["clock"], str(r["amount"]), str(r["balance"])])
        r["finger"] = hashlib.sha256(key.encode()).hexdigest()
        if r["amount"]:
            require(key not in seen, bank + "有无法区分的同额重复记录")
            seen.add(key)
    return dict(
        bank=bank,
        kind="借记卡",
        last=card[-4:],
        rows=[r for r in rows if r["amount"]],
        pages=pages,
        zeros=len(rows) - len(seen),
        opening=rows[0]["balance"] - rows[0]["amount"],
        closing=rows[-1]["balance"],
        period=span or [rows[0]["date"], rows[-1]["date"]],
    )


def xls_rows(path):
    import xlrd

    with xlrd.open_workbook(str(path), on_demand=True) as doc:
        require(doc.nsheets == 1, "请分开导出每个工作表")
        tab = doc.sheet_by_index(0)
        require(tab.nrows <= 60000 and tab.ncols <= 50, "表格过大")

        def read(c):
            if c.ctype == xlrd.XL_CELL_NUMBER:
                return format(Decimal(str(c.value)), "f").removesuffix(".0")
            if c.ctype == xlrd.XL_CELL_DATE:
                t = xlrd.xldate_as_datetime(c.value, doc.datemode)
                return t.strftime(
                    "%H:%M:%S" if c.value < 1 else "%Y-%m-%d" if c.value == int(c.value) else "%Y-%m-%d %H:%M:%S"
                )
            return str(c.value).strip()

        for i in range(tab.nrows):
            yield i + 1, [read(c) for c in tab.row(i)]


def sheet(path):
    from reconcile import csv_rows, xlsx_rows

    path = Path(path)
    ext = path.suffix.lower()
    require(path.stat().st_size <= 30 * 1024**2, "文件过大")
    stream = {".xls": xls_rows, ".xlsx": xlsx_rows, ".csv": csv_rows}[ext](path)
    lines = []
    for no, cells in stream:
        if "交易时间" in cells and "收/支" in cells:
            return None
        for bank, header in HEADERS.items():
            fields = header.split()
            if [compact(s) for s in cells[: len(fields)]] == fields:
                break
        else:
            lines.append(compact("".join(cells)))
            if len(lines) > 32:
                break
            continue
        head = "|".join(lines)
        require(any(t in head for t in TITLES[bank]), bank + "标题不匹配")
        require(
            not re.search("美元|港币|欧元|USD|HKD|EUR", head)
            and ("人民币" in head or bank in ("平安银行", "交通银行")),
            "币种不匹配",
        )
        if bank == "招商银行":
            require("过滤设置:无" in head, "招行账单含筛选条件")
        # Some exports have no issuer name. Require a unique complete schema and its metadata.
        if bank in ("中信银行", "平安银行"):
            require(
                not any(
                    name != bank and name in head
                    for name in (
                        *HEADERS,
                        "浦发银行",
                        "民生银行",
                        "微众银行",
                        "工商银行",
                        "农业银行",
                        "中国银行",
                    )
                ),
                "银行名称与表头冲突",
            )
            if bank == "中信银行":
                require(
                    re.search(r"账号:[\d*Xx]{12,24}人民币起始日期:\d{8}截止日期:\d{8}", head),
                    "中信账期或账号版式不符",
                )
            else:
                require(re.search(r"账户流水明细账号:[\d*Xx]{12,24}", head), "平安流水标题或账号版式不符")
        m = re.search(r"(?:一卡通|账号|卡号):?([\d*Xx]{12,24})(?![\d*])", head)
        require(m, "缺少完整账号或尾号")
        card = m[1]
        who = re.search(r"(?:姓名|账户户名|户名):?([^|]+?)(?:\||卡号:|$)", head)
        owner = who[1] if who else ""
        rows = []
        footer = []
        for no, cells in stream:
            if not any(cells):
                continue
            line = compact("".join(cells))
            if line.startswith(("以上数据仅供参考", "说明交易明细", "#收入合计", "#支出合计")):
                footer.append(line)
                continue
            require(
                not footer and len(cells) >= len(fields) - 1 and not any(cells[len(fields) :]),
                f"{bank}第{no}行列数或位置异常",
            )
            d = dict(zip(fields, cells + [""]))
            peer = d.get("对方户名", d.get("对方名称", ""))
            other = d.get("对方账号", d.get("对方账户", ""))
            cat = d.get("摘要") or d.get("交易类型") or d.get("交易名称", "")
            memo = " · ".join(d[k] for k in ("用途", "交易备注", "备注", "交易地点") if d.get(k))
            if bank == "交通银行":
                memo = cat + " " + memo
                cat = d["交易方式"]
            if bank == "建设银行":
                require(d["币种"] in ("人民币", "CNY"), "建行非人民币交易")
            if bank == "中信银行":
                require(d["状态"] == "完成", "中信存在未完成交易")
            if "交易金额" in d:
                amount = money(d["交易金额"])
                if bank == "平安银行":
                    require(bool(d["交易流水号"]), "平安流水号为空")
                    require(d["交易类型"] in ("转出", "转入") and amount >= 0, "平安收付方向异常")
                    out = d["交易类型"] == "转出"
                    if out:
                        amount = -amount
                    own, opp = ("付款方", "收款方") if out else ("收款方", "付款方")
                    require(compact(d[own + "账号"]).endswith(card[-4:]), "平安付款或收款账号不匹配")
                    owner = d[own + "姓名"]
                    peer, other = d[opp + "姓名"], d[opp + "账号"]
            else:
                inc, exp = [
                    0 if s in ("", "--", "__", "-") else money(s)
                    for s in (d.get("收入", d.get("收入金额")), d.get("支出", d.get("支出金额")))
                ]
                require(inc >= 0 and exp >= 0 and not (inc and exp), f"{bank}第{no}行收支方向异常")
                amount = inc - exp
            ts = d.get("交易日期", "") + d["交易时间"]
            if bank == "交通银行" and len(ts) <= 8:
                ts = d["记账日期"] + ts
            r = entry(no, ts, amount, d.get("余额", d.get("账户余额")), cat, peer, other, memo, owner)
            r["sheet_line"] = True
            rows.append(r)
        for label, sign in (("收入", 1), ("支出", -1)):
            vals = [r["amount"] * sign for r in rows if r["amount"] * sign > 0]
            if bank == "招商银行":
                totals = re.search(label + r"合计:(\d+)笔,?共([\d,.]+)元", "".join(footer))
                require(
                    totals and int(totals[1]) == len(vals) and money(totals[2]) == sum(vals),
                    "招行" + label + "合计不符",
                )
            if bank == "交通银行":
                totals = re.search("总" + label + r":([\d,.]+)元", head)
                require(totals and money(totals[1]) == sum(vals), "交行" + label + "合计不符")
        span = None
        if bank in ("兴业银行", "中信银行", "招商银行", "交通银行"):
            dts = re.findall(
                r"\d{4}[-/]?\d{2}[-/]?\d{2}",
                head.split("起始日期" if bank != "交通银行" else "本次查询时间段")[-1],
            )
            require(len(dts) >= 2, bank + "缺少账期")
            span = [stamp(day, True)[0] for day in dts[:2]]
        info = finish(bank, card, rows, span=span)

        return info
    require(ext != ".xls", "不支持此 XLS 版式")
    return None


PDF = {
    "浦发银行": (
        "上海浦东发展银行个人客户交易流水专用回单",
        "交易日期 交易时间 交易账号 交易名称 交易金额 账户余额 对手姓名 对手账号 交易摘要",
    ),
    "民生银行": (
        "个人账户对账单",
        "凭证类型 凭证号码 交易时间 摘要 交易金额 账户余额 现转标志 交易渠道 交易机构 对方户名/账号 对方行名",
    ),
    "微众银行": (
        "微众银行客户交易明细表",
        "交易日期 对方户名 对方账号 对方行名 摘要 备注 交易卡号 交易金额 账户余额",
    ),
}


def statement(pages):
    def text(words):
        return "".join(s for a, b, s in words)

    head = "".join(text(w) for y, w in pages[0][1][:5])
    bank = next((k for k, (title, _) in PDF.items() if title in head), None)
    require(bank, "暂不支持此 PDF 版式或扫描件")
    title, fields = PDF[bank]
    columns = fields.split()
    sp = bank == "浦发银行"
    ms = bank == "民生银行"
    rows = []
    card = None
    span = None
    for pg, (_, lines) in enumerate(pages, 1):
        texts = [text(w) for y, w in lines]
        index = next((i for i, t in enumerate(texts) if t == "".join(columns)), None)
        err = f"{bank}第{pg}页"
        require(index is not None, err + "缺少完整表头")
        prefix = "".join(texts[:index])
        require(title in prefix and "币种:人民币" in prefix, err + "标题或币种不符")
        if sp:
            require("交易类型:全部" in prefix, err + "交易类型不完整")
            num = re.search(r"账号:([\d*Xx]{12,24})起止日期:", prefix)
            dates = re.search(r"起止日期:(\d{8})-(\d{8})", prefix)
        elif ms:
            require("民生银行" in prefix and "条件:全部" in prefix, err + "银行或筛选条件不符")
            num = re.search(r"客户账号:([\d*Xx]{12,24})产品名称:", prefix)
            # A character in the filter label can overlap the last digit in small type.
            dates = re.search(r"起止日期:(\d{4}/\d\d/\d\d)-(\d{4}/\d\d/\d\d)", prefix.replace("筛", ""))
        else:
            num = re.search(r"(?:CardNo\.:|账号/卡号:)([\d*Xx]{12,24})", prefix)
            dates = re.search(r"(\d{4}-\d\d-\d\d)(\d{4}-\d\d-\d\d)", prefix)
        require(num and dates, err + "无法核对卡号和起止日期")
        bounds = [stamp(t, True)[0] for t in dates.groups()]
        require(not card or (num[1] == card and span == bounds), err + "账号或区间不一致")
        card, span = num[1], bounds
        owner = re.search(r"(?:客户姓名|户名):(.+?)(?:客户账号|账号|币种):", prefix)
        owner = owner[1] if owner else ""
        footer = next((i for i, t in enumerate(texts) if re.match(r"第\d+页/?共\d+页", t)), None)
        require(footer and re.match(rf"第{pg}页/?共{len(pages)}页", texts[footer]), err + "页码或总页数不符")
        # Use the header glyph positions to separate even tightly spaced amounts.
        starts = []
        offset = 0
        for field in columns:
            starts.append(
                next(
                    x
                    for j, (x, _, _) in enumerate(lines[index][1])
                    if sum(len(t) for _, _, t in lines[index][1][:j]) == offset
                )
            )
            offset += len(field)
        edges = [x - (6 if not sp and not ms else 1) for x in starts] + [10000]
        totals = None
        records = []
        first = index + (3 if sp else 1 if ms else 2)
        for y, words in lines[first:footer]:
            raw = text(words)
            if re.fullmatch(r"[_-]+", raw) or raw.startswith("打印渠道:"):
                continue
            if ms and raw.startswith("支出交易总额:"):
                totals = re.fullmatch(r"支出交易总额:([\d,.]+)收入交易总额:([\d,.]+)合计笔数:(\d+)", raw)
                require(totals and pg == len(pages), err + "合计栏异常")
                continue
            cells = [cell(words, left, right) for left, right in zip(edges, edges[1:])]
            if not sp and not ms:
                if not cells[0]:
                    require(not any(cells[7:]), err + "金额与日期未对齐")
                    continue
                records.append(cells)
            elif cells[2 if ms else 0]:
                records.append(cells)
            else:
                require(not any(cells[4:6]) and not (sp and cells[1]), err + "存在无日期金额")
                if records:
                    for j in (3, 9) if ms else (2, 3, 6, 7, 8):
                        records[-1][j] += cells[j]
                elif ms and rows and cells[9] and cells[9].isdigit():
                    rows[-1]["other_last"] = (rows[-1]["other_last"] + cells[9])[-4:]
                else:
                    require(False, err + "存在未识别内容")
        require(records, err + "没有可核对的交易")
        for k, c in enumerate(records, 1):
            if sp:
                day, clock, account, cat, amount, bal, party, other, memo = c
                require(account == card, err + "交易账号不一致")
                ts = day + clock
            elif ms:
                _, _, ts, cat, amount, bal, _, memo, _, party, _ = c
                # Overprinted last digit of the voucher number precedes the date.
                if re.fullmatch(r"\d\d{4}/\d\d/\d\d\d\d:\d\d:\d\d", ts):
                    ts = ts[1:]
                party, _, other = party.partition("/")
            else:
                ts, party, other, _, cat, memo, _, amount, bal = c
            require(cat and amount and bal, err + f"第{k}行字段缺失")
            rows.append(entry(pg, ts, money(amount), bal, cat, party, other, memo, owner, bank == "微众银行"))
    if ms:
        require(
            totals
            and int(totals[3]) == len(rows)
            and money(totals[1]) == sum(max(-r["amount"], 0) for r in rows)
            and money(totals[2]) == sum(max(r["amount"], 0) for r in rows),
            "民生银行收支合计或笔数不符",
        )
    return finish(bank, card, rows, len(pages), span)
