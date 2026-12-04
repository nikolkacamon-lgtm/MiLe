<h1 align="center">Melody TUI</h1>

<p align="center">
  A beautiful terminal music player for <b>Windows</b> and <b>macOS</b>:<br>
  pure-black ASCII interface, rotating 3D cover disc, word-by-word synced lyrics and online music search.
</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="Windows | macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-lightgrey">
  <img alt="Built with Textual" src="https://img.shields.io/badge/built%20with-Textual-5b21b6">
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

```text
 [ = TRACKS ] Deftones – My Own Summer (Shove It) [AAC | 44.1kHz | 152kbps | YTMUSIC | PAUSED] [ ? ]

           -----r&w7zzY@@@@@
        //r7=r=*+&-OzxLrjuxv7rz\\
      //dQ=ji!i=*+*uxLL0OYzcv7!rr7.\\           Hey, you, big star
     /++c;i!r-=*...&&&OW..M.d...,+=i+\       Tell me when it's over (Cloud)
    /+~.**!+!+,.Wk&&p0LxOYm0M&M.:.,,,.\                    ♪
   //-:;z+~-i++i:.pkdkkQmQOpQQQkpmmk:.~:*~v\\              ♪
  /-x,,.ir!ii+~-.dmpdWMwp#dM#W&pmQm0L,.!z.0.i\\    Hey, you, big mood
 /~7.::!i!!!*!r,Wwkdpk#M&&MMWwkdpQOQO;+:;;;;;\\   Guide me to shelter
@@*=:,:ij!+-+r..pddk&#&&&k0#kkkdpmQwm0*;::----|| 'Cause I'm through when the two
@=r,:,.cii+!!cd.#pkpdmm&&mkvM&Ow&&Lkp0.d.;;--~-| Hits the six and it's summer (Cloud)
@@=.:.,i!**:Omp.WkkpwpdQkpwkQzu0&W~kk.m0c~~~i||  (Come) Shove it, shove it, shove it
@-*,,,,.~!!:wwdW&dpdYQm0QpwpdmOYm&Qr0OO.OOL7.!77@|
@,,,,,,+r.pW#M&.&pw0OL0..o&M&W#0OpdLm0xizppO.~==@@ [SHOVE] SHOVE IT, SHOVE IT, SHOVE IT
@,,,,~=*...0dd#M.WwQzL0m7+&- &QuzwkdpOQd~:vOv~-*@|
||:,:::..=7jjj..0OcoMvmQj+m#kMkdppddkppmOz.=7*@| (The Sun) Shove it, shove it, shove it
|,,,,--~=~=:,,..LY!YOmQwdp#MWk&WdddddpwQO--,=@       (Aside) Shove it aside
 ||,,..;-:;,-~~-:,&+xzYxYQ0wppdp#MMM##MMdppwQO.@|  I think God is moving It's tongue
  \,,,,.-:;:,;-;.d=ccx000Qmmwpdkw&&&WM#ddppppQY//   There's no crowds in the street
   \\,,..:-:,,,M&.*zQ0mwpQpdpMkWW&M&M#dddppp//       And no sun in my own summer
    \\-....;,:,Q..-7-px0QQOjj!,,,,,~zwzcz0//           The shade is a tool
     \.LOmL......:--+;rr+~.........,,;//                A device, a savior
      \v..Q..Qj.0..uL.Qc0......zw.....//         See, I try and look up to the sky
       \\....-...r..w..Q..Q..x00....//             But my eyes burn (Cloud)
         \\.=..........x+.zO..///                (Come) Shove it, shove it, shove it
           @@@@@....:;-----

[||] 01:10 [=============*----------------------------------] 03:34  VOL: 50% | SHF | REP:ALL
 tab Tracks  o Online  space Play/Pause  a AddPL  shift+s SaveMP3  n Next  b Prev  ← -5s  → +5s
```

## Quick start

### Windows

Requires Windows 10 or 11 and **[Windows Terminal](https://aka.ms/terminal)** (preinstalled on Windows 11).

1. **Get the project** (clone the repository or unpack the ZIP), for example into `C:\MelodyTUI`.
2. **Download libmpv** (the audio library). From the [mpv-player-windows libmpv page](https://sourceforge.net/projects/mpv-player-windows/files/libmpv/) take `mpv-dev-x86_64-*.7z`, extract `libmpv-2.dll` (or `mpv-2.dll`) and put it **next to `app.py`** (or into a `mpv` subfolder).
3. **Run `setup_windows.bat`.** It installs Python 3.12 (if missing), `yt-dlp` and `ffmpeg` through `winget`, creates a virtual environment, installs the dependencies and runs the self-check.
4. **Double-click `Melody_TUI.bat`** to play.

> If Python was installed by the script for the first time, close the window and run `setup_windows.bat` once more.

Manual launch from PowerShell:

```powershell
.venv\Scripts\python.exe app.py
```

### macOS

Requires [Homebrew](https://brew.sh).

```zsh
brew install python@3.12 mpv chafa yt-dlp
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Or simply double-click `setup_mac.command`, then `Melody_TUI.command`.

## Usage

```text
python app.py [options]

  --dir PATH              music folder (default: saved setting, or ~/Music)
  --rescan                rescan tags, ignoring the cache
  --online                open straight into online search
  --cover-backend MODE    ascii | auto | halfblock | kitty | iterm2 | chafa
  --doctor                check that everything needed is installed, then exit
  --version               print the version and exit
```

Optional environment variable: `MELODY_TUI_AO` forces the mpv audio output (for example `MELODY_TUI_AO=null` on a machine without a sound card, such as a server or CI runner).

Run `python app.py --doctor` any time something does not work: it checks Python, packages, libmpv, yt-dlp, ffmpeg, chafa and your music folder, and prints a fix for each problem.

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

**Windows Terminal** supports neither the kitty nor the iTerm2 protocol, so Melody TUI automatically uses `halfblock` there even if you pick one of them. Press `c` to cycle through the modes.

## Where data is stored

A `.config/tui_music_player` folder inside your home directory:

| OS | Path |
|---|---|
| Windows | `C:\Users\<name>\.config\tui_music_player\` |
| macOS | `~/.config/tui_music_player/` |

It holds `config.json` (settings and last track), `library_cache.json` (tag cache) and `playlists.json`. Delete the folder to reset everything.

## Troubleshooting

First run `python app.py --doctor`. Common cases:

| Problem | Solution |
|---|---|
| `Failed to load python-mpv / libmpv` | **Windows:** `libmpv-2.dll` is missing next to `app.py` / in `mpv\`, or its bitness differs from Python's (use 64-bit for both). **macOS:** `brew install mpv`. |
| Online search is empty or says `yt-dlp not found` | Windows: `winget install yt-dlp.yt-dlp`. macOS: `brew install yt-dlp`. Then open a new terminal. |
| MP3 export fails | Install ffmpeg. Windows: `winget install Gyan.FFmpeg`. macOS: `brew install ffmpeg`. Then open a new terminal. |
| Garbled characters or broken layout on Windows | Use **Windows Terminal** and start via `Melody_TUI.bat` (it enables UTF-8). The legacy `cmd.exe` window is not supported. |
| No cover art | Press `c` and choose `halfblock` or `ascii`. |
| No lyrics found | Put `Song Name.lrc` next to `Song Name.mp3`, or embed lyrics in the file tags. |

## Development

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Tests run on Linux, macOS and Windows in GitHub Actions (see `.github/workflows/ci.yml`). Tests that need a real libmpv are skipped automatically when it is not installed.

Project layout:

| File | Purpose |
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
