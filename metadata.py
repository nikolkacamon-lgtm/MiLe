"""Audio metadata, cover art, and embedded lyrics reader via mutagen.

Supports MP3 (ID3v2), FLAC, ALAC/AAC (MP4/M4A), WAV, OGG/OPUS, and AIFF.
"""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import Picture

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp3",
        ".flac",
        ".m4a",
        ".mp4",
        ".alac",
        ".wav",
        ".ogg",
        ".opus",
        ".aiff",
        ".aif",
        ".aac",
    }
)

COVER_FILENAMES: tuple[str, ...] = (
    "cover.jpg",
    "cover.jpeg",
    "cover.png",
    "folder.jpg",
    "folder.jpeg",
    "folder.png",
    "front.jpg",
    "front.jpeg",
    "front.png",
    "album.jpg",
    "album.jpeg",
    "album.png",
)


@dataclass(slots=True)
class TrackMetadata:
    """Lightweight track metadata record for playlists and JSON caching."""

    path: str
    title: str
    artist: str
    album: str
    duration: float
    bitrate: int
    sample_rate: int
    bits_per_sample: int
    codec: str
    track_number: int | None
    year: str
    has_cover: bool
    mtime_ns: int
    size: int
    is_stream: bool = False
    stream_source: str = "local"
    thumbnail_url: str = ""

    def format_duration(self) -> str:
        """Formats track duration as MM:SS (or HH:MM:SS)."""
        return format_seconds(self.duration)

    def format_audio_specs(self) -> str:
        """Formats codec, bit depth, sample rate, and bitrate summary."""
        parts: list[str] = [self.codec]
        if self.bits_per_sample > 0 and self.sample_rate > 0:
            khz = self.sample_rate / 1000.0
            khz_str = f"{khz:.1f}".rstrip("0").rstrip(".")
            parts.append(f"{self.bits_per_sample}-bit/{khz_str} kHz")
        elif self.sample_rate > 0:
            khz = self.sample_rate / 1000.0
            khz_str = f"{khz:.1f}".rstrip("0").rstrip(".")
            parts.append(f"{khz_str} kHz")
        if self.bitrate > 0:
            parts.append(f"{self.bitrate} kbps")
        if self.is_stream:
            parts.append(f"STREAM:{self.stream_source.upper()}")
        return " | ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """Serializes track metadata to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrackMetadata:
        """Restores a TrackMetadata instance from cached JSON data."""
        return cls(
            path=str(data["path"]),
            title=str(data.get("title") or Path(str(data["path"])).stem),
            artist=str(data.get("artist") or "Unknown Artist"),
            album=str(data.get("album") or "Unknown Album"),
            duration=float(data.get("duration") or 0.0),
            bitrate=int(data.get("bitrate") or 0),
            sample_rate=int(data.get("sample_rate") or 0),
            bits_per_sample=int(data.get("bits_per_sample") or 0),
            codec=str(data.get("codec") or "AUDIO"),
            track_number=int(data["track_number"]) if data.get("track_number") is not None else None,
            year=str(data.get("year") or ""),
            has_cover=bool(data.get("has_cover", False)),
            mtime_ns=int(data.get("mtime_ns") or 0),
            size=int(data.get("size") or 0),
            is_stream=bool(data.get("is_stream", False)),
            stream_source=str(data.get("stream_source") or "local"),
            thumbnail_url=str(data.get("thumbnail_url") or ""),
        )


def format_seconds(seconds: float | None) -> str:
    """Formats seconds as MM:SS or HH:MM:SS."""
    if seconds is None or seconds < 0:
        return "00:00"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _first_tag_text(tags: Any, keys: tuple[str, ...]) -> str:
    """Extracts the first non-empty string value from any tag container."""
    if not tags:
        return ""
    for key in keys:
        value = tags.get(key)
        if value is None:
            continue
        # ID3 frames expose .text (list of strings); Vorbis/MP4 tags return lists
        if hasattr(value, "text"):
            items = value.text
        elif isinstance(value, (list, tuple)):
            items = value
        else:
            items = [value]

        for item in items:
            if isinstance(item, tuple):
                # e.g., MP4 trkn tuple -> (3, 12)
                if item and item[0]:
                    return str(item[0])
                continue
            text = str(item).strip()
            if text:
                return text
    return ""


def _parse_track_number(raw: str) -> int | None:
    """Parses track number from strings such as '3' or '03/12'."""
    if not raw:
        return None
    head = raw.split("/", 1)[0].strip()
    try:
        num = int(head)
        return num if num > 0 else None
    except ValueError:
        return None


