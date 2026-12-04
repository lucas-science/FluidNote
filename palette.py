import json
import math
import os
import signal
import sys
import time

import dbus
import dbus.bus
from dbus.mainloop.glib import DBusGMainLoop
from PyQt5.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QFontMetrics, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PyQt5.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PyQt5.QtWidgets import (
    QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QShortcut, QSizePolicy, QVBoxLayout, QWidget,
)

MPRIS = "org.mpris.MediaPlayer2."
PLAYER = "org.mpris.MediaPlayer2.Player"
WIDTH = 190
INNER = WIDTH - 24
MARGIN = 14
COMPONENT = "island_palette"
ACTION = "toggle"
DATA_DIR = os.path.expanduser("~/.local/share/island-palette")
TODO_FILE = os.path.join(DATA_DIR, "todos.json")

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


class Mpris:
    def __init__(self):
        self.bus = dbus.SessionBus()
        self.name = None

    def _obj(self, name):
        return self.bus.get_object(name, "/org/mpris/MediaPlayer2")

    def poll(self):
        try:
            names = [n for n in self.bus.list_names() if n.startswith(MPRIS)]
        except dbus.DBusException:
            return None
        statuses = {}
        for n in names:
            try:
                props = dbus.Interface(self._obj(n), "org.freedesktop.DBus.Properties")
                statuses[n] = str(props.Get(PLAYER, "PlaybackStatus"))
            except dbus.DBusException:
                pass
        playing = [n for n, s in statuses.items() if s == "Playing"]
        if playing:
            self.name = self.name if self.name in playing else playing[0]
        elif self.name not in statuses:
            paused = [n for n, s in statuses.items() if s == "Paused"]
            self.name = paused[0] if paused else None
        if not self.name:
            return None
        try:
            props = dbus.Interface(self._obj(self.name), "org.freedesktop.DBus.Properties")
            md = props.Get(PLAYER, "Metadata")
            try:
                pos = int(props.Get(PLAYER, "Position"))
            except dbus.DBusException:
                pos = 0
        except dbus.DBusException:
            return None
        return {
            "status": statuses.get(self.name, "Stopped"),
            "title": str(md.get("xesam:title", "")),
            "artist": ", ".join(str(a) for a in md.get("xesam:artist", [])),
            "art": str(md.get("mpris:artUrl", "")),
            "length": int(md.get("mpris:length", 0)),
            "trackid": md.get("mpris:trackid"),
            "pos": pos,
        }

    def call(self, method, *args):
        if not self.name:
            return
        try:
            getattr(dbus.Interface(self._obj(self.name), PLAYER), method)(*args)
        except dbus.DBusException:
            pass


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
        self.setToolTip("Supprimer")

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
        self.input.setPlaceholderText("Nouvelle tâche")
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

        self.empty = label("Aucune tâche", 13, muted=True)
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
        undo = QPushButton("Annuler")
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

    def rename(self, task, text):
        task["text"] = text
        self.save()
        self.refresh(focus_index=self.items.index(task))

    def remove(self, task):
        index = self.items.index(task)
        self.items.remove(task)
        self.save()
        self.undo.append(task)
        self.toast_text.setText("Supprimée")
        self.toast.show()
        self.toast_timer.start()
        self.refresh(focus_index=index if self.focusWidget() is not self.input else None)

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
        self.mpris = Mpris()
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
        for key, method in (("prev", "Previous"), ("play", "PlayPause"), ("next", "Next")):
            b = QPushButton()
            b.setIcon(media_icon(key))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, m=method: (self.mpris.call(m), QTimer.singleShot(150, self.poll)))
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
        if m and m["length"] and m["trackid"]:
            self.mpris.call("SetPosition", m["trackid"], dbus.Int64(int(frac * m["length"])))
            QTimer.singleShot(150, self.poll)

    def poll(self):
        self.media = self.mpris.poll()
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
            if self.art_url:
                self.net.get(QNetworkRequest(QUrl(self.art_url)))

    def _art(self, reply):
        pix = QPixmap()
        if pix.loadFromData(reply.readAll()):
            self.cover.setPixmap(rounded(pix, 40, 9))
            c = pix.toImage().scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
            h, s, _v, _ = c.getHsvF()
            self.progress.tint = QColor.fromHsvF(max(h, 0), min(1, s * 1.2), 0.9)
            self.progress.update()
        reply.deleteLater()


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


class Palette(QWidget):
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

    def eventFilter(self, obj, e):
        if obj is self.card and e.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self._relayout)
        return False

    def _relayout(self):
        h = self.card.sizeHint().height()
        self.card.resize(WIDTH, h)
        self.extra = int(h * 0.08)
        w = self.PAD + WIDTH + self.GAP
        wh = h + 2 * (self.FLARE + self.extra)
        self.setFixedSize(w, wh)
        self.move(self.geo.right() + 1 - w, self.geo.y() + (self.geo.height() - wh) // 2)
        self._apply()

    def _shape_rect(self):
        travel = WIDTH + self.GAP + self.PAD
        x0 = self.PAD + (1 - self.s) * travel
        h = self.card.height()
        stretch = 0.28 + 0.72 * self.s
        sh = h * max(0.0, stretch)
        cy = self.FLARE + self.extra + h / 2
        return QRectF(x0, cy - sh / 2, WIDTH, sh)

    def _apply(self):
        r = self._shape_rect()
        top = self.FLARE + self.extra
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

    def toggle(self):
        if self.isVisible() and not self.closing:
            self.dismiss()
        else:
            self.present()

    def present(self):
        self.generation += 1
        was_closing = self.closing and self.isVisible()
        self.closing = False
        self.media.poll()
        if not was_closing:
            self.s, self.v = 0.0, 0.0
        self._relayout()
        self.show()
        self.raise_()
        self.activateWindow()
        self.todo.input.setFocus()
        if self.media.media:
            self.media.timer.start()
        self._go(1.0, OPEN_SPRING)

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


class GlobalShortcut:
    def __init__(self, keys, callback):
        self.bus = dbus.bus.BusConnection(dbus.bus.BUS_SESSION, mainloop=DBusGMainLoop())
        accel = dbus.Interface(self.bus.get_object("org.kde.kglobalaccel", "/kglobalaccel"), "org.kde.KGlobalAccel")
        action = [COMPONENT, ACTION, "Island Palette", "Afficher / masquer le panneau"]
        accel.doRegister(action)
        code = QKeySequence(keys)[0]
        accel.setShortcut(action, dbus.Array([dbus.Int32(code)], signature="i"), dbus.UInt32(0x2 | 0x4))
        path = accel.getComponent(COMPONENT)
        self.bus.add_signal_receiver(
            lambda comp, act, _ts: callback() if act == ACTION else None,
            signal_name="globalShortcutPressed", dbus_interface="org.kde.kglobalaccel.Component", path=path,
        )


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    palette = Palette(app.primaryScreen())
    keys = os.environ.get("PALETTE_SHORTCUT", "Shift+Space")
    try:
        palette.shortcut = GlobalShortcut(keys, palette.toggle)
        print(f"Raccourci {keys} enregistré", file=sys.stderr)
    except dbus.DBusException as e:
        print("raccourci global indisponible:", e, file=sys.stderr)
    if "--show" in sys.argv:
        QTimer.singleShot(300, palette.present)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
