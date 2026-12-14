"""Offline bank statement reader. Uses text geometry, never PDF scripts or network."""

from pathlib import Path
import re, ctypes, unicodedata
from datetime import date
from collections import Counter
import pypdfium2 as pdf
import pypdfium2.raw as raw


class LockedPDF(ValueError):
    pass


def lines(page):
    """Horizontal glyphs, grouped by baseline. Coordinates measured from top left."""
    height = page.get_height()
    rotation = page.get_rotation()
    text = page.get_textpage()
    points = []
    try:
        x, y = ctypes.c_double(), ctypes.c_double()
        for i in range(text.count_chars()):
            c = raw.FPDFText_GetUnicode(text, i)
            if not 32 < c <= 0x10FFFF or chr(c).isspace():
                continue
            if (
                abs(
                    (raw.FPDFText_GetCharAngle(text, i) + rotation * 3.14159265359 / 180 + 3.14159265359)
                    % (2 * 3.14159265359)
                    - 3.14159265359
                )
                > 0.05
            ):
                continue
            if not raw.FPDFText_GetCharOrigin(text, i, x, y):
                continue
            size = raw.FPDFText_GetFontSize(text, i)
            if size > 27:
                continue
            ch = unicodedata.normalize("NFKC", chr(c)).replace("−", "-").replace("﹣", "-")
            xx, yy = {
                0: (x.value, height - y.value),
                90: (y.value, x.value),
                180: (page.get_width() - x.value, y.value),
                270: (page.get_width() - y.value, height - x.value),
            }[rotation]
            points.append((yy, xx, ch, size))
    finally:
        text.close()
    groups = []
    for y, x, c, sz in sorted(points):
        if not groups or y - groups[-1][0] > 2.0:
            groups.append((y, []))
        groups[-1][1].append((x, c, sz))
    result = []
    boc = any("中国银行交易流水明细清单" in "".join(c for _, c, _ in sorted(chars)) for _, chars in groups[:3])
    for y, chars in groups:
        words = []
        for x, c, sz in sorted(chars):
            if words and abs(x - prev) < 0.05 and c == last:
                continue
            if (
                not words
                or (
                    boc
                    and any(prev < edge <= x for edge in (94, 154, 207, 272, 338, 389, 442, 516, 590, 664, 737))
                )
                or x - prev > max(2, sz * 0.42) + (oldsize if ord(last[0]) > 255 else oldsize * 0.56)
            ):
                words.append([x, x, c])
            else:
                words[-1][1] = x
                words[-1][2] += c
            prev = x
            last = c
            oldsize = sz
        result.append((round(y, 2), [(round(a, 2), round(b, 2), s) for a, b, s in words]))
    return result


def read_pages(path, password="", progress=None):
    if Path(path).stat().st_size > 80 * 1024 * 1024:
        raise ValueError("文件超过 80 MB，请从银行分段导出。")
    try:
        with pdf.PdfDocument(Path(path), password=password or None) as doc:
            if len(doc) > 500:
                raise ValueError("超过 500 页，请分段导出。")
            data = []
            for i in range(len(doc)):
                if progress:
                    progress(i, len(doc))
                page = doc[i]
                try:
                    data.append((page.get_size(), lines(page)))
                finally:
                    page.close()
            return data
    except pdf.PdfiumError as e:
        if e.err_code == raw.FPDF_ERR_PASSWORD:
            raise LockedPDF("这份 PDF 需要正确的打开密码。") from None
        raise ValueError("无法读取 PDF，请检查文件是否完整。") from None


import hashlib
from decimal import Decimal

_MONEY = r"[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"


def cents(s):
    if not re.fullmatch(_MONEY, s):
        raise ValueError("金额格式不匹配")
    return int(Decimal(s.replace(",", "")) * 100)


def mask(text):
    return re.sub(r"\d{7,}", "••••", text)[:130]


