"""Read supported credit statement HTML as inert text. No remote resources or attachment execution."""

from collections import Counter, defaultdict
from datetime import date
from email import policy, message_from_bytes
from html.parser import HTMLParser
from pathlib import Path
import hashlib, re, unicodedata, calendar
from bankpdf import mask, cents

BANKS = {
    "工商银行": "工行",
    "金穗信用卡": "农行",
    "农业银行": "农行",
    "建设银行": "建设银行",
    "交通银行": "交通银行",
    "招商银行": "招商银行",
    "民生信用卡": "民生银行",
    "民生银行": "民生银行",
    "兴业银行": "兴业银行",
    "邮储银行": "邮储银行",
    "华夏信用卡": "华夏银行",
    "上海银行": "上海银行",
    "广发银行": "广发银行",
}


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.rows = []
        self.text = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.skip += 1
        if tag == "tr":
            self.stack.append([])
        if tag in ("td", "th") and self.stack:
            self.stack[-1].append("")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        if tag == "tr" and self.stack:
            self.rows.append([s.strip() for s in self.stack.pop()])

    def handle_data(self, s):
        if self.skip or not s.strip():
            return
        s = unicodedata.normalize("NFKC", s).strip().replace("−", "-")
        self.text.append(s)
        if self.stack and self.stack[-1]:
            self.stack[-1][-1] += s


def ensure(flag):
    if not flag:
        raise ValueError(
            "邮件没有可核实的逐笔明细，或版式、币种、日期和卡尾号不完整。请选银行原始 EML 邮件，不支持只有链接的摘要。"
        )


