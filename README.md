<p align="center">
  <img src="assets/banner.svg" alt="MiLe - terminal music player" width="100%">
</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white">
  <img alt="Windows | macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-lightgrey">
  <img alt="Built with Textual" src="https://img.shields.io/badge/built%20with-Textual-5b21b6">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center">
  <a href="#quick-start"><b>Quick start</b></a> &nbsp;·&nbsp;
  <a href="#features">Features</a> &nbsp;·&nbsp;
  <a href="#keybindings">Keybindings</a> &nbsp;·&nbsp;
  <a href="#troubleshooting">Troubleshooting</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img src="assets/layoutt.png" alt="MiLe screenshot" width="750">
</p>

**MiLe** is a terminal music player with a pure-black ASCII interface, a rotating 3D cover disc, word-by-word synced lyrics and music-only online search. It runs on **Windows** (Windows Terminal) and **macOS**.

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <b>🖤 Borderless black UI</b><br>
      No dividers, no frames. The <code>[ = TRACKS ]</code> button (or <kbd>Tab</kbd>, <kbd>o</kbd>, <kbd>/</kbd>) opens a drawer with <b>Online</b>, <b>Local</b> and <b>Playlists</b>.
    </td>
    <td width="50%" valign="top">
      <b>💿 3D cover disc</b><br>
      The album art is mapped onto a disc that rotates on three axes. It spins while the music plays and freezes in place on pause.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <b>🎤 Synced lyrics, word by word</b><br>
      The current line is centered and the exact word being sung lights up. Sources, in order: <code>.lrc</code> next to the track, embedded tags, <code>.txt</code>, then online (LRCLIB, NetEase, lyrics.ovh, YouTube subtitles). Cyrillic and other scripts work.
    </td>
    <td valign="top">
      <b>🔎 Music-only online search</b><br>
      Finds studio tracks on YouTube Music (SoundCloud as a supplement) and filters out clips, livestreams, podcasts, channels and playlists. Tracks stream straight into memory.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <b>📚 Playlists and local library</b><br>
      Create, switch, reorder and edit playlists. MP3, FLAC, M4A/ALAC/AAC, WAV, OGG, Opus and AIFF with a fast tag cache. Save any online track as MP3 with <kbd>Shift</kbd>+<kbd>S</kbd>.
    </td>
    <td valign="top">
      <b>🔊 Solid audio engine</b><br>
      libmpv with gapless playback, automatic stream reconnect and a high-quality resampler. Last track, position, volume and modes are restored on the next launch.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <b>🩺 Built-in self-check</b><br>
      <code>--doctor</code> tells you exactly what is missing and how to fix it.
    </td>
    <td valign="top">
      <b>🪟 🍎 Windows and macOS</b><br>
      One-step setup scripts for both systems, tested in CI on Ubuntu, macOS and Windows.
    </td>
  </tr>
</table>

| | Windows 10 / 11 | macOS |
|---|---|---|
| Terminal | Windows Terminal | Terminal, iTerm2, kitty, WezTerm, Ghostty |
| Cover art modes | `ascii`, `halfblock`, `chafa` | all, including `kitty` and `iterm2` |
| Setup script | `scripts\windows\setup_windows.bat` | `scripts/macos/setup_mac.command` |
| Launcher | `scripts\windows\MiLe.bat` | `scripts/macos/MiLe.command` |

## Quick start

### Windows