def cell(words, left, right):
    return "".join(s for a, b, s in words if left <= (a + b) / 2 < right)


def icbc(pages):
    """ICBC electronic statements. Reject wrong templates and unverified totals."""
    rows = []
    card = None
    counts = Counter()
    kind = None
    for pg, ((width, height), scan) in enumerate(pages, 1):

        def stop(reason):
            raise ValueError(f"第 {pg} 页{reason}。未写入任何流水。")

        if not scan:
            stop("无可读取文字。请选工行原始电子明细，不支持扫描件")
        text = ["".join(s for _, _, s in words) for y, words in scan]
        whole = "\n".join(text)
        credit = "工商银行信用卡历史明细" in whole
        if not credit and "工商银行借记账户历史明细" not in whole:
            stop("不是已适配的工行信用卡或借记账户历史明细")
        label = "信用卡" if credit else "借记卡"
        if kind and label != kind:
            stop("与前页的卡种不同")
        kind = label
        m = re.search(r"卡号:?(\d{12,22})户名", whole)
        if not m:
            stop("无法校验卡号")
        if card and card != m[1]:
            stop("与前页的卡号不同")
        card = m[1]
        heads = (
            ["入账日期", "收支", "入账币种", "入账金额", "账户余额", "摘要", "交易场所"]
            if credit
            else ["交易日期", "币种", "摘要", "收入/支出金额", "余额", "渠道"]
        )
        try:
            header = next(i for i, s in enumerate(text) if all(x in s for x in heads if x != "收支"))
            owner = re.search(r"户名:([^\n]+?)起止日期", whole)
            owner = owner[1].strip() if owner else ""
            footer = next(i for i, s in enumerate(text) if "本页支出算术合计:" in s)
            expected = int(re.search(r"本页交易笔数:(\d+)", whole)[1])
            out = cents(re.search("本页支出算术合计:(" + _MONEY + ")", whole)[1])
            inc = cents(re.search("本页收入算术合计:(" + _MONEY + ")", whole)[1])
            coords = {s: (a + b) / 2 for a, b, s in scan[header][1]}
            if credit and "收支" not in coords and 0 < header < len(scan) - 1:
                top = [(a + b) / 2 for a, b, s in scan[header - 1][1] if s == "收"]
                bottom = [(a + b) / 2 for a, b, s in scan[header + 1][1] if s == "支"]
                if len(top) == len(bottom) == 1 and abs(top[0] - bottom[0]) < 3:
                    coords["收支"] = top[0]
            if any(x not in coords for x in heads):
                stop("列位置不明确")
        except (StopIteration, TypeError, IndexError):
            stop("没有完整的工行表头或页尾合计")
        number = re.search(r"共(\d+)页第(\d+)页", whole)
        if number and (int(number[1]) != len(pages) or int(number[2]) != pg):
            stop("页码不连续，请使用完整 PDF")

        def col(ws, name, span=27):
            x = coords[name]
            return cell(ws, x - span, x + span)

        body = scan[header + 1 : footer]
        dates = [i for i, (_, ws) in enumerate(body) if re.fullmatch(r"\d{4}-\d\d-\d\d", col(ws, heads[0], 20))]
        if len(dates) != expected:
            stop(f"日期行数与页尾不符（识别 {len(dates)} 笔，原表 {expected} 笔）")
        part = []
        for i in dates:
            y = body[i][0]
            band = [ws for yy, ws in body if -3.2 <= yy - y <= 10.2]

            def joined(h, span=27):
                return "".join(col(ws, h, span) for ws in band)

            try:
                dt = date.fromisoformat(col(body[i][1], heads[0], 20)).isoformat()
                stamp = joined(heads[0], 20)[10:]
                if not re.fullmatch(r"\d\d:\d\d:\d\d", stamp):
                    stop("交易时间不完整")
                cur = joined("入账币种" if credit else "币种", 15)
                if cur not in ("人民币", "CNY", "RMB"):
                    stop("包含非人民币或未知币种，请分币种导出")
                if credit:
                    dr = joined("收支", 11)
                    if dr not in ("借", "贷"):
                        stop("借贷方向不明确")
                    booked = cents(joined("入账金额", 36))
                    if booked < 0:
                        stop("出现特殊冲销符号，请人工核对")
                    amount = booked * (-1 if dr == "借" else 1)
                    bal_text = joined("账户余额", 32 if "对方户名" in coords else 38)
                    bal = cents(bal_text) if bal_text or "对方户名" not in coords else None
                    detail = joined("交易场所", 66)
                else:
                    amount = cents(joined("收入/支出金额", 46))
                    bal = cents(joined("余额", 43))
                    detail = joined("渠道", 35)
                desc = joined("摘要", 22)
                party = joined("对方户名", 22 if credit else 32) if "对方户名" in coords else ""
                number_field = joined("对方账号", 22 if credit else 29) if "对方账号" in coords else ""
                last = re.search(r"(\d{4})$", number_field)
                if not amount:
                    stop("有零金额记录，请核对")
            except (ValueError, KeyError) as e:
                if str(e).startswith("第 "):
                    raise
                stop(f"第 {len(part) + 1} 笔的日期或金额不完整")
            derived = bal is None
            if derived:
                prev = part[-1] if part else (rows[-1] if rows else None)
                if not credit or not prev or prev["date"] > dt:
                    stop("缺失余额，没有可用的连续起点")
                bal = prev["balance"] + amount
            key = f"icbc-v1|{kind}|{card[-4:]}|{dt}|{stamp}|{amount}|{bal}"
            counts[key] += 1
            finger = hashlib.sha256((key + "|" + str(counts[key])).encode()).hexdigest()
            # Entries like card repayments change balances, without being new income.
            exclude = (credit and desc in ("转帐", "转账", "还款")) or (
                not credit
                and desc in ("还款", "银证", "银证转账", "ATM存款", "ATM取款", "微信零钱提现", "余额宝提现")
            )
            part.append(
                dict(
                    date=dt,
                    clock=stamp,
                    amount=amount,
                    balance=bal,
                    cat=desc or "其他",
                    note=mask(detail),
                    bank_party=mask(party or (detail if credit else "")),
                    inferred_balance=derived,
                    detailed_icbc="对方户名" in coords,
                    named_party=bool(party and party not in ("-", "--")),
                    own_name=bool(owner and owner == party),
                    other_last=last[1] if last else "",
                    finger=finger,
                    exclude=exclude,
                    page=pg,
                )
            )
        if sum(max(0, r["amount"]) for r in part) != inc or sum(max(0, -r["amount"]) for r in part) != abs(out):
            stop("收支金额与银行合计不一致")
        rows.extend(part)
    if not rows:
        raise ValueError("文件中没有交易。")

    missing = [i for i, x in enumerate(rows) if x.get("inferred_balance")]
    if missing and (
        missing != [len(rows) - 2, len(rows) - 1]
        or len(rows) < 3
        or rows[-3]["balance"] != 0
        or rows[-1]["balance"] != 0
        or rows[-1]["amount"] != -rows[-2]["amount"]
    ):
        raise ValueError("信用卡余额缺失且尾部无法勾稽，请核对完整账单。")

    def reconciled(items):
        return all(a["balance"] + b["amount"] == b["balance"] for a, b in zip(items, items[1:]))

    if not reconciled(rows):
        if reconciled(rows[::-1]):
            rows.reverse()
        else:
            raise ValueError("账户余额不连续，请确认文件来自同一人民币账户且没有按类型筛选。尚未入账。")
    return dict(
        kind=kind,
        last=card[-4:],
        rows=rows,
        pages=len(pages),
        opening=rows[0]["balance"] - rows[0]["amount"],
        closing=rows[-1]["balance"],
    )