def parse(path):
    path = Path(path)
    ensure(path.stat().st_size <= 15 * 1024**2)
    msg = message_from_bytes(path.read_bytes(), policy=policy.default)
    subject = str(msg["subject"])
    banks = {v for k, v in BANKS.items() if k in subject}
    ensure(len(banks) == 1 and ("账单" in subject or "对账" in subject))
    bank = banks.pop()
    part = msg.get_body(preferencelist=("html",))
    ensure(part)
    doc = Table()
    doc.feed(part.get_content())
    doc.close()
    text = " ".join(doc.text)
    ensure("信用卡" in text.replace(" ", "") or (bank == "农行" and "支出为-" in text))
    compact = re.sub(r"\s+", "", text)
    cycle = re.search(
        r"(20\d\d)[/年-]?(\d{1,2})[/月-]?(\d{1,2})日?[-—至](20\d\d)[/年-]?(\d{1,2})[/月-]?(\d{1,2})日?", compact
    )
    if cycle:
        y, m, d = map(int, cycle.groups()[3:])
        end = date(y, m, d)
    else:
        month = re.search(r"(20\d\d)[年/](\d{1,2})[月)]", compact)
        ensure(month)
        y, m = map(int, month.groups())
        end = date(y, m, calendar.monthrange(y, m)[1])

    def when(s):
        s = re.sub(r"\s*\d\d:\d\d$", "", s)
        s = re.sub(r"[年/月日-]", "", s)
        if len(s) == 4:
            s = str(end.year - int(int(s[:2]) > end.month)) + s
        if len(s) == 6:
            s = "20" + s
        ensure(re.fullmatch(r"\d{8}", s))
        dt = date.fromisoformat(s)
        ensure(abs((end - dt).days) < 100)
        return dt.isoformat()

    data = defaultdict(list)
    occurrence = Counter()
    ignored = 0

    def add(i, ts, number, desc, amt):
        nonlocal ignored
        if amt.startswith("$") or amt.endswith("/USD"):
            ignored += 1
            return
        dt = when(ts)
        ensure(desc and re.fullmatch(r"\d{4}", number))
        amt = amt.replace("¥", "").replace("CNY", "").replace("/", "").strip()
        v = cents(amt)
        if not v:
            return
        if bank == "农行":
            v = -v
        pay = v < 0 and "还款" in desc and "手续费" not in desc
        cat = "信用卡还款" if pay else "退款" if v < 0 else "分期手续费" if "手续费" in desc else "信用卡消费"
        title = mask(desc)
        key = f"cc-eml-v1|{bank}|{number}|{dt}|{v}|{title}"
        occurrence[key] += 1
        finger = hashlib.sha256((key + "|" + str(occurrence[key])).encode()).hexdigest()
        data[number].append(
            dict(
                date=dt,
                clock="",
                amount=-v,
                cat=cat,
                note=title,
                bank_party=title,
                finger=finger,
                exclude=pay,
                page=i,
                sheet_line=True,
                email_card=True,
            )
        )

    cards = set(re.findall(r"\d{4,8}\*{3,12}(\d{4})(?!\d)", text))

    def only():
        ensure(len(cards) == 1)
        return next(iter(cards))

    section = None
    if bank == "民生银行":
        tokens = doc.text
        for j, s in enumerate(tokens):
            if (
                re.fullmatch(r"\d\d/\d\d", s)
                and j + 1 < len(tokens)
                and re.fullmatch(r"\d\d/\d\d", tokens[j + 1])
            ):
                ensure(j + 4 < len(tokens))
                add(j, s, tokens[j + 4], tokens[j + 2], tokens[j + 3])
            elif re.match(r"^\d\d/\d\d\d\d/\d\d", s):
                ensure(j + 3 < len(tokens) and s.endswith(tokens[j + 2] + tokens[j + 3]))
                add(j, s[:5], tokens[j + 3], tokens[j + 1], tokens[j + 2])
    elif bank == "华夏银行":
        tokens = doc.text
        for j, s in enumerate(tokens):
            if (
                re.fullmatch(r"\d\d/\d\d", s)
                and j + 1 < len(tokens)
                and re.fullmatch(r"\d\d/\d\d", tokens[j + 1])
            ):
                ensure(j + 4 < len(tokens))
                add(j, s, tokens[j + 3], tokens[j + 2], tokens[j + 4])
    if bank == "广发银行":
        current = None
        for n, token in enumerate(doc.text, 1):
            match = re.search(r"卡号:\d{4,8}\*{3,12}(\d{4})", token)
            if match:
                current = match[1]
            if re.match(r"^20\d\d/\d\d/\d\d ", token):
                fields = token.split()
                ensure(current and len(fields) >= 7 and fields[-1] == "人民币")
                add(n, fields[0], current, " ".join(fields[2:-4]), fields[-2])
    for n, c in enumerate(doc.rows, 1):
        if not c:
            continue
        t = "".join(c)
        if bank == "工行" and len(c) >= 3 and re.fullmatch(r"\d{4}", c[0]) and re.match(r"20\d\d-", c[1]):
            ensure(len(c) == 7 and re.fullmatch(r"[\d,.]+/RMB\((存入|支出)\)", c[-1]))
            add(n, c[1], c[0], c[3] + " " + c[4], ("-" if "存入" in c[-1] else "") + c[-1].split("/")[0])
        elif (
            bank == "农行"
            and len(c) >= 2
            and (re.fullmatch(r"\d{6,8}", c[0]) or not c[0] and re.fullmatch(r"\d{8}", c[1]))
        ):
            if len(c) == 7 and not c[0]:
                c.insert(5, "")
            if len(c) == 8:
                add(n, c[1], c[3] or only(), c[4] + " " + c[5], c[7])
            elif len(c) == 6:
                add(n, c[0], c[2] or only(), c[3], c[5])
            else:
                ensure(False)
        elif bank == "建设银行" and re.match(r"20\d\d-\d\d-", c[0]):
            ensure(len(c) == 8 and c[6] == "CNY")
            add(n, c[0], c[2], c[3], c[7])
        elif bank == "交通银行":
            if "费用返还明细" in t:
                section = "-"
            elif "其他费用明细" in t:
                section = ""
            elif len(c) > 1 and re.fullmatch(r"\d\d/\d\d", c[1]):
                ensure(len(c) == 7 and section is not None and c[6].startswith("CNY"))
                add(n, c[1], c[3], c[4], section + c[6])
        elif bank == "招商银行" and len(c) > 2 and re.fullmatch(r"\d{4}", c[2]):
            ensure(len(c) == 8 and c[4].startswith(("¥", "$")))
            add(n, c[1] or c[2], c[5], c[3], c[4])
        elif bank == "兴业银行" and re.match(r"20\d\d-\d\d-", c[0]):
            numbers = set(re.findall(r"卡号末四位:?(\d{4})", compact))
            ensure(len(numbers) == 1 and len(c) == 5 and "Amount(RMB)" in compact)
            add(n, c[0], next(iter(numbers)), c[2], c[4])
        elif bank == "上海银行" and re.fullmatch(r"20\d\d年\d\d月\d\d日", c[0]):
            ensure(len(c) == 5 and c[3][-1] in "+-")
            add(n, c[0], c[4], c[2], c[3][-1] + c[3][:-1])
        elif bank == "邮储银行" and re.fullmatch(r"20\d{6}", c[0]):
            ensure(len(c) == 7 and "¥" in c[3])
            add(n, c[0], c[4], c[2], c[3])
    ensure(data)
    result = []
    for number, rows in data.items():
        rows.sort(key=lambda x: x["date"])
        info = dict(
            bank=bank,
            kind="信用卡",
            last=number,
            rows=rows,
            opening=0,
            email_card=True,
            period=[rows[0]["date"], rows[-1]["date"]],
            ignored=ignored,
        )
        ignored = 0
        if bank == "农行" and cycle and len(data) == 1:
            due = re.search(r"到期还款日(\d{8})", compact)
            total = re.search(r"人民币\(CNY\)(-?[\d,]+\.\d\d)(-?[\d,]+\.\d\d)([\d,]+\.\d\d)", compact)
            if due and total and date.fromisoformat(due[1]) > end:
                info["bill"] = dict(
                    cut=end.isoformat(),
                    due=date.fromisoformat(due[1]).isoformat(),
                    amount=max(0, -cents(total[1])),
                )
                info["limit"] = cents(total[3])
                info["opening"] = -info["bill"]["amount"] - sum(r["amount"] for r in rows)
        result.append((info, info["period"]))
    return result
