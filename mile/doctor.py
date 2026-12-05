"""Environment self-check for MiLe (`python -m mile --doctor`).

Reports whether everything the player needs is available on this machine:
Python version, Python packages, libmpv, yt-dlp, ffmpeg, chafa, and the music folder.
Output is plain ASCII so it renders correctly in any Windows or macOS console.
"""

from __future__ import annotations

import platform
import shutil
import sys
from importlib import metadata
from pathlib import Path

from ._version import __version__

OK = "[ ok ]"
WARN = "[warn]"
FAIL = "[FAIL]"

_REQUIRED_PACKAGES = ("textual", "python-mpv", "mutagen", "pillow")


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _libmpv_hint() -> str:
    if sys.platform == "win32":
        return (
            "put libmpv-2.dll (or mpv-2.dll) into the project folder or into its 'mpv' subfolder "
            "(download: https://sourceforge.net/projects/mpv-player-windows/files/libmpv/)"
        )
    if sys.platform == "darwin":
        return "run: brew install mpv"
    return "install libmpv with your package manager (e.g. apt install libmpv2)"


def _tool_hint(tool: str) -> str:
    if sys.platform == "win32":
        ids = {"yt-dlp": "yt-dlp.yt-dlp", "ffmpeg": "Gyan.FFmpeg", "chafa": "(optional) scoop install chafa"}
        return f"run: winget install {ids[tool]}" if tool != "chafa" else ids[tool]
    if sys.platform == "darwin":
        return f"run: brew install {tool}"
    return f"install {tool} with your package manager"


def collect_report() -> tuple[list[tuple[str, str, str]], bool]:
    """Returns ((status, title, detail) rows, all_required_ok)."""
    rows: list[tuple[str, str, str]] = []
    required_ok = True

    rows.append((OK, "MiLe", __version__))
    rows.append((OK, "Platform", f"{platform.system()} {platform.release()} ({platform.machine()})"))

    py_ok = sys.version_info >= (3, 11)
    rows.append((OK if py_ok else FAIL, "Python", platform.python_version() + ("" if py_ok else " - need 3.11+")))
    required_ok &= py_ok

    for pkg in _REQUIRED_PACKAGES:
        ver = _package_version(pkg)
        if ver is None:
            rows.append((FAIL, f"package {pkg}", "not installed - run: pip install -r requirements.txt"))
            required_ok = False
        else:
            rows.append((OK, f"package {pkg}", ver))

    try:
        from . import audio_engine

        mpv_error = audio_engine._MPV_IMPORT_ERROR  # noqa: SLF001
        mpv_loaded = audio_engine._mpv is not None  # noqa: SLF001
    except Exception as exc:  # pragma: no cover - defensive
        mpv_loaded, mpv_error = False, exc
    if mpv_loaded:
        rows.append((OK, "libmpv", "loaded"))
    else:
        rows.append((FAIL, "libmpv", f"cannot load ({mpv_error}); {_libmpv_hint()}"))
        required_ok = False

    try:
        from .online import find_yt_dlp_binary

        ytdlp = find_yt_dlp_binary()
    except Exception:  # pragma: no cover - defensive
        ytdlp = shutil.which("yt-dlp")
    if ytdlp:
        rows.append((OK, "yt-dlp", ytdlp))
    else:
        rows.append((WARN, "yt-dlp", f"not found - online search disabled; {_tool_hint('yt-dlp')}"))

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        rows.append((OK, "ffmpeg", ffmpeg))
    else:
        rows.append((WARN, "ffmpeg", f"not found - MP3 export disabled; {_tool_hint('ffmpeg')}"))

    try:
        from .cover_renderer import _find_chafa_binary

        chafa = _find_chafa_binary()
    except Exception:  # pragma: no cover - defensive
        chafa = shutil.which("chafa")
    if chafa:
        rows.append((OK, "chafa", chafa))
    else:
        rows.append((WARN, "chafa", f"not found - optional, half-block covers are used instead; {_tool_hint('chafa')}"))

    try:
        from .config import load_config

        music_dir = load_config().music_path
        if music_dir.is_dir():
            rows.append((OK, "music folder", str(music_dir)))
        else:
            rows.append((WARN, "music folder", f"{music_dir} does not exist - pass --dir <folder>"))
    except Exception as exc:  # pragma: no cover - defensive
        rows.append((WARN, "music folder", f"cannot read config ({exc})"))

    return rows, required_ok


def run_doctor() -> int:
    """Prints the environment report and returns a process exit code (0 = ready to play)."""
    rows, required_ok = collect_report()
    width = max(len(title) for _status, title, _detail in rows)
    print("MiLe environment check\n")
    for status, title, detail in rows:
        print(f"{status} {title.ljust(width)}  {detail}")
    print()
    if required_ok:
        print("Everything required is in place. Start the player with: python -m mile")
        return 0
    print("Some required components are missing - fix the [FAIL] lines above and run --doctor again.")
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(run_doctor())