def _detect_codec(path: Path, audio: Any) -> str:
    """Returns a readable codec/format name."""
    ext = path.suffix.lower()
    if audio is not None and audio.info is not None:
        raw_codec = str(getattr(audio.info, "codec", "") or "").lower()
        if "alac" in raw_codec:
            return "ALAC"
        if "mp4a" in raw_codec or ext in {".m4a", ".mp4", ".aac"}:
            return "AAC/M4A"
    mapping = {
        ".mp3": "MP3",
        ".flac": "FLAC",
        ".alac": "ALAC",
        ".m4a": "M4A",
        ".mp4": "MP4",
        ".wav": "WAV",
        ".ogg": "OGG",
        ".opus": "OPUS",
        ".aiff": "AIFF",
        ".aif": "AIFF",
        ".aac": "AAC",
    }
    return mapping.get(ext, ext.lstrip(".").upper() or "AUDIO")


def find_folder_cover(track_path: Path) -> Path | None:
    """Searches for a folder cover image adjacent to the audio track."""
    parent = track_path.parent
    try:
        entries = {p.name.lower(): p for p in parent.iterdir() if p.is_file()}
    except OSError:
        return None

    for candidate in COVER_FILENAMES:
        if candidate in entries:
            return entries[candidate]
    return None


def _has_embedded_cover(audio: Any) -> bool:
    """Quickly checks whether embedded cover art is present without copying bytes."""
    if audio is None:
        return False
    if getattr(audio, "pictures", None):
        return True
    tags = getattr(audio, "tags", None)
    if not tags:
        return False
    if "covr" in tags and tags["covr"]:
        return True
    if "metadata_block_picture" in tags and tags["metadata_block_picture"]:
        return True
    return any(str(k).startswith("APIC") for k in tags.keys())


