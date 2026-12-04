import asyncio
import ctypes
import ctypes.util
import datetime
import os
import subprocess
import sys
import threading
import time

from PyQt5.QtCore import QObject, pyqtSignal

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

DEFAULT_SHORTCUT = "Meta+N" if IS_LINUX else "Ctrl+Alt+N"


def data_dir():
    if IS_WIN:
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "FluidNote")
    if IS_MAC:
        return os.path.expanduser("~/Library/Application Support/FluidNote")
    return os.path.expanduser("~/.local/share/island-palette")


def _launch_command():
    exe = os.path.abspath(os.environ.get("NUITKA_ONEFILE_BINARY") or sys.argv[0])
    return [sys.executable, exe] if exe.endswith(".py") else [exe]


def _autostart_path():
    if IS_MAC:
        return os.path.expanduser("~/Library/LaunchAgents/app.fluidnote.plist")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "fluidnote.desktop")


def autostart_enabled():
    if IS_WIN:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                winreg.QueryValueEx(key, "FluidNote")
            return True
        except OSError:
            return False
    try:
        with open(_autostart_path()) as f:
            return "Hidden=true" not in f.read()
    except OSError:
        return False


def set_autostart(on):
    cmd = _launch_command()
    if IS_WIN:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            if on:
                winreg.SetValueEx(key, "FluidNote", 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
            else:
                try:
                    winreg.DeleteValue(key, "FluidNote")
                except OSError:
                    pass
        return
    path = _autostart_path()
    if not on:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if IS_MAC:
        import plistlib
        with open(path, "wb") as f:
            plistlib.dump({"Label": "app.fluidnote", "ProgramArguments": cmd, "RunAtLoad": True}, f)
        return
    with open(path, "w") as f:
        f.write(
            "[Desktop Entry]\nType=Application\nName=FluidNote\nComment=Side panel with to-do list and music\n"
            f"Exec={' '.join(chr(34) + a + chr(34) for a in cmd)}\nIcon=fluidnote\nTerminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )


def _run(args, timeout=1.0):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def active_app():
    if IS_WIN:
        return _active_app_windows()
    if IS_MAC:
        front = _run(["lsappinfo", "front"]).strip()
        return _run(["lsappinfo", "info", "-only", "name", "-only", "bundleid", front]).lower() if front else ""
    out = _run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], 0.3).split()
    if not out:
        return ""
    out = _run(["xprop", "-id", out[-1], "WM_CLASS"], 0.3)
    return out.split("=", 1)[1].lower() if "=" in out else ""


def _active_app_windows():
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    size = wintypes.DWORD(512)
    kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return os.path.basename(buf.value).lower()


def _objc():
    lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.objc_msgSend.restype = ctypes.c_void_p
    return lib


def _ns_app():
    objc = _objc()
    objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return objc, objc.objc_msgSend(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))


def setup_app():
    if IS_MAC:
        try:
            objc, app = _ns_app()
            objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
            objc.objc_msgSend(app, objc.sel_registerName(b"setActivationPolicy:"), 1)
        except (OSError, AttributeError):
            pass


def bring_to_front(widget):
    if IS_MAC:
        try:
            objc, app = _ns_app()
            objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
            objc.objc_msgSend(app, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)
        except (OSError, AttributeError):
            pass
    elif IS_WIN:
        user32 = ctypes.windll.user32
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(int(widget.winId()))


