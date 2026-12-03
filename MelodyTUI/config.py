"""Configuration and cache path management for the music player.

Stores settings (music folder, volume, last track, playback position, repeat/shuffle
modes, cover rendering backend, and online source) under ~/.config/tui_music_player/.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Any

APP_NAME = "tui_music_player"
DEFAULT_CONFIG_DIR = Path.home() / ".config" / APP_NAME
DEFAULT_CONFIG_FILE = DEFAULT_CONFIG_DIR / "config.json"
DEFAULT_CACHE_FILE = DEFAULT_CONFIG_DIR / "library_cache.json"
DEFAULT_PLAYLISTS_FILE = DEFAULT_CONFIG_DIR / "playlists.json"
DEFAULT_MUSIC_DIR = Path.home() / "Music"


class RepeatMode(str, Enum):
    """Playback repeat modes."""

    OFF = "off"
    ALL = "all"
    ONE = "one"

    def next_mode(self) -> RepeatMode:
        """Cycles to the next repeat mode: off -> all -> one -> off."""
        order = (RepeatMode.OFF, RepeatMode.ALL, RepeatMode.ONE)
        idx = order.index(self)
        return order[(idx + 1) % len(order)]

    @property
    def label(self) -> str:
        """Short label used in the UI status badges."""
        labels = {
            RepeatMode.OFF: "OFF",
            RepeatMode.ALL: "ALL",
            RepeatMode.ONE: "ONE",
        }
        return labels[self]


class CoverBackend(str, Enum):
    """Supported cover-art rendering backends for the terminal."""

    ASCII = "ascii"
    AUTO = "auto"
    KITTY = "kitty"
    ITERM2 = "iterm2"
    CHAFA = "chafa"
    HALFBLOCK = "halfblock"

    def next_backend(self) -> CoverBackend:
        """Cycles to the next cover-art backend."""
        order = (
            CoverBackend.ASCII,
            CoverBackend.AUTO,
            CoverBackend.HALFBLOCK,
            CoverBackend.KITTY,
            CoverBackend.ITERM2,
            CoverBackend.CHAFA,
        )
        idx = order.index(self)
        return order[(idx + 1) % len(order)]


@dataclass(slots=True)
class PlayerConfig:
    """Player configuration and persisted session state."""

    music_dir: str = str(DEFAULT_MUSIC_DIR)
    volume: int = 80
    muted: bool = False
    shuffle: bool = False
    repeat_mode: RepeatMode = RepeatMode.OFF
    last_track: str | None = None
    last_position: float = 0.0
    cover_backend: CoverBackend = CoverBackend.ASCII
    online_source: str = "auto"
    seek_step_short: int = 5
    seek_step_long: int = 15
    cell_aspect_ratio: float = 2.0

    @property
    def music_path(self) -> Path:
        """Expanded absolute path to the local music directory."""
        return Path(self.music_dir).expanduser().resolve()

    def to_dict(self) -> dict[str, Any]:
        """Serializes the config into a JSON-compatible dictionary."""
        data = asdict(self)
        data["repeat_mode"] = self.repeat_mode.value
        data["cover_backend"] = self.cover_backend.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlayerConfig:
        """Builds a validated PlayerConfig from a parsed JSON dictionary."""
        defaults = cls()

        music_dir = str(data.get("music_dir") or defaults.music_dir)

        try:
            volume = int(data.get("volume", defaults.volume))
        except (TypeError, ValueError):
            volume = defaults.volume
        volume = max(0, min(100, volume))

        muted = bool(data.get("muted", defaults.muted))
        shuffle = bool(data.get("shuffle", defaults.shuffle))

        raw_repeat = str(data.get("repeat_mode", defaults.repeat_mode.value)).lower()
        try:
            repeat_mode = RepeatMode(raw_repeat)
        except ValueError:
            repeat_mode = defaults.repeat_mode

        raw_backend = str(data.get("cover_backend", defaults.cover_backend.value)).lower()
        try:
            cover_backend = CoverBackend(raw_backend)
        except ValueError:
            cover_backend = defaults.cover_backend

        raw_online = str(data.get("online_source", defaults.online_source)).lower()
        if raw_online in ("youtube", "ytmusic", "soundcloud"):
            raw_online = "auto"
        online_source = raw_online if raw_online == "auto" else defaults.online_source

        last_track_raw = data.get("last_track")
        last_track = str(last_track_raw) if isinstance(last_track_raw, str) and last_track_raw else None

        try:
            last_position = max(0.0, float(data.get("last_position", defaults.last_position)))
        except (TypeError, ValueError):
            last_position = 0.0

        try:
            seek_short = max(1, min(60, int(data.get("seek_step_short", defaults.seek_step_short))))
        except (TypeError, ValueError):
            seek_short = defaults.seek_step_short

        try:
            seek_long = max(seek_short, min(120, int(data.get("seek_step_long", defaults.seek_step_long))))
        except (TypeError, ValueError):
            seek_long = defaults.seek_step_long

        try:
            cell_aspect = float(data.get("cell_aspect_ratio", defaults.cell_aspect_ratio))
            if not (1.0 <= cell_aspect <= 3.5):
                cell_aspect = defaults.cell_aspect_ratio
        except (TypeError, ValueError):
            cell_aspect = defaults.cell_aspect_ratio

        return cls(
            music_dir=music_dir,
            volume=volume,
            muted=muted,
            shuffle=shuffle,
            repeat_mode=repeat_mode,
            last_track=last_track,
            last_position=last_position,
            cover_backend=cover_backend,
            online_source=online_source,
            seek_step_short=seek_short,
            seek_step_long=seek_long,
            cell_aspect_ratio=cell_aspect,
        )


def atomic_write_json(path: Path, payload: Any) -> None:
    """Atomically writes JSON to disk via a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def load_config(config_path: Path = DEFAULT_CONFIG_FILE) -> PlayerConfig:
    """Loads configuration from JSON or creates defaults on missing/invalid file."""
    if not config_path.exists():
        cfg = PlayerConfig()
        try:
            save_config(cfg, config_path)
        except OSError:
            pass
        return cfg

    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return PlayerConfig.from_dict(raw)
    except (OSError, json.JSONDecodeError):
        pass
    return PlayerConfig()


def save_config(config: PlayerConfig, config_path: Path = DEFAULT_CONFIG_FILE) -> None:
    """Saves the player configuration to disk."""
    atomic_write_json(config_path, config.to_dict())
