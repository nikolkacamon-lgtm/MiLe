"""Main Textual TUI music player application in a borderless pure-black ASCII theme.

Main screen layout:
- Top bar: [= TRACKS] launcher button, active track status line, and [ ? ] help button;
- Left stage: 3-axis (X, Y, Z) rotating 3D disc filled with track cover art
  (spins during playback and freezes on pause/stop);
- Right stage: lyrics viewer (active lyric highlighted and larger in the center,
  past and upcoming lines dimmer);
- Bottom bar: clickable ASCII seek bar and volume/shuffle/repeat status badges.

Local library browsing, playlists, and music-only online search (YouTube Music Songs
and SoundCloud tracks streamed via libmpv in RAM) open via [= TRACKS] or Tab / o / /.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
import textwrap
from pathlib import Path
from typing import Any, TypeVar

from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.css.query import NoMatches
from textual.message import Message
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Input, Static
from textual.widgets.data_table import RowDoesNotExist

_WidgetT = TypeVar("_WidgetT", bound=Widget)

from .audio_engine import AudioEngine, AudioEngineError, PlaybackSnapshot
from .config import CoverBackend, PlayerConfig, RepeatMode, load_config, save_config
from .cover_renderer import CoverRenderer, PreparedCover, TerminalProtocol
from .library import MusicLibrary, PlaybackQueue, PlaylistStore, filter_track_indices
from .lyrics import LyricsData, load_lyrics_for_track
from .metadata import TrackMetadata, extract_cover_bytes, format_seconds
from .online import (
    OnlineSearchError,
    download_online_track,
    fetch_online_lyrics,
    fetch_url_bytes,
    resolve_online_stream,
    search_online_tracks,
)


class ClickableLabel(Static):
    """Compact clickable ASCII label/button."""

    class Pressed(Message):
        def __init__(self, control_id: str) -> None:
            self.control_id = control_id
            super().__init__()

    def on_click(self, _event: events.Click) -> None:
        if self.id:
            self.post_message(self.Pressed(self.id))


class SeekBar(Static):
    """Clickable ASCII timeline bar with mouse drag seeking."""

    class SeekRequested(Message):
        """Requests seeking to a fraction of track duration [0.0..1.0]."""

        def __init__(self, ratio: float) -> None:
            self.ratio = ratio
            super().__init__()

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._position: float = 0.0
        self._duration: float = 0.0
        self._paused: bool = True
        self._idle: bool = True
        self._bar_start_x: int = 0
        self._bar_width: int = 1
        self._dragging: bool = False

    def update_progress(self, position: float, duration: float, paused: bool, idle: bool) -> None:
        """Updates playback progress and triggers redraw only when values change."""
        if (
            abs(position - self._position) < 0.05
            and abs(duration - self._duration) < 0.05
            and paused == self._paused
            and idle == self._idle
        ):
            return
        self._position = max(0.0, position)
        self._duration = max(0.0, duration)
        self._paused = paused
        self._idle = idle
        self.refresh()

    def render(self) -> Text:
        total_width = max(24, self.content_size.width or 60)
        icon = "[.]" if self._idle else ("[||]" if self._paused else "[>]")
        pos_str = format_seconds(self._position)
        dur_str = format_seconds(self._duration)
        prefix = f"{icon} {pos_str} ["
        suffix = f"] {dur_str}"

        bar_width = max(6, total_width - len(prefix) - len(suffix))
        self._bar_start_x = len(prefix)
        self._bar_width = bar_width

        ratio = min(1.0, max(0.0, self._position / self._duration)) if self._duration > 0 else 0.0
        filled = int(round(ratio * max(0, bar_width - 1))) if self._duration > 0 else 0

        text = Text()
        icon_style = Style(
            color="#ffffff" if not self._paused and not self._idle else "#8a8a8a",
            bgcolor="#000000",
            bold=True,
        )
        text.append(icon, style=icon_style)
        text.append(f" {pos_str} ", style=Style(color="#e5e5e5", bgcolor="#000000", bold=True))
        text.append("[", style=Style(color="#666666", bgcolor="#000000"))

        if filled > 0:
            text.append("=" * filled, style=Style(color="#ffffff", bgcolor="#000000"))
        text.append("*", style=Style(color="#ffffff", bgcolor="#000000", bold=True))
        remaining = max(0, bar_width - filled - 1)
        if remaining > 0:
            text.append("-" * remaining, style=Style(color="#383838", bgcolor="#000000"))

        text.append("]", style=Style(color="#666666", bgcolor="#000000"))
        text.append(f" {dur_str}", style=Style(color="#999999", bgcolor="#000000"))
        return text

    def _emit_seek_for_x(self, x: int) -> None:
        if self._duration <= 0:
            return
        local_x = x - self._bar_start_x
        ratio = max(0.0, min(1.0, local_x / max(1, self._bar_width - 1)))
        self.post_message(self.SeekRequested(ratio))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 1:
            self._dragging = True
            self.capture_mouse()
            self._emit_seek_for_x(event.x)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self._dragging:
            self._emit_seek_for_x(event.x)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._dragging:
            self._dragging = False
            self.release_mouse()


class DiscCoverWidget(Static):
    """3-axis rotating 3D ASCII disc widget filled with track cover art."""

    class TogglePlayRequested(Message):
        pass

    _REST_AX = 0.22
    _REST_AY = -0.18
    _REST_AZ = 0.0
    _TAU = math.tau

    def __init__(self, renderer: CoverRenderer, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._renderer = renderer
        self._cover_bytes: bytes | None = None
        self._prepared: PreparedCover | None = None
        self._track_key: str = ""
        self._ax: float = self._REST_AX
        self._ay: float = self._REST_AY
        self._az: float = self._REST_AZ
        self._spinning: bool = False
        self._modal_blocked: bool = False
        self._last_native_sig: tuple[Any, ...] | None = None
        self._last_region_tuple: tuple[int, int, int, int] | None = None

    @property
    def angles(self) -> tuple[float, float, float]:
        """Current 3D rotation angles (X, Y, Z) in radians."""
        return (self._ax, self._ay, self._az)

    def _is_headless(self) -> bool:
        return bool(getattr(self.app, "is_headless", False))

    def _uses_native_protocol(self) -> bool:
        return (
            self._renderer.protocol.is_native_graphic
            and not self._is_headless()
            and self._cover_bytes is not None
        )

    def _write_raw(self, payload: str) -> None:
        if not payload or self._is_headless():
            return
        driver = getattr(self.app, "_driver", None)
        if driver is not None and hasattr(driver, "write"):
            try:
                driver.write(payload)
                return
            except Exception:
                pass
        try:
            sys.__stdout__.write(payload)
            sys.__stdout__.flush()
        except Exception:
            pass

    def set_cover(
        self,
        track_key: str,
        cover_bytes: bytes | None,
        *,
        reset_pose: bool = True,
    ) -> None:
        """Updates cover artwork texture and optionally resets 3D disc pose."""
        self._track_key = track_key
        self._cover_bytes = cover_bytes
        self._prepared = self._renderer.prepare_cover(cover_bytes)
        if reset_pose:
            self._ax = self._REST_AX
            self._ay = self._REST_AY
            self._az = self._REST_AZ
        self._last_native_sig = None
        self._rebuild_frames_and_refresh(force=True)

    def set_spinning(self, spinning: bool) -> None:
        """Starts or pauses 3-axis disc rotation immediately."""
        was_spinning = self._spinning
        self._spinning = spinning
        if spinning and not was_spinning and self.is_mounted:
            self.advance_spin()

    def advance_spin(self) -> None:
        """Advances X, Y, and Z rotation angles while playback is active (25 FPS)."""
        if not self._spinning or self._modal_blocked or self._uses_native_protocol():
            return
        self._ax = (self._ax + 0.025) % self._TAU
        self._ay = (self._ay + 0.038) % self._TAU
        self._az = (self._az + 0.058) % self._TAU
        self._render_current_pose()

    def set_modal_blocked(self, blocked: bool) -> None:
        """Clears or restores native terminal graphics when a modal opens or closes."""
        self._modal_blocked = blocked
        if blocked:
            self.clear_native()
        else:
            self._last_native_sig = None
            self._rebuild_frames_and_refresh(force=True)

    def clear_native(self) -> None:
        """Clears native Kitty/iTerm2 overlay images."""
        if self._renderer.protocol.is_native_graphic:
            seq = self._renderer.clear_sequence(self._last_region_tuple)
            if seq:
                self._write_raw(seq)
        self._last_native_sig = None

    def _render_current_pose(self) -> None:
        if not self.is_mounted:
            return
        region = self.content_region
        box_w = max(8, region.width)
        box_h = max(5, region.height)
        halfblock = self._renderer.protocol == TerminalProtocol.HALFBLOCK
        frame = self._renderer.render_3d_disc(
            self._prepared,
            box_width=box_w,
            box_height=box_h,
            ax=self._ax,
            ay=self._ay,
            az=self._az,
            colored=True,
            halfblock=halfblock,
        )
        self.update(frame)

    def _rebuild_frames_and_refresh(self, force: bool = False) -> None:
        if not self.is_mounted:
            return
        region = self.content_region
        box_w = max(8, region.width)
        box_h = max(5, region.height)

        if self._uses_native_protocol():
            blank = "\n".join(" " * box_w for _ in range(box_h))
            self.update(Text(blank))
            self.call_after_refresh(self._flush_native, force)
            return

        self.clear_native()
        self._render_current_pose()

    def refresh_cover(self, force: bool = False) -> None:
        self._rebuild_frames_and_refresh(force=force)

    def _flush_native(self, force: bool = False) -> None:
        if (
            not self.is_mounted
            or self._modal_blocked
            or self._is_headless()
            or not self._renderer.protocol.is_native_graphic
            or self._cover_bytes is None
        ):
            return

        region = self.content_region
        if region.width < 2 or region.height < 1:
            return

        sig = (
            self._track_key,
            region.x,
            region.y,
            region.width,
            region.height,
            self._renderer.protocol.value,
        )
        if not force and sig == self._last_native_sig:
            return

        result = self._renderer.render(
            self._cover_bytes,
            region.width,
            region.height,
            region_x=region.x,
            region_y=region.y,
        )
        if result.escape_sequence:
            self._write_raw(result.escape_sequence)
            self._last_native_sig = sig
            self._last_region_tuple = (region.x, region.y, region.width, region.height)

    def on_click(self, _event: events.Click) -> None:
        self.post_message(self.TogglePlayRequested())

    def on_resize(self, _event: events.Resize) -> None:
        self._last_native_sig = None
        self._rebuild_frames_and_refresh(force=True)

    def on_unmount(self) -> None:
        self.clear_native()


class CenteredLyricsView(Static):
    """Centered lyrics panel: active lyric line and active sung word stand out cleanly."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._lyrics: LyricsData = LyricsData(lines=[], is_synced=False, source="none")
        self._active_idx: int | None = None
        self._active_word_idx: int | None = None
        self._manual_idx: int = 0
        self._has_track: bool = False

    def set_lyrics(self, lyrics: LyricsData, has_track: bool = True) -> None:
        """Loads lyrics and resets line/word focus to the beginning."""
        self._lyrics = lyrics
        self._has_track = has_track
        self._active_idx = 0 if (not lyrics.is_synced and not lyrics.is_empty) else None
        self._active_word_idx = None
        self._manual_idx = 0
        self.refresh()

    def update_position(self, position: float) -> None:
        """Updates active line and currently sung word for the current playback timestamp."""
        if not self._lyrics.is_synced or self._lyrics.is_empty:
            return
        new_idx = self._lyrics.active_index(position)
        new_word = self._lyrics.active_word_index(new_idx, position)
        if new_idx != self._active_idx or new_word != self._active_word_idx:
            self._active_idx = new_idx
            self._active_word_idx = new_word
            self.refresh()

    def on_mouse_scroll_up(self, _event: events.MouseScrollUp) -> None:
        if not self._lyrics.is_synced and not self._lyrics.is_empty:
            self._manual_idx = max(0, self._manual_idx - 1)
            self._active_idx = self._manual_idx
            self.refresh()

    def on_mouse_scroll_down(self, _event: events.MouseScrollDown) -> None:
        if not self._lyrics.is_synced and not self._lyrics.is_empty:
            self._manual_idx = min(len(self._lyrics.lines) - 1, self._manual_idx + 1)
            self._active_idx = self._manual_idx
            self.refresh()

    def _distance_style(self, distance: int) -> Style:
        if distance <= 1:
            return Style(color="#828282", bgcolor="#000000")
        if distance == 2:
            return Style(color="#5e5e5e", bgcolor="#000000")
        if distance == 3:
            return Style(color="#444444", bgcolor="#000000")
        if distance == 4:
            return Style(color="#303030", bgcolor="#000000")
        return Style(color="#202020", bgcolor="#000000")

    def _format_center_word_rows(
        self,
        raw_text: str,
        width: int,
    ) -> tuple[str, list[list[tuple[int, str]]]]:
        """Builds centered rows of (word_index, display_word) segments for word highlighting."""
        clean = raw_text.strip() or "..."
        tokens = clean.split()
        if not tokens:
            return (" ", [[(0, "...")]])

        inner_max = max(14, width - 4)
        spaced_words = [(idx, " ".join(ch for ch in tok.upper())) for idx, tok in enumerate(tokens)]
        spaced_len = sum(len(w) for _, w in spaced_words) + 3 * max(0, len(spaced_words) - 1)
        if spaced_len <= inner_max:
            return ("   ", [spaced_words])

        rows: list[list[tuple[int, str]]] = []
        cur_row: list[tuple[int, str]] = []
        cur_len = 0
        for idx, tok in enumerate(tokens):
            word = tok.upper()
            needed = len(word) if not cur_row else (len(word) + 1)
            if cur_row and cur_len + needed > inner_max and len(rows) < 1:
                rows.append(cur_row)
                cur_row = [(idx, word)]
                cur_len = len(word)
            else:
                if not cur_row or cur_len + needed <= inner_max:
                    cur_row.append((idx, word))
                    cur_len += needed
        if cur_row:
            rows.append(cur_row)
        return (" ", rows)

    def _append_centered_line(self, canvas: Text, line: str, width: int, style: Style) -> None:
        clipped = line[: max(1, width - 2)]
        left_pad = max(0, (width - len(clipped)) // 2)
        right_pad = max(0, width - left_pad - len(clipped))
        black = Style(color="#000000", bgcolor="#000000")
        if left_pad:
            canvas.append(" " * left_pad, style=black)
        canvas.append(clipped, style=style)
        if right_pad:
            canvas.append(" " * right_pad, style=black)

    def _append_active_words_line(
        self,
        canvas: Text,
        segments: list[tuple[int, str]],
        sep: str,
        width: int,
        word_idx: int | None,
    ) -> None:
        black = Style(color="#000000", bgcolor="#000000")
        sung_style = Style(color="#ffffff", bgcolor="#000000", bold=True)
        current_style = Style(color="#000000", bgcolor="#ffffff", bold=True)
        upcoming_style = Style(color="#6e6e6e", bgcolor="#000000", bold=True)

        total_len = sum(len(w) for _, w in segments) + len(sep) * max(0, len(segments) - 1)
        left_pad = max(0, (width - total_len) // 2)
        right_pad = max(0, width - left_pad - total_len)
        if left_pad:
            canvas.append(" " * left_pad, style=black)

        for pos, (w_idx, word_str) in enumerate(segments):
            if pos > 0:
                sep_style = sung_style if (word_idx is None or w_idx <= word_idx) else upcoming_style
                canvas.append(sep, style=sep_style)
            if word_idx is None or w_idx < word_idx:
                st = sung_style
            elif w_idx == word_idx:
                st = current_style
            else:
                st = upcoming_style
            canvas.append(word_str, style=st)

        if right_pad:
            canvas.append(" " * right_pad, style=black)

    def render(self) -> Text:
        width = max(24, self.content_size.width or 50)
        height = max(7, self.content_size.height or 20)
        black = Style(color="#000000", bgcolor="#000000")

        if self._lyrics.is_empty:
            lines = (
                [
                    "[ LYRICS NOT FOUND ]",
                    "",
                    "No embedded tags, .lrc file, or online lyrics found",
                ]
                if self._has_track
                else [
                    "[ MILE :: BLACK ASCII ]",
                    "",
                    "Click [= TRACKS] top-left or press [o]",
                    "to search and stream studio songs without downloading",
                ]
            )
            top_pad = max(0, (height - len(lines)) // 2)
            out = Text()
            for r in range(height):
                if r > 0:
                    out.append("\n")
                idx = r - top_pad
                if 0 <= idx < len(lines):
                    st = Style(color="#ffffff", bgcolor="#000000", bold=True) if idx == 0 else Style(
                        color="#666666", bgcolor="#000000"
                    )
                    self._append_centered_line(out, lines[idx], width, st)
                else:
                    out.append(" " * width, style=black)
            return out

        total = len(self._lyrics.lines)
        focus_idx = self._active_idx if self._lyrics.is_synced else min(total - 1, max(0, self._manual_idx))

        if focus_idx is None:
            # Before the first timestamp: centered placeholder above upcoming lines
            center_sep = " "
            center_word_rows: list[list[tuple[int, str]] | None] = [None]
            anchor_idx = -1
        else:
            center_sep, rows_built = self._format_center_word_rows(self._lyrics.lines[focus_idx].text, width)
            center_word_rows = [row for row in rows_built]
            anchor_idx = focus_idx

        center_h = len(center_word_rows)
        # Keep one blank spacer row above and below the active centered lyric
        top_space = max(0, (height - center_h) // 2)
        bot_space = max(0, height - center_h - top_space)

        rendered_rows: list[tuple[str, Style] | tuple[list[tuple[int, str]], str]] = []

        # Past lines (smaller and dimmer)
        avail_above = max(0, top_space - 1)
        above_rows: list[tuple[str, Style]] = []
        for step in range(1, avail_above + 1):
            idx = anchor_idx - step
            if idx < 0:
                break
            above_rows.append((self._lyrics.lines[idx].text.strip(), self._distance_style(step)))
        above_rows.reverse()

        while len(above_rows) < avail_above:
            above_rows.insert(0, ("", black))
        rendered_rows.extend(above_rows)
        if top_space > 0:
            rendered_rows.append(("", black))

        # Active centered lyric (brighter/larger with per-word highlight, borderless)
        for w_row in center_word_rows:
            if w_row is None:
                rendered_rows.append(("[ . . . ]", Style(color="#ffffff", bgcolor="#000000", bold=True)))
            else:
                rendered_rows.append((w_row, center_sep))

        # Upcoming lines (smaller and dimmer)
        if bot_space > 0:
            rendered_rows.append(("", black))
        avail_below = max(0, bot_space - 1)
        for step in range(1, avail_below + 1):
            idx = (anchor_idx + step) if anchor_idx >= 0 else (step - 1)
            if idx >= total:
                rendered_rows.append(("", black))
            else:
                rendered_rows.append((self._lyrics.lines[idx].text.strip(), self._distance_style(step)))

        out = Text()
        word_hi = self._active_word_idx if self._lyrics.is_synced else None
        for r in range(height):
            if r > 0:
                out.append("\n")
            if r < len(rendered_rows):
                entry = rendered_rows[r]
                if isinstance(entry[0], list):
                    self._append_active_words_line(out, entry[0], entry[1], width, word_hi)
                else:
                    text_line, style = entry
                    if text_line:
                        self._append_centered_line(out, text_line, width, style)
                    else:
                        out.append(" " * width, style=black)
            else:
                out.append(" " * width, style=black)
        return out


class TrackMenuTable(DataTable):
    """Track list table inside the top-left drawer menu."""


class TrackMenuScreen(ModalScreen[None]):
    """Top-left dropdown ASCII drawer for online song search, local library, and playlists."""

    BINDINGS = [
        Binding("escape", "close_or_clear", "Close"),
        Binding("a", "add_highlighted_to_playlist", "AddPL"),
        Binding("shift+s", "save_highlighted_mp3", "SaveMP3"),
        Binding("d", "remove_from_playlist", "DelPL"),
        Binding("u", "move_playlist_up", "MoveUp"),
        Binding("j", "move_playlist_down", "MoveDown"),
        Binding("n", "focus_new_playlist", "NewPL"),
        Binding("left", "prev_playlist", "PrevPL"),
        Binding("right", "next_playlist", "NextPL"),
        Binding("ctrl+r", "rescan_local", "Rescan"),
    ]

    _TABLE_ONLY_ACTIONS: frozenset[str] = frozenset(
        {
            "add_highlighted_to_playlist",
            "save_highlighted_mp3",
            "remove_from_playlist",
            "move_playlist_up",
            "move_playlist_down",
            "focus_new_playlist",
            "prev_playlist",
            "next_playlist",
        }
    )

    def __init__(self, initial_mode: str = "online", focus_input: bool = True) -> None:
        super().__init__()
        self._initial_mode = initial_mode
        self._focus_input = focus_input
        self._visible_indices: list[int] = []

    @property
    def player(self) -> MusicPlayerApp:
        return self.app  # type: ignore[return-value]

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in self._TABLE_ONLY_ACTIONS and isinstance(self.focused, Input):
            return False
        return True

    def compose(self) -> ComposeResult:
        with Vertical(id="menu-drawer"):
            with Horizontal(id="menu-tabs"):
                yield ClickableLabel("[* ONLINE ]", id="menu-tab-online", classes="menu-tab")
                yield ClickableLabel(" LOCAL ", id="menu-tab-local", classes="menu-tab")
                yield ClickableLabel(" PLAYLISTS ", id="menu-tab-playlist", classes="menu-tab")
                yield ClickableLabel("[ESC]", id="menu-btn-close", classes="menu-side")
            with Horizontal(id="playlist-bar"):
                yield ClickableLabel("[<]", id="pl-prev", classes="menu-side")
                yield Static("", id="pl-name")
                yield ClickableLabel("[>]", id="pl-next", classes="menu-side")
                yield ClickableLabel("[+NEW]", id="pl-new", classes="menu-side")
                yield ClickableLabel("[-DEL]", id="pl-del", classes="menu-side")
            yield Input(placeholder="Search tracks...", id="menu-search-input")
            yield Static("", id="menu-hint")
            yield TrackMenuTable(id="menu-table", cursor_type="row", zebra_stripes=True)

    def on_mount(self) -> None:
        table = self.query_one("#menu-table", TrackMenuTable)
        table.add_column(" ", width=2, key="active")
        table.add_column("#", width=4, key="num")
        table.add_column("Title", key="title")
        table.add_column("Artist", key="artist")
        table.add_column("Time", width=6, key="dur")

        self.player.set_menu_mode(self._initial_mode)
        self._sync_ui()
        self._populate_table()

        if self._focus_input:
            self.query_one("#menu-search-input", Input).focus()
        else:
            table.focus()

    def _sync_ui(self) -> None:
        app = self.player
        tab_online = self.query_one("#menu-tab-online", ClickableLabel)
        tab_local = self.query_one("#menu-tab-local", ClickableLabel)
        tab_playlist = self.query_one("#menu-tab-playlist", ClickableLabel)
        pl_bar = self.query_one("#playlist-bar", Horizontal)
        pl_name = self.query_one("#pl-name", Static)
        search = self.query_one("#menu-search-input", Input)
        hint = self.query_one("#menu-hint", Static)

        tab_online.remove_class("--selected")
        tab_local.remove_class("--selected")
        tab_playlist.remove_class("--selected")

        pl_count = len(app.playlists.get_tracks())
        tab_online.update(" ONLINE ")
        tab_local.update(f" LOCAL ({len(app._local_tracks)}) ")
        tab_playlist.update(f" PLAYLISTS ({len(app.playlists.names())}) ")

        if app._browse_mode == "online":
            tab_online.add_class("--selected")
            tab_online.update("[* ONLINE ]")
            pl_bar.display = False
            search.placeholder = "Search song or artist (auto-matched tracks) + Enter..."
            search.value = app._online_query
            hint.update("Enter: search/play | a: +playlist | S: save MP3 | Tab: tabs | Esc: close")
        elif app._browse_mode == "local":
            tab_local.add_class("--selected")
            tab_local.update(f"[* LOCAL ({len(app._local_tracks)}) ]")
            pl_bar.display = False
            search.placeholder = f"Filter {app.config.music_path.name}..."
            search.value = app._local_filter
            hint.update("Enter: play | a: +playlist | Ctrl+R: rescan | Tab: tabs | Esc: close")
        else:
            tab_playlist.add_class("--selected")
            tab_playlist.update(f"[* PLAYLISTS ({len(app.playlists.names())}) ]")
            pl_bar.display = True
            pl_name.update(f"PLAYLIST: {app.playlists.active_playlist} ({pl_count})")
            search.placeholder = "New playlist name + Enter..."
            search.value = ""
            hint.update("Enter: play | </>/Left/Right: switch | d: remove | u/j: reorder | S: save MP3")

    def _populate_table(self) -> None:
        app = self.player
        table = self.query_one("#menu-table", TrackMenuTable)
        table.clear(columns=False)

        tracks = app._get_mode_tracks(app._browse_mode)
        filter_q = app._local_filter if app._browse_mode == "local" else ""
        visible = filter_track_indices(tracks, filter_q)
        self._visible_indices = visible

        for pos_num, idx in enumerate(visible, start=1):
            track = tracks[idx]
            is_cur = app._playing_track is not None and track.path == app._playing_track.path
            marker = ">" if is_cur else " "
            num_str = str(pos_num if app._browse_mode == "playlist" else (track.track_number or pos_num))
            title = track.title[:30] + "..." if len(track.title) > 33 else track.title
            artist = track.artist[:18] + "..." if len(track.artist) > 21 else track.artist
            table.add_row(marker, num_str, title, artist, track.format_duration(), key=str(idx))

        cursor_idx: int | None = None
        if app._playing_queue_mode == app._browse_mode and app.queue.current_index is not None and app.queue.current_index in visible:
            cursor_idx = app.queue.current_index
        elif app._playing_track is not None:
            for idx in visible:
                if tracks[idx].path == app._playing_track.path:
                    cursor_idx = idx
                    break
        if cursor_idx is not None:
            try:
                table.move_cursor(row=table.get_row_index(str(cursor_idx)), animate=False)
            except RowDoesNotExist:
                pass

    def _selected_source_track_and_index(self) -> tuple[int, TrackMetadata] | None:
        table = self.query_one("#menu-table", TrackMenuTable)
        cursor_row = table.cursor_row
        if cursor_row < 0 or cursor_row >= len(self._visible_indices):
            return None
        idx = self._visible_indices[cursor_row]
        tracks = self.player._get_mode_tracks(self.player._browse_mode)
        if 0 <= idx < len(tracks):
            return (idx, tracks[idx])
        return None

    def on_clickable_label_pressed(self, event: ClickableLabel.Pressed) -> None:
        if event.control_id == "menu-tab-online":
            self._switch_mode("online", focus_input=True)
        elif event.control_id == "menu-tab-local":
            self._switch_mode("local", focus_input=False)
        elif event.control_id == "menu-tab-playlist":
            self._switch_mode("playlist", focus_input=False)
        elif event.control_id == "menu-btn-close":
            self.dismiss(None)
        elif event.control_id == "pl-prev":
            self.action_prev_playlist()
        elif event.control_id == "pl-next":
            self.action_next_playlist()
        elif event.control_id == "pl-new":
            self.action_focus_new_playlist()
        elif event.control_id == "pl-del":
            self._delete_active_playlist()

    def _switch_mode(self, mode: str, focus_input: bool | None = None) -> None:
        self.player.set_menu_mode(mode)
        self._sync_ui()
        self._populate_table()
        if focus_input is None:
            focus_input = mode == "online" and not self.player._online_tracks
        if focus_input:
            self.query_one("#menu-search-input", Input).focus()
        else:
            self.query_one("#menu-table", TrackMenuTable).focus()

    def _delete_active_playlist(self) -> None:
        app = self.player
        cur_name = app.playlists.active_playlist
        if app.playlists.delete_playlist(cur_name):
            app.notify(f"Deleted playlist '{cur_name}'; active: '{app.playlists.active_playlist}'")
        else:
            app.notify("Cannot delete the last remaining playlist", severity="warning")
        app.set_menu_mode("playlist")
        app.sync_playing_playlist_queue()
        self._sync_ui()
        self._populate_table()
        self.query_one("#menu-table", TrackMenuTable).focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "menu-search-input":
            return
        app = self.player
        if app._browse_mode == "local":
            app._local_filter = event.value
            self._populate_table()
        elif app._browse_mode == "online":
            app._online_query = event.value

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "menu-search-input":
            return
        app = self.player
        if app._browse_mode == "online":
            query = event.value.strip()
            app._online_query = query
            if not query:
                self.query_one("#menu-table", TrackMenuTable).focus()
                return
            self.query_one("#menu-hint", Static).update(f"[*] Searching '{query}'...")
            self._run_online_search(query)
        elif app._browse_mode == "playlist":
            name = event.value.strip().lstrip("!").strip()
            if name and app.playlists.create_playlist(name):
                event.input.value = ""
                app.set_menu_mode("playlist")
                self._sync_ui()
                self._populate_table()
                self.query_one("#menu-hint", Static).update(
                    f"[OK] Playlist '{name}' active — add tracks with [a]"
                )
            self.query_one("#menu-table", TrackMenuTable).focus()
        else:
            self.query_one("#menu-table", TrackMenuTable).focus()

    @work(thread=True, exclusive=True, group="menu_online_search")
    def _run_online_search(self, query: str) -> None:
        try:
            tracks = search_online_tracks(query, source="auto", limit=20)
            error_msg = None
        except OnlineSearchError as exc:
            tracks = []
            error_msg = str(exc)
        self.app.call_from_thread(self._apply_online_results, query, tracks, error_msg)

    def _apply_online_results(
        self,
        query: str,
        tracks: list[TrackMetadata],
        error_msg: str | None,
    ) -> None:
        if not self.is_mounted:
            return
        if error_msg:
            self.query_one("#menu-hint", Static).update(f"[!] {error_msg}")
            self.app.notify(error_msg, severity="error", timeout=6)
            return

        app = self.player
        app._online_tracks = tracks
        if app._browse_mode == "online":
            if app._playing_track is None and tracks:
                app._playing_queue_mode = "online"
                app.queue.set_tracks(tracks, keep_path=None)
            self._populate_table()
            if tracks:
                self.query_one("#menu-hint", Static).update(
                    f"[OK] Found {len(tracks)} tracks — Enter: play, [a]: +playlist, [S]: save MP3"
                )
                self.query_one("#menu-table", TrackMenuTable).focus()
            else:
                self.query_one("#menu-hint", Static).update(f"[i] No songs found for '{query}'")

    def on_data_table_row_selected(self, event: TrackMenuTable.RowSelected) -> None:
        if event.row_key.value is None:
            return
        try:
            idx = int(event.row_key.value)
        except ValueError:
            return
        self.player.play_from_menu_index(idx)
        self.dismiss(None)

    def action_toggle_tab(self) -> None:
        order = ("online", "local", "playlist")
        cur = self.player._browse_mode
        next_mode = order[(order.index(cur) + 1) % len(order)] if cur in order else "online"
        self._switch_mode(next_mode)

    def action_add_highlighted_to_playlist(self) -> None:
        selected = self._selected_source_track_and_index()
        if selected is None:
            return
        _, track = selected
        app = self.player
        target = app.playlists.active_playlist
        added = app.playlists.add_track(track, playlist_name=target)
        if added:
            app.sync_playing_playlist_queue()
        self._sync_ui()
        if added:
            self.query_one("#menu-hint", Static).update(f"[+] '{track.title}' -> '{target}'")
            app.notify(f"+ Added to '{target}': {track.artist} - {track.title}")
        else:
            self.query_one("#menu-hint", Static).update(f"[i] '{track.title}' already in '{target}'")

    def action_save_highlighted_mp3(self) -> None:
        selected = self._selected_source_track_and_index()
        if selected is None:
            return
        _, track = selected
        self.player.save_track_to_disk(track)

    def action_remove_from_playlist(self) -> None:
        app = self.player
        if app._browse_mode != "playlist":
            return
        selected = self._selected_source_track_and_index()
        if selected is None:
            return
        idx, track = selected
        if app.playlists.remove_track(idx):
            app.set_menu_mode("playlist")
            app.sync_playing_playlist_queue()
            self._sync_ui()
            self._populate_table()
            self.query_one("#menu-hint", Static).update(f"[-] Removed from playlist: {track.title}")

    def _move_playlist_row(self, delta: int) -> None:
        app = self.player
        if app._browse_mode != "playlist":
            return
        selected = self._selected_source_track_and_index()
        if selected is None:
            return
        idx, _ = selected
        new_idx = app.playlists.move_track(idx, delta)
        if new_idx != idx:
            app.set_menu_mode("playlist")
            app.sync_playing_playlist_queue()
            self._populate_table()
            table = self.query_one("#menu-table", TrackMenuTable)
            try:
                table.move_cursor(row=new_idx, animate=False)
            except Exception:
                pass

    def action_move_playlist_up(self) -> None:
        self._move_playlist_row(-1)

    def action_move_playlist_down(self) -> None:
        self._move_playlist_row(1)

    def action_focus_new_playlist(self) -> None:
        app = self.player
        if app._browse_mode != "playlist":
            self._switch_mode("playlist", focus_input=True)
        search = self.query_one("#menu-search-input", Input)
        search.value = ""
        search.focus()
        self.query_one("#menu-hint", Static).update("Enter new playlist name and press Enter")

    def action_prev_playlist(self) -> None:
        app = self.player
        if app._browse_mode != "playlist":
            return
        app.playlists.cycle_playlist(-1)
        app.set_menu_mode("playlist")
        self._sync_ui()
        self._populate_table()

    def action_next_playlist(self) -> None:
        app = self.player
        if app._browse_mode != "playlist":
            return
        app.playlists.cycle_playlist(1)
        app.set_menu_mode("playlist")
        self._sync_ui()
        self._populate_table()

    def action_rescan_local(self) -> None:
        self.player.action_rescan_library()
        self.dismiss(None)

    def action_close_or_clear(self) -> None:
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    """Compact black ASCII keybindings help modal."""

    BINDINGS = [
        Binding("escape", "dismiss_modal", "Close"),
        Binding("q", "dismiss_modal", "Close"),
        Binding("question_mark", "dismiss_modal", "Close"),
        Binding("enter", "dismiss_modal", "Close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Static("=== MILE :: KEYBINDINGS ===", id="help-title")
            yield Static(
                "  [= TRACKS] / Tab / o  Open track menu (Online / Local / Playlists)\n"
                "  Space / p / click     Play / Pause (3D disc rotates on X, Y, Z axes)\n"
                "  a / S (Shift+S)       Add track to active playlist / Save MP3 to disk\n"
                "  n / b                 Next / Previous track\n"
                "  <- / ->               Seek -5 / +5 sec ([ / ] : -15 / +15 sec)\n"
                "  0..9 / click bar      Jump to track timestamp\n"
                "  + / - / m             Volume / Mute\n"
                "  s / r                 Shuffle / Repeat (OFF -> ALL -> ONE)\n"
                "  c                     Cycle disc/cover mode (ascii / halfblock / kitty / iterm2)\n"
                "  ? / q                 Help / Quit",
                id="help-body",
            )
            yield ClickableLabel("[ CLOSE (Esc) ]", id="help-close")

    def on_clickable_label_pressed(self, _event: ClickableLabel.Pressed) -> None:
        self.dismiss(None)

    def action_dismiss_modal(self) -> None:
        self.dismiss(None)


class MusicPlayerApp(App[None]):
    """Borderless pure-black ASCII TUI player with 3D disc, centered lyrics, playlists, and YTM streaming."""

    TITLE = "MILE [ASCII]"

    CSS = """
    * {
        scrollbar-background: #000000;
        scrollbar-color: #3a3a3a;
        scrollbar-color-hover: #777777;
        scrollbar-color-active: #ffffff;
        scrollbar-corner-color: #000000;
    }

    Screen {
        background: #000000;
        color: #d0d0d0;
    }

    Footer {
        background: #000000;
        color: #777777;
        border: none;
    }

    FooterKey {
        background: #000000;
        color: #bbbbbb;
    }

    FooterKey > .footer-key--key {
        background: #141414;
        color: #ffffff;
        text-style: bold;
    }

    FooterKey > .footer-key--description {
        background: #000000;
        color: #777777;
    }

    #top-bar {
        height: 1;
        background: #000000;
        border: none;
        padding: 0 1;
        align-vertical: middle;
    }

    #menu-button {
        width: auto;
        padding: 0 1;
        background: #141414;
        color: #ffffff;
        text-style: bold;
        border: none;
    }

    #menu-button:hover {
        background: #ffffff;
        color: #000000;
    }

    #now-playing-line {
        width: 1fr;
        height: 1;
        padding: 0 2;
        color: #d8d8d8;
        background: #000000;
        content-align: left middle;
    }

    #help-button {
        width: auto;
        padding: 0 1;
        color: #888888;
        background: #000000;
        border: none;
    }

    #help-button:hover {
        color: #ffffff;
        border: none;
    }

    #stage {
        height: 1fr;
        background: #000000;
        padding: 0 1;
    }

    #stage.layout-wide {
        layout: horizontal;
    }

    #stage.layout-narrow {
        layout: vertical;
    }

    #disc-pane {
        width: 48%;
        height: 1fr;
        border: none;
        background: #000000;
        margin-right: 0;
        content-align: center middle;
    }

    #stage.layout-narrow #disc-pane {
        width: 100%;
        height: 35%;
        max-height: 12;
        margin-right: 0;
        margin-bottom: 0;
    }

    #disc-cover {
        width: 1fr;
        height: 1fr;
        background: #000000;
        content-align: center middle;
    }

    #lyrics-view {
        width: 52%;
        height: 1fr;
        border: none;
        background: #000000;
        padding: 0 1;
    }

    #stage.layout-narrow #lyrics-view {
        width: 100%;
        height: 1fr;
    }

    #controls-bar {
        height: 1;
        border: none;
        background: #000000;
        margin: 0 1;
        padding: 0;
        layout: horizontal;
        align-vertical: middle;
    }

    #seek-bar {
        width: 1fr;
        height: 1;
        background: #000000;
    }

    #status-badges {
        width: auto;
        min-width: 28;
        height: 1;
        text-align: right;
        color: #cccccc;
        background: #000000;
        margin-left: 1;
    }

    .compact-player #now-playing-line {
        padding: 0 1;
    }

    .compact-player #controls-bar {
        height: 2;
        layout: vertical;
    }

    .compact-player #seek-bar,
    .compact-player #status-badges {
        width: 100%;
    }

    .compact-player #status-badges {
        min-width: 0;
        margin-left: 0;
    }

    #compact-footer {
        display: none;
        dock: bottom;
        height: 1;
        padding: 0 1;
        color: #bbbbbb;
    }

    .compact-player #compact-footer {
        display: block;
    }

    .compact-player #main-footer {
        display: none;
    }

    TrackMenuScreen {
        align: left top;
        background: rgba(0, 0, 0, 0.72);
    }

    #menu-drawer {
        width: 82;
        max-width: 96%;
        height: 84%;
        margin: 1 0 0 1;
        border: ascii #444444;
        background: #000000;
        padding: 1 1;
    }

    #menu-tabs {
        height: 1;
        background: #000000;
        margin-bottom: 1;
    }

    #playlist-bar {
        height: 1;
        background: #000000;
        margin-bottom: 1;
        align-vertical: middle;
    }

    #pl-name {
        width: 1fr;
        height: 1;
        padding: 0 1;
        color: #ffffff;
        background: #000000;
        text-style: bold;
    }

    .menu-tab {
        width: auto;
        padding: 0 1;
        color: #777777;
        background: #000000;
        margin-right: 1;
    }

    .menu-tab.--selected {
        color: #000000;
        background: #ffffff;
        text-style: bold;
    }

    .menu-side {
        width: auto;
        padding: 0 1;
        color: #aaaaaa;
        background: #000000;
        margin-left: 1;
    }

    .menu-side:hover {
        color: #ffffff;
        background: #1c1c1c;
    }

    #menu-search-input {
        border: none;
        background: #0d0d0d;
        color: #ffffff;
        margin-bottom: 0;
    }

    #menu-search-input:focus {
        background: #161616;
        color: #ffffff;
    }

    #menu-hint {
        color: #888888;
        background: #000000;
        margin: 0 0 1 0;
        height: 1;
    }

    #menu-table {
        height: 1fr;
        background: #000000;
        color: #d0d0d0;
    }

    DataTable > .datatable--header {
        background: #000000;
        color: #ffffff;
        text-style: bold;
    }

    DataTable > .datatable--odd-row {
        background: #000000;
        color: #cccccc;
    }

    DataTable > .datatable--even-row {
        background: #080808;
        color: #cccccc;
    }

    DataTable > .datatable--cursor {
        background: #ffffff;
        color: #000000;
        text-style: bold;
    }

    HelpScreen {
        align: center middle;
        background: rgba(0, 0, 0, 0.82);
    }

    #help-dialog {
        width: 78;
        max-width: 94%;
        height: auto;
        border: ascii #444444;
        background: #000000;
        padding: 1 2;
    }

    #help-title {
        text-align: center;
        text-style: bold;
        color: #ffffff;
        margin-bottom: 1;
    }

    #help-body {
        color: #cccccc;
        margin-bottom: 1;
    }

    #help-close {
        width: 100%;
        text-align: center;
        background: #141414;
        color: #ffffff;
        border: none;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("tab", "open_track_menu", "Tracks", priority=True),
        Binding("o", "open_online_menu", "Online"),
        Binding("slash", "open_track_menu", "Find"),
        Binding("space", "toggle_play", "Play/Pause"),
        Binding("p", "toggle_play", "Pause", show=False),
        Binding("a", "add_to_playlist", "AddPL"),
        Binding("shift+s", "save_track_file", "SaveMP3"),
        Binding("n", "next_track", "Next"),
        Binding("b", "previous_track", "Prev"),
        Binding("left", "seek_backward(5)", "-5s"),
        Binding("right", "seek_forward(5)", "+5s"),
        Binding("shift+left", "seek_backward(15)", "-15s", show=False),
        Binding("shift+right", "seek_forward(15)", "+15s", show=False),
        Binding("left_square_bracket", "seek_backward(15)", "-15s", show=False),
        Binding("right_square_bracket", "seek_forward(15)", "+15s", show=False),
        Binding("plus", "volume_up", "Vol+", show=False),
        Binding("equals_sign", "volume_up", "Vol+"),
        Binding("minus", "volume_down", "Vol-"),
        Binding("m", "toggle_mute", "Mute"),
        Binding("s", "toggle_shuffle", "Shf"),
        Binding("r", "cycle_repeat", "Rep"),
        Binding("c", "cycle_cover_backend", "Art"),
        Binding("ctrl+r", "rescan_library", "Scan", show=False),
        Binding("ctrl+l", "redraw_cover", "Redraw", show=False),
        Binding("question_mark", "show_help", "Help"),
        Binding("q", "quit_player", "Quit"),
        Binding("0", "seek_percent(0)", "0%", show=False),
        Binding("1", "seek_percent(10)", "10%", show=False),
        Binding("2", "seek_percent(20)", "20%", show=False),
        Binding("3", "seek_percent(30)", "30%", show=False),
        Binding("4", "seek_percent(40)", "40%", show=False),
        Binding("5", "seek_percent(50)", "50%", show=False),
        Binding("6", "seek_percent(60)", "60%", show=False),
        Binding("7", "seek_percent(70)", "70%", show=False),
        Binding("8", "seek_percent(80)", "80%", show=False),
        Binding("9", "seek_percent(90)", "90%", show=False),
    ]

    def __init__(
        self,
        music_dir_override: Path | None = None,
        force_rescan: bool = False,
        backend_override: CoverBackend | None = None,
        start_online: bool = False,
        playlists_file_override: Path | None = None,
    ) -> None:
        super().__init__()
        self.config: PlayerConfig = load_config()
        if music_dir_override is not None:
            self.config.music_dir = str(music_dir_override.expanduser().resolve())
        if backend_override is not None:
            self.config.cover_backend = backend_override

        self._force_rescan = force_rescan
        self._start_online = start_online
        self.library = MusicLibrary()
        self.playlists = (
            PlaylistStore(file_path=playlists_file_override)
            if playlists_file_override is not None
            else PlaylistStore()
        )
        self.queue = PlaybackQueue(
            shuffle=self.config.shuffle,
            repeat_mode=self.config.repeat_mode,
        )
        self.cover_renderer = CoverRenderer(
            preferred_backend=self.config.cover_backend.value,
            cell_aspect_ratio=self.config.cell_aspect_ratio,
        )

        self.audio: AudioEngine | None = None
        self._audio_error: str | None = None
        try:
            self.audio = AudioEngine(
                volume=self.config.volume,
                muted=self.config.muted,
                on_track_finished=self._on_audio_eof_threadsafe,
                on_error=self._on_audio_error_threadsafe,
            )
        except AudioEngineError as exc:
            self._audio_error = str(exc)

        self._browse_mode: str = "online" if start_online else "local"
        self._playing_queue_mode: str | None = None
        self._playing_playlist_name: str | None = None
        self._local_tracks: list[TrackMetadata] = []
        self._online_tracks: list[TrackMetadata] = []
        self._online_query: str = ""
        self._local_filter: str = ""
        self._playing_track: TrackMetadata | None = None
        self._ui_track_seq: int = 0
        self._ticks_since_save: int = 0
        self._last_snapshot: PlaybackSnapshot | None = None
        self._nav_direction: int = 1
        self._nav_manual: bool = False
        self._auto_skip_failures: int = 0
        self._attempting_auto_nav: bool = False
        self._awaiting_audio_start: bool = False
        self._retried_current_stream: bool = False

    _MAIN_ONLY_ACTIONS: frozenset[str] = frozenset(
        {
            "open_online_menu",
            "toggle_play",
            "add_to_playlist",
            "save_track_file",
            "next_track",
            "previous_track",
            "seek_backward",
            "seek_forward",
            "seek_percent",
            "volume_up",
            "volume_down",
            "toggle_mute",
            "toggle_shuffle",
            "cycle_repeat",
            "cycle_cover_backend",
            "rescan_library",
            "redraw_cover",
            "show_help",
            "quit_player",
        }
    )

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in self._MAIN_ONLY_ACTIONS:
            if len(self.screen_stack) > 1 or isinstance(self.focused, Input):
                return False
        return True

    def _q(self, selector: str, expect_type: type[_WidgetT]) -> _WidgetT:
        """Queries a widget strictly on the main screen even when a modal is open."""
        if not self.screen_stack:
            raise NoMatches(selector)
        return self.screen_stack[0].query_one(selector, expect_type)

    def compose(self) -> ComposeResult:
        with Horizontal(id="top-bar"):
            yield ClickableLabel("[ = TRACKS ]", id="menu-button")
            yield Static("[ Press [= TRACKS] or [o] to pick a song ]", id="now-playing-line")
            yield ClickableLabel("[ ? ]", id="help-button")

        with Container(id="stage", classes="layout-wide"):
            with Container(id="disc-pane"):
                yield DiscCoverWidget(self.cover_renderer, id="disc-cover")

            yield CenteredLyricsView(id="lyrics-view")

        with Horizontal(id="controls-bar"):
            yield SeekBar(id="seek-bar")
            yield Static("", id="status-badges")

        yield Footer(id="main-footer")
        yield Static("Tab Tracks · Space Play · ? Help", id="compact-footer")

    def on_mount(self) -> None:
        self._apply_responsive_layout(self.size.width, self.size.height)
        self._refresh_badges()
        self._q("#lyrics-view", CenteredLyricsView).set_lyrics(
            LyricsData(lines=[], is_synced=False, source="none"),
            has_track=False,
        )
        self._q("#disc-cover", DiscCoverWidget).set_cover("empty", None)

        if self._audio_error:
            self._q("#now-playing-line", Static).update(f"[!] {self._audio_error}")
            self.notify(self._audio_error, severity="error", timeout=10)
        elif self.config.muted:
            self.notify("Audio is MUTED — press [m] or [+] to unmute", severity="warning", timeout=6)

        self.set_interval(0.04, self._on_spin_tick)
        self.set_interval(0.08, self._on_playback_tick)
        self._scan_library_worker(force=self._force_rescan, restore_session=not self._start_online)
        if self._start_online:
            self.call_after_refresh(self.action_open_online_menu)

    def on_resize(self, event: events.Resize) -> None:
        self._apply_responsive_layout(event.size.width, event.size.height)

    def _apply_responsive_layout(self, width: int, _height: int) -> None:
        try:
            stage = self._q("#stage", Container)
        except NoMatches:
            return
        narrow = width < 92
        self.screen_stack[0].set_class(narrow, "compact-player")
        stage.set_class(narrow, "layout-narrow")
        stage.set_class(not narrow, "layout-wide")

    # ── Track queue and menu management ────────────────────────────────────────

    def _get_mode_tracks(self, mode: str) -> list[TrackMetadata]:
        if mode == "online":
            return self._online_tracks
        if mode == "playlist":
            return self.playlists.get_tracks()
        return self._local_tracks

    def set_menu_mode(self, mode: str) -> None:
        """Switches the active menu tab without disrupting the current playback queue."""
        if mode not in ("local", "online", "playlist"):
            return
        self._browse_mode = mode

    def sync_playing_playlist_queue(self) -> None:
        """Refreshes the playback queue when the currently playing playlist changes."""
        if self._playing_queue_mode != "playlist" or not self._playing_playlist_name:
            return
        if self._playing_playlist_name not in self.playlists.names():
            return
        keep_path = self._playing_track.path if self._playing_track else None
        self.queue.set_tracks(self.playlists.get_tracks(self._playing_playlist_name), keep_path=keep_path)

    def play_from_menu_index(self, index: int) -> None:
        """Plays the track selected in the menu and syncs the playback queue."""
        tracks = self._get_mode_tracks(self._browse_mode)
        self._playing_queue_mode = self._browse_mode
        self._playing_playlist_name = (
            self.playlists.active_playlist if self._browse_mode == "playlist" else None
        )
        self.queue.set_tracks(tracks, keep_path=None)
        selected = self.queue.select_index(index, record_history=False)
        if selected is not None:
            self._nav_direction = 1
            self._nav_manual = False
            self._auto_skip_failures = 0
            self._attempting_auto_nav = False
            self._start_track(selected, start_pos=0.0, paused=False)

    def on_clickable_label_pressed(self, event: ClickableLabel.Pressed) -> None:
        if event.control_id == "menu-button":
            self.action_open_track_menu()
        elif event.control_id == "help-button":
            self.action_show_help()

    def on_disc_cover_widget_toggle_play_requested(self, _event: DiscCoverWidget.TogglePlayRequested) -> None:
        if self._playing_track is None and not self.queue.tracks:
            self.action_open_online_menu()
            return
        self.action_toggle_play()

    # ── Local library scanning (background worker) ──────────────────────────────

    @work(thread=True, exclusive=True, group="scan_local")
    def _scan_library_worker(self, force: bool = False, restore_session: bool = False) -> None:
        music_dir = self.config.music_path
        tracks = self.library.scan(music_dir, force_rescan=force)
        self.call_from_thread(self._on_library_scanned, tracks, restore_session)

    def _on_library_scanned(self, tracks: list[TrackMetadata], restore_session: bool) -> None:
        self._local_tracks = tracks

        should_update_queue = self._playing_queue_mode == "local" or (
            self._browse_mode == "local" and self._playing_track is None and not self.queue.tracks
        )
        if should_update_queue:
            keep_path = self.config.last_track if restore_session else (
                self._playing_track.path if self._playing_track else None
            )
            self.queue.set_tracks(tracks, keep_path=keep_path)
            if tracks:
                self._playing_queue_mode = "local"

            if not tracks and self._playing_track is None:
                self._browse_mode = "online"
                return

            if restore_session and tracks:
                if self.queue.current_track() is not None:
                    self._start_track(
                        self.queue.current_track(),
                        start_pos=self.config.last_position,
                        paused=True,
                    )
                else:
                    first = self.queue.select_index(0, record_history=False)
                    if first is not None:
                        self._start_track(first, start_pos=0.0, paused=True)

    # ── Local and online stream playback ───────────────────────────────────────

    def _try_auto_skip(self, reason: str) -> bool:
        """Advances past an unplayable track when navigating a multi-track queue."""
        unique_paths = {t.path for t in self.queue.tracks}
        if len(self.queue.tracks) <= 1 or len(unique_paths) <= 1:
            return False
        max_skips = min(3, len(self.queue.tracks) - 1)
        if self._auto_skip_failures >= max_skips:
            return False

        cur_track = self._playing_track
        self._auto_skip_failures += 1
        candidate = (
            self.queue.previous_track()
            if self._nav_direction < 0
            else self.queue.next_track(manual=self._nav_manual or self.queue.repeat_mode == RepeatMode.ONE)
        )
        if candidate is None or (cur_track is not None and candidate.path == cur_track.path):
            return False

        bad_label = cur_track.title if cur_track is not None else "track"
        self.notify(f"Skipped '{bad_label}': {reason}", severity="warning", timeout=5)
        self._attempting_auto_nav = True
        self._start_track(candidate, start_pos=0.0, paused=False, reset_skip_counter=False)
        return True

    def _start_track(
        self,
        track: TrackMetadata | None,
        start_pos: float = 0.0,
        paused: bool = False,
        reset_skip_counter: bool = True,
    ) -> None:
        if track is None:
            return

        if reset_skip_counter:
            self._auto_skip_failures = 0
            self._attempting_auto_nav = False

        self._ui_track_seq += 1
        seq = self._ui_track_seq
        self._playing_track = track
        self._awaiting_audio_start = False
        self._retried_current_stream = False
        self._refresh_badges()

        disc = self._q("#disc-cover", DiscCoverWidget)
        if track.is_stream:
            disc.set_spinning(False)
            if self.audio is not None:
                self.audio.stop()
            self._update_top_line(track, custom_status="BUFFERING STREAM...")
            self.run_worker(
                self._load_and_play_online_track(track, paused=paused, seq=seq, prefer_alt_client=False),
                exclusive=True,
                group="track_assets",
            )
            return

        disc.set_spinning(not paused)
        self._update_top_line(track, paused=paused)
        self._update_disc_title(paused=paused, idle=False)

        if self.audio is not None:
            self._awaiting_audio_start = True
            self.audio.load(Path(track.path), start_pos=start_pos, paused=paused)

        self.config.last_track = track.path
        self.config.last_position = start_pos
        self._persist_config()

        self.run_worker(
            self._load_local_track_assets(track, seq),
            exclusive=True,
            group="track_assets",
        )

    async def _load_local_track_assets(self, track: TrackMetadata, seq: int) -> None:
        """Asynchronously loads local cover art and lyrics immediately, then fetches online lyrics if missing."""
        track_path = Path(track.path)
        cover_bytes, lyrics_data = await asyncio.gather(
            asyncio.to_thread(extract_cover_bytes, track_path),
            asyncio.to_thread(load_lyrics_for_track, track_path),
        )
        if seq != self._ui_track_seq or not self.is_running:
            return

        try:
            disc = self._q("#disc-cover", DiscCoverWidget)
            disc.set_cover(track.path, cover_bytes, reset_pose=not disc._spinning)
            lyrics_view = self._q("#lyrics-view", CenteredLyricsView)
            lyrics_view.set_lyrics(lyrics_data, has_track=True)
            if self._last_snapshot is not None:
                lyrics_view.update_position(self._last_snapshot.position)
        except NoMatches:
            return

        if lyrics_data.is_empty and (track.title or track.artist):
            online_lyrics = await asyncio.to_thread(
                fetch_online_lyrics, track.artist, track.title, track.duration, "", track.album
            )
            if seq != self._ui_track_seq or not self.is_running or online_lyrics.is_empty:
                return
            try:
                lyrics_view = self._q("#lyrics-view", CenteredLyricsView)
                lyrics_view.set_lyrics(online_lyrics, has_track=True)
                if self._last_snapshot is not None:
                    lyrics_view.update_position(self._last_snapshot.position)
            except NoMatches:
                return

    async def _load_and_play_online_track(
        self,
        track: TrackMetadata,
        paused: bool,
        seq: int,
        prefer_alt_client: bool = False,
    ) -> None:
        """Resolves streaming audio URL and updates cover/disc immediately without waiting for lyrics."""
        async def _apply_cover(url: str) -> bool:
            if not url:
                return False
            cover_bytes = await asyncio.to_thread(fetch_url_bytes, url)
            if seq != self._ui_track_seq or not self.is_running:
                return False
            try:
                disc = self._q("#disc-cover", DiscCoverWidget)
                disc.set_cover(track.path, cover_bytes, reset_pose=not disc._spinning)
            except NoMatches:
                return False
            return cover_bytes is not None

        early_cover_task: asyncio.Task[bool] | None = None
        if track.thumbnail_url:
            early_cover_task = asyncio.create_task(_apply_cover(track.thumbnail_url))

        try:
            if prefer_alt_client:
                stream_info = await asyncio.to_thread(
                    resolve_online_stream, track.path, prefer_alt_client=True
                )
            else:
                stream_info = await asyncio.to_thread(resolve_online_stream, track.path)
        except OnlineSearchError as exc:
            if early_cover_task is not None and not early_cover_task.done():
                early_cover_task.cancel()
            if seq == self._ui_track_seq:
                if self._attempting_auto_nav and self._try_auto_skip(str(exc)):
                    return
                self._attempting_auto_nav = False
                self.notify(str(exc), severity="error", timeout=8)
                self._update_top_line(track, custom_status=f"ERROR: {exc}")
            return
        except BaseException:
            if early_cover_task is not None and not early_cover_task.done():
                early_cover_task.cancel()
            raise

        if seq != self._ui_track_seq or not self.is_running:
            if early_cover_task is not None and not early_cover_task.done():
                early_cover_task.cancel()
            return

        track.codec = stream_info.codec
        if stream_info.bitrate > 0:
            track.bitrate = stream_info.bitrate
        if stream_info.sample_rate > 0:
            track.sample_rate = stream_info.sample_rate
        if stream_info.duration > 0:
            track.duration = stream_info.duration

        self._update_top_line(track, paused=paused)
        self._update_disc_title(paused=paused, idle=False)
        try:
            self._q("#disc-cover", DiscCoverWidget).set_spinning(not paused)
        except NoMatches:
            if early_cover_task is not None and not early_cover_task.done():
                early_cover_task.cancel()
            return

        if self.audio is not None:
            self._awaiting_audio_start = True
            self.audio.load(
                stream_info.stream_url,
                start_pos=0.0,
                paused=paused,
                http_headers=stream_info.http_headers,
            )

        cover_ok = False
        if early_cover_task is not None:
            try:
                cover_ok = await early_cover_task
            except asyncio.CancelledError:
                return
        if not cover_ok and stream_info.thumbnail_url and stream_info.thumbnail_url != track.thumbnail_url:
            await _apply_cover(stream_info.thumbnail_url)
        elif early_cover_task is None and not stream_info.thumbnail_url:
            try:
                disc = self._q("#disc-cover", DiscCoverWidget)
                disc.set_cover(track.path, None, reset_pose=not disc._spinning)
            except NoMatches:
                pass

        lyrics_data = await asyncio.to_thread(
            fetch_online_lyrics,
            track.artist,
            track.title,
            track.duration,
            stream_info.subtitle_url,
            track.album,
        )
        if seq != self._ui_track_seq or not self.is_running:
            return

        try:
            lyrics_view = self._q("#lyrics-view", CenteredLyricsView)
            lyrics_view.set_lyrics(lyrics_data, has_track=True)
            if self._last_snapshot is not None:
                lyrics_view.update_position(self._last_snapshot.position)
        except NoMatches:
            return

    def _update_top_line(
        self,
        track: TrackMetadata,
        paused: bool = False,
        custom_status: str | None = None,
    ) -> None:
        mute_tag = " | MUTED" if self.config.muted else ""
        if custom_status:
            line = f"{track.artist} - {track.title}  [{custom_status}{mute_tag}]"
        else:
            state = "PAUSED" if paused else "PLAYING"
            if not self.screen_stack or not self.screen_stack[0].has_class("compact-player"):
                state = f"{track.format_audio_specs()} | {state}"
            line = f"{track.artist} - {track.title}  [{state}{mute_tag}]"
        try:
            self._q("#now-playing-line", Static).update(Text(line, no_wrap=True, overflow="ellipsis"))
        except NoMatches:
            pass

    def _update_disc_title(self, paused: bool, idle: bool) -> None:
        """Borderless canvas: no disc container border titles are displayed."""
        _ = (paused, idle)

    # ── Disc animation, playback progress, and libmpv callbacks ─────────────────

    def _on_spin_tick(self) -> None:
        if not self.is_running:
            return
        try:
            self._q("#disc-cover", DiscCoverWidget).advance_spin()
        except NoMatches:
            return

    def _on_audio_eof_threadsafe(self) -> None:
        if not self.is_running:
            return
        try:
            self.call_from_thread(self._handle_track_finished)
        except RuntimeError:
            pass

    def _on_audio_error_threadsafe(self, message: str) -> None:
        if not self.is_running:
            return
        try:
            self.call_from_thread(self._handle_audio_error_ui, message)
        except RuntimeError:
            pass

    def _handle_audio_error_ui(self, message: str) -> None:
        if (
            self._playing_track is not None
            and self._playing_track.is_stream
            and not self._retried_current_stream
        ):
            self._retried_current_stream = True
            self._ui_track_seq += 1
            seq = self._ui_track_seq
            track = self._playing_track
            if self.audio is not None:
                self.audio.stop()
            self._update_top_line(track, custom_status="RETRYING STREAM...")
            self.run_worker(
                self._load_and_play_online_track(track, paused=False, seq=seq, prefer_alt_client=True),
                exclusive=True,
                group="track_assets",
            )
            return

        if self._attempting_auto_nav and self._try_auto_skip(message):
            return

        self._attempting_auto_nav = False
        self._awaiting_audio_start = False
        self.notify(message, severity="error", timeout=8)
        if self._playing_track is not None:
            self._update_top_line(self._playing_track, custom_status=f"ERROR: {message}")
        try:
            self._q("#disc-cover", DiscCoverWidget).set_spinning(False)
        except NoMatches:
            pass

    def _handle_track_finished(self) -> None:
        next_item = self.queue.next_track(manual=False)
        if next_item is not None:
            self._nav_direction = 1
            self._nav_manual = False
            self._auto_skip_failures = 0
            self._attempting_auto_nav = True
            self._start_track(next_item, start_pos=0.0, paused=False, reset_skip_counter=False)
        else:
            self._attempting_auto_nav = False
            self._awaiting_audio_start = False
            try:
                self._q("#disc-cover", DiscCoverWidget).set_spinning(False)
                self._update_disc_title(paused=True, idle=True)
                self._q("#seek-bar", SeekBar).update_progress(0.0, 0.0, paused=True, idle=True)
            except NoMatches:
                pass
            if self._playing_track is not None:
                self._update_top_line(self._playing_track, custom_status="END")

    def _on_playback_tick(self) -> None:
        if self.audio is None or not self.is_running:
            return
        snap = self.audio.get_snapshot()
        self._last_snapshot = snap
        if not snap.idle and snap.position > 2.5:
            self._auto_skip_failures = 0
            self._attempting_auto_nav = False
            self._awaiting_audio_start = False
            self._retried_current_stream = False

        track = self._playing_track or self.queue.current_track()
        duration = snap.duration if snap.duration > 0 else (track.duration if track else 0.0)

        try:
            self._q("#seek-bar", SeekBar).update_progress(
                position=snap.position,
                duration=duration,
                paused=snap.paused,
                idle=snap.idle,
            )
            self._q("#lyrics-view", CenteredLyricsView).update_position(snap.position)

            disc = self._q("#disc-cover", DiscCoverWidget)
            should_spin = (not snap.paused) and (not snap.idle)
            disc.set_spinning(should_spin)
            self._update_disc_title(paused=snap.paused, idle=snap.idle)
            if track is not None and not snap.idle:
                self._update_top_line(track, paused=snap.paused)
        except NoMatches:
            return

        self._ticks_since_save += 1
        if self._ticks_since_save >= 60:
            self._ticks_since_save = 0
            if track is not None and not track.is_stream and not snap.idle:
                self.config.last_position = snap.position
                self._persist_config()

    def _refresh_badges(self) -> None:
        vol_str = "VOL:MUTE" if self.config.muted else f"VOL:{self.config.volume:3d}%"
        shf_str = "SHF" if self.config.shuffle else "SEQ"
        rep_str = f"REP:{self.config.repeat_mode.label}"
        try:
            self._q("#status-badges", Static).update(f"{vol_str} | {shf_str} | {rep_str}")
        except NoMatches:
            pass

    def _persist_config(self) -> None:
        try:
            save_config(self.config)
        except OSError:
            pass

    def on_seek_bar_seek_requested(self, event: SeekBar.SeekRequested) -> None:
        if self.audio is None:
            return
        snap = self.audio.get_snapshot()
        track = self._playing_track or self.queue.current_track()
        duration = snap.duration if snap.duration > 0 else (track.duration if track else 0.0)
        if duration > 0:
            target = duration * event.ratio
            self.audio.seek_absolute(target)
            if track is not None and not track.is_stream:
                self.config.last_position = target
            try:
                self._q("#lyrics-view", CenteredLyricsView).update_position(target)
            except NoMatches:
                pass

    # ── Main-screen keyboard actions ───────────────────────────────────────────

    def _push_modal_with_cover_guard(self, screen: ModalScreen[None]) -> None:
        disc = self._q("#disc-cover", DiscCoverWidget)
        disc.set_modal_blocked(True)

        def _after_close(_result: None) -> None:
            disc.set_modal_blocked(False)

        self.push_screen(screen, callback=_after_close)

    def action_open_track_menu(self) -> None:
        if isinstance(self.screen, TrackMenuScreen):
            self.screen.action_toggle_tab()
            return
        if isinstance(self.screen, HelpScreen):
            return
        mode = self._browse_mode
        focus_input = mode == "online" and not self._online_tracks
        self._push_modal_with_cover_guard(TrackMenuScreen(initial_mode=mode, focus_input=focus_input))

    def action_open_online_menu(self) -> None:
        if isinstance(self.screen, (TrackMenuScreen, HelpScreen)):
            return
        self._push_modal_with_cover_guard(TrackMenuScreen(initial_mode="online", focus_input=True))

    def action_toggle_play(self) -> None:
        if self.audio is None:
            return
        snap = self.audio.get_snapshot()
        if snap.idle:
            track = self._playing_track or self.queue.current_track() or self.queue.select_index(0, record_history=False)
            if track is not None:
                start_pos = 0.0 if track.is_stream else self.config.last_position
                self._start_track(track, start_pos=start_pos, paused=False)
            else:
                self.action_open_online_menu()
            return

        paused = self.audio.toggle_pause()
        self._q("#disc-cover", DiscCoverWidget).set_spinning(not paused)
        self._update_disc_title(paused=paused, idle=False)
        track = self._playing_track or self.queue.current_track()
        if track is not None:
            self._update_top_line(track, paused=paused)

    def _ensure_queue_for_navigation(self) -> None:
        if self.queue.tracks:
            return
        candidates = self._get_mode_tracks(self._browse_mode)
        mode = self._browse_mode
        if not candidates:
            for alt_mode in ("online", "playlist", "local"):
                alt_tracks = self._get_mode_tracks(alt_mode)
                if alt_tracks:
                    candidates = alt_tracks
                    mode = alt_mode
                    break
        if candidates:
            self._playing_queue_mode = mode
            self._playing_playlist_name = (
                self.playlists.active_playlist if mode == "playlist" else None
            )
            keep_path = self._playing_track.path if self._playing_track else None
            self.queue.set_tracks(candidates, keep_path=keep_path)

    def action_next_track(self) -> None:
        self._ensure_queue_for_navigation()
        track = self.queue.next_track(manual=True)
        if track is not None:
            self._nav_direction = 1
            self._nav_manual = True
            self._auto_skip_failures = 0
            self._attempting_auto_nav = True
            self._start_track(track, start_pos=0.0, paused=False, reset_skip_counter=False)
        elif not self.queue.tracks:
            self.notify("Queue is empty — press Tab or o to pick tracks", severity="warning")

    def action_previous_track(self) -> None:
        if self.audio is not None:
            snap = self.audio.get_snapshot()
            if snap.position > 3.0 and not snap.idle:
                self.audio.seek_absolute(0.0)
                return
        self._ensure_queue_for_navigation()
        track = self.queue.previous_track()
        if track is not None:
            self._nav_direction = -1
            self._nav_manual = True
            self._auto_skip_failures = 0
            self._attempting_auto_nav = True
            self._start_track(track, start_pos=0.0, paused=False, reset_skip_counter=False)
        elif not self.queue.tracks:
            self.notify("Queue is empty — press Tab or o to pick tracks", severity="warning")

    def _sync_lyrics_now(self) -> None:
        if self.audio is None:
            return
        snap = self.audio.get_snapshot()
        try:
            self._q("#lyrics-view", CenteredLyricsView).update_position(snap.position)
        except NoMatches:
            pass

    def action_seek_backward(self, seconds: int = 5) -> None:
        if self.audio is not None:
            self.audio.seek_relative(-abs(seconds))
            self._sync_lyrics_now()

    def action_seek_forward(self, seconds: int = 5) -> None:
        if self.audio is not None:
            self.audio.seek_relative(abs(seconds))
            self._sync_lyrics_now()

    def action_seek_percent(self, percent: int) -> None:
        if self.audio is None:
            return
        snap = self.audio.get_snapshot()
        track = self._playing_track or self.queue.current_track()
        duration = snap.duration if snap.duration > 0 else (track.duration if track else 0.0)
        if duration > 0:
            target = duration * (max(0, min(95, percent)) / 100.0)
            self.audio.seek_absolute(target)
            self._sync_lyrics_now()

    def action_volume_up(self) -> None:
        if self.audio is None:
            return
        if self.config.muted:
            self.config.muted = self.audio.set_muted(False)
        self.config.volume = self.audio.adjust_volume(5)
        self._refresh_badges()
        track = self._playing_track or self.queue.current_track()
        if track is not None:
            snap = self.audio.get_snapshot()
            self._update_top_line(track, paused=snap.paused)
        self._persist_config()

    def action_volume_down(self) -> None:
        if self.audio is None:
            return
        self.config.volume = self.audio.adjust_volume(-5)
        self._refresh_badges()
        self._persist_config()

    def action_toggle_mute(self) -> None:
        if self.audio is None:
            return
        self.config.muted = self.audio.toggle_mute()
        self._refresh_badges()
        track = self._playing_track or self.queue.current_track()
        if track is not None:
            snap = self.audio.get_snapshot()
            self._update_top_line(track, paused=snap.paused)
        self._persist_config()

    def action_toggle_shuffle(self) -> None:
        self.config.shuffle = self.queue.toggle_shuffle()
        self._refresh_badges()
        self._persist_config()

    def action_cycle_repeat(self) -> None:
        self.config.repeat_mode = self.queue.cycle_repeat()
        self._refresh_badges()
        self._persist_config()

    def action_cycle_cover_backend(self) -> None:
        disc = self._q("#disc-cover", DiscCoverWidget)
        disc.clear_native()
        self.config.cover_backend = self.config.cover_backend.next_backend()
        self.cover_renderer.set_backend(self.config.cover_backend.value)
        disc.refresh_cover(force=True)
        snap = self.audio.get_snapshot() if self.audio is not None else None
        self._update_disc_title(paused=(snap.paused if snap else True), idle=(snap.idle if snap else True))
        self._persist_config()

    def action_add_to_playlist(self) -> None:
        """Adds the current track to the active playlist and persists playlists.json."""
        track = self._playing_track or self.queue.current_track()
        if track is None:
            self.notify("Select a track first", severity="warning")
            return
        pl_name = self.playlists.active_playlist
        if self.playlists.add_track(track, playlist_name=pl_name):
            self.sync_playing_playlist_queue()
            self.notify(f"+ Added to '{pl_name}': {track.artist} - {track.title}")
        else:
            self.notify(f"Already in playlist '{pl_name}'")

    def action_save_track_file(self) -> None:
        """Saves an online track as MP3 to music_dir on explicit user request."""
        track = self._playing_track or self.queue.current_track()
        if track is None:
            self.notify("No active track to save", severity="warning")
            return
        self.save_track_to_disk(track)

    def save_track_to_disk(self, track: TrackMetadata) -> None:
        """Starts background MP3 export for an online track into music_dir."""
        if not track.is_stream:
            self.notify(f"Local file is already on disk: {track.path}")
            return
        target_dir = self.config.music_path
        self.notify(f"Saving MP3 to {target_dir.name}: {track.title}...")
        self._download_track_worker(track, target_dir)

    @work(thread=True, exclusive=False, group="save_track_mp3")
    def _download_track_worker(self, track: TrackMetadata, target_dir: Path) -> None:
        try:
            saved_path = download_online_track(track.path, target_dir)
            error_msg = None
        except OnlineSearchError as exc:
            saved_path = None
            error_msg = str(exc)
        self.call_from_thread(self._on_track_saved, saved_path, error_msg)

    def _on_track_saved(self, saved_path: Path | None, error_msg: str | None) -> None:
        if error_msg or saved_path is None:
            self.notify(error_msg or "Failed to save track", severity="error", timeout=8)
            return
        self.notify(f"[OK] Saved to {saved_path.parent.name}: {saved_path.name}", timeout=6)
        self._scan_library_worker(force=True, restore_session=False)

    def action_rescan_library(self) -> None:
        self.notify("Rescanning local music library...")
        self._scan_library_worker(force=True, restore_session=False)

    def action_redraw_cover(self) -> None:
        disc = self._q("#disc-cover", DiscCoverWidget)
        disc.clear_native()
        disc.refresh_cover(force=True)

    def action_show_help(self) -> None:
        if isinstance(self.screen, HelpScreen):
            return
        self._push_modal_with_cover_guard(HelpScreen())

    def action_quit_player(self) -> None:
        self.exit()

    def on_unmount(self) -> None:
        if self.audio is not None:
            snap = self.audio.get_snapshot()
            track = self._playing_track or self.queue.current_track()
            if track is not None and not track.is_stream:
                self.config.last_track = track.path
                if not snap.idle:
                    self.config.last_position = snap.position
            self.audio.shutdown()
        self._persist_config()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parses CLI arguments for launching the player."""
    parser = argparse.ArgumentParser(description="MiLe — black borderless ASCII player with 3D disc and YTM search")
    parser.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Music folder path (defaults to ~/.config/tui_music_player/config.json or ~/Music)",
    )
    parser.add_argument(
        "--rescan",
        action="store_true",
        help="Force tag rescan bypassing the JSON cache",
    )
    parser.add_argument(
        "--online",
        action="store_true",
        help="Open straight into the online music search drawer",
    )
    parser.add_argument(
        "--cover-backend",
        choices=[b.value for b in CoverBackend],
        default=None,
        help="Cover art / 3D disc rendering backend",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Check that libmpv, yt-dlp, ffmpeg and Python packages are available, then exit",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print the version and exit",
    )
    return parser.parse_args(argv)


def main() -> None:
    """CLI entry point."""
    args = parse_args()
    if args.version:
        from ._version import __version__

        print(f"MiLe {__version__}")
        return
    if args.doctor:
        from .doctor import run_doctor

        raise SystemExit(run_doctor())
    backend = CoverBackend(args.cover_backend) if args.cover_backend else None
    app = MusicPlayerApp(
        music_dir_override=args.dir,
        force_rescan=args.rescan,
        backend_override=backend,
        start_online=args.online,
    )
    app.run()


if __name__ == "__main__":
    main()
