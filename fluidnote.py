import json
import math
import os
import signal
import sys
import time

from PyQt5.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QFontMetrics, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PyQt5.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QPushButton, QScrollArea, QShortcut, QSizePolicy, QSystemTrayIcon, QVBoxLayout, QWidget,
)

import system
from tour import AUTOSTART, Tour

WIDTH = 190
INNER = WIDTH - 24
MARGIN = 14
DATA_DIR = system.data_dir()
TODO_FILE = os.path.join(DATA_DIR, "todos.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
NAG_INTERVAL = 3 * 86400


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(settings):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w") as f:
        json.dump(settings, f)

STYLE = """
#card { background: transparent; }
QLabel { color: #ffffff; }
QLabel[muted="true"] { color: #8e8e93; }
QLabel[section="true"] { color: #ffffff; font-size: 17px; font-weight: 700; }
#block, #group { background: #1c1c1e; border-radius: 14px; }
#toast { background: #2c2c2e; border-radius: 12px; }
#addInput { background: transparent; border: none; padding: 8px 0; color: #ffffff; font-size: 14px;
            selection-background-color: #0a84ff; }
#rowEdit { background: transparent; border: none; padding: 0; color: #ffffff; selection-background-color: #0a84ff; }
#rows, #rowsContent { background: transparent; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 4px 1px; }
QScrollBar::handle:vertical { background: #48484a; border-radius: 2px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
QPushButton { background: transparent; border: none; color: #ffffff; padding: 4px 10px; border-radius: 10px; }
QPushButton:hover { background: #2c2c2e; }
#undo { color: #0a84ff; font-size: 13px; font-weight: 600; padding: 4px 10px; }
#undo:hover { background: #3a3a3c; }
QToolTip { background: #2c2c2e; color: #ffffff; border: none; padding: 4px 8px; }
"""


def label(text="", size=13, bold=False, muted=False):
    lab = QLabel(text)
    f = lab.font()
    f.setPixelSize(size)
    f.setBold(bold)
    lab.setFont(f)
    if muted:
        lab.setProperty("muted", True)
    return lab


def section(text):
    lab = QLabel(text)
    lab.setProperty("section", True)
    return lab


def media_icon(kind, size=20):
    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(242, 242, 245))
    c = size / 2

    def tri(x, d, s):
        path = QPainterPath()
        path.moveTo(x, c - s)
        path.lineTo(x + d * s * 1.4, c)
        path.lineTo(x, c + s)
        path.closeSubpath()
        p.drawPath(path)

    if kind == "pause":
        p.drawRoundedRect(QRectF(c - 6, c - 7, 4.5, 14), 1.2, 1.2)
        p.drawRoundedRect(QRectF(c + 1.5, c - 7, 4.5, 14), 1.2, 1.2)
    elif kind == "play":
        tri(c - 4.5, 1, 8)
    elif kind == "next":
        tri(c - 8, 1, 5)
        tri(c - 1, 1, 5)
        p.drawRect(QRectF(c + 6, c - 5, 2, 10))
    else:
        tri(c + 8, -1, 5)
        tri(c + 1, -1, 5)
        p.drawRect(QRectF(c - 8, c - 5, 2, 10))
    p.end()
    return QIcon(pix)


def rounded(pix, size, radius):
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    p.setClipPath(path)
    if pix and not pix.isNull():
        p.drawPixmap(0, 0, pix.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
    else:
        p.fillRect(0, 0, size, size, QColor(45, 45, 50))
    p.end()
    return out


ACCENT = QColor(10, 132, 255)
LABEL = QColor(255, 255, 255)
SECONDARY = QColor(142, 142, 147)
TERTIARY = QColor(99, 99, 102)
SEPARATOR = QColor(56, 56, 58)
DESTRUCTIVE = QColor(255, 69, 58)
ROW_TEXT_WIDTH = INNER - 8 - 22 - 16 - 20 - 6


class CheckCircle(QWidget):
    clicked = pyqtSignal()

    def __init__(self, checked):
        super().__init__()
        self.checked = checked
        self.hover = False
        self.setFixedSize(22, 22)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1.5, 1.5, 19, 19)
        if self.checked:
            p.setPen(Qt.NoPen)
            p.setBrush(ACCENT)
            p.drawEllipse(r)
            pen = QPen(LABEL, 2)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(6.5, 11.2)
            path.lineTo(9.6, 14.2)
            path.lineTo(15.5, 7.8)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        else:
            p.setPen(QPen(SECONDARY if self.hover else TERTIARY, 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r)

    def enterEvent(self, _):
        self.hover = True
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.pos()):
            self.clicked.emit()


