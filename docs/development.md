# MiLe development

[MiLe](../README.md) · [Player guide](player-guide.md) · [Changelog](../CHANGELOG.md)

## Run the tests

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

[GitHub Actions](../.github/workflows/ci.yml) runs the tests on Linux, macOS and Windows with Python 3.11 and 3.12. Windows CI installs libmpv and requires the integration test to play a WAV through the audio engine to the end. On local runs, tests that require libmpv can skip when it is unavailable.

```text
mile/                the player (Python package, run with `python -m mile`)
scripts/
  windows/           MiLe.bat, setup_windows.bat
  macos/             MiLe.command, setup_mac.command
assets/              screenshots and repository artwork
docs/                player and developer documentation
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