def bank_rows(statement, book):
    seen = {t.get("finger") for t in book["tx"]}
    return [r for r in statement["rows"] if r["finger"] not in seen]


def parse_statement(pages):
    """Route by document heading, never by the original file name."""
    if not pages:
        raise ValueError("PDF 不含任何页面。")
    header = "".join(s for _, ws in pages[0][1][:6] for _, _, s in ws)
    if "中国银行交易流水明细清单" in header:
        return boc_statement(pages)
    if "农业银行账户活期交易明细清单" in header:
        return abc_statement(pages)
    if "工商银行借记账户历史明细" in header or "工商银行信用卡历史明细" in header:
        return dict(icbc(pages), bank="工行", zeros=0)
    from extra_banks import statement

    return statement(pages)


def abc_statement(pages):
    """ABC demand-deposit statement. Reconcile every row including zero tax entries."""
    from datetime import datetime

    account = None
    all_rows = []
    seen = Counter()
    period = None
    for pg, (_, scan) in enumerate(pages, 1):

        def stop(why):
            raise ValueError(f"农行第 {pg} 页{why}，未写入流水。")

        texts = ["".join(s for _, _, s in ws) for _, ws in scan]
        head = "\n".join(texts[:5])
        if "中国农业银行账户活期交易明细清单" not in head:
            stop("缺少清单标题")
        card = re.search(r"账户:(\d{12,22})", head)
        if not card or (account and account != card[1]):
            stop("无法核对账户或多页账户不一致")
        account = card[1]
        if not re.search(r"币种:(人民币|CNY|RMB)", head):
            stop("非人民币或未知币种")
        dates = re.search(r"起止日期:(\d{8})[-—至](\d{8})", head)
        if not dates or (period and dates.groups() != period):
            stop("起止日期不完整或各页不同")
        period = dates.groups()
        if not any(s == f"第{pg}页,共{len(pages)}页" for s in texts[-3:]):
            stop("页码不连续，请提供完整文件")
        header = next(
            (
                i
                for i, t in enumerate(texts)
                if "交易日期交易时间交易摘要交易金额本次余额对手信息日志号交易渠道交易附言" in t
            ),
            None,
        )
        if header is None:
            stop("缺少必要表头")
        # Header and data use a common left alignment. Preserve continuations within their columns.
        hwords = scan[header][1]
        coords = {s: x for x, _, s in hwords}
        try:
            starts = [
                coords[k] - 2 for k in ("交易日期", "交易时间", "交易摘要", "交易金额", "本次余额", "对手信息")
            ]
            starts.append(min(x for x, _, s in hwords if s.startswith("日")))
            starts.extend([coords[k] - 2 for k in ("交易渠道", "交易附言")])
        except (KeyError, ValueError):
            stop("列位置不明确")
        starts[6] -= 2
        if not all(b > a for a, b in zip(starts, starts[1:])):
            stop("表头顺序异常")

        def cols(ws):
            return [
                "".join(s for x, _, s in ws if left <= x < right)
                for left, right in zip(starts, starts[1:] + [float("inf")])
            ]

        groups = []
        for j in range(header + 1, len(scan)):
            if texts[j].startswith("该交易明细") or re.fullmatch(r"第\d+页,共\d+页", texts[j]):
                break
            y, ws = scan[j]
            fields = cols(ws)
            if fields[0]:
                if not re.fullmatch(r"\d{8}", fields[0]):
                    stop("交易日期格式无法识别")
                groups.append((y, fields))
            elif groups and y - groups[-1][0] < 12:
                for idx, value in enumerate(fields):
                    groups[-1][1][idx] += value
            elif any(fields):
                stop("存在无法归属的交易行")
        if not groups:
            stop("没有可核对的明细行")
        for idx, (_, fields) in enumerate(groups, 1):
            day, tm, cat, amount, balance, other, log, channel, note = fields
            try:
                dt = datetime.strptime(day, "%Y%m%d").date().isoformat()
                if not min(period) <= day <= max(period):
                    raise ValueError()
                if tm and not re.fullmatch(r"\d{6}", tm):
                    raise ValueError()
                clock = datetime.strptime(tm, "%H%M%S").strftime("%H:%M:%S") if tm else ""
                if not amount.startswith(("+", "-")):
                    raise ValueError()
                amount = cents(amount)
                bal = cents(balance)
            except ValueError:
                stop(f"第 {idx} 行日期、时间或金额不完整")
            # Do not store full account / journal numbers, or the original PDF.
            key = f"abc-v1|{account}|{day}|{tm}|{log}|{amount}|{bal}"
            seen[key] += 1
            finger = hashlib.sha256((key + "|" + str(seen[key])).encode()).hexdigest()
            parts = []
            for detail in (channel, other, note):
                if detail not in ("", "-", "--", cat) and detail not in parts:
                    parts.append(detail)
            all_rows.append(
                dict(
                    date=dt,
                    clock=clock,
                    amount=amount,
                    balance=bal,
                    cat=cat or "其他",
                    note=mask(" · ".join(parts)),
                    bank_party=mask(other),
                    finger=finger,
                    exclude=cat in ("信用卡还款", "银证转账", "现金存入", "现金支取"),
                    page=pg,
                )
            )

    def valid(rows):
        return all(
            a["date"] <= b["date"] and a["balance"] + b["amount"] == b["balance"] for a, b in zip(rows, rows[1:])
        )

    if not all_rows:
        raise ValueError("农行文件中没有交易。")
    if valid(all_rows[::-1]):
        all_rows.reverse()
    elif not valid(all_rows):
        raise ValueError("农行逐笔余额或日期不连续，请使用未筛选的完整流水。未入账。")
    rows = [r for r in all_rows if r["amount"]]
    return dict(
        bank="农行",
        kind="借记卡",
        last=account[-4:],
        rows=rows,
        pages=len(pages),
        zeros=len(all_rows) - len(rows),
        opening=all_rows[0]["balance"] - all_rows[0]["amount"],
        closing=all_rows[-1]["balance"],
    )