def read_metadata(path: Path) -> TrackMetadata:
    """Reads tags and audio stream info without failing on malformed metadata."""
    stat = path.stat()
    audio = None
    try:
        audio = mutagen.File(path, easy=False)
    except Exception:
        audio = None

    tags = getattr(audio, "tags", None) if audio is not None else None
    info = getattr(audio, "info", None) if audio is not None else None

    duration = float(getattr(info, "length", 0.0) or 0.0)
    sample_rate = int(getattr(info, "sample_rate", 0) or 0)
    bits_per_sample = int(getattr(info, "bits_per_sample", 0) or 0)
    raw_bitrate = int(getattr(info, "bitrate", 0) or 0)
    bitrate_kbps = raw_bitrate // 1000 if raw_bitrate > 0 else 0
    if bitrate_kbps == 0 and duration > 0:
        bitrate_kbps = int((stat.st_size * 8) / duration // 1000)

    title = _first_tag_text(tags, ("TIT2", "title", "TITLE", "\xa9nam")) or path.stem
    artist = (
        _first_tag_text(tags, ("TPE1", "artist", "ARTIST", "\xa9ART", "TPE2", "albumartist", "aART"))
        or "Unknown Artist"
    )
    album = _first_tag_text(tags, ("TALB", "album", "ALBUM", "\xa9alb")) or "Unknown Album"
    track_raw = _first_tag_text(tags, ("TRCK", "tracknumber", "TRACKNUMBER", "trkn"))
    year_raw = _first_tag_text(tags, ("TDRC", "TYER", "date", "DATE", "\xa9day"))
    year = year_raw[:4] if len(year_raw) >= 4 else year_raw

    has_cover = _has_embedded_cover(audio) or (find_folder_cover(path) is not None)

    return TrackMetadata(
        path=str(path),
        title=title,
        artist=artist,
        album=album,
        duration=duration,
        bitrate=bitrate_kbps,
        sample_rate=sample_rate,
        bits_per_sample=bits_per_sample,
        codec=_detect_codec(path, audio),
        track_number=_parse_track_number(track_raw),
        year=year,
        has_cover=has_cover,
        mtime_ns=stat.st_mtime_ns,
        size=stat.st_size,
    )


def _pick_preferred_picture(pictures: list[Any]) -> bytes | None:
    """Selects the front cover picture (type == 3) or falls back to the first picture."""
    if not pictures:
        return None
    for pic in pictures:
        if getattr(pic, "type", None) == 3 and getattr(pic, "data", None):
            return bytes(pic.data)
    for pic in pictures:
        data = getattr(pic, "data", None)
        if data:
            return bytes(data)
    return None


def extract_cover_bytes(path: Path) -> bytes | None:
    """Extracts embedded cover image bytes (APIC/FLAC/covr/OGG) or adjacent folder cover."""
    try:
        audio = mutagen.File(path, easy=False)
    except Exception:
        audio = None

    if audio is not None:
        # 1. FLAC pictures
        flac_pics = getattr(audio, "pictures", None)
        if flac_pics:
            picked = _pick_preferred_picture(list(flac_pics))
            if picked:
                return picked

        tags = getattr(audio, "tags", None)
        if tags:
            # 2. ID3 APIC (MP3, WAV, AIFF)
            apic_frames = [tags[k] for k in tags.keys() if str(k).startswith("APIC")]
            picked = _pick_preferred_picture(apic_frames)
            if picked:
                return picked

            # 3. MP4 / M4A / ALAC covr
            if "covr" in tags and tags["covr"]:
                return bytes(tags["covr"][0])

            # 4. Vorbis / Opus metadata_block_picture
            if "metadata_block_picture" in tags:
                vorbis_pics: list[Picture] = []
                for encoded in tags["metadata_block_picture"]:
                    try:
                        vorbis_pics.append(Picture(base64.b64decode(encoded)))
                    except Exception:
                        continue
                picked = _pick_preferred_picture(vorbis_pics)
                if picked:
                    return picked

    # 5. Fallback: cover file in the same directory
    folder_cover = find_folder_cover(path)
    if folder_cover is not None:
        try:
            return folder_cover.read_bytes()
        except OSError:
            return None
    return None


def _normalize_sylt_entries(sylt_frame: Any) -> list[tuple[float, str]]:
    """Converts an ID3 SYLT frame into (seconds, line) pairs."""
    # format == 2 indicates millisecond timestamps per ID3v2 specification
    if getattr(sylt_frame, "format", 2) != 2:
        return []

    raw_items = getattr(sylt_frame, "text", None) or []
    lines: list[tuple[float, str]] = []
    current_chunks: list[str] = []
    line_start_sec: float | None = None

    for chunk, ms in raw_items:
        ts_sec = max(0.0, float(ms) / 1000.0)
        text = str(chunk).replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in text:
            parts = text.split("\n")
            for idx, part in enumerate(parts):
                if line_start_sec is None:
                    line_start_sec = ts_sec
                current_chunks.append(part)
                if idx < len(parts) - 1:
                    joined = "".join(current_chunks).strip()
                    lines.append((line_start_sec, joined))
                    current_chunks.clear()
                    line_start_sec = None
        else:
            if not current_chunks:
                lines.append((ts_sec, text.strip()))
            else:
                current_chunks.append(text)

    if current_chunks and line_start_sec is not None:
        lines.append((line_start_sec, "".join(current_chunks).strip()))

    return [(ts, txt) for ts, txt in lines if txt]


def extract_embedded_lyrics(path: Path) -> tuple[str | None, list[tuple[float, str]] | None]:
    """Extracts embedded lyrics from audio tags: (plain_or_lrc_text, sylt_pairs)."""
    try:
        audio = mutagen.File(path, easy=False)
    except Exception:
        return None, None

    if audio is None or not getattr(audio, "tags", None):
        return None, None

    tags = audio.tags

    # 1. ID3 SYLT (synchronized lyrics frames)
    for key in tags.keys():
        if str(key).startswith("SYLT"):
            sylt_pairs = _normalize_sylt_entries(tags[key])
            if sylt_pairs:
                return None, sylt_pairs

    # 2. ID3 USLT
    for key in tags.keys():
        if str(key).startswith("USLT"):
            frame = tags[key]
            text = getattr(frame, "text", None)
            if isinstance(text, str) and text.strip():
                return text, None

    # 3. Vorbis Comments (FLAC / OGG / OPUS)
    for key in ("lyrics", "LYRICS", "unsyncedlyrics", "UNSYNCEDLYRICS", "syncedlyrics", "SYNCEDLYRICS"):
        val = tags.get(key)
        if val:
            text = "\n".join(str(v) for v in val) if isinstance(val, list) else str(val)
            if text.strip():
                return text, None

    # 4. MP4 / M4A / ALAC (©lyr)
    if "\xa9lyr" in tags and tags["\xa9lyr"]:
        raw = tags["\xa9lyr"]
        text = "\n".join(str(v) for v in raw) if isinstance(raw, list) else str(raw)
        if text.strip():
            return text, None

    return None, None