class DeleteButton(QWidget):
    clicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.hover = False
        self.shown = False
        self.setFixedSize(20, 22)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Delete")

    def set_shown(self, shown):
        if shown != self.shown:
            self.shown = shown
            self.update()

    def paintEvent(self, _):
        if not self.shown:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(DESTRUCTIVE if self.hover else QColor(72, 72, 74))
        p.drawEllipse(QRectF(1, 2, 18, 18))
        pen = QPen(LABEL if self.hover else QColor(174, 174, 178), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(7, 8), QPointF(13, 14))
        p.drawLine(QPointF(13, 8), QPointF(7, 14))

    def enterEvent(self, _):
        self.hover = True
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.shown and self.rect().contains(e.pos()):
            self.clicked.emit()


class TaskRow(QWidget):
    toggled = pyqtSignal()
    deleted = pyqtSignal()
    renamed = pyqtSignal(str)
    step = pyqtSignal(int)

    def __init__(self, task, last):
        super().__init__()
        self.task = task
        self.last = last
        self.hover = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 10, 6, 10)
        lay.setSpacing(8)
        self.check = CheckCircle(task["done"])
        self.check.clicked.connect(self.toggled)
        lay.addWidget(self.check, 0, Qt.AlignTop)

        self.text = QLabel(task["text"])
        self.text.setWordWrap(True)
        self.text.setFixedWidth(ROW_TEXT_WIDTH)
        f = self.text.font()
        f.setPixelSize(14)
        f.setStrikeOut(task["done"])
        self.text.setFont(f)
        self.text.setStyleSheet(f"color: {(TERTIARY if task['done'] else LABEL).name()};")
        self.edit = QLineEdit(task["text"])
        self.edit.setObjectName("rowEdit")
        self.edit.setFont(f)
        self.edit.hide()
        self.edit.installEventFilter(self)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.edit, 1)

        self.delete = DeleteButton()
        self.delete.clicked.connect(self.deleted)
        lay.addWidget(self.delete, 0, Qt.AlignTop)
        self.setFixedHeight(max(44, self.text.heightForWidth(ROW_TEXT_WIDTH) + 22))

    def _sync(self):
        self.delete.set_shown(self.hover or self.hasFocus() or self.edit.hasFocus())
        self.update()

    def event(self, e):
        if e.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.hover = e.type() == QEvent.HoverEnter
            self._sync()
        elif e.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self._sync()
        return super().event(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bg = QColor(44, 44, 46) if (self.hasFocus() or self.edit.hasFocus()) else (QColor(36, 36, 38) if self.hover else None)
        if bg:
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 3, -4, -3), 9, 9)
        if not self.last:
            p.setPen(QPen(SEPARATOR, 1))
            p.drawLine(38, self.height() - 1, self.width(), self.height() - 1)

    def start_edit(self):
        self.text.hide()
        self.edit.setText(self.task["text"])
        self.edit.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def _finish_edit(self, commit):
        if not self.edit.isVisible():
            return
        self.edit.hide()
        self.text.show()
        self.setFocus()
        text = self.edit.text().strip()
        if commit and text and text != self.task["text"]:
            self.renamed.emit(text)

    def eventFilter(self, obj, e):
        if obj is self.edit:
            if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
                self._finish_edit(e.key() != Qt.Key_Escape)
                return True
            if e.type() == QEvent.FocusOut:
                self._finish_edit(True)
            if e.type() in (QEvent.FocusIn, QEvent.FocusOut):
                self._sync()
        return False

    def mouseDoubleClickEvent(self, _):
        self.start_edit()

    def mousePressEvent(self, _):
        self.setFocus()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Space:
            self.toggled.emit()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.deleted.emit()
        elif k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_F2):
            self.start_edit()
        elif k in (Qt.Key_Up, Qt.Key_Down):
            self.step.emit(-1 if k == Qt.Key_Up else 1)
        else:
            super().keyPressEvent(e)


class AddIcon(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(22, 22)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT)
        p.drawEllipse(QRectF(1.5, 1.5, 19, 19))
        pen = QPen(LABEL, 2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(11, 6.5), QPointF(11, 15.5))
        p.drawLine(QPointF(6.5, 11), QPointF(15.5, 11))


