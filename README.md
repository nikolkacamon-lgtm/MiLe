<h1 align="center">MiLe</h1>

<p align="center"><strong>A terminal music player for macOS and Windows.</strong></p>
<p align="center">Rotating album art, word-synced lyrics, and music search in the same terminal.</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/releases/latest"><strong>Download</strong></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="assets/demo.webp">Watch the demo</a> ·
  <a href="docs/player-guide.md">Player guide</a>
</p>

<p align="center">
  <a href="assets/demo.webp"><img src="assets/player.png" alt="MiLe playing Night Drive with a rotating ASCII album cover and the word LIGHTS highlighted in the lyrics" width="900"></a>
</p>

<p align="center">
  <a href="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml"><img alt="GitHub Actions CI status" src="https://github.com/nikolkacamon-lgtm/MiLe/actions/workflows/ci.yml/badge.svg"></a>
  <br>
  Python 3.11+ · <a href="LICENSE">MIT license</a>
</p>

## Quick start

Download and unpack the source ZIP from the [latest release](https://github.com/nikolkacamon-lgtm/MiLe/releases/latest), or clone the repository. Then follow the steps for your platform.

### macOS

Install [Homebrew](https://brew.sh/), then run `scripts/macos/setup_mac.command` and open `scripts/macos/MiLe.command`. For a manual setup, run the following from the project folder:

```zsh
brew install python@3.12 mpv chafa yt-dlp ffmpeg
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m mile
```

If macOS blocks a launcher, see [macOS launcher troubleshooting](docs/player-guide.md#macos-cannot-open-milecommand).

### Windows

1. Open Windows Terminal in the project folder on Windows 10 or 11.
2. Install the [64-bit libmpv DLL](docs/player-guide.md#failed-to-load-libmpv).
3. Run `scripts\windows\setup_windows.bat`. It sets up Python and the project environment and installs `yt-dlp` and `ffmpeg` through Winget as needed.
4. Open `scripts\windows\MiLe.bat` or run `.venv\Scripts\python.exe -m mile` from the project folder.

If the setup script just installed Python, reopen the terminal and run the script again.

Press **Tab** to open the track drawer, or **o** to go straight to online search. Press **Enter** on a track to play it.

## Play and browse

| To | Press |
|---|---|
| Play or pause | <kbd>Space</kbd> |
| Open your library and playlists | <kbd>Tab</kbd> |
| Search YouTube Music and fallback sources | <kbd>o</kbd> |
| Export an online track as MP3 | <kbd>Shift</kbd>+<kbd>S</kbd> |
| Show all shortcuts | <kbd>?</kbd> |

Play tracks from your local library or find them online. MiLe restores your last track, position and playback settings when you reopen it. Synced lyrics can come from sidecar files, embedded tags or online sources.

If playback or export fails, run `python -m mile --doctor` in the project environment and see [Troubleshooting](docs/player-guide.md#troubleshooting).

## Project

[Player guide](docs/player-guide.md) · [Development](docs/development.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)

## License

MiLe is released under the [MIT License](LICENSE).

MiLe does not include mpv, yt-dlp, ffmpeg or chafa: you install them separately, and each of them has its own license.