def boc_statement(pages):
    """Bank of China, landscape debit card statement. Verify page totals before merging."""
    from datetime import time
    from bisect import bisect_right

    edges = (94, 154, 207, 272, 338, 389, 442, 516, 590, 664, 737)
    titles = "记账日期 记账时间 币别 金额 余额 交易名称 渠道 网点名称 附言 对方账户名 对方卡号/账号 对方开户行".split()
    result = []
    identity = None
    for pg, ((width, height), scan) in enumerate(pages, 1):

        def fail(msg):
            raise ValueError(f"中行第 {pg} 页{msg}，请提供完整的人民币借记卡明细。")

        def fields(words):
            cols = [""] * 12
            for x, end, s in words:
                k = bisect_right(edges, x)
                if k != bisect_right(edges, end):
                    fail("存在跨列文字")
                cols[k] += s
            return cols

        texts = ["".join(s for _, _, s in ws) for y, ws in scan]
        if (
            abs(width - 842) > 2
            or len(scan) < 8
            or texts[0] != "中国银行交易流水明细清单"
            or fields(scan[4][1]) != titles
        ):
            fail("版式或表头不匹配")
        h = re.fullmatch(
            r"交易区间:(\d{4}-\d\d-\d\d)至(\d{4}-\d\d-\d\d)客户姓名:(.+?)页数:(\d+)/(\d+)", texts[1]
        )
        a = re.fullmatch(
            r"借记卡号:(\d{12,22})借方发生数:(" + _MONEY + r")贷方发生数:(" + _MONEY + r")行数:(\d+)", texts[2]
        )
        b = re.match(r"账号:(\d{8,22})按收支筛选:全部按币种筛选:(全部|人民币)打印时间:", texts[3])
        if not h or not a or not b:
            fail("缺少完整的账户、区间或借贷合计")
        if int(h[4]) != pg or int(h[5]) != len(pages) or texts[-1] != f"第{pg}页/共{len(pages)}页":
            fail("页码不连续")
        start, end, owner = h[1], h[2], h[3]
        card = a[1]
        if date.fromisoformat(start) > date.fromisoformat(end):
            fail("交易区间错误")
        signature = (start, end, owner, card, b[1])
        if identity and signature != identity:
            fail("账户或区间不一致")
        identity = signature
        stop = next((i for i, t in enumerate(texts) if re.fullmatch(r"-+END-+", t)), None)
        if not stop or stop < 5 or any(re.match(r"\d{4}-\d\d-", t) for t in texts[stop + 1 :]):
            fail("结束标识异常")
        groups = []
        for y, words in scan[5:stop]:
            cols = fields(words)
            if cols[0]:
                groups.append((y, cols))
            elif groups and 0 < y - groups[-1][0] <= 10 and not any(cols[:5]):
                for i, s in enumerate(cols):
                    groups[-1][1][i] += s
            else:
                fail("有无法归属的续行")
        if len(groups) != int(a[4]) or not groups:
            fail("行数与表头不符")
        batch = []
        for n, (_, cols) in enumerate(groups, 1):
            day, clock, currency, val, balance, cat, channel, branch, memo, peer, number, bank = cols
            if currency != "人民币":
                fail(f"第 {n} 行非人民币")
            try:
                if (
                    date.fromisoformat(day).isoformat() != day
                    or not start <= day <= end
                    or time.fromisoformat(clock).isoformat() != clock
                    or not cat
                ):
                    raise ValueError()
                amount = cents(val)
                bal = cents(balance)
            except ValueError:
                fail(f"第 {n} 行日期、时间或金额异常")
            peer = mask(peer.strip("-"))
            notes = [mask(s.strip("-")) for s in (memo, peer, channel) if s.strip("-") and s != cat]
            key = f"boc-v1|{card}|{day}|{clock}|{amount}|{bal}"
            batch.append(
                dict(
                    date=day,
                    clock=clock,
                    amount=amount,
                    balance=bal,
                    cat=cat,
                    note=" · ".join(dict.fromkeys(notes))[:130],
                    bank_party=peer,
                    finger=hashlib.sha256(key.encode()).hexdigest(),
                    exclude=cat in ("网上快捷提现", "银行理财申购扣款", "信用卡还款", "现金存入", "现金支取"),
                    page=pg,
                    detailed_boc=True,
                    named_party=bool(peer),
                    own_name=bool(peer == owner and cat == "跨行转账"),
                    other_last=number[-4:] if re.fullmatch(r"\d{12,22}", number) else "",
                    inferred_balance=False,
                )
            )
        if sum(max(0, -r["amount"]) for r in batch) != abs(cents(a[2])) or sum(
            max(0, r["amount"]) for r in batch
        ) != cents(a[3]):
            fail("借贷合计不符")
        result.extend(batch)

    def valid(seq):
        return all(
            x["date"] <= y["date"] and x["balance"] + y["amount"] == y["balance"] for x, y in zip(seq, seq[1:])
        )

    if valid(result[::-1]):
        result.reverse()
    elif not valid(result):
        raise ValueError("中行逐笔余额或日期不连续，未入账。")
    rows = [r for r in result if r["amount"]]
    if not rows or len({r["finger"] for r in rows}) != len(rows):
        raise ValueError("中行明细为空或有无法区分的重复交易。")
    return dict(
        bank="中行",
        kind="借记卡",
        last=card[-4:],
        pages=len(pages),
        rows=rows,
        zeros=len(result) - len(rows),
        opening=result[0]["balance"] - result[0]["amount"],
        closing=result[-1]["balance"],
        period=[start, end],
    )
