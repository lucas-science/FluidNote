import math
import random
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

import system

W, H = 480, 310
PX = 6
XP_PER_QUEST = 20
CONFETTI = [QColor(c) for c in ("#F7A8C4", "#0A84FF", "#34C759", "#5E5CE6", "#FFD60A", "#FF6F91")]
GOLD = QColor("#FFD60A")
ACCENT = QColor(10, 132, 255)

STYLE = """
QPushButton { background: #2c2c2e; color: #ffffff; border: none; border-radius: 13px; padding: 8px 16px;
              font-size: 13px; font-weight: 600; }
QPushButton:hover { background: #3a3a3c; }
QPushButton#primary { background: #0a84ff; }
QPushButton#primary:hover { background: #409cff; }
QPushButton#ghost { background: transparent; color: #8e8e93; font-weight: 500; padding: 8px 6px; }
QPushButton#ghost:hover { color: #ffffff; }
"""

STEPS = ["hello", "open", "add", "check", "undo", "music", "autostart", "done"]
QUESTS = STEPS[1:-1]
AUTOSTART = STEPS.index("autostart")

TEXT = {
    "hello": "Hi, I'm Axo! I live in your FluidNote panel. Poke me to start the tour.",
    "open": "Quest 1: press {hint} from anywhere. I'll slide out of the right edge of your screen.",
    "open_help": "Can't find the keys? No worries, I can open it for you this time.",
    "add": "We're in! Type something you have to do in “New task” and press Enter.",
    "check": "Got it. Now tick it off with the little circle. Satisfying, right?",
    "undo": "Oops-proof mode: delete a task with ×, then press Ctrl+Z to bring it back.",
    "music": "Play a song anywhere and its controls show up above your list. I even put my headphones on.",
    "autostart": "Last quest, the most important one: when your PC restarts, I fall asleep and {hint} stops working. Let me wake up with your computer?",
    "autostart_skip": "Leaving already? One thing before you go: when your PC restarts, I fall asleep and {hint} stops working. Let me wake up with your computer?",
    "autostart_sure": "Really? You'd have to launch me by hand after every reboot, and you'll forget. I'll be quick and quiet, promise.",
    "autostart_yes": "Yay! I'll be there every time you turn on your computer.",
    "done": "Quest complete! {xp} XP. Press {hint} whenever you need me. See you soon!",
}


