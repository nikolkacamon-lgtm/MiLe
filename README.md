# MiLe
# Melody TUI — Black Borderless ASCII Player with 3D Disc & Music Streaming

macOS terminal music player built with **Python 3.11+**, **Textual**, **mpv (`libmpv`)**, **yt-dlp**, **mutagen**, and **Pillow**.

## Features

- **Borderless Pure-Black ASCII UI (`#000000`)**: zero divider lines or component borders on the main stage.
  - Top-left **`[ = TRACKS ]`** button (or `Tab` / `o` / `/`) opens the unified drawer for **Online**, **Local**, and **Playlists**.
  - Left side features a **3-axis rotating 3D disc (X, Y, Z)**: high-detail cover artwork fills the disc surface with visible 3D rim thickness when tilted, spinning smoothly while playing and pausing in place when stopped.
  - Right side displays **centered synced lyrics with word-by-word highlight**: active line stands out larger and brighter in the center, and the exact word being sung lights up smoothly (`80 ms` tick); supports Cyrillic/Russian and international tracks via exact duration-matched lookup (`LRCLIB /api/get` -> `LRCLIB search` -> `NetEase LRC` -> `lyrics.ovh` -> YouTube subtitles), including online fallback for local files.
  - Bottom bar provides a clickable ASCII seek bar and volume/shuffle/repeat badges.
- **Automatic Music-Only Search**: automatically selects verified studio tracks (YouTube Music `Songs` primary with smart SoundCloud enrichment when sparse), rejecting non-music YouTube videos, livestreams, channels, and playlists.
- **Playlists & MP3 Export**: create/switch playlists persisted to `~/.config/tui_music_player/playlists.json`, add tracks (`a`), remove (`d`), reorder (`u`/`j`), or optionally save online tracks to MP3 (`Shift+S`) in `~/Music`.
- **Audio Engine**: `mpv` configured with `gapless-audio=weak`, automatic HTTP reconnect, polyphase resampler (`audio-resample-filter-size=32`, `cutoff=0.96`), `audio-channels=auto-safe`, and `cache-on-disk=no`.

## Launch

Double-click **`Melody TUI.command`** on your Desktop or run directly:

```zsh
/Users/lovelove/Desktop/MelodyTUI/.venv/bin/python /Users/lovelove/Desktop/MelodyTUI/app.py
```

## Keybindings

| Key | Action |
|---|---|
| `[= TRACKS]` / `Tab` / `/` | Open track menu (`Online` / `Local` / `Playlists`) |
| `o` | Open straight into Online search |
| `a` | Add current or highlighted track to active playlist |
| `S` (`Shift+S`) | Save online track as MP3 to your music folder |
| `d` / `u` / `j` *(playlist)* | Remove / move up / move down; `Left`/`Right` switches playlists |
| `Space` / `p` / click disc | Play / Pause (3D disc spins <-> freezes) |
| `n` / `b` | Next / Previous track |
| `<-` / `->` | Seek -5 / +5 sec (`[` / `]`: -15 / +15 sec) |
| `0`–`9` / click timeline | Jump to track timestamp |
| `+` (`=`) / `-` / `m` | Volume ±5% / Mute |
| `s` / `r` | Shuffle / Repeat (`OFF` -> `ALL` -> `ONE`) |
| `c` | Cycle disc/cover backend (`ascii` / `halfblock` / `kitty` / `iterm2`) |
| `?` / `q` | Help / Quit |
