<h1 align="center">MiLe</h1>

<p align="center">
  A beautiful terminal music player for <b>Windows</b> and <b>macOS</b>:<br>
  pure-black ASCII interface, rotating 3D cover disc, word-by-word synced lyrics and online music search.
</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="Windows | macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-lightgrey">
  <img alt="Built with Textual" src="https://img.shields.io/badge/built%20with-Textual-5b21b6">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

---

## Contents

- [Features](#features)
- [Quick start](#quick-start)
  - [Windows](#windows)
  - [macOS](#macos)
- [Usage](#usage)
- [Keybindings](#keybindings)
- [Cover art modes](#cover-art-modes)
- [Where data is stored](#where-data-is-stored)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [License](#license)

## Features

- **Borderless pure-black UI.** No dividers, no frames. The `[ = TRACKS ]` button (or `Tab`, `o`, `/`) opens a drawer with **Online**, **Local** and **Playlists**.
- **3D cover disc.** The album art is mapped onto a disc that rotates on three axes. It spins while the music plays and freezes in place on pause.
- **Synced lyrics, word by word.** The current line is centered and highlighted, and the exact word being sung lights up. Lyrics are looked up in this order: `.lrc` file next to the track, embedded tags (SYLT/USLT/Vorbis/MP4), `.txt` file, then online (LRCLIB, NetEase, lyrics.ovh, YouTube subtitles). Cyrillic and other scripts work.
- **Music-only online search.** Finds studio tracks on YouTube Music (with SoundCloud as a supplement) and filters out clips, livestreams, podcasts, channels and playlists. Tracks are streamed straight into memory.
- **Playlists.** Create, switch, reorder and edit playlists. Save any online track as MP3 with `Shift+S`.
- **Local library.** MP3, FLAC, M4A/ALAC/AAC, WAV, OGG, Opus and AIFF with a fast tag cache.
- **Solid audio engine.** libmpv with gapless playback, automatic stream reconnect and a high-quality resampler. The last track, position, volume and modes are restored on the next launch.
- **Built-in self-check.** `--doctor` tells you exactly what is missing and how to fix it.

### Layout
<p align="center">
  <img src="assets/layoutt.png" alt="layout" width="750" />
</p>

## Quick start

### Windows

Requires Windows 10 or 11 and **[Windows Terminal](https://aka.ms/terminal)** (preinstalled on Windows 11).

1. **Get the project** (clone the repository or unpack the ZIP), for example into `C:\MiLe`.
2. **Download libmpv** (the audio library). From the [mpv-player-windows libmpv page](https://sourceforge.net/projects/mpv-player-windows/files/libmpv/) take `mpv-dev-x86_64-*.7z`, extract `libmpv-2.dll` (or `mpv-2.dll`) and put it **into the project folder** (next to `README.md`) or into a `mpv` subfolder.
3. **Run `scripts\windows\setup_windows.bat`.** It installs Python 3.12 (if missing), `yt-dlp` and `ffmpeg` through `winget`, creates a virtual environment, installs the dependencies and runs the self-check.
4. **Double-click `scripts\windows\MiLe.bat`** to play. Tip: right-click it, choose **Send to > Desktop (create shortcut)** for a Desktop icon.

> If Python was installed by the script for the first time, close the window and run `setup_windows.bat` once more.

Manual launch from PowerShell (in the project folder):

```powershell
.venv\Scripts\python.exe -m mile
```

### macOS

Requires [Homebrew](https://brew.sh).

```zsh
brew install python@3.12 mpv chafa yt-dlp
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m mile
```

Or simply double-click `scripts/macos/setup_mac.command`, then `scripts/macos/MiLe.command`. If macOS refuses to open them, see [the fix below](#macos-cannot-open-milecommand).

Keep the `.command` files where they are (they find the player relative to their own location). For a Desktop shortcut, right-click the file in Finder and choose **Make Alias**, then move the alias to the Desktop.

## Usage

```text
python -m mile [options]      (or `mile` after `pip install -e .`)

  --dir PATH              music folder (default: saved setting, or ~/Music)
  --rescan                rescan tags, ignoring the cache
  --online                open straight into online search
  --cover-backend MODE    ascii | auto | halfblock | kitty | iterm2 | chafa
  --doctor                check that everything needed is installed, then exit
  --version               print the version and exit
```

Optional environment variable: `MILE_AO` forces the mpv audio output (for example `MILE_AO=null` on a machine without a sound card, such as a server or CI runner).

Run `python -m mile --doctor` any time something does not work: it checks Python, packages, libmpv, yt-dlp, ffmpeg, chafa and your music folder, and prints a fix for each problem.

## Keybindings

| Key | Action |
|---|---|
| `[= TRACKS]` / `Tab` / `/` | Open the track menu (Online / Local / Playlists) |
| `o` | Open straight into online search |
| `a` | Add the current or highlighted track to the active playlist |
| `Shift+S` | Save an online track as MP3 |
| `d` / `u` / `j` (in a playlist) | Remove / move up / move down; `Left` / `Right` switch playlists |
| `Space` / `p` / click the disc | Play / pause |
| `n` / `b` | Next / previous track |
| `Left` / `Right` | Seek -5 / +5 s (`[` / `]`: -15 / +15 s) |
| `0`-`9` / click the seek bar | Jump to a position in the track |
| `+` (`=`) / `-` / `m` | Volume +/-5% / mute |
| `s` / `r` | Shuffle / repeat (`OFF` > `ALL` > `ONE`) |
| `c` | Cycle the cover art mode |
| `?` / `q` | Help / quit |

## Cover art modes

| Mode | Works in |
|---|---|
| `ascii` | everywhere (default) |
| `halfblock` | everywhere, colored half-blocks |
| `chafa` | everywhere, needs the optional `chafa` tool |
| `kitty`, `iterm2` | terminals that support these image protocols (kitty, WezTerm, Ghostty, iTerm2) |
| `auto` | picks the best mode for your terminal |

**Windows Terminal** supports neither the kitty nor the iTerm2 protocol, so MiLe automatically uses `halfblock` there even if you pick one of them. Press `c` to cycle through the modes.

## Where data is stored

A `.config/tui_music_player` folder inside your home directory:

| OS | Path |
|---|---|
| Windows | `C:\Users\<name>\.config\tui_music_player\` |
| macOS | `~/.config/tui_music_player/` |

It holds `config.json` (settings and last track), `library_cache.json` (tag cache) and `playlists.json`. Delete the folder to reset everything.

## Troubleshooting

First run `python -m mile --doctor`. Common cases:

| Problem | Solution |
|---|---|
| `Failed to load python-mpv / libmpv` | **Windows:** `libmpv-2.dll` is missing from the project folder / `mpv\`, or its bitness differs from Python's (use 64-bit for both). **macOS:** `brew install mpv`. |
| macOS: **"Cannot run MiLe.command because you do not have appropriate access privileges"** | The file lost its execute permission (this happens when the project comes from a ZIP download or is copied with Finder). In Terminal, inside the project folder, run `chmod +x scripts/macos/*.command`, then double-click again. See [details below](#macos-cannot-open-milecommand). |
| macOS: "MiLe.command cannot be opened because it is from an unidentified developer" (or is from the internet) | Right-click the file, choose **Open**, then **Open** again. Or remove the quarantine flag: `xattr -d com.apple.quarantine scripts/macos/*.command`. |
| Online search is empty or says `yt-dlp not found` | Windows: `winget install yt-dlp.yt-dlp`. macOS: `brew install yt-dlp`. Then open a new terminal. |
| MP3 export fails | Install ffmpeg. Windows: `winget install Gyan.FFmpeg`. macOS: `brew install ffmpeg`. Then open a new terminal. |
| Garbled characters or broken layout on Windows | Use **Windows Terminal** and start via `scripts\windows\MiLe.bat` (it enables UTF-8). The legacy `cmd.exe` window is not supported. |
| No cover art | Press `c` and choose `halfblock` or `ascii`. |
| No lyrics found | Put `Song Name.lrc` next to `Song Name.mp3`, or embed lyrics in the file tags. |

### macOS: cannot open MiLe.command

Double-clicking `MiLe.command` can show *"Cannot run the file because you do not have appropriate access privileges"*. The file simply has no permission to run. Cloning the repository with `git` keeps it, but a ZIP download or a Finder copy drops it. Fix it once:

```zsh
cd /path/to/project          # tip: type "cd " and drag the project folder into Terminal
chmod +x scripts/macos/*.command
```

If macOS then complains that the file comes from the internet, clear the flag as well:

```zsh
xattr -d com.apple.quarantine scripts/macos/*.command
```

You can also skip double-clicking and launch from Terminal, which needs no special permissions:

```zsh
zsh scripts/macos/MiLe.command
```

## Development

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Tests run on Linux, macOS and Windows in GitHub Actions (see `.github/workflows/ci.yml`). Tests that need a real libmpv are skipped automatically when it is not installed.

Project layout:

```text
mile/          the player (Python package, run with `python -m mile`)
scripts/
  windows/           MiLe.bat, setup_windows.bat
  macos/             MiLe.command, setup_mac.command
tests/               unit, integration and cross-platform tests
.github/workflows/   CI (Ubuntu, macOS, Windows)
README.md  CHANGELOG.md  pyproject.toml  requirements.txt
```

| Module (`mile/`) | Purpose |
|---|---|
| `app.py` | Textual UI and application logic |
| `audio_engine.py` | libmpv wrapper (playback, seeking, volume, events) |
| `library.py` | local library scan, tag cache, queue, playlists |
| `metadata.py` | tags, cover art and embedded lyrics (mutagen) |
| `lyrics.py` | LRC parsing and time synchronization |
| `online.py` | YouTube Music / SoundCloud search, online lyrics, MP3 export |
| `cover_renderer.py` | cover art rendering (ASCII, half-block, chafa, kitty, iTerm2) |
| `config.py` | settings persistence |
| `doctor.py` | `--doctor` environment check |

## License

MiLe is released under the [MIT License](LICENSE).

MiLe does not include mpv, yt-dlp, ffmpeg or chafa: you install them separately, and each of them has its own license.