class TodoList(QWidget):
    MAX_LIST_HEIGHT = 6 * 44
    activity = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.items = self._load()
        self.rows = []
        self.undo = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setContentsMargins(4, 0, 4, 0)
        head.addWidget(section("To-do"))
        head.addStretch()
        lay.addLayout(head)

        group = QFrame()
        group.setObjectName("group")
        g = QVBoxLayout(group)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)

        add = QWidget()
        a = QHBoxLayout(add)
        a.setContentsMargins(8, 6, 8, 6)
        a.setSpacing(8)
        a.addWidget(AddIcon())
        self.input = QLineEdit()
        self.input.setObjectName("addInput")
        self.input.setPlaceholderText("New task")
        self.input.returnPressed.connect(self.add)
        self.input.installEventFilter(self)
        a.addWidget(self.input, 1)
        g.addWidget(add)

        self.sep = QFrame()
        self.sep.setFixedHeight(1)
        self.sep.setStyleSheet(f"background: {SEPARATOR.name()}; margin-left: 38px;")
        g.addWidget(self.sep)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("rows")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName("rowsContent")
        self.list = QVBoxLayout(self.content)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.scroll.setWidget(self.content)
        g.addWidget(self.scroll)

        self.empty = label("No tasks", 13, muted=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setFixedHeight(48)
        g.addWidget(self.empty)
        lay.addWidget(group)

        self.toast = QFrame()
        self.toast.setObjectName("toast")
        t = QHBoxLayout(self.toast)
        t.setContentsMargins(10, 6, 4, 6)
        self.toast_text = label(size=12, muted=True)
        self.toast_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        t.addWidget(self.toast_text, 1)
        undo = QPushButton("Undo")
        undo.setObjectName("undo")
        undo.setCursor(Qt.PointingHandCursor)
        undo.setFocusPolicy(Qt.NoFocus)
        undo.setToolTip("Ctrl+Z")
        undo.clicked.connect(self.restore)
        t.addWidget(undo)
        QShortcut(QKeySequence.Undo, self, activated=self.restore, context=Qt.WindowShortcut)
        self.toast.hide()
        lay.addWidget(self.toast)
        self.toast_timer = QTimer(self, singleShot=True, interval=5000, timeout=self._hide_toast)
        self.resort_timer = QTimer(self, singleShot=True, interval=550, timeout=self.refresh)

        self.refresh()

    def _load(self):
        try:
            with open(TODO_FILE) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def save(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = TODO_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, TODO_FILE)

    def refresh(self, focus_index=None):
        focused = next((r.task for r in self.rows if r.hasFocus()), None)
        self.items.sort(key=lambda t: (t["done"], -t["created"] if not t["done"] else t.get("done_at", 0)))
        if focus_index is None and focused is not None and focused in self.items:
            focus_index = self.items.index(focused)
        for r in self.rows:
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for i, task in enumerate(self.items):
            row = TaskRow(task, i == len(self.items) - 1)
            row.toggled.connect(lambda t=task: self.toggle(t))
            row.deleted.connect(lambda t=task: self.remove(t))
            row.renamed.connect(lambda text, t=task: self.rename(t, text))
            row.step.connect(lambda d, i=i: self.focus_row(i + d))
            self.list.addWidget(row)
            self.rows.append(row)
        has = bool(self.rows)
        self.scroll.setVisible(has)
        self.sep.setVisible(True)
        self.empty.setVisible(not has)
        self.scroll.setFixedHeight(min(sum(r.height() for r in self.rows), self.MAX_LIST_HEIGHT))
        if focus_index is not None:
            self.focus_row(min(focus_index, len(self.rows) - 1))

    def focus_row(self, i):
        if i < 0 or not self.rows:
            self.input.setFocus()
            return
        if i < len(self.rows):
            self.rows[i].setFocus()
            self.scroll.ensureWidgetVisible(self.rows[i])

    def add(self):
        text = self.input.text().strip()
        if not text:
            return
        self.items.append({"text": text, "done": False, "created": time.time()})
        self.input.clear()
        self.save()
        self.refresh()
        self.activity.emit("added")

    def toggle(self, task):
        task["done"] = not task["done"]
        task["done_at"] = time.time()
        self.save()
        for r in self.rows:
            if r.task is task:
                r.check.checked = task["done"]
                r.check.update()
                f = r.text.font()
                f.setStrikeOut(task["done"])
                r.text.setFont(f)
                r.text.setStyleSheet(f"color: {(TERTIARY if task['done'] else LABEL).name()};")
        self.resort_timer.start()
        self.activity.emit("done" if task["done"] else "undone")

    def rename(self, task, text):
        task["text"] = text
        self.save()
        self.refresh(focus_index=self.items.index(task))

    def remove(self, task):
        index = self.items.index(task)
        self.items.remove(task)
        self.save()
        self.undo.append(task)
        self.toast_text.setText("Deleted")
        self.toast.show()
        self.toast_timer.start()
        self.refresh(focus_index=index if self.focusWidget() is not self.input else None)
        self.activity.emit("deleted")

    def restore(self):
        if not self.undo:
            return False
        task = self.undo.pop()
        self.items.append(task)
        self.save()
        self.refresh(focus_index=None)
        self._hide_toast()
        if self.window().isVisible():
            self.focus_row(self.items.index(task))
        self.activity.emit("restored")
        return True

    def _hide_toast(self):
        self.toast.hide()

    def eventFilter(self, obj, e):
        if obj is self.input and e.type() == QEvent.ShortcutOverride and e.matches(QKeySequence.Undo):
            if not self.input.isUndoAvailable() and self.undo:
                e.accept()
                return True
        if obj is self.input and e.type() == QEvent.KeyPress and e.matches(QKeySequence.Undo):
            if not self.input.isUndoAvailable() and self.restore():
                return True
        if obj is self.input and e.type() == QEvent.KeyPress and e.key() == Qt.Key_Down and self.rows:
            self.focus_row(0)
            return True
        return False


def fmt_time(us):
    s = max(0, int(us // 1_000_000))
    return f"{s // 60}:{s % 60:02d}"


class Progress(QWidget):
    def __init__(self, on_seek):
        super().__init__()
        self.on_seek = on_seek
        self.frac = 0.0
        self.left = self.right = ""
        self.tint = QColor(242, 242, 245)
        self.setFixedHeight(30)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        bar = QRectF(0, 6, w, 5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(55, 55, 62))
        p.drawRoundedRect(bar, 2.5, 2.5)
        p.setBrush(self.tint)
        p.drawRoundedRect(QRectF(0, 6, w * self.frac, 5), 2.5, 2.5)
        p.setPen(QColor(142, 142, 149))
        f = p.font()
        f.setPixelSize(10)
        p.setFont(f)
        p.drawText(QRectF(0, 14, w / 2, 16), Qt.AlignLeft | Qt.AlignVCenter, self.left)
        p.drawText(QRectF(w / 2, 14, w / 2, 16), Qt.AlignRight | Qt.AlignVCenter, self.right)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.width():
            self.on_seek(max(0.0, min(1.0, e.x() / self.width())))


class MediaBlock(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("block")
        self.player = system.media_player()
        self.media = None
        self.art_url = None
        self.pos_base = (0, time.monotonic())
        self.net = QNetworkAccessManager(self)
        self.net.finished.connect(self._art)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 6)
        outer.setSpacing(6)
        lay = QHBoxLayout()
        lay.setSpacing(8)
        outer.addLayout(lay)
        controls = QHBoxLayout()
        controls.setSpacing(4)
        outer.addLayout(controls)
        self.progress = Progress(self._seek)
        outer.addWidget(self.progress)
        self.timer = QTimer(self, interval=250, timeout=self._update_progress)
        self.cover = QLabel()
        self.cover.setFixedSize(40, 40)
        self.cover.setPixmap(rounded(None, 40, 9))
        lay.addWidget(self.cover)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        self.title = label(size=13, bold=True)
        self.artist = label(size=12, muted=True)
        for lab in (self.title, self.artist):
            lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        txt.addWidget(self.title)
        txt.addWidget(self.artist)
        lay.addLayout(txt, 1)
        self.btns = {}
        controls.addStretch()
        for key, action in (("prev", "previous"), ("play", "toggle"), ("next", "next")):
            b = QPushButton()
            b.setIcon(media_icon(key))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, a=action: (self.player.command(a), QTimer.singleShot(250, self.poll)))
            controls.addWidget(b)
            self.btns[key] = b
        controls.addStretch()

    def position(self):
        pos, t0 = self.pos_base
        m = self.media
        if m and m["status"] == "Playing":
            pos += (time.monotonic() - t0) * 1_000_000
        return min(pos, m["length"]) if m and m["length"] else pos

    def _update_progress(self):
        m = self.media
        if not m:
            return
        pos = self.position()
        self.progress.frac = pos / m["length"] if m["length"] else 0.0
        self.progress.left = fmt_time(pos)
        self.progress.right = "-" + fmt_time(m["length"] - pos) if m["length"] else ""
        self.progress.update()

    def _seek(self, frac):
        m = self.media
        if m and m["length"]:
            self.player.command("seek", int(frac * m["length"]))
            QTimer.singleShot(250, self.poll)

    def poll(self):
        self.media = self.player.poll()
        self.setVisible(bool(self.media))
        if not self.media:
            self.timer.stop()
            return
        m = self.media
        self.pos_base = (m["pos"], time.monotonic())
        self._update_progress()
        if self.window().isVisible() and not self.timer.isActive():
            self.timer.start()
        for lab, text in ((self.title, m["title"]), (self.artist, m["artist"])):
            lab.setText(QFontMetrics(lab.font()).elidedText(text, Qt.ElideRight, max(lab.width(), 60)))
        self.btns["play"].setIcon(media_icon("pause" if m["status"] == "Playing" else "play"))
        if m["art"] != self.art_url:
            self.art_url = m["art"]
            if m.get("art_data"):
                self._set_art(m["art_data"])
            elif self.art_url.startswith(("http", "file")):
                self.net.get(QNetworkRequest(QUrl(self.art_url)))

    def _art(self, reply):
        self._set_art(reply.readAll())
        reply.deleteLater()

    def _set_art(self, data):
        pix = QPixmap()
        if pix.loadFromData(data):
            self.cover.setPixmap(rounded(pix, 40, 9))
            c = pix.toImage().scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
            h, s, _v, _ = c.getHsvF()
            self.progress.tint = QColor.fromHsvF(max(h, 0), min(1, s * 1.2), 0.9)
            self.progress.update()


class Spring:
    def __init__(self, response, damping):
        self.k = (2 * math.pi / response) ** 2
        self.c = 4 * math.pi * damping / response

    def step(self, x, v, target, dt):
        while dt > 0:
            h = min(dt, 0.001)
            v += (-self.k * (x - target) - self.c * v) * h
            x += v * h
            dt -= h
        return x, v


OPEN_SPRING = Spring(response=0.38, damping=0.72)
CLOSE_SPRING = Spring(response=0.24, damping=0.95)

AXO = [
    ".d.d..........d.d.", "..dd.pppppppp.dd..", "ddd.pppppppppp.ddd", "...pppppppppppp...",
    "dd.pwkppppppwkp.dd", "...pkkppppppkkp...", "dd.pcpppmmpppcp.dd", "....pppppppppp....",
    "....ppbbbbbbpp....", "...ppbbbbbbbbpp...", "...p.pbbbbbbp.p...", "....pppppppppp....",
    ".....pp....pp.....", ".....dd....dd.....",
]
AXO_COLORS = {k: QColor(v) for k, v in {
    "p": "#F7A8C4", "d": "#D9537F", "k": "#2B1B24", "w": "#FFFFFF", "c": "#FF6F91", "m": "#8A2E4F",
    "b": "#FCD9E5", "g": "#3A3A3C", "h": "#0A84FF", "l": "#C7C7CC", "n": "#0A84FF", "q": "#FF5C8A",
    "e": "#34C759", "y": "#5E5CE6", "z": "#8E8E93", "W": "#FFFFFF",
}.items()}
HEART = ["c.c", "ccc", ".c."]
NOTE_BLUE = [".nn", ".n.", ".n.", "nn.", "nn."]
NOTE_PINK = [".qq", ".q.", ".q.", "qq.", "qq."]
CODE = ["..e...e.e..", ".e....e..e.", "e....e....e", ".e..e....e.", "..e.e...e.."]
ZZZ = ["zzzz", "..z.", ".z..", "zzzz"]
GILLS = (
    [(0, 1), (0, 3), (1, 2), (1, 3), (2, 0), (2, 1), (2, 2), (4, 0), (4, 1), (6, 0), (6, 1)],
    [(0, 0), (0, 2), (1, 1), (1, 2), (2, 1), (2, 2), (4, 0), (4, 1), (6, 1)],
)
CODE_APPS = (
    "code", "vscodium", "cursor", "jetbrains", "kate", "konsole", "kitty", "alacritty", "terminal", "terminator",
    "xterm", "wezterm", "zed", "sublime", "emacs", "nvim", "claude", "yakuake", "tilix", "ghostty",
)


def fade_curve(p):
    return 1.0 if p < 0.65 else max(0.0, (1 - p) / 0.35)


class Axo:
    PX = 3
    HEIGHT_ABOVE = 24 * 3

    def __init__(self):
        self.poked = -10.0

    @staticmethod
    def _gills(g, frame):
        for r in range(7):
            for c in range(18):
                if g[r][c] == "d":
                    g[r][c] = "."
        for r, c in GILLS[frame]:
            g[r][c] = "d"
            g[r][17 - c] = "d"

    @staticmethod
    def _legs(g, frame):
        g[12] = list(".....pp....pp.....")
        g[13] = ["."] * 18
        for c in ([4, 5, 11, 12] if frame else [5, 6, 12, 13]):
            g[13][c] = "d"

    @staticmethod
    def _close_eyes(g):
        for c in (4, 5, 12, 13):
            g[4][c] = "p"

    @staticmethod
    def _headphones(g):
        for c in range(4, 14):
            g[0][c] = "g"
        for r, c in ((1, 3), (1, 14), (2, 3), (2, 14)):
            g[r][c] = "g"
        for r in (3, 4, 5):
            g[r][2] = "h"
            g[r][15] = "h"

    def paint(self, p, ox, oy, t, pose, phones, alpha, decor=True):
        g = [list(row) for row in AXO]
        blink = (t % 3.4) < 0.14
        hdx, dy, extras = 0, 0, []

        if pose == "music":
            self._gills(g, int(t * 4) % 2)
            self._legs(g, int(t * 4) % 2)
            self._close_eyes(g)
            self._headphones(g)
            hdx = (0, 1, 0, -1)[int(t / 0.25) % 4]
            dy = -1 if int(t / 0.25) % 2 else 0
            for off, col, note in ((0, 16, NOTE_BLUE), (0.33, -2, NOTE_PINK), (0.66, 15, NOTE_PINK)):
                q = (t / 1.8 + off) % 1
                extras.append((note, 1 - int(q * 12), col + round(math.sin(q * 6 + off * 9) * 1.5), fade_curve(q)))
        elif pose == "code":
            self._gills(g, int(t * 2) % 2)
            self._legs(g, 0)
            if blink:
                self._close_eyes(g)
            else:
                for c in (4, 5, 12, 13):
                    g[4][c] = "p"
            for r in range(8, 12):
                for c in range(5, 13):
                    g[r][c] = "l"
            g[9][8] = "z"
            g[9][9] = "z" if int(t * 2) % 2 else "W"
            tap = int(t * 8) % 2
            g[10][3] = "p" if tap else "."
            g[10][14] = "." if tap else "p"
            if phones:
                self._headphones(g)
            dy = 0 if (t % 2.2) < 1.1 else -1
            shown = min(11, int((t % 3) / 1.6 * 11))
            extras.append(([row[:shown] for row in CODE], -8, 11, 1.0))
            if shown < 11 or int(t * 3) % 2:
                extras.append((["e"], -4, 11 + shown, 1.0))
        elif pose == "night":
            self._gills(g, int(t * 1.2) % 2)
            self._legs(g, 0)
            self._close_eyes(g)
            g[6][9] = "p"
            for c in range(5, 13):
                g[0][c] = "w"
            dy = 0 if (t % 3) < 1.5 else -1
            sway = int(t * 1.2) % 2
            extras.append((["......yyyyyy", ".......yyyyy", ".........yyyy", "...........yyy"], -4 + dy, 0, 1.0))
            extras.append(((["ww", "ww"] if sway else [".ww", ".ww"]), -6 + dy, 14, 1.0))
            for off in (0, 1 / 3, 2 / 3):
                q = (t / 3.3 + off) % 1
                extras.append((ZZZ, -4 - int(q * 8), 16 + int(q * 3), fade_curve(q) * 0.9))
        else:
            self._gills(g, int(t * 2.5) % 2)
            self._legs(g, int(t * 1.6) % 2)
            if blink:
                self._close_eyes(g)
            dy = 0 if (t % 1.8) < 0.9 else -1
            q = (t % 2.6) / 2.6
            extras.append((HEART, -3 - int(q * 7), 15 + round(math.sin(t * 3)), fade_curve(q)))

        if t - self.poked < 0.35:
            dy -= 2 if t - self.poked < 0.2 else 1
            for c in (4, 5, 12, 13):
                g[4][c] = "p"
                g[5][c] = "p"
            for r, c in ((5, 4), (4, 5), (5, 6), (5, 11), (4, 12), (5, 13)):
                g[r][c] = "k"

        px = self.PX
        p.save()
        p.setPen(Qt.NoPen)

        def cell(x, y, ch, a):
            color = AXO_COLORS.get(ch)
            if color is not None:
                p.setOpacity(alpha * a)
                p.fillRect(QRectF(ox + x * px, oy + y * px, px, px), color)

        for r in range(14):
            hx = hdx if r <= 7 else 0
            yy = dy if r < 12 else 0
            for c in range(18):
                if g[r][c] != ".":
                    cell(c + hx, r + yy, g[r][c], 1.0)
        if dy < 0:
            for rr in range(12 + dy, 12):
                for c in range(18):
                    if g[11][c] != ".":
                        cell(c, rr, g[11][c], 1.0)
        for rows, r0, c0, a in (extras if decor else []):
            for r, row in enumerate(rows):
                for c, ch in enumerate(row):
                    if ch != ".":
                        cell(c0 + c, r0 + r, ch, a)
        p.restore()


class Palette(QWidget):
    opened = pyqtSignal()
    PAD = 18
    GAP = 14
    FLARE = 42
    RADIUS = 22

    def __init__(self, screen):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.geo = screen.availableGeometry()
        self.closing = False
        self.generation = 0
        self.s = 0.0
        self.v = 0.0
        self.target = 0.0
        self.spring = OPEN_SPRING
        self.last = 0.0
        self.axo = Axo()
        self.pose = "idle"
        self.phones = False
        self.active_cls = ""
        self.anim_timer = QTimer(self, interval=33, timeout=self.update)

        self.card = QFrame(self)
        self.card.setObjectName("card")
        self.card.setFixedWidth(WIDTH)
        self.card.installEventFilter(self)
        self.fade = QGraphicsOpacityEffect(self.card)
        self.card.setGraphicsEffect(self.fade)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(12, 14, 12, 12)
        lay.setSpacing(12)
        self.media = MediaBlock()
        lay.addWidget(self.media)
        self.todo = TodoList()
        lay.addWidget(self.todo)

        self.ticker = QTimer(self, interval=7, timeout=self._step)
        self.ticker.setTimerType(Qt.PreciseTimer)
        QTimer(self, interval=1000, timeout=self._tick).start()
        self._relayout()

    def _tick(self):
        if self.isVisible():
            self.media.poll()
            self._update_pose()

    def _update_pose(self):
        music = bool(self.media.media) and self.media.media["status"] == "Playing"
        hour = int(time.strftime("%H"))
        self.phones = music
        if any(app in self.active_cls for app in CODE_APPS):
            self.pose = "code"
        elif music:
            self.pose = "music"
        elif hour >= 23 or hour < 6:
            self.pose = "night"
        else:
            self.pose = "idle"

    def eventFilter(self, obj, e):
        if obj is self.card and e.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self._relayout)
        return False

    def _relayout(self):
        h = self.card.sizeHint().height()
        self.card.resize(WIDTH, h)
        self.extra = int(h * 0.08)
        self.bottom = self.FLARE + self.extra
        self.top = max(self.bottom, Axo.HEIGHT_ABOVE + 8)
        w = self.PAD + WIDTH + self.GAP
        wh = h + self.top + self.bottom
        self.setFixedSize(w, wh)
        self.move(self.geo.right() + 1 - w, self.geo.y() + (self.geo.height() - h) // 2 - self.top)
        self._apply()

    def _shape_rect(self):
        travel = WIDTH + self.GAP + self.PAD
        x0 = self.PAD + (1 - self.s) * travel
        h = self.card.height()
        stretch = 0.28 + 0.72 * self.s
        sh = h * max(0.0, stretch)
        cy = self.top + h / 2
        return QRectF(x0, cy - sh / 2, WIDTH, sh)

    def _apply(self):
        r = self._shape_rect()
        top = self.top
        self.card.move(int(round(r.x())), top)
        self.card.setMask(QRegion(0, int(r.y() - top), WIDTH, int(r.height()) + 1))
        self.fade.setOpacity(max(0.0, min(1.0, (self.s - 0.4) / 0.45)))
        self.update()

    def _step(self):
        now = time.monotonic()
        dt = min(now - self.last, 0.05)
        self.last = now
        self.s, self.v = self.spring.step(self.s, self.v, self.target, dt)
        if (abs(self.s - self.target) < 0.0008 and abs(self.v) < 0.01) or (self.closing and self.s < 0.02):
            self.s, self.v = self.target, 0.0
            self.ticker.stop()
            if self.closing:
                self.hide()
                self.media.timer.stop()
                self.anim_timer.stop()
                self.closing = False
        self._apply()

    def _go(self, target, spring):
        self.target = target
        self.spring = spring
        self.last = time.monotonic()
        if not self.ticker.isActive():
            self.ticker.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self._shape_rect()
        x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
        edge = self.width()
        r = min(self.RADIUS, rect.height() / 2)
        g = edge - x1
        attach = self.FLARE * 0.8 * min(1.0, max(0.0, self.s))
        stretch = max(-0.6, min(1.2, self.v * 0.09))
        f = max(0.0, attach * (1 + stretch))

        path = QPainterPath()
        path.moveTo(x0 + r, y0)
        if g > 0:
            path.lineTo(x1 - r, y0)
            path.cubicTo(x1 + g * 0.35, y0, edge, y0 - f * 0.25, edge, y0 - f)
            path.lineTo(edge, y1 + f)
            path.cubicTo(edge, y1 + f * 0.25, x1 + g * 0.35, y1, x1 - r, y1)
        else:
            path.lineTo(x1, y0)
            path.lineTo(x1, y1)
        path.lineTo(x0 + r, y1)
        path.arcTo(QRectF(x0, y1 - 2 * r, 2 * r, 2 * r), 270, -90)
        path.lineTo(x0, y0 + r)
        path.arcTo(QRectF(x0, y0, 2 * r, 2 * r), 180, -90)
        path.closeSubpath()

        p.setPen(QPen(QColor(44, 44, 46), 1))
        p.setBrush(QColor(0, 0, 0))
        p.drawPath(path)

        ox, oy = self._axo_origin(rect)
        alpha = max(0.0, min(1.0, (self.s - 0.5) / 0.4))
        if alpha > 0:
            p.setRenderHint(QPainter.Antialiasing, False)
            self.axo.paint(p, ox, oy, time.monotonic(), self.pose, self.phones, alpha)

    def _axo_origin(self, rect):
        return round(rect.left() + 18), round(rect.top() - 12 * Axo.PX)

    def mousePressEvent(self, e):
        ox, oy = self._axo_origin(self._shape_rect())
        if QRectF(ox, oy - 4 * Axo.PX, 18 * Axo.PX, 18 * Axo.PX).contains(e.pos()):
            self.axo.poked = time.monotonic()
        super().mousePressEvent(e)

    def toggle(self):
        if self.isVisible() and not self.closing:
            self.dismiss()
        else:
            self.present()

    def present(self):
        self.generation += 1
        was_closing = self.closing and self.isVisible()
        self.closing = False
        if not was_closing:
            self.active_cls = system.active_app()
        self.media.poll()
        self._update_pose()
        if not was_closing:
            self.s, self.v = 0.0, 0.0
        self._relayout()
        self.show()
        self.raise_()
        self.activateWindow()
        system.bring_to_front(self)
        self.todo.input.setFocus()
        if self.media.media:
            self.media.timer.start()
        self.anim_timer.start()
        self._go(1.0, OPEN_SPRING)
        self.opened.emit()

    def dismiss(self):
        if not self.isVisible() or self.closing:
            return
        self.closing = True
        self._go(0.0, CLOSE_SPRING)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow() and self.isVisible() and not self.closing:
            gen = self.generation
            QTimer.singleShot(120, lambda: None if self.isActiveWindow() or gen != self.generation else self.dismiss())
        super().changeEvent(e)


def axo_icon():
    icon = QIcon()
    for size in (16, 22, 32, 48, 64, 128, 256):
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        axo = Axo()
        axo.PX = max(1, size // 18)
        p = QPainter(img)
        axo.paint(p, (size - 18 * axo.PX) // 2, (size - 14 * axo.PX) // 2, 0.5, "idle", False, 1.0, decor=False)
        p.end()
        icon.addPixmap(QPixmap.fromImage(img))
    return icon


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setApplicationName("FluidNote")
    app.setQuitOnLastWindowClosed(False)
    server_name = "fluidnote-" + (os.environ.get("USER") or os.environ.get("USERNAME") or "user")
    probe = QLocalSocket()
    probe.connectToServer(server_name)
    if probe.waitForConnected(300):
        probe.write(b"toggle")
        probe.waitForBytesWritten(300)
        return
    system.setup_app()
    icon = axo_icon()
    app.setWindowIcon(icon)
    palette = Palette(app.primaryScreen())

    server = QLocalServer(app)
    QLocalServer.removeServer(server_name)
    server.listen(server_name)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), palette.toggle()))

    keys = os.environ.get("PALETTE_SHORTCUT")
    try:
        palette.hotkey = system.Hotkey(keys or system.DEFAULT_SHORTCUT, None if keys else "Ctrl+Alt+N")
        palette.hotkey.pressed.connect(palette.toggle)
        hint = palette.hotkey.keys
        print(f"Shortcut {hint} registered ({palette.hotkey.backend})", file=sys.stderr)
    except Exception as e:
        print("global shortcut unavailable:", e, file=sys.stderr)
        hint = "no shortcut"

    settings = load_settings()
    palette.tour = None

    def tour_done():
        settings["toured"] = True
        save_settings(settings)
        palette.tour = None

    def start_tour(step=0, solo=False):
        if palette.tour:
            palette.tour.raise_()
            return
        palette.tour = Tour(palette, Axo(), hint, step, solo)
        palette.tour.setAttribute(Qt.WA_DeleteOnClose)
        palette.tour.finished.connect(tour_done)
        palette.tour.show()

    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip(f"FluidNote ({hint})")
    menu = QMenu()
    menu.addAction(f"Show FluidNote\t{hint}", palette.present)
    menu.addAction("Take the tour", start_tour)
    menu.addSeparator()
    login = menu.addAction("Start at login")
    login.setCheckable(True)
    login.toggled.connect(lambda on: on != system.autostart_enabled() and system.set_autostart(on))
    menu.aboutToShow.connect(lambda: login.setChecked(system.autostart_enabled()))
    menu.addSeparator()
    menu.addAction("Quit", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: palette.toggle() if reason == QSystemTrayIcon.Trigger else None)
    tray.messageClicked.connect(lambda: start_tour(AUTOSTART, True))
    tray.show()
    palette.tray = tray

    if "--tour" in sys.argv or not settings.get("toured"):
        QTimer.singleShot(600, start_tour)
    elif not system.autostart_enabled() and time.time() - settings.get("nagged", 0) > NAG_INTERVAL:
        settings["nagged"] = time.time()
        save_settings(settings)
        QTimer.singleShot(4000, lambda: tray.showMessage(
            "Axo falls asleep at every reboot",
            "FluidNote doesn't start with your computer yet. Click here to fix it in one second.", icon, 10000))
    if "--show" in sys.argv:
        QTimer.singleShot(300, palette.present)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
