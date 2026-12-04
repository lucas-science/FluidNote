<div align="center">

<img src="docs/axo.png" alt="Axo, the FluidNote axolotl" width="72">

# FluidNote

**A fluid side panel for your desktop: your to-do list and your music, one shortcut away.**

![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-5e5ce6)
![Build](https://img.shields.io/badge/build-Nuitka-0a84ff)
![Status](https://img.shields.io/badge/status-beta-orange)

<img src="docs/demo.gif" alt="FluidNote demo: the panel slides out of the right edge of the screen, a task is added, checked, deleted, then restored" width="400">

[**Download**](https://github.com/lucas-science/FluidNote/releases/latest)

</div>

## Table of contents

- [Why](#why)
- [Features](#features)
- [Download and install](#download-and-install)
- [Usage](#usage)
- [Configuration](#configuration)
- [Building from source](#building-from-source)
- [How it works](#how-it-works)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

## Why

On macOS, the Dynamic Island and notch utilities give instant access to music and small tasks. FluidNote brings the same idea to every desktop: a panel that stays out of sight and slides out of the right edge of the screen when you need it.

## Features

- **Keyboard first**: one shortcut brings up the panel and gives it keyboard focus, so you can start typing right away.
- **Spring animation**: the panel is attached to the screen edge by a flared joint that stretches with speed. The motion comes from a real spring simulation, with a light bounce on open and no bounce on close.
- **To-do list**:
  - add, rename and delete tasks;
  - checked tasks move to the bottom;
  - `Ctrl+Z` undoes deletions;
  - the list is saved automatically.
- **Music controls**: cover art, title, playback controls and a clickable progress bar for the player that's currently playing.
- **Axo**: a small pixel-art axolotl sits on the panel and changes outfit depending on what you're doing:
  - headphones when music is playing;
  - a laptop when a code editor or terminal is focused;
  - a nightcap late at night.

  Click him to make him jump.
- **Guided tour**: on first launch, Axo walks you through short quests (open the panel, add, check and restore a task, play music) with XP and confetti. Replay it from the tray menu.
- **Start at login**: one click in the tour or the tray menu.
- **Unobtrusive**: nothing on screen while the panel is closed, just Axo in the system tray.

## Download and install

Get the file for your system from the [latest release](https://github.com/lucas-science/FluidNote/releases/latest).

| System | File | Default shortcut | Music support |
| --- | --- | --- | --- |
| Linux (X11) | `FluidNote-linux-x86_64` | `Meta+N` on KDE Plasma, `Ctrl+Alt+N` elsewhere | Any MPRIS player |
| macOS 12+ | `FluidNote-macos.dmg` | `Ctrl+Option+N` | Spotify and Apple Music |
| Windows 10/11 | `FluidNote-windows.exe` | `Ctrl+Alt+N` | Any app using the Windows media controls |

### Linux

1. Make the file executable and run it:

   ```bash
   chmod +x FluidNote-linux-x86_64
   ```

   ```bash
   ./FluidNote-linux-x86_64
   ```

2. Optional, to start it on login: add it in *System Settings → Autostart*.

`xprop` (package `x11-utils`) is used to detect the focused app. Wayland sessions aren't supported yet.

### macOS

1. Open `FluidNote-macos.dmg` and drag **FluidNote** to *Applications*.
2. The app isn't signed yet: the first time, right-click it and choose **Open**.
3. Allow FluidNote in *System Settings → Privacy & Security → Accessibility*. It needs this to listen to the global shortcut.
4. When asked, allow it to control Spotify or Music for the music controls.

### Windows

1. Run `FluidNote-windows.exe`.
2. The app isn't signed yet: if SmartScreen warns you, click **More info**, then **Run anyway**.
3. Optional, to start it on login: put a shortcut to the file in `shell:startup`.

## Usage

| Key | Action |
| --- | --- |
| Global shortcut | Open or close the panel |
| `Esc` | Close the panel |
| `Enter` | Add the typed task |
| `↓` / `↑` | Move between the input field and the tasks |
| `Space` | Check or uncheck the selected task |
| `Delete` | Delete the selected task |
| `Ctrl+Z` | Restore the last deleted task |
| `Enter`, `F2` or double-click | Rename the selected task |

With the mouse:
- click the circle to check a task;
- click the cross that appears on hover to delete it;
- click the progress bar to seek.

The panel also closes when you click elsewhere. Clicking Axo in the system tray toggles the panel, and its menu lets you quit.

Launching FluidNote again while it's running toggles the panel. You can use that to bind your own shortcut in your desktop settings.

## Configuration

| Setting | Default | How to change it |
| --- | --- | --- |
| Shortcut | See [the table above](#download-and-install) | `PALETTE_SHORTCUT` environment variable, for example `PALETTE_SHORTCUT="Ctrl+Alt+Space"` |
| Task file | Linux: `~/.local/share/island-palette/todos.json`<br>macOS: `~/Library/Application Support/FluidNote/todos.json`<br>Windows: `%APPDATA%\FluidNote\todos.json` | `data_dir()` in `system.py` |

Tasks are stored as plain JSON, so you can back them up or sync them with any tool.

## Building from source

Requirements: Python 3.10+ and a C compiler. Nuitka downloads one on Windows when needed.

```bash
git clone https://github.com/lucas-science/FluidNote.git
```

```bash
cd FluidNote
```

```bash
pip install -r requirements.txt nuitka ordered-set zstandard
```

Run it without compiling:

```bash
python fluidnote.py
```

Compile it (Linux example; see [`.github/workflows/build.yml`](.github/workflows/build.yml) for macOS and Windows):

```bash
python -m nuitka --standalone --onefile --enable-plugin=pyqt5 --output-filename=FluidNote fluidnote.py
```

Pushing a tag like `v0.1.0` builds the three versions on GitHub Actions and attaches them to a release.

## How it works

| File | Component | Role |
| --- | --- | --- |
| `fluidnote.py` | `Palette` | Frameless window attached to the right edge. Draws the fluid shape and drives the animation. |
| | `Spring` | Mass-spring-damper simulation, using the same parameters (response, damping) as Apple's spring animations. |
| | `Axo` | Pixel-art mascot drawn from a character grid, with one pose per context (idle, music, code, night). Also used for the app icon. |
| | `TodoList`, `TaskRow` | Task list, keyboard navigation, undo stack and atomic JSON saving. |
| | `MediaBlock` | Cover, title, controls and progress bar. |
| `system.py` | `Hotkey` | Global shortcut: `kglobalaccel` on KDE Plasma, `pynput` everywhere else. |
| | `LinuxMedia`, `MacMedia`, `WindowsMedia` | Music: MPRIS over D-Bus, AppleScript for Spotify and Music, and the Windows media session API. |
| | `active_app()` | Focused app detection: `xprop`, `lsappinfo` or the Win32 API. |

## Roadmap

- [ ] Signed and notarized builds for macOS and Windows
- [ ] Wayland support (layer-shell)
- [ ] More poses for Axo (reading, gaming, video)
- [ ] Reminders with a due time
- [ ] Light theme

## Contributing

Contributions are welcome:

1. Open an issue describing the bug or the idea.
2. Create a branch from `main`, for example `git checkout -b feat/my-feature`.
3. Test by hand on your system: open, close, add, delete and `Ctrl+Z`.
4. Open a pull request explaining the change, with a screenshot if the UI changes.

The code is kept compact on purpose, with few comments.

## License

No license has been chosen yet. Until then, all rights are reserved by the author.

<div align="center">
<br>
<img src="docs/axo-sleep.png" alt="Axo sleeping" width="56">
</div>
