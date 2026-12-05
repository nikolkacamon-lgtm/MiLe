"""Cross-platform behaviour tests (macOS / Windows) that need no real audio device."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
for _path in (str(PROJECT_ROOT), str(TESTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import test_core  # noqa: E402,F401  (installs lightweight dependency stubs when needed)
from mile.cover_renderer import TerminalProtocol, detect_terminal_protocol  # noqa: E402


class WindowsTerminalCoverTests(unittest.TestCase):
    def test_kitty_and_iterm2_fall_back_in_windows_terminal(self) -> None:
        env = {"WT_SESSION": "abc-123"}
        self.assertEqual(detect_terminal_protocol("kitty", env), TerminalProtocol.HALFBLOCK)
        self.assertEqual(detect_terminal_protocol("iterm2", env), TerminalProtocol.HALFBLOCK)

    def test_wezterm_on_windows_keeps_kitty(self) -> None:
        env = {"WT_SESSION": "abc-123", "TERM_PROGRAM": "WezTerm"}
        self.assertEqual(detect_terminal_protocol("kitty", env), TerminalProtocol.KITTY)

    def test_explicit_protocols_unchanged_elsewhere(self) -> None:
        self.assertEqual(detect_terminal_protocol("kitty", {}), TerminalProtocol.KITTY)
        self.assertEqual(detect_terminal_protocol("iterm2", {}), TerminalProtocol.ITERM2)
        self.assertEqual(detect_terminal_protocol("halfblock", {"WT_SESSION": "x"}), TerminalProtocol.HALFBLOCK)

    def test_windows_terminal_auto_uses_chafa_or_halfblock(self) -> None:
        env = {"WT_SESSION": "abc-123"}
        with patch("mile.cover_renderer.shutil.which", return_value=None), patch(
            "mile.cover_renderer.os.path.isfile", return_value=False
        ):
            self.assertEqual(detect_terminal_protocol("auto", env), TerminalProtocol.HALFBLOCK)
        with patch("mile.cover_renderer.shutil.which", return_value=r"C:\tools\chafa.exe"):
            self.assertEqual(detect_terminal_protocol("auto", env), TerminalProtocol.CHAFA)


class BinaryLookupTests(unittest.TestCase):
    def test_yt_dlp_found_on_path(self) -> None:
        from mile.online import find_yt_dlp_binary

        with patch("mile.online.shutil.which", return_value="/somewhere/yt-dlp"):
            self.assertEqual(find_yt_dlp_binary(), "/somewhere/yt-dlp")

    def test_yt_dlp_missing_returns_none(self) -> None:
        from mile.online import find_yt_dlp_binary

        with patch("mile.online.shutil.which", return_value=None), patch("mile.online.os.path.isfile", return_value=False):
            self.assertIsNone(find_yt_dlp_binary())


class DoctorTests(unittest.TestCase):
    def test_report_has_core_rows(self) -> None:
        from mile.doctor import collect_report

        rows, _ok = collect_report()
        titles = {title for _status, title, _detail in rows}
        for expected in ("MiLe", "Platform", "Python", "libmpv", "yt-dlp", "ffmpeg", "music folder"):
            self.assertIn(expected, titles)

    def test_report_is_pure_ascii(self) -> None:
        from mile.doctor import collect_report

        rows, _ok = collect_report()
        for status, title, detail in rows:
            f"{status}{title}".encode("ascii")  # status and title must be ASCII-safe for cp1252 consoles

    def test_version_is_semver_like(self) -> None:
        from mile._version import __version__

        self.assertRegex(__version__, r"^\d+\.\d+\.\d+")


class AudioOutputOverrideTests(unittest.TestCase):
    def test_ao_override_is_passed_to_mpv(self) -> None:
        from mile import audio_engine

        captured: dict[str, object] = {}

        class FakeMPV:
            def __init__(self, **kwargs: object) -> None:
                captured.update(kwargs)

            def event_callback(self, *_args: object, **_kwargs: object):  # noqa: ANN202
                return lambda func: func

            def __setattr__(self, name: str, value: object) -> None:
                object.__setattr__(self, name, value)

        fake_module = type("FakeMpvModule", (), {"MPV": FakeMPV})
        with patch.object(audio_engine, "_mpv", fake_module), patch.dict("os.environ", {"MILE_AO": "null"}):
            audio_engine.AudioEngine()
        self.assertEqual(captured.get("ao"), "null")

    def test_no_ao_override_by_default(self) -> None:
        from mile import audio_engine

        captured: dict[str, object] = {}

        class FakeMPV:
            def __init__(self, **kwargs: object) -> None:
                captured.update(kwargs)

            def event_callback(self, *_args: object, **_kwargs: object):  # noqa: ANN202
                return lambda func: func

        fake_module = type("FakeMpvModule", (), {"MPV": FakeMPV})
        env = {k: v for k, v in __import__("os").environ.items() if k != "MILE_AO"}
        with patch.object(audio_engine, "_mpv", fake_module), patch.dict("os.environ", env, clear=True):
            audio_engine.AudioEngine()
        self.assertNotIn("ao", captured)


class ArgParseTests(unittest.TestCase):
    def test_version_and_doctor_flags_registered(self) -> None:
        try:
            from mile.app import parse_args
        except ImportError:
            self.skipTest("textual not installed")
        self.assertTrue(parse_args(["--doctor"]).doctor)
        self.assertTrue(parse_args(["--version"]).version)


if __name__ == "__main__":
    unittest.main()
