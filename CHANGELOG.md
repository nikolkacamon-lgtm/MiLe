# Changelog

## 1.2.0 - Compact playback layout and Windows setup verification

- Give lyrics more room in narrow terminals, with smaller cover art, a full-width seek bar and a short keyboard footer. Wide terminals keep the side-by-side layout.
- Run the Windows setup script and launcher in CI. The setup script reports failed installation, diagnostics or tests with a failing exit code.
- Show the actual HTTP status when a stream probe is rejected. An inconclusive network probe still lets libmpv try the stream.
- Show a clear message if `yt-dlp` cannot start or MP3 export times out.
- Add a playback demo, setup instructions and a player guide to the repository landing page.

## 1.1.1 - License

### Documentation
- Redesigned README: SVG banner (`assets/banner.svg`), navigation row, feature cards, platform table, grouped keybinding tables, collapsible troubleshooting, GitHub callouts.

### Added
- MIT `LICENSE` file, license badge and section in the README, and license metadata in `pyproject.toml`.

## 1.1.0 - Cleaner repository layout and the MiLe name

### Changed
- The project is now called **MiLe** (it was "Melody TUI"): new README title, UI titles, `mile` package and `mile` console command.
- `MELODY_TUI_AO` environment variable renamed to `MILE_AO`.
- Launchers renamed to `MiLe.bat` and `MiLe.command`.
- Settings are still stored in `.config/tui_music_player`, so existing settings and playlists keep working.
- The player code now lives in the `mile/` package. Start it with `python -m mile` (or `mile` after `pip install -e .`) instead of `python app.py`.
- Launcher and setup scripts moved to `scripts/windows/` and `scripts/macos/`.
- Tests, CI, README and `pyproject.toml` updated for the new layout; libmpv DLL lookup on Windows now searches the project root.

## 1.0.0 - Windows support and cross-platform release

### Added
- Full Windows 10/11 support (Windows Terminal), alongside macOS.
- `Melody_TUI.bat` and `setup_windows.bat`: Windows launcher and one-step setup (Python, yt-dlp, ffmpeg via winget, virtualenv, dependency install, self-check).
- `--doctor` flag and `doctor.py`: checks Python, packages, libmpv, yt-dlp, ffmpeg, chafa and the music folder, and prints a fix for each problem.
- `--version` flag and `_version.py` (single source of the version number).
- libmpv DLL auto-discovery on Windows (project folder, `mpv/`, `PATH`, scoop, Program Files).
- Windows lookup paths for `yt-dlp` and `chafa` (scoop shims, WinGet links).
- GitHub Actions CI on Ubuntu, macOS and Windows (Python 3.11 and 3.12).
- `tests/test_platform.py`: cross-platform behaviour tests.
- `.gitignore`, `.gitattributes` (correct line endings for `.bat` and `.command`).

### Documentation
- README: fix for the macOS "do not have appropriate access privileges" error when opening `Melody_TUI.command`, plus Desktop alias tip.

### Changed
- `MELODY_TUI_AO` environment variable to force the mpv audio output (e.g. `null` without a sound card); tests use it so they pass on CI runners that have no audio device.
- App-level UI tests are skipped when libmpv is not installed instead of failing.
- `kitty` / `iterm2` cover modes automatically fall back to `halfblock` in Windows Terminal, which supports neither protocol.
- yt-dlp output is decoded as UTF-8 (fixes Cyrillic and other non-ASCII titles on Windows).
- Stream User-Agent now matches the host platform.
- `Melody_TUI.command` no longer hardcodes the project path.
- Integration tests skip automatically without libmpv and no longer depend on the terminal they run in.
- `pyproject.toml`: platform-neutral metadata, dynamic version, explicit modules.
- `README.md`: rewritten in English for Windows and macOS.
