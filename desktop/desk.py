import sys, copy, traceback, hashlib, calendar
import personal as pi
import savings as sp
import overview as ov
from collections import Counter
from datetime import datetime
from PySide6.QtCore import (
    Qt,
    QEvent,
    QSettings,
    QItemSelectionModel,
    QRectF,
    QPointF,
    QDate,
    QLockFile,
    QTimer,
    QSize,
    QCollator,
    QLocale,
)
from PySide6.QtGui import (
    QPainter,
    QPainterPath,
    QColor,
    QPen,
    QLinearGradient,
    QFont,
    QIcon,
    QPixmap,
    QFontMetrics,
)
from PySide6.QtWidgets import *
from engine import *
import recurring as rec
import billbudget as bb
import portfolio as pf
import breakdown as bd
import incomes
import fixedassets as fa
import credit as cc
import contacts
import ownmoves as om
from spending import purpose

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
TOOL = (
    Path(__file__).resolve().with_name("ezimport.exe")
    if getattr(sys, "frozen", False)
    else Path(os.environ.get("EZ_TOOL", ROOT / "ezimport.exe"))
)
DB = ROOT / "Data" / "账本.ezpf"
TEAL = "#067963"
INK = "#163332"
MUTED = "#647b7c"
RED = "#c24432"
GOLD = "#b26a16"
BLUE = "#4769c5"
sheetstyle = """
QWidget{font-family:"Microsoft YaHei UI";font-size:14px;color:#173536}
QMainWindow,QDialog,QScrollArea#scroll,QWidget#page{background:#f2f6f5}
QLabel{background:transparent;border:0}
QFrame#card{background:white;border:1px solid #e0e8e6;border-radius:14px}
QFrame#nav{background:#102f31}
QPushButton{background:white;border:1px solid #d8e3e0;border-radius:8px;padding:8px 15px;font-weight:500}
QPushButton:hover{background:#ecf8f3;color:#007564;border-color:#99cbbf}
QPushButton#primary,QPushButton#paymentLink{background:#087b66;color:white;border-color:#087b66;font-weight:bold}
QPushButton#primary:hover,QPushButton#paymentLink:hover{background:#05604e}
QPushButton#danger{color:#bc4231}
QPushButton#flat{color:#087b66;border:0;background:transparent;padding:6px}
QPushButton#flat:hover{background:#e8f6f1}
QPushButton#side{color:#bfd4d2;background:transparent;border:none;text-align:left;padding:4px 15px;border-radius:9px}
QPushButton#side:hover{background:#1c4144}
QPushButton#side:checked{background:#235452;color:white;font-weight:bold}
QPushButton:disabled,QPushButton#paymentLink:disabled,QPushButton#primary:disabled{color:#9daaaa;background:#eff3f2;border-color:#edf1f0}
QLineEdit,QDateEdit,QComboBox,QSpinBox,QDoubleSpinBox{background:white;min-height:24px;border:1px solid #cbdad6;border-radius:7px;padding:5px 10px;selection-background-color:#087b66}
QLineEdit:focus,QDateEdit:focus,QComboBox:focus,QDoubleSpinBox:focus,QSpinBox:focus{border-color:#09896f}
QComboBox QAbstractItemView{background:white;selection-background-color:#d7f3ec;selection-color:#006b5b}
QTableWidget{border:0;background:white;outline:none;gridline-color:#edf2f1;selection-background-color:#def4ed;selection-color:#0a594e}
QTableWidget::item{padding:0 7px;border-bottom:1px solid #edf1f0}
QHeaderView::section{background:#f3f7f6;color:#566e6d;padding:9px;border:none;font-size:13px}
QProgressBar{height:7px;max-height:7px;border:0;background:#eaf0ee;border-radius:3px}
QProgressBar::chunk{background:#169e81;border-radius:3px}
QScrollArea{border:0}
QScrollBar:vertical{border:0;background:transparent;width:10px;margin:0}
QScrollBar::handle:vertical{border-radius:5px;background:#cedcd9;min-height:40px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QToolTip{background:white;border:1px solid #d9e8e3;padding:5px}
"""


def lab(s, size=14, color=INK, bold=False, wrap=False):
    w = QLabel(str(s))
    w.setTextFormat(Qt.PlainText)
    w.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{700 if bold else 400};")
    w.setWordWrap(wrap)
    return w


def btn(s, fn, style=""):
    b = QPushButton(s)
    b.setObjectName(style)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    b.clicked.connect(lambda checked=False: fn())
    return b


def put(l, *items):
    for x in items:
        if x is None:
            l.addStretch()
        elif isinstance(x, QLayout):
            l.addLayout(x)
        elif isinstance(x, int):
            l.addSpacing(x)
        else:
            l.addWidget(x)
    return l


def row(*items):
    l = QHBoxLayout()
    l.setContentsMargins(0, 0, 0, 0)
    l.setSpacing(10)
    return put(l, *items)


def box(gap=12, pad=19):
    f = QFrame()
    f.setObjectName("card")
    l = QVBoxLayout(f)
    l.setContentsMargins(pad, pad, pad, pad)
    l.setSpacing(gap)
    return f, l


def hint(s):
    return lab(s, 13, MUTED, False, True)


def bar(r):
    w = QProgressBar()
    w.setTextVisible(False)
    w.setRange(0, 1000)
    w.setValue(max(0, min(1000, int(1000 * r))))
    w.setFixedHeight(7)
    return w


def meter(title, value, r, color=TEAL):
    v = QVBoxLayout()
    v.setSpacing(7)
    p = bar(r)
    p.setStyleSheet("QProgressBar::chunk{background:" + color + ";border-radius:3px}")
    put(v, row(lab(title), None, lab(value, 13, color, True)), p)
    return v


def metrics(*args):
    l = row()
    for name, val, sub, color, *action in args:
        if action:
            c = btn("", action[0], "balanceLink")
            c.setAccessibleName(name + "，查看账户余额")
            c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            c.setStyleSheet(
                "QPushButton#balanceLink{background:#f6fffc;border:1px solid #acd9ca;border-radius:14px;padding:0} QPushButton#balanceLink:hover,QPushButton#balanceLink:focus{background:#e3f7f0;border-color:#078975}"
            )
            v = QVBoxLayout(c)
            v.setContentsMargins(16, 16, 16, 16)
            v.setSpacing(6)
        else:
            c, v = box(6, 16)
        val = str(val)
        x = lab(val, 22 if len(val) <= 10 else (17 if len(val) <= 13 else 14), color, True)
        x.setToolTip(val)
        x.setMinimumWidth(1)
        put(v, lab(name, 13, TEAL if action else MUTED, bool(action)), x, lab(sub, 12, MUTED))
        if action:
            for label in c.findChildren(QLabel):
                label.setAttribute(Qt.WA_TransparentForMouseEvents)
        l.addWidget(c, 1)
    return l


class BatchGrid(QTableWidget):
    """A plain click toggles one row. Keep the standard Shift range selection."""

    def selectionCommand(self, index, event=None):
        if index.isValid() and event is not None:
            if (
                event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease)
                and event.button() == Qt.LeftButton
                and not event.modifiers()
            ):
                if event.type() == QEvent.MouseButtonRelease:
                    return QItemSelectionModel.NoUpdate
                return QItemSelectionModel.Toggle | QItemSelectionModel.Rows
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space:
                return QItemSelectionModel.Toggle | QItemSelectionModel.Rows
        return super().selectionCommand(index, event)


def table(head, rows, callback=None, height=360, check=False, grid_type=QTableWidget):
    t = grid_type(len(rows), len(head))
    t.setHorizontalHeaderLabels(head)
    t.setShowGrid(False)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(42)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setMinimumHeight(height)
    h = t.horizontalHeader()
    h.setMinimumSectionSize(76)
    h.setSectionResizeMode(QHeaderView.Stretch)
    for i, values in enumerate(rows):
        for j, value in enumerate(values):
            color = None
            if isinstance(value, tuple):
                value, color = value
            x = QTableWidgetItem(str(value))
            x.setToolTip(str(value))
            x.setTextAlignment(Qt.AlignCenter)
            if color:
                x.setForeground(QColor(color))
            if j == 0 and check:
                x.setCheckState(Qt.Checked)
            t.setItem(i, j, x)
    for j in range(len(head)):
        if any(len(str(v[j][0] if isinstance(v[j], tuple) else v[j])) > 11 for v in rows[:100]):
            h.setSectionResizeMode(j, QHeaderView.Interactive)
            t.setColumnWidth(j, 153)
    if callback:
        t.cellDoubleClicked.connect(lambda i, j: callback(i))
    return t


def message(parent, s):
    QMessageBox.information(parent, "智财 · 个人财务", str(s))


def confirm(parent, s):
    return (
        QMessageBox.question(parent, "请确认", s, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        == QMessageBox.Yes
    )


def modal(parent, title):
    w = QDialog(parent)
    w.setWindowTitle(title)
    w.setMinimumWidth(445)
    v = QVBoxLayout(w)
    v.setContentsMargins(24, 21, 24, 21)
    v.setSpacing(15)
    v.addWidget(lab(title, 20, INK, True))
    return w, v


def ask(parent, title, fields, note="", test=None):
    w, v = modal(parent, title)
    if note:
        v.addWidget(hint(note))
    layout = QFormLayout()
    layout.setVerticalSpacing(12)
    layout.setHorizontalSpacing(18)
    layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    elements = {}
    for key, name, typ, default in fields:
        if isinstance(typ, list):
            a = QComboBox()
            a.setEditable(key == "cat")
            a.addItems(typ)
            if default != None:
                a.setCurrentText(str(default))
        elif typ in ("date", "month"):
            dt = str(default) + ("-01" if typ == "month" else "")
            a = QDateEdit(QDate.fromString(dt, "yyyy-MM-dd"))
            a.setCalendarPopup(True)
            a.setDisplayFormat("yyyy-MM" if typ == "month" else "yyyy-MM-dd")
        elif isinstance(typ, tuple):
            a = QDoubleSpinBox() if len(typ) == 3 else QSpinBox()
            a.setRange(*typ[:2])
            if len(typ) == 3:
                a.setDecimals(typ[2])
                a.setSingleStep(0.1)
            a.setValue(default)
            a.setKeyboardTracking(False)
        else:
            a = QLineEdit()
            a.setMaxLength(150 if typ == "note" else 128 if typ == "pass" else 55)
            if typ in ("money", "signed", "positive"):
                a.setText(f"{default / 100:.2f}" if default else "")
                a.setPlaceholderText("0.00")
            else:
                a.setText(str(default or ""))
            if typ == "pass":
                a.setEchoMode(QLineEdit.Password)
        elements[key] = a
        layout.addRow(name, a)
    v.addLayout(layout)
    if "dst" in elements and "kind" in elements:
        k = elements["kind"]
        k.currentTextChanged.connect(lambda s: elements["dst"].setEnabled(s == "转账"))
        elements["dst"].setEnabled(k.currentText() == "转账")
    result = {}

    def commit():
        try:
            for key, name, typ, _ in fields:
                a = elements[key]
                if isinstance(typ, list):
                    x = a.currentText().strip()
                elif typ in ("date", "month"):
                    x = a.date().toString(a.displayFormat())
                elif isinstance(typ, tuple):
                    x = a.value()
                elif typ in ("money", "signed", "positive"):
                    x = fen(a.text() or 0)
                    if (typ == "money" and x < 0) or (typ == "positive" and x <= 0):
                        raise ValueError(name + " 超出范围")
                else:
                    x = a.text() if typ == "pass" else a.text().strip()
                if x == "" and typ not in ("note", "pass"):
                    raise ValueError("请填写" + name)
                result[key] = x
            if test:
                test(result)
            w.accept()
        except Exception as e:
            message(w, str(e))

    v.addLayout(row(None, btn("取消", w.reject), btn("确认", commit, "primary")))
    return result if w.exec() else None


def require(b, s):
    if not b:
        raise ValueError(s)


def fmt(v):
    return "¥ " + money(v)


def compact(x):
    return f"{x / 1e10:.1f}亿" if abs(x) >= 1e10 else f"{x / 1e6:.1f}万" if abs(x) >= 1e6 else f"{x / 100:,.0f}"


class Chart(QWidget):
    def __init__(self, ticks, lines, height=216, columns=False):
        super().__init__()
        self.ticks = ticks
        self.lines = lines
        self.columns = columns
        self.setMinimumHeight(height)
        self.setMouseTracking(True)

    def mouseMoveEvent(self, e):
        i = max(
            0, min(len(self.ticks) - 1, int((e.position().x() - 64) / (self.width() - 80) * len(self.ticks)))
        )
        self.setToolTip(self.ticks[i] + "\n" + "\n".join(k + "  " + fmt(y[i]) for k, y, c in self.lines))
        super().mouseMoveEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(12)
        p.setFont(f)
        W = self.width() - 86
        H = self.height() - 53
        a = [v for _, vs, _ in self.lines for v in vs] + [0]
        hi = max(a)
        lo = min(a)
        if hi == lo:
            hi = 10000

        def y(x):
            return 23 + (hi - x) * H / (hi - lo)

        n = len(self.ticks)
        step = W / n
        for j in range(5):
            x = lo + (hi - lo) * j / 4
            yy = int(y(x))
            p.setPen(QColor("#e6eeec"))
            p.drawLine(66, yy, 66 + W, yy)
            p.setPen(QColor(MUTED))
            p.drawText(0, yy - 10, 59, 20, Qt.AlignRight | Qt.AlignVCenter, compact(x))
        p.setPen(QColor("#afc9c2"))
        p.drawLine(66, int(y(0)), 66 + W, int(y(0)))
        for i, s in enumerate(self.ticks):
            if n <= 7 or (n <= 12 and step > 43) or i % math.ceil(n / 6) == 0:
                p.setPen(QColor(MUTED))
                p.drawText(
                    QRectF(
                        max(
                            32,
                            min(
                                66 + (step * (i + 0.5) if self.columns else i * W / max(1, n - 1)) - 36,
                                self.width() - 72,
                            ),
                        ),
                        25 + H,
                        72,
                        26,
                    ),
                    Qt.AlignCenter,
                    s[-2:] + "月" if self.columns and not s.endswith("月") else s,
                )
        for j, (name, vals, c) in enumerate(self.lines):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(75 + j * 115, 6), 4, 4)
            p.setPen(QColor(MUTED))
            p.drawText(86 + j * 115, 11, name)
            path = QPainterPath()
            for i, x in enumerate(vals):
                if self.columns:
                    w = min(26, step * 0.27)
                    xx = 66 + step * (i + 0.5) + (j - 1) * (w + 3)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(c))
                    p.drawRoundedRect(QRectF(xx, min(y(0), y(x)), w, abs(y(x) - y(0))), 3, 3)
                else:
                    xx = 66 + i * W / max(1, n - 1)
                    if i:
                        path.lineTo(xx, y(x))
                    else:
                        path.moveTo(xx, y(x))
            if not self.columns:
                if not j:
                    fill = QPainterPath(path)
                    fill.lineTo(66 + W, y(0))
                    fill.lineTo(66, y(0))
                    fill.closeSubpath()
                    grad = QLinearGradient(0, 23, 0, 23 + H)
                    grad.setColorAt(0, QColor("#370fa888"))
                    grad.setColorAt(1, QColor("#030fa888"))
                    p.fillPath(fill, grad)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(c), 2.6))
                p.drawPath(path)
        p.end()


from PySide6.QtSvg import QSvgRenderer


def icon(path, color, size=22):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>'
    pic = QPixmap(size * 2, size * 2)
    pic.fill(Qt.transparent)
    pic.setDevicePixelRatio(1)
    p = QPainter(pic)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    pic.setDevicePixelRatio(2)
    return QIcon(pic)


paths = [
    "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "M5 3h14v18l-3-2-4 2-4-2-3 2z M9 8h6 M9 12h5",
    "M3 7v12q0 2 2 2h15V7H3q0-2 2-2l12-2v4 M20 11h-6v5h6",
    "M12 3a9 9 0 1 0 9 9h-9z M16 2v6h6q-1-5-6-6",
    "M2 9l10-6 10 6H2z M5 12v6 M10 12v6 M14 12v6 M19 12v6 M3 21h18",
    "M21 12a9 9 0 1 1-9-9 M17 12a5 5 0 1 1-5-5 M12 12l9-9 M17 3v4h4",
    "M2 13h4l3-8 5 14 3-8 2 2h3",
    "M2 16l6-9 4 6 4-9 6 12 M3 20h18",
    "M4 6c0-5 16-5 16 0s-16 5-16 0v12c0 5 16 5 16 0V6 M4 12c0 5 16 5 16 0",
]
titles = [
    "财务总览",
    "收支明细",
    "资产负债",
    "月度预算",
    "贷款规划",
    "储蓄目标",
    "现金流预测",
    "财务自由",
    "数据与备份",
]


paths.append("M3 5h18M3 12h8M3 19h6M14 16l3 3 5-7")
titles.append("智能对账")
titles.append("支出分析")
paths.append("M12 3a9 9 0 1 0 9 9h-5a4 4 0 1 1-4-4z M15 2v7h7a8 8 0 0 0-7-7")


from spending import analysis

ACCENTS = [
    "#078975",
    "#5379ce",
    "#eda34d",
    "#9272cb",
    "#da7167",
    "#459eb6",
    "#869f4e",
    "#b66e99",
    "#45697c",
    "#c4854b",
]


def sharetext(data, i):
    v = data["shares"][i]
    return "<0.1%" if not v and data["groups"][i][1] else f"{v / 10:.1f}%"


def swatch(i):
    if i < len(ACCENTS):
        return ACCENTS[i]
    return QColor.fromHsv((137 * i + 50) % 360, 143, 181).name()


titles.append("投资计划")
paths.append("M3 20h18M5 17v-4h3v4M11 17V9h3v8M17 17V6h3v11M3 8l6-5 3 2 6-4")


class Ring(QWidget):
    def __init__(self, data, detail, open_rows):
        super().__init__()
        self.data = data
        self.detail = detail
        self.open_rows = open_rows
        self.active = -1
        self.setMouseTracking(True)
        self.setMinimumSize(214, 235)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("按分类展示金额占比，旁边的分类按钮可查看流水")

    def radius(self):
        return min(self.width() - 18, self.height() - 18, 302) / 2

    def at(self, e):
        offset = e.position() - QPointF(self.rect().center())
        r = self.radius()
        if not r * 0.72 <= math.hypot(offset.x(), offset.y()) <= r + 3:
            return -1
        angle = math.atan2(offset.x(), -offset.y()) % (math.pi * 2)
        value = angle / (math.pi * 2) * self.data["total"]
        for i, (_, v, _) in enumerate(self.data["groups"]):
            value -= v
            if value < 0:
                return i
        return -1

    def focus_group(self, i):
        self.active = i
        self.update()

    def mouseMoveEvent(self, e):
        i = self.at(e)
        self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
        self.focus_group(i)

    def leaveEvent(self, e):
        self.focus_group(-1)

    def mouseReleaseEvent(self, e):
        i = self.at(e)
        if i >= 0 and e.button() == Qt.LeftButton:
            self.open_rows(i)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.rect().center())
        r = self.radius()
        pen = QPen(QColor("#eaf0ef"), 0.25 * r)
        pen.setCapStyle(Qt.FlatCap)
        start = 0
        rows = self.data["groups"]
        for i, (_, v, _) in enumerate(rows):
            size = v / max(1, self.data["total"]) * 360
            gap = min(1.5, size * 0.06) if len(rows) > 1 else 0
            color = QColor(swatch(i))
            if self.active >= 0 and i != self.active:
                color.setAlpha(88)
            pen.setColor(color)
            pen.setWidthF(r * (0.29 if i == self.active else 0.25))
            p.setPen(pen)
            arc = r * 0.865
            p.drawArc(
                QRectF(-arc, -arc, 2 * arc, 2 * arc),
                round((90 - start - gap / 2) * 16),
                -round((size - gap) * 16),
            )
            start += size

        def txt(s, y, size, color, bold=False):
            f = QFont("Microsoft YaHei UI")
            f.setBold(bold)
            f.setPixelSize(size)
            while size > 11 and QFontMetrics(f).horizontalAdvance(s) > 1.31 * r:
                size -= 1
                f.setPixelSize(size)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(
                QRectF(-r, y - 16, 2 * r, 32),
                Qt.AlignCenter,
                QFontMetrics(f).elidedText(s, Qt.ElideRight, int(1.33 * r)),
            )

        if self.active < 0:
            txt(
                "往来总额"
                if self.data.get("contacts")
                else "收入总额"
                if self.data.get("income")
                else "支出总额"
                if self.detail
                else "资金流出",
                -32,
                14,
                MUTED,
            )
            txt(fmt(self.data["total"]), 0, 23, INK, True)
            txt(
                f"共 {self.data['count']} 组" if self.data.get("contacts") else f"共 {self.data['count']} 笔",
                31,
                13,
                MUTED,
            )
        else:
            name, amount, tx = rows[self.active]
            txt(name, -32, 15, INK, True)
            txt(sharetext(self.data, self.active), 0, 26, swatch(self.active), True)
            txt(fmt(amount), 32, 14, MUTED)
        p.end()


class ShareRow(QPushButton):
    def __init__(self, ring, i):
        super().__init__()
        self.ring = ring
        self.idx = i
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(53)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        name, amount, tx = ring.data["groups"][i]
        tip = f"{name}  ·  {len(tx)} 笔  ·  {fmt(amount)}  ·  {sharetext(ring.data, i)}"
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setAutoDefault(False)
        self.clicked.connect(lambda: ring.open_rows(i))

    def enterEvent(self, e):
        self.ring.focus_group(self.idx)
        self.update()

    def leaveEvent(self, e):
        self.ring.focus_group(-1)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        i = self.idx
        data = self.ring.data
        name, amount, tx = data["groups"][i]
        w = self.width()
        c = QColor(swatch(i))
        p.setPen(Qt.NoPen)
        if self.underMouse() or self.hasFocus():
            p.setBrush(QColor("#f1f7f6"))
            p.drawRoundedRect(self.rect(), 8, 8)
        p.setBrush(c)
        p.drawEllipse(QPointF(13, 18), 5, 5)
        f = QFont("Microsoft YaHei UI")

        def txt(s, x, width, align, col, bold=False, px=14):
            f.setPixelSize(px)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(col))
            p.drawText(
                QRectF(x, 2, width, 31),
                align | Qt.AlignVCenter,
                QFontMetrics(f).elidedText(s, Qt.ElideRight, max(4, int(width))),
            )

        txt(name, 28, w - 249, Qt.AlignLeft, INK, True)
        txt(f"{len(tx)} 笔", w - 220, 51, Qt.AlignRight, MUTED, False, 12)
        txt(fmt(amount), w - 166, 102, Qt.AlignRight, INK, False, 13)
        txt(sharetext(data, i), w - 64, 58, Qt.AlignRight, INK, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#edf2f1"))
        p.drawRoundedRect(QRectF(28, 37, w - 36, 6), 3, 3)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(28, 37, max(2, (w - 36) * amount / max(data["total"], 1)), 6), 3, 3)
        p.end()


def change_ownership(parent, book, rows, restore=False):
    action = "restore" if restore else "own"
    try:
        chosen = om.manual_rows(book, rows, action)
    except ValueError as exc:
        return message(parent, str(exc))
    names = {a["id"]: a["name"] for a in book["accounts"]}
    w, v = modal(parent, "恢复原收支" if restore else "改为本人互转")
    w.resize(862, 474)
    w.setObjectName("ownershipDialog")
    other = None
    if not restore and len(chosen) == 1:
        other = om.counterpart(book, chosen[0])
        if other:
            try:
                om.manual_rows(book, chosen + [other], "pair")
            except ValueError:
                other = None
    pair = QCheckBox(
        "同时选中候选流水，将转出和转入配为一笔本人互转" if other else "将这两条流水配成一笔本人互转"
    )
    pair.setObjectName("pairMoves")
    allow_pair = not restore and (other is not None or (len(chosen) == 2 and om.opposite(*chosen)))
    preview = chosen + ([other] if other else [])
    info = lab("", 15, TEAL, True)
    grid = table(
        ["范围", "交易时间", "方向", "账户", "金额 / 元", "对方 / 备注"],
        [
            (
                ("候选" if t is other else "已选", GOLD if t is other else TEAL),
                (t["date"] + " " + (t.get("clock") or "")).strip(),
                t["kind"],
                names[t["src"]],
                money(t["value"]),
                " · ".join(filter(None, [bd.party(t, names), t.get("note")])),
            )
            for t in preview
        ],
        height=112,
    )
    grid.setSelectionMode(QAbstractItemView.NoSelection)
    grid.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
    for j, width in [(0, 78), (1, 186), (2, 78), (3, 166), (4, 128)]:
        grid.horizontalHeader().setSectionResizeMode(j, QHeaderView.Fixed)
        grid.setColumnWidth(j, width)
    detail = hint("")
    ok = btn("确认恢复" if restore else "确认更改", w.accept, "primary")

    def update():
        selected = preview if pair.isChecked() else chosen
        info.setText(
            "  ·  ".join(
                f"{direction} {len(group)} 笔  {fmt(sum(t['value'] for t in group))}"
                for direction in ("收入", "支出")
                if (group := [t for t in selected if t["kind"] == direction])
            )
        )
        if other:
            grid.item(1, 0).setText("已选" if pair.isChecked() else "候选")
            grid.item(1, 0).setForeground(QColor(TEAL if pair.isChecked() else GOLD))
        detail.setText(
            "恢复所列流水原来的收支统计方式。手动配对的两端会一起解除配对。"
            if restore
            else (
                "确认转出和转入属于同一笔转账。两端退出实际收支统计，互转记录只显示一次。"
                if pair.isChecked()
                else "只修改已选流水的归属，移出实际收支统计。不会新增流水或自动修改另一端。"
            )
        )
        if not restore:
            ok.setText("确认配对" if pair.isChecked() else "确认更改")

    pair.toggled.connect(update)
    put(v, info)
    v.addWidget(grid, 1)
    if allow_pair:
        put(v, pair)
    put(
        v,
        detail,
        hint(
            "保留账户余额和原分类。原有的“本人互转”文字标记会清除，其他用途标记保留。自动关联的计划会重新核对。"
        ),
        row(None, btn("取消", w.reject), ok),
    )
    update()
    accepted = w.exec()
    paired = pair.isChecked()
    w.deleteLater()
    if accepted:
        return (preview if paired else chosen, "self_override", "pair" if paired else action)


def edit_labels(parent, book, rows, key):
    if key == "self_override":
        return change_ownership(parent, book, rows, bool(rows) and all(om.manual(book, t) for t in rows))
    if not rows:
        return message(parent, "请先选择流水。")
    is_tag = key == "analysis_tag"
    income = all(t["kind"] == "收入" for t in rows)
    if is_tag and any(t["kind"] == "收入" for t in rows) and not income:
        return message(parent, "请选择同一方向的收支流水。")
    if any(t["kind"] == "收入" and not earned(book, t) and (is_tag or not t.get("refund")) for t in rows):
        return message(parent, "请选择计入收入的流水，退款、互转和余额变动不能标记为收入。")
    if not all(bd.taggable(t) for t in rows):
        return message(parent, "请选择可标记的收支流水。")
    if not is_tag and any(t["kind"] == "转账" or t.get("recipient_parts") for t in rows):
        return message(parent, "请只选择有单一对方的外部收支流水。")
    w, v = modal(
        parent, ("标记收入" if is_tag else "设置付款方") if income else "标记用途" if is_tag else "设置对方"
    )
    w.resize(492, 300)
    picker = QComboBox()
    picker.setEditable(True)
    picker.setObjectName("annotation")
    picker.lineEdit().setMaxLength(55)
    common = (incomes.CATEGORIES if income else ["彩票支出", "材料支出"]) if is_tag else []
    choices = common + sorted(
        {t[key] for t in book["tx"] if t.get(key) and (t["kind"] == "收入") == income} - set(common)
    )
    if is_tag:
        choices = list(dict.fromkeys(pi.tags(book) + choices))
    if not is_tag:
        choices = sorted(
            set(choices)
            | {
                name
                for t in book["tx"]
                if t["kind"] != "转账"
                and not om.skip(book, t)
                and not t.get("recipient_parts")
                and (name := bd.party(t, {})) != bd.UNKNOWN
                and len(name) <= 55
            }
        )
        picker.completer().setFilterMode(Qt.MatchContains)
    picker.addItems(choices)
    picker.setEditText(rows[0].get(key, "") if len(rows) == 1 else "")
    picker.lineEdit().setPlaceholderText(
        ("输入收入分类，例如工资、奖金" if is_tag else "输入付款方名称")
        if income
        else "输入或选择用途，例如材料支出"
        if is_tag
        else "填写收款人、商户、券商或账户名"
    )
    picker.setInsertPolicy(QComboBox.NoInsert)
    title = ("收入标记" if is_tag else "付款方") if income else "用途标记" if is_tag else "手填对方"
    savebtn = btn("保存", w.accept, "primary")
    savebtn.setEnabled(bool(picker.currentText().strip()))
    picker.currentTextChanged.connect(lambda val: savebtn.setEnabled(bool(val.strip())))
    put(
        v,
        lab(f"已选 {len(rows)} 笔    ·    {fmt(sum(t['value'] for t in rows))}", 16, TEAL, True),
        picker,
        hint(
            "同名收入标记合并显示。清除后恢复固定收入计划分类或流水原分类。"
            if income and is_tag
            else "同名用途会合并显示，原分类与预算保持不变。整笔标记，合单包含全部订单。"
            if is_tag
            else "按相同名称合并。只修改本地显示，不覆盖原始对方信息。清除后恢复自动识别。"
        ),
        row(btn("清除" + title, lambda: w.done(2), "danger"), None, btn("取消", w.reject), savebtn),
    )
    learn = QCheckBox("以后导入同一对方的同方向流水，自动使用这个分类")
    peers = {pi.peer(dict(t, recipient="")) for t in rows}
    if (
        is_tag
        and len(peers) == 1
        and bd.UNKNOWN not in peers
        and all(pi.actual(book, t) and not t.get("recipient_parts") for t in rows)
    ):
        v.insertWidget(v.count() - 1, learn)
    picker.setFocus()
    code = w.exec()
    value = picker.currentText().strip()
    w.deleteLater()
    if not code or (code == 1 and not value):
        return None
    if code == 1 and is_tag and value == "本人互转":
        return change_ownership(parent, book, rows)
    if code == 1 and learn.isChecked():
        return (rows, key, value, next(iter(peers)))
    return (rows, key, value if code == 1 else "")


class PartyDialog(QDialog):
    def __init__(
        self,
        parent,
        book,
        period,
        group,
        rows,
        all_total,
        editable,
        original=False,
        income=False,
        account_first=False,
    ):
        super().__init__(parent)
        self.income = income
        self.setWindowTitle("智财 · 收入来源" if income else "智财 · 支出去向")
        self.resize(1030, 750)
        self.names = {a["id"]: a["name"] for a in book["accounts"]}
        self.book = book
        self.original = original
        self.commands = None
        self.statement_name = None
        self.edit_tx = None
        self.group = group
        self.by_account = account_first
        self.editable = editable
        self.rows = rows
        self.own = [t for t in rows if t["kind"] == "转账"] if group == "转账" else []
        self.external = [t for t in rows if t["kind"] != "转账"] if group == "转账" else rows
        self.current = self.external if self.external else self.own
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(19, 17, 19, 15)
        self.outer.setSpacing(10)
        self.panel = None
        self.period = period
        self.all_total = all_total
        self.paint_page()

    def mode(self, account, internal=False):
        self.current = self.own if internal else self.external
        self.by_account = account
        self.paint_page()

    def paint_page(self):
        if self.panel:
            self.outer.removeWidget(self.panel)
            self.panel.hide()
            self.panel.deleteLater()
        self.panel = QWidget()
        self.outer.addWidget(self.panel)
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        internal = self.current is self.own and bool(self.own)
        title = (
            self.group
            if self.income
            else "本人账户互转"
            if internal
            else "对外转账"
            if self.group == "转账"
            else self.group
        )
        head = row(lab(title[:19] + "  ·  " + self.period, 19, INK, True), None)
        if self.external:
            put(
                head,
                btn(
                    "按付款方" if self.income else "按对方",
                    lambda: self.mode(False),
                    "primary" if not self.by_account and not internal else "",
                ),
                btn(
                    "按入账账户" if self.income else "按付款账户",
                    lambda: self.mode(True),
                    "primary" if self.by_account else "",
                ),
            )
        if self.own:
            put(head, btn("本人互转", lambda: self.mode(False, True), "primary" if internal else ""))
        put(v, head)
        data = bd.summarize(self.current, self.names, self.by_account, self.book.get("self_moves"))
        total = sum(r[1] for r in data)
        count = len(self.current)
        unresolved = sum(r[1] for r in data if not self.by_account and r[0] == bd.UNKNOWN)
        self.groups = set()
        self.group_data = data
        self.group_sets = [{t["id"] for t, _ in parts} for _, _, parts, _ in data]
        self.group_status = lab("", 13, TEAL, True)
        self.group_tag = btn(
            "批量标记收入" if self.income else "批量标记用途", lambda: self.annotate("analysis_tag"), "primary"
        )
        self.group_tag.setEnabled(False)
        self.group_clear = btn("清空分组", lambda: self.set_groups(set()), "flat")
        self.group_clear.setEnabled(False)
        c, cv = box(7, 12)
        put(
            cv,
            row(
                lab(fmt(total), 19, TEAL, True),
                lab(f"{count} 笔", 13, MUTED),
                lab(f"占当前视图 {total / self.all_total:.1%}", 13, MUTED)
                if self.all_total and not self.original
                else 0,
                None,
                *(
                    [
                        self.group_status,
                        btn("全选分组", lambda: self.set_groups(set(range(len(data)))), "flat"),
                        self.group_clear,
                        self.group_tag,
                    ]
                    if self.editable
                    else [
                        lab(
                            "待确认 " + fmt(unresolved) if unresolved else "点击一行查看对应流水",
                            13,
                            GOLD if unresolved else MUTED,
                        )
                    ]
                ),
            ),
        )
        self.summary = table(
            [
                ("入账账户" if self.by_account else "付款方")
                if self.income
                else "付款账户"
                if self.by_account
                else "对方 / 资金去向",
                "笔数",
                "金额 / 元",
                "占本组",
                "金额占比",
            ],
            [
                (label, len(parts), money(amount), f"{share / 10:.1f}%" if share else "<0.1%", "")
                for label, amount, parts, share in data
            ],
            height=130,
        )
        g = self.summary
        g.setObjectName("partySummary")
        g.setCursor(Qt.PointingHandCursor)
        g.verticalHeader().setDefaultSectionSize(35)
        for j, width in [(1, 80), (2, 142), (3, 90)]:
            g.horizontalHeader().setSectionResizeMode(j, QHeaderView.Interactive)
            g.setColumnWidth(j, width)
        g.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for j, (_, amt, _, _) in enumerate(data):
            h = QWidget()
            z = QHBoxLayout(h)
            z.setContentsMargins(9, 0, 14, 0)
            p = bar(amt / max(1, total))
            p.setStyleSheet("QProgressBar::chunk{background:" + swatch(j) + ";border-radius:3px}")
            h.setAttribute(Qt.WA_TransparentForMouseEvents)
            z.addWidget(p)
            g.setCellWidget(j, 4, h)
        if self.editable:
            g.insertColumn(5)
            g.setHorizontalHeaderItem(5, QTableWidgetItem("多选"))
            g.horizontalHeader().setMinimumSectionSize(58)
            g.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
            g.setColumnWidth(5, 58)
            g.horizontalHeader().moveSection(5, 0)
            for i in range(len(data)):
                tick = QTableWidgetItem()
                tick.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                tick.setCheckState(Qt.Unchecked)
                tick.setToolTip("勾选整组流水，可在下方取消个别交易")
                g.setItem(i, 5, tick)
            g.cellClicked.connect(
                lambda i, j: self.set_groups(self.groups ^ {i}) if j == 5 or self.groups else None
            )
        cv.addWidget(g, 1)
        note = "按本组总金额计算。合单按订单分摊，同名合并，缺少对方信息的金额保留在分母内。"
        if self.original:
            note = "按原始转账分类查看，包含已标记的流水。本人互转单列，对外转账占比按对外总额计算。"
        if self.group == "投资理财":
            note = "银证转账只表示资金划转，未注明机构时可点待确认并设置对方。占比按本组金额计算。"
        if internal:
            note = "按本人转入账户汇总，仅反映资金移动，不计入消费支出。"
        if self.by_account:
            note = "按付款账户汇总，用于核对资金来源。占比按本组金额计算。"
        if self.income:
            note = (
                "按实际收款账户汇总。点击一行查看该账户的收入流水。"
                if self.by_account
                else "同名付款方合并，缺少付款方的流水列入待确认。占比按本组收入计算。"
            )
        if not self.by_account and self.editable and not internal:

            def both():
                if g.currentRow() < 0:
                    return message(self, "请先选中一行对方。")
                self.statement_name = data[g.currentRow()][0]
                self.accept()

            put(cv, row(hint(note), None, btn("双向账单  ›", both, "flat")))
        else:
            put(cv, hint(note))
        v.addWidget(c, 4)
        c, cv = box(7, 12)
        self.label = lab("全部流水", 15, INK, True)
        find = QLineEdit()
        find.setPlaceholderText("查找姓名、日期、标记或备注")
        find.setMaximumWidth(250)
        self.search = find

        def all_rows():
            self.groups = set()
            g.clearSelection()
            g.setCurrentCell(-1, -1)
            self.focus("全部流水", [(t, t["value"]) for t in self.current])

        put(cv, row(self.label, None, find, btn("显示全部", all_rows, "flat")))
        self.grid = table(
            [
                "日期",
                "付款方" if self.income else "对方",
                "金额 / 元",
                "原分类",
                "收入标记" if self.income else "用途标记",
                "入账账户" if self.income else "付款账户",
                "备注",
            ],
            [],
            height=124,
            grid_type=BatchGrid if self.editable else QTableWidget,
        )
        self.grid.setObjectName("partyTx")
        if self.editable:
            self.grid.insertColumn(0)
            self.grid.setHorizontalHeaderItem(0, QTableWidgetItem("选择"))
            header = self.grid.horizontalHeader()
            header.setMinimumSectionSize(54)
            header.setSectionResizeMode(0, QHeaderView.Fixed)
            self.grid.setColumnWidth(0, 54)

            def edit_one(i, j):
                if j == 0:
                    return
                self.edit_tx = self.items[i][0]
                self.accept()

            self.grid.cellDoubleClicked.connect(edit_one)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.verticalHeader().setDefaultSectionSize(36)
        cv.addWidget(self.grid, 1)
        self.selected = lab("", 12, MUTED)
        foot = row(self.selected, None)
        if self.editable:
            self.clear_btn = btn("清空选择", self.grid.clearSelection, "flat")
            self.party_btn = btn("设置付款方" if self.income else "设置对方", lambda: self.annotate("recipient"))
            self.tag_btn = btn(
                "标记收入" if self.income else "标记用途", lambda: self.annotate("analysis_tag"), "primary"
            )
            self.move_btn = btn("改为本人互转", lambda: self.annotate("self_override"))
            put(
                foot,
                btn("全选可见", self.select_visible, "flat"),
                self.clear_btn,
                self.move_btn,
                self.party_btn,
                self.tag_btn,
            )
        put(foot, btn("关闭", self.reject))
        put(cv, foot)
        v.addWidget(c, 4)
        g.currentCellChanged.connect(
            lambda i, j, *_: (
                self.focus(data[i][0], data[i][2]) if i >= 0 and j != 5 and not self.groups else None
            )
        )
        find.textChanged.connect(self.filter_rows)
        self.grid.itemSelectionChanged.connect(self.status)
        if data and not self.income and self.group not in ("全部流出", "全部支出"):
            g.setCurrentCell(0, 0)
        else:
            all_rows()

    def set_groups(self, groups):
        old = self.groups
        prior = {t["id"] for t in self.chosen()}
        self.groups = groups
        if not groups:
            self.summary.clearSelection()
            self.summary.setCurrentCell(-1, -1)
            self.focus("全部流水", [(t, t["value"]) for t in self.current])
            return
        # A combined payment can appear under several payees. Only its original ledger ID is charged.
        merged = {}
        for i in sorted(groups):
            for t, _ in self.group_data[i][2]:
                merged[t["id"]] = t
        old_ids = set().union(*(self.group_sets[i] for i in old))
        selected = set(merged) if groups == old else (set(merged) - old_ids) | (prior & old_ids)
        self.focus(f"已勾选 {len(groups)} 组", [(t, t["value"]) for t in merged.values()])
        if set(merged) <= selected:
            self.grid.selectAll()
        else:
            self.grid.blockSignals(True)
            for i, (t, _) in enumerate(self.items):
                if t["id"] in selected:
                    self.grid.selectionModel().select(
                        self.grid.model().index(i, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows
                    )
            self.grid.blockSignals(False)
            self.status()

    def focus(self, label, items):
        self.label.setText(label[:18] + "  ·  " + str(len(items)) + " 笔")
        self.label.setToolTip(label)
        self.items = sorted(items, key=lambda p: (p[0]["date"], p[0].get("clock", "")), reverse=True)
        g = self.grid
        g.blockSignals(True)
        g.setRowCount(0)
        g.setRowCount(len(self.items))
        for i, (t, x) in enumerate(self.items):
            text = [
                t["date"],
                bd.party(t, self.names),
                money(x),
                t["cat"],
                t.get("analysis_tag", ""),
                self.names[t["src"]],
                wallet_note(t),
            ]
            if t.get("recipient_parts"):
                text[1] = label if not self.by_account and label != "全部流水" and not self.groups else "合单"
                text[6] = "整笔 " + fmt(t["value"]) + " · " + text[6]
            if self.editable:
                # Row selection owns the check state, including keyboard and range selection.
                tick = QTableWidgetItem()
                tick.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                tick.setCheckState(Qt.Unchecked)
                tick.setToolTip("单击勾选或取消，按住 Shift 可连选")
                g.setItem(i, 0, tick)
            for j, val in enumerate(text, start=int(self.editable)):
                cell = QTableWidgetItem(val)
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setToolTip(val)
                g.setItem(i, j, cell)
        g.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        g.scrollToTop()
        self.status()

    def filter_rows(self, s):
        g = self.grid
        g.clearSelection()
        g.setCurrentCell(-1, -1)
        for i in range(g.rowCount()):
            g.setRowHidden(
                i, not any(s.casefold() in g.item(i, j).text().casefold() for j in range(g.columnCount()))
            )
        self.status()

    def select_visible(self):
        self.grid.selectAll()
        self.status()

    def chosen(self):
        return [
            self.items[x.row()][0]
            for x in self.grid.selectionModel().selectedRows()
            if not self.grid.isRowHidden(x.row())
        ]

    def status(self):
        chosen = self.chosen()
        if self.editable:
            ids = {t["id"] for t in chosen}
            self.group_status.setText(
                f"已选 {len(self.groups)} 组 · {len(ids)} 笔"
                if self.groups
                else f"下方已选 {len(ids)} 笔"
                if ids
                else "勾选分组可批量标记"
            )
            self.group_tag.setEnabled(bool(ids))
            self.group_clear.setEnabled(bool(self.groups))
            for i, group in enumerate(self.group_sets):
                state = Qt.Unchecked
                if i in self.groups:
                    state = Qt.Checked if group <= ids else Qt.PartiallyChecked
                tick = self.summary.item(i, 5)
                if tick.checkState() != state:
                    tick.setCheckState(state)
            for i, (t, _) in enumerate(self.items):
                state = Qt.Checked if t["id"] in ids else Qt.Unchecked
                tick = self.grid.item(i, 0)
                if tick.checkState() != state:
                    tick.setCheckState(state)
            for button in (self.clear_btn, self.party_btn, self.tag_btn):
                button.setEnabled(bool(chosen))
            restore = bool(chosen) and all(om.manual(self.book, t) for t in chosen)
            self.move_btn.setText("恢复原收支" if restore else "改为本人互转")
            self.move_btn.setEnabled(
                restore or (bool(chosen) and all(om.can_change(self.book, t) for t in chosen))
            )
            self.tag_btn.setText(
                ("批量" if len(chosen) > 1 else "") + ("标记收入" if self.income else "标记用途")
            )
        amount_label = "整笔合计 " if any(t.get("recipient_parts") for t in chosen) else ""
        self.selected.setText(
            (f"已选 {len(chosen)} 笔  ·  " + amount_label + fmt(sum(t["value"] for t in chosen)))
            if chosen
            else ("单击勾选多笔，按住 Shift 可连选" if self.editable else "只读预览")
        )

    def annotate(self, key):
        cmd = edit_labels(self, self.book, self.chosen(), key)
        if cmd:
            self.commands = cmd
            self.accept()


class SpendingView(QWidget):
    def __init__(
        self, book, period, detail=False, edit=None, mode_changed=None, annotate=None, income=False, filters=None
    ):
        self.filters = filters
        self.exclude_own = filters.value("flow/own", False, type=bool) if filters is not None else False
        self.exclude_card = filters.value("flow/card", False, type=bool) if filters is not None else False
        self.income = income
        self.annotate = annotate
        super().__init__()
        self.book = book
        self.period = period
        self.detail = detail
        self.edit = edit
        self.mode_changed = mode_changed
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(14)
        self.panel = None
        self.refresh()

    def refresh(self):
        if self.panel:
            self.outer.removeWidget(self.panel)
            self.panel.hide()
            self.panel.deleteLater()
        panel = self.panel = QWidget()
        self.outer.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        d = self.result = (
            incomes.report(self.book, self.period, self.detail)
            if self.income
            else analysis(self.book, self.period, self.detail, self.exclude_own, self.exclude_card)
        )
        total = d["total"]
        previous = d["previous"]
        delta = total - previous
        movement = (
            (
                "与上月持平"
                if delta == 0
                else ("比上月全月增加 " if delta > 0 else "比上月全月减少 ") + fmt(abs(delta))
            )
            if previous
            else "上月无同类流水"
        )
        annual = len(self.period) == 4
        if annual:
            movement = movement.replace("上月全月", "上年全年").replace("上月", "上年")
        c, v = box(9, 19)
        heading = row()
        for j, title in enumerate(incomes.GROUPS if self.income else ("资金流出", "支出分类")):
            put(heading, btn(title, lambda j=j: self.change(j), "primary" if j == self.detail else ""))
        if self.income:
            put(heading, btn("本人互转", self.show_moves, "flat"), None, lab(movement, 13, MUTED))
        else:
            put(
                heading,
                btn("转账给谁", self.recipients, "flat"),
                btn("本人互转", self.show_moves, "flat"),
                None,
                lab(movement, 13, MUTED),
            )
        put(v, heading)
        if not self.income and not self.detail:
            controls = row()
            for key, text, active, tip in (
                (
                    "own",
                    "剔除本人互转",
                    self.exclude_own,
                    "排除已确认的本人互转及普通账户间转账。保留对外转账、待核对流水、投资和还贷。",
                ),
                (
                    "card",
                    "剔除本人信用卡还款",
                    self.exclude_card,
                    "仅排除已配对的本人信用卡还款和直接转入本人信用卡的流水。",
                ),
            ):
                toggle = QCheckBox(text)
                toggle.setObjectName("filter_" + key)
                toggle.setToolTip(tip)
                toggle.setChecked(active)
                toggle.toggled.connect(lambda on, key=key: self.set_filter(key, on))
                put(controls, toggle, 10)
            if self.exclude_own or self.exclude_card:
                put(
                    controls,
                    None,
                    lab(f"已剔除 {d['excluded_count']} 笔  ·  {fmt(d['excluded_amount'])}", 13, TEAL, True),
                )
            else:
                put(controls, None)
            put(v, controls)
        if total:
            ring = Ring(d, self.detail, self.show_rows)
            right = QScrollArea()
            right.setWidgetResizable(True)
            right.setMinimumWidth(365)
            right.setMinimumHeight(300)
            right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            right.setStyleSheet("QScrollArea{background:white; border:0;}")
            inner = QWidget()
            inner.setObjectName("rank")
            inner.setStyleSheet("QWidget#rank{background:white}")
            ranking = QVBoxLayout(inner)
            ranking.setSpacing(2)
            ranking.addStretch()
            hdr = row(18, lab(incomes.GROUPS[self.detail] if self.income else "分类", 12, MUTED), None)
            for label, width in (("笔数", 52), ("金额", 95), ("占比", 48)):
                text = lab(label, 12, MUTED)
                text.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                text.setFixedWidth(width)
                hdr.addWidget(text)
            hdr.addSpacing(6)
            ranking.addLayout(hdr)
            ranking.setContentsMargins(0, 0, 7, 0)
            for j in range(len(d["groups"])):
                ranking.addWidget(ShareRow(ring, j))
            ranking.addStretch()
            right.setWidget(inner)
            plots = row()
            plots.setSpacing(22)
            plots.addWidget(ring, 4)
            plots.addWidget(right, 6)
            v.addLayout(plots, 1)
            put(
                v,
                row(
                    lab(
                        (
                            f"共 {len(d['groups'])} 组   ·   点击查看收入明细"
                            if self.income
                            else f"共 {len(d['groups'])} 类   ·   点击分类查看对方和占比"
                        ),
                        12,
                        MUTED,
                    ),
                    None,
                    btn("查看全部流水  ›", lambda: self.show_rows(-1), "flat"),
                ),
            )
        else:
            msg = lab(
                ("当年" if annual else "当月")
                + (
                    "暂无已入账收入"
                    if self.income
                    else "没有计入支出的流水"
                    if self.detail
                    else "筛选后没有资金流出"
                    if self.exclude_own or self.exclude_card
                    else "没有资金流出"
                ),
                17,
                INK,
                True,
            )
            msg.setAlignment(Qt.AlignCenter)
            msg.setMinimumHeight(130)
            put(v, msg)
        layout.addWidget(c, 1)
        if self.income:
            put(
                layout,
                metrics(
                    ("年度收入" if annual else "当月收入", fmt(total), f"{d['count']} 笔已入账", TEAL),
                    ("其中固定收入", fmt(d["fixed"]), "按关联流水实际到账额", BLUE),
                    (
                        "上年收入" if annual else "上月收入",
                        fmt(previous),
                        "上一完整年度" if annual else "上一完整月份",
                        INK,
                    ),
                ),
            )
            foot = row(
                hint("按实际入账日统计，不含退款、本人互转和余额调整。点击分组可标记收入或设置付款方。"), None
            )
            if d["pending"]:
                put(
                    foot,
                    btn(f"{len(d['pending'])} 笔待核对", lambda: self.drill("待核对收入", d["pending"]), "flat"),
                )
            put(layout, foot)
            return
        put(
            layout,
            metrics(
                ("支出总额", fmt(d["gross"]), "扣除退款前", INK),
                (
                    "年度退款" if annual else "当月退款",
                    fmt(d["refunded"]),
                    f"{len(d['refunds'])} 笔冲减支出",
                    BLUE,
                ),
                (
                    "年度净支出" if annual else "当月净支出",
                    fmt(d["gross"] - d["refunded"]),
                    "各月净支出之和" if annual else "与财务总览一致",
                    TEAL,
                ),
            ),
        )
        note = (
            "用途标记优先于原分类，剔除本人互转和仅余额流水。占比按退款前的支出总额计算。"
            if self.detail
            else "已按相同条件计算本期和上期。剔除只影响资金流出分析，原始流水和账户余额保持不变。"
            if self.exclude_own or self.exclude_card
            else "按标记或用途汇总，含互转和还款。点分类可核对对方、批量标记用途。"
        )
        foot = row(hint(note))
        if d["refunds"]:
            put(foot, btn("查看退款  ›", lambda: self.show_rows(-2), "flat"))
        layout.addLayout(foot)

    def set_filter(self, key, on):
        if key == "own":
            self.exclude_own = on
        else:
            self.exclude_card = on
        if self.filters is not None:
            self.filters.setValue("flow/" + key, on)
            self.filters.sync()
        self.refresh()

    def change(self, j):
        self.detail = j if self.income else bool(j)
        if self.mode_changed:
            self.mode_changed(self.detail)
        self.refresh()

    def drill(self, title, rows, original=False):
        dlg = PartyDialog(
            self,
            self.book,
            self.period,
            title,
            rows,
            self.result["total"],
            bool(self.annotate),
            original,
            income=self.income,
            account_first=self.income and self.detail == 1,
        )
        dlg.exec()
        cmd = dlg.commands
        picked = dlg.edit_tx
        name = dlg.statement_name
        dlg.deleteLater()
        if name:
            record = next((r for r in contacts.statement(self.book, self.period) if r["name"] == name), None)
            if record is None:
                return message(self, "当前期间没有计入收入或支出的外部往来。")
            return self.window().person_statement(record, self.period)
        if picked and self.edit:
            return self.edit(picked)
        if cmd and self.annotate:
            self.annotate(*cmd)

    def show_moves(self):
        w, v = modal(self, self.period + "  ·  本人互转")
        w.resize(1020, 610)
        rows = om.history(self.book, self.period)
        picker = QComboBox()
        picker.addItems(["全部记录", "本人互转", "信用卡还款", "钱包内部", "待核对"])
        status = lab("", 14, TEAL, True)
        put(
            v,
            row(picker, None, status),
            hint(
                "按转出日统计，已配对的两端合为一行。仅银行侧表示钱包一端未记账。待核对保留原统计，提现差额请在智能对账核实。"
            ),
        )
        picked = []

        def openrow(i):
            t = rows[i][-1]
            if t and self.edit:
                picked.append(t)
                w.accept()
            elif not t:
                message(w, "同一钱包内部划转，未改变合并余额。")

        grid = table(
            ["日期", "时间", "类别", "转出账户", "转入账户", "金额 / 元", "状态"],
            [
                (day, clock, (kind, GOLD if kind == "待核对" else TEAL), src, dst, money(value), state)
                for day, clock, kind, src, dst, value, state, t in rows
            ],
            openrow,
            height=330,
        )
        v.addWidget(grid, 1)

        def showkind():
            cnt = 0
            for i, r in enumerate(rows):
                hide = bool(picker.currentIndex()) and r[2] != picker.currentText()
                grid.setRowHidden(i, hide)
                cnt += not hide
            status.setText(f"当前 {cnt} 笔   ·   全部待核对 {sum(r[2] == '待核对' for r in rows)} 笔")

        commands = []
        grid.setSelectionMode(QAbstractItemView.ExtendedSelection)

        def current_rows():
            return [
                rows[x.row()][-1] for x in grid.selectionModel().selectedRows() if not grid.isRowHidden(x.row())
            ]

        def restore():
            cmd = change_ownership(w, self.book, current_rows(), True)
            if cmd:
                commands.append(cmd)
                w.accept()

        reset = btn("恢复原收支", restore)

        def selected():
            entries = current_rows()
            reset.setEnabled(bool(entries) and all(t and om.manual(self.book, t) for t in entries))

        grid.itemSelectionChanged.connect(selected)
        picker.currentIndexChanged.connect(grid.clearSelection)
        picker.currentIndexChanged.connect(showkind)
        showkind()
        selected()
        put(
            v,
            row(
                hint(
                    "选中手动标记或手动配对的流水可恢复原收支，按 Ctrl 可多选。双击可编辑流水。"
                    if self.edit
                    else "只读预览"
                ),
                None,
                reset if self.annotate else 0,
                btn("关闭", w.reject),
            ),
        )
        w.exec()
        w.deleteLater()
        if commands:
            self.annotate(*commands[0])
        elif picked:
            self.edit(picked[0])

    def recipients(self):
        report = analysis(
            self.book, self.period, False, self.detail or self.exclude_own, self.detail or self.exclude_card
        )
        dest = {a["id"]: a["kind"] for a in self.book["accounts"]}
        rows = [
            t
            for _, _, part in report["groups"]
            for t in part
            if purpose(t, dest) == "转账" and not om.internal(self.book, t)
        ]
        if not rows:
            return message(self, "所选期间没有转账流水。")
        self.drill("转账", rows, True)

    def show_rows(self, i):
        d = self.result
        if i >= 0:
            title, _, tx = d["groups"][i]
            return self.drill(title, tx)
        if i == -1:
            return self.drill(
                "全部收入" if self.income else "全部支出" if self.detail else "全部流出",
                [t for _, _, part in d["groups"] for t in part],
            )
        if i == -2:
            name, amount, rows = "退款", d["refunded"], d["refunds"]
        elif i == -1:
            name, amount, rows = (
                "全部支出" if self.detail else "全部流出",
                d["total"],
                [t for _, _, r in d["groups"] for t in r],
            )
        else:
            name, amount, rows = d["groups"][i]
        rows = sorted(rows, key=lambda t: (t["date"], t.get("clock", "")), reverse=True)
        w, v = modal(self, self.period + "  ·  " + name[:24])
        w.resize(900, 545)
        names = {a["id"]: a["name"] for a in self.book["accounts"]}
        data = []
        for t in rows:
            acc = names[t["src"]]
            if t["kind"] == "转账":
                acc += " → " + names[t["dst"]]
            result = (
                "互转"
                if t["kind"] == "转账"
                else "仅余额"
                if t.get("exclude")
                else "退款"
                if t.get("refund")
                else "支出"
            )
            data.append((t["date"], t["cat"], money(t["value"]), result, acc, t.get("note", "")))
        chosen = []

        def pick(n):
            chosen.append(rows[n])
            w.accept()

        put(
            v,
            row(
                lab(f"{len(rows)} 笔   ·   {fmt(amount)}", 17, TEAL, True),
                None,
                lab("双击可修改流水分类" if self.edit else "只读预览", 13, MUTED),
            ),
            table(
                ["日期", "原分类", "金额 / 元", "统计方式", "账户", "备注"],
                data,
                pick if self.edit else None,
                height=230,
            ),
            row(None, btn("关闭", w.reject)),
        )
        w.exec()
        w.deleteLater()
        if chosen:
            self.edit(chosen[0])


class ProfitBars(QWidget):
    def __init__(self, rows, edit):
        super().__init__()
        self.rows = rows
        self.edit = edit
        self.over = -1
        self.setMinimumHeight(134)
        self.setMaximumHeight(192)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("每月投资盈亏，点击月份录入")

    def idx(self, e):
        return max(0, min(11, int(e.position().x() * 12 / self.width())))

    def mouseMoveEvent(self, e):
        self.over = self.idx(e)
        m, r = self.rows[self.over]
        self.setToolTip(m + "   " + ("盈亏 " + fmt(r["profit"]) if "profit" in r else "未填盈亏"))
        self.update()

    def leaveEvent(self, e):
        self.over = -1
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.edit(self.rows[self.idx(e)][0])

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() / 12
        h = self.height() - 23
        peak = max(1, max(abs(r.get("profit", 0)) for _, r in self.rows))
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(12)
        p.setFont(f)
        if self.over != -1:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#eff7f6"))
            p.drawRoundedRect(QRectF(w * self.over, 0, w, self.height()), 7, 7)
        p.setPen(QColor("#dce7e5"))
        p.drawLine(QPointF(0, h / 2), QPointF(self.width(), h / 2))
        for i, (m, r) in enumerate(self.rows):
            x = (i + 0.5) * w
            v = r.get("profit")
            p.setPen(QColor(TEAL if month() == m else MUTED))
            p.drawText(QRectF(i * w, h, w, 22), Qt.AlignCenter, str(i + 1) + " 月")
            if v is None:
                p.setPen(QColor("#879e9d"))
                p.drawText(QRectF(i * w, h / 2 - 23, w, 20), Qt.AlignCenter, "—")
                continue
            color = QColor(TEAL if v > 0 else RED if v < 0 else MUTED)
            length = max(2, (h / 2 - 23) * abs(v) / peak)
            y = h / 2 - length if v >= 0 else h / 2
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x - 11, y, 22, length), 2, 2)
            p.setPen(color)
            s = ("+" if v > 0 else "") + (money(v) if v % 100 else compact(v))
            if QFontMetrics(f).horizontalAdvance(s) > w - 2:
                s = ("+" if v > 0 else "") + compact(v)
            p.drawText(
                QRectF(i * w, y - 22 if v >= 0 else y + length, w, 21),
                Qt.AlignCenter,
                QFontMetrics(f).elidedText(s, Qt.ElideRight, int(w - 2)),
            )
        p.end()


def delta_text(value):
    return ("+" if value > 0 else "") + money(value)


class BalanceDialog(QDialog):
    def __init__(self, parent, book, period, preview=False, demo_mode=False):
        super().__init__(parent)
        self.setWindowTitle("智财 · 结余与账户余额")
        self.book = book
        self.period = period
        self.preview = preview
        self.demo_mode = demo_mode
        self.all_accounts = False
        self.manage = False
        self.resize(992, 710)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(22, 18, 22, 18)
        self.view = None
        self.refresh()

    def shift(self, n):
        period = month(self.period, n) if n else month()
        if "1900-01" <= period <= month():
            self.period = period
            self.refresh()

    def switch(self, full):
        self.all_accounts = full
        self.refresh()

    def refresh(self):
        if self.view:
            self.outer.removeWidget(self.view)
            self.view.hide()
            self.view.deleteLater()
        self.view = QWidget()
        self.outer.addWidget(self.view)
        v = QVBoxLayout(self.view)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        data = self.data = account_locations(self.book, self.period)
        caption = "入账后余额预览" if self.preview else "结余与账户余额"
        top = row(lab(caption, 21, INK, True))
        if self.preview:
            put(top, lab("仅含拟入账与原有流水", 12, GOLD))
        elif self.demo_mode:
            put(top, lab("示例账本", 12, GOLD))
        forward = btn("›", lambda: self.shift(1))
        forward.setEnabled(self.period < month())
        put(
            top,
            None,
            btn("‹", lambda: self.shift(-1)),
            lab(self.period.replace("-", " 年 ") + " 月", 14, INK, True),
            forward,
        )
        if self.period != month():
            put(top, btn("本月", lambda: self.shift(0), "flat"))
        put(v, top)
        period_end = "当前" if self.period == month() else "月末"
        put(
            v,
            metrics(
                ("当月结余", fmt(data["net"]), "收入减净支出", TEAL if data["net"] >= 0 else RED),
                ("月初可用余额", fmt(data["start"]), "本月首笔流水前", INK),
                (
                    "可用余额变化",
                    delta_text(data["change"]) + " 元",
                    "含转入和转出",
                    BLUE if data["change"] >= 0 else RED,
                ),
                (
                    period_end + "可用余额",
                    fmt(data["end"]),
                    "截至 " + data["last"],
                    TEAL if data["end"] >= 0 else RED,
                ),
            ),
        )
        card, body = box(10, 16)
        put(
            body,
            row(
                lab("钱在哪里", 16, INK, True),
                None,
                btn("可用账户", lambda: self.switch(False), "primary" if not self.all_accounts else ""),
                btn("全部账户", lambda: self.switch(True), "primary" if self.all_accounts else ""),
            ),
        )
        colors = {"银行卡": TEAL, "支付钱包": BLUE, "现金": GOLD}
        if not self.all_accounts:
            figures = row()
            figures.setSpacing(24)
            for kind, color in colors.items():
                group = [r["end"] for r in data["rows"] if r["liquid"] and r["kind"] == kind]
                ratio = sum(max(0, x) for x in group) / (data["positive"] or 1)
                figures.addLayout(meter(kind, fmt(sum(group)), ratio, color), 1)
            put(body, figures)
        rows = [r for r in data["rows"] if r["liquid"] or self.all_accounts]
        self.displayed = rows
        records = []
        for r in rows:
            share = "—"
            if r["liquid"] and r["end"] > 0:
                share = f"{r['share'] / 10:.1f}%"
                if share == "0.0%":
                    share = "<0.1%"
            records.append(
                (
                    (r["name"], colors.get(r["kind"], INK)),
                    r["kind"],
                    money(r["start"]),
                    (delta_text(r["net"]), TEAL if r["net"] > 0 else RED if r["net"] < 0 else MUTED),
                    delta_text(r["other"]),
                    (money(r["end"]), RED if r["end"] < 0 else INK),
                    share,
                )
            )
        grid = table(
            ["账户", "类别", "月初余额", "收支结余", "其他变动", period_end + "余额", "可用占比"],
            records,
            height=158,
        )
        grid.setObjectName("balanceGrid")
        grid.verticalHeader().setDefaultSectionSize(38)
        grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        grid.setColumnWidth(0, 176)
        grid.setCursor(Qt.PointingHandCursor)
        grid.cellClicked.connect(lambda i, j: self.details(rows[i]))
        body.addWidget(grid, 1)
        if not rows:
            put(body, hint("暂无可用账户。在资产负债中添加现金、银行卡或支付钱包。"))
        put(
            body,
            hint(
                "点击账户查看当月流水。其他变动包括账户互转及仅变动余额的流水。占比按可用账户的正余额计算，负余额计入合计。"
            ),
        )
        v.addWidget(card, 1)
        gap = data["gap"]
        text = (
            "可用余额变化与当月结余一致。"
            if not gap
            else f"可用余额变化与当月结余相差 {money(abs(gap))} 元。切到全部账户可核对还款、投资及其他变动。"
        )
        warning = any(r["end"] < 0 and r["liquid"] for r in data["rows"])
        info = (
            "有可用账户余额为负，请核对期初余额及缺失流水。"
            if warning
            else "余额按期初与流水推算，请核对现金和钱包期初。"
        )
        put(v, lab(text + "  " + info, 13, GOLD if warning else MUTED, False, True))
        bottom = row()
        if not self.preview:

            def manage():
                self.manage = True
                self.accept()

            put(bottom, btn("管理账户", manage, "flat"))
            if self.period == month():
                put(bottom, btn("修改当前余额", lambda: self.correct(), "primary"))
        put(bottom, None, btn("关闭", self.reject))
        put(v, bottom)

    def correct(self, account=None):
        if self.preview or self.period != month():
            return
        owner = self.parentWidget()
        try:
            if owner.adjust_balance(account, self):
                self.refresh()
        finally:
            self.book = owner.d

    def details(self, r):
        names = {a["id"]: a["name"] for a in self.book["accounts"]}
        w, v = modal(self, self.period + "  ·  " + r["name"][:25])
        w.resize(875, 526)
        put(
            v,
            row(
                lab("月初  " + fmt(r["start"]), 14, MUTED),
                None,
                lab("本月变化  " + delta_text(r["end"] - r["start"]), 14, BLUE),
                None,
                lab("期末  " + fmt(r["end"]), 15, INK, True),
            ),
        )
        values = []
        for t, x in sorted(r["tx"], key=lambda p: (p[0]["date"], p[0].get("clock", "")), reverse=True):
            label = t["kind"]
            peer = t["cat"]
            if t.get("origin") == "valuation":
                label = "估值变动"
                peer = r["name"]
            elif t.get("origin") == "adjustment":
                label = "余额调整"
                peer = r["name"]
            elif t.get("wallet_internal"):
                label = "内部划转"
                peer = money(t["value"]) + " 元"
            elif label == "转账":
                label = "转入" if x > 0 else "转出"
                peer = names[t["src"] if x > 0 else t["dst"]]
            elif om.internal(self.book, t):
                label = om.label(self.book, t)
                peer = (om.active(self.book, t) or {}).get("peer", peer)
            elif t.get("exclude"):
                label = "仅余额"
            elif t.get("refund"):
                label = "退款"
            values.append(
                (
                    t["date"],
                    label,
                    peer,
                    (delta_text(x), TEAL if x > 0 else RED if x < 0 else MUTED),
                    wallet_note(t),
                )
            )
        if not values:
            put(v, lab("本月没有流水，余额沿用月初金额。", 15, MUTED), None)
        else:
            put(v, table(["日期", "类型", "分类或对方账户", "余额变动 / 元", "备注"], values, height=210))
        put(
            v,
            row(
                lab("共 " + str(len(values)) + " 笔，正数为入账，负数为出账。", 13, MUTED),
                None,
                btn("修改当前余额", w.accept, "primary") if not self.preview and self.period == month() else 0,
                btn("返回", w.reject),
            ),
        )
        accepted = w.exec()
        w.deleteLater()
        if accepted:
            self.correct(r)


titles.append("固定支出")
paths.append("M4 5h16v16H4z M8 3v5 M16 3v5 M4 10h16 M8 15l3 3 5-5")


titles.append("投资持仓")
paths.append("M3 7h18v13H3z M8 7V4h8v3 M3 12h18 M10 12v2h4v-2")


titles.extend(["收入分析", "固定收入"])
paths.extend(
    ["M3 20h18 M5 16v-4 M12 16V8 M19 16V4", "M3 5h18v16H3z M3 10h18 M8 3v4 M16 3v4 M12 12v7 M9 16l3 3 3-3"]
)


class SortButton(QPushButton):
    """Menu and clickable column headings share the same ordering, kept per view."""

    def __init__(self, settings, view, fields):
        super().__init__()
        self.settings = settings
        self.view = view
        self.fields = fields
        self.setObjectName("sort" + view)
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("排序")
        self.setToolTip("选择排序字段与升降序，也可单击表头切换")
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:white;border:1px solid #dbe7e2;padding:5px;}QMenu::item{padding:7px 29px 7px 27px;}QMenu::item:selected{background:#e5f6f1;color:#067963;}"
        )
        self.setMenu(menu)
        self.opts = {}
        for field in fields:
            act = menu.addAction(field)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, f=field: self.choose(f))
            self.opts[field] = act
        menu.addSeparator()
        self.directions = {}
        for flag, label in ((True, "降序  ↓"), (False, "升序  ↑")):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, desc=flag: self.choose(self.field, desc))
            self.directions[flag] = act
        self.field, self.desc = settings.get(view, (next(iter(fields)), True))
        self.grid = None
        self.sync()

    def sync(self):
        self.setText("排序 · " + self.field + (" ↓" if self.desc else " ↑"))
        for field, opt in self.opts.items():
            opt.setChecked(field == self.field)
        for flag, opt in self.directions.items():
            opt.setChecked(flag == self.desc)
        if self.grid is not None:
            header = self.grid.horizontalHeader()
            col = self.fields[self.field]
            header.setSortIndicatorShown(col is not None)
            if col is not None:
                header.setSortIndicator(col, Qt.DescendingOrder if self.desc else Qt.AscendingOrder)

    def choose(self, field, desc=None):
        if desc is None:
            desc = (
                not self.desc if self.field == field else field not in ("对方", "账户", "分类", "类型", "标记")
            )
        self.settings[self.view] = (field, desc)
        self.field, self.desc = field, desc
        self.sync()
        if self.grid is not None:
            self.refresh()

    def bind(self, grid, refresh):
        self.grid = grid
        self.refresh = refresh
        header = grid.horizontalHeader()
        header.setSectionsClickable(True)
        columns = {v: k for k, v in self.fields.items() if v is not None}
        for j in columns:
            grid.horizontalHeaderItem(j).setToolTip("点击按" + columns[j] + "排序，再点切换升降序")
        header.sectionClicked.connect(lambda col: self.choose(columns[col]) if col in columns else self.sync())
        self.sync()
        refresh()

    def reorder(self, items, rows, keys):
        # Move the original cells and the two row-indexed lists together. Qt text sorting
        # alone would desynchronize edit, delete, multi-select and CSV export.
        g = self.grid
        order = sorted(range(len(items)), key=keys[self.field], reverse=self.desc)
        if self.view == "Statement" and self.field in ("收入", "支出", "退款"):
            order.sort(key=lambda i: items[i][1] != self.field)
        g.setUpdatesEnabled(False)
        try:
            g.clearSelection()
            g.setCurrentCell(-1, -1)
            if any(i != j for i, j in enumerate(order)):
                cells = [[g.takeItem(i, col) for col in range(g.columnCount())] for i in order]
                items[:] = [items[i] for i in order]
                rows[:] = [rows[i] for i in order]
                for i, line in enumerate(cells):
                    for j, cell in enumerate(line):
                        g.setItem(i, j, cell)
            g.scrollToTop()
        finally:
            g.setUpdatesEnabled(True)
        self.sync()


class PaymentSort(SortButton):
    """One set of sort controls for column clicks and the menu in the matching dialog."""

    def __init__(self, settings, income):
        super().__init__(
            settings,
            "ReceiptLink" if income else "PaymentLink",
            {
                "同额优先": None,
                "到账日" if income else "付款日": 0,
                "金额 / 元": 1,
                "账户": 2,
                "分类": 3,
                "对方 / 备注": 4,
            },
        )
        self.setObjectName("paymentSort")
        self.menu().setMinimumWidth(174)
        self.menu().insertSeparator(list(self.opts.values())[1])
        self.setMinimumWidth(164)
        self.collator = QCollator(QLocale("zh_CN"))
        self.collator.setNumericMode(True)
        self.collator.setCaseSensitivity(Qt.CaseInsensitive)

    def sync(self):
        super().sync()
        col = self.fields[self.field]
        if col is None:
            self.setText("排序 · 选择列")
        for action in self.directions.values():
            action.setEnabled(col is not None)
        if self.grid is not None:
            header = self.grid.horizontalHeader()
            header.setCursor(Qt.PointingHandCursor)
            symbol = icon("M7 20V4M3 8l4-4 4 4 M17 4v16M13 16l4 4 4-4", "#65958e", 15)
            for j in range(self.grid.columnCount()):
                self.grid.horizontalHeaderItem(j).setIcon(QIcon() if col == j else symbol)

    def choose(self, field, desc=None):
        if field == "同额优先":
            desc = False
        elif desc is None and self.field != field:
            desc = self.fields[field] == 0
        super().choose(field, desc)

    def arrange(self, visible, names, memo):
        col = self.fields[self.field]
        if col is None:
            return
        keys = (lambda t: t["date"], lambda t: t["value"], lambda t: names[t["src"]], lambda t: t["cat"], memo)
        key = keys[col]
        if col in (0, 1):
            visible.sort(key=key, reverse=self.desc)
        else:
            visible.sort(key=lambda t: self.collator.sortKey(key(t)), reverse=self.desc)


titles.append("固定资产")
paths.append("M2 11l10-8 10 8M5 9v12h14V9M10 21v-7h4v7")


# Preserve page IDs for dashboard shortcuts, report links and editor callbacks.
titles.append("信用卡管理")
paths.append("M2 5h20v14H2z M2 9h20 M6 15h4 M15 15h3")
titles.extend(["分类与规则", "核对提醒", "财务报告", "人情往来"])
paths.extend(
    [
        "M3 4h18M3 12h18M3 20h18 M8 1v6M16 9v6M10 17v6",
        "M12 3L2 21H22Z M12 9v5M12 17v1",
        "M3 20h18M5 17v-5M12 17V4M19 17V8",
        "M3 7h18l-4-4M21 17H3l4 4",
    ]
)
NAV_GROUPS = (
    ("日常记账", (1, 9, 18, 19, 21)),
    ("收支分析", (14, 10, 20)),
    ("预算与计划", (3, 15, 12)),
    ("资产与负债", (2, 16, 17, 4)),
    ("投资管理", (13, 11)),
    ("目标与预测", (5, 6, 7)),
)


class SavingsCurve(QWidget):
    def __init__(self, initial, rows, select):
        super().__init__()
        self.initial, self.rows, self.select = initial, rows, select
        self.setMinimumHeight(96)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.index = 0
        self.left = 90
        self.scale = 1

    def point_at(self, event):
        return max(0, min(len(self.rows) - 1, round((event.position().x() - self.left) / self.scale) - 1))

    def mouseMoveEvent(self, event):
        self.select(self.point_at(event), True)

    def leaveEvent(self, event):
        self.select(None)

    def mousePressEvent(self, event):
        self.select(self.point_at(event))

    def paintEvent(self, event):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        font = q.font()
        font.setPixelSize(12)
        q.setFont(font)
        data = self.rows
        n = len(data)
        top = 13
        bottom = self.height() - 29
        vals = [self.initial, data[-1]["target"]] + [r["total"] for r in data if r["total"] is not None]
        low = min(0, min(vals))
        high = max(1, max(vals))
        self.left = max(72, max(q.fontMetrics().horizontalAdvance(compact(v)) for v in (low, high)) + 18)
        self.scale = (self.width() - self.left - 32) / n

        def X(i):
            return self.left + i * self.scale

        def Y(v):
            return bottom - (bottom - top) * (v - low) / (high - low)

        def line(x, y, x2, y2, c, width=1, dash=False):
            q.setPen(QPen(QColor(c), width, Qt.DashLine if dash else Qt.SolidLine))
            q.drawLine(QPointF(x, y), QPointF(x2, y2))

        for i in range(5):
            val = low + (high - low) * i / 4
            y = Y(val)
            line(self.left, y, X(n), y, "#e4eeec")
            q.setPen(QColor(MUTED))
            q.drawText(
                QRectF(0, y - 10, self.left - 12, 20),
                Qt.AlignVCenter | Qt.AlignRight,
                compact(val) if high >= 100 else money(val),
            )
        count = min(n, max(2, int((X(n) - X(0)) // 100)), 5 if n == 60 else 8)
        q.setPen(QColor(MUTED))
        for i in sorted({round(j * n / count) for j in range(count + 1)}):
            q.drawText(QRectF(X(i) - 32, bottom + 5, 64, 22), Qt.AlignCenter, data[i - 1]["m"] if i else "期初")
        x = X(self.index + 1)
        line(x, top, x, bottom, "#8baba6", 1, True)

        def dot(i, v, c, rad):
            q.setBrush(QColor(c))
            q.setPen(QPen(QColor("white"), 1.5))
            q.drawEllipse(QPointF(X(i), Y(v)), rad, rad)

        for key, c in [("target", BLUE), ("total", TEAL)]:
            prev = self.initial
            for i, r in enumerate(data, 1):
                val = r[key]
                if val is not None:
                    if prev is not None:
                        line(X(i - 1), Y(prev), X(i), Y(val), c, 2.6 if key == "total" else 2, key == "target")
                    if key == "total" and (n <= 90 or prev is None) or i == n:
                        dot(i, val, c, 3.6)
                prev = val
        focus = data[self.index]
        if focus["total"] != None:
            line(x, Y(focus["target"]), x, Y(focus["total"]), RED if focus["gap"] < 0 else TEAL, 3)
            dot(self.index + 1, focus["total"], TEAL, 5)
        dot(self.index + 1, focus["target"], BLUE, 4)
        dot(0, self.initial, TEAL, 4)
        q.end()


def saving_diff(x):
    if x is None:
        return "—"
    return ("+" if x > 0 else "") + money(x)


class SavingsDialog(QDialog):
    def __init__(self, owner, old=None):
        super().__init__(owner)
        self.owner, self.old = owner, old
        self.setWindowTitle("智财 · 智能储蓄计划")
        self.resize(1050, 765)
        self.setMinimumSize(900, 625)
        self.resize(1050, min(765, self.screen().availableGeometry().height() - 47))
        self.layout_main = QVBoxLayout(self)
        self.layout_main.setContentsMargins(16, 14, 16, 14)
        self.content = None
        self.mode = 0
        self.tab = 0
        self.rec = sp.recommend(owner.d, (old or {}).get("id"))
        self.reset()

    def reset(self):
        current = self.old or {}
        self.name = current.get("name", "储蓄计划")
        self.target = current.get("target", 20000000)
        if "savings_plan" not in current:
            self.target = max(self.target, current.get("saved", 0))
        self.p = copy.deepcopy(
            current.get(
                "savings_plan",
                dict(
                    initial=current.get("saved", 0),
                    months=60,
                    start=month(None, 1),
                    values={},
                    budget=(self.rec or {}).get("available", 0),
                ),
            )
        )
        self.focus = min(self.p["months"] - 1, max(0, gap(self.p["start"], month())))
        self.refresh()

    def choose(self, amount):
        if amount < self.p["initial"]:
            return message(self, "目标小于期初已存。请先调整期初金额，或新建目标。")
        self.target = amount
        self.refresh()

    def change(self):
        p = self.p

        def check(r):
            require(r["initial"] <= r["target"], "期初已存不能超过目标金额。")
            require(r["start"] <= month(None, 120), "起始月请选在未来十年以内或过去月份。")
            sp.build(r["name"], r["target"], dict(p, **{k: v for k, v in r.items() if k in p}))

        r = ask(
            self,
            "调整储蓄计划",
            [
                ("name", "目标名称", "text", self.name),
                ("target", "目标金额（元）", "positive", self.target),
                ("initial", "期初已存（元）", "money", p["initial"]),
                ("start", "起始月份", "month", p["start"]),
                ("months", "期限（月）", (1, 600), p["months"]),
                ("budget", "每月可为此目标存入（元）", "money", p["budget"]),
            ],
            "5 年为 60 个月。期初已存只填起始月之前为此目标攒下的钱。调整日期需包含所有已登记月份。",
            check,
        )
        if r:
            self.name = r.pop("name")
            self.target = r.pop("target")
            self.p.update(r)
            self.focus = max(0, min(self.p["months"] - 1, gap(self.p["start"], month())))
            self.refresh()

    def refresh(self):
        if self.content:
            self.layout_main.removeWidget(self.content)
            self.content.hide()
            self.content.deleteLater()
        self.content = QWidget()
        self.layout_main.addWidget(self.content)
        v = QVBoxLayout(self.content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        p = self.p
        g = self.g = sp.build(self.name, self.target, p)
        self.active = bool(self.old and all(self.old.get(k) == value for k, value in g.items()))
        n = p["months"]
        left, remain, due = sp.need(g)
        base = self.target - p["initial"]
        budget = p["budget"]
        title = lab(self.name, 19, INK, True)
        title.setMinimumWidth(10)
        title.setToolTip(self.name)
        top = row(
            title,
            lab(
                "已采用"
                if self.active
                else ("试算 · 原截止日 " + self.old["end"] if self.old else "新目标试算"),
                13,
                TEAL,
            ),
            None,
            lab(f"{p['start']}  至  {g['end'][:7]}   ·   {n} 个月", 14, MUTED),
            btn("按 5 年试算", lambda: self.duration(60)),
            btn("调整计划", self.change),
        )
        tiers = row(
            lab("目标金额", 13, MUTED),
            *[
                btn(
                    f"{k} 万",
                    lambda k=k: self.choose(k * 1000000),
                    "primary" if self.target == k * 1000000 else "",
                )
                for k in sp.TIERS
            ],
            None,
        )
        if self.old and not self.active:
            put(tiers, btn("重置试算", self.reset, "flat"))
        if self.rec:
            put(tiers, btn("按收支推荐期限", self.suggest))
        put(
            v,
            top,
            tiers,
            metrics(
                ("目标金额", fmt(self.target), "期初已存 " + money(p["initial"]), INK),
                (
                    "首 12 个月应存" if n >= 12 else "全期应存",
                    fmt(sp.up(base * min(n, 12), n)),
                    f"不计收益  ·  {n} 期",
                    BLUE,
                ),
                ("计划月均", fmt(round(base / n)), "逐月精确分摊至分", BLUE),
                ("已存进度", fmt(g["saved"]), f"{g['saved'] / self.target:.1%}   ·   还差 {money(left)}", TEAL),
            ),
        )
        rec = self.rec
        if rec:
            reason = f"{rec['start']} 至 {rec['end']} 月均结余 {money(rec['avg'])}，预留 20% 后扣除其他目标月需 {money(rec['other'])}，估算可存 {money(rec['available'])} 元。"
        else:
            reason = "近 3 个完整月的账本数据不足，请在「调整计划」中填写每月可存金额。"
        if not left:
            advice = "已达到目标。"
        elif not remain:
            advice = f"计划已无剩余期数，仍差 {money(left)} 元，可补记或延长期限。"
        else:
            advice = f"剩余 {remain} 期平均需存 {money(due)} 元"
            if budget:
                term = sp.up(left, budget)
                advice += f"   ·   每月可存 {money(budget)} 元"
                if due > budget:
                    advice += f"   ·   每月还差 {money(due - budget)} 元，建议延长 {term - remain} 个月"
                else:
                    advice += (
                        f"   ·   预计 {month(g['end'], term - remain)} 达标，每月余量 {money(budget - due)} 元"
                    )
            else:
                advice += "   ·   尚无可用月储蓄额度"
        put(
            v,
            lab(advice, 14, TEAL if due <= budget else GOLD, True, True),
            hint(reason + "  仅按已登记进度测算。"),
        )
        tabs = row()
        for i, label in enumerate(["进度曲线", "逐年计划", "逐月明细", "目标对比"]):
            put(tabs, btn(label, lambda i=i: self.switch(i), "primary" if self.tab == i else ""))
        self.source = QComboBox()
        self.source.addItems(["实绩 · 目标净存入", "参考 · 账本月结余"])
        self.source.setCurrentIndex(self.mode)
        self.source.currentIndexChanged.connect(self.change_mode)
        put(tabs, None, self.source)
        v.addLayout(tabs)
        self.rows = sp.timeline(g, sp.ledger(self.owner.d, p["start"], n) if self.mode else None)
        c, b = box(6, 12)
        v.addWidget(c, 1)
        if self.tab == 0:
            self.plot(b)
        elif self.tab == 3:
            self.compare(b)
        else:
            self.details(b)
        foot = row(btn("导出计划", self.export), None)
        if self.active:
            put(
                foot,
                lab("选择曲线或逐月明细里的月份后登记", 13, MUTED),
                btn("登记 / 修正月存款", self.record, "primary"),
            )
        else:
            put(
                foot,
                lab("采用后可逐月登记，不会生成流水", 13, MUTED),
                btn("采用计划" if self.old else "新建并采用", self.apply, "primary"),
            )
        put(foot, btn("关闭", self.reject))
        v.addLayout(foot)

    def suggest(self):
        left = max(0, self.target - self.p["initial"] - sum(self.p["values"].values()))
        amount = self.rec["available"]
        if not amount or not left:
            return message(self, "没有可用的历史结余额度或目标已完成。可手动调整计划。")
        n = max(0, gap(self.p["start"], month()) + int(month() in self.p["values"])) + sp.up(left, amount)
        if n > 600:
            return message(self, "按此额度需要超过 50 年，请调整目标或每月可存金额。")
        self.p["budget"] = amount
        self.duration(n)

    def duration(self, n):
        if any(k >= month(self.p["start"], n) for k in self.p["values"]):
            return message(self, "期限过短，无法包含已登记的存款。")
        self.p["months"] = n
        self.focus = min(self.focus, n - 1)
        self.refresh()

    def switch(self, i):
        self.tab = i
        self.refresh()

    def change_mode(self, i):
        self.mode = i
        self.refresh()

    def export(self):
        self.owner.savecsv(
            *sp.csv_data(self.g, self.rows, self.source.currentText()), "智财-储蓄计划-" + self.p["start"]
        )

    def plot(self, b):
        self.caption = lab("", 14, INK, True, True)
        self.summary = lab("", 14, MUTED, False, True)
        self.picker = QComboBox()
        self.picker.addItems([r["m"] for r in self.rows])
        self.picker.currentIndexChanged.connect(self.select)
        put(
            b,
            row(
                lab("┄  计划累计", 14, BLUE, True),
                lab("━  " + ("期初 + 账本累计结余" if self.mode else "实际累计已存"), 14, TEAL, True),
                None,
                lab("单击选定月份", 12, MUTED),
                btn("差距来源", self.explain, "flat"),
                btn("‹", lambda: self.select(max(0, self.focus - 1))),
                self.picker,
                btn("›", lambda: self.select(min(len(self.rows) - 1, self.focus + 1))),
            ),
        )
        self.curve = SavingsCurve(self.p["initial"], self.rows, self.select)
        b.addWidget(self.curve, 1)
        put(b, self.caption, self.summary)
        self.select(self.focus)

    def select(self, i, preview=False):
        if i is None:
            i = self.focus
        if not preview:
            self.focus = i
        self.curve.index = i
        self.curve.update()
        self.picker.blockSignals(True)
        self.picker.setCurrentIndex(i)
        self.picker.blockSignals(False)
        r = self.rows[i]
        prefix = f"{r['m']}    应存 {money(r['plan'])}    计划累计 {money(r['target'])}"
        if r["actual"] is None:
            self.caption.setText(
                prefix
                + (
                    "    ·    尚未到期"
                    if r["m"] > month()
                    else ("    ·    暂无收支" if self.mode else "    ·    尚未登记")
                )
            )
            note = (
                "切换到「目标净存入」可按实际存款核对进度。"
                if self.mode
                else "按月登记实际存款。未登记的月份留空，确认没存可填 0。"
            )
        else:
            self.caption.setText(
                prefix + f"    当月实际 {money(r['actual'])}    当月差额 {saving_diff(r['delta'])}"
            )
            diff = ("领先 " if r["gap"] > 0 else "落后 " if r["gap"] < 0 else "正好达标 ") + money(abs(r["gap"]))
            note = f"累计 {money(r['total'])}    较计划{diff} 元"
            if r["m"] == month():
                note += "  ·  本月未结束"
            if i + 1 < len(self.rows):
                catch = sp.up(max(0, self.target - r["total"]), len(self.rows) - i - 1)
                note += f"  ·  从该月后每月需存 {money(catch)} 元"
        if r["missing"]:
            note += f"  ·  缺 {r['missing']} 个月数据，累计仅含已知值"
        if self.mode:
            note += "  ·  结余仅供参考，不计入目标"
        self.summary.setText(note)
        self.summary.setStyleSheet(f"color:{RED if (r['gap'] or 0) < 0 else TEAL};font-size:13px")

    def explain(self):
        row_data = self.rows[self.focus]
        m = row_data["m"]
        gap_rows = [r for r in self.rows[: self.focus + 1] if r["actual"] is not None]
        if not gap_rows:
            return message(
                self, "截至所选月份还没有实绩。可以先登记目标净存入，或切换到「账本月结余」查看已有收支。"
            )
        losses = sorted((r for r in gap_rows if r["delta"] < 0), key=lambda r: r["delta"])
        loss = sum(-r["delta"] for r in losses)
        gain = sum(max(0, r["delta"]) for r in gap_rows)
        w, v = modal(self, "差距来源   ·   截至 " + m)
        w.resize(815, 525)
        put(
            v,
            hint(f"{self.source.currentText()}，仅统计 {len(gap_rows)} 个有记录月份，未登记月份不算作少存。"),
            metrics(
                ("少存合计", fmt(loss), f"{len(losses)} 个月", RED),
                ("多存合计", fmt(gain), "用于抵消少存", TEAL),
                ("有记录月份净差额", saving_diff(gain - loss), "实绩减应存", RED if gain < loss else TEAL),
            ),
        )
        if losses:
            values = []
            for r in losses:
                inc, out = stats(self.owner.d, r["m"])
                values.append(
                    [
                        r["m"],
                        money(r["plan"]),
                        money(r["actual"]),
                        (money(-r["delta"]), RED),
                        *([money(inc), money(out), money(inc - out)] if inc or out else ["—"] * 3),
                    ]
                )

            def visit(i):
                w.accept()
                self.focus = self.rows.index(losses[i])
                self.switch(0)

            put(
                v,
                lab("按少存金额从高到低   ·   双击定位当月", 14, INK, True),
                table(["月份", "应存", "实绩", "少存", "账本收入", "账本支出", "账本结余"], values, visit, 155),
            )
        else:
            put(v, lab("已有记录的月份均达到月计划。", 15, TEAL), None)
        put(
            v,
            hint("账本收支供核对，结余可能用于其他目标。本月尚未结束，月末前差额仍会变化。"),
            row(None, btn("关闭", w.accept)),
        )
        w.exec()

    def details(self, b):
        annual = self.tab == 1
        rows = list(sp.years(self.rows)) if annual else self.rows

        def cell(r, k):
            val = r[k]
            if val is None:
                return "—"
            if k in ("delta", "gap"):
                return (saving_diff(val), RED if val < 0 else TEAL)
            return money(val)

        values = []
        for r in rows:
            status = (
                f"{r['count']}/{r['size']} 月"
                if annual
                else ("未来" if r["m"] > month() else "缺记录" if r["actual"] == None else "有记录")
            )
            values.append(
                [r["m"], *[cell(r, k) for k in ("plan", "target", "actual", "delta", "total", "gap")], status]
            )

        def visit(i):
            self.focus = i * 12 if annual else i
            self.switch(2 if annual else 0)

        t = table(
            [
                "计划年度" if annual else "月份",
                "应存",
                "计划累计",
                "实际合计",
                "当期差额",
                "实际累计",
                "累计差额",
                "记录",
            ],
            values,
            visit,
            148,
        )
        if annual:
            t.setColumnWidth(0, 178)
        t.verticalHeader().setDefaultSectionSize(36)
        if not annual:
            t.currentCellChanged.connect(lambda i, *_: setattr(self, "focus", max(0, i)))
        t.setCurrentCell(self.focus // 12 if annual else self.focus, 0)
        t.scrollToItem(t.currentItem(), QAbstractItemView.PositionAtCenter)
        b.addWidget(t, 1)
        put(
            b,
            hint(
                (
                    "双击年度查看对应月份，按起始月起每 12 个月分组。年度实际合计只含已记录月份。"
                    if annual
                    else "双击月份定位曲线。差额为实际减计划，红色表示不足。"
                )
                + " 缺记录处留空，累计仅含已知值。"
                + ("账本结余仅供参考。" if self.mode else "")
            ),
        )

    def compare(self, b):
        budget = self.p["budget"]
        values = []
        n = self.p["months"]
        for k in sp.TIERS:
            amt = k * 1000000
            left = max(0, amt - self.p["initial"])
            need = sp.up(left, n)
            values.append(
                [
                    str(k) + " 万",
                    money(sp.up(left * min(12, n), n)),
                    money(need),
                    "已达成" if not left else (str(sp.up(left, budget)) + " 个月" if budget else "待估算"),
                    "—"
                    if not budget
                    else (
                        "可按期" if need <= budget else "月差 " + money(need - budget),
                        TEAL if need <= budget else RED,
                    ),
                ]
            )

        def pick(i):
            self.tab = 0
            self.choose(sp.TIERS[i] * 1000000)

        t = table(["备选目标", "首年应存", "月需存", "预计用时", "按期测算"], values, pick, 145)
        t.verticalHeader().setDefaultSectionSize(34)
        b.addWidget(t, 1)
        put(
            b,
            hint(
                f"双击切换目标。均从期初 {money(self.p['initial'])} 元起算，期限 {n} 个月，每月可存 {money(budget)} 元，各方案单独比较。"
            ),
        )

    def apply(self):
        if self.old and not confirm(
            self,
            f"将「{self.old['name']}」调整为 {fmt(self.target)}，截止 {self.g['end']}。\n期初 {money(self.p['initial'])}，累计已存 {money(self.g['saved'])}。\n原计划曲线将按新参数重算，保留已登记月份。确认采用？",
        ):
            return
        updated = copy.deepcopy(self.g)
        if self.old:
            self.owner.commit(lambda: self.old.update(updated), undo="采用储蓄计划")
        else:
            updated["id"] = uid()
            self.owner.commit(lambda: self.owner.d["goals"].append(updated), undo="新建储蓄计划")
            self.old = updated
        self.reset()

    def record(self):
        if not self.active:
            return
        m = self.rows[self.focus]["m"]
        if m > month():
            return message(self, "请在曲线或逐月明细中选择已开始的月份。未来月份不能预记实绩。")
        val = self.p["values"].get(m)
        inc, out = stats(self.owner.d, m)

        def check(r):
            temp = copy.deepcopy(self.p)
            temp["values"][m] = r["value"]
            sp.build(self.name, self.target, temp)

        r = ask(
            self,
            "登记 " + m + " 实际存款",
            [("value", "本月净存入合计（元）", "signed", val or 0)],
            f"本月计划 {money(self.rows[self.focus]['plan'])} 元，账本结余 {money(inc - out)} 元。\n填写整月合计，取出填负数，未存填 0。只更新此目标进度。"
            + (f"\n将替换本月原记录 {money(val)} 元。" if val != None else ""),
            check,
        )
        if r is not None:
            temp = copy.deepcopy(self.p)
            temp["values"][m] = r["value"]
            updated = sp.build(self.name, self.target, temp)
            self.owner.commit(lambda: self.old.update(updated), undo="登记月存款")
            self.p = copy.deepcopy(temp)
            self.mode = 0
            self.tab = 0
            self.refresh()


# Monthly overview. The small and expanded charts share the same gaps and colours.
OV_PURPLE = "#8461ba"
OV_LINES = [
    [("assets", "总资产", TEAL), ("cash", "流动资产", BLUE), ("fixed", "固定资产", GOLD)],
    [("due", "应收", BLUE), ("received", "已收", TEAL)],
    [("debt", "总负债", RED), ("owed", "账户欠款", GOLD), ("principal", "贷款本金", BLUE)],
    [("target", "计划投入", BLUE), ("net", "净投入", OV_PURPLE), ("profit", "盈亏", TEAL)],
    [("market", "持仓市值", OV_PURPLE), ("cost", "持仓成本", BLUE)],
]
OV_TITLES = ["资产分析", "固定收入", "负债", "投资", "投资持仓"]
OV_PAGES = [2, 15, 4, 11, 13]


def ov_amount(v):
    return money(v) if v is not None else "—"


class MonthCurve(QWidget):
    def __init__(self, rows, lines, select=None, jump=None):
        super().__init__()
        self.rows, self.lines, self.select, self.jump = rows, lines, select, jump
        self.focus = 0
        self.hover = -1
        self.left = 0
        self.step = 1
        if select:
            self.setMouseTracking(True)
            self.setCursor(Qt.PointingHandCursor)
            self.setMinimumHeight(158)
            self.setObjectName("monthCurve")
        else:
            self.setFixedHeight(31)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def point(self, event):
        return min(len(self.rows) - 1, max(0, round((event.position().x() - self.left) / self.step)))

    def mouseMoveEvent(self, event):
        if not self.select:
            return
        self.hover = self.point(event)
        r = self.rows[self.hover]
        text = r["m"] + "\n" + "\n".join(f"{name}   {ov_amount(r.get(k))}" for k, name, c in self.lines)
        QToolTip.showText(event.globalPosition().toPoint(), text, self)
        self.update()

    def leaveEvent(self, event):
        self.hover = -1
        QToolTip.hideText()
        self.update()

    def mousePressEvent(self, event):
        if self.select and event.button() == Qt.LeftButton:
            self.select(self.point(event))

    def mouseDoubleClickEvent(self, event):
        if self.jump and event.button() == Qt.LeftButton:
            self.jump(self.rows[self.point(event)]["m"])

    def paintEvent(self, event):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        font = q.font()
        font.setPixelSize(12)
        q.setFont(font)
        big = bool(self.select)
        n = len(self.rows)
        vals = [r[k] for r in self.rows for k, name, c in self.lines if r.get(k) is not None]
        low = min(vals, default=0)
        high = max(vals, default=1)
        if low == high:
            pad = max(100, abs(low) * 0.12)
            low, high = low - pad, high + pad
            if low < 0 and min(vals, default=0) >= 0:
                low = 0

        def axis(v):
            if abs(v) >= 1000000 and high - low >= 400000:
                return compact(v)
            return money(v) if high - low < 500 else f"{v / 100:,.0f}"

        self.left = max([q.fontMetrics().horizontalAdvance(axis(v)) for v in (low, high)]) + 14 if big else 4
        right = self.width() - (21 if big else 4)
        self.step = max(1, (right - self.left) / max(1, n - 1))
        top = 12 if big else 4
        bottom = self.height() - (29 if big else 4)

        def X(i):
            return self.left + self.step * i

        def Y(v):
            return bottom - (bottom - top) * (v - low) / (high - low)

        def line(x, y, ex, ey, c, width=1, dash=False):
            q.setPen(QPen(QColor(c), width, Qt.DashLine if dash else Qt.SolidLine))
            q.drawLine(QPointF(x, y), QPointF(ex, ey))

        if big:
            if vals:
                for j in range(5):
                    value = low + (high - low) * j / 4
                    y = Y(value)
                    line(self.left, y, right, y, "#e6eeed")
                    q.setPen(QColor(MUTED))
                    q.drawText(
                        QRectF(0, y - 10, self.left - 9, 20), Qt.AlignRight | Qt.AlignVCenter, axis(value)
                    )
                if low < 0 < high:
                    line(self.left, Y(0), right, Y(0), "#9db7b4")
            for i, r in enumerate(self.rows):
                selected = i == self.focus
                if selected or i == self.hover:
                    line(X(i), top, X(i), bottom, "#67af9f" if selected else "#a9bebb", 1, True)
                if self.step < 30 and i % 2 == 1 and not selected:
                    continue
                q.setPen(QColor(TEAL if selected else MUTED))
                text = r["m"][-2:] + "月" if self.step > 30 else r["m"][-2:]
                q.drawText(QRectF(X(i) - 20, bottom + 4, 40, 22), Qt.AlignCenter, text)
        if not big and len(vals) == 1:
            q.setPen(QColor(MUTED))
            q.drawText(self.rect(), Qt.AlignCenter, "仅 1 个月有记录")
            q.end()
            return
        if not vals:
            q.setPen(QColor(MUTED))
            q.drawText(
                self.rect(), Qt.AlignCenter, "这段时间暂无记录，点击右侧进入对应模块" if big else "暂无记录"
            )
        for key, name, color in self.lines:
            last = None
            for i, r in enumerate(self.rows):
                val = r.get(key)
                if val is not None:
                    if last is not None:
                        line(
                            X(i - 1),
                            Y(last),
                            X(i),
                            Y(val),
                            color,
                            2.2 if big else 1.7,
                            key in ("due", "target") or r["m"] > month(),
                        )
                last = val
            for i, r in enumerate(self.rows):
                if r.get(key) is None:
                    continue
                q.setBrush(QColor(color))
                q.setPen(QPen(QColor("#ffffff"), 1.1))
                rad = (5 if self.focus == i or i == self.hover else 3.5) if big else 2.6
                q.drawEllipse(QPointF(X(i), Y(r[key])), rad, rad)
        q.end()


class HomeTrends(QFrame):
    def __init__(self, owner):
        super().__init__()
        self.setObjectName("card")
        self.setFixedHeight(414)
        self.owner = owner
        self.solo = None
        self.active = getattr(owner, "trend_tab", 0)
        self.mode = getattr(owner, "trend_span", 0)
        self.period = owner.m
        self.host = QVBoxLayout(self)
        self.host.setContentsMargins(13, 11, 13, 11)
        self.body = None
        self.data = {}
        self.refresh()

    def load(self, mode):
        if mode not in self.data:
            self.data[mode] = ov.series(self.owner.d, ov.periods(self.owner.m, mode))
        return self.data[mode]

    def go(self, page, m=None):
        w = self.owner
        w.m = m or self.period
        if page == 15:
            w.receipt_mode = 0
        if page == 13:
            w.hold_filter = ""
        if page == 12:
            w.fixed_mode = 0
        w.go(page)
        w.area.verticalScrollBar().setValue(0)

    def switch(self, i):
        self.solo = None
        self.period = self.owner.m
        if i in (1, 3) and not any(any(k in r for k, _, _ in OV_LINES[i]) for r in self.rows):
            planned = next(
                (r for r in self.load(3) if r["m"] > self.owner.m and ("due" if i == 1 else "target") in r), None
            )
            if planned:
                self.mode = self.owner.trend_span = 3
                self.period = planned["m"]
        if i in (1, 3) and self.mode == 3:
            preview = next(
                (r for r in self.load(3) if r["m"] >= self.owner.m and ("due" if i == 1 else "target") in r),
                None,
            )
            if preview:
                self.period = preview["m"]
        self.active = self.owner.trend_tab = i
        self.refresh()

    def isolate(self, k):
        self.solo = None if self.solo == k else k
        self.refresh()

    def span(self, i):
        self.mode = self.owner.trend_span = i
        self.period = self.owner.m
        self.refresh()

    def refresh(self):
        if self.body:
            self.host.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = QWidget()
        self.host.addWidget(self.body)
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)
        rows = self.rows = self.load(self.mode)
        picker = QComboBox()
        picker.addItems(["近 12 个月", "近 6 个月", "所选年度", "含未来半年"])
        picker.setCurrentIndex(self.mode)
        picker.currentIndexChanged.connect(self.span)
        put(
            v,
            row(
                lab("月度趋势", 16, INK, True),
                lab(rows[0]["m"] + "  至  " + rows[-1]["m"], 12, MUTED),
                None,
                lab("点图例单看一条曲线，双击月份进入模块", 12, MUTED),
                picker,
            ),
        )
        cards = row()
        at = next((r for r in rows if r["m"] == self.owner.m), rows[-1])
        for i in range(4):
            chosen = i == min(self.active, 3)
            line = OV_LINES[i][0]
            if i == 2 and at.get("debt") is None and any(r.get("owed") != None for r in rows):
                line = OV_LINES[i][1]
            if i == 3 and any("net" in r for r in rows):
                line = OV_LINES[i][1]
            if i == 3 and at.get(line[0]) is None and at.get("market") != None:
                line = OV_LINES[4][0]
            if i == 3 and self.active == 4:
                line = OV_LINES[4][0]
            k, label, color = line
            a = QPushButton()
            a.setFixedHeight(95)
            a.setObjectName("overviewTab" + str(i))
            a.setAccessibleName(OV_TITLES[i] + " · 展开曲线")
            a.setCursor(Qt.PointingHandCursor)
            a.setMinimumWidth(1)
            a.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            a.setStyleSheet(
                "QPushButton{border:1px solid "
                + (color if chosen else "#e3ece9")
                + ";background:"
                + ("#f4faf8" if chosen else "#ffffff")
                + ";border-radius:9px;padding:0} QPushButton:hover{background:#eef7f4}"
            )
            a.clicked.connect(lambda checked=False, i=i: self.switch(i))
            av = QVBoxLayout(a)
            av.setContentsMargins(10, 6, 10, 5)
            av.setSpacing(2)
            dest = 13 if i == 3 and k == "market" else OV_PAGES[i]
            title = btn(
                OV_TITLES[i] + " ›",
                lambda dest=dest, i=i: self.go(dest, self.period if self.active == i else self.owner.m),
            )
            title.setToolTip("直接进入" + titles[dest])
            title.setObjectName("overviewOpen" + str(i))
            title.setStyleSheet(
                "QPushButton{font-weight:bold;font-size:14px;background:transparent;color:"
                + color
                + ";border:0;padding:0}QPushButton:hover{background:#dcefe9}"
            )
            sub = lab(label, 12, MUTED)
            val = at.get(k)
            caption = fmt(val) if val is not None else "—"
            preview_rows = rows
            if i == 1 and val is None:
                forecasts = self.load(3)
                first = next((r for r in forecasts if r["m"] > self.owner.m and "due" in r), None)
                if first:
                    preview_rows = forecasts
                    caption = fmt(first["due"])
                    sub.setText(first["m"][2:] + " 应收")
                    title.clicked.disconnect()
                    title.clicked.connect(
                        lambda checked=False, m=first["m"]: self.go(15, self.period if self.active == 1 else m)
                    )
                    label = first["m"] + " 起应收"
            amount = lab(caption, 17 if len(caption) < 13 else 14, INK, True)
            amount.setMinimumWidth(1)
            amount.setToolTip(caption)
            info = row(title, None, sub)
            put(av, info, amount, MonthCurve(preview_rows, [line]))
            for x in a.findChildren(QLabel):
                x.setAttribute(Qt.WA_TransparentForMouseEvents)
            a.setToolTip(f"{label}  {caption}   ·   {preview_rows[0]['m']} 至 {preview_rows[-1]['m']}")
            cards.addWidget(a, 1)
        v.addLayout(cards)
        header = row()
        header.setSpacing(3)
        for key, name, c in OV_LINES[self.active]:
            ink = c if self.solo in (None, key) else "#829493"
            legend = btn(("┄ " if key in ("due", "target") else "● ") + name, lambda k=key: self.isolate(k))
            legend.setObjectName("legend_" + key)
            legend.setStyleSheet(
                "QPushButton{font-size:12px;border:0;padding:4px 3px;color:"
                + ink
                + ";background:"
                + ("#e7f4f0" if self.solo == key else "white")
                + "}QPushButton:hover{background:#e7f4f0}"
            )
            legend.setToolTip("单击只看" + name + "，再点恢复全部曲线")
            put(header, legend)
        put(header, None)
        if self.active in (3, 4):
            put(
                header,
                btn(
                    "查看持仓市值" if self.active == 3 else "查看投入与盈亏",
                    lambda: self.switch(4 if self.active == 3 else 3),
                    "flat",
                ),
            )
        canvas = QVBoxLayout()
        canvas.setSpacing(4)
        canvas.addLayout(header)
        lines = [x for x in OV_LINES[self.active] if self.solo in (None, x[0])]
        self.curve = MonthCurve(
            rows,
            lines,
            self.select,
            lambda m: self.go({"fixed": 16, "owed": 2}.get(self.solo, OV_PAGES[self.active]), m),
        )
        canvas.addWidget(self.curve, 1)
        right = QWidget()
        right.setFixedWidth(252)
        self.details = QVBoxLayout(right)
        self.details.setContentsMargins(7, 0, 0, 0)
        self.details.setSpacing(3)
        self.detail = None
        split = row()
        split.setSpacing(14)
        split.addLayout(canvas, 1)
        split.addWidget(right)
        v.addLayout(split)
        self.note = hint("")
        put(v, self.note)
        self.select(next((j for j, r in enumerate(rows) if r["m"] == self.period), rows.index(at)))

    def select(self, i):
        self.curve.focus = i
        self.curve.update()
        r = self.rows[i]
        m = self.period = r["m"]
        if self.detail:
            self.details.removeWidget(self.detail)
            self.detail.hide()
            self.detail.deleteLater()
        self.detail = QWidget()
        self.details.addWidget(self.detail)
        v = QVBoxLayout(self.detail)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        page = OV_PAGES[self.active]
        put(v, row(lab(m, 14, INK, True), None, btn(titles[page] + "  ›", lambda: self.go(page), "flat")))

        def link(name, k, dest, base=None, value=None):
            x = r.get(k) if value is None else value
            amount = ov_amount(x)
            if base and x is not None:
                amount += f"  {x / base:.1%}"
            b = btn("", lambda: self.go(dest))
            b.setAccessibleName(name + " " + amount + " 进入" + titles[dest])
            b.setObjectName("overviewLink_" + k)
            b.setStyleSheet(
                "QPushButton{padding:0;border:0;border-radius:5px;background:#f6f9f8} QPushButton:hover{background:#e5f4ee}"
            )
            b.setFixedHeight(29)
            b.setToolTip(name + "  " + amount + "   ·   " + titles[dest])
            bl = QHBoxLayout(b)
            bl.setContentsMargins(7, 0, 6, 0)
            label = lab(name, 12, MUTED)
            label.setMinimumWidth(1)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            val = lab(amount + "  ›", 12, RED if x is not None and x < 0 else INK, True)
            put(bl, label, val)
            for t in (label, val):
                t.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(b)

        if self.active == 0:
            link("总资产", "assets", 2)
            for name, k, dest in [
                ("流动资产", "cash", 2),
                ("固定资产", "fixed", 16),
                ("投资账户", "invested", 2),
                ("其他正余额", "other", 2),
            ]:
                link(name, k, dest, r.get("assets"))
            note = "资产按正余额统计，历史按期初余额、流水和估值记录还原。持仓单独跟踪，不重复计入。"
        elif self.active == 1:
            link("计划应收", "due", 15)
            link("关联已收", "received", 15)
            link("剩余待收", "unpaid", 15)
            if r.get("receipts"):
                more = btn(f"查看 {len(r['receipts'])} 项收入来源", self.sources, "flat")
                put(v, more)
            note = "按计划归属月份汇总。已收仅含固定收入关联的流水，待收按清单剩余金额统计。"
        elif self.active == 2:
            link("贷款本金", "principal", 4, r.get("debt"))
            link("信用卡欠款", "card", 17, r.get("debt"))
            link("其他负余额", "negative", 2, r.get("debt"))
            link("总负债", "debt", 2)
            note = "账户欠款含信用卡及其他负余额。总负债另加登记的贷款本金，缺少本金记录时只展示账户欠款。"
        elif self.active == 3:
            for name, k in [
                ("计划投入", "target"),
                ("实际投入", "paid"),
                ("实际取出", "withdrawn"),
                ("当月盈亏", "profit"),
            ]:
                link(name, k, 11)
            put(v, btn("投资持仓  ›", lambda: self.go(13), "flat"))
            note = "净投入为实际投入减取出。盈亏按投资计划中的月度记录显示，未填月份留空。"
        else:
            link("持仓市值", "market", 13)
            link("持仓成本", "cost", 13)
            if r.get("priced") == r.get("count") and r.get("cost") != None and r.get("market") != None:
                link("浮动盈亏", "gain", 13, value=r["market"] - r["cost"])
            if r.get("count") != None:
                put(v, hint(f"已估值 {r['priced']} / {r['count']} 项，市值合计仅含已估值项。"))
            note = "按保存时登记的持仓汇总，市值可能来自不同估值日。缺少当月记录时留空。"
        v.addStretch()
        if self.active in (0, 2, 4):
            if m > month():
                note = "未来月份没有实际余额。" + note
            elif m < month():
                note += " 点击进入当前管理清单。"
        if (
            self.active in (1, 3)
            and self.mode != 3
            and not any(rr.get("due" if self.active == 1 else "target") is not None for rr in self.rows)
        ):
            note = "可切换「含未来半年」查看下月起的计划。" + note
        self.note.setText(note)

    def sources(self):
        m = self.period
        items = self.rows[self.curve.focus].get("receipts", [])
        dlg, v = modal(self, "固定收入构成 · " + m)
        dlg.resize(610, 395)
        put(
            v,
            table(
                ["来源", "计划应收", "关联已收"],
                [(name, money(x), money(y)) for name, x, y in items],
                height=170,
            ),
            row(None, btn("关闭", dlg.reject), btn("进入固定收入", dlg.accept, "primary")),
        )
        if dlg.exec():
            self.go(15)
        dlg.deleteLater()


class Window(QMainWindow):
    def __init__(self, d, pw=""):
        super().__init__()
        self.data = d
        self.history = []
        self.real = None
        self.pw = pw
        self.m = month()
        self.i = 0
        self.annual = False
        self.fixed_mode = 0
        self.receipt_mode = 0
        self.income_mode = 0
        self.people = True
        self.people_span = 0
        self.sort_state = {}
        self.flow_filters = QSettings(str(DB.parent / "分析选项.ini"), QSettings.IniFormat)
        self.setWindowTitle("智财 1.27   ·   ezBookkeeping 个人财务桌面版")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("leaf.svg"))))
        self.resize(1230, 824)
        self.setMinimumSize(940, 650)
        root = QWidget()
        self.setCentralWidget(root)
        h = row()
        root.setLayout(h)
        h.setSpacing(0)
        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedWidth(195)
        h.addWidget(nav)
        v = QVBoxLayout(nav)
        v.setContentsMargins(15, 14, 15, 12)
        v.setSpacing(1)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(39, 39))
        put(
            v,
            row(6, logo, lab("智财", 24, "white", True), None),
            row(8, lab("ezBookkeeping   /   桌面版", 11, "#93bcb5")),
            10,
        )
        self.tabs = [None] * len(titles)
        self.sections = {}

        def add_page(layout, index):
            b = btn("   " + titles[index], lambda: self.go(index), "side")
            b.setCheckable(True)
            b.setIcon(icon(paths[index], "#a7dfd3"))
            b.setIconSize(QSize(19, 19))
            self.tabs[index] = b
            layout.addWidget(b)
            return b

        add_page(v, 0)
        self.menu = QScrollArea()
        self.menu.setObjectName("menu")
        self.menu.setWidgetResizable(True)
        self.menu.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.menu.setStyleSheet("""
            QScrollArea#menu, QWidget#menuBody {background:#102f31;border:0}
            QScrollBar:vertical {width:5px;background:#102f31}
            QScrollBar::handle:vertical {background:#497570;border-radius:2px}
            QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:#102f31}
            QPushButton#section{color:#95c3bc;background:transparent;text-align:left;border:none;
                padding:8px 3px 2px;font-size:13px;font-weight:600;border-radius:6px}
            QPushButton#section:hover, QPushButton#section:focus{color:white;background:#1c4144}
            QPushButton#side{padding:4px 19px}
        """)
        body = QWidget()
        body.setObjectName("menuBody")
        listing = QVBoxLayout(body)
        listing.setContentsMargins(0, 0, 0, 0)
        listing.setSpacing(0)
        listing.setSizeConstraint(QLayout.SetMinAndMaxSize)
        for label, pages in NAV_GROUPS:
            section = QPushButton(label)
            section.setObjectName("section")
            section.setCursor(Qt.PointingHandCursor)
            section.setCheckable(True)
            section.setIconSize(QSize(15, 15))
            listing.addWidget(section)
            for page_id in pages:
                self.sections[page_id] = section
                add_page(listing, page_id)
            section.toggled.connect(lambda opened, key=label, ids=pages: self.expand_group(key, ids, opened))
            section.setChecked(True)
        listing.addStretch()
        self.menu.setWidget(body)
        v.addWidget(self.menu, 1)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background:#2e504e")
        put(v, 4, divider, 3)
        add_page(v, 8)
        self.toggle = btn("   体验示例账本", self.preview, "side")
        self.toggle.setIcon(icon("M3 5h18v13H3z M9 21h6 M12 18v3 M10 9l5 3-5 2z", "#a7dfd3"))
        put(v, self.toggle, 5, row(10, lab("●  本地存储    ·    CNY", 12, "#90c7b6")))
        self.area = QScrollArea()
        self.area.setObjectName("scroll")
        self.area.setWidgetResizable(True)
        h.addWidget(self.area, 1)
        self.go(0)

    @property
    def d(self):
        return self.data

    def preview(self):
        if (getattr(self, "batch", None) or getattr(self, "rollback", None)) and not confirm(
            self, "切换账本会清除预览与本次撤销入口。是否继续？"
        ):
            return
        self.batch = None
        self.inputs = ([], [])
        self.rollback = None
        self.history.clear()
        if self.real is None:
            self.real = self.d
            self.data = demo()
            start = month(None, -22)
            deposits = [
                2000,
                3800,
                4800,
                3100,
                5100,
                4200,
                1500,
                2700,
                1800,
                2100,
                1400,
                3000,
                3300,
                3500,
                3000,
                1600,
                500,
                2800,
                4200,
                4600,
                3700,
                4200,
                3200,
            ]
            sample = sp.build(
                "五年存到 20 万 · 演示",
                20000000,
                dict(
                    initial=0,
                    start=start,
                    months=60,
                    budget=420000,
                    values={month(start, i): v * 100 for i, v in enumerate(deposits)},
                ),
            )
            self.data["goals"].insert(0, dict(sample, id=uid()))
        else:
            self.data = self.real
            self.real = None
        self.m = month()
        self.go(0)

    def shift(self, n):
        new = month(self.m, n)
        if not 1900 <= int(new[:4]) <= 9999:
            return
        self.m = new
        self.go(self.i)

    def expand_group(self, label, pages, opened):
        header = self.sections[pages[0]]
        header.setIcon(icon("M5 9l7 7 7-7" if opened else "M9 5l7 7-7 7", "#9bccc3", 15))
        header.setToolTip(("收起" if opened else "展开") + label)
        for page_id in pages:
            self.tabs[page_id].setVisible(opened)

    def reveal_page(self):
        if self.i in self.sections and self.sections[self.i].isChecked():
            self.menu.ensureWidgetVisible(self.tabs[self.i], 0, 8)

    def go(self, i):
        self.i = i
        if i in self.sections:
            self.sections[i].setChecked(True)
            QTimer.singleShot(0, self.reveal_page)
        elif i == 0:
            self.menu.verticalScrollBar().setValue(0)
        for j, b in enumerate(self.tabs):
            b.setChecked(j == i)
        self.toggle.setText("   返回个人账本" if self.real != None else "   体验示例账本")
        page = QWidget()
        page.setObjectName("page")
        v = QVBoxLayout(page)
        self.v = v
        v.setContentsMargins(27, 22, 27, 24)
        v.setSpacing(17)
        top = row(lab(titles[i], 24, INK, True), None)
        if self.history:
            put(top, btn("↶ 撤销上次操作", self.undo_action, "flat"))
        if i == 2:
            put(top, btn("信用卡管理  ›", lambda: self.go(17), "flat"))
        if i == 11:
            put(top, btn("投资持仓  ›", lambda: self.go(13), "flat"), 10)
        if i == 14:
            put(top, btn("固定收入  ›", lambda: self.go(15), "flat"), 8)
        if i in (10, 14):
            put(
                top,
                btn("月度", lambda: self.span(False), "primary" if not getattr(self, "annual", False) else ""),
                btn("年度", lambda: self.span(True), "primary" if getattr(self, "annual", False) else ""),
                12,
            )
        if i == 1 and self.people and self.people_span == 2:
            put(top, lab("全部期间", 14, TEAL, True))
        elif i == 15 and self.receipt_mode == 2:
            put(top, lab("全部周期", 13, MUTED))
        elif i == 12 and getattr(self, "fixed_mode", 0) in (2, 3):
            put(top, lab("从下月起估算" if self.fixed_mode == 3 else "全部周期", 13, MUTED))
        elif (
            i == 11
            or (i == 12 and getattr(self, "fixed_mode", 0) == 1)
            or (i == 15 and self.receipt_mode == 1)
            or (i == 1 and self.people and self.people_span == 1)
            or (i in (10, 14) and getattr(self, "annual", False))
        ):
            put(
                top,
                btn("‹", lambda: self.shift(-12)),
                btn(self.m[:4] + " 年", self.choose_year),
                btn("›", lambda: self.shift(12)),
            )
            if self.m[:4] != month()[:4]:
                put(top, btn("今年", lambda: self.selectMonth(month()), "flat"))
        elif i in (0, 1, 3, 10, 12, 14, 15, 18, 19, 20):
            put(
                top,
                btn("‹", lambda: self.shift(-1)),
                btn(self.m.replace("-", " 年 ") + " 月", self.chooseMonth),
                btn("›", lambda: self.shift(1)),
            )
            if self.m != month():
                put(top, btn("本月", lambda: self.selectMonth(month()), "flat"))
        if i in (0, 1):
            put(top, btn("＋  记一笔", self.transaction, "primary"))
        v.addLayout(top)
        if self.real != None:
            put(
                v,
                row(
                    lab("示例模式   /   虚拟数据，修改不会写入个人账本", 13, GOLD, True),
                    None,
                    btn("退出示例", self.preview, "flat"),
                ),
            )
        [
            self.home,
            self.ledger,
            self.accounts,
            self.budget,
            self.loans,
            self.goals,
            self.forecast,
            self.fi,
            self.files,
            self.center,
            self.spending,
            self.investing,
            self.fixed_page,
            self.holdings_page,
            self.income_page,
            self.fixed_page,
            self.property_page,
            self.credit_page,
            self.smart_page,
            self.alert_page,
            self.report_page,
            self.dealing_page,
        ][i]()
        if i not in (1, 3, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21):
            v.addStretch()
        old = self.area.takeWidget()
        if old:
            old.deleteLater()
        self.area.setWidget(page)

    def span(self, annual):
        self.annual = annual
        self.go(self.i)

    def choose_year(self):
        result = ask(self, "选择年度", [("year", "年份", (1900, 9999), int(self.m[:4]))])
        if result:
            self.selectMonth(str(result["year"]) + self.m[4:])

    def holdings_page(self):
        items = sorted(self.d.get("holdings", []), key=lambda r: (r["platform"], r["name"]))
        platforms = sorted({r["platform"] for r in items})
        current = getattr(self, "hold_filter", "")
        if current not in platforms:
            current = ""
        shown = [r for r in items if not current or r["platform"] == current]
        valued = [r for r in shown if r["market"] is not None]
        known = [r for r in shown if r["cost"] is not None]
        paired = [r for r in shown if pf.profit(r) is not None]
        pnl = sum(pf.profit(r) for r in paired)
        base = sum(r["cost"] for r in paired)
        put(
            self.v,
            metrics(
                (
                    "持仓市值",
                    fmt(sum(r["market"] for r in valued)) if valued else "—",
                    f"{len(valued)} 项已估值",
                    TEAL,
                ),
                (
                    "持仓成本",
                    fmt(sum(r["cost"] for r in known)) if known else "—",
                    f"{len(known)} 项已填成本",
                    INK,
                ),
                ("浮动盈亏", fmt(pnl) if paired else "—", f"{len(paired)} 项可计算", RED if pnl < 0 else TEAL),
                ("浮动收益率", f"{pnl / base:+.2%}" if base else "—", "按可计算持仓成本", BLUE),
            ),
        )
        card, v = box(12, 16)
        scope = QComboBox()
        scope.setMaximumWidth(205)
        scope.addItems(["所有平台"] + platforms)
        if current:
            scope.setCurrentIndex(platforms.index(current) + 1)

        def change(i):
            self.hold_filter = platforms[i - 1] if i else ""
            self.go(13)

        scope.currentIndexChanged.connect(change)
        put(
            v,
            row(
                lab("持仓明细", 16, INK, True),
                scope,
                None,
                btn("投资相关流水", self.holding_activity),
                btn("＋ 添加持仓", self.holding_edit, "primary"),
            ),
        )

        def display(r):
            p = pf.profit(r)
            return (
                r["name"] + (" · " + r["code"] if r["code"] else ""),
                r["platform"] + (" / " + r["account"] if r["account"] else ""),
                r["units"] or "—",
                money(r["cost"]) if r["cost"] is not None else "—",
                money(r["market"]) if r["market"] is not None else "—",
                ("—", MUTED) if p is None else (delta_text(p), RED if p < 0 else TEAL),
                r["asof"],
            )

        if shown:
            grid = table(
                ["产品 / 代码", "平台 / 账户", "持有份额", "持仓成本", "最新市值", "浮动盈亏", "估值日期"],
                [display(r) for r in shown],
                lambda i: self.holding_edit(shown[i]),
                height=200,
            )
            grid.setObjectName("holdings")
            grid.horizontalHeader().setMinimumSectionSize(111)
            for j in [0, 1, 6]:
                grid.horizontalHeader().setSectionResizeMode(j, QHeaderView.Interactive)
                grid.setColumnWidth(j, [184, 178, 0, 0, 0, 0, 118][j])
            grid.selectRow(0)

            def selected():
                return shown[max(0, grid.currentRow())]

            put(
                v,
                grid,
                row(
                    lab(f"{len(shown)} 项持仓   ·   双击修改", 13, MUTED),
                    None,
                    btn("删除", lambda: self.remove("holdings", selected()), "danger"),
                    btn("更新持仓", lambda: self.holding_edit(selected()), "primary"),
                ),
            )
        else:
            put(
                v,
                None,
                lab("你的基金和其他投资放在哪里？", 19, INK, True),
                hint("填写产品名称和购买平台即可建档。基金代码、份额、净值和持仓成本可稍后补充。"),
                hint("投资相关流水可查银证转账等资金记录。只有转账金额时，无法判断实际购买的基金或持有份额。"),
                None,
            )
        put(
            v,
            hint(
                "手动估值，不联网获取行情。盈亏为已填市值减持仓成本，与月度投资计划分开统计。此处不自动增减净资产或生成交易。"
            ),
        )
        self.v.addWidget(card, 1)

    def holding_edit(self, old=None, source=None):
        a = old or {}
        w, v = modal(self, "更新持仓" if old else "添加持仓")
        w.resize(706, 535)
        if source:
            put(
                v,
                hint(
                    "参考流水  "
                    + source["date"]
                    + "   "
                    + self.names()[source["src"]]
                    + "   "
                    + fmt(source["value"])
                    + "。请按平台实际持仓填写。"
                ),
            )
        layout = QGridLayout()
        layout.setVerticalSpacing(12)
        layout.setHorizontalSpacing(13)
        controls = {}
        fields = [
            ("name", "产品名称", "例如 宽基指数基金"),
            ("type", "产品类型", ""),
            ("platform", "持有平台", "例如 支付宝、银行或券商"),
            ("account", "账户昵称", "选填，无需填写完整账号"),
            ("code", "产品代码", "选填，可保留前导零"),
            ("asof", "估值日期", ""),
            ("units", "持有份额", "选填"),
            ("price", "单位净值", "填入后自动计算市值"),
            ("cost", "持仓成本（元）", "选填，当前持仓总成本"),
            ("market", "市值（元）", "可直接填写"),
        ]
        for j, (k, label, ph) in enumerate(fields):
            if k == "type":
                widget = QComboBox()
                widget.addItems(pf.KINDS)
                widget.setCurrentText(a.get(k, "基金"))
            elif k == "asof":
                widget = QDateEdit(QDate.fromString(a.get(k, TODAY()), "yyyy-MM-dd"))
                widget.setCalendarPopup(True)
                widget.setDisplayFormat("yyyy-MM-dd")
            else:
                widget = QLineEdit()
                widget.setMaxLength(45)
                widget.setPlaceholderText(ph)
                widget.setText(
                    money(a[k])
                    if k in ("cost", "market") and a.get(k) is not None
                    else ""
                    if k in ("cost", "market")
                    else a.get(k, "")
                )
            widget.setObjectName("holding_" + k)
            controls[k] = widget
            layout.addWidget(lab(label, 13, MUTED), j // 2, 2 * (j % 2))
            layout.addWidget(widget, j // 2, 2 * (j % 2) + 1)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)
        note = QLineEdit()
        note.setPlaceholderText("备注（选填）")
        note.setMaxLength(140)
        note.setText(
            a.get(
                "note",
                "参考流水 " + source["date"] + "  " + self.names()[source["src"]] + "  " + fmt(source["value"])
                if source
                else "",
            )
        )
        preview = lab("", 15, TEAL, True, True)

        def read():
            data = {
                k: (
                    c.date().toString("yyyy-MM-dd")
                    if k == "asof"
                    else c.currentText()
                    if k == "type"
                    else c.text()
                )
                for k, c in controls.items()
            }
            data["note"] = note.text()
            return pf.parse(data)

        def update():
            calc = bool(controls["price"].text().strip())
            controls["market"].setReadOnly(calc)
            if calc:
                try:
                    val = pf.valuation(
                        pf.quantity(controls["units"].text()), pf.quantity(controls["price"].text())
                    )
                    controls["market"].setText(money(val) if val is not None else "")
                except ValueError:
                    controls["market"].clear()
            try:
                item = read()
                p = pf.profit(item)
                preview.setText(
                    "浮动盈亏   " + delta_text(p) + " 元" if p is not None else "填写成本和市值后显示浮动盈亏"
                )
            except ValueError as e:
                preview.setText(str(e))

        for k in ("units", "price", "market", "cost", "platform", "name"):
            controls[k].textEdited.connect(update)

        def accept():
            try:
                item = read()
                if any(
                    r is not old
                    and r["platform"] == item["platform"]
                    and r["account"] == item["account"]
                    and ((r["code"] and r["code"] == item["code"]) or r["name"] == item["name"])
                    for r in self.d.get("holdings", [])
                ):
                    raise ValueError("该平台和账户已有这项持仓，请更新原记录。")
                w.accept()
            except ValueError as exc:
                message(w, str(exc))

        put(
            v,
            layout,
            note,
            hint("市值可手动输入，也可填份额与单位净值自动计算。清空净值即可改为手动。未填金额不计入汇总。"),
            preview,
            row(None, btn("取消", w.reject), btn("保存持仓", accept, "primary")),
        )
        update()
        ok = w.exec()
        w.deleteLater()
        if not ok:
            return
        item = read()
        self.hold_filter = ""

        def apply():
            if old:
                old.update(item)
            else:
                self.d.setdefault("holdings", []).append(dict(item, id=uid()))

        self.commit(apply)

    def holding_activity(self):
        tx = pf.activity(self.d)
        w, v = modal(self, "投资相关流水")
        w.resize(910, 552)
        names = self.names()
        grid = table(
            ["日期", "分类", "付款或入账账户", "方向", "金额 / 元", "备注"],
            [(t["date"], t["cat"], names[t["src"]], t["kind"], money(t["value"]), wallet_note(t)) for t in tx],
            height=220,
        )
        add = btn("参考选中流水补录持仓", w.accept, "primary")
        add.setEnabled(False)
        grid.currentCellChanged.connect(lambda i, *_: add.setEnabled(i >= 0))
        put(
            v,
            hint(
                f"共 {len(tx)} 笔候选。按投资账户、分类和备注筛选，可能含转入、赎回或其他资金往来。请根据实际成交记录确认持仓。"
            ),
            grid,
            row(None, btn("关闭", w.reject), add),
        )
        ok = w.exec()
        i = grid.currentRow()
        w.deleteLater()
        if ok and i >= 0:
            self.holding_edit(source=tx[i])

    def investing(self):
        year = self.m[:4]
        rows, a = investment_year(self.d, year)
        target, paid, pnl = a["target"], a["paid"], a["profit"]
        put(
            self.v,
            metrics(
                ("年度计划投入", fmt(target), f"{sum('target' in r for _, r in rows)} 个月已设计划", INK),
                (
                    "实际投入",
                    fmt(paid) if a["paid_months"] else "—",
                    f"完成 {paid / target:.1%}" if target else "未设正额计划",
                    BLUE,
                ),
                (
                    "净投入",
                    fmt(a["net"]) if any("paid" in r or "withdrawn" in r for _, r in rows) else "—",
                    "投入减取出",
                    INK,
                ),
                (
                    "年度盈亏",
                    fmt(pnl) if a["months"] else "—",
                    f"{a['months']} 个月已填盈亏",
                    RED if pnl < 0 else TEAL,
                ),
            ),
        )
        card, v = box(5, 14)
        put(
            v,
            row(
                lab("月度盈亏", 16, INK, True),
                lab("盈利", 12, TEAL),
                lab("亏损", 12, RED),
                None,
                lab("点击月份填写   ·   单位为元", 12, MUTED),
            ),
            ProfitBars(rows, self.invest_month),
        )
        self.v.addWidget(card)
        card, v = box(9, 14)
        data = []
        for period, r in rows:

            def value(k):
                return money(r[k]) if k in r else "—"

            p = r.get("profit", 0)
            rate = "—"
            if r.get("target") and "paid" in r:
                rate = f"{r['paid'] / r['target']:.1%}"
            data.append(
                (
                    (str(int(period[-2:])) + " 月", TEAL if month() == period else INK),
                    value("target"),
                    value("paid"),
                    rate,
                    value("withdrawn"),
                    (value("profit"), RED if p < 0 else TEAL if p else MUTED),
                    r.get("note", ""),
                )
            )
        grid = table(
            ["月份", "计划投入", "实际投入", "完成率", "实际取出", "当月盈亏", "备注"],
            data,
            lambda i: self.invest_month(rows[i][0]),
            height=194,
        )
        grid.verticalHeader().setDefaultSectionSize(34)
        grid.selectRow(int(self.m[-2:]) - 1)
        grid.scrollToItem(grid.currentItem(), QAbstractItemView.PositionAtCenter)

        def selected():
            i = grid.currentRow()
            return rows[i if i >= 0 else int(self.m[-2:]) - 1][0]

        put(
            v,
            row(
                lab("每月记录", 16, INK, True),
                None,
                btn("批量设置计划", self.plan_investments),
                btn("清空所选月", lambda: self.clear_investment(selected()), "danger"),
                btn("填写所选月", lambda: self.invest_month(selected()), "primary"),
            ),
            grid,
            hint("双击月份可修改。空白表示未填，盈亏不含本金变动。计划与实绩仅用于跟踪，不会自动增减账户余额。"),
        )
        self.v.addWidget(card, 1)

    def invest_month(self, period):
        record = self.d.get("investments", {}).get(period, {})
        fields = []
        future = period > month()
        for k, name in (
            ("target", "计划投入"),
            ("paid", "实际投入"),
            ("withdrawn", "实际取出"),
            ("profit", "当月盈亏"),
        ):
            if future and k != "target":
                continue
            fields.append((k, name + "（元）", "note", money(record[k]) if k in record else ""))
        fields.append(("note", "备注", "note", record.get("note", "")))

        def validate(r):
            for k, val in list(r.items()):
                if val == "":
                    del r[k]
                elif k != "note":
                    r[k] = fen(val.replace("−", "-").replace("－", "-"))
                    require(k == "profit" or r[k] >= 0, "投入和取出金额不能为负。")

        result = ask(
            self,
            period + "  ·  投资记录",
            fields,
            "未来月份可以先填写计划，实际金额和盈亏到当月再填。"
            if future
            else "盈利填正数，亏损填负数，例如 -350。未统计的项目留空，持平填 0。取出填正数，不要把存取本金算作盈亏。",
            validate,
        )
        if result is None:
            return
        if future:
            result.update({k: record[k] for k in ("paid", "withdrawn", "profit") if k in record})
        if not result and record and not confirm(self, "清空这个月的投资记录？"):
            return
        self.m = period
        self.commit(lambda: set_investment(self.d, period, result))

    def clear_investment(self, period):
        if period not in self.d.get("investments", {}):
            return message(self, "这个月还没有记录。")
        if confirm(self, "确认清空 " + period + " 的投资计划、实绩和备注？"):
            self.commit(lambda: set_investment(self.d, period, {}))

    def plan_investments(self):
        year = self.m[:4]
        months = [f"{year}-{j:02}" for j in range(1, 13)]
        r = ask(
            self,
            year + " 年  ·  批量设置计划",
            [
                ("start", "开始月份", months, months[0]),
                ("end", "结束月份", months, months[-1]),
                ("value", "每月计划投入（元）", "positive", None),
                ("mode", "已有计划", ["只填空白月份", "替换已有计划"], None),
            ],
            "仅设置计划投入，保留各月的实绩、盈亏与备注。",
            lambda x: require(x["start"] <= x["end"], "结束月份不能早于开始月份。"),
        )
        if r:
            replace = r["mode"] == "替换已有计划"
            if replace and not confirm(self, "将所选区间的每月计划设为 " + fmt(r["value"]) + "，覆盖已有计划？"):
                return
            self.commit(lambda: set_targets(self.d, r["start"], r["end"], r["value"], replace))

    def save_labels(self, rows, key, value, learn=None):
        if key == "self_override":
            return self.commit(lambda: om.set_manual(self.d, rows, value), undo="调整流水归属")

        def apply():
            bd.apply_labels(rows, key, value)
            if learn:
                self.d.setdefault("smart_rules", []).insert(
                    0,
                    dict(
                        id=uid(),
                        direction=rows[0]["kind"],
                        field="对方",
                        match="相同",
                        word=learn,
                        alias="",
                        tag=value,
                        enabled=True,
                    ),
                )

        self.commit(apply, undo="批量标记" if len(rows) > 1 else "修改标记")

    def undo_action(self):
        if not self.history:
            return
        title, previous, digest = self.history[-1]
        if digest != hashlib.sha256(encode(self.d)).digest():
            self.history.clear()
            return message(self, "后续数据发生变化，无法撤销。")
        if confirm(self, "撤销上次的“" + title + "”？将恢复操作前的分类及关联状态。"):
            if self.real is None:
                save(DB, encode(previous, self.pw))
            self.data = previous
            self.history.pop()
            self.go(self.i)

    def panel_tabs(self, key, names):
        index = getattr(self, key, 0)

        def select(i):
            setattr(self, key, i)
            self.go(self.i)

        put(
            self.v,
            row(
                *[btn(n, lambda i=i: select(i), "primary" if i == index else "") for i, n in enumerate(names)],
                None,
            ),
        )
        return index

    def choose_tx(self, rows, title, pick=True):
        if not rows:
            return message(self, "没有符合条件的流水。")
        w, v = modal(self, title)
        w.resize(910, 600)
        search = QLineEdit()
        search.setPlaceholderText("搜索日期、金额、对方、账户、分类或备注")
        names = self.names()
        rows = sorted(
            {t["id"]: t for t in rows}.values(), key=lambda t: (t["date"], t.get("clock", "")), reverse=True
        )
        data = [
            (
                t["date"],
                t["kind"],
                money(t["value"]),
                pi.peer(t),
                names[t["src"]],
                t.get("analysis_tag") or t["cat"],
                t.get("note", ""),
            )
            for t in rows
        ]
        g = table(["日期", "方向", "金额 / 元", "对方", "账户", "分类", "备注"], data, height=220)
        tally = lab("", 13, MUTED)

        def refresh():
            term = pi.clean(search.text()).replace(",", "")
            g.setCurrentCell(-1, -1)
            count = 0
            for i, r in enumerate(data):
                visible = term in pi.clean(" ".join(r)).replace(",", "")
                g.setRowHidden(i, not visible)
                count += visible
            tally.setText(f"共 {count} 笔")

        def select():
            i = g.currentRow()
            if i < 0 or g.isRowHidden(i):
                return message(w, "请选中一笔流水。")
            w.accept()

        search.textChanged.connect(refresh)
        g.cellDoubleClicked.connect(lambda *_: select())
        refresh()
        put(v, search)
        v.addWidget(g, 1)
        put(
            v,
            row(tally, None, btn("关闭", w.reject), btn("选择流水" if pick else "编辑流水", select, "primary")),
        )
        if w.exec():
            t = rows[g.currentRow()]
            return t if pick else self.transaction(t)

    def cash_plan(self):
        c = pi.cash(self.d)
        w, v = modal(self, "本月可自由支配资金")
        w.resize(795, 600)
        cfg = self.d.get("reserves", {}).get(month(), {})
        lines = [("可用资金", "现金、银行卡、支付钱包", money(c["cash"]))]
        for key, title in [("fixed", "待付计划"), ("cards", "信用卡")]:
            lines.extend((title, n + "  ·  " + dt, money(-a)) for n, a, dt in c[key])
        lines.extend(
            [
                ("待投资", "月度投资目标减已投入", money(-c["invest"])),
                ("待储蓄", "本月预留减已转出", money(-c["saving"])),
                ("重复预留调回", "仅按手填金额调回", money(c["overlap"])),
            ]
        )
        put(v, lab("可自由支配  " + fmt(c["available"]), 22, TEAL if c["available"] >= 0 else RED, True))
        g = table(["项目", "说明", "金额变动 / 元"], lines, height=220)
        g.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for j, size in ((0, 144), (2, 153)):
            g.horizontalHeader().setSectionResizeMode(j, QHeaderView.Fixed)
            g.setColumnWidth(j, size)
        v.addWidget(g, 1)
        put(
            v,
            hint(
                "按当前账本估算。信用卡采用到本月底应还的账单及分期，跳过已包含在其他计划的卡。未设账期或未录入的账单可能缺失。待收款不提前计入。储蓄和投资若仍在可用账户内，请保留预留。"
            ),
            row(
                btn("设置储蓄与调回", lambda: w.done(2), "primary"),
                None,
                btn("投资计划", lambda: w.done(3)),
                btn("信用卡管理", lambda: w.done(4)),
                btn("关闭", w.reject),
            ),
        )
        code = w.exec()
        if code in (3, 4):
            return self.go(11 if code == 3 else 17)
        if code == 2:
            x = ask(
                self,
                "本月预留",
                [
                    (k, title, "money", cfg.get(k, 0))
                    for k, title in [
                        ("plan", "计划储蓄"),
                        ("done", "已转出可用账户"),
                        ("overlap", "重复预留调回"),
                    ]
                ],
                "只调整本月可支配金额，不记账。若同一笔款项同时列入两项计划，在调回栏填写重叠部分。",
                lambda r: require(r["done"] <= r["plan"], "已转出金额不能超过本月储蓄计划。"),
            )
            if x:
                self.commit(lambda: self.d.setdefault("reserves", {}).update({month(): x}), undo="调整预留")

    def smart_page(self):
        tab = self.panel_tabs("smart_tab", ["自动规则", "分类管理", "商户合并"])
        rules = self.d.get("smart_rules", [])
        tags = pi.tags(self.d)
        c, v = box(12, 18)

        def selected(fn):
            i = g.currentRow()
            if i < 0 or g.isRowHidden(i):
                return message(self, "请先选择一行。")
            fn(items[i])

        if tab == 1:
            items = tags

            def edit(old=None):
                parts = (old or "").split(" / ", 1)

                def validate(x):
                    names = [x["root"], x["sub"]]
                    require(
                        all("/" not in name for name in names)
                        and len(" / ".join(filter(None, names))) <= 55
                        and x["root"] != "本人互转",
                        "分类名称不能含斜杠，总长限 55 字，『本人互转』为专用归属。",
                    )

                a = ask(
                    self,
                    "分类设置",
                    [
                        ("root", "一级分类", "text", parts[0]),
                        ("sub", "二级分类（可选）", "note", parts[1] if len(parts) > 1 else ""),
                    ],
                    "例如 餐饮 / 午餐。修改一级名称会一并更新其子分类。填写已有名称即可合并。",
                    validate,
                )
                if not a:
                    return
                name = " / ".join(filter(None, (a["root"], a["sub"])))
                if old == name:
                    return
                if not old:
                    if name in tags:
                        return message(self, "分类已存在。")
                    return self.commit(
                        lambda: self.d.setdefault("custom_tags", []).append(name), undo="新建分类"
                    )
                children = [s for s in tags if s.startswith(old + " / ")]
                if children and (a["sub"] or any(len(name + s[len(old) :]) > 55 for s in children)):
                    return message(self, "含子分类的一级分类只能改为一级名称，且路径总长不能超过 55 字。")
                if confirm(self, f"将「{old}」改为「{name}」？同名标记将合并，同时更新相关规则和历史用途标记。"):
                    self.commit(lambda: pi.rename(self.d, old, name), undo="调整分类")

            def delete(tag):
                if tag not in self.d.get("custom_tags", []) or any(s.startswith(tag + " / ") for s in tags):
                    return message(self, "请先合并或移除关联的子分类及标记。")
                if any(t.get("analysis_tag") == tag for t in self.d["tx"]) or any(
                    r.get("tag") == tag for r in rules
                ):
                    return message(self, "该分类仍在使用，可改名或合并到其他分类。")
                if confirm(self, "删除这个未使用的分类？"):
                    self.commit(lambda: self.d["custom_tags"].remove(tag), undo="删除分类")

            counts = Counter(t.get("analysis_tag") for t in self.d["tx"])
            data = [
                (
                    tag.partition(" / ")[0],
                    tag.partition(" / ")[2] or "—",
                    counts[tag],
                    sum(r.get("tag") == tag for r in rules),
                )
                for tag in tags
            ]
            put(
                v,
                row(
                    lab("自定义收支分类", 16, INK, True),
                    None,
                    btn("改名 / 合并", lambda: selected(edit)),
                    btn("删除", lambda: selected(delete)),
                    btn("新增分类", edit, "primary"),
                ),
            )
            g = table(
                ["一级分类", "二级分类", "已标记笔数", "引用规则"], data, lambda i: edit(items[i]), height=290
            )
            hint_text = "在收支分析中选择这些标记，财务报告支持按一级分类汇总。原始分类和预算不随标记改变。"
        elif tab == 2:
            counts = Counter(
                pi.peer(dict(t, recipient=""))
                for t in self.d["tx"]
                if pi.actual(self.d, t) and not t.get("recipient_parts")
            )
            counts.pop(bd.UNKNOWN, None)
            items = [name for name, _ in counts.most_common()]
            search = QLineEdit()
            search.setPlaceholderText("查找原始商户或姓名，切换搜索保留勾选")
            alias = {
                r["word"]: r.get("alias")
                for r in reversed(rules)
                if r.get("field") == "对方"
                and r["match"] == "相同"
                and r.get("alias")
                and r.get("enabled", True)
            }
            g = table(
                ["勾选原始名称", "笔数", "合并至"], [(n, counts[n], alias.get(n, "")) for n in items], height=280
            )
            g.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
            g.setSelectionMode(QAbstractItemView.NoSelection)
            for j in range(len(items)):
                g.item(j, 0).setCheckState(Qt.Unchecked)

            def mark(i, j):
                if j:
                    x = g.item(i, 0)
                    x.setCheckState(Qt.Checked if x.checkState() != Qt.Checked else Qt.Unchecked)

            g.cellClicked.connect(mark)
            search.textChanged.connect(
                lambda text: [g.setRowHidden(i, pi.clean(text) not in pi.clean(n)) for i, n in enumerate(items)]
            )

            def merge():
                names = [n for j, n in enumerate(items) if g.item(j, 0).checkState() == Qt.Checked]
                if not names:
                    return message(self, "请勾选要统一的原始名称。")
                a = ask(
                    self,
                    "统一对方名称",
                    [
                        ("alias", "合并名称", "text", names[0]),
                        ("scope", "应用范围", ["历史及以后导入", "仅以后导入"], None),
                    ],
                    "、".join(names)[:240],
                )
                if not a:
                    return
                hits = [
                    t
                    for t in self.d["tx"]
                    if pi.actual(self.d, t)
                    and not t.get("recipient_parts")
                    and pi.peer(dict(t, recipient="")) in names
                ]
                historical = a["scope"].startswith("历史")
                if not confirm(
                    self,
                    f"统一 {len(names)} 个名称为「{a['alias']}」？将改写 {len(hits) if historical else 0} 笔历史显示名称，保留原始对方。",
                ):
                    return

                def apply():
                    for name in names:
                        self.d.setdefault("smart_rules", []).insert(
                            0,
                            dict(
                                id=uid(),
                                field="对方",
                                word=name,
                                match="相同",
                                direction="全部",
                                tag="",
                                alias=a["alias"],
                                enabled=True,
                            ),
                        )
                    if historical:
                        for t in hits:
                            t["recipient"] = a["alias"]

                self.commit(apply, undo="合并商户")

            put(v, row(search, btn("统一名称", merge, "primary")))
            hint_text = "勾选同一对方在微信、支付宝或银行卡的不同名称，统一后可在收支明细中合并查看。双击自动规则可修改。"
        else:
            items = rules

            def edit(old=None):
                o = old or {}

                def validate(a):
                    require(
                        a["cat"] != "本人互转"
                        and (a["cat"] != "不设置" or a["alias"])
                        and len(a["cat"]) <= 55
                        and len(a["alias"]) <= 55,
                        "请填写分类或对方，限 55 字。本人互转需单独确认。",
                    )

                a = ask(
                    self,
                    "编辑规则" if old else "新增规则",
                    [
                        ("direction", "收支方向", ["全部", "支出", "收入"], o.get("direction")),
                        ("field", "匹配字段", ["对方", "备注", "原分类"], o.get("field")),
                        ("match", "匹配方式", ["包含", "相同"], o.get("match")),
                        ("word", "关键词", "text", o.get("word")),
                        (
                            "cat",
                            "分类标记",
                            list(dict.fromkeys(["不设置"] + tags + CATS)),
                            o.get("tag") or "不设置",
                        ),
                        ("alias", "统一对方（可选）", "note", o.get("alias")),
                    ],
                    "新规则优先。只补充空白标记和对方。历史记录可在页面上单独预览。",
                    validate,
                )
                if not a:
                    return
                a["tag"] = a.pop("cat")
                if a["tag"] == "不设置":
                    a["tag"] = ""
                if old:
                    self.commit(lambda: old.update(a), undo="修改规则")
                else:
                    self.commit(
                        lambda: self.d.setdefault("smart_rules", []).insert(0, dict(a, id=uid(), enabled=True)),
                        undo="新增规则",
                    )

            def remove(r):
                if confirm(self, "删除该规则？已有流水保留。"):
                    self.commit(lambda: rules.remove(r), undo="删除规则")

            def toggle(r):
                self.commit(lambda: r.update(enabled=not r.get("enabled", True)), undo="切换规则")

            put(
                v,
                row(
                    btn("新增规则", edit, "primary"),
                    btn("编辑", lambda: selected(edit)),
                    btn("启用 / 停用", lambda: selected(toggle)),
                    btn("删除", lambda: selected(remove)),
                    None,
                    btn("预览历史匹配", self.rule_preview),
                ),
            )
            g = table(
                ["状态", "方向", "条件", "关键词", "分类标记", "统一对方"],
                [
                    (
                        "启用" if r.get("enabled", True) else "停用",
                        r["direction"],
                        r["field"] + " · " + r["match"],
                        r["word"],
                        r.get("tag", ""),
                        r.get("alias", ""),
                    )
                    for r in rules
                ],
                lambda i: edit(items[i]),
                height=280,
            )
            hint_text = "按列表顺序匹配，每个字段取首条命中规则。新导入自动应用，手动标记优先。可按对方、备注或原分类设置条件。"
        if items and tab != 2:
            g.selectRow(0)
        v.addWidget(g, 1)
        put(v, hint(hint_text))
        self.v.addWidget(c, 1)

    def rule_preview(self):
        w, v = modal(self, "历史流水规则预览")
        w.resize(940, 620)
        check = QCheckBox("允许覆盖已有标记和手填对方")
        scope = QComboBox()
        scope.addItems([self.m, self.m[:4] + " 年", "全部期间"])
        count = lab("", 14, TEAL, True)
        grid = table(["日期", "原对方", "金额", "原标记", "新标记", "新对方"], [], height=200)
        grid.setSelectionMode(QAbstractItemView.NoSelection)
        plans = []

        def refresh():
            period = [self.m, self.m[:4], ""][scope.currentIndex()]
            plans[:] = pi.changes(
                self.d, [t for t in self.d["tx"] if t["date"].startswith(period)], check.isChecked()
            )
            grid.setRowCount(len(plans))
            for i, (t, patch) in enumerate(plans):
                for j, val in enumerate(
                    [
                        t["date"],
                        pi.peer(t),
                        money(t["value"]),
                        t.get("analysis_tag", ""),
                        patch.get("analysis_tag", "—"),
                        patch.get("recipient", "—"),
                    ]
                ):
                    cell = QTableWidgetItem(val)
                    cell.setToolTip(val)
                    if not j:
                        cell.setCheckState(Qt.Checked)
                    grid.setItem(i, j, cell)
            count.setText(f"匹配 {len(plans)} 笔")

        check.toggled.connect(refresh)
        scope.currentIndexChanged.connect(refresh)
        refresh()
        put(v, row(scope, check, None, count))
        v.addWidget(grid, 1)
        put(
            v,
            row(
                btn("全选", lambda: [grid.item(i, 0).setCheckState(Qt.Checked) for i in range(len(plans))]),
                btn("全不选", lambda: [grid.item(i, 0).setCheckState(Qt.Unchecked) for i in range(len(plans))]),
                None,
                btn("取消", w.reject),
                btn("应用勾选项", w.accept, "primary"),
            ),
        )
        if w.exec():
            chosen = [p for i, p in enumerate(plans) if grid.item(i, 0).checkState() == Qt.Checked]
            if chosen and confirm(self, f"将规则应用到 {len(chosen)} 笔流水？"):
                self.commit(lambda: [t.update(p) for t, p in chosen], undo="批量应用规则")

    def alert_page(self):
        tab = self.panel_tabs("alert_tab", ["异常提醒", "退款核对"])
        c, v = box(12, 18)
        if tab == 0:
            items = pi.alerts(self.d, self.m)
            cfg = self.d.get("alert_config", {})

            def edit():
                a = ask(
                    self,
                    "提醒设置",
                    [
                        ("limit", "单笔大额（元）", "positive", cfg.get("limit", 300000)),
                        ("count", "同日同一对方转账笔数", (2, 100), cfg.get("count", 5)),
                    ],
                    "疑似重复扣款按同一天、同账户、同金额、同对方查找。仅作提醒，不删除流水。",
                )
                if a:
                    self.commit(lambda: self.d.update(alert_config=a), undo="调整提醒")

            def view(i):
                self.choose_tx(items[i][1], items[i][0], False)

            put(v, row(lab(f"本月 {len(items)} 组待查看", 17, INK, True), None, btn("提醒设置", edit)))
            g = table(
                ["日期", "提醒", "对方", "笔数", "合计 / 元"],
                [
                    (
                        rows[0]["date"],
                        (name, GOLD),
                        pi.peer(rows[0]),
                        len(rows),
                        money(sum(t["value"] for t in rows)),
                    )
                    for name, rows in items
                ],
                view,
                height=285,
            )
            v.addWidget(g, 1)
            put(
                v,
                hint(
                    f"单笔达到 {fmt(cfg.get('limit', 300000))}，或同日与同一对方转账达到 {cfg.get('count', 5)} 笔时提醒。双击查看流水。同额付款可能是正常消费，各组可能重叠。"
                ),
            )
        else:
            allrows, used, expenses = pi.refunds(self.d)
            items = [x for x in allrows if x[0]["date"].startswith(self.m)]

            def change(i):
                r, p, _ = items[i]
                candidates = [
                    t
                    for t in expenses.values()
                    if t["date"] <= r["date"]
                    and t["value"] - used[t["id"]] + (r["value"] if p is t else 0) >= r["value"]
                ]
                t = self.choose_tx(candidates, "选择原消费  ·  退款 " + fmt(r["value"]))
                if t and confirm(
                    self,
                    f"将退款 {fmt(r['value'])} 关联到 {t['date']} 的 {pi.peer(t)} {fmt(t['value'])}？只补充原消费关系。",
                ):
                    self.commit(lambda: r.update(refund_link=t["id"]), undo="关联退款")

            def apply(action):
                i = g.currentRow()
                if i < 0:
                    return message(self, "请选择退款流水。")
                r = items[i][0]
                if action == "edit":
                    return change(i)
                if action == "auto":
                    return self.commit(lambda: r.pop("refund_link", None), undo="恢复退款匹配")
                self.commit(lambda: r.update(refund_link=""), undo="解除退款匹配")

            put(
                v,
                row(
                    lab(f"已匹配 {sum(bool(p) for r, p, s in items)} / {len(items)} 笔", 16, INK, True),
                    None,
                    btn("恢复自动", lambda: apply("auto")),
                    btn("解除关联", lambda: apply("clear")),
                    btn("选择原消费", lambda: apply("edit"), "primary"),
                ),
            )
            g = table(
                ["退款日", "对方", "退款金额", "原消费日", "原金额", "实付净额", "匹配方式"],
                [
                    (
                        r["date"],
                        pi.peer(r),
                        money(r["value"]),
                        p["date"] if p else "—",
                        money(p["value"]) if p else "—",
                        money(p["value"] - used[p["id"]]) if p else "—",
                        (s, TEAL if p else GOLD),
                    )
                    for r, p, s in items
                ],
                change,
                height=270,
            )
            v.addWidget(g, 1)
            put(
                v,
                hint(
                    "优先匹配原单，其次采用 90 天内同账户、同商户、同额的唯一消费。存在疑问可手动选择。实付净额扣除该原单全部已匹配退款。账本仍按退款到账日冲减一次。"
                ),
            )
        if items:
            g.selectRow(0)
        self.v.addWidget(c, 1)

    def dealing_page(self):
        people, events = pi.contacts(self.d)

        def due(summary, key):
            return summary[key] - summary[pi.PAIRS[key]]

        groups = sorted(people.items(), key=lambda x: sum(x[1].values()), reverse=True)

        def total(k):
            return sum(max(0, due(v, k)) for v in people.values())

        put(
            self.v,
            metrics(
                ("借出待收", fmt(total("借出")), "按人汇总", TEAL),
                ("借入待还", fmt(total("借入")), "按人汇总", RED),
                ("代付待收", fmt(total("代付")), "已扣收回", BLUE),
                ("待报销", fmt(total("报销垫付")), "已扣到账", GOLD),
            ),
        )
        c, v = box(9, 15)
        search = QLineEdit()
        search.setPlaceholderText("按姓名筛选，点汇总行查看明细")
        search.setMaximumWidth(290)

        def edit(old=None, t=None):
            r = old or {}
            allowed = [k for k, value in pi.EVENTS.items() if not t or value == t["kind"]]
            a = ask(
                self,
                "登记往来" if not old else "编辑往来",
                [
                    (
                        "name",
                        "姓名或单位",
                        "text",
                        r.get("name") or (pi.peer(t) if t and pi.peer(t) != bd.UNKNOWN else search.text()),
                    ),
                    ("kind", "类型", allowed, r.get("kind")),
                    *(
                        []
                        if t
                        else [
                            ("date", "日期", "date", r.get("date", TODAY())),
                            ("value", "金额（元）", "positive", r.get("value", 0)),
                        ]
                    ),
                    ("note", "备注", "note", r.get("note", "")),
                ],
                (
                    f"关联 {t['date']}  {t['kind']}  {fmt(t['value'])}，金额与日期跟随原流水。"
                    if t
                    else "仅登记往来，不新增或修改收支流水。"
                ),
            )
            if not a:
                return
            if t:
                a.update(link=t["id"], value=t["value"], date=t["date"])
            if old:
                self.commit(lambda: old.update(a), undo="修改往来")
            else:
                self.commit(lambda: self.d.setdefault("dealings", []).append(dict(a, id=uid())), undo="登记往来")

        def link():
            linked = {r.get("link") for r in self.d.get("dealings", [])}
            rows = [t for t in self.d["tx"] if pi.actual(self.d, t) and t["id"] not in linked]
            t = self.choose_tx(rows, "选择已入账流水")
            if t:
                edit(t=t)

        put(
            v,
            row(
                lab("全部往来", 16, INK, True),
                None,
                search,
                btn("关联已有流水", link),
                btn("新增往来", lambda: edit(), "primary"),
            ),
        )
        summary = table(
            ["姓名 / 单位", "借出", "已收回", "借出余款", "借入余款", "代付余款", "待报销", "随礼", "收礼"],
            [
                (
                    name,
                    money(z["借出"]),
                    money(z["收回借款"]),
                    *[money(due(z, k)) for k in pi.PAIRS],
                    money(z["随礼"]),
                    money(z["收礼"]),
                )
                for name, z in groups
            ],
            height=128,
        )

        def show_person(i, j):
            search.setText(groups[i][0])
            filter_by(groups[i][0], True)

        summary.cellClicked.connect(show_person)
        v.addWidget(summary, 1)

        def action(delete=False):
            i = g.currentRow()
            if i < 0 or g.isRowHidden(i):
                return message(self, "请选中一条往来明细。")
            entry, valid, old = events[i]
            if delete:
                if confirm(self, "删除这条往来登记？关联的原始流水将保留。"):
                    self.commit(lambda: self.d["dealings"].remove(old), undo="删除往来")
            elif not valid:
                return message(self, "原流水已删除或归属变化。请删除该登记并重新关联。")
            else:
                edit(old, next((t for t in self.d["tx"] if t["id"] == old.get("link")), None))

        put(
            v,
            row(
                lab("往来明细", 15, INK, True),
                None,
                btn("显示全部", search.clear, "flat"),
                btn("编辑", lambda: action()),
                btn("删除登记", lambda: action(True), "danger"),
            ),
        )
        g = table(
            ["日期", "姓名 / 单位", "类型", "金额", "来源", "备注"],
            [
                (
                    r["date"],
                    r["name"],
                    r["kind"],
                    money(r["value"]),
                    ("待重新关联", RED) if not valid else "已关联" if r.get("link") else "手工登记",
                    r["note"],
                )
                for r, valid, _ in events
            ],
            lambda i: action(),
            height=134,
        )

        def filter_by(text, exact=False):
            g.clearSelection()
            g.setCurrentCell(-1, -1)
            for j, (r, _, _) in enumerate(events):
                g.setRowHidden(j, text != r["name"] if exact else pi.clean(text) not in pi.clean(r["name"]))

        search.textChanged.connect(filter_by)
        v.addWidget(g, 1)
        put(
            v,
            hint(
                "按同名、同类汇总，回款请登记为收回借款、归还借款等。负数表示回款超过登记额。往来独立跟踪，不改变账本余额和收支。"
            ),
        )
        self.v.addWidget(c, 1)

    def report_page(self):
        tab = self.panel_tabs("report_tab", ["月度报告", "年度趋势", "净资产曲线", "消费日历", "支出排行"])
        m = self.m
        y = m[:4]
        inc, out = stats(self.d, m)
        prev = month(m, -1)
        last = month(m, -12)
        prior = stats(self.d, prev)
        older = stats(self.d, last)

        def delta(a, b):
            if not b:
                return "基期为零" if a else "持平"
            return f"{(a - b) / abs(b):+.1%}"

        periods = [f"{y}-{i:02}" for i in range(1, 13) if f"{y}-{i:02}" <= month()]
        annual = [stats(self.d, p) for p in periods]
        if tab in (1, 2):
            if not periods:
                put(self.v, hint("所选年份暂无已发生月份。"))
                return
            net = [pi.wealth(self.d, p) for p in periods]
            change = [
                v - pi.wealth(self.d, month(periods[0], -1)) if i == 0 else v - net[i - 1]
                for i, v in enumerate(net)
            ]
            incoming = [r[0] for r in annual]
            expense = [r[1] for r in annual]
            surplus = [a - b for a, b in annual]
            if tab == 1:
                put(
                    self.v,
                    metrics(
                        ("年度收入", fmt(sum(incoming)), y + " 年", TEAL),
                        ("年度净支出", fmt(sum(expense)), "已扣退款", GOLD),
                        ("年度结余", fmt(sum(surplus)), "收入减净支出", BLUE),
                    ),
                )
            else:
                put(
                    self.v,
                    metrics(
                        ("期末净资产估算", fmt(net[-1]), periods[-1], TEAL),
                        ("年内变化", fmt(sum(change)), "较上年末", BLUE),
                        ("最近一个月变化", fmt(change[-1]), periods[-1], INK),
                    ),
                )
            c, v = box(9, 16)
            series = (
                [("收入", incoming, TEAL), ("支出", expense, GOLD), ("结余", surplus, BLUE)]
                if tab == 1
                else [("估算净资产", net, TEAL)]
            )
            put(
                v,
                row(
                    lab(y + " 年  ·  " + ("收支与结余" if tab == 1 else "月末净资产估算"), 16, INK, True),
                    None,
                    lab("双击月份查看月报", 13, MUTED),
                ),
                Chart([p[5:] + "月" for p in periods], series, 195, tab == 1),
            )

            def open_month(i):
                self.report_tab = 0
                self.selectMonth(periods[i])

            cols = ["月份", "收入", "净支出", "结余", "净资产估算", "较上月变化"]
            rows = [
                (p, money(incoming[i]), money(expense[i]), money(surplus[i]), money(net[i]), money(change[i]))
                for i, p in enumerate(periods)
            ]
            v.addWidget(table(cols, rows, open_month, height=146), 1)
            put(
                v,
                hint(
                    "按期初余额及已记录流水、资产估值推算。贷款按当前登记的剩余本金统一扣除，历史本金和缺失流水会影响估算。"
                ),
            )
            self.v.addWidget(c, 1)
            return
        put(
            self.v,
            metrics(
                ("收入", fmt(inc), "环比 " + delta(inc, prior[0]), TEAL),
                ("净支出", fmt(out), "环比 " + delta(out, prior[1]), GOLD),
                ("月度结余", fmt(inc - out), "同比 " + delta(inc - out, older[0] - older[1]), BLUE),
            ),
        )
        c, v = box(10, 16)
        if tab == 0:
            put(
                v,
                row(
                    lab(m + "  ·  收支对比", 17, INK, True),
                    None,
                    btn(
                        "导出月报",
                        lambda: self.savecsv(
                            ["项目", "本月", "上月", "环比", "去年同月", "同比"], report, "财务月报-" + m
                        ),
                    ),
                ),
            )

            def line(title, a, b, c):
                return (title, money(a), money(b), delta(a, b), money(c), delta(a, c))

            report = [
                line("收入", inc, prior[0], older[0]),
                line("净支出", out, prior[1], older[1]),
                line("结余", inc - out, prior[0] - prior[1], older[0] - older[1]),
            ]
            overview = table(["项目", "本月", "上月", "环比", "去年同月", "同比"], report, height=168)
            overview.setFixedHeight(171)
            put(v, overview)
            cur, _, detail = pi.expense_groups(self.d, m, "一级分类")
            before = pi.expense_groups(self.d, prev, "一级分类")[0]
            past = pi.expense_groups(self.d, last, "一级分类")[0]
            keys = sorted(
                set(cur) | set(before) | set(past), key=lambda k: abs(cur[k] - before[k]), reverse=True
            )
            up = max(keys, key=lambda k: cur[k] - before[k], default="")
            down = min(keys, key=lambda k: cur[k] - before[k], default="")
            text = []
            if up and cur[up] > before[up]:
                text.append(f"{up} 增加 {fmt(cur[up] - before[up])}")
            if down and cur[down] < before[down]:
                text.append(f"{down} 减少 {fmt(before[down] - cur[down])}")
            put(v, lab("较上月  ·  " + "    ".join(text) if text else "本月分类支出无变化", 15, TEAL, True))
            sub = [line(k, cur[k], before[k], past[k]) for k in keys]
            report.extend(sub)
            v.addWidget(
                table(
                    ["一级分类", "本月", "上月", "环比", "去年同月", "同比"],
                    sub,
                    lambda i: self.choose_tx(detail[keys[i]], keys[i], False),
                    height=145,
                ),
                1,
            )
            put(
                v,
                hint(
                    "净支出按退款到账日期冲减。匹配的退款归入原消费分类。比较采用上月及去年同月全月数据，未导入的月份按零处理。"
                ),
            )
        if tab == 3:
            _, daily, _ = pi.expense_groups(self.d, m, "分类")
            peak = max([1] + list(daily.values()))
            grid = QGridLayout()
            grid.setSpacing(6)
            for j, title in enumerate("一二三四五六日"):
                cell = lab("周" + title, 13, MUTED, True)
                cell.setAlignment(Qt.AlignCenter)
                grid.addWidget(cell, 0, j)

            def day_rows(key):
                rows = [
                    t
                    for t in self.d["tx"]
                    if t["date"] == key and pi.actual(self.d, t) and (t["kind"] == "支出" or t.get("refund"))
                ]
                self.choose_tx(rows, key + "  ·  消费与退款", False)

            for i, week in enumerate(calendar.Calendar().monthdayscalendar(int(y), int(m[5:]))):
                for j, day in enumerate(week):
                    if not day:
                        continue
                    key = m + f"-{day:02}"
                    value = daily[key]
                    b = btn(str(day) + "\n" + (money(value) if value else "—"), lambda key=key: day_rows(key))
                    b.setMinimumHeight(55)
                    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                    colors = ["#f3f6f5", "#d8f3e9", "#a6e1d1", "#57bea6", "#168973", "#096456"]
                    strength = min(5, 1 + int(4 * (max(0, value) / peak) ** 0.55)) if value > 0 else 0
                    color = "#fff1dd" if value < 0 else colors[strength]
                    b.setStyleSheet(
                        f"QPushButton{{padding:4px;background:{color};color:{'white' if strength >= 4 else INK};border:1px solid {color};border-radius:8px}} QPushButton:hover{{border-color:#087b66}}"
                    )
                    b.setToolTip(key + "  " + fmt(value))
                    grid.addWidget(b, i + 1, j)
            v.addLayout(grid, 1)
            put(v, hint("颜色越深，当天净支出越高。橙色表示当日退款多于支出。点日期查看流水。"))
        if tab == 4:
            mode = getattr(self, "rank_field", "对方")

            def select(key):
                self.rank_field = key
                self.go(20)

            put(
                v,
                row(
                    *[
                        btn(t, lambda t=t: select(t), "primary" if t == mode else "")
                        for t in ("对方", "往来人", "一级分类", "明细分类")
                    ],
                    None,
                    lab("双击查看对应流水", 13, MUTED),
                ),
            )
            values, _, detail = pi.expense_groups(self.d, m, "对方" if mode == "往来人" else mode)
            if mode == "往来人":
                people = {r["name"] for r in self.d.get("dealings", [])}
                values = Counter({k: x for k, x in values.items() if k in people})
            keys = sorted(values, key=values.get, reverse=True)
            total = sum(max(0, x) for x in values.values())
            data = [
                (
                    i + 1,
                    k,
                    len({t["id"] for t in detail[k]}),
                    money(values[k]),
                    f"{max(0, values[k]) / max(1, total):.1%}",
                    "",
                )
                for i, k in enumerate(keys)
            ]
            g = table(
                ["排名", mode, "笔数", "净支出", "占比", "金额占比"],
                data,
                lambda i: self.choose_tx(detail[keys[i]], keys[i], False),
                height=260,
            )
            for i, k in enumerate(keys):
                p = bar(max(0, values[k]) / max(1, total))
                p.setAttribute(Qt.WA_TransparentForMouseEvents)
                g.setCellWidget(i, 5, p)
            v.addWidget(g, 1)
            put(
                v,
                hint(
                    "往来人按“人情往来”中登记的姓名与流水显示名称匹配，可用商户合并统一别名。"
                    if mode == "往来人"
                    else "按金额从高到低排列，正净支出合计为占比分母。对方包含商户和个人。"
                ),
            )
        self.v.addWidget(c, 1)

    def income_page(self):
        self.v.addWidget(
            SpendingView(
                self.d,
                self.m[:4] if self.annual else self.m,
                self.income_mode,
                self.transaction,
                lambda mode: setattr(self, "income_mode", mode),
                self.save_labels,
                income=True,
            ),
            1,
        )

    def spending(self):
        self.v.addWidget(
            SpendingView(
                self.d,
                self.m[:4] if getattr(self, "annual", False) else self.m,
                getattr(self, "category_mode", False),
                self.transaction,
                lambda mode: setattr(self, "category_mode", mode),
                self.save_labels,
                filters=self.flow_filters,
            ),
            1,
        )

    def preview_spending(self, parent, book, added):
        w, v = modal(parent, "入账后支出预览")
        w.resize(982, 756)
        dates = sorted({t["date"][:7] for t in book["tx"]}, reverse=True) or [month()]
        months = QComboBox()
        months.addItems(dates + sorted({m[:4] for m in dates}, reverse=True))
        months.setCurrentText(
            self.m if self.m in dates else max((t["date"][:7] for t in added), default=month())
        )
        put(v, row(months, hint("合并原账本和本次拟入账记录，不含待确认和跳过的流水。尚未写入。")))
        view = SpendingView(book, months.currentText())
        view.exclude_own = self.flow_filters.value("flow/own", False, type=bool)
        view.exclude_card = self.flow_filters.value("flow/card", False, type=bool)
        view.refresh()
        v.addWidget(view, 1)

        def change(m):
            view.period = m
            view.refresh()

        months.currentTextChanged.connect(change)
        put(v, row(None, btn("返回检查", w.reject)))
        w.exec()
        w.deleteLater()

    def chooseMonth(self):
        m = ask(self, "选择月份", [("m", "月份", "month", self.m)])
        if m:
            self.selectMonth(m["m"])

    def selectMonth(self, m):
        self.m = m
        self.go(self.i)

    def commit(self, fn, alert=False, undo=None):
        before = copy.deepcopy(self.d)
        try:
            fn()
            bb.sync(self.d)
            ov.capture(self.d)
            if self.real == None:
                save(DB, encode(self.d, self.pw))
        except Exception:
            self.data = before
            raise
        if undo:
            self.history.append((undo, before, hashlib.sha256(encode(self.d)).digest()))
            self.history = self.history[-5:]
        else:
            self.history.clear()
        self.go(self.i)
        if alert:
            warnings = []
            for m in {self.m, month()}:
                prev = {b["id"]: (r, s) for b, x, r, s in budgets(before, m)}
                for b, x, r, s in budgets(self.d, m):
                    if s != "正常" and (b["id"] not in prev or prev[b["id"]][1] != s or prev[b["id"]][0] < r):
                        warnings.append(f"{m}   {b['cat']}  {s}  {r:.0%}")
            if warnings:
                message(self, "预算提醒\n\n" + "\n".join(warnings))

    def edit(self, key, old, data, alert=False):
        x = dict(old or {"id": uid()})
        x.update(data)
        if key == "tx" and old:
            if x["src"] != old["src"]:
                x.pop("wallet_from", None)
            if x["dst"] != old["dst"]:
                x.pop("wallet_to", None)

        def change():
            arr = self.d[key]
            if (
                key == "tx"
                and old
                and any(old.get(k) != x.get(k) for k in ("date", "kind", "src", "value", "dst"))
            ):
                om.drop(self.d, old["id"])
                x["manual_change"] = True
            if key == "tx" and old and (old["kind"] != x["kind"] or not (rec.eligible(x) or earned(self.d, x))):
                rec.unlink(self.d, old["id"])
            if old:
                arr[arr.index(old)] = x
            else:
                arr.append(x)

        self.commit(change, alert)

    def remove(self, key, item):
        if key == "accounts" and (
            len(self.d["accounts"]) == 1 or any(item["id"] in [t["src"], t["dst"]] for t in self.d["tx"])
        ):
            return message(self, "至少保留一个账户。已有流水的账户无法删除。")
        if key == "accounts" and (item.get("credit", {}).get("plans") or item.get("credit", {}).get("bills")):
            return message(self, "请先在信用卡管理中移除该卡的账单和分期计划。")
        prompt = "删除所选记录？此操作会重新计算相关数据。"
        if key == "accounts" and fa.kind(item):
            prompt = f"删除固定资产「{item['name']}」及其估值记录？总资产将随之更新，关联贷款会保留。"
        if key == "tx" and item.get("origin") == "adjustment":
            current = balance(self.d)[item["src"]]
            after = current + item["value"] * (-1 if item["kind"] == "收入" else 1)
            prompt = (
                "撤销这笔余额调整？"
                + self.names()[item["src"]]
                + " 的当前余额将从 "
                + fmt(current)
                + " 变为 "
                + fmt(after)
                + "。"
            )
        if key == "holdings":
            prompt = "删除这条持仓记录？银行流水和投资计划会保留。"
        if key == "fixed_income":
            prompt = "删除固定收入计划和关联？已入账的收入会保留。"
        if key == "loans":
            prompt = "移除贷款及自动生成的月供计划？固定资产将解除与该贷款的关联，原有估值和已记账流水会保留。"
        if key == "fixed":
            if "loan" in item:
                return message(self, "月供由贷款规划自动生成。请在「贷款规划」管理这笔贷款。")
            prompt = "删除这项固定支出计划和关联？已记账的付款流水会保留。"
        if key == "tx" and item["id"] in rec.linked(self.d):
            prompt = "删除已关联的收支流水？其余关联将保留，没有其他关联时对应计划将恢复待核对。"

        def remove_record():
            if key == "loans":
                fa.unlink(self.d, item["id"])
            if key == "tx":
                rec.unlink(self.d, item["id"])
                om.drop(self.d, item["id"])
            self.d[key].remove(item)

        if confirm(self, prompt):
            self.commit(remove_record)

    def listing(self, key, heading, head, rows, items, editor, note="", extras=None, height=270, add="新增"):
        c, v = box()

        def selected(fn):
            i = t.currentRow()
            if i < 0 and fn == self.adjust_balance:
                return fn()
            if i < 0:
                return message(self, "请先单击选中一行。")
            fn(items[i])

        top = row(lab(heading, 16, INK, True), None)
        if items:
            for text, fn in extras or []:
                put(top, btn(text, lambda fn=fn: selected(fn)))
            put(
                top,
                btn("编辑", lambda: selected(editor)),
                btn("删除", lambda: selected(lambda x: self.remove(key, x)), "danger"),
            )
        if add:
            put(top, btn("＋ " + add, editor, "primary"))
        v.addLayout(top)
        if note:
            v.addWidget(hint(note))
        if items:
            t = table(head, rows, lambda i: editor(items[i]), height)
            if key == "goals":
                t.setCurrentCell(0, 0)
            v.addWidget(t, 1)
        else:
            put(v, 24, lab("暂无记录", 15, MUTED), 24)
        self.v.addWidget(c, 1)

    def locations(self, current=False):
        dialog = BalanceDialog(
            self, self.d, month() if current else min(month(), self.m), demo_mode=self.real is not None
        )
        dialog.exec()
        if dialog.manage:
            self.go(2)
        dialog.deleteLater()

    def preview_locations(self, parent, book, added):
        period = max((t["date"][:7] for t in added), default=month())
        dialog = BalanceDialog(parent, book, min(month(), period), preview=True)
        dialog.exec()
        dialog.deleteLater()

    def home(self):
        a, l, q = assets(self.d)
        inc, out = stats(self.d, self.m)
        b = budgets(self.d, self.m)
        if not self.d["tx"] and not a and not l:
            c, v = box(8, 18)
            put(
                v,
                row(
                    lab("先设置账户余额，开始你的第一份月报", 17, TEAL, True),
                    None,
                    btn("设置账户", lambda: self.go(2)),
                    btn("智能对账", lambda: self.go(9)),
                    btn("导入账单", self.importer, "primary"),
                ),
                hint("在智能对账中可同时选择银行流水、微信和支付宝账单，检查重复扣款。"),
            )
            self.v.addWidget(c)
        self.v.addLayout(
            metrics(
                ("当前净资产", fmt(a - l), "资产扣除全部负债", TEAL),
                ("当月收入", fmt(inc), "仅计收入流水", INK),
                ("当月支出", fmt(out), "不含账户间转账", INK),
                (
                    "当月结余 · 查看余额  ›",
                    fmt(inc - out),
                    "储蓄率  " + (f"{(inc - out) / inc:.1%}" if inc else "—"),
                    RED if out > inc else TEAL,
                    self.locations,
                ),
            )
        )
        if self.m == month():
            cash = pi.cash(self.d)
            alerts = pi.alerts(self.d, self.m)
            c, v = box(7, 14)
            put(
                v,
                row(
                    lab("本月可自由支配", 15, INK, True),
                    lab(fmt(cash["available"]), 20, TEAL if cash["available"] >= 0 else RED, True),
                    btn("查看预留  ›", self.cash_plan, "flat"),
                    None,
                    btn(f"核对提醒 · {len(alerts)} 组", lambda: self.go(19), "flat"),
                    btn("财务报告", lambda: self.go(20)),
                ),
            )
            self.v.addWidget(c)
        self.v.addWidget(HomeTrends(self))
        receipts = [x for x in rec.rows_for(self.d, self.m, True) if x["left"]]
        if receipts:
            x = receipts[0]
            put(
                self.v,
                row(
                    lab("固定收入", 14, INK, True),
                    lab(x["date"] + "  " + x["rule"]["name"][:12] + "  ·  " + x["status"], 13, TEAL),
                    None,
                    btn(
                        f"{len(receipts)} 项待收   {fmt(sum(r['left'] for r in receipts))}  ›",
                        lambda: self.receipts_tab(0),
                        "flat",
                    ),
                ),
            )
        pending = [x for x in rec.rows_for(self.d, self.m) if x["left"]]
        if pending:
            x = pending[0]
            text = x["display_date"] + "  " + x["rule"]["name"][:12] + "  ·  " + x["status"]
            put(
                self.v,
                row(
                    lab("固定支出", 14, INK, True),
                    lab(text, 13, GOLD),
                    None,
                    btn(
                        f"{len(pending)} 项待核对   {fmt(sum(r['left'] for r in pending))}  ›",
                        lambda: self.fixed_tab(0),
                        "flat",
                    ),
                ),
            )
        months = [month(self.m, i) for i in range(-5, 1)]
        c, v = box()
        put(
            v,
            row(
                lab("收支趋势", 16, INK, True),
                lab("近 6 个月  /  元", 12, MUTED),
                None,
                btn("收入占比  ›", lambda: self.go(14), "flat"),
                btn("支出占比  ›", lambda: self.go(10), "flat"),
            ),
        )
        vals = [stats(self.d, m) for m in months]
        if any(sum(z) for z in vals):
            v.addWidget(
                Chart(
                    months,
                    [("收入", [x[0] for x in vals], "#0e967e"), ("支出", [x[1] for x in vals], "#edac62")],
                    182,
                    True,
                )
            )
        else:
            put(
                v,
                26,
                lab("还没有收支记录", 16, MUTED),
                hint("记一笔收入或支出后，这里会显示每月对比。"),
                btn(
                    "查看示例" if self.real == None else "新增流水",
                    self.preview if self.real == None else self.transaction,
                    "flat",
                ),
                15,
            )
        k, w = box(13)
        put(
            w,
            row(
                lab("资产结构", 16, INK, True),
                None,
                btn("余额分布", lambda: self.locations(True), "flat"),
                btn("管理  ›", lambda: self.go(2), "flat"),
            ),
        )
        for title, x, col in [("总资产", a, TEAL), ("总负债", l, RED), ("可用现金", q, BLUE)]:
            put(w, meter(title, fmt(x), x / max(a, l, 1), col))
        w.addStretch()
        r = row()
        r.addWidget(c, 3)
        r.addWidget(k, 2)
        self.v.addLayout(r)
        r = row()
        for j, (title, link) in enumerate([("预算执行", 3), ("储蓄进度", 5)]):
            k, w = box(13)
            put(
                w,
                row(
                    lab(title, 16, INK, True), None, btn("查看全部  ›", lambda link=link: self.go(link), "flat")
                ),
            )
            if j == 0:
                if b:
                    put(w, hint("占用率含固定待付款，实际支出另列。"))
                for item, x, ratio, status in b[:3]:
                    put(
                        w,
                        meter(
                            item["cat"][:10],
                            f"{status}   {ratio:.0%}",
                            ratio,
                            RED if ratio >= 1 else GOLD if status != "正常" else TEAL,
                        ),
                    )
            else:
                for g in self.d["goals"][:3]:
                    put(w, meter(g["name"][:11], f"{g['saved'] / g['target']:.0%}", g["saved"] / g["target"]))
            if not (b if j == 0 else self.d["goals"]):
                put(
                    w,
                    hint(
                        "本月固定待付 "
                        + fmt(bb.month_view(self.d, self.m)["pending"])
                        + "，设置限额可查看占用率。"
                        if j == 0
                        else "填写目标金额与日期，计算每月需要存下多少。"
                    ),
                    row(
                        btn("设置预算" if j == 0 else "新建目标", self.setbudget if j == 0 else self.setgoal),
                        None,
                    ),
                )
            w.addStretch()
            r.addWidget(k, 1)
        self.v.addLayout(r)

    def names(self):
        return {a["id"]: a["name"] for a in self.d["accounts"]}

    def cats(self):
        return list(
            dict.fromkeys(
                CATS
                + [t["cat"] for t in self.d["tx"]]
                + [b["cat"] for b in self.d["budgets"] if b["cat"] != "全部支出"]
            )
        )

    def people_page(self):
        period = (self.m, self.m[:4], "")[self.people_span]
        records = contacts.statement(self.d, period)
        inc, spent, refund = (sum(r[k] for r in records) for k in ("inc", "spent", "refund"))
        put(
            self.v,
            metrics(
                ("收入", fmt(inc), "已入账收入", TEAL),
                ("支出", fmt(spent), "退款前支出总额", RED),
                ("净支出", fmt(spent - refund), "已扣退款 " + fmt(refund), GOLD),
                ("收支净额", fmt(inc - spent + refund), "收入减净支出", INK),
            ),
        )
        c, v = box(9, 16)
        search = QLineEdit()
        search.setPlaceholderText("搜索姓名、商户或昵称")
        search.setClearButtonEnabled(True)
        search.setMaximumWidth(285)
        scope = QComboBox()
        scope.addItems(["全部往来", "双向收支", "有收入", "有支出"])
        status = lab("", 13, MUTED)
        sort = SortButton(
            self.sort_state,
            "People",
            {"往来总额": None, "收入": 1, "支出": 2, "净支出": 3, "净额": 4, "占比": 5, "笔数": None, "对方": 0},
        )
        search.setMinimumWidth(105)
        put(v, row(search, scope, sort, status, None, btn("查看账单", lambda: open_current(), "primary")))
        chart = Ring(contacts.ring([]), False, lambda i: pick(i))
        chart.setMinimumSize(184, 196)
        grid = table(
            ["对方", "收入", "支出", "净支出", "净额", "占比"],
            [],
            lambda i: self.person_statement(visible[i], period),
            height=220,
        )
        grid.setObjectName("contactGrid")
        grid.setCursor(Qt.PointingHandCursor)
        grid.horizontalHeader().setMinimumSectionSize(54)
        grid.setStyleSheet("QTableWidget::item{padding:0 2px;}QHeaderView::section{padding:8px 2px;}")
        grid.horizontalHeader().setSectionResizeMode(5, QHeaderView.Interactive)
        grid.setColumnWidth(5, 62)
        plots = row()
        plots.addWidget(chart, 3)
        plots.addWidget(grid, 7)
        v.addLayout(plots, 1)
        put(
            v,
            hint("双击对方看双向账单。图中占比按筛选后的收入、支出原额及退款合计计算，顶部合计为整个期间。"),
            hint("同名合并，待确认包含缺少名称的交易。本人互转、仅余额流水和余额调整可在「流水列表」查看。"),
        )
        self.v.addWidget(c, 1)
        visible = []

        def open_current():
            if 0 <= grid.currentRow() < len(visible):
                self.person_statement(visible[grid.currentRow()], period)
            else:
                message(self, "没有可查看的往来记录。")

        def pick(i):
            chunk = chart.data["groups"][i][2]
            if len(chunk) == 1:
                self.person_statement(chunk[0], period)
            else:
                pos = next(j for j, r in enumerate(visible) if r is chunk[0])
                grid.selectRow(pos)
                grid.scrollToItem(grid.item(pos, 0), QAbstractItemView.PositionAtTop)

        def fill(*_):
            q = search.text().strip().casefold()
            i = scope.currentIndex()
            visible[:] = [
                r
                for r in records
                if q in r["name"].casefold()
                and (
                    not i
                    or (i == 1 and r["inc"] and r["spent"] and r["name"] != bd.UNKNOWN)
                    or (i == 2 and r["inc"])
                    or (i == 3 and r["spent"])
                )
            ]
            chart.data = contacts.ring(visible)
            shades = {r["name"]: min(j, 7) for j, r in enumerate(visible)}
            visible.sort(key=contacts.SORT_KEYS[sort.field], reverse=sort.desc)
            chart.focus_group(-1)
            chart.setVisible(bool(visible))
            status.setText(f"{len(visible)} 组" if visible else "暂无符合条件的往来")
            grid.setRowCount(len(visible))
            for j, r in enumerate(visible):
                share = r["volume"] / chart.data["total"]
                values = [
                    r["name"],
                    money(r["inc"]),
                    money(r["spent"]),
                    money(r["spent"] - r["refund"]),
                    delta_text(r["net"]),
                    f"{share:.1%}" if share >= 0.0005 else "<0.1%",
                ]
                colors = [INK, TEAL, RED, GOLD, TEAL if r["net"] >= 0 else RED, MUTED]
                for k, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setForeground(QColor(colors[k]))
                    item.setToolTip(f"{r['name']}  ·  {len(r['lines'])} 笔  ·  {value}")
                    if k in (2, 3):
                        item.setToolTip(
                            f"{r['name']}  ·  支出 {fmt(r['spent'])} − 退款 {fmt(r['refund'])} = 净支出 {fmt(r['spent'] - r['refund'])}"
                        )
                    if k == 0:
                        dot = QPixmap(10, 10)
                        dot.fill(QColor(swatch(shades[r["name"]])))
                        item.setIcon(QIcon(dot))
                    grid.setItem(j, k, item)
            if visible:
                grid.selectRow(0)
                grid.scrollToTop()

        search.textChanged.connect(fill)
        scope.currentIndexChanged.connect(fill)
        sort.bind(grid, fill)

    def person_statement(self, record, period):
        name = record["name"]
        w, v = modal(self, name[:25] + "  ·  " + (period or "全部期间") + "  ·  往来账单")
        w.resize(1080, 714)
        put(
            v,
            metrics(
                ("收入", fmt(record["inc"]), "对方付给我", TEAL),
                ("支出", fmt(record["spent"]), "退款前", RED),
                ("退款", fmt(record["refund"]), "冲减支出", BLUE),
                ("净额", fmt(record["net"]), "收入 − 支出 + 退款", INK),
            ),
        )
        lines = record["lines"]
        names = self.names()
        headers = ["日期", "时间", "类型", "收入 / 元", "支出 / 元", "退款 / 元", "分类或标记", "账户", "备注"]
        rows = []
        for t, kind, amount in lines:
            values = [money(amount) if kind == k else "—" for k in ("收入", "支出", "退款")]
            note = wallet_note(t)
            if t.get("recipient_parts"):
                note = "合单分摊 · 整笔 " + fmt(t["value"]) + "  " + note
            rows.append(
                [
                    t["date"],
                    t.get("clock", ""),
                    kind,
                    *values,
                    t.get("analysis_tag") or t["cat"],
                    names[t["src"]],
                    note,
                ]
            )
        search = QLineEdit()
        search.setPlaceholderText("搜索日期、账户、分类或备注")
        search.setClearButtonEnabled(True)
        kindbox = QComboBox()
        kindbox.addItems(["全部类型", "收入", "支出", "退款"])
        status = lab("", 13, MUTED)
        sort = SortButton(
            self.sort_state,
            "Statement",
            {"日期": 0, "金额": None, "收入": 3, "支出": 4, "退款": 5, "类型": 2, "分类": 6, "账户": 7},
        )
        put(v, row(search, kindbox, sort, None, status))
        chosen = []

        def edit(i):
            chosen.append(lines[i][0])
            w.accept()

        grid = table(headers, rows, edit, height=264)
        grid.setObjectName("statementGrid")
        grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        grid.horizontalHeader().setMinimumSectionSize(54)
        for j, width in [(0, 104), (1, 83), (2, 62), (3, 100), (4, 100), (5, 100), (6, 118), (7, 155)]:
            grid.horizontalHeader().setSectionResizeMode(j, QHeaderView.Interactive)
            grid.setColumnWidth(j, width)
        grid.horizontalHeader().setSectionResizeMode(8, QHeaderView.Stretch)
        for i, (_, kind, _) in enumerate(lines):
            col, color = {"收入": (3, TEAL), "支出": (4, RED), "退款": (5, BLUE)}[kind]
            for j in (2, col):
                grid.item(i, j).setForeground(QColor(color))
        indices = []

        def apply(*_):
            grid.clearSelection()
            indices.clear()
            q = search.text().strip().casefold()
            for i, r in enumerate(rows):
                hide = bool(
                    (kindbox.currentIndex() and kindbox.currentText() != r[2]) or q not in " ".join(r).casefold()
                )
                grid.setRowHidden(i, hide)
                if not hide:
                    indices.append(i)
            inc, out, refund = contacts.amounts([lines[i] for i in indices])
            status.setText(f"已显示 {len(indices)} / {len(lines)} 笔   ·   筛选净额 {fmt(inc - out + refund)}")

        search.textChanged.connect(apply)
        kindbox.currentIndexChanged.connect(apply)

        def sort_lines():
            amount = lambda i: lines[i][2]
            sort.reorder(
                lines,
                rows,
                {
                    "日期": lambda i: tuple(rows[i][:2]),
                    "金额": amount,
                    "收入": amount,
                    "支出": amount,
                    "退款": amount,
                    "分类": lambda i: rows[i][6],
                    "类型": lambda i: rows[i][2],
                    "账户": lambda i: rows[i][7],
                },
            )
            apply()

        sort.bind(grid, sort_lines)
        v.addWidget(grid, 1)
        cmd = []

        def rename():
            picked = [
                lines[x.row()][0] for x in grid.selectionModel().selectedRows() if not grid.isRowHidden(x.row())
            ]
            choice = edit_labels(w, self.d, picked, "recipient")
            if choice:
                cmd.append(choice)
                w.accept()

        def export():
            if not indices:
                return message(w, "当前筛选没有流水。")
            self.savecsv(
                ["对方"] + headers, [[name] + rows[i] for i in indices], "往来账单-" + (period or "全部期间")
            )

        put(
            v,
            hint(
                ("待确认包含多个未知对方，请分别核对。" if name == bd.UNKNOWN else "同名记录按显示名称合并。")
                + "选中一笔或多笔后设置对方，可统一昵称或区分同名。双击编辑原流水。"
            ),
            row(
                btn("全选可见", grid.selectAll, "flat"),
                btn("设置对方", rename),
                None,
                btn("导出筛选账单", export),
                btn("关闭", w.reject, "primary"),
            ),
        )
        w.exec()
        w.deleteLater()
        if chosen:
            self.transaction(chosen[0])
        if cmd:
            self.save_labels(*cmd)

    def ledger(self):
        def switch(people, period=0):
            self.people = people
            self.people_span = period
            self.go(1)

        tabs = row(
            btn("按对方", lambda: switch(True, self.people_span), "primary" if self.people else ""),
            btn("流水列表", lambda: switch(False, self.people_span), "" if self.people else "primary"),
            None,
        )
        if self.people:
            for i, title in enumerate(("月度", "年度", "全部期间")):
                put(tabs, btn(title, lambda i=i: switch(True, i), "primary" if i == self.people_span else ""))
        if not self.people:
            sort = SortButton(
                self.sort_state,
                "Ledger",
                {"日期": 0, "金额": 6, "类型": 1, "分类": 2, "标记": 3, "对方": 4, "账户": 5},
            )
            put(tabs, sort)
        put(self.v, tabs)
        if self.people:
            return self.people_page()
        names = self.names()
        tx = sorted((t for t in self.d["tx"] if t["date"][:7] == self.m), key=lambda t: t["date"], reverse=True)
        search = QLineEdit()
        search.setPlaceholderText("搜索标记、分类、对方或备注")
        kind = QComboBox()
        kind.addItems(
            [
                "全部类型",
                "收入",
                "支出",
                "本人互转",
                "信用卡还款",
                "待核对",
                "仅入账",
                "仅出账",
                "退款",
                "余额调整",
            ]
        )
        self.v.addLayout(
            row(
                search,
                kind,
                btn("智能对账", lambda: self.go(9), "primary"),
                btn("导入账单", self.importer),
                btn("导出本月", lambda: self.export(tx)),
            )
        )
        data = [
            (
                t["date"],
                ("余额调整", BLUE)
                if t.get("origin") == "adjustment"
                else (om.label(self.d, t), BLUE)
                if om.label(self.d, t)
                else ("待核对", GOLD)
                if om.pending(self.d, t)
                else (("仅入账" if t["kind"] == "收入" else "仅出账"), BLUE)
                if t.get("exclude")
                else ("退款", BLUE)
                if t.get("refund")
                else (t["kind"], TEAL if t["kind"] == "收入" else RED if t["kind"] == "支出" else BLUE),
                t["cat"],
                t.get("analysis_tag", ""),
                (om.active(self.d, t) or {}).get("peer") or (bd.party(t, names) if bd.taggable(t) else ""),
                names[t["src"]]
                + (" · 内部划转" if t.get("wallet_internal") else " → " + names[t["dst"]] if t["dst"] else ""),
                money(t["value"]),
                wallet_note(t),
            )
            for t in tx
        ]
        self.listing(
            "tx",
            f"交易记录   ·   {len(tx)} 笔",
            ["日期", "类型", "分类", "用途标记", "对方", "账户", "金额 / 元", "备注"],
            data,
            tx,
            self.transaction,
            "按 Ctrl 或 Shift 多选流水，可改为本人互转。同日同额的一收一支可配对。选中手动互转可恢复原收支。",
            height=340,
            add=None,
        )
        if tx:
            t = self.v.itemAt(self.v.count() - 1).widget().findChild(QTableWidget)

            t.setSelectionMode(QAbstractItemView.ExtendedSelection)

            def annotate(key):
                rows = [tx[x.row()] for x in t.selectionModel().selectedRows() if not t.isRowHidden(x.row())]
                cmd = edit_labels(self, self.d, rows, key)
                if cmd:
                    self.save_labels(*cmd)

            tools = t.parentWidget().layout().itemAt(0).layout()
            tools.insertWidget(2, btn("标记用途", lambda: annotate("analysis_tag"), "primary"))
            tools.insertWidget(3, btn("设置对方", lambda: annotate("recipient")))
            move = btn("改为本人互转", lambda: annotate("self_override"))

            def selection():
                chosen = [tx[x.row()] for x in t.selectionModel().selectedRows() if not t.isRowHidden(x.row())]
                restore = bool(chosen) and all(om.manual(self.d, r) for r in chosen)
                move.setText("恢复原收支" if restore else "改为本人互转")
                move.setEnabled(restore or (bool(chosen) and all(om.can_change(self.d, r) for r in chosen)))

            t.itemSelectionChanged.connect(selection)
            selection()
            tools.insertWidget(4, move)

            def apply():
                t.clearSelection()
                t.setCurrentCell(-1, -1)
                for j, r in enumerate(data):
                    t.setRowHidden(
                        j,
                        search.text().lower() not in str(r).lower()
                        or kind.currentIndex() > 0
                        and kind.currentText() != r[1][0]
                        and not (
                            r[1][0] == "待核对"
                            and kind.currentText() == tx[j]["kind"]
                            and not tx[j].get("exclude")
                        ),
                    )

            search.textChanged.connect(apply)
            kind.currentTextChanged.connect(apply)
            t.setObjectName("ledgerGrid")

            def sort_tx():
                sort.reorder(
                    tx,
                    data,
                    {
                        "日期": lambda i: (tx[i]["date"], tx[i].get("clock") or ""),
                        "金额": lambda i: tx[i]["value"],
                        "类型": lambda i: data[i][1][0],
                        "分类": lambda i: data[i][2],
                        "标记": lambda i: data[i][3],
                        "对方": lambda i: data[i][4],
                        "账户": lambda i: data[i][5],
                    },
                )
                apply()

            sort.bind(t, sort_tx)
        else:
            sort.setEnabled(False)

    def transaction(self, t=None):
        if t and t.get("origin") == "adjustment":
            return message(
                self,
                "余额调整  "
                + wallet_note(t)
                + "\n如需撤销，请选中该笔记录后点删除。也可以在资产负债里重新修改当前余额。",
            )
        if t and t.get("wallet_internal"):
            return message(self, "同一钱包内的历史划转保留备查，不影响余额和支出。" + wallet_note(t))
        x = t or {}
        linked = bool((om.active(self.d, x) or {}).get("other"))
        names = self.names()
        rev = {v: k for k, v in names.items()}
        lst = list(rev)

        def validate(r):
            require(r["date"] <= TODAY(), "未来收支请在现金流预测里添加。")
            require(r["kind"] != "转账" or r["src"] != r["dst"], "请先添加另一个账户，再选择不同的转入账户。")
            require(r["counting"] != "冲减支出" or r["kind"] == "收入", "退款请用收入方向录入。")
            require(r["cat"] != "全部支出", "此名称保留给总预算。")
            require(
                len(r.get("analysis_tag", "")) <= 55 and len(r.get("recipient", "")) <= 55,
                "对方和用途标记最多各 55 字。",
            )
            require(not x.get("recipient_parts") or not r.get("recipient"), "合单按各订单统计，请留空对方。")
            if (
                r.get("analysis_tag", "").strip() == "本人互转"
                and not linked
                and r["kind"] != "转账"
                and r.get("ownership") != "本人互转"
            ):
                require(False, "请在「归属」选择「本人互转」，或清空同名的收支标记后保存。")

        r = ask(
            self,
            "编辑流水" if t else "记一笔",
            [
                ("kind", "类型", ["支出", "收入", "转账"], x.get("kind")),
                ("value", "金额（元）", "positive", x.get("value")),
                (
                    "date",
                    "交易日期",
                    "date",
                    x.get("date", min(TODAY(), self.m + "-01") if self.m != month() else TODAY()),
                ),
                ("src", "账户 / 转出", lst, names.get(x.get("src"))),
                ("dst", "转入账户", lst, names.get(x.get("dst"), lst[-1])),
                ("cat", "分类", self.cats(), x.get("cat")),
                ("note", "备注", "note", x.get("note")),
                (
                    "counting",
                    "收支统计",
                    ["正常计入", "仅变动余额", "冲减支出"],
                    "仅变动余额" if x.get("exclude") else "冲减支出" if x.get("refund") else "正常计入",
                ),
                ("analysis_tag", "收支标记（选填）", "note", x.get("analysis_tag", "")),
                ("recipient", "手填对方（选填）", "note", x.get("recipient", "")),
                *(
                    []
                    if linked
                    else [
                        (
                            "ownership",
                            "归属",
                            ["自动识别", "本人互转", "按原收支设置"],
                            {"本人": "本人互转", "外部": "按原收支设置"}.get(x.get("self_override"), "自动识别"),
                        )
                    ]
                ),
            ],
            "已配对 · " + om.label(self.d, x) + "。修改日期、金额、类型或账户会解除配对。"
            if linked
            else "本人互转只变动余额。手动指定归属不会补记另一端。两端都未入账时，直接选「转账」类型。",
            validate,
        )
        if r:
            if "ownership" in r:
                ownership = r.pop("ownership")
                r["self_override"] = (
                    {"本人互转": "本人", "按原收支设置": "外部"}.get(ownership, "")
                    if r["kind"] != "转账"
                    else ""
                )
            if r.get("analysis_tag", "").strip() == "本人互转":
                r["analysis_tag"] = ""
            if r["kind"] == "转账":
                r["recipient"] = ""
            r["refund"] = r["counting"] == "冲减支出" and r["kind"] == "收入"
            r["exclude"] = r.pop("counting") == "仅变动余额" and r["kind"] != "转账"
            r["src"] = rev[r["src"]]
            r["dst"] = rev[r["dst"]] if r["kind"] == "转账" else ""
            if r["dst"]:
                r["cat"] = "转账"
            self.m = r["date"][:7]
            self.edit("tx", t, r, True)

    def adjust_balance(self, account=None, parent=None):
        host = parent or self
        w, v = modal(host, "修改当前余额")
        w.resize(514, 440)
        accounts = self.d["accounts"]
        balances = balance(self.d)
        picker = QComboBox()
        for a in accounts:
            picker.addItem(a["name"], a["id"])
        if account:
            picker.setCurrentIndex(picker.findData(account["id"]))
        value = QLineEdit()
        value.setPlaceholderText("输入实际余额，清零填 0")
        value.setMaxLength(22)
        value.setObjectName("actualBalance")
        note = QLineEdit()
        note.setPlaceholderText("可选，例如核对钱包余额")
        note.setMaxLength(80)
        current = lab("", 19, INK, True)
        helptext = hint("")
        delta = lab("", 14, TEAL, True, True)
        delta.setObjectName("adjustDelta")
        submit = btn("保存调整", w.accept, "primary")
        submit.setDefault(True)
        layout = QFormLayout()
        layout.setVerticalSpacing(14)
        layout.setHorizontalSpacing(18)
        layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        for title, control in [
            ("账户", picker),
            ("账本余额", current),
            ("实际余额（元）", value),
            ("备注", note),
        ]:
            layout.addRow(title, control)
        put(
            v,
            layout,
            helptext,
            delta,
            hint("差额按今天的日期记为余额调整。只改变本地账本，不影响收支、预算或支出占比。"),
            row(None, btn("取消", w.reject), submit),
        )

        def preview():
            submit.setEnabled(False)
            if not value.text().strip():
                delta.setText("填写后可预览差额")
                return
            try:
                target = adjustment_target(value.text())
            except ValueError as exc:
                delta.setText(str(exc))
                return
            if fa.kind(accounts[picker.currentIndex()]) and target < 0:
                delta.setText("固定资产估值不能为负数。")
                return
            change = target - balances[picker.currentData()]
            if change == 0:
                delta.setText("与当前余额相同，无需调整。")
                return
            delta.setText(
                ("将增加 " if change > 0 else "将减少 ") + fmt(abs(change)) + "    ·    调整后 " + fmt(target)
            )
            submit.setEnabled(True)

        def changed():
            a = accounts[picker.currentIndex()]
            current.setText(fmt(balances[a["id"]]))
            group = wallet_group(a["name"]) if a["kind"] == "支付钱包" else ""
            if group == "微信":
                explain = "请填写微信零钱和零钱通的合计余额。"
            elif group == "支付宝":
                explain = "请填写支付宝余额和余额宝的合计余额。"
            elif fa.kind(a):
                explain = "输入未扣贷款的当前估值，保存到固定资产估值记录。"
            elif a["kind"] in TYPES[-2:]:
                explain = "欠款请填负数，例如欠款 500 元填 -500。已还清填 0。"
            else:
                explain = "填写该账户现在的总余额，软件会计算需要调整的差额。"
            helptext.setText(explain)
            value.clear()
            note.clear()
            preview()

        picker.currentIndexChanged.connect(changed)
        value.textChanged.connect(preview)
        changed()
        value.setFocus()
        accepted = w.exec()
        w.deleteLater()
        if not accepted:
            return False
        selected = accounts[picker.currentIndex()]
        if fa.kind(selected):
            updated = fa.valuation(self.d, selected, adjustment_target(value.text()), TODAY(), note.text())
            self.edit("accounts", selected, updated)
            return True
        entry = balance_adjustment(self.d, picker.currentData(), adjustment_target(value.text()), note.text())
        if not entry:
            return False
        entry["clock"] = datetime.now().strftime("%H:%M:%S")
        self.commit(lambda: self.d["tx"].append(entry))
        return True

    def property_page(self):
        report = fa.summary(self.d)
        rows = report["rows"]
        put(
            self.v,
            metrics(
                ("固定资产估值", fmt(report["total"]), f"共 {len(rows)} 项 · 已计入总资产", TEAL),
                ("关联贷款本金", fmt(report["debt"]), "取自贷款规划", RED),
                ("固定资产净值", fmt(report["equity"]), "估值减关联本金", INK),
                (
                    "较购入价变动",
                    fmt(report["change"]) if report["known"] else "—",
                    f"{report['known']} 项已填购入价",
                    BLUE,
                ),
            ),
        )
        extra = [a for a in self.d["accounts"] if a["kind"] == "其他资产" and not fa.kind(a)]

        def convert():
            choice = ask(
                self,
                "登记已有资产",
                [("name", "已有账户", [a["name"] for a in extra], None)],
                "直接使用该账户的当前余额和原有流水。",
            )
            if choice:
                self.property_edit(next(a for a in extra if a["name"] == choice["name"]))

        def toolbar():
            return row(
                lab("资产清单", 17, INK, True),
                None,
                btn("登记已有账户", convert) if extra else 0,
                btn("＋ 新增固定资产", self.property_edit, "primary"),
            )

        if not rows:
            c, v = box(16, 22)
            put(
                v,
                toolbar(),
                18,
                lab("登记一项房产或车辆", 20, INK, True),
                hint("填写你所持份额的当前估值。购入价、购入日期和贷款可以稍后补充。"),
            )
            for label, detail in [
                ("房产", "自住房、出租房或商铺"),
                ("车辆", "汽车、摩托车等交通工具"),
                ("车位", "单独计价的车位或车库"),
                ("设备", "生产设备或其他长期持有的资产"),
            ]:
                put(
                    v,
                    row(
                        lab(label, 15, TEAL, True),
                        12,
                        hint(detail),
                        None,
                        btn(
                            "登记" + label + "  ›",
                            lambda label=label: self.property_edit(template=label),
                            "flat",
                        ),
                    ),
                )
            put(v, None, hint("已有房产、车辆账户会自动显示。登记资产不会扣减现金，也不会产生收入或支出。"))
            self.v.addWidget(c, 1)
            return
        groups = report["groups"]
        c, v = box(9, 16)
        put(v, toolbar())
        total = sum(max(0, r["value"]) for r in rows)
        breakdown = row()
        for j, (k, val) in enumerate(groups.most_common()):
            breakdown.addLayout(meter(k, fmt(val), max(0, val) / (total or 1), swatch(j)), 1)
        put(v, breakdown)
        fields = ["名称", "类别", "购入价", "当前估值", "较购入价", "剩余本金", "资产净值", "估值日期"]
        data = []
        for r in rows:
            delta = r["change"]
            data.append(
                (
                    r["name"],
                    r["label"],
                    money(r["cost"]) if r["cost"] is not None else "—",
                    (money(r["value"]), TEAL),
                    (delta_text(delta), TEAL if delta >= 0 else RED) if delta is not None else "—",
                    money(r["debt"]) if r["loan"] else "—",
                    money(r["equity"]),
                    r["marks"][-1]["date"] if r["marks"] else "账户余额",
                )
            )

        def details(i):
            self.property_details(rows[i])

        g = table(fields, data, details, height=175)
        g.setObjectName("fixedAssetGrid")
        g.setStyleSheet("QTableWidget::item{padding:0 3px;}QHeaderView::section{padding:8px 3px;}")
        g.horizontalHeader().setMinimumSectionSize(95)
        g.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        for i, r in enumerate(rows):
            if r["loan"]:
                g.item(i, 5).setToolTip(r["loan"]["name"] + " · " + fmt(r["debt"]))
        selected = getattr(self, "selected_asset", None)
        g.selectRow(next((j for j, r in enumerate(rows) if r["account"]["id"] == selected), 0))
        v.addWidget(g, 1)

        def chosen():
            return rows[max(g.currentRow(), 0)]["account"]

        put(
            v,
            row(
                btn("估值记录", lambda: details(max(0, g.currentRow()))),
                btn("编辑资料", lambda: self.property_edit(chosen())),
                btn("删除", lambda: self.remove("accounts", chosen()), "danger"),
                None,
                btn("更新估值", lambda: self.revalue(chosen()), "primary"),
            ),
            hint(
                "双击查看详情。金额单位为元，估值变动不计入收支。贷款本金已计入总负债，关联后仅用于计算单项净值。"
            ),
        )
        self.v.addWidget(c, 1)

    def property_edit(self, old=None, template="房产"):
        a = old or {}
        meta = a.get("asset", {})
        label = fa.kind(a) if old else template
        if not label:
            label = "其他固定资产"
        taken = {acc["asset"]["loan_id"] for acc in self.d["accounts"] if acc is not old and acc.get("asset")}
        choices = {"不关联贷款": ""}
        for j, l in enumerate(self.d["loans"], 1):
            if l["id"] not in taken:
                choices[f"{j} · {l['name']}  {fmt(l['amount'])}"] = l["id"]
        linked = next((s for s, k in choices.items() if k == meta.get("loan_id")), "不关联贷款")
        cost = meta.get("cost")
        current = balance(self.d)[a["id"]] if old else None
        result = []

        def validate(r):
            price = fen(r["cost"]) if r["cost"] else None
            require(price is None or price >= 0, "购入价不能是负数。")
            result[:] = [
                fa.updated(
                    self.d,
                    old,
                    name=r["name"],
                    label=r["type"],
                    cost=price,
                    acquired=r["acquired"],
                    value=r["value"],
                    day=r["day"],
                    note=r["note"],
                    loan_id=choices[r["loan"]],
                )
            ]

        r = ask(
            self,
            "编辑固定资产" if old else "新增固定资产",
            [
                ("name", "资产名称", "text", a.get("name", "")),
                ("type", "资产类别", list(fa.KINDS), label),
                ("cost", "购入价（元，选填）", "note", f"{cost / 100:.2f}" if cost is not None else ""),
                ("acquired", "购入日期（选填）", "note", meta.get("acquired", "")),
                ("value", "当前估值（元）", "money", current),
                ("day", "估值日期", "date", TODAY()),
                ("loan", "关联贷款", list(choices), linked),
                ("note", "备注（选填）", "note", meta.get("note", "")),
            ],
            "购入日期示例 2024-06-15。估值请填未扣贷款的金额，贷款在「贷款规划」登记后可选。只修改资料不会新增估值记录。"
            if old
            else "购入日期示例 2024-06-15。估值请填未扣贷款的金额，按你持有的份额登记。贷款在「贷款规划」登记后可选。",
            validate,
        )
        if not r:
            return
        self.selected_asset = result[0]["id"]
        self.edit("accounts", old, result[0])

    def revalue(self, a):
        current = balance(self.d)[a["id"]]
        result = []

        def validate(r):
            result[:] = [fa.valuation(self.d, a, r["value"], r["day"], r["note"])]

        r = ask(
            self,
            "更新估值",
            [
                ("value", "最新估值（元）", "money", current),
                ("day", "估值日期", "date", TODAY()),
                ("note", "估值依据（选填）", "note", ""),
            ],
            a["name"] + "  ·  当前估值 " + fmt(current) + "。填写变动后的完整金额，历史记录会保留。",
            validate,
        )
        if r:
            self.selected_asset = a["id"]
            self.edit("accounts", a, result[0])

    def property_details(self, r):
        a = r["account"]
        meta = a.get("asset", {})
        loan = r["loan"]
        w, v = modal(self, r["name"][:26] + "  ·  资产详情")
        w.resize(815, 585)
        put(
            v,
            metrics(
                ("当前估值", fmt(r["value"]), r["label"], TEAL),
                ("关联本金", fmt(r["debt"]), loan["name"][:17] if loan else "未关联贷款", RED),
                ("资产净值", fmt(r["equity"]), "估值减剩余本金", INK),
            ),
            hint(
                "购入价  "
                + (fmt(r["cost"]) if r["cost"] is not None else "未填写")
                + "    ·    购入日期  "
                + (meta.get("acquired") or "未填写")
            ),
            hint(meta["note"]) if meta.get("note") else 0,
            lab("估值记录", 16, INK, True),
        )
        if r["marks"]:
            g = table(
                ["估值日期", "变动前 / 元", "估值 / 元", "变动 / 元", "备注"],
                [
                    (
                        x["date"],
                        money(x["before"]),
                        money(x["value"]),
                        delta_text(x["value"] - x["before"]),
                        x["note"],
                    )
                    for x in reversed(r["marks"])
                ],
                height=146,
            )
            g.setObjectName("valuationGrid")
            v.addWidget(g, 1)
        else:
            put(v, hint("当前采用已有账户余额，更新估值后将在这里记录变化。"), None)
        put(
            v,
            hint("历史估值按登记时保存。后续记入该账户的流水也会改变当前余额。"),
            row(
                btn("编辑资料", lambda: w.done(2)),
                None,
                btn("关闭", w.reject),
                btn("更新估值", w.accept, "primary"),
            ),
        )
        code = w.exec()
        w.deleteLater()
        if code == 1:
            self.revalue(a)
        if code == 2:
            self.property_edit(a)

    def credit_page(self):
        self.v.setSpacing(12)
        accounts = cc.cards(self.d)
        balances = balance(self.d)
        limits = [a.get("credit", {}).get("limit", 0) for a in accounts]
        debt = [max(0, -balances[a["id"]]) for a in accounts]
        bills = [cc.bills(self.d, a) for a in accounts]
        latest = [bs[-1] for bs in bills if bs]
        active = [b for b in latest if b["left"]]
        nearest = min((b["due"] for b in active), default="暂无到期")
        available = [max(0, n - v) for n, v in zip(limits, debt) if n]
        put(
            self.v,
            metrics(
                (
                    "信用额度",
                    fmt(sum(limits)) if any(limits) else "未设置",
                    f"已设置 {len(available)} / {len(accounts)} 个账户",
                    INK,
                ),
                ("当前占用", fmt(sum(debt)), "已计入总负债", RED),
                ("可用额度", fmt(sum(available)) if available else "未设置", "仅汇总已设额度的账户", TEAL),
                (
                    "本期剩余应还",
                    fmt(sum(b["left"] for b in active)) if latest else "暂无账单",
                    ("到期 " + nearest if active else "按各账户最新账单")
                    + (" · 估算" if any(x["estimated"] for x in active) else ""),
                    GOLD,
                ),
            ),
        )
        c, v = box(8, 15)
        put(
            v,
            row(
                lab("信用卡与信用支付", 16, INK, True),
                None,
                btn("导入账单", self.load_batch),
                btn("＋  添加信用卡", self.credit_edit, "primary"),
            ),
        )
        self.v.addWidget(c)
        if not accounts:
            put(v, hint("添加卡片，或导入银行流水建立账户。可在这里记录额度、账单日、还款日和分期。"))
            self.v.addStretch()
            return
        data = []
        for a, n, used, bs in zip(accounts, limits, debt, bills):
            cfg = a.get("credit", {})
            dues = bs[-1] if bs else {}

            def ordinal(key):
                return str(cfg[key]) + " 日" if cfg.get(key) else "—"

            data.append(
                (
                    a["name"],
                    "信用支付" if a["name"] in ("花呗", "浙商银行信用购") else "信用卡",
                    money(n) if n else "未设置",
                    money(used),
                    money(max(0, n - used)) if n else "—",
                    ordinal("cut"),
                    ordinal("due"),
                    (money(dues["left"]), GOLD) if dues else "—",
                )
            )
        grid = table(
            ["账户", "类型", "总额度", "已用", "可用", "账单日", "还款日", "本期待还"],
            data,
            lambda i: self.credit_edit(accounts[i]),
            height=110,
        )
        grid.setObjectName("creditGrid")
        grid.setSelectionMode(QAbstractItemView.SingleSelection)
        grid.setFixedHeight(min(4, len(accounts)) * 42 + 43)
        idx = next((i for i, a in enumerate(accounts) if a["id"] == getattr(self, "current_credit", "")), 0)
        grid.selectRow(idx)
        grid.scrollToItem(grid.item(idx, 0))
        a = accounts[idx]
        self.current_credit = a["id"]

        def select(i, *_):
            if 0 <= i < len(accounts) and self.current_credit != accounts[i]["id"]:
                self.current_credit = accounts[i]["id"]
                self.go(17)

        grid.currentCellChanged.connect(select)

        def toggle(i):
            self.credit_tab = i
            self.go(17)

        cfg = a.get("credit", {})
        mode = getattr(self, "credit_tab", 0)
        summary = hint(
            ("溢缴款 " + fmt(balances[a["id"]]) if balances[a["id"]] > 0 else "当前欠款 " + fmt(debt[idx]))
            + "   ·   "
            + ("已含在其他计划" if cfg.get("included") else "还款单列预测")
        )
        summary.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        put(
            v,
            grid,
            row(
                summary,
                btn("核对余额", lambda: self.adjust_balance(a)),
                btn("设置卡片", lambda: self.credit_edit(a)),
                btn("记录还款", lambda: self.credit_pay(a), "primary"),
            ),
        )
        c, v = box(9, 15)
        self.v.addWidget(c, 1)
        v.setAlignment(Qt.AlignTop)
        tabs = row(lab(a["name"][:20], 16, INK, True), None)
        for i, label in enumerate(("账单", "分期", "卡片流水")):
            put(tabs, btn(label, lambda i=i: toggle(i), "primary" if i == mode else ""))
        put(v, tabs)
        if mode == 0:
            rows = list(reversed(bills[idx]))
            vals = [
                (
                    r["cut"],
                    r["due"],
                    money(r["amount"]),
                    money(min(r["paid"], r["amount"])),
                    money(r["left"]),
                    ("估算" if r["estimated"] else "已登记"),
                    (r["state"], RED if r["state"] == "已逾期" else TEAL),
                )
                for r in rows
            ]
            sub = table(
                ["账单日期", "到期还款日", "本期应还", "已还", "剩余应还", "来源", "状态"],
                vals,
                lambda i: self.credit_bill(a, rows[i]),
                height=95,
            )
            sub.setObjectName("creditBills")
            if rows:
                sub.setFixedHeight(min(4, len(rows)) * 42 + 43)
                sub.selectRow(0)
            else:
                sub.hide()
                put(v, hint("还没有账单。设置每月账单日和还款日可按余额估算，或直接登记银行给出的账单金额。"))
            put(v, sub)

            def current():
                return rows[max(0, sub.currentRow())]

            actions = row(btn("登记账单", lambda: self.credit_bill(a), "primary"))
            if rows:
                put(
                    actions,
                    btn("核对金额", lambda: self.credit_bill(a, current())),
                    btn("删除", lambda: self.credit_delete(a, "bills", current()), "danger"),
                )
            put(actions, None, btn("未来支出  ›", lambda: self.fixed_tab(3), "flat"))
            put(
                v,
                actions,
                hint(
                    "仅最新一期计入待还。出账次日起识别还款，已出账金额包含当月分期。估算可能受未入账消费影响，请以银行账单为准。"
                ),
            )
        elif mode == 1:
            plans = cfg.get("plans", [])

            def plan_line(p):
                i = p["paid"]
                base, fee = cc.installment(p, i) if i < p["count"] else (0, 0)
                return (
                    p["name"],
                    money(p["amount"]),
                    str(p["count"] - i) + " / " + str(p["count"]),
                    money(base),
                    money(fee),
                    money(base + fee),
                    cc.day(month(p["start"], i), p["day"]) if i < p["count"] else "已结清",
                )

            sub = table(
                ["项目", "总本金", "剩余 / 总期", "下期本金", "手续费", "下期合计", "下期日期"],
                [plan_line(p) for p in plans],
                lambda i: self.credit_plan(a, plans[i]),
                height=96,
            )
            sub.setObjectName("creditPlans")
            if plans:
                sub.setFixedHeight(min(4, len(plans)) * 42 + 43)
                sub.selectRow(0)
            else:
                sub.hide()
                put(v, hint("暂无分期。新增后可按月查看本金、手续费和还款日。"))
            put(v, sub)
            actions = row(btn("新增分期", lambda: self.credit_plan(a), "primary"))
            if plans:

                def current():
                    return plans[max(0, sub.currentRow())]

                put(
                    actions,
                    btn("还款表", lambda: self.credit_schedule(a, current())),
                    btn("编辑进度", lambda: self.credit_plan(a, current())),
                    btn("删除", lambda: self.credit_delete(a, "plans", current()), "danger"),
                )
            put(actions, None, btn("未来支出  ›", lambda: self.fixed_tab(3), "flat"))
            put(
                v,
                actions,
                hint(
                    "已还期数手动更新。分期仅安排还款，原消费本金应已记在该账户。账单与分期同月到期时只计账单。"
                ),
            )
        else:
            ts = sorted(
                [t for t in self.d["tx"] if a["id"] in (t["src"], t["dst"])],
                key=lambda t: (t["date"], t.get("clock", "")),
                reverse=True,
            )
            sub = table(
                ["交易日", "类型", "分类", "金额 / 元", "备注"],
                [
                    (
                        t["date"],
                        "还款" if cc.incoming(t, a["id"]) else t["kind"],
                        t["cat"],
                        money(t["value"]),
                        t["note"],
                    )
                    for t in ts
                ],
                lambda i: self.transaction(ts[i]),
                height=112,
            )
            sub.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
            put(v, sub, hint("双击编辑。已由银行或支付账单导入的还款，无需再次记录。"))

    def credit_edit(self, old=None):
        a = old or {}
        cfg = a.get("credit", {})
        options = ["单列还款", "已含在其他计划中"]
        fields = [("name", "账户名称", "text", a.get("name"))]
        if not old:
            fields.append(("debt", "当前欠款（元）", "money", 0))
        fields.extend(
            [
                ("limit", "总额度（元）", "money", cfg.get("limit")),
                ("cut", "账单日（每月）", (0, 31), cfg.get("cut", 0)),
                ("due", "还款日（每月）", (0, 31), cfg.get("due", 0)),
                ("forecast", "现金流预测", options, options[int(cfg.get("included", False))]),
            ]
        )

        def validate(r):
            require(
                not any(b is not old and b["name"] == r["name"] for b in self.d["accounts"]),
                "已有同名账户，请选择原账户设置。",
            )

        r = ask(
            self,
            "设置卡片" if old else "添加信用卡",
            fields,
            "额度、日期填 0 表示未设置。短月按月末处理。已导入的卡请直接选中设置，新增时可按“工行信用卡 · 1234”格式命名。共享额度请勿重复填写，可用额度仅按已填额度的账户估算。",
            validate,
        )
        if r:
            obj = dict(old or dict(id=uid(), kind="信用卡", opening=-r.get("debt", 0)))
            obj.update(
                name=r["name"],
                credit=dict(
                    cfg, limit=r["limit"], cut=r["cut"], due=r["due"], included=r["forecast"] == options[1]
                ),
            )
            cc.validate(dict(self.d, accounts=[obj]))
            self.current_credit = obj["id"]
            self.credit_tab = 0
            self.edit("accounts", old, obj)

    def credit_store(self, a, key, old, new):
        cfg = copy.deepcopy(a.get("credit", {}))
        rows = cfg.setdefault(key, [])
        if old and not old.get("estimated"):
            rows[:] = [x for x in rows if x["id"] != old["id"]]
        if new:
            rows.append(dict(new, id=old["id"] if old and old.get("id") else uid()))
        new_account = dict(a, credit=cfg)
        cc.validate(dict(self.d, accounts=[new_account]))
        self.edit("accounts", a, new_account)

    def credit_delete(self, a, key, r):
        if r.get("estimated"):
            return message(self, "估算由日期和余额生成。在设置卡片中将账单日改为 0 可关闭估算。")
        if confirm(self, "移除此计划记录？账户和已录流水会保留，估算与预测会重新计算。"):
            self.credit_store(a, key, r, None)

    def credit_bill(self, a, old=None):
        item = old or {}
        cut, due = cc.cycle(a) or (TODAY(), month(None, 1) + "-01")

        def valid(r):
            require(r["cut"] <= TODAY() and r["due"] > r["cut"], "账单日期不能晚于今天，还款日需晚于账单日。")
            require(r["offset"] <= r["amount"], "补录已还金额不能大于本期应还。")
            require(
                not any(
                    x.get("id") != item.get("id")
                    and (x["cut"][:7] == r["cut"][:7] or x["due"][:7] == r["due"][:7])
                    for x in a.get("credit", {}).get("bills", [])
                ),
                "该账期已有记录，请双击原账单修改。",
            )

        r = ask(
            self,
            "核对账单" if old else "登记账单",
            [
                ("cut", "账单日期", "date", item.get("cut", cut)),
                ("due", "到期还款日", "date", item.get("due", due)),
                ("amount", "本期应还（元）", "money", item.get("amount")),
                ("offset", "补录已还（元）", "money", item.get("offset")),
            ],
            "填银行账单全额（含分期与上期结转）。出账次日起已记的还款会自动抵扣，只补录未体现在流水中的已还部分。此处不更改余额。",
            valid,
        )
        if r:
            self.credit_store(a, "bills", old, r)

    def credit_plan(self, a, old=None):
        p = old or {}

        def valid(r):
            require(r["paid"] <= r["count"] <= r["amount"], "请检查已还期数和总期数，每期本金至少一分。")

        r = ask(
            self,
            "分期计划",
            [
                ("name", "项目名称", "text", p.get("name")),
                ("amount", "分期总本金（元）", "positive", p.get("amount")),
                ("count", "总期数", (1, 600), p.get("count", 12)),
                ("paid", "已还期数", (0, 600), p.get("paid", 0)),
                ("fee", "每期手续费（元）", "money", p.get("fee")),
                ("start", "首期还款月份", "month", p.get("start", month(None, 1))),
                ("day", "每月还款日", (1, 31), p.get("day", a.get("credit", {}).get("due") or 1)),
            ],
            "按月均分本金，分币余数从首期开始分配。已还期数需要手动维护，计划不会生成消费流水。",
            valid,
        )
        if r:
            self.credit_store(a, "plans", old, r)

    def credit_schedule(self, a, p):
        w, v = modal(self, p["name"] + "  ·  分期还款表")
        w.resize(760, 520)
        rows = []
        for n in range(p["count"]):
            base, fee = cc.installment(p, n)
            rows.append(
                (
                    n + 1,
                    cc.day(month(p["start"], n), p["day"]),
                    money(base),
                    money(fee),
                    money(base + fee),
                    "已还" if n < p["paid"] else "待还",
                )
            )
        put(
            v,
            hint("本金合计 " + fmt(p["amount"]) + "    手续费合计 " + fmt(p["fee"] * p["count"])),
            table(["期数", "到期日", "本金", "手续费", "合计", "进度"], rows, height=220),
            row(None, btn("关闭", w.accept)),
        )
        w.exec()

    def credit_pay(self, a):
        sources = {x["name"]: x["id"] for x in self.d["accounts"] if x["kind"] in TYPES[:3]}
        if not sources:
            return message(self, "请先添加用于还款的银行卡、现金或钱包账户。")
        bills = cc.bills(self.d, a)
        amount = bills[-1]["left"] if bills else max(0, -balance(self.d)[a["id"]])
        r = ask(
            self,
            "记录还款  ·  " + a["name"],
            [
                ("src", "付款账户", list(sources), None),
                ("amount", "还款金额（元）", "positive", amount),
                ("dt", "实际还款日", "date", TODAY()),
                ("note", "备注", "note", "信用卡还款"),
            ],
            "仅在账本中记录本人转账，不会向银行发起扣款。已导入的还款请勿重复填写。",
            lambda r: require(r["dt"] <= TODAY(), "实际还款日不能晚于今天。"),
        )
        if r:
            if any(
                t["date"] == r["dt"] and t["value"] == r["amount"] for t in cc.repayments(self.d, a)
            ) and not confirm(self, "当天已有同额还款，仍要记录第二笔吗？"):
                return
            self.edit("tx", None, cc.payment(self.d, a, sources[r["src"]], r["amount"], r["dt"], r["note"]))

    def accounts(self):
        a, l, q = assets(self.d)
        b = balance(self.d)
        self.v.addLayout(
            metrics(
                ("总资产", fmt(a), "全部正余额", TEAL),
                ("总负债", fmt(l), "负余额及独立贷款", RED),
                ("净资产", fmt(a - l), "按当前余额", INK),
                ("可用现金   ›", fmt(q), "查看账户分布", BLUE, lambda: self.locations(True)),
            )
        )
        items = self.d["accounts"]
        self.listing(
            "accounts",
            "账户与资产",
            ["名称", "类别", "期初余额", "累计变动", "当前余额"],
            [
                (
                    x["name"],
                    fa.kind(x) or x["kind"],
                    money(x["opening"]),
                    money(b[x["id"]] - x["opening"]),
                    money(b[x["id"]]),
                )
                for x in items
            ],
            items,
            self.account,
            "微信含零钱和零钱通，支付宝含余额和余额宝。负债以负数填写，已在贷款规划登记的本金请勿重复录入。",
            extras=[("修改当前余额", self.adjust_balance)],
            add="添加账户",
        )
        self.v.addLayout(
            row(
                hint("贷款余额  " + fmt(sum(x["amount"] for x in self.d["loans"]))),
                None,
                btn("投资持仓  ›", lambda: self.go(13), "flat"),
                btn("固定资产  ›", lambda: self.go(16), "flat"),
                btn("查看贷款  ›", lambda: self.go(4), "flat"),
            )
        )

    def account(self, x=None):
        if x and x.get("credit") and x["kind"] == "信用卡":
            return self.credit_edit(x)
        if x and x.get("asset"):
            return self.property_edit(x)
        a = x or {}

        def validate(r):
            if r["kind"] == "支付钱包" and wallet_group(r["name"]):
                r["name"] = wallet_title([z for z in self.d["accounts"] if z != x], r["name"])
            require(not any(z != x and z["name"] == r["name"] for z in self.d["accounts"]), "账户名已存在。")
            require(r["kind"] not in TYPES[-2:] or r["opening"] <= 0, "欠款请使用负数。")
            require(
                r["kind"] not in ("房产", "车辆") or r["opening"] >= 0,
                "房产或车辆的估值不能为负数。贷款请单独登记。",
            )

        r = ask(
            self,
            "账户资料",
            [
                ("name", "名称", "text", a.get("name")),
                ("kind", "类别", TYPES, a.get("kind")),
                ("opening", "期初余额（元）", "signed", a.get("opening")),
            ],
            "当前余额 = 期初余额 + 后续流水净额。微信含零钱和零钱通，支付宝含余额和余额宝，请填合计期初。",
            validate,
        )
        if r:
            self.edit("accounts", x, r)

    def budget(self):
        self.v.setSpacing(10)
        summary = bb.month_view(self.d, self.m)
        rows = summary["rows"]
        items = summary["items"]
        total, out, pending = summary["total"], summary["actual"], summary["pending"]
        free = total - out - pending if total else None

        def roll():
            defined = {r["cat"] for r in rows if r["entry"]}
            last = [
                dict(b, id=uid(), month=self.m)
                for b in self.d["budgets"]
                if b["month"] == month(self.m, -1) and b["cat"] not in defined
            ]
            if not last:
                return message(self, "上月没有可以复制的新预算。")
            self.commit(lambda: self.d["budgets"].extend(last), True)

        put(
            self.v,
            metrics(
                ("当月总预算", fmt(total) if total else "未设置", "分类限额不叠加到总额", INK),
                ("已支出", fmt(out), "按本月实际收支计算", TEAL),
                ("固定待付", fmt(pending), "本月计划 " + fmt(summary["plan"]), GOLD),
                (
                    "可安排金额",
                    fmt(free) if total else "—",
                    "总预算减已支出及待付",
                    RED if total and free < 0 else BLUE,
                ),
            ),
        )
        c, v = box(6, 12)
        put(
            v,
            row(
                lab("预算执行", 16, INK, True),
                None,
                btn("复制上月预算", roll),
                btn("＋  设置预算", self.setbudget, "primary"),
            ),
        )
        if rows:

            def edit(i):
                r = rows[i]
                self.setbudget(r["entry"], r["cat"])

            grid = table(
                ["分类", "预算上限", "固定计划", "已支出", "固定待付", "可安排", "占用率", "状态"],
                [
                    (
                        r["cat"],
                        money(r["limit"]) if r["limit"] else "—",
                        money(r["plan"]) if r["plan"] else "—",
                        money(r["actual"]),
                        (money(r["pending"]), GOLD) if r["pending"] else "—",
                        money(r["available"]) if r["limit"] else "—",
                        f"{r['ratio']:.1%}" if r["limit"] else "—",
                        (
                            r["status"],
                            MUTED
                            if not r["limit"]
                            else RED
                            if r["ratio"] >= 1
                            else GOLD
                            if r["status"] != "正常"
                            else TEAL,
                        ),
                    )
                    for r in rows
                ],
                edit,
                height=112,
            )
            grid.setObjectName("budgetGrid")
            grid.verticalHeader().setDefaultSectionSize(35)
            grid.setFixedHeight(42 + min(4, len(rows)) * 35)
            grid.selectRow(0)

            def remove():
                entry = rows[max(0, grid.currentRow())]["entry"]
                if entry:
                    self.remove("budgets", entry)

            delete = btn("删除限额", remove, "danger")

            def mark(i, *args):
                entry = rows[max(i, 0)]["entry"]
                delete.setEnabled(bool(entry))
                notice.setText(
                    f"提醒线 {entry['warn']}% · 占用率含未付预留"
                    if entry
                    else "自动列示固定计划，双击可设置预算上限。"
                )

            notice = lab("", 13, MUTED)
            mark(0)
            grid.currentCellChanged.connect(mark)
            put(v, grid, row(notice, None, btn("编辑限额", lambda: edit(max(0, grid.currentRow()))), delete))
        else:
            put(v, hint("设置总预算或分类限额，也可以添加固定支出。到期的项目会按月自动列在这里。"))
        self.v.addWidget(c)
        panel, layout = box(6, 12)
        put(
            layout,
            row(
                lab("固定支出与月供", 16, INK, True),
                None,
                btn("管理固定支出  ›", lambda: self.fixed_tab(0), "flat"),
            ),
        )
        if items:

            def line(x):
                rule = x["rule"]
                tx = x["tx"]
                link = bb.owner(rule).get("paid", {}).get(x["period"], {})
                return (
                    x["display_date"],
                    rule["name"],
                    bb.category(rule) or bb.OFF,
                    money(x["amount"]),
                    money(x["actual"]) if tx else "—",
                    (
                        "待付 " + money(x["left"])
                        if tx and x["left"]
                        else "自动关联"
                        if link.get("auto")
                        else f"关联 {len(x['payments'])} 笔"
                        if len(x["payments"]) > 1
                        else "手动关联"
                        if tx
                        else x["status"],
                        TEAL if tx else GOLD,
                    ),
                )

            bills = table(
                ["到期日", "项目", "预算分类", "计划金额", "实际付款", "关联状态"],
                [line(x) for x in items],
                lambda i: self.fixed_pay(items[i]),
                height=134,
            )
            bills.setObjectName("budgetBills")
            bills.verticalHeader().setDefaultSectionSize(35)
            bills.setMinimumHeight(min(len(items), 4) * 35 + 42)
            bills.setSelectionMode(QAbstractItemView.SingleSelection)
            bills.selectRow(0)

            def choice():
                return items[max(0, bills.currentRow())]

            put(
                layout,
                bills,
                row(
                    lab("部分付款保留差额，结清后释放预留。", 13, MUTED),
                    None,
                    btn("关联设置", lambda: self.rule_links(choice()["rule"])),
                    btn("核对付款", lambda: self.fixed_pay(choice()), "primary"),
                ),
            )
        else:
            put(layout, hint("本月没有到期的固定支出或贷款月供。"))
        self.v.addWidget(panel, 1)

    def rule_links(self, rule):
        cfg = bb.owner(rule)
        categories = list(
            dict.fromkeys(
                [bb.FOLLOW, bb.OFF]
                + [b["cat"] for b in self.d["budgets"] if b["cat"] != bb.TOTAL]
                + [r["cat"] for r in rec.all_rules(self.d)]
                + self.cats()
                + [cfg.get("budget_cat", bb.FOLLOW)]
            )
        )

        def valid(x):
            word = bb.norm(x["match_word"])
            require(not x["match_word"] or len(word) >= 2, "请填写至少两个有效字符，或留空。")

        result = ask(
            self,
            "关联设置  ·  " + rule["name"],
            [
                ("budget_cat", "月度预算", categories, cfg.get("budget_cat", bb.FOLLOW)),
                ("match_mode", "关联方式", [bb.AUTO, bb.MANUAL], cfg.get("match_mode", bb.AUTO)),
                ("match_word", "对方或备注关键词", "note", cfg.get("match_word", "")),
            ],
            f"本项分类为「{rule['cat']}」。设置适用于各期，不改变原流水。自动关联要求同月同额、双向唯一。项目名或指定关键词匹配允许前后 7 天，按分类匹配允许前后 3 天。填写关键词后只按关键词匹配。",
            valid,
        )
        if result:
            self.commit(lambda: cfg.update(result))

    def setbudget(self, x=None, category=None):
        a = x or {}

        def test(r):
            require(
                not any(b != x and b["month"] == self.m and b["cat"] == r["cat"] for b in self.d["budgets"]),
                "当月该预算已存在，请选中后编辑。",
            )

        r = ask(
            self,
            "设置预算  ·  " + self.m,
            [
                (
                    "cat",
                    "分类",
                    list(
                        dict.fromkeys(
                            [bb.TOTAL]
                            + [bb.category(r) for r in rec.all_rules(self.d) if bb.category(r)]
                            + self.cats()
                        )
                    ),
                    a.get("cat", category),
                ),
                ("limit", "每月限额（元）", "positive", a.get("limit")),
                ("warn", "提醒比例（%）", (1, 100), a.get("warn", 80)),
            ],
            test=test,
        )
        if r:
            self.edit("budgets", x, dict(r, month=self.m), True)

    def loans(self):
        items = self.d["loans"]
        s = [sheet(l) for l in items]
        self.v.addLayout(
            metrics(
                ("剩余本金", fmt(sum(l["amount"] for l in items)), "计入当前负债", INK),
                ("首期合计", fmt(sum(z[0][0] for z in s)), "各笔贷款首期金额", TEAL),
                ("未来利息合计", fmt(sum(t[2] for z in s for t in z)), "按固定利率估算", GOLD),
            )
        )
        self.listing(
            "loans",
            "贷款清单",
            ["贷款名称", "剩余本金", "年利率", "期数", "还款方式", "首期还款", "下次到期"],
            [
                (
                    l["name"],
                    money(l["amount"]),
                    str(l["rate"]) + "%",
                    l["months"],
                    l["way"],
                    money(z[0][0]),
                    rec.display_date(r := rec.loan_rule(l), rec.next_due(r)),
                )
                for l, z in zip(items, s)
            ],
            items,
            self.setloan,
            "双击贷款设置首期月份和每月还款日。月供自动列入固定支出，核对付款不会自动更新本金。重新填写剩余本金及期数时，请同步调整首期月份。",
            [("设置还款日", self.setloan), ("还款表 / 提前还款", self.schedule)],
            add="添加贷款",
        )

    def setloan(self, x=None):
        a = x or {}
        r = ask(
            self,
            "贷款规划",
            [
                ("name", "贷款名称", "text", a.get("name")),
                ("amount", "剩余本金（元）", "positive", a.get("amount")),
                ("rate", "年利率（%）", (0, 100, 4), a.get("rate", 3.1)),
                ("months", "剩余月数", (1, 600), a.get("months", 120)),
                ("way", "还款方式", ["等额本息", "等额本金"], a.get("way")),
                ("first_month", "首期还款月份", "month", rec.loan_start(a)),
                (
                    "due_day",
                    "每月还款日",
                    ["待设置"] + [f"{i} 日" for i in range(1, 32)],
                    f"{a['due_day']} 日" if a.get("due_day") else "待设置",
                ),
            ],
            "首期指当前剩余本金对应的第一期。每月自动列入固定支出，遇到短月按月末还款。日期待设置时只列月份。",
            lambda x: require(len(month(x["first_month"], x["months"] - 1)) == 7, "末期超出可用年份。"),
        )
        if r:
            r["due_day"] = 0 if r["due_day"] == "待设置" else int(r["due_day"].split()[0])
            if (
                x
                and x.get("paid")
                and (
                    r["first_month"] != rec.loan_start(x)
                    or any(x[k] != r[k] for k in ("amount", "rate", "months", "way"))
                )
            ):
                if not confirm(self, "已核对月份仍保留原金额及付款关联。新还款计划从所选首期开始，确认继续？"):
                    return
            if self.i == 12 and getattr(self, "fixed_mode", 0) != 2 and rec.loan_start(a) != r["first_month"]:
                self.m = r["first_month"]
            self.edit("loans", x, r)

    def schedule(self, x):
        w, v = modal(self, x["name"] + "  ·  还款明细")
        w.resize(850, 620)
        amount = QLineEdit()
        amount.setPlaceholderText("提前归还本金（元）")
        v.addLayout(row(amount, btn("模拟提前还款", lambda: refresh(), "primary")))
        v.addWidget(hint("假设现在还款，期限不变、重新计算月供。未计违约金或手续费。模拟不会修改账本。"))
        holder = QVBoxLayout()
        v.addLayout(holder, 1)

        def refresh():
            extra = fen(amount.text() or 0)
            if not 0 <= extra <= x["amount"]:
                return message(w, "提前还款金额需在零与剩余本金之间。")
            rule = rec.loan_rule(x)
            s = sheet(x, extra)
            old = sheet(x)
            while holder.count():
                holder.takeAt(0).widget().deleteLater()
            put(
                holder,
                lab(
                    "下期还款   "
                    + fmt(s[0][0] if s else 0)
                    + "       节省利息   "
                    + fmt(sum(t[2] for t in old) - sum(t[2] for t in s)),
                    16,
                    TEAL,
                    True,
                ),
                table(
                    ["还款日期", "还款额", "本金", "利息", "期末本金"],
                    [
                        (rec.display_date(rule, rec.due(rule, month(rec.loan_start(x), i))), *map(money, t))
                        for i, t in enumerate(s)
                    ],
                ),
            )

        refresh()
        w.exec()

    def planner(self, g=None):
        planner = SavingsDialog(self, g)
        planner.exec()
        planner.deleteLater()

    def goals(self):
        items = self.d["goals"]
        put(
            self.v,
            row(
                lab("智能储蓄计划", 18, INK, True),
                lab("逐年拆分  ·  每月对比  ·  差额追踪", 13, MUTED),
                None,
                btn("＋ 智能新计划", self.planner, "primary"),
            ),
        )
        total = sum(g["target"] for g in items)
        saved = sum(g["saved"] for g in items)
        self.v.addLayout(
            metrics(
                ("目标总额", fmt(total), f"共 {len(items)} 项", INK),
                ("累计已存", fmt(saved), "单独跟踪，不增加资产", TEAL),
                ("每月需存", fmt(sum(goal(g)[2] for g in items if goal(g)[1])), "仅计算未逾期目标", BLUE),
            )
        )
        rows = []
        for g in items:
            left, n, val = goal(g)
            rows.append(
                (
                    g["name"],
                    g["end"],
                    money(g["target"]),
                    money(g["saved"]),
                    f"{g['saved'] / g['target']:.1%}",
                    money(left),
                    (money(val) if n else "已到期", TEAL if n else RED) if left else ("已达成", TEAL),
                )
            )
        self.listing(
            "goals",
            "我的目标",
            ["名称", "目标日期", "目标金额", "已存", "进度", "缺口", "月需存"],
            rows,
            items,
            self.setgoal,
            "选中目标后点「计划与曲线」试算或查看进度。月需存按剩余期数计算，已登记本月则从下月起算。只跟踪进度，不扣款。",
            [("计划与曲线", self.planner), ("存入进度", self.deposit)],
            add="新建目标",
        )

    def setgoal(self, x=None):
        if x and "savings_plan" in x:
            return self.planner(x)
        a = x or {}
        r = ask(
            self,
            "储蓄目标",
            [
                ("name", "目标名称", "text", a.get("name")),
                ("target", "目标金额（元）", "positive", a.get("target")),
                ("saved", "已存（元）", "money", a.get("saved")),
                ("end", "截止日期", "date", a.get("end", month(None, 12) + "-28")),
            ],
        )
        if r:
            self.edit("goals", x, r)

    def deposit(self, x):
        if "savings_plan" in x:
            dialog = SavingsDialog(self, x)
            if dialog.rows[dialog.focus]["m"] <= month():
                QTimer.singleShot(0, dialog.record)
            dialog.exec()
            dialog.deleteLater()
            return
        r = ask(self, "更新进度", [("value", "本次存入（元）", "positive", 0)], "只更新目标进度，不会生成流水。")
        if r:
            self.edit("goals", x, dict(saved=x["saved"] + r["value"]))

    def fixed_tab(self, n):
        self.fixed_mode = n
        self.go(12)

    def future_expenses(self):
        count = getattr(self, "future_count", 12)
        rows = rec.outlook(self.d, count)
        high = max(rows, key=lambda x: x["total"])
        total = sum(r["total"] for r in rows)
        span = QComboBox()
        span.addItems([f"未来 {n} 个月" for n in (6, 12, 24, 36, 60, 120)])
        span.setCurrentIndex((6, 12, 24, 36, 60, 120).index(count))

        def switch(i):
            self.future_count = (6, 12, 24, 36, 60, 120)[i]
            self.go(12)

        span.currentIndexChanged.connect(switch)
        put(
            self.v,
            metrics(
                ("下月预计支出", fmt(rows[0]["total"]), rows[0]["period"], TEAL),
                ("预计支出合计", fmt(total), f"未来 {count} 个月", INK),
                ("月均支出", fmt(round(total / count)), "不含计划投资", BLUE),
                ("支出最高月", fmt(high["total"]), high["period"] if high["total"] else "暂无支出", GOLD),
            ),
        )
        self.bill_tabs()
        c, v = box(10, 15)
        heads = ["月份", "日常预估", "固定支出", "贷款月供", "信用卡还款", "单次支出", "预计总支出", "计划投资"]
        values = [
            (r["period"], *[money(x) for x in r["parts"]], money(r["total"]), money(r["investment"]))
            for r in rows
        ]

        def detail(i):
            r = rows[i]
            w, d = modal(self, r["period"] + "  ·  支出明细")
            w.resize(820, 514)
            items = [(k, name, money(x), info) for k, name, x, info in r["detail"]]
            put(
                d,
                row(
                    lab("预计支出 " + fmt(r["total"]), 17, TEAL, True),
                    None,
                    lab("含计划投资需准备 " + fmt(r["total"] + r["investment"]), 14, BLUE),
                ),
                table(["类别", "项目", "金额 / 元", "到期日或来源"], items, height=205),
                hint("已含提醒仅展示金额，未重复加入合计。计划投资按投资计划中的目标列示。"),
                row(None, btn("关闭", w.reject)),
            )
            w.exec()
            w.deleteLater()

        grid = table(heads, [(m, *p[:5], (p[5], TEAL), p[6]) for m, *p in values], detail, height=185)
        grid.setObjectName("futureGrid")
        grid.selectRow(0)
        put(
            v,
            row(
                span,
                lab(rows[0]["period"] + "  至  " + rows[-1]["period"], 12, MUTED),
                None,
                btn("日常支出设置", self.plan),
                btn("导出 CSV", lambda: self.savecsv(heads, values, "未来支出")),
                btn("查看明细", lambda: detail(max(0, grid.currentRow())), "primary"),
            ),
            grid,
            hint(
                (
                    "日常支出目前为 0，可点上方日常支出设置补充。"
                    if not self.d["plan"]["cost"]
                    else "从下月开始，双击月份看明细。"
                )
                + "信用卡按到期月列示，已含在其他计划的卡片不另加。投资另列。"
            ),
        )
        self.v.addWidget(c, 1)

    def receipts_tab(self, j):
        self.receipt_mode = j
        self.go(15)

    def bill_tabs(self):
        tabs = row()
        if self.i == 15:
            for j, title in enumerate(("当月清单", "全年清单", "管理计划")):
                put(
                    tabs,
                    btn(title, lambda j=j: self.receipts_tab(j), "primary" if self.receipt_mode == j else ""),
                )
            put(
                tabs,
                None,
                btn("收入分析", lambda: self.go(14), "flat"),
                btn("＋ 新增固定收入", self.fixed_edit, "primary"),
            )
            put(self.v, tabs)
            return
        for j, text in enumerate(("当月清单", "全年清单", "管理计划", "未来支出")):
            put(
                tabs,
                btn(
                    text,
                    lambda j=j: self.fixed_tab(j),
                    "primary" if j == getattr(self, "fixed_mode", 0) else "",
                ),
            )
        put(tabs, None, btn("＋ 新增固定支出", self.fixed_edit, "primary"))
        put(self.v, tabs)

    def fixed_page(self):
        income = self.i == 15
        mode = self.receipt_mode if income else self.fixed_mode
        if mode == 3:
            return self.future_expenses()
        year = self.m[:4]
        annual = rec.rows_for(self.d, year, income)
        monthly = [x for x in annual if x["period"] == self.m]
        pending = [x for x in monthly if x["left"]]
        rules = self.d.get("fixed_income", []) if income else rec.all_rules(self.d)
        next_items = sorted(((dt, r) for r in rules if (dt := rec.next_due(r))), key=lambda it: it[0])
        nearest = next((dt for dt, r in next_items if "loan" not in r or r["loan"].get("due_day")), "—")
        month_loan = sum(x["amount"] for x in monthly if "loan" in x["rule"])
        year_loan = sum(x["amount"] for x in annual if "loan" in x["rule"])
        put(
            self.v,
            metrics(
                (
                    "当月应收" if income else "当月应付",
                    fmt(sum(x["amount"] for x in monthly)),
                    ("含月供 " + fmt(month_loan) if month_loan else f"{len(monthly)} 项"),
                    INK,
                ),
                (
                    "当月待收" if income else "当月待付",
                    fmt(sum(x["left"] for x in pending)),
                    f"{len(pending)} 项未核对",
                    GOLD if pending else TEAL,
                ),
                (
                    "年度应收" if income else "年度应付",
                    fmt(sum(x["amount"] for x in annual)),
                    "含月供 " + fmt(year_loan) if year_loan else year + " 年计划合计",
                    INK,
                ),
                (
                    "下次收款" if income else "下次到期",
                    nearest,
                    "从今天起的未收项" if income else "从今天起的未付项",
                    TEAL,
                ),
            ),
        )
        self.bill_tabs()
        upcoming = next(((dt, r) for dt, r in next_items if "loan" in r), None)
        if upcoming and mode in (0, 1):
            dt, r = upcoming
            if not r["loan"].get("due_day") or (mode == 0 and not month_loan) or (mode == 1 and not year_loan):

                def visit():
                    self.m = dt[:7]
                    self.fixed_tab(0)

                put(
                    self.v,
                    row(
                        lab(
                            "下期月供  "
                            + r["name"][:12]
                            + "  ·  "
                            + rec.display_date(r, dt)
                            + "  ·  "
                            + fmt(rec.amount_for(r, dt[:7])),
                            14,
                            TEAL,
                            True,
                        ),
                        None,
                        btn("设置还款日", lambda loan=r["loan"]: self.setloan(loan), "flat"),
                        btn("查看该月", visit),
                    ),
                )
        if income and not rules:
            c, v = box(14, 22)
            put(
                v,
                lab("设置第一笔固定收入", 18, INK, True),
                hint("按预计到账日生成每期清单。到账后关联已有收入流水，或手动登记实际金额。"),
                row(
                    *[
                        btn(name, lambda name=name: self.fixed_edit(template=name))
                        for name in ("工资", "季度奖金", "租金")
                    ],
                    None,
                ),
                hint("如果现金流预测中的月收入已含这笔收入，选择「已含在月收入中」可避免重复计算。"),
                None,
            )
            self.v.addWidget(c, 1)
            return
        if not rules:
            c, v = box(14, 22)
            put(
                v,
                lab("设置第一笔固定支出", 18, INK, True),
                hint("填好金额、首次到期日和重复次数，就能提前看到每个月要准备多少钱。"),
                row(
                    btn("车贷", lambda: self.fixed_edit(template="车贷")),
                    btn("车位费", lambda: self.fixed_edit(template="车位费")),
                    btn("年度保险", lambda: self.fixed_edit(template="年度保险")),
                    None,
                ),
                hint(
                    "计划不会自动扣款或记账。已导入的银行支出可以直接关联。贷款规划中的月供会自动显示，无需重复添加。"
                ),
                None,
            )
            self.v.addWidget(c, 1)
            return
        if mode == 2:
            self.listing(
                "fixed_income" if income else "fixed",
                "全部计划",
                ["名称", "周期", "每期 / 元", "首次到期", "总期数", "下次到期", "预测"],
                [
                    (
                        r["name"],
                        "月供" if "loan" in r else r["cycle"],
                        ("首期 " if "loan" in r else "") + money(r["value"]),
                        rec.display_date(r, rec.due(r, r["first"][:7])),
                        r["count"] or "不限",
                        rec.display_date(r, rec.next_due(r)),
                        "贷款规划"
                        if "loan" in r
                        else "另计"
                        if r["forecast"] in (rec.INCLUDE, rec.ADD_INCOME)
                        else "已含",
                    )
                    for r in rules
                ],
                rules,
                self.fixed_edit,
                "双击可编辑计划。删除计划会保留已登记的收入流水。"
                if income
                else "月供随贷款规划更新，双击可修改还款日及贷款参数。要移除月供，请在贷款规划中操作。",
                extras=None if income else [("关联设置", self.rule_links)],
                height=220,
                add=None,
            )
            return
        rows = annual if mode == 1 else monthly
        c, v = box(11, 16)
        paid = sum(x["actual"] for x in rows)
        done = sum(not x["left"] for x in rows)
        overdue = sum(x["status"] == "逾期未核对" for x in rows)
        put(
            v,
            row(
                lab(("已收" if income else "已付") + f" {done} / {len(rows)} 项", 16, INK, True),
                lab(("实收 " if income else "实付 ") + fmt(paid), 14, TEAL),
                None,
                lab(
                    f"{overdue} 项已过期，待核对" if overdue else "按到期日期排列",
                    13,
                    GOLD if overdue else MUTED,
                ),
            ),
            bar(done / max(1, len(rows))),
        )
        if not rows:
            put(
                v,
                lab("所选期间暂无应收项目" if income else "所选期间暂无应付项目", 16, MUTED),
                hint("切换月份或打开管理计划查看其他期次。"),
                None,
            )
        else:
            data = []
            names = self.names()
            for x in rows:
                r = x["rule"]
                tx = x["tx"]
                data.append(
                    (
                        x["display_date"],
                        r["name"],
                        "贷款月供" if "loan" in r else r["cycle"],
                        money(x["amount"]),
                        (
                            "自动关联"
                            if not income and tx and bb.owner(r).get("paid", {}).get(x["period"], {}).get("auto")
                            else ("待收 " if income else "待付 ") + money(x["left"])
                            if tx and x["left"]
                            else x["status"] + (f" · {len(x['payments'])} 笔" if len(x["payments"]) > 1 else ""),
                            TEAL
                            if tx
                            else RED
                            if x["date"] < TODAY()
                            else GOLD
                            if x["date"] == TODAY()
                            else MUTED,
                        ),
                        money(x["actual"]) if tx else "—",
                        "、".join(dict.fromkeys(names[t["src"]] for t in x["payments"])) if tx else "—",
                    )
                )
            grid = table(
                ["预计到账", "项目", "周期", "应收 / 元", "状态", "实收 / 元", "入账账户"]
                if income
                else ["到期日", "项目", "周期", "应付 / 元", "状态", "实付 / 元", "付款账户"],
                data,
                lambda i: self.fixed_pay(rows[i]),
                height=186,
            )
            grid.setObjectName("receiptGrid" if income else "fixedGrid")
            grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
            grid.setColumnWidth(0, 135)
            grid.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
            grid.setColumnWidth(2, 90)
            grid.selectRow(next((i for i, x in enumerate(rows) if x["left"] and x["period"] >= self.m), 0))

            def selected():
                return rows[max(0, grid.currentRow())]

            put(
                v,
                grid,
                row(
                    btn("修改计划", lambda: self.fixed_edit(selected()["rule"])),
                    *(
                        []
                        if income
                        else [
                            btn("关联设置", lambda: self.rule_links(selected()["rule"])),
                            btn("月度预算", lambda: self.go(3), "flat"),
                        ]
                    ),
                    None,
                    btn(
                        "核对到账  ›" if income else "核对付款  ›",
                        lambda: self.fixed_pay(selected()),
                        "primary",
                    ),
                ),
            )
        put(
            v,
            hint(
                "双击核对到账。计划不自动记账，已导入的收入请直接关联。实收按到账金额统计。"
                if income
                else "固定支出自动计入月度预算。双击可核对或解除关联，点击「关联设置」可修改预算分类和匹配关键词。"
            ),
        )
        self.v.addWidget(c, 1)

    def fixed_edit(self, old=None, template=""):
        if old and "loan" in old:
            return self.setloan(old["loan"])
        a = old or {}
        income = self.i == 15
        key = "fixed_income" if income else "fixed"
        title = template or a.get("name", "")

        def valid(r):
            require(r["cat"] != "全部支出", "请填写具体分类。")
            require(
                not any(
                    x is not old and x["name"] == r["name"] and x["first"] == r["first"]
                    for x in self.d.get(key, [])
                ),
                "同名同日的计划已存在，请检查是否重复。",
            )

        r = ask(
            self,
            ("修改" if old else "新增") + ("固定收入" if income else "固定支出"),
            [
                ("name", "项目名称", "text", title),
                ("value", "每期金额（元）", "positive", a.get("value")),
                (
                    "cycle",
                    "重复周期",
                    list(rec.CYCLES),
                    a.get(
                        "cycle",
                        "每季度" if template == "季度奖金" else "每年" if template == "年度保险" else "每月",
                    ),
                ),
                (
                    "first",
                    "首次到账日" if income else "首次到期日",
                    "date",
                    a.get("first", TODAY() if self.m == month() else self.m + "-01"),
                ),
                ("count", "总期数（0 为不限）", (0, 1200), a.get("count", 0)),
                (
                    "cat",
                    "收入分类" if income else "支出分类",
                    list(
                        dict.fromkeys(
                            incomes.CATEGORIES
                            + [t["cat"] for t in self.d["tx"] if earned(self.d, t)]
                            + [r["cat"] for r in self.d.get("fixed_income", [])]
                        )
                    )
                    if income
                    else self.cats(),
                    a.get(
                        "cat",
                        ("奖金" if template == "季度奖金" else template or "工资")
                        if income
                        else {"车贷": "还贷", "车位费": "交通", "年度保险": "保险"}.get(template, "其他"),
                    ),
                ),
                (
                    "forecast",
                    "现金流预测",
                    [rec.ADD_INCOME, rec.BASE_INCOME],
                    a.get("forecast", rec.BASE_INCOME if self.d["plan"]["income"] else rec.ADD_INCOME),
                )
                if income
                else ("forecast", "现金流预测", [rec.INCLUDE, rec.IN_BASE], a.get("forecast", rec.INCLUDE)),
            ],
            f"预测基础月收入 {fmt(self.d['plan']['income'])}。若已包含本项，选「已含在月收入中」。另计项目只增加未收期的预测，不会自动记账。"
            if income
            else "首期计入总期数。每月 31 日遇短月按月末处理。贷款规划里的月供已自动列出，无需重复添加。",
            valid,
        )
        if not r:
            return
        if (
            not income
            and any(l["name"].strip() == r["name"].strip() for l in self.d["loans"])
            and (not old or r["name"] != old["name"])
        ):
            if not confirm(self, "同名贷款已自动列入固定支出。再添加一笔会让应付合计增加。确认是另一笔支出吗？"):
                return
        if old and r["first"] != old["first"] and old.get("paid"):
            if not confirm(self, "已核对的月份保留原到期日，其他月份按新日期重新排列。继续？"):
                return
        first = r["first"][:7]
        if not old or old["first"] != r["first"]:
            self.m = first
            if income:
                self.receipt_mode = 0
            else:
                self.fixed_mode = 0

        def apply():
            if old:
                old.update(r)
            else:
                self.d.setdefault(key, []).append(dict(r, id=uid(), paid={}))

        self.commit(apply)

    def fixed_pay(self, item):
        income = item.get("income", False)
        rule = item["rule"]
        names = self.names()
        label = rule["name"] + "   ·   " + item["display_date"]
        existing = {t["id"]: t for t in item["payments"]}
        selected = existing.copy()
        used = rec.linked(self.d) - existing.keys()

        def distance(t):
            return abs((date.fromisoformat(t["date"]) - date.fromisoformat(item["date"])).days)

        candidates = [
            t
            for t in self.d["tx"]
            if (earned(self.d, t) if income else rec.eligible(t))
            and t["id"] not in used
            and t["date"] <= TODAY()
        ]
        w, v = modal(self, "核对到账" if income else "核对付款")
        w.resize(992, 640)
        put(v, lab(label + ("   ·   应收 " if income else "   ·   应付 ") + fmt(item["amount"]), 16, TEAL, True))
        search = QLineEdit()
        search.setObjectName("paymentSearch")
        search.setClearButtonEnabled(True)
        search.setPlaceholderText("搜索金额、账户、对方或备注")
        window = QComboBox()
        window.addItems(["前后 35 天", "本期整月", "前后 90 天", "全部日期"])
        equal = QCheckBox("仅同额")
        sort = PaymentSort(self.sort_state, income)
        reset = btn("同额优先", lambda: sort.choose("同额优先"), "flat")
        put(v, row(search, window, equal, sort, reset))
        if not income and not existing and item["period"] in bb.owner(rule).get("paused", []):
            put(
                v,
                row(
                    hint("本期自动关联已暂停，仍可手动选择。"),
                    None,
                    btn("恢复本期自动关联", lambda: w.done(3), "flat"),
                ),
            )
        grid = table(
            ["到账日" if income else "付款日", "金额 / 元", "账户", "分类", "对方 / 备注"],
            [],
            height=210,
            grid_type=BatchGrid,
        )
        grid.setObjectName("paymentPicker")
        grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        header = grid.horizontalHeader()
        header.setSectionsClickable(True)
        for j, width in enumerate((145, 122, 154, 110)):
            header.setSectionResizeMode(j, QHeaderView.Interactive)
            grid.setColumnWidth(j, width)
        count = lab("", 13, MUTED)
        totals = lab("", 15, TEAL, True)
        totals.setObjectName("paymentTotal")
        only = QCheckBox("只看已选")
        only.setObjectName("paymentOnly")
        only.setChecked(bool(existing))
        only.setToolTip("查看所有选中流水。取消勾选后可继续搜索、添加。")
        visible = []

        def memo(t):
            return " · ".join(
                dict.fromkeys(
                    s
                    for s in (
                        t.get("recipient") or t.get("recipient_source"),
                        t.get("analysis_tag"),
                        wallet_note(t),
                    )
                    if s
                )
            )

        def summary():
            total = sum(t["value"] for t in selected.values())
            diff = total - item["amount"]
            difference = "与计划相同" if not diff else ("超出 " if diff > 0 else "相差 ") + fmt(abs(diff))
            return f"已选 {len(selected)} 笔   ·   合计 {fmt(total)}   ·   {difference}"

        partial = bool(existing and item["left"])

        def changeable():
            return bool(selected) and (
                selected.keys() != existing.keys() or sum(t["value"] for t in selected.values()) < item["amount"]
            )

        def review():
            nonlocal partial
            if not changeable():
                return
            check, layout = modal(w, "确认到账关联" if income else "确认付款关联")
            check.setObjectName("paymentReview")
            check.resize(810, 490)
            put(
                layout,
                lab(label + "   ·   计划 " + fmt(item["amount"]), 15, INK, True),
                lab(summary(), 16, TEAL, True),
            )
            lines = [(t["date"], money(t["value"]), names[t["src"]], memo(t)) for t in selected.values()]
            preview = table(["日期", "金额 / 元", "账户", "对方 / 备注"], lines, height=130)
            for j, width in enumerate((120, 125, 162)):
                preview.horizontalHeader().setSectionResizeMode(j, QHeaderView.Fixed)
                preview.setColumnWidth(j, width)
            preview.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
            layout.addWidget(preview, 1)
            gap_amount = item["amount"] - sum(t["value"] for t in selected.values())
            policy = QComboBox()
            if gap_amount > 0:
                policy.addItems(
                    [
                        ("继续待收" if income else "继续待付") + "  " + fmt(gap_amount),
                        "本期结清，释放剩余计划金额",
                    ]
                )
                policy.setCurrentIndex(1 if existing and not partial else 0)
                put(layout, row(lab("剩余金额", 14, INK, True), policy, None))
            notice = "按所选流水合计统计，不新增流水。" + (
                "继续待收或待付时，差额会留在本期计划中。" if gap_amount > 0 else "本期结清。"
            )
            if existing:
                notice += "本次选择将替换本期原有关联。"
            put(
                layout,
                hint(notice),
                row(None, btn("返回修改", check.reject), btn("确认关联", check.accept, "primary")),
            )
            ok = check.exec()
            if ok:
                partial = gap_amount > 0 and policy.currentIndex() == 0
            check.deleteLater()
            if ok:
                w.accept()

        link = btn("关联选中流水", review, "primary")
        link.setObjectName("paymentLink")

        def status():
            shown = sum(t["id"] in selected for t in visible)
            hidden = len(selected) - shown
            count.setText(
                f"当前 {len(visible)} 笔 · 同额 {sum(t['value'] == item['amount'] for t in visible)} 笔"
                + (f" · 另有 {hidden} 笔已选未显示" if hidden else "")
            )
            totals.setText(summary() if selected else "勾选多笔流水可合并关联，搜索和排序会保留选择")
            link.setEnabled(changeable())
            link.setText("更新关联" if existing else "批量关联" if len(selected) > 1 else "关联选中流水")
            clear.setEnabled(bool(selected))
            only.setEnabled(bool(selected) or only.isChecked())
            all_btn.setEnabled(shown < len(visible))
            if not existing:
                manual.setEnabled(not selected)

        def refresh():
            anchor = grid.currentItem()
            current = anchor.data(Qt.UserRole) if anchor else None
            term = search.text().strip().casefold().replace(",", "").replace("，", "").replace("¥", "")
            for control in (search, window, equal):
                control.setEnabled(not only.isChecked())
            visible.clear()
            for t in candidates:
                if only.isChecked():
                    if t["id"] in selected:
                        visible.append(t)
                    continue
                days = distance(t)
                if not (days <= 35, t["date"][:7] == item["period"], days <= 90, True)[window.currentIndex()]:
                    continue
                if equal.isChecked() and t["value"] != item["amount"]:
                    continue
                if (
                    term
                    and term
                    not in " ".join([t["date"], money(t["value"]), names[t["src"]], t["cat"], memo(t)])
                    .replace(",", "")
                    .casefold()
                ):
                    continue
                visible.append(t)
            visible.sort(
                key=lambda t: (
                    t["value"] != item["amount"],
                    distance(t),
                    abs(t["value"] - item["amount"]),
                    t["date"],
                    t["id"],
                )
            )
            sort.arrange(visible, names, memo)
            reset.setEnabled(sort.field != "同额优先")
            grid.setUpdatesEnabled(False)
            grid.blockSignals(True)
            grid.setRowCount(0)
            grid.setRowCount(len(visible))
            for i, t in enumerate(visible):
                for j, val in enumerate([t["date"], money(t["value"]), names[t["src"]], t["cat"], memo(t)]):
                    it = QTableWidgetItem(val)
                    it.setToolTip(val)
                    it.setTextAlignment(Qt.AlignVCenter | (Qt.AlignRight if j == 1 else Qt.AlignLeft))
                    if j == 0:
                        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                        it.setCheckState(Qt.Checked if t["id"] in selected else Qt.Unchecked)
                    if j == 1 and t["value"] == item["amount"]:
                        it.setForeground(QColor(TEAL))
                    it.setData(Qt.UserRole, t["id"])
                    grid.setItem(i, j, it)
                if t["id"] in selected:
                    grid.selectionModel().select(
                        grid.model().index(i, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows
                    )
                if t["id"] == current:
                    grid.setCurrentCell(i, 0, QItemSelectionModel.NoUpdate)
            grid.blockSignals(False)
            grid.setUpdatesEnabled(True)
            if grid.currentItem():
                grid.scrollToItem(grid.currentItem())
            else:
                grid.scrollToTop()
            status()

        def selection():
            checked = {x.row() for x in grid.selectionModel().selectedRows()}
            for i, t in enumerate(visible):
                if i in checked:
                    selected[t["id"]] = t
                else:
                    selected.pop(t["id"], None)
                cell = grid.item(i, 0)
                state = Qt.Checked if i in checked else Qt.Unchecked
                if cell.checkState() != state:
                    cell.setCheckState(state)
            status()
            if only.isChecked() and len(visible) != len(selected):
                QTimer.singleShot(0, w, refresh if selected else lambda: only.setChecked(False))

        def clear_all():
            selected.clear()
            if only.isChecked():
                only.setChecked(False)
            else:
                refresh()

        def release():
            if confirm(
                w,
                f"{label}\n解除本期全部 {len(existing)} 笔关联并保留原流水？"
                + ("" if income else "\n本期自动关联将暂停。"),
            ):
                w.done(4)

        all_btn = btn("全选可见", grid.selectAll, "flat")
        clear = btn("清空选择", clear_all, "flat")
        manual = btn("解除本期关联", release, "danger") if existing else btn("手动记一笔", lambda: w.done(2))
        grid.itemSelectionChanged.connect(selection)
        search.textChanged.connect(refresh)
        equal.toggled.connect(refresh)
        window.currentIndexChanged.connect(refresh)
        only.toggled.connect(refresh)
        put(
            v,
            grid,
            row(totals, None, only, all_btn, clear),
            row(count, None, manual, btn("取消", w.reject), link),
        )
        sort.bind(grid, refresh)
        code = w.exec()
        w.deleteLater()
        if code == 1 and selected:
            self.commit(
                lambda: rec.attach_many(
                    self.d, item, list(selected.values()), replace=bool(existing), partial=partial
                ),
                undo="关联流水",
            )
        elif code == 4 and existing:
            self.commit(lambda: rule["paid"].pop(item["period"]) if income else bb.pause(self.d, item))
        elif code == 3 and not income:
            self.commit(lambda: bb.owner(rule)["paused"].remove(item["period"]))
        elif code == 2:
            r = ask(
                self,
                "登记实际收入" if income else "登记实际支出",
                [
                    ("src", "入账账户" if income else "付款账户", list(names.values()), None),
                    *([("recipient", "付款方（选填）", "note", "")] if income else []),
                    ("date", "实际到账日" if income else "实际付款日", "date", min(TODAY(), item["date"])),
                    ("value", "实收金额（元）" if income else "实付金额（元）", "positive", item["amount"]),
                    (
                        "cat",
                        "收入分类" if income else "支出分类",
                        self.cats() + ([rule["cat"]] if rule["cat"] not in self.cats() else []),
                        rule["cat"],
                    ),
                ],
                "将新增一笔实际收入。如已有银行流水，请取消并关联原流水。"
                if income
                else "这会新增一笔实际支出。若已经导入银行扣款，请取消后关联原流水。",
                lambda x: require(x["date"] <= TODAY() and x["cat"] != "全部支出", "请检查日期或分类。"),
            )
            if not r:
                return
            if any(t["value"] == r["value"] for t in candidates) and not confirm(
                self, "附近已有同额流水。请核对是否重复，仍要新增吗？"
            ):
                return
            r["src"] = {n: k for k, n in names.items()}[r["src"]]
            t = dict(
                r,
                id=uid(),
                kind="收入" if income else "支出",
                dst="",
                note=("固定收入 · " if income else "固定支出 · ") + label,
                origin="fixed_income" if income else "fixed",
            )
            partial = False
            if t["value"] < item["amount"]:
                policy = ask(
                    self,
                    "选择差额处理方式",
                    [
                        (
                            "mode",
                            "剩余 " + fmt(item["amount"] - t["value"]),
                            ["继续待收" if income else "继续待付", "本期结清"],
                            None,
                        )
                    ],
                )
                if not policy:
                    return
                partial = policy["mode"] != "本期结清"
            self.commit(
                lambda: rec.attach_many(self.d, item, [t], create=True, partial=partial), True, undo="登记收支"
            )

    def forecast(self):
        p = self.d["plan"]
        z = predict(self.d)
        cash = assets(self.d)[2]
        risk = next((x[0] for x in z if x[-1] < 0), "未出现")
        put(
            self.v,
            metrics(
                ("起始可用现金", fmt(cash), "现金、银行卡和钱包", INK),
                (
                    str(p["years"]) + " 年后现金",
                    fmt(z[-1][-1]),
                    "含贷款、卡片还款及单次收支",
                    TEAL if z[-1][-1] >= 0 else RED,
                ),
                ("首次月末负余额", risk, "从下月起逐月估算", RED if risk != "未出现" else TEAL),
            ),
        )
        c, v = box()
        put(
            v,
            row(
                lab("月末现金余额", 16, INK, True),
                None,
                btn("未来支出", lambda: self.fixed_tab(3)),
                btn("逐月明细", lambda: self.details(z)),
                btn("参考近三月", self.recent),
                btn("预测参数", self.plan, "primary"),
            ),
            hint(
                f"基础月收入 {fmt(p['income'])}，年增 {p['growth']}%   /   月支出 {fmt(p['cost'])}，年增 {p['inflation']}%。贷款和另计的固定收支单独计算。"
            ),
            Chart([x[0] for x in z], [("现金余额", [x[-1] for x in z], TEAL)], 180),
        )
        self.v.addWidget(c)
        items = sorted(self.d["events"], key=lambda e: e["month"])
        self.listing(
            "events",
            "单次收支",
            ["月份", "事项", "净额 / 元", "本次预测"],
            [
                (
                    e["month"],
                    e["name"],
                    money(e["value"]),
                    "已计入" if z[0][0] <= e["month"] <= z[-1][0] else "区间外",
                )
                for e in items
            ],
            items,
            self.setevent,
            "可添加年终奖、旅行、购车等。预测项不会生成实际流水。",
            height=156,
            add="新增事项",
        )

    def recent(self):
        separate = rec.linked(self.d, True)
        recent = [month(None, -i) for i in range(1, 4)]
        tx = [
            t for t in self.d["tx"] if t["date"][:7] in recent and t["kind"] != "转账" and not om.skip(self.d, t)
        ]
        if not tx:
            return message(self, "近三个完整月份暂无流水，请手动输入预测参数。")
        p = self.d["plan"].copy()
        p["income"] = round(sum(t["value"] for t in tx if earned(self.d, t) and t["id"] not in separate) / 3)
        p["cost"] = max(
            0,
            round(
                sum(
                    (-1 if t.get("refund") else 1) * t["value"]
                    for t in tx
                    if (t["kind"] == "支出" or t.get("refund"))
                    and t["cat"] != "还贷"
                    and t["id"] not in separate
                )
                / 3
            ),
        )
        self.plan(p)

    def plan(self, defaults=None):
        a = defaults or self.d["plan"]
        r = ask(
            self,
            "现金流参数",
            [
                ("income", "基础月收入（元）", "money", a["income"]),
                ("cost", "每月日常支出（元）", "money", a["cost"]),
                ("growth", "收入年增幅（%）", (-50, 50, 2), a["growth"]),
                ("inflation", "支出年增幅（%）", (-50, 50, 2), a["inflation"]),
                ("years", "预测年数", (1, 30), a["years"]),
            ],
            (
                "已填入前三个完整月的平均值，缺失月份按零计算，已排除“还贷”和已关联的另计固定收支。请核对。"
                if defaults
                else ""
            )
            + "从下月起，满 12 个月调整一次基础收支。请排除另计的固定收入、月供和其他已单列的事项。",
        )
        if r:
            self.commit(lambda: self.d.update(plan=r))

    def setevent(self, x=None):
        a = x or {}
        r = ask(
            self,
            "单次收支",
            [
                ("name", "事项名称", "text", a.get("name")),
                ("month", "发生月份", "month", a.get("month", month(None, 1))),
                ("value", "金额（元）", "signed", a.get("value")),
            ],
            "收入填正数，支出填负数。",
            lambda r: require(r["value"] != 0, "请填写非零金额。"),
        )
        if r:
            self.edit("events", x, r)

    def details(self, z):
        w, v = modal(self, "月度现金流  /  元")
        w.resize(960, 605)
        put(
            v,
            table(
                [
                    "月份",
                    "基础收入",
                    "另计固定收入",
                    "日常支出",
                    "固定支出",
                    "贷款及卡片还款",
                    "单次净额",
                    "当月结余",
                    "期末现金",
                ],
                [
                    (
                        x[0],
                        money(x[1] - rec.expected_income(self.d, x[0])),
                        money(rec.expected_income(self.d, x[0])),
                        money(x[2] - rec.expected(self.d, x[0])),
                        money(rec.expected(self.d, x[0])),
                        *map(money, x[3:]),
                    )
                    for x in z
                ],
            ),
            row(
                None,
                btn(
                    "导出 CSV",
                    lambda: self.savecsv(
                        [
                            "月份",
                            "基础收入",
                            "另计固定收入",
                            "日常支出",
                            "固定支出",
                            "贷款及卡片还款",
                            "单次净额",
                            "当月结余",
                            "期末现金",
                        ],
                        [
                            (
                                x[0],
                                money(x[1] - rec.expected_income(self.d, x[0])),
                                money(rec.expected_income(self.d, x[0])),
                                money(x[2] - rec.expected(self.d, x[0])),
                                money(rec.expected(self.d, x[0])),
                                *map(money, x[3:]),
                            )
                            for x in z
                        ],
                        "现金流预测",
                    ),
                ),
            ),
        )
        w.exec()

    def fi(self):
        f = self.d["fire"]
        target, hit, z = freedom(f)
        end = min(100, max(10, math.ceil((hit if hit != None else 360) / 12) + 2))
        put(
            self.v,
            metrics(
                ("目标投资资产", fmt(target) if target else "待设置", "年支出 ÷ 提取率", INK),
                ("尚需积累", fmt(max(0, target - z[0])) if target else "—", "按今天的购买力", BLUE),
                (
                    "预计达到时间",
                    ("已达成" if hit == 0 else month(None, hit))
                    if hit != None
                    else ("100 年内未达到" if target else "待测算"),
                    "固定假设下的推算",
                    TEAL,
                ),
            ),
        )
        c, v = box()
        put(
            v,
            row(lab("投资资产路径", 17, INK, True), None, btn("调整假设", self.setfi, "primary")),
            hint(f"起始资产 {fmt(z[0])}  /  每月投入 {fmt(f['saving'])}  /  目标年支出 {fmt(f['annual'])}"),
        )
        if target:
            put(
                v,
                meter("当前进度", f"{z[0] / target:.1%}", z[0] / target),
                Chart(
                    [str(date.today().year + i) for i in range(end + 1)],
                    [("投资资产", z[: end * 12 + 1 : 12], TEAL), ("目标线", [target] * (end + 1), "#df9040")],
                    240,
                ),
            )
        else:
            put(
                v,
                20,
                lab("设定未来一年的生活费，测算所需资产。", 16, TEAL, True),
                row(btn("开始测算", self.setfi), None),
                20,
            )
        self.v.addWidget(c)
        c, v = box()
        put(
            v,
            lab("测算口径", 15, INK, True),
            hint(
                f"年化名义回报 {f['returns']}%   /   年通胀 {f['inflation']}%   /   提取率 {f['rate']}%。月末投入保持实际购买力不变，实际年回报按 (1 + 名义回报) ÷ (1 + 通胀) − 1 折算，再按月复利。"
            ),
            hint(
                "本页独立于现金流预测。未模拟市场波动、税费及退休后资金耗尽风险。结果仅用于情景比较，不能保证未来收益。"
            ),
        )
        self.v.addWidget(c)

    def setfi(self):
        f = self.d["fire"]
        r = ask(
            self,
            "财务自由假设",
            [
                ("capital", "可投资资产（元）", "money", f["capital"]),
                ("saving", "每月投入（元）", "money", f["saving"]),
                ("annual", "目标年支出（元）", "positive", f["annual"]),
                ("returns", "名义年回报（%）", (-50, 30, 2), f["returns"]),
                ("inflation", "年通胀（%）", (0, 30, 2), f["inflation"]),
                ("rate", "年提取率（%）", (0.1, 30, 2), f["rate"]),
            ],
            "均以今天的购买力填写。可投资资产请排除自住房等不用于提取的资产。",
        )
        if r:
            self.commit(lambda: self.d.update(fire=r))

    def center(self):
        import reconcile as rc

        batch = getattr(self, "batch", None)
        top = row(lab("支付平台与银行卡联合核对", 15, MUTED), None)
        if getattr(self, "rollback", None) is not None:
            put(top, btn("撤销上次入账", self.revert_batch))
        if batch:
            put(
                top,
                btn("清空预览", self.drop_batch),
                btn("再加文件", self.load_batch),
                btn("检查并入账", self.apply_batch, "primary"),
            )
        else:
            put(top, btn("＋  选择账单文件", self.load_batch, "primary"))
        put(self.v, top)
        if not batch:
            panel, v = box(14, 23)
            put(
                v,
                lab("把同一段时间的账单放在一起核对", 19, INK, True),
                hint(
                    "按住 Ctrl 可多选文件，顺序不限。打开密码仅在本次读取时使用。确认前，所有候选结果只保存在内存。"
                ),
            )
            for i, (title, sub) in enumerate(
                [
                    (
                        "添加银行卡与支付账单",
                        "可选择银行流水或信用卡原始邮件（.eml）。可同时选择微信 XLSX / CSV 和支付宝 App CSV，自动识别来源和银行卡尾号。",
                    ),
                    (
                        "核对同笔扣款",
                        "自动比对银行卡、金额、方向和时间。缺少对方或用途时可筛选「待补备注」，双击填写或入账后再补。",
                    ),
                    (
                        "检查差额和缺失账期",
                        "提现手续费及余额宝分摊需要手动确认。缺少银行卡账单时默认暂缓入账，仍可在明细中单独处理。",
                    ),
                ]
            ):
                item = QVBoxLayout()
                put(item, lab(title, 15, INK, True), hint(sub))
                step = lab("0" + str(i + 1), 19, TEAL, True)
                step.setFixedWidth(30)
                put(v, row(step, 8, item))
            put(self.v, panel)
            formats, layout = box(9, 19)
            put(layout, lab("支持的银行流水", 16, INK, True))
            for ext, banks in (
                ("PDF", "工商银行、农业银行、中国银行、民生银行、浦发银行、微众银行"),
                ("XLS", "建设银行、交通银行、兴业银行、中信银行"),
                ("XLSX", "平安银行、网商银行"),
                ("CSV", "招商银行"),
                ("EML", "信用卡邮件 · 工行、农行、建行、交行、招行、民生、兴业、广发、华夏、邮储、上海银行"),
            ):
                badge = lab(ext, 13, TEAL, True)
                badge.setFixedWidth(56)
                put(layout, row(badge, lab(banks, 14, INK, False, True)))
            put(
                layout,
                hint(
                    "工行另支持信用卡历史明细 PDF。邮件仅解析支持版式的人民币明细，不访问邮箱。仅含链接的摘要无法导入。"
                ),
            )
            self.v.addWidget(formats)
            if self.d.get("lastBatch"):
                c, l = box()
                put(l, lab("上次入账", 16, INK, True), hint(self.d["lastBatch"]))
                self.v.addWidget(c)
            self.v.addWidget(
                hint(
                    "建议先在“数据与备份”设置密码。老版账本缺少完整付款信息，请先备份，并核对是否已录入相同日期和金额的记录。"
                )
            )
            return
        exact = [p for p in batch.items if p["match"] in rc.EXACT]
        pending = sum(p["action"] == "待确认" for p in batch.items)
        put(
            self.v,
            metrics(
                (
                    "平台记录",
                    str(len(batch.items)),
                    f"微信 {sum(p['source'] == '微信' for p in batch.items)}  ·  支付宝 {sum(p['source'] == '支付宝' for p in batch.items)}",
                    INK,
                ),
                ("金额对应", str(len(exact)), f"对应 {len(set(p['target'] for p in exact))} 笔银行流水", TEAL),
                (
                    "差额候选",
                    str(sum(p["match"] in rc.DIFF for p in batch.items)),
                    "提现手续费 / 组合还款",
                    GOLD,
                ),
                ("暂缓入账", str(pending), "可逐笔处理或保留待确认", BLUE),
            ),
        )
        if batch.mail_count:
            put(self.v, hint(batch.mail_notice))
        panel, v = box(10, 14)
        scope = QComboBox()
        scope.addItems(
            [
                "全部记录",
                "待确认",
                "需复核",
                "合单扣款",
                "同额多笔",
                "提现与组合还款",
                "信用卡还款",
                "退款",
                "未完成",
                "缺少银行或账期",
                "已入账",
                "仅余额",
                "手动处理",
                "待补备注",
                "已加备注",
            ]
        )
        src = QComboBox()
        src.addItems(["所有来源", "微信", "支付宝", "银行"])
        search = QLineEdit()
        search.setPlaceholderText("搜索尾号、日期、商户或备注")
        put(v, row(scope, src, search, btn("账期与缺口", self.coverage), btn("导出核对表", self.export_batch)))
        tableview = QTableWidget(0, 7)
        tableview.setHorizontalHeaderLabels(
            ["交易时间", "来源", "付款账户", "金额 / 元", "识别结果", "处理方式", "摘要 / 商户"]
        )
        tableview.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tableview.setSelectionBehavior(QAbstractItemView.SelectRows)
        tableview.setSelectionMode(QAbstractItemView.SingleSelection)
        tableview.setShowGrid(False)
        tableview.verticalHeader().hide()
        tableview.verticalHeader().setDefaultSectionSize(38)
        tableview.setMinimumHeight(209)
        h = tableview.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        for j, size in enumerate([159, 73, 145, 110, 104, 106, 140]):
            tableview.setColumnWidth(j, size)
        h.setStretchLastSection(True)
        foot = lab("", 12, MUTED)
        page = [0]
        visible = []

        def act(i=None):
            if i == None:
                i = tableview.currentRow()
            if i < 0 or page[0] * 80 + i >= len(visible):
                return message(self, "请先选中一笔记录。")
            r = visible[page[0] * 80 + i]
            self.review_row(r)
            if scope.currentText() in ("待补备注", "已加备注"):
                apply()
            else:
                render()

        def render():
            end = max(0, (len(visible) - 1) // 80)
            page[0] = min(end, max(0, page[0]))
            part = visible[page[0] * 80 : page[0] * 80 + 80]
            tableview.setRowCount(0)
            tableview.setRowCount(len(part))
            for i, r in enumerate(part):
                values = [
                    r["date"] + " " + r["clock"],
                    r["source"],
                    wallet_title(self.d["accounts"], r["account"]),
                    ("−" if r["kind"] == "支出" else "+" if r["kind"] == "收入" else "") + money(r["value"]),
                    r["label"],
                    r["action"],
                    batch.memo_target(r).get("memo")
                    or ("待补备注 · " if batch.missing_info(r) else "")
                    + (r.get("peer") or r.get("bank_party") or r["cat"]),
                ]
                for j, val in enumerate(values):
                    item = QTableWidgetItem(val)
                    item.setToolTip(batch.detail(r))
                    if j == 3:
                        item.setTextAlignment(Qt.AlignVCenter | Qt.AlignRight)
                    if j in (4, 5):
                        item.setForeground(
                            QColor(GOLD if r["review"] and r["finger"] not in batch.decided else TEAL)
                        )
                    tableview.setItem(i, j, item)
            tableview.scrollToTop()
            foot.setText(f"共 {len(visible)} 条  ·  第 {page[0] + 1} / {end + 1} 页")
            prev.setEnabled(page[0] > 0)
            nxt.setEnabled(page[0] < end)

        def apply():
            visible.clear()
            term = search.text().lower().strip()
            for r in batch.rows:
                if src.currentIndex() and r["source"] != src.currentText():
                    continue
                if (
                    term
                    and term
                    not in " ".join(
                        str(r.get(k, ""))
                        for k in (
                            "account",
                            "cat",
                            "date",
                            "peer",
                            "memo",
                            "bank_party",
                            "note",
                            "detail",
                            "method",
                            "why",
                            "label",
                            "clock",
                        )
                    ).lower()
                ):
                    continue
                if not [
                    True,
                    r["action"] == "待确认",
                    r["review"] and r["finger"] not in batch.decided,
                    r.get("match") == "合单扣款",
                    r.get("match") == "同额多笔",
                    r.get("match") in rc.DIFF,
                    r["label"] == "信用卡还款",
                    r["label"] == "退款",
                    r.get("special") == "未完成",
                    r.get("match") in ("缺少账单", "账期之外"),
                    r["action"] == "已入账",
                    r["action"] == "仅余额",
                    r["finger"] in batch.decided,
                    bool(batch.missing_info(r)),
                    bool(batch.memo_target(r).get("memo")),
                ][scope.currentIndex()]:
                    continue
                visible.append(r)
            page[0] = 0
            render()

        def move(n):
            page[0] += n
            render()

        prev = btn("上一页", lambda: move(-1))
        nxt = btn("下一页", lambda: move(1))
        put(
            v,
            tableview,
            row(foot, None, prev, nxt, btn("核对所选", act, "primary")),
            hint(
                "筛选「待补备注」后双击填写，留空可在收支明细搜索「待补备注」。待确认和跳过不写入，入账会处理所有页。"
            ),
        )
        tableview.cellDoubleClicked.connect(lambda i, j: act(i))
        scope.currentIndexChanged.connect(apply)
        src.currentIndexChanged.connect(apply)
        search.textChanged.connect(apply)
        self.v.addWidget(panel, 1)
        apply()

    def load_batch(self, paths=None):
        import reconcile as rc
        from bankpdf import read_pages, parse_statement, LockedPDF

        if not paths:
            paths = QFileDialog.getOpenFileNames(
                self, "选择银行、微信或支付宝账单，可多选", "", "对账文件 (*.pdf *.csv *.xlsx *.xls *.eml)"
            )[0]
        if not paths:
            return
        if (
            getattr(self, "batch", None)
            and self.batch.decided
            and not confirm(self, "加入文件会重新匹配并重置当前预览的手动选择。继续？")
        ):
            return
        docs, pays = getattr(self, "inputs", ([], []))
        docs = docs.copy()
        pays = pays.copy()
        progress = QProgressDialog("本机读取中…", "取消", 0, 100, self)
        progress.setWindowTitle("智财 · 智能对账")
        progress.setWindowModality(Qt.WindowModal)
        progress.setAutoClose(False)
        try:
            for j, path in enumerate(paths):

                def advance(i, total):
                    progress.setLabelText(f"正在读取第 {j + 1} / {len(paths)} 份账单")
                    progress.setValue(int((j + i / total) * 95 / len(paths)))
                    QApplication.processEvents()
                    if progress.wasCanceled():
                        raise InterruptedError()

                advance(0, 1)
                if Path(path).suffix.lower() == ".eml":
                    import cardmail

                    docs.extend(cardmail.parse(path))
                elif Path(path).suffix.lower() == ".pdf":
                    pw = ""
                    while True:
                        try:
                            pages = read_pages(path, pw, advance)
                            break
                        except LockedPDF:
                            progress.hide()
                            ans = ask(
                                self,
                                "PDF 打开密码" if not pw else "密码不正确，请重试",
                                [("p", "打开密码", "pass", "")],
                                f"第 {j + 1} 份文件 · " + rc.clean(Path(path).stem)[:22] + "。仅本机使用。",
                            )
                            if not ans:
                                return
                            pw = ans.pop("p")
                    del pw
                    info = parse_statement(pages)
                    docs.append((info, rc.period(info, pages)))
                    del pages
                else:
                    from extra_banks import sheet

                    info = sheet(path)
                    if info is None:
                        pays += rc.payments(path)
                    else:
                        docs.append((info, info["period"]))
            progress.setLabelText("核对银行、卡种、尾号和金额…")
            progress.setValue(97)
            if progress.wasCanceled():
                return
            new = rc.Session(self.d, docs, pays)
            new.keep_memos(getattr(self, "batch", None))
        except InterruptedError:
            return
        except Exception as e:
            progress.close()
            return message(
                self,
                f"第 {j + 1} 份文件未完成，保留原预览。"
                + (str(e) if isinstance(e, ValueError) else "请检查文件是否为支持的原始账单。"),
            )
        finally:
            progress.close()
        self.batch = new
        self.inputs = (docs, pays)
        self.go(9)

    def coverage(self):
        import reconcile as rc

        s = self.batch
        w, v = modal(self, "银行账期与缺口")
        w.resize(810, 530)
        data = []
        for acct in sorted(set(s.cover) | set(s.ranges)):
            intervals = s.ranges.get(acct, [])
            miss = [
                p["date"]
                for p in s.items
                if p["acct"] == acct and not any(a <= p["date"] <= b for a, b in intervals)
            ]
            data.append(
                (
                    acct,
                    " / ".join(a + " 至 " + b for a, b in intervals) or "未提供",
                    str(len(miss)),
                    min(miss) + " 至 " + max(miss) if miss else "—",
                )
            )
        t = table(["账户", "已提供区间", "区间外记录", "缺口涉及日期"], data, height=225)
        t.setColumnWidth(1, 225)
        t.setColumnWidth(3, 225)
        put(
            v,
            hint(
                f"本批银行非零记录 {s.rawbank} 条，零金额 {s.zeros} 条，已存在或相同来源重复 {s.repeat} 条。旧版本账本缺少区间时，以已有交易的首末日期作为参考。"
            ),
            t,
            hint(
                "缺口按支付明细的卡片和日期检查，可能包含失败或关闭订单。仅凭首末日期不能断定中间没有漏单。中行借记卡请导出完整的交易流水明细清单。"
            ),
            row(None, btn("返回", w.accept)),
        )
        w.exec()

    def review_row(self, r):
        s = self.batch
        w, v = modal(self, "逐笔核对  /  " + r["label"])
        w.resize(605, 420)
        put(v, hint(s.detail(r)))
        opts = QComboBox()
        opts.addItems(s.options(r))
        opts.setCurrentText(r["action"])
        put(
            v,
            row(lab("处理方式"), opts),
            hint(
                "仅余额会改变账户余额，冲减支出会在退款月抵扣支出。沿用银行不重复写支付流水。已入账的原记录请到收支明细编辑。"
            ),
        )
        ref = r.get("target") or r.get("repay")
        ref = ref or (r["links"][0] if r.get("links") else None)
        related = s.index.get(ref)
        if related:
            target = QComboBox()
            target.addItems(s.options(related))
            target.setCurrentText(related["action"])
            put(v, row(lab("对应记录 · " + related["source"]), target))

        memo = QLineEdit()
        memo.setMaxLength(70)
        memo.setPlaceholderText("选填，例如家庭用车维修、材料款")
        memo.setObjectName("bankMemo")
        drafts = {}

        def change_target():
            previous = drafts.get("dest")
            if previous is not None and memo.isEnabled():
                drafts[previous["finger"]] = memo.text()
            preview = dict(r, action=opts.currentText())
            dest = (
                s.index.get(r.get("target"))
                if preview.get("target") and preview["action"] in ("沿用银行", "确认差额")
                else r
            )
            drafts["dest"] = dest
            memo.setText(drafts.get(dest["finger"], dest.get("memo", "")))
            memo.setEnabled(
                not (dest.get("old") or dest.get("done") or preview["action"] in ("已入账", "跳过", "待确认"))
            )

        opts.currentTextChanged.connect(change_target)
        change_target()
        put(
            v,
            row(lab("入账备注"), memo),
            hint("沿用银行时备注保存在对应银行流水上。待确认或跳过的记录不会写入账本。"),
        )

        def accept():
            s.choose(r, opts.currentText())
            if memo.isEnabled():
                drafts["dest"]["memo"] = memo.text().strip()
            if related and target.currentText() != related["action"]:
                s.choose(related, target.currentText())
            w.accept()

        put(v, row(None, btn("取消", w.reject), btn("保存到预览", accept, "primary")))
        w.exec()

    def drop_batch(self):
        if confirm(self, "清除本次预览和手动选择？已保存的账本不会改变。"):
            self.inputs = ([], [])
            self.batch = None
            self.go(9)

    def export_batch(self):
        if not confirm(self, "导出所有对账记录为未加密 CSV，包含付款时间、卡尾号和金额。继续？"):
            return
        self.savecsv(
            [
                "来源",
                "原表行或页",
                "日期",
                "时间",
                "账户",
                "方向",
                "金额",
                "分类",
                "核对结果",
                "处理",
                "对应依据",
            ],
            [
                (
                    r["source"],
                    r.get("row", r.get("page", "")),
                    r["date"],
                    r["clock"],
                    wallet_title(self.d["accounts"], r["account"]),
                    r["kind"],
                    money(r["value"]),
                    r["cat"],
                    r["label"],
                    r["action"],
                    self.batch.detail(r),
                )
                for r in self.batch.rows
            ],
            "智财对账-" + TODAY(),
        )

    def apply_batch(self):
        s = self.batch
        if s is None:
            return
        if s.basehash != hashlib.sha256(encode(self.d)).digest():
            self.batch = type(s)(self.d, *self.inputs)
            self.batch.keep_memos(s)
            self.go(9)
            return message(self, "账本已变更，已按新余额重新生成预览，请重新检查。")
        out = s.build()
        applied = pi.apply(out, out["tx"][len(self.d["tx"]) :])
        bb.sync(out)
        match_count = len(bb.auto_ids(out) - bb.auto_ids(self.d))
        added = out["tx"][len(self.d["tx"]) :]
        updated = sum(a != b for a, b in zip(out["tx"], self.d["tx"]))
        if (
            not added
            and not updated
            and not any(out.get(k, {}) != self.d.get(k, {}) for k in ("self_moves", "wallet_log", "self_check"))
        ):
            return message(self, "没有可新增或更新的记录。")
        w, v = modal(self, "确认本次入账")
        w.resize(790, 550)
        current = balance(self.d)
        end = balance(out)
        counts = Counter(t["src"] for t in added)
        data = [
            (
                a["name"],
                counts[a["id"]],
                money(current.get(a["id"], a["opening"])),
                money(end[a["id"]]),
                "已有账户" if a["id"] in current else "自动新建",
            )
            for a in out["accounts"]
            if a["id"] in counts
        ]
        skipped = sum(r["action"] == "待确认" for r in s.rows)
        put(
            v,
            hint(
                f"共新增 {len(added)} 笔，其中 {sum(bool(om.skip(out, t)) for t in added)} 笔只变动余额。{skipped} 条待确认不会入账。自动关联固定支出 {match_count} 笔，应用分类或商户规则 {applied} 笔。"
            ),
            table(["账户", "新增", "入账前", "入账后", "账户来源"], data, height=205),
            hint(
                (
                    s.mail_notice
                    if s.mail_count
                    else "银行新账户按首笔反推期初。钱包和信用支付新账户期初为 0，请根据实际余额校正。未提供完整账单时，余额只能作参考。"
                )
                + f" 已有流水补全 {updated} 笔，保留原始金额和手工标记。请在预览支出占比中核对本人互转。"
                + (
                    f" 本批 {sum(bool(r.get('inferred_balance')) for r in s.bank_details.values())} 笔余额由相邻流水推算。"
                    if any(r.get("inferred_balance") for r in s.bank_details.values())
                    else ""
                )
            ),
            row(
                btn("预览支出占比", lambda: self.preview_spending(w, out, added)),
                btn("预览账户余额", lambda: self.preview_locations(w, out, added)),
                None,
                btn("返回核对", w.reject),
                btn("确认写入账本", w.accept, "primary"),
            ),
        )
        if not w.exec():
            return
        out["lastBatch"] = (
            f"{datetime.now():%Y-%m-%d %H:%M}   新增 {len(added)} 笔，补全 {updated} 笔，暂缓 {skipped} 条。可在本次会话内、再次修改账本前撤销。"
        )
        prev = copy.deepcopy(self.d)
        self.batch = None
        self.inputs = ([], [])
        self.commit(lambda: self.d.update(out), True)
        self.rollback = (prev, hashlib.sha256(encode(self.d)).digest())
        self.go(9)
        message(self, "已保存。未处理项可重新加载原文件复核，已入账项会自动跳过。")

    def revert_batch(self):
        prev, signature = self.rollback
        if hashlib.sha256(encode(self.d)).digest() != signature:
            return message(self, "账本已有后续修改，无法直接撤销，以免覆盖新记录。")
        if not confirm(self, "撤销上一次批量入账并恢复到入账前的状态？"):
            return

        def reset():
            self.d.clear()
            self.d.update(prev)

        self.rollback = None
        self.batch = None
        self.inputs = ([], [])
        self.commit(reset)

    def importer(self):
        kinds = {
            "微信支付  ·  CSV / XLSX": "wx",
            "银行流水与信用卡邮件（自动识别）": "bank",
            "支付宝 App  ·  CSV": "ali",
            "支付宝网页版  ·  CSV": "web",
            "ezBookkeeping  ·  CSV / TSV": "ez",
            "通用收支  ·  CSV": "csv",
        }
        rev = {v: k for k, v in self.names().items()}
        opt = ask(
            self,
            "导入账单",
            [("mode", "来源", list(kinds), None), ("account", "入账账户", list(rev), None)],
            "微信、支付宝 App 和银行流水 会进入智能对账，自动分配账户。仅其余格式使用下方账户。",
        )
        if not opt:
            return
        if kinds[opt["mode"]] in ("bank", "wx", "ali"):
            return self.load_batch()
        path = QFileDialog.getOpenFileName(self, "选择账单", "", "账单 (*.csv *.tsv *.xlsx)")[0]
        if not path:
            return
        mode = kinds[opt["mode"]]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rows = imports(TOOL, path, mode)
            good, skip, dups = candidates(self.d, rows, rev[opt["account"]], mode)
        finally:
            QApplication.restoreOverrideCursor()
        info = f"可选 {len(good)} 笔，疑似重复 {dups} 笔，其他跳过 {skip} 笔。"
        if not good:
            return message(self, info + "没有可导入的收支。")
        w, v = modal(self, "核对账单   /   " + opt["account"])
        w.resize(985, 640)
        flags = review_matches(self.d, good, mode)
        auto = sum(x[1] for x in flags)
        put(
            v,
            hint(info + f" 疑似跨平台重复 {auto} 笔已预先取消勾选，请核对后再导入。同日同额不一定重复。"),
        )
        t = table(
            ["日期", "类型", "金额", "分类", "原账户", "备注", "核对提示"],
            [
                (
                    (r["date"] + " " + r.get("clock", "")).strip(),
                    r["kind"],
                    money(r["value"]),
                    r["cat"],
                    r.pop("_src", ""),
                    r["note"],
                    (flags[j][0], GOLD),
                )
                for j, r in enumerate(good)
            ],
            check=True,
        )

        for i, (_, suspected) in enumerate(flags):
            if suspected:
                t.item(i, 0).setCheckState(Qt.Unchecked)

        def mark(val):
            for i in range(len(good)):
                t.item(i, 0).setCheckState(val)

        put(
            v,
            t,
            row(
                btn("全选（含疑似重复）", lambda: mark(Qt.Checked)),
                btn("全不选", lambda: mark(Qt.Unchecked)),
                None,
                btn("取消", w.reject),
                btn("导入勾选项", w.accept, "primary"),
            ),
        )
        if w.exec():
            selected = [r for i, r in enumerate(good) if t.item(i, 0).checkState() == Qt.Checked]
            if selected:
                self.m = max(r["date"] for r in selected)[:7]
                self.i = 1
                pi.apply(self.d, selected)
                self.commit(lambda: self.d["tx"].extend(selected), True, undo="批量导入")
                warnings = [
                    m + "  " + b["cat"] + "  " + s
                    for m in sorted(set(t["date"][:7] for t in selected) - {month(), self.m})
                    for b, x, r, s in budgets(self.d, m)
                    if s != "正常"
                ]
                message(
                    self, f"已导入 {len(selected)} 笔。当前显示 {self.m}。" + "\n" + "\n".join(warnings[:10])
                )

    def savecsv(self, columns, rows, title):
        dest = QFileDialog.getSaveFileName(self, "保存明文表格", title + ".csv", "CSV (*.csv)")[0]
        if not dest:
            return
        require(Path(dest).resolve() != DB.resolve(), "请选择其他文件。")

        def safe(x):
            if (
                isinstance(x, str)
                and x.strip().startswith(("=", "+", "-", "@"))
                and not x.replace(",", "").replace("-", "", 1).replace(".", "", 1).isdigit()
            ):
                return "'" + x
            return x

        s = io.StringIO()
        cw = csv.writer(s)
        cw.writerow(columns)
        cw.writerows([safe(x) for x in r] for r in rows)
        save(dest, s.getvalue().encode("utf-8-sig"))
        message(self, "已保存 CSV，表格文件未加密。")

    def export(self, ordered):
        names = self.names()
        self.savecsv(
            ["日期", "类型", "金额", "分类", "备注", "账户", "转入", "收支统计", "用途标记", "对方"],
            [
                (
                    x["date"],
                    "余额调整" if x.get("origin") == "adjustment" else x["kind"],
                    money(x["value"]),
                    x["cat"],
                    wallet_note(x),
                    names[x["src"]],
                    names.get(x["dst"], ""),
                    om.label(self.d, x) or "仅变动余额"
                    if om.skip(self.d, x) or x["kind"] == "转账"
                    else "正常计入",
                    x.get("analysis_tag", ""),
                    bd.party(x, names) if bd.taggable(x) else "",
                )
                for x in ordered
            ],
            self.m + "流水",
        )

    def files(self):
        if self.real != None:
            self.v.addWidget(hint("退出示例模式后可管理个人账本与密码。"))
            return
        for title, desc, buttons in [
            (
                "本机账本   /   " + ("密码保护已开启" if self.pw else "未加密"),
                str(DB) + "\n每次确认修改后自动保存。可设置独立密码。忘记密码将无法恢复，请自行保管。",
                [("修改密码" if self.pw else "设置密码", self.password), ("打开数据目录", self.folder)],
            ),
            (
                "备份与换机",
                "先保存备份，再在另一台 Windows 电脑上恢复。也可以完全退出应用后复制整个程序文件夹。两台电脑不会自动同步或合并。",
                [("备份账本", self.backup), ("从备份恢复", self.restore)],
            ),
            (
                "账单文件",
                "支持指定银行流水与信用卡 EML、微信支付、支付宝和 ezBookkeeping 的人民币收支。通用 CSV 请按模板填写。CSV 不含规划数据，不能用于整本恢复。",
                [
                    ("智能对账", lambda: self.go(9)),
                    ("导入账单", self.importer),
                    (
                        "保存空白模板",
                        lambda: self.savecsv(["日期", "类型", "金额", "分类", "备注"], [], "收支模板"),
                    ),
                ],
            ),
        ]:
            c, v = box()
            put(
                v,
                lab(title, 16, INK, True),
                hint(desc),
                row(*[btn(name, fn, "primary" if i == 0 else "") for i, (name, fn) in enumerate(buttons)], None),
            )
            self.v.addWidget(c)
        self.v.addWidget(
            hint("智财 1.27   ·   本地离线运行   ·   账单导入使用 ezBookkeeping v2.2.0 转换组件（MIT）。")
        )

    def folder(self):
        DB.parent.mkdir(exist_ok=True)
        os.startfile(DB.parent)

    def password(self):
        def test(r):
            require(r.get("old", "") == self.pw, "原密码不正确。")
            require(len(r["p"]) >= 8 and r["p"] == r["confirm"], "新密码至少 8 位且两次输入必须一致。")

        opt = ask(
            self,
            "账本密码",
            ([("old", "当前密码", "pass", "")] if self.pw else [])
            + [("p", "新密码", "pass", ""), ("confirm", "再次输入", "pass", "")],
            "新密码用于下次启动和之后的备份。已有备份不会改变。",
            test,
        )
        if opt:
            save(DB, encode(self.d, opt["p"]))
            self.pw = opt["p"]
            self.go(8)
            message(self, "已保存加密账本。请保管密码。")

    def backup(self):
        if not self.pw and not confirm(self, "当前未设置密码，备份将是明文。是否继续？"):
            return
        dest = QFileDialog.getSaveFileName(
            self, "保存完整账本", "智财备份-" + TODAY() + ".ezpf", "智财账本 (*.ezpf)"
        )[0]
        if dest:
            require(Path(dest).resolve() != DB.resolve(), "请另选备份文件位置。")
            save(dest, encode(self.d, self.pw))
            message(self, "已保存完整备份。")

    def restore(self):
        path = QFileDialog.getOpenFileName(self, "选择备份", "", "智财账本 (*.ezpf)")[0]
        if not path:
            return
        require(Path(path).resolve() != DB.resolve(), "请选择备份文件。")
        d, p = readbook(Path(path), self)
        if not d:
            return
        if confirm(
            self, f"备份含 {len(d['tx'])} 笔流水。恢复将替换当前账本，原账本会在 Data 下留存副本。继续？"
        ):
            if DB.exists():
                save(
                    DB.with_name("恢复前-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".ezpf"),
                    DB.read_bytes(),
                )
            save(DB, encode(d, self.pw or p))
            self.batch = None
            self.inputs = ([], [])
            self.rollback = None
            self.data = d
            self.history.clear()
            self.pw = self.pw or p
            self.m = month()
            self.go(0)
            message(self, "恢复成功。使用本机原密码；本机未设密码时沿用备份密码。")


def prepare_ledger(book):
    for loan in book["loans"]:
        loan.setdefault("first_month", month(None, 1))
        loan.setdefault("due_day", 0)
    merge_wallets(book)
    bb.sync(book)
    return book


def readbook(path, parent=None):
    blob = path.read_bytes()
    if not blob.startswith(MAGIC):
        return prepare_ledger(decode(blob)), ""
    while True:
        r = ask(parent, "解锁账本", [("p", "账本密码", "pass", "")], path.name)
        if r == None:
            return None, ""
        try:
            return prepare_ledger(decode(blob, r["p"])), r["p"]
        except ValueError as e:
            message(parent, str(e))


def main():
    from PySide6.QtCore import QLocale, QTranslator, QLibraryInfo

    app = QApplication(sys.argv)
    app.setApplicationName("智财")
    app.setStyle("Fusion")
    QLocale.setDefault(QLocale("zh_CN"))
    tr = QTranslator()
    tr.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    app.installTranslator(tr)
    app.setStyleSheet(sheetstyle)

    def error(kind, e, tb):
        if not getattr(sys, "frozen", False):
            traceback.print_exception(kind, e, tb)
        message(None, "操作未完成。" + str(e))

    sys.excepthook = error
    if "--self-test" in sys.argv:
        from checks import check

        try:
            from bankpdf import read_pages, parse_statement

            report = check(TOOL)
            if (ROOT / "sample-test.pdf").exists():
                assert len(parse_statement(read_pages(ROOT / "sample-test.pdf", "fixture"))["rows"]) == 3
                report += " | ICBC encrypted PDF"
            if (ROOT / "abc-test.pdf").exists():
                s = parse_statement(read_pages(ROOT / "abc-test.pdf"))
                assert s["bank"] == "农行" and len(s["rows"]) == 2 and s["zeros"] == 1
                report += " | ABC statement"
            if (ROOT / "boc-test.pdf").exists():
                info = parse_statement(read_pages(ROOT / "boc-test.pdf", "fixture"))
                assert (
                    info["bank"] == "中行"
                    and len(info["rows"]) == 2
                    and info["opening"] == 10000
                    and info["closing"] == 10800
                )
                report += " | BOC encrypted PDF"
            if (ROOT / "test-banks").is_dir():
                from bankchecks import verify

                report += verify(ROOT / "test-banks")
            w = Window(demo())
            for i in range(len(titles)):
                w.go(i)
                app.processEvents()
                assert not w.grab().isNull()
            assert sorted([0, 8] + [j for _, pages in NAV_GROUPS for j in pages]) == list(range(len(titles)))
            for _, pages in NAV_GROUPS:
                section = w.sections[pages[0]]
                section.click()
                assert all(w.tabs[j].isHidden() for j in pages)
                w.go(pages[-1])
                app.processEvents()
                assert section.isChecked() and all(not w.tabs[j].isHidden() for j in pages)
                assert sum(b.isChecked() for b in w.tabs) == 1 and w.tabs[pages[-1]].isChecked()
            import budgetchecks

            report += budgetchecks.verify()
            import creditchecks

            report += creditchecks.verify(ROOT)
            w.go(3)
            assert w.area.widget().findChild(QTableWidget, "budgetBills").rowCount() > 0
            w.go(17)
            assert w.area.widget().findChild(QTableWidget, "creditGrid").rowCount() >= 1
            report += " | grouped navigation"
            w.go(16)
            assert w.area.widget().findChild(QTableWidget, "fixedAssetGrid").rowCount() == 2
            snapshot = encode(w.d)
            w.go(1)
            order = w.area.widget().findChild(SortButton)
            order.opts["净额"].trigger()
            g = w.area.widget().findChild(QTableWidget, "contactGrid")
            amounts = [float(g.item(j, 4).text().replace(",", "")) for j in range(g.rowCount())]
            assert amounts and amounts == sorted(amounts, reverse=True)
            for field, col in (("支出", 2), ("净支出", 3)):
                assert g.horizontalHeaderItem(col).text() == field
                order.opts[field].trigger()
                for desc in (True, False):
                    order.directions[desc].trigger()
                    values = [float(g.item(j, col).text().replace(",", "")) for j in range(g.rowCount())]
                    assert values == sorted(values, reverse=desc)
            report += " | gross & net expense sorting"
            w.people = False
            w.go(1)
            sort = w.area.widget().findChild(SortButton)
            sort.opts["金额"].trigger()
            sort.directions[False].trigger()
            g = w.area.widget().findChild(QTableWidget, "ledgerGrid")
            amounts = [float(g.item(j, 6).text().replace(",", "")) for j in range(g.rowCount())]
            assert amounts and amounts == sorted(amounts) and encode(w.d) == snapshot
            report += " | numeric ledger sorting"
            import paymentsortchecks

            report += paymentsortchecks.verify(PaymentSort, app)
            import analysischecks

            report += analysischecks.verify(PartyDialog)
            import batchchecks

            report += batchchecks.verify(PartyDialog)
            import personalchecks

            report += personalchecks.verify()
            import savingschecks

            report += savingschecks.verify()
            import overviewchecks

            report += overviewchecks.verify()
            w.fixed_tab(3)
            app.processEvents()
            assert w.area.widget().findChild(QTableWidget, "futureGrid").rowCount() == 12
            dialog = BalanceDialog(w, w.d, month())
            assert not dialog.grab().isNull() and dialog.data["end"] == assets(w.d)[2]
            (ROOT / "test.log").write_text(
                report
                + " | recipient and category reporting | account locations | holdings | 22 screens | offline importer | encryption | forecasts",
                encoding="utf-8",
            )
        except Exception:
            (ROOT / "test.log").write_text(traceback.format_exc(), encoding="utf-8")
        return
    DB.parent.mkdir(exist_ok=True)
    lock = QLockFile(str(DB.parent / "open.lock"))
    if not lock.tryLock(200):
        message(None, "该账本可能已经打开。请检查现有窗口或将程序解压至可写目录。")
        return
    try:
        d, p = readbook(DB) if DB.exists() else (blank(), "")
        if d is None:
            return
        w = Window(d, p)
        w.show()
        if (
            app.primaryScreen().availableGeometry().height() < 850
            or app.primaryScreen().availableGeometry().width() < 1240
        ):
            w.showMaximized()
        app.exec()
    finally:
        lock.unlock()


if __name__ == "__main__":
    main()