Requires Windows 10 or 11 and **[Windows Terminal](https://aka.ms/terminal)** (preinstalled on Windows 11).

1. **Get the project** (clone the repository or unpack the ZIP), for example into `C:\MiLe`.
2. **Download libmpv**, the audio library: from the [mpv-player-windows libmpv page](https://sourceforge.net/projects/mpv-player-windows/files/libmpv/) take `mpv-dev-x86_64-*.7z`, extract `libmpv-2.dll` (or `mpv-2.dll`) and put it **into the project folder** (next to `README.md`) or into a `mpv` subfolder.
3. **Run `scripts\windows\setup_windows.bat`.** It installs Python 3.12 (if missing), `yt-dlp` and `ffmpeg` through `winget`, creates a virtual environment, installs the dependencies and runs the self-check.
4. **Double-click `scripts\windows\MiLe.bat`** to play. Tip: right-click it and choose **Send to > Desktop (create shortcut)** for a Desktop icon.

> [!IMPORTANT]
> Without `libmpv-2.dll` MiLe starts but plays no sound (step 2).

> [!NOTE]
> If Python was installed by the script for the first time, close the window and run `setup_windows.bat` once more.

Manual launch from PowerShell, in the project folder:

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

> [!TIP]
> macOS has no global `python` command. Run `.venv/bin/python -m mile`, or activate the environment once per Terminal window with `source .venv/bin/activate` and then use `python -m mile`.

Keep the `.command` files where they are (they find the player relative to their own location). For a Desktop shortcut, right-click the file in Finder, choose **Make Alias** and move the alias to the Desktop.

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

> [!TIP]
> Run `python -m mile --doctor` any time something does not work. It checks Python, packages, libmpv, yt-dlp, ffmpeg, chafa and your music folder, and prints a fix for each problem.

## Keybindings

**Playback**

| Key | Action |
|---|---|
| <kbd>Space</kbd> / <kbd>p</kbd> / click the disc | Play / pause |
| <kbd>n</kbd> / <kbd>b</kbd> | Next / previous track |
| <kbd>←</kbd> / <kbd>→</kbd> | Seek −5 / +5 s |
| <kbd>[</kbd> / <kbd>]</kbd> | Seek −15 / +15 s |
| <kbd>0</kbd> – <kbd>9</kbd> / click the seek bar | Jump to a position in the track |

**Sound and modes**

| Key | Action |
|---|---|
| <kbd>+</kbd> (<kbd>=</kbd>) / <kbd>-</kbd> | Volume ±5% |
| <kbd>m</kbd> | Mute |
| <kbd>s</kbd> / <kbd>r</kbd> | Shuffle / repeat (`OFF` → `ALL` → `ONE`) |
| <kbd>c</kbd> | Cycle the cover art mode |

**Library and playlists**

| Key | Action |
|---|---|
| `[= TRACKS]` / <kbd>Tab</kbd> / <kbd>/</kbd> | Open the track menu (Online / Local / Playlists) |
| <kbd>o</kbd> | Open straight into online search |
| <kbd>a</kbd> | Add the current or highlighted track to the active playlist |
| <kbd>Shift</kbd>+<kbd>S</kbd> | Save an online track as MP3 |
| <kbd>d</kbd> / <kbd>u</kbd> / <kbd>j</kbd> (in a playlist) | Remove / move up / move down; <kbd>←</kbd> / <kbd>→</kbd> switch playlists |

**General:** <kbd>?</kbd> help · <kbd>q</kbd> quit

## Cover art modes

| Mode | Works in |
|---|---|
| `ascii` | ✅ everywhere (default) |
| `halfblock` | ✅ everywhere, colored half-blocks |
| `chafa` | ✅ everywhere, needs the optional `chafa` tool |
| `kitty`, `iterm2` | terminals that support these image protocols (kitty, WezTerm, Ghostty, iTerm2) |
| `auto` | picks the best mode for your terminal |

> [!NOTE]
> **Windows Terminal** supports neither the kitty nor the iTerm2 protocol, so MiLe automatically uses `halfblock` there even if you pick one of them. Press <kbd>c</kbd> to cycle through the modes.

## Where data is stored

A `.config/tui_music_player` folder inside your home directory:

| OS | Path |
|---|---|
| Windows | `C:\Users\<name>\.config\tui_music_player\` |
| macOS | `~/.config/tui_music_player/` |

It holds `config.json` (settings and last track), `library_cache.json` (tag cache) and `playlists.json`. Delete the folder to reset everything.

## Troubleshooting

First run `python -m mile --doctor`. Common cases:

<details>
<summary><b><code>Failed to load python-mpv / libmpv</code></b></summary>

**Windows:** `libmpv-2.dll` is missing from the project folder / `mpv\`, or its bitness differs from Python's (use 64-bit for both).
**macOS:** run `brew install mpv`.
</details>

<details>
<summary><b>macOS: "Cannot run MiLe.command because you do not have appropriate access privileges"</b></summary>

The file lost its execute permission (this happens when the project comes from a ZIP download or is copied with Finder). In Terminal, inside the project folder, run `chmod +x scripts/macos/*.command`, then double-click again. See [details below](#macos-cannot-open-milecommand).
</details>

<details>
<summary><b>macOS: "MiLe.command cannot be opened because it is from an unidentified developer"</b></summary>

Right-click the file, choose **Open**, then **Open** again. Or remove the quarantine flag: `xattr -d com.apple.quarantine scripts/macos/*.command`.
</details>

<details>
<summary><b>macOS: <code>command not found: python</code></b></summary>

macOS has no global `python`. Use `.venv/bin/python -m mile`, or run `source .venv/bin/activate` first.
</details>

<details>
<summary><b>Online search is empty or says <code>yt-dlp not found</code></b></summary>

Windows: `winget install yt-dlp.yt-dlp`. macOS: `brew install yt-dlp`. Then open a new terminal.
</details>

<details>
<summary><b>MP3 export fails</b></summary>

Install ffmpeg. Windows: `winget install Gyan.FFmpeg`. macOS: `brew install ffmpeg`. Then open a new terminal.
</details>

<details>
<summary><b>Garbled characters or broken layout on Windows</b></summary>

Use **Windows Terminal** and start via `scripts\windows\MiLe.bat` (it enables UTF-8). The legacy `cmd.exe` window is not supported.
</details>

<details>
<summary><b>No cover art</b></summary>

Press <kbd>c</kbd> and choose `halfblock` or `ascii`.
</details>

<details>
<summary><b>No lyrics found</b></summary>

Put `Song Name.lrc` next to `Song Name.mp3`, or embed lyrics in the file tags.
</details>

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

```text
mile/                the player (Python package, run with `python -m mile`)
scripts/
  windows/           MiLe.bat, setup_windows.bat
  macos/             MiLe.command, setup_mac.command
assets/              README images
tests/               unit, integration and cross-platform tests
.github/workflows/   CI (Ubuntu, macOS, Windows)
README.md  CHANGELOG.md  LICENSE  pyproject.toml  requirements.txt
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

<p align="center">
  Built with <a href="https://textual.textualize.io">Textual</a>, <a href="https://mpv.io">mpv</a>, <a href="https://yt-dlp.org">yt-dlp</a>, <a href="https://mutagen.readthedocs.io">mutagen</a> and <a href="https://python-pillow.org">Pillow</a>.
</p>
