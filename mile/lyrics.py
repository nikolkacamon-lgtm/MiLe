"""Lyrics parsing and time-synchronization (.lrc, .txt, and embedded audio tags).

Implements a [mm:ss.xx] timestamp parser with multi-tag line support, global
[offset:...] adjustments, O(log N) binary search for active lines, and lookup for
sidecar .lrc/.txt files next to the audio file.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from .metadata import extract_embedded_lyrics

TIME_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
OFFSET_RE = re.compile(r"^\[offset:\s*([+-]?\d+)\s*\]$", re.IGNORECASE)
META_TAG_RE = re.compile(r"^\[[a-z]{1,10}:.*\]$", re.IGNORECASE)
ENHANCED_WORD_RE = re.compile(r"<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>")


@dataclass(frozen=True, slots=True)
class WordTiming:
    """Single word timing inside a synchronized lyric line."""

    start: float
    end: float
    text: str


@dataclass(frozen=True, slots=True)
class LyricLine:
    """Single lyric line with an optional timestamp in seconds and optional word timings."""

    timestamp: float | None
    text: str
    words: tuple[WordTiming, ...] = ()


@dataclass(slots=True)
class LyricsData:
    """Collection of lyric lines with fast timestamp and per-word lookup."""

    lines: list[LyricLine]
    is_synced: bool
    source: str = "none"
    _timestamps: list[float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.is_synced:
            self._timestamps = [line.timestamp if line.timestamp is not None else 0.0 for line in self.lines]
        else:
            self._timestamps = []

    @property
    def is_empty(self) -> bool:
        """True if no lyrics lines are loaded."""
        return len(self.lines) == 0

    def active_index(self, position: float) -> int | None:
        """Returns the active line index for the given playback position in O(log N)."""
        if not self.is_synced or not self._timestamps:
            return None
        idx = bisect_right(self._timestamps, max(0.0, position)) - 1
        return idx if idx >= 0 else None

    def active_word_index(self, line_index: int | None, position: float) -> int | None:
        """Returns the index of the word currently sung in line_index (or len(words) after completion)."""
        if not self.is_synced or line_index is None or not (0 <= line_index < len(self.lines)):
            return None
        line = self.lines[line_index]
        if line.timestamp is None:
            return None

        tokens = line.text.strip().split()
        if not tokens or tokens == ["♪"]:
            return None

        # Use explicit enhanced-LRC / subtitle word timestamps when present
        if line.words:
            pos = max(0.0, position)
            for idx, wt in enumerate(line.words):
                if pos < wt.start:
                    return idx
                if wt.start <= pos < wt.end:
                    return idx
            return len(line.words)

        # Estimate weighted word intervals within the active singing span of the line
        next_ts = self._timestamps[line_index + 1] if line_index + 1 < len(self._timestamps) else None
        char_total = sum(max(1, len(tok)) for tok in tokens)
        natural_dur = max(1.6, 0.32 + char_total * 0.092 + len(tokens) * 0.11)
        if next_ts is not None:
            gap = max(0.35, next_ts - line.timestamp)
            if gap <= natural_dur * 1.15:
                span = gap * 0.92
            else:
                span = min(gap * 0.92, max(natural_dur, gap * 0.65))
        else:
            span = natural_dur

        elapsed = max(0.0, position - line.timestamp)
        if elapsed >= span:
            return len(tokens)

        weights = [max(1.0, float(len(tok.strip(".,!?;:\"'()-"))) + 0.9) for tok in tokens]
        total_w = sum(weights)
        target_w = (elapsed / max(0.05, span)) * total_w
        acc = 0.0
        for idx, weight in enumerate(weights):
            acc += weight
            if target_w < acc:
                return idx
        return len(tokens) - 1

    @property
    def source_label(self) -> str:
        """Human-readable lyrics source label."""
        labels = {
            "lrc": "LRC",
            "embedded_sylt": "SYLT",
            "embedded": "TAG",
            "txt": "TXT",
            "online_lrc": "ONLINE LRC",
            "online_txt": "ONLINE",
            "yt_subs": "SUBS",
            "none": "NO LYRICS",
        }
        return labels.get(self.source, self.source)


def _read_text_with_fallback(path: Path) -> str | None:
    """Reads a text file trying common encodings (UTF-8, CP1251, Latin-1)."""
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
        except OSError:
            return None
    return None


def _find_sidecar_file(track_path: Path, extension: str) -> Path | None:
    """Finds a matching sidecar file (.lrc / .txt) next to the track case-insensitively."""
    direct = track_path.with_suffix(extension)
    if direct.is_file():
        return direct

    upper = track_path.with_suffix(extension.upper())
    if upper.is_file():
        return upper

    target_stem = track_path.stem.casefold()
    target_ext = extension.casefold()
    try:
        for candidate in track_path.parent.iterdir():
            if candidate.is_file() and candidate.suffix.casefold() == target_ext:
                if candidate.stem.casefold() == target_stem:
                    return candidate
    except OSError:
        return None
    return None


def _extract_enhanced_words(line_body: str, line_ts: float) -> list[WordTiming]:
    """Extracts per-word timings from Enhanced LRC <mm:ss.xx> inline tags when present."""
    word_matches = list(ENHANCED_WORD_RE.finditer(line_body))
    if not word_matches:
        return []

    raw_segments: list[tuple[float, str]] = []
    # Text before the first <mm:ss.xx> tag starts at line_ts
    prefix = line_body[: word_matches[0].start()].strip()
    if prefix:
        for tok in prefix.split():
            raw_segments.append((line_ts, tok))

    for i, m in enumerate(word_matches):
        inner = m.group(0)[1:-1]
        ts_match = TIME_TAG_RE.match(f"[{inner}]")
        seg_start = line_ts
        if ts_match:
            mins = int(ts_match.group(1))
            secs = int(ts_match.group(2))
            frac_s = ts_match.group(3)
            frac = int(frac_s) / (10 ** len(frac_s)) if frac_s else 0.0
            seg_start = mins * 60.0 + secs + frac
        end_pos = word_matches[i + 1].start() if i + 1 < len(word_matches) else len(line_body)
        chunk = line_body[m.end() : end_pos].strip()
        if chunk:
            toks = chunk.split()
            if len(toks) == 1:
                raw_segments.append((seg_start, toks[0]))
            else:
                # Spread multi-word segment across small sub-offsets until next tag
                next_t = seg_start + 0.35 * len(toks)
                if i + 1 < len(word_matches):
                    nxt_m = TIME_TAG_RE.match(f"[{word_matches[i + 1].group(0)[1:-1]}]")
                    if nxt_m:
                        f_s = nxt_m.group(3)
                        next_t = max(
                            seg_start + 0.1,
                            int(nxt_m.group(1)) * 60.0 + int(nxt_m.group(2)) + (int(f_s) / (10 ** len(f_s)) if f_s else 0.0),
                        )
                step = (next_t - seg_start) / len(toks)
                for j, tok in enumerate(toks):
                    raw_segments.append((seg_start + j * step, tok))

    if not raw_segments:
        return []

    timings: list[WordTiming] = []
    for idx, (st, tok) in enumerate(raw_segments):
        nxt = raw_segments[idx + 1][0] if idx + 1 < len(raw_segments) else (st + max(0.28, len(tok) * 0.09))
        timings.append(WordTiming(start=st, end=max(st + 0.05, nxt), text=tok))
    return timings


def parse_lrc(raw_text: str, source: str = "lrc") -> LyricsData:
    """Parses LRC or plain multi-line lyrics text.

    Returns time-sorted synced LyricsData when at least one [mm:ss.xx] tag is found;
    otherwise returns unsynced plain lines.
    """
    if not raw_text or not raw_text.strip():
        return LyricsData(lines=[], is_synced=False, source="none")

    offset_ms = 0
    timed_entries: list[tuple[float, str, list[WordTiming]]] = []
    plain_lines: list[str] = []

    for raw_line in raw_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            plain_lines.append("")
            continue

        offset_match = OFFSET_RE.match(stripped)
        if offset_match:
            try:
                offset_ms = int(offset_match.group(1))
            except ValueError:
                pass
            continue

        matches = list(TIME_TAG_RE.finditer(stripped))
        if matches:
            line_without_tags = TIME_TAG_RE.sub("", stripped)
            # Strip all timestamps and enhanced-LRC <mm:ss.xx> tags from display text
            lyric_text = ENHANCED_WORD_RE.sub("", line_without_tags).strip()
            display_text = lyric_text if lyric_text else "♪"

            for m in matches:
                minutes = int(m.group(1))
                seconds = int(m.group(2))
                frac_str = m.group(3)
                frac = int(frac_str) / (10 ** len(frac_str)) if frac_str else 0.0
                timestamp = minutes * 60.0 + seconds + frac
                words = _extract_enhanced_words(line_without_tags, timestamp) if len(matches) == 1 else []
                timed_entries.append((timestamp, display_text, words))
        elif not META_TAG_RE.match(stripped):
            plain_lines.append(ENHANCED_WORD_RE.sub("", stripped).strip())

    if timed_entries:
        # Per LRC spec, a positive offset shifts lyrics earlier
        offset_sec = offset_ms / 1000.0
        adjusted = [
            LyricLine(
                timestamp=max(0.0, ts - offset_sec),
                text=txt,
                words=tuple(
                    WordTiming(
                        start=max(0.0, w.start - offset_sec),
                        end=max(0.05, w.end - offset_sec),
                        text=w.text,
                    )
                    for w in words
                ),
            )
            for ts, txt, words in timed_entries
        ]
        adjusted.sort(key=lambda item: item.timestamp if item.timestamp is not None else 0.0)
        return LyricsData(lines=adjusted, is_synced=True, source=source)

    # Trim leading and trailing blank lines for plain text lyrics
    while plain_lines and not plain_lines[0]:
        plain_lines.pop(0)
    while plain_lines and not plain_lines[-1]:
        plain_lines.pop()

    if not plain_lines:
        return LyricsData(lines=[], is_synced=False, source="none")

    return LyricsData(
        lines=[LyricLine(timestamp=None, text=line if line else " ") for line in plain_lines],
        is_synced=False,
        source=source,
    )


def load_lyrics_for_track(track_path: Path) -> LyricsData:
    """Loads local lyrics in priority order: .lrc -> SYLT -> embedded tag -> .txt."""
    # 1. Sidecar .lrc file next to the audio track
    lrc_file = _find_sidecar_file(track_path, ".lrc")
    if lrc_file is not None:
        content = _read_text_with_fallback(lrc_file)
        if content:
            parsed = parse_lrc(content, source="lrc")
            if not parsed.is_empty:
                return parsed

    # 2. Embedded lyrics tags (SYLT or USLT / Vorbis / MP4)
    embedded_text, sylt_pairs = extract_embedded_lyrics(track_path)
    if sylt_pairs:
        sylt_lines = [LyricLine(timestamp=ts, text=txt) for ts, txt in sorted(sylt_pairs, key=lambda x: x[0])]
        return LyricsData(lines=sylt_lines, is_synced=True, source="embedded_sylt")

    if embedded_text:
        parsed = parse_lrc(embedded_text, source="embedded")
        if not parsed.is_empty:
            return parsed

    # 3. Sidecar .txt file next to the audio track
    txt_file = _find_sidecar_file(track_path, ".txt")
    if txt_file is not None:
        content = _read_text_with_fallback(txt_file)
        if content:
            parsed = parse_lrc(content, source="txt")
            if not parsed.is_empty:
                return parsed

    return LyricsData(lines=[], is_synced=False, source="none")
