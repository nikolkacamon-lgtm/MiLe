"""Music library scanning, JSON metadata caching, playback queue, and custom playlists.

Scans a music folder (~/Music by default), caches track metadata using mtime_ns and
file size invalidation, manages shuffle/repeat playback queues, and persists custom
user playlists under ~/.config/tui_music_player/.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

from .config import DEFAULT_CACHE_FILE, DEFAULT_PLAYLISTS_FILE, RepeatMode, atomic_write_json
from .metadata import SUPPORTED_EXTENSIONS, TrackMetadata, read_metadata


class MusicLibrary:
    """Audio library scanner and JSON metadata cache manager."""

    def __init__(self, cache_path: Path = DEFAULT_CACHE_FILE) -> None:
        self.cache_path = cache_path

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        if not self.cache_path.exists():
            return {}
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except (OSError, json.JSONDecodeError):
            pass
        return {}

    def _discover_audio_files(self, music_dir: Path) -> list[Path]:
        """Recursively discovers supported audio files while skipping hidden/AppleDouble (._*) entries."""
        if not music_dir.exists() or not music_dir.is_dir():
            return []

        found: list[Path] = []
        for root, dirs, files in os.walk(music_dir, followlinks=True):
            # Skip hidden macOS/repo directories (.Trashes, .git, etc.)
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for filename in sorted(files):
                if filename.startswith("."):
                    continue
                path = Path(root) / filename
                if path.suffix.lower() in SUPPORTED_EXTENSIONS:
                    found.append(path)
        return found

    def scan(self, music_dir: Path, force_rescan: bool = False) -> list[TrackMetadata]:
        """Scans music_dir, reusing cached metadata for unmodified files."""
        resolved_dir = music_dir.expanduser().resolve()
        files = self._discover_audio_files(resolved_dir)
        old_cache = {} if force_rescan else self._load_cache()

        tracks: list[TrackMetadata] = []
        new_cache: dict[str, dict[str, Any]] = {}
        cache_dirty = force_rescan

        for file_path in files:
            key = str(file_path.resolve())
            try:
                stat = file_path.stat()
            except OSError:
                continue

            cached_entry = old_cache.get(key)
            if (
                isinstance(cached_entry, dict)
                and cached_entry.get("mtime_ns") == stat.st_mtime_ns
                and cached_entry.get("size") == stat.st_size
            ):
                try:
                    meta = TrackMetadata.from_dict(cached_entry)
                    tracks.append(meta)
                    new_cache[key] = cached_entry
                    continue
                except Exception:
                    pass

            try:
                meta = read_metadata(file_path.resolve())
                tracks.append(meta)
                new_cache[key] = meta.to_dict()
                cache_dirty = True
            except OSError:
                continue

        if len(new_cache) != len(old_cache):
            cache_dirty = True

        tracks.sort(
            key=lambda t: (
                t.artist.casefold(),
                t.album.casefold(),
                t.track_number if t.track_number is not None else 9999,
                t.title.casefold(),
                t.path,
            )
        )

        if cache_dirty or not self.cache_path.exists():
            try:
                atomic_write_json(self.cache_path, new_cache)
            except OSError:
                pass

        return tracks


def filter_track_indices(tracks: list[TrackMetadata], query: str) -> list[int]:
    """Returns indices of tracks matching the space-separated filter tokens."""
    cleaned = query.strip().casefold()
    if not cleaned:
        return list(range(len(tracks)))

    tokens = cleaned.split()
    matched: list[int] = []
    for idx, track in enumerate(tracks):
        haystack = f"{track.title} {track.artist} {track.album} {track.codec}".casefold()
        if all(token in haystack for token in tokens):
            matched.append(idx)
    return matched


class PlaybackQueue:
    """Manages active track selection, playback history, shuffle, and repeat modes."""

    def __init__(
        self,
        shuffle: bool = False,
        repeat_mode: RepeatMode = RepeatMode.OFF,
    ) -> None:
        self.tracks: list[TrackMetadata] = []
        self.current_index: int | None = None
        self.shuffle: bool = shuffle
        self.repeat_mode: RepeatMode = repeat_mode
        self.history: list[int] = []
        self._shuffle_order: list[int] = []
        self._shuffle_pos: int = -1

    def set_tracks(self, tracks: list[TrackMetadata], keep_path: str | None = None) -> None:
        """Replaces the track list while preserving the selected track path if possible."""
        self.tracks = list(tracks)
        self.history.clear()
        self.current_index = None

        if keep_path and self.tracks:
            for idx, track in enumerate(self.tracks):
                if track.path == keep_path:
                    self.current_index = idx
                    break

        self._rebuild_shuffle_order(anchor_index=self.current_index)

    def _rebuild_shuffle_order(self, anchor_index: int | None = None, avoid_first: int | None = None) -> None:
        total = len(self.tracks)
        if total == 0:
            self._shuffle_order = []
            self._shuffle_pos = -1
            return

        indices = list(range(total))
        random.shuffle(indices)

        if anchor_index is not None and anchor_index in indices:
            indices.remove(anchor_index)
            indices.insert(0, anchor_index)
            self._shuffle_pos = 0
        else:
            if avoid_first is not None and total > 1 and indices[0] == avoid_first:
                indices.append(indices.pop(0))
            self._shuffle_pos = 0 if self.current_index is not None else -1

        self._shuffle_order = indices

    def current_track(self) -> TrackMetadata | None:
        """Returns the currently selected track or None."""
        if self.current_index is None or not (0 <= self.current_index < len(self.tracks)):
            return None
        return self.tracks[self.current_index]

    def select_index(self, index: int, record_history: bool = True) -> TrackMetadata | None:
        """Selects a track by index in the queue."""
        if not (0 <= index < len(self.tracks)):
            return None
        if record_history and self.current_index is not None and self.current_index != index:
            self._push_history(self.current_index)
        self.current_index = index

        if self.shuffle:
            self._rebuild_shuffle_order(anchor_index=index)
        return self.tracks[index]

    def select_path(self, path: str) -> TrackMetadata | None:
        """Selects a track matching the given file path or URL."""
        for idx, track in enumerate(self.tracks):
            if track.path == path:
                return self.select_index(idx, record_history=False)
        return None

    def _push_history(self, index: int) -> None:
        self.history.append(index)
        if len(self.history) > 200:
            del self.history[0]

    def set_shuffle(self, enabled: bool) -> bool:
        """Enables or disables shuffle playback."""
        self.shuffle = bool(enabled)
        if self.shuffle:
            self._rebuild_shuffle_order(anchor_index=self.current_index)
        return self.shuffle

    def toggle_shuffle(self) -> bool:
        """Toggles shuffle and returns the new state."""
        return self.set_shuffle(not self.shuffle)

    def cycle_repeat(self) -> RepeatMode:
        """Cycles repeat mode: off -> all -> one -> off."""
        self.repeat_mode = self.repeat_mode.next_mode()
        return self.repeat_mode

    def next_track(self, manual: bool = False) -> TrackMetadata | None:
        """Returns the next track honoring shuffle and repeat_mode."""
        total = len(self.tracks)
        if total == 0:
            return None

        if not manual and self.repeat_mode == RepeatMode.ONE and self.current_index is not None:
            return self.tracks[self.current_index]

        if self.current_index is None:
            target = self._shuffle_order[0] if (self.shuffle and self._shuffle_order) else 0
            return self.select_index(target, record_history=False)

        if self.shuffle:
            if not self._shuffle_order:
                self._rebuild_shuffle_order(anchor_index=self.current_index)
            if self._shuffle_pos + 1 < len(self._shuffle_order):
                self._push_history(self.current_index)
                self._shuffle_pos += 1
                self.current_index = self._shuffle_order[self._shuffle_pos]
                return self.tracks[self.current_index]
            if self.repeat_mode == RepeatMode.ALL:
                self._push_history(self.current_index)
                self._rebuild_shuffle_order(avoid_first=self.current_index)
                self._shuffle_pos = 0
                self.current_index = self._shuffle_order[0]
                return self.tracks[self.current_index]
            return None

        if self.current_index + 1 < total:
            self._push_history(self.current_index)
            self.current_index += 1
            return self.tracks[self.current_index]

        if self.repeat_mode == RepeatMode.ALL:
            self._push_history(self.current_index)
            self.current_index = 0
            return self.tracks[0]

        return None

    def previous_track(self) -> TrackMetadata | None:
        """Returns the previous track from history or steps backward in the queue."""
        total = len(self.tracks)
        if total == 0:
            return None

        while self.history:
            prev_idx = self.history.pop()
            if 0 <= prev_idx < total:
                self.current_index = prev_idx
                if self.shuffle and prev_idx in self._shuffle_order:
                    self._shuffle_pos = self._shuffle_order.index(prev_idx)
                return self.tracks[prev_idx]

        if self.current_index is None:
            return self.select_index(0, record_history=False)

        if self.shuffle and self._shuffle_order:
            if self._shuffle_pos > 0:
                self._shuffle_pos -= 1
            elif self.repeat_mode == RepeatMode.ALL:
                self._shuffle_pos = len(self._shuffle_order) - 1
            self.current_index = self._shuffle_order[self._shuffle_pos]
            return self.tracks[self.current_index]

        if self.current_index > 0:
            self.current_index -= 1
        elif self.repeat_mode == RepeatMode.ALL:
            self.current_index = total - 1
        return self.tracks[self.current_index]


class PlaylistStore:
    """Persistent store for custom user playlists and saved tracks under ~/.config/."""

    DEFAULT_NAME = "Favorites"

    def __init__(self, file_path: Path = DEFAULT_PLAYLISTS_FILE) -> None:
        self.file_path = file_path
        self.active_playlist: str = self.DEFAULT_NAME
        self.playlists: dict[str, list[TrackMetadata]] = {self.DEFAULT_NAME: []}
        self.load()

    def load(self) -> None:
        """Loads playlists from JSON (initializes default playlist on missing/corrupt file)."""
        if not self.file_path.exists():
            self.playlists = {self.DEFAULT_NAME: []}
            self.active_playlist = self.DEFAULT_NAME
            return

        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return

        if not isinstance(raw, dict):
            return

        raw_lists = raw.get("playlists")
        loaded: dict[str, list[TrackMetadata]] = {}
        if isinstance(raw_lists, dict):
            for name, items in raw_lists.items():
                if not isinstance(name, str) or not name.strip() or not isinstance(items, list):
                    continue
                tracks: list[TrackMetadata] = []
                for entry in items:
                    if isinstance(entry, dict) and entry.get("path"):
                        try:
                            tracks.append(TrackMetadata.from_dict(entry))
                        except Exception:
                            continue
                loaded[name.strip()] = tracks

        if not loaded:
            loaded[self.DEFAULT_NAME] = []

        self.playlists = loaded
        raw_active = raw.get("active_playlist")
        if isinstance(raw_active, str) and raw_active in self.playlists:
            self.active_playlist = raw_active
        else:
            self.active_playlist = next(iter(self.playlists))

    def save(self) -> None:
        """Atomically writes all playlists to disk."""
        payload = {
            "active_playlist": self.active_playlist,
            "playlists": {
                name: [track.to_dict() for track in tracks]
                for name, tracks in self.playlists.items()
            },
        }
        try:
            atomic_write_json(self.file_path, payload)
        except OSError:
            pass

    def names(self) -> list[str]:
        """Returns all playlist names in order."""
        return list(self.playlists.keys())

    def get_tracks(self, name: str | None = None) -> list[TrackMetadata]:
        """Returns a copy of tracks in the specified or active playlist."""
        target = name or self.active_playlist
        return list(self.playlists.get(target, []))

    def select_playlist(self, name: str) -> bool:
        """Sets an existing playlist as active."""
        if name not in self.playlists:
            return False
        self.active_playlist = name
        self.save()
        return True

    def cycle_playlist(self, step: int = 1) -> str:
        """Cycles the active playlist forward or backward."""
        all_names = self.names()
        if not all_names:
            return self.DEFAULT_NAME
        cur = all_names.index(self.active_playlist) if self.active_playlist in all_names else 0
        nxt = all_names[(cur + step) % len(all_names)]
        self.active_playlist = nxt
        self.save()
        return nxt

    def create_playlist(self, name: str) -> bool:
        """Creates a new playlist and selects it as active."""
        cleaned = name.strip()
        if not cleaned:
            return False
        if cleaned not in self.playlists:
            self.playlists[cleaned] = []
        self.active_playlist = cleaned
        self.save()
        return True

    def delete_playlist(self, name: str) -> bool:
        """Deletes a playlist when more than one playlist remains."""
        if name not in self.playlists or len(self.playlists) <= 1:
            return False
        del self.playlists[name]
        if self.active_playlist == name:
            self.active_playlist = next(iter(self.playlists))
        self.save()
        return True

    def add_track(self, track: TrackMetadata, playlist_name: str | None = None) -> bool:
        """Adds a track to the playlist without duplicating paths. Returns True if added."""
        target = playlist_name or self.active_playlist
        if target not in self.playlists:
            self.playlists[target] = []
        items = self.playlists[target]
        if any(t.path == track.path for t in items):
            return False
        items.append(TrackMetadata.from_dict(track.to_dict()))
        self.save()
        return True

    def remove_track(self, index: int, playlist_name: str | None = None) -> bool:
        """Removes a track by index from the playlist."""
        target = playlist_name or self.active_playlist
        items = self.playlists.get(target)
        if not items or not (0 <= index < len(items)):
            return False
        items.pop(index)
        self.save()
        return True

    def move_track(self, index: int, delta: int, playlist_name: str | None = None) -> int:
        """Moves a track up or down in the playlist and returns its new index."""
        target = playlist_name or self.active_playlist
        items = self.playlists.get(target)
        if not items or not (0 <= index < len(items)):
            return index
        new_idx = max(0, min(len(items) - 1, index + delta))
        if new_idx != index:
            item = items.pop(index)
            items.insert(new_idx, item)
            self.save()
        return new_idx