class Tour(QWidget):
    finished = pyqtSignal()

    def __init__(self, panel, axo, hint, start=0, solo=False):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self.setFixedSize(W, H)
        self.panel, self.axo, self.hint, self.solo = panel, axo, hint, solo
        self.axo.PX = PX
        self.xp = 0
        self.done = set()
        self.step = -1
        self.completed = False
        self.pose = "idle"
        self.text = ""
        self.typed_at = 0.0
        self.particles = []
        self.floaters = []
        self.drag = None
        self.last = time.monotonic()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 0, 30, 26)
        lay.addStretch()
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        lay.addLayout(self.buttons)

        self.ticker = QTimer(self, interval=16, timeout=self._tick)
        self.ticker.start()
        self.help_timer = QTimer(self, singleShot=True, interval=7000, timeout=self._open_help)
        self.music_timer = QTimer(self, interval=800, timeout=self._check_music)

        panel.opened.connect(self._opened)
        panel.todo.activity.connect(self._activity)

        geo = QApplication.primaryScreen().availableGeometry()
        self.move(geo.center().x() - W // 2 - 110, geo.center().y() - H // 2)
        self.go(start)

    def _say(self, key, pose=None):
        self.text = TEXT[key].format(hint=self.hint, xp=self.xp)
        self.typed_at = time.monotonic()
        if pose:
            self.pose = pose

    def _set_buttons(self, *specs):
        while self.buttons.count():
            item = self.buttons.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.deleteLater()
        for label, kind, slot in specs:
            if label is None:
                self.buttons.addStretch()
                continue
            b = QPushButton(label)
            b.setObjectName(kind)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(slot)
            self.buttons.addWidget(b)

    def go(self, i):
        if i == AUTOSTART and system.autostart_enabled() and not self.solo:
            i += 1
        self.step = i
        self.completed = False
        self.help_timer.stop()
        self.music_timer.stop()
        key = STEPS[i]
        skip = ("Skip", "ghost", self.next)
        show = ("Show panel", "", self.panel.present)
        quit_ = ("Skip tour", "ghost", self.skip_tour)

        if key == "hello":
            self._say(key, "idle")
            self._set_buttons(quit_, (None, 0, 0))
        elif key == "open":
            self._say(key, "idle")
            self._set_buttons(quit_, (None, 0, 0), skip)
            if self.panel.isVisible() and not self.panel.closing:
                QTimer.singleShot(600, self.complete)
            else:
                self.help_timer.start()
        elif key in ("add", "check", "undo"):
            self._say(key, "code" if key == "add" else "idle")
            self._set_buttons(quit_, (None, 0, 0), skip, show)
        elif key == "music":
            self._say(key, "music")
            self._set_buttons(quit_, (None, 0, 0), ("Next", "primary", self.next))
            self.music_timer.start()
        elif key == "autostart":
            self._say(key, "night")
            self._set_buttons(("Not now", "ghost", self._autostart_no), (None, 0, 0),
                              ("Wake me up at startup", "primary", self._autostart_yes))
        else:
            self._say(key, "idle")
            self._set_buttons((None, 0, 0), ("Let's go!", "primary", self.close))
            self._rain()
            self.axo.poked = time.monotonic()

    def skip_tour(self):
        if self.step < AUTOSTART and not system.autostart_enabled():
            self.solo = True
            self.go(AUTOSTART)
            self._say("autostart_skip")
        else:
            self.close()

    def next(self):
        if self.solo or self.step + 1 >= len(STEPS):
            self.close()
        else:
            self.go(self.step + 1)

    def complete(self, delay=1100):
        if self.completed:
            return
        self.completed = True
        self.done.add(STEPS[self.step])
        self.xp += XP_PER_QUEST
        ox, oy = self._axo_origin()
        self.axo.poked = time.monotonic()
        self._burst(ox + 9 * PX, oy + 4 * PX, 46)
        self.floaters.append([ox + 4 * PX, oy - 2 * PX, f"+{XP_PER_QUEST} XP", 1.0])
        QTimer.singleShot(delay, lambda s=self.step: self.next() if self.step == s else None)

    def _open_help(self):
        if STEPS[self.step] == "open" and not self.completed:
            self._say("open_help")
            self._set_buttons(("Skip tour", "ghost", self.skip_tour), (None, 0, 0), ("Open it for me", "primary", self.panel.present))

    def _opened(self):
        if 0 <= self.step < len(STEPS) and STEPS[self.step] == "open":
            self.complete()

    def _activity(self, kind):
        want = {"add": "added", "check": "done", "undo": "restored"}.get(STEPS[self.step])
        if kind == want:
            self.complete()

    def _check_music(self):
        m = self.panel.media.player.poll()
        if m and m["status"] == "Playing":
            self.complete(1600)

    def _autostart_yes(self):
        try:
            system.set_autostart(True)
        except OSError:
            self.next()
            return
        self._say("autostart_yes", "idle")
        self._set_buttons((None, 0, 0))
        self._rain(60)
        self.complete(2200)

    def _autostart_no(self):
        if self.text.startswith(TEXT["autostart_sure"][:10]):
            self.next()
            return
        self._say("autostart_sure")
        self.axo.poked = time.monotonic()
        self._set_buttons(("Skip anyway", "ghost", self.next), (None, 0, 0),
                          ("OK, turn it on", "primary", self._autostart_yes))

    def _burst(self, x, y, n):
        for _ in range(n):
            a = random.uniform(-math.pi * 0.95, -math.pi * 0.05)
            s = random.uniform(160, 420)
            self.particles.append([x, y, math.cos(a) * s, math.sin(a) * s, random.uniform(0, 360),
                                   random.uniform(-540, 540), random.choice(CONFETTI), 1.6])

    def _rain(self, n=110):
        for _ in range(n):
            self.particles.append([random.uniform(10, W - 10), random.uniform(-H, 0), random.uniform(-40, 40),
                                   random.uniform(40, 180), random.uniform(0, 360), random.uniform(-400, 400),
                                   random.choice(CONFETTI), 3.0])

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self.last, 0.05)
        self.last = now
        for pt in self.particles:
            pt[3] += 620 * dt
            pt[2] *= 1 - 1.2 * dt
            pt[0] += pt[2] * dt
            pt[1] += pt[3] * dt
            pt[4] += pt[5] * dt
            pt[7] -= dt
        self.particles = [pt for pt in self.particles if pt[7] > 0 and pt[1] < H + 10]
        for f in self.floaters:
            f[1] -= 40 * dt
            f[3] -= dt * 0.8
        self.floaters = [f for f in self.floaters if f[3] > 0]
        self.update()

    def _axo_origin(self):
        return 34, 128

    def _close_rect(self):
        return QRectF(W - 46, 18, 24, 24)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.monotonic()
        font = p.font()

        p.setPen(QPen(QColor(44, 44, 46), 1))
        p.setBrush(QColor(0, 0, 0))
        p.drawRoundedRect(QRectF(6, 6, W - 12, H - 12), 26, 26)

        p.setPen(Qt.NoPen)
        for i, q in enumerate(QUESTS):
            done = q in self.done
            current = STEPS.index(q) == self.step
            p.setBrush(ACCENT if done else QColor(99, 99, 102) if current else QColor(44, 44, 46))
            p.drawRoundedRect(QRectF(30 + i * 24, 27, 18, 6), 3, 3)

        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        p.setPen(GOLD)
        p.drawText(QRectF(30 + len(QUESTS) * 24 + 6, 19, 120, 22), Qt.AlignLeft | Qt.AlignVCenter, f"★ {self.xp} XP")

        c = self._close_rect()
        pen = QPen(QColor(142, 142, 147), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(c.left() + 7, c.top() + 7), QPointF(c.right() - 7, c.bottom() - 7))
        p.drawLine(QPointF(c.right() - 7, c.top() + 7), QPointF(c.left() + 7, c.bottom() - 7))

        bubble = QRectF(178, 56, W - 178 - 30, 162)
        path = QPainterPath()
        path.addRoundedRect(bubble, 18, 18)
        tail = QPainterPath()
        tail.moveTo(bubble.left() + 2, bubble.top() + 64)
        tail.lineTo(bubble.left() - 14, bubble.top() + 80)
        tail.lineTo(bubble.left() + 2, bubble.top() + 92)
        tail.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(28, 28, 30))
        p.drawPath(path.united(tail))

        shown = self.text[:int((now - self.typed_at) * 55)]
        font.setPixelSize(14)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        p.drawText(bubble.adjusted(16, 14, -16, -14), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, shown)

        p.setRenderHint(QPainter.Antialiasing, False)
        ox, oy = self._axo_origin()
        self.axo.paint(p, ox, oy, now, self.pose, self.pose == "music", 1.0)
        if STEPS[self.step] == "hello" and int(now * 2) % 2:
            p.setPen(QColor(142, 142, 147))
            font.setPixelSize(11)
            p.setFont(font)
            p.drawText(QRectF(ox - 10, oy + 15 * PX, 18 * PX + 20, 16), Qt.AlignHCenter, "click me!")

        p.setRenderHint(QPainter.Antialiasing)
        for x, y, _vx, _vy, rot, _vr, color, life in self.particles:
            p.save()
            p.translate(x, y)
            p.rotate(rot)
            p.setOpacity(min(1.0, life * 2))
            p.fillRect(QRectF(-4, -2, 8, 4), color)
            p.restore()

        font.setPixelSize(15)
        font.setBold(True)
        p.setFont(font)
        for x, y, text, life in self.floaters:
            p.setOpacity(min(1.0, life * 1.5))
            p.setPen(GOLD)
            p.drawText(QPointF(x, y), text)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self._close_rect().contains(e.pos()):
            self.skip_tour()
            return
        ox, oy = self._axo_origin()
        if QRectF(ox, oy - 4 * PX, 18 * PX, 18 * PX).contains(e.pos()):
            self.axo.poked = time.monotonic()
            self._burst(e.x(), e.y(), 12)
            if STEPS[self.step] == "hello":
                self.complete(700)
            return
        self.typed_at = 0.0
        self.drag = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self.drag)

    def mouseReleaseEvent(self, _):
        self.drag = None

    def closeEvent(self, e):
        self.ticker.stop()
        self.help_timer.stop()
        self.music_timer.stop()
        try:
            self.panel.opened.disconnect(self._opened)
            self.panel.todo.activity.disconnect(self._activity)
        except TypeError:
            pass
        self.finished.emit()
        super().closeEvent(e)
