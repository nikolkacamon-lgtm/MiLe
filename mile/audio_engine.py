"""mpv / libmpv (python-mpv) audio engine for macOS and Windows.

Provides automatic Homebrew libmpv.dylib lookup on Apple Silicon (/opt/homebrew) and
Intel Mac (/usr/local), thread-safe playback snapshots, smooth seeking, volume/mute
controls, network stream auto-reconnect, and end-of-file event handling.
"""

from __future__ import annotations

import ctypes.util
import os
import re
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class AudioEngineError(RuntimeError):
    """Error raised when initializing or operating the audio engine."""


_DEFAULT_STREAM_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    if sys.platform == "win32"
    else "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_SIGNED_URL_RE = re.compile(r"(https?://[^\s?/]+/[^\s?]*)\?[^\s]+")


def _format_mpv_error(detail: str | None) -> str:
    """Formats concise libmpv errors without flooding the UI with long signed query strings."""
    if not detail:
        return "mpv playback error"
    compact = _SIGNED_URL_RE.sub(r"\1?...", detail).strip()
    if len(compact) > 160:
        compact = compact[:157] + "..."
    return f"mpv playback error: {compact}"


def _configure_mac_libmpv() -> None:
    """Configures libmpv.dylib lookup paths for macOS (Homebrew Apple Silicon / Intel)."""
    if sys.platform != "darwin":
        return

    candidate_dirs = [
        "/opt/homebrew/lib",
        "/opt/homebrew/opt/mpv/lib",
        "/usr/local/lib",
        "/usr/local/opt/mpv/lib",
    ]
    found_dylib: str | None = None
    for directory in candidate_dirs:
        dylib = os.path.join(directory, "libmpv.dylib")
        if os.path.exists(dylib):
            found_dylib = dylib
            current_fallback = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
            if directory not in current_fallback.split(":"):
                os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = (
                    f"{directory}:{current_fallback}" if current_fallback else directory
                )
            break

    if found_dylib is not None:
        original_find_library = ctypes.util.find_library

        def _patched_find_library(name: str) -> str | None:
            resolved = original_find_library(name)
            if resolved:
                return resolved
            if name == "mpv":
                return found_dylib
            return None

        ctypes.util.find_library = _patched_find_library


def _configure_windows_libmpv() -> None:
    """Finds libmpv DLL on Windows (project folder, ./mpv, PATH, scoop, Program Files)."""
    if sys.platform != "win32":
        return

    names = ("mpv-2.dll", "libmpv-2.dll", "mpv-1.dll", "libmpv-1.dll")
    here = Path(__file__).resolve().parent
    root = here.parent  # project root (the folder that contains the mile package)
    dirs: list[Path] = [root, root / "mpv", root / "libmpv", here, here / "mpv"]
    dirs += [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    dirs += [
        Path.home() / "scoop" / "apps" / "mpv" / "current",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "mpv",
        Path(os.environ.get("LOCALAPPDATA", "")) / "mpv",
    ]

    found: Path | None = None
    for directory in dirs:
        for name in names:
            candidate = directory / name
            try:
                if candidate.is_file():
                    found = candidate
                    break
            except OSError:
                continue
        if found is not None:
            break

    if found is None:
        return

    try:
        os.add_dll_directory(str(found.parent))
    except (AttributeError, OSError):
        pass
    os.environ["PATH"] = f"{found.parent}{os.pathsep}{os.environ.get('PATH', '')}"

    original_find_library = ctypes.util.find_library

    def _patched_find_library(name: str) -> str | None:
        if "mpv" in name.lower():
            return str(found)
        return original_find_library(name)

    ctypes.util.find_library = _patched_find_library


_configure_mac_libmpv()
_configure_windows_libmpv()

try:
    import mpv as _mpv  # type: ignore[import-untyped]

    _MPV_IMPORT_ERROR: Exception | None = None
except Exception as exc:  # pragma: no cover
    _mpv = None
    _MPV_IMPORT_ERROR = exc


@dataclass(slots=True)
class PlaybackSnapshot:
    """Snapshot of current playback state used by the TUI."""

    position: float
    duration: float
    paused: bool
    idle: bool
    volume: int
    muted: bool


class AudioEngine:
    """Headless libmpv wrapper for audio playback without video windows or stdout output."""

    def __init__(
        self,
        volume: int = 80,
        muted: bool = False,
        on_track_finished: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        if _mpv is None:
            raise AudioEngineError(
                "Failed to load python-mpv / libmpv. "
                + (
                    "On Windows put libmpv-2.dll (or mpv-2.dll) into the project folder or into ./mpv, "
                    "and run `pip install python-mpv`. "
                    if sys.platform == "win32"
                    else "Install macOS dependencies: `brew install mpv` and `pip install python-mpv`. "
                )
                +
                f"Reason: {_MPV_IMPORT_ERROR}"
            )

        self._lock = threading.RLock()
        self._on_track_finished = on_track_finished
        self._on_error = on_error
        self._pending_seek: float | None = None
        self._current_target: str | None = None
        self._last_duration: float = 0.0
        self._last_position: float = 0.0
        self._load_generation: int = 0
        self._last_mpv_error: str | None = None
        self._shutting_down: bool = False

        # Optional audio output override, e.g. MILE_AO=null for headless machines
        # and CI runners without a sound card (mpv would otherwise fail to open the device).
        mpv_extra: dict[str, Any] = {}
        ao_override = os.environ.get("MILE_AO", "").strip()
        if ao_override:
            mpv_extra["ao"] = ao_override

        try:
            self._player = _mpv.MPV(
                vid="no",
                vo="null",
                audio_display="no",
                terminal=False,
                input_default_bindings=False,
                input_vo_keyboard=False,
                ytdl=False,
                idle=True,
                keep_open="no",
                msg_level="all=error",
                log_handler=self._on_mpv_log,
                cache="yes",
                cache_on_disk="no",
                demuxer_max_bytes="32MiB",
                stream_lavf_o="reconnect=1,reconnect_streamed=1,reconnect_on_network_error=1,reconnect_delay_max=5",
                audio_channels="auto-safe",
                audio_resample_filter_size=32,
                audio_resample_cutoff=0.96,
                audio_pitch_correction=True,
                gapless_audio="weak",
                volume_max=100,
                replaygain="no",
                **mpv_extra,
            )
        except Exception as exc:
            raise AudioEngineError(f"Failed to start libmpv: {exc}") from exc

        self.set_volume(volume)
        self.set_muted(muted)
        self._register_callbacks()

    def _on_mpv_log(self, loglevel: str, component: str, message: str) -> None:
        text = message.strip()
        if not text:
            return
        if loglevel in ("fatal", "error"):
            with self._lock:
                self._last_mpv_error = f"[{component}] {text}"

    def _register_callbacks(self) -> None:
        """Registers libmpv event callbacks (invoked from mpv's background thread)."""

        @self._player.event_callback("file-loaded")
        def _handle_file_loaded(_event: Any) -> None:
            with self._lock:
                target = self._pending_seek
                self._pending_seek = None
            if target is not None and target > 0.0:
                try:
                    dur = float(self._player.duration or 0.0)
                    if dur > 1.0:
                        target = min(target, dur - 1.0)
                    if target > 0.0:
                        self._player.seek(target, reference="absolute")
                except Exception:
                    pass

        @self._player.event_callback("end-file")
        def _handle_end_file(event: Any) -> None:
            with self._lock:
                if self._shutting_down:
                    return
                gen = self._load_generation

            payload = event.get("event") if isinstance(event, dict) else getattr(event, "data", event)
            reason = payload.get("reason") if isinstance(payload, dict) else getattr(payload, "reason", None)

            eof_value = getattr(getattr(_mpv, "MpvEventEndFile", None), "EOF", 0)
            error_value = getattr(getattr(_mpv, "MpvEventEndFile", None), "ERROR", 4)

            if reason in (eof_value, "eof", b"eof", 0):
                with self._lock:
                    if self._shutting_down or gen != self._load_generation:
                        return
                if self._on_track_finished is not None:
                    self._on_track_finished()
            elif reason in (error_value, "error", b"error"):
                with self._lock:
                    if self._shutting_down or gen != self._load_generation:
                        return
                    detail = self._last_mpv_error
                if self._on_error is not None:
                    self._on_error(_format_mpv_error(detail))

    def load(
        self,
        target: Path | str,
        start_pos: float = 0.0,
        paused: bool = False,
        http_headers: dict[str, str] | None = None,
    ) -> None:
        """Loads a local audio file or stream URL without writing audio to disk."""
        target_str = str(target)
        label = target.name if isinstance(target, Path) else target_str

        with self._lock:
            self._load_generation += 1
            self._current_target = target_str
            self._last_position = max(0.0, start_pos)
            self._last_duration = 0.0
            self._last_mpv_error = None
            self._pending_seek = start_pos if start_pos > 0.2 else None

        try:
            is_http = target_str.startswith(("http://", "https://"))
            self._player.user_agent = _DEFAULT_STREAM_UA if is_http else "libmpv"
            self._player.referrer = ""
            if http_headers:
                ua = http_headers.get("User-Agent") or http_headers.get("user-agent")
                ref = http_headers.get("Referer") or http_headers.get("referer")
                if ua:
                    self._player.user_agent = ua
                if ref:
                    self._player.referrer = ref
                extra = [
                    f"{k}: {v}"
                    for k, v in http_headers.items()
                    if k.lower() not in ("user-agent", "referer") and not k.lower().startswith("sec-fetch-")
                ]
                self._player.http_header_fields = extra
            else:
                self._player.http_header_fields = []
            self._player.pause = paused
            self._player.loadfile(target_str, "replace")
        except Exception as exc:
            if self._on_error is not None:
                self._on_error(f"Failed to open {label}: {exc}")

    def play(self) -> None:
        """Resumes playback."""
        try:
            self._player.pause = False
        except Exception:
            pass

    def pause(self) -> None:
        """Pauses playback."""
        try:
            self._player.pause = True
        except Exception:
            pass

    def toggle_pause(self) -> bool:
        """Toggles play/pause and returns the resulting paused state."""
        try:
            current = bool(self._player.pause)
            self._player.pause = not current
            return not current
        except Exception:
            return False

    def stop(self) -> None:
        """Stops playback and transitions mpv into idle state."""
        with self._lock:
            self._load_generation += 1
            self._pending_seek = None
            self._last_position = 0.0
        try:
            self._player.command("stop")
        except Exception:
            pass

    def seek_relative(self, offset_seconds: float) -> None:
        """Seeks relative to the current position by +/- offset_seconds."""
        try:
            if self._player.idle_active:
                return
            snap = self.get_snapshot()
            if snap.duration > 0:
                target = max(0.0, min(snap.duration - 0.1, snap.position + offset_seconds))
                self._player.seek(target, reference="absolute")
                with self._lock:
                    self._last_position = target
            else:
                self._player.seek(offset_seconds, reference="relative")
        except Exception:
            pass

    def seek_absolute(self, target_seconds: float) -> None:
        """Seeks directly to target_seconds."""
        try:
            if self._player.idle_active:
                return
            duration = float(self._player.duration or self._last_duration or 0.0)
            clamped = max(0.0, target_seconds)
            if duration > 0.2:
                clamped = min(duration - 0.1, clamped)
            self._player.seek(clamped, reference="absolute")
            with self._lock:
                self._last_position = clamped
        except Exception:
            pass

    def set_volume(self, volume: int) -> int:
        """Sets volume (0-100) and returns the clamped level."""
        clamped = max(0, min(100, int(volume)))
        try:
            self._player.volume = clamped
        except Exception:
            pass
        return clamped

    def adjust_volume(self, delta: int) -> int:
        """Adjusts volume by delta and returns the new level."""
        try:
            current = int(round(float(self._player.volume or 0)))
        except Exception:
            current = 80
        return self.set_volume(current + delta)

    def set_muted(self, muted: bool) -> bool:
        """Sets mute state."""
        try:
            self._player.mute = bool(muted)
        except Exception:
            pass
        return bool(muted)

    def toggle_mute(self) -> bool:
        """Toggles mute and returns the new state."""
        try:
            new_state = not bool(self._player.mute)
            self._player.mute = new_state
            return new_state
        except Exception:
            return False

    def get_snapshot(self) -> PlaybackSnapshot:
        """Safely reads current playback properties from libmpv."""
        try:
            idle = bool(self._player.idle_active)
            paused = bool(self._player.pause)
            raw_pos = self._player.time_pos
            raw_dur = self._player.duration
            volume = int(round(float(self._player.volume or 0)))
            muted = bool(self._player.mute)
        except Exception:
            with self._lock:
                return PlaybackSnapshot(
                    position=self._last_position,
                    duration=self._last_duration,
                    paused=True,
                    idle=True,
                    volume=80,
                    muted=False,
                )

        with self._lock:
            if raw_dur is not None and raw_dur > 0:
                self._last_duration = float(raw_dur)
            if raw_pos is not None and raw_pos >= 0:
                self._last_position = float(raw_pos)
            elif idle:
                self._last_position = 0.0

            return PlaybackSnapshot(
                position=self._last_position,
                duration=self._last_duration,
                paused=paused,
                idle=idle,
                volume=max(0, min(100, volume)),
                muted=muted,
            )

    def shutdown(self) -> None:
        """Cleanly terminates libmpv on application exit."""
        with self._lock:
            self._shutting_down = True
            self._on_track_finished = None
            self._on_error = None
        try:
            self._player.terminate()
        except Exception:
            pass