class Hotkey(QObject):
    pressed = pyqtSignal()

    def __init__(self, keys, fallback=None):
        super().__init__()
        self.keys = keys
        self.backend = None
        if IS_LINUX:
            try:
                self._kde(keys)
                self.backend = "kglobalaccel"
                return
            except Exception:
                self.keys = fallback or keys
        self._pynput(self.keys)
        self.backend = "pynput"

    def _kde(self, keys):
        import dbus
        import dbus.bus
        from dbus.mainloop.glib import DBusGMainLoop
        from PyQt5.QtGui import QKeySequence
        self.bus = dbus.bus.BusConnection(dbus.bus.BUS_SESSION, mainloop=DBusGMainLoop())
        accel = dbus.Interface(self.bus.get_object("org.kde.kglobalaccel", "/kglobalaccel"), "org.kde.KGlobalAccel")
        action = ["island_palette", "toggle", "FluidNote", "Show or hide the panel"]
        accel.doRegister(action)
        accel.setShortcut(action, dbus.Array([dbus.Int32(QKeySequence(keys)[0])], signature="i"), dbus.UInt32(0x6))
        self.bus.add_signal_receiver(
            lambda _c, act, _ts: self.pressed.emit() if act == "toggle" else None,
            signal_name="globalShortcutPressed", dbus_interface="org.kde.kglobalaccel.Component",
            path=accel.getComponent("island_palette"),
        )

    def _pynput(self, keys):
        from pynput import keyboard
        names = {"ctrl": "<ctrl>", "control": "<ctrl>", "alt": "<alt>", "option": "<alt>", "shift": "<shift>",
                 "meta": "<cmd>", "cmd": "<cmd>", "super": "<cmd>", "win": "<cmd>"}
        parts = []
        for k in keys.split("+"):
            k = k.strip().lower()
            parts.append(names.get(k, k if len(k) == 1 else f"<{k}>"))
        self.listener = keyboard.GlobalHotKeys({"+".join(parts): self.pressed.emit})
        self.listener.daemon = True
        self.listener.start()


def media_player():
    try:
        if IS_WIN:
            return WindowsMedia()
        if IS_MAC:
            return MacMedia()
        return LinuxMedia()
    except Exception:
        return NoMedia()


class NoMedia:
    def poll(self):
        return None

    def command(self, action, value=None):
        pass


class LinuxMedia:
    PREFIX = "org.mpris.MediaPlayer2."
    PLAYER = "org.mpris.MediaPlayer2.Player"
    METHODS = {"previous": "Previous", "toggle": "PlayPause", "next": "Next"}

    def __init__(self):
        import dbus
        self.dbus = dbus
        self.bus = dbus.SessionBus()
        self.name = None
        self.trackid = None

    def _props(self, name):
        obj = self.bus.get_object(name, "/org/mpris/MediaPlayer2")
        return self.dbus.Interface(obj, "org.freedesktop.DBus.Properties")

    def poll(self):
        dbus = self.dbus
        try:
            names = [n for n in self.bus.list_names() if n.startswith(self.PREFIX)]
        except dbus.DBusException:
            return None
        statuses = {}
        for n in names:
            try:
                statuses[n] = str(self._props(n).Get(self.PLAYER, "PlaybackStatus"))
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
            props = self._props(self.name)
            md = props.Get(self.PLAYER, "Metadata")
            try:
                pos = int(props.Get(self.PLAYER, "Position"))
            except dbus.DBusException:
                pos = 0
        except dbus.DBusException:
            return None
        self.trackid = md.get("mpris:trackid")
        return {
            "status": statuses.get(self.name, "Stopped"),
            "title": str(md.get("xesam:title", "")),
            "artist": ", ".join(str(a) for a in md.get("xesam:artist", [])),
            "art": str(md.get("mpris:artUrl", "")),
            "length": int(md.get("mpris:length", 0)),
            "pos": pos,
        }

    def command(self, action, value=None):
        if not self.name:
            return
        try:
            player = self.dbus.Interface(self.bus.get_object(self.name, "/org/mpris/MediaPlayer2"), self.PLAYER)
            if action == "seek":
                if self.trackid:
                    player.SetPosition(self.trackid, self.dbus.Int64(int(value)))
            else:
                getattr(player, self.METHODS[action])()
        except self.dbus.DBusException:
            pass


class PollingMedia:
    def __init__(self):
        self.state = None
        self.queue = []
        self.wake = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def poll(self):
        state = self.state
        if not state:
            return None
        state = dict(state)
        if state["status"] == "Playing":
            state["pos"] = min(state["length"] or 1 << 62, state["pos"] + int((time.monotonic() - state["at"]) * 1e6))
        return state

    def command(self, action, value=None):
        self.queue.append((action, value))
        self.wake.set()

    def _loop(self):
        while True:
            while self.queue:
                try:
                    self._command(*self.queue.pop(0))
                except Exception:
                    pass
            try:
                self.state = self._fetch()
            except Exception:
                self.state = None
            self.wake.wait(1.0)
            self.wake.clear()


