<p align="center">
  <img src="assets/banner.svg" alt="MiLe — terminal music player" width="100%">
</p>

<p align="center">
  A terminal music player with a rotating 3D album cover and word-by-word synced lyrics.
</p>

<p align="center">
  <img src="assets/layoutt.png" alt="MiLe’s terminal interface with an album-cover disc and synchronized lyrics" width="750">
</p>

<p align="center">
  <a href="assets/demo.webp">Watch the playback demo</a> · 4 seconds
</p>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a> · macOS and Windows · Python 3.11+
</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml"><img alt="GitHub Actions CI status" src="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml/badge.svg"></a>
</p>

## Quick start

Clone the repository or download and unpack its ZIP, then follow the steps for your platform.

### macOS

Install [Homebrew](https://brew.sh/), then run `scripts/macos/setup_mac.command` and open `scripts/macos/MiLe.command`. For a manual setup, run the following from the project folder:

```zsh
brew install python@3.12 mpv chafa yt-dlp ffmpeg
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m mile
```

If macOS blocks a launcher, see [macOS launcher troubleshooting](#macos-cannot-open-milecommand).

### Windows

1. Open the project in Windows Terminal on Windows 10 or 11.
2. Install the [64-bit libmpv DLL](#failed-to-load-libmpv).
3. Run `scripts\windows\setup_windows.bat`. It sets up Python and the project environment and installs `yt-dlp` and `ffmpeg` through Winget as needed.
4. Open `scripts\windows\MiLe.bat` or run `.venv\Scripts\python.exe -m mile` from the project folder.

If the setup script just installed Python, reopen the terminal and run the script again.

Press **Tab** to open the track drawer, or **o** to go straight to online search. Press **Enter** on a track to play it.

## Features

- **3D album art.** The cover disc spins during playback and holds its position when paused.
- **Word-by-word lyrics.** Highlights the current word using local lyric files, embedded tags, LRCLIB, NetEase, lyrics.ovh or YouTube subtitles. Cyrillic and other scripts are supported.
- **Music search and MP3 export.** Find studio tracks online, stream them directly, or save a copy with **Shift+S**.
- **Local library and playlists.** Organize MP3, FLAC, M4A, ALAC, AAC, WAV, OGG, Opus and AIFF files.
- **Gapless audio.** libmpv reconnects interrupted streams, and MiLe restores your last track, position and playback settings when you reopen it.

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

## Online playback

MiLe searches YouTube Music first. If it finds no tracks, it tries YouTube search through `yt-dlp`, then SoundCloud. Selecting a result uses `yt-dlp` to resolve the audio stream and libmpv to play it. Press **Shift+S** to export an online track as MP3 using `yt-dlp` and FFmpeg.

MiLe has no account sign-in. Your local `yt-dlp` configuration can affect the requests it makes.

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

Run `--doctor` from the project folder using MiLe’s virtual environment.

- macOS uses `.venv/bin/python -m mile --doctor`.
- Windows uses `.venv\Scripts\python.exe -m mile --doctor`.

### Failed to load libmpv

- **Windows:** Open the [mpv releases page](https://github.com/mpv-player/mpv/releases) and download the stable `libmpv` archive for `x86_64-w64-mingw32`. Extract `libmpv-2.dll` or `mpv-2.dll` into the project folder next to `README.md`, or into its `mpv` subfolder. Use 64-bit Python with the 64-bit DLL.
- **macOS:** Run `brew install mpv` and rerun `--doctor`.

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

### Online search returns no tracks

Try the artist and track title together. If MiLe reports `yt-dlp not found`, install it with `brew install yt-dlp` on macOS or `winget install -e --id yt-dlp.yt-dlp` on Windows, then open a new terminal.

### A search result won’t play

If the media server rejects the stream, MiLe reports its HTTP status where available. Try selecting the track again to resolve a fresh stream URL. If the error persists, try a different result and check that `yt-dlp` is up to date.

### MP3 export fails

Run `--doctor` to check that `yt-dlp` and FFmpeg are available. Install FFmpeg with `brew install ffmpeg` on macOS or `winget install -e --id Gyan.FFmpeg` on Windows. MiLe reports when `yt-dlp` cannot start or takes longer than 180 seconds to finish the export.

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

See the [changelog](CHANGELOG.md) for release history.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

[GitHub Actions](.github/workflows/ci.yml) runs the tests on Linux, macOS and Windows with Python 3.11 and 3.12. Windows CI installs libmpv and requires the integration test to play a WAV through the audio engine to the end. On local runs, tests that require libmpv can skip when it is unavailable.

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