class MacMedia(PollingMedia):
    APPS = {"Spotify": 1000, "Music": 1_000_000}
    COMMANDS = {"previous": "previous track", "toggle": "playpause", "next": "next track"}

    def __init__(self):
        self.app = None
        super().__init__()

    def _script(self, app, body):
        return _run(["osascript", "-e", f'tell application "{app}"\n{body}\nend tell'], 2.0).strip()

    def _fetch(self):
        found = []
        for app, unit in self.APPS.items():
            if not _run(["pgrep", "-x", app]).strip():
                continue
            art = "artwork url of t" if app == "Spotify" else '""'
            out = self._script(app, (
                'set s to player state as string\nif s is "stopped" then return "stopped"\nset t to current track\n'
                f"return s & linefeed & (name of t) & linefeed & (artist of t) & linefeed & (duration of t) & linefeed & player position & linefeed & {art}"
            ))
            lines = out.split("\n")
            if len(lines) < 6 or lines[0] not in ("playing", "paused"):
                continue
            num = lambda v: float(v.replace(",", ".") or 0)
            found.append((lines[0] == "playing", app, {
                "status": "Playing" if lines[0] == "playing" else "Paused",
                "title": lines[1], "artist": lines[2], "art": lines[5],
                "length": int(num(lines[3]) * unit), "pos": int(num(lines[4]) * 1_000_000), "at": time.monotonic(),
            }))
        if not found:
            self.app = None
            return None
        found.sort(key=lambda f: not f[0])
        self.app = found[0][1]
        return found[0][2]

    def _command(self, action, value):
        if not self.app:
            return
        body = f"set player position to {value / 1_000_000:.2f}" if action == "seek" else self.COMMANDS[action]
        self._script(self.app, body)


class WindowsMedia(PollingMedia):
    def __init__(self):
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as manager
        self.manager_type = manager
        self.manager = None
        self.loop = asyncio.new_event_loop()
        self.art_key = None
        self.art_data = None
        super().__init__()

    def _await(self, op):
        return self.loop.run_until_complete(self._wrap(op))

    @staticmethod
    async def _wrap(op):
        return await op

    def _session(self):
        if self.manager is None:
            self.manager = self._await(self.manager_type.request_async())
        return self.manager.get_current_session()

    def _fetch(self):
        session = self._session()
        if session is None:
            return None
        status = {4: "Playing", 5: "Paused"}.get(int(session.get_playback_info().playback_status))
        if not status:
            return None
        props = self._await(session.try_get_media_properties_async())
        timeline = session.get_timeline_properties()
        pos = timeline.position.total_seconds()
        if status == "Playing" and timeline.last_updated_time:
            pos += (datetime.datetime.now(datetime.timezone.utc) - timeline.last_updated_time).total_seconds()
        key = f"{props.title}\n{props.artist}"
        if key != self.art_key:
            self.art_key, self.art_data = key, self._thumbnail(props)
        return {
            "status": status, "title": props.title, "artist": props.artist, "art": key, "art_data": self.art_data,
            "length": int(timeline.end_time.total_seconds() * 1e6), "pos": int(max(pos, 0) * 1e6),
            "at": time.monotonic(),
        }

    def _thumbnail(self, props):
        try:
            from winrt.windows.storage.streams import Buffer, DataReader, InputStreamOptions
            stream = self._await(props.thumbnail.open_read_async())
            buf = Buffer(stream.size)
            self._await(stream.read_async(buf, stream.size, InputStreamOptions.READ_AHEAD))
            data = bytearray(buf.length)
            DataReader.from_buffer(buf).read_bytes(data)
            return bytes(data)
        except Exception:
            return None

    def _command(self, action, value):
        session = self._session()
        if session is None:
            return
        if action == "seek":
            self._await(session.try_change_playback_position_async(int(value * 10)))
        else:
            op = {"previous": session.try_skip_previous_async, "toggle": session.try_toggle_play_pause_async,
                  "next": session.try_skip_next_async}[action]
            self._await(op())
