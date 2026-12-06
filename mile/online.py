"""Online music search, streaming, and in-RAM lyrics lookup without saving files to disk.

Searches verified music tracks via YouTube Music (Songs catalog) and SoundCloud,
resolves direct audio stream URLs for libmpv, and fetches synced/plain lyrics
from LRCLIB, NetEase Cloud Music, lyrics.ovh, and YouTube subtitles.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .lyrics import LyricLine, LyricsData, WordTiming, parse_lrc
from .metadata import TrackMetadata

NOISE_TITLE_RE = re.compile(
    r"\s*[\(\[](?:official\s*(?:music\s*)?video|official\s*audio|lyrics?|audio|hd|4k|hq|"
    r"visualizer|mv|клип|премьера(?:\s+клипа|\s+трека)?|официальн\w*\s+видео|текст(?:\s+песни)?|"
    r"live(?:\s+\d{4})?|remaster(?:ed)?(?:\s+\d{4})?)[\)\]]",
    re.IGNORECASE,
)
FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|при\s+уч\.?)\s+.*$", re.IGNORECASE)


def _has_cyrillic(text: str) -> bool:
    return any("\u0400" <= ch <= "\u04ff" for ch in text)


class OnlineSearchError(RuntimeError):
    """Error raised when online track search or stream resolution fails."""


@dataclass(slots=True)
class OnlineStreamInfo:
    """Resolved direct streaming audio info (no local audio file download)."""

    stream_url: str
    codec: str
    bitrate: int
    sample_rate: int
    duration: float
    thumbnail_url: str
    http_headers: dict[str, str]
    subtitle_url: str = ""


_SUBPROCESS_ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def find_yt_dlp_binary() -> str | None:
    """Finds yt-dlp on PATH or in standard install dirs (Homebrew, scoop/winget on Windows)."""
    found = shutil.which("yt-dlp")
    if found:
        return found

    candidates: list[str] = ["/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp"]
    if sys.platform == "win32":
        home = os.path.expanduser("~")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            os.path.join(home, "scoop", "shims", "yt-dlp.exe"),
            os.path.join(local_app, "Microsoft", "WinGet", "Links", "yt-dlp.exe"),
        ]
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _pick_thumbnail_url(item: dict[str, Any]) -> str:
    """Selects a balanced-resolution thumbnail (~300-600px) for fast in-RAM cover loading."""
    thumbs = item.get("thumbnails")
    if isinstance(thumbs, list) and thumbs:
        scored: list[tuple[int, str]] = []
        for t in thumbs:
            if not isinstance(t, dict):
                continue
            url = str(t.get("url") or "").strip()
            if not url:
                continue
            w = int(t.get("width") or 0)
            # Prefer ~400px thumbnails for fast RAM fetch and sharp ASCII/disc rendering
            penalty = abs(w - 400) if w > 0 else 500
            scored.append((penalty, url))
        if scored:
            scored.sort(key=lambda pair: pair[0])
            return scored[0][1]
    direct = item.get("thumbnail")
    return str(direct).strip() if direct else ""


def _split_artist_title(raw_title: str, fallback_artist: str) -> tuple[str, str]:
    """Splits 'Artist - Title' formatted track names from YouTube/SoundCloud metadata."""
    cleaned = NOISE_TITLE_RE.sub("", raw_title).strip()
    if " - " in cleaned:
        left, right = cleaned.split(" - ", 1)
        left_s = left.strip()
        right_s = right.strip()
        if left_s and right_s:
            return left_s, right_s
    return (fallback_artist.strip() or "Online Artist"), (cleaned or raw_title.strip() or "Untitled")


_YTM_SEARCH_URL = "https://music.youtube.com/youtubei/v1/search?prettyPrint=false"
_YTM_SONGS_PARAMS = "EgWKAQIIAWoMEAMQBBAJEAoQBRAV"
_DURATION_RE = re.compile(r"^\d+(?::\d{2}){1,2}$")
_PLAYCOUNT_RE = re.compile(r"(?:прослуш|просм|plays?|views?|listeners?)", re.IGNORECASE)
_NON_MUSIC_TITLE_RE = re.compile(
    r"(?:интервью|подкаст|реакци[яю]|обзор|влог|прохожден|трейлер|серия\s*\d|выпуск\s*\d|"
    r"audiobook|аудиокнига|interview|podcast|reaction|vlog|gameplay|livestream|full\s+movie)",
    re.IGNORECASE,
)


def _parse_duration_str(raw: str) -> float:
    parts = [int(p) for p in raw.strip().split(":")]
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return 0.0


def _upscale_ytm_thumbnail(url: str) -> str:
    if not url:
        return ""
    if "googleusercontent.com" in url or "ggpht.com" in url:
        return re.sub(r"=w\d+-h\d+[^&?]*", "=w544-h544-l90-rj", url)
    return url


def _parse_ytm_song_item(item: dict[str, Any], index: int) -> TrackMetadata | None:
    renderer = item.get("musicResponsiveListItemRenderer")
    if not isinstance(renderer, dict):
        return None
    video_id = str((renderer.get("playlistItemData") or {}).get("videoId") or "").strip()
    if not video_id:
        return None

    cols = renderer.get("flexColumns") or []
    col_texts: list[str] = []
    for col in cols:
        runs = (
            ((col.get("musicResponsiveListItemFlexColumnRenderer") or {}).get("text") or {}).get("runs")
            or []
        )
        col_texts.append("".join(str(r.get("text") or "") for r in runs).strip())

    raw_title = col_texts[0] if col_texts else ""
    if not raw_title or _NON_MUSIC_TITLE_RE.search(raw_title):
        return None

    meta_raw = col_texts[1] if len(col_texts) > 1 else ""
    raw_parts = [p.strip() for p in meta_raw.split("•") if p.strip()]
    if raw_parts and raw_parts[0].lower() in ("песня", "song", "трек", "track", "сингл", "single"):
        raw_parts = raw_parts[1:]

    duration = 0.0
    if raw_parts and _DURATION_RE.match(raw_parts[-1]):
        duration = _parse_duration_str(raw_parts.pop())
    if duration > 0 and (duration < 15.0 or duration > 900.0):
        return None

    clean_parts = [p for p in raw_parts if not _PLAYCOUNT_RE.search(p)]
    artist = clean_parts[0] if clean_parts else "Unknown Artist"
    album = clean_parts[1] if len(clean_parts) >= 2 else "YouTube Music"

    thumbs = (
        (((renderer.get("thumbnail") or {}).get("musicThumbnailRenderer") or {}).get("thumbnail") or {}).get(
            "thumbnails"
        )
        or []
    )
    thumb_url = _upscale_ytm_thumbnail(str(thumbs[-1].get("url") or "").strip()) if thumbs else ""

    return TrackMetadata(
        path=f"https://music.youtube.com/watch?v={video_id}",
        title=raw_title,
        artist=artist,
        album=album,
        duration=duration,
        bitrate=0,
        sample_rate=0,
        bits_per_sample=0,
        codec="YTM",
        track_number=index,
        year="",
        has_cover=bool(thumb_url),
        mtime_ns=0,
        size=0,
        is_stream=True,
        stream_source="ytmusic",
        thumbnail_url=thumb_url,
    )


def _search_ytmusic_songs(query: str, limit: int = 20) -> list[TrackMetadata]:
    """Searches exclusively for verified music Songs in the YouTube Music catalog."""
    payload = {
        "context": {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "1.20241106.01.00",
                "hl": "en",
                "gl": "US",
            }
        },
        "query": query,
        "params": _YTM_SONGS_PARAMS,
    }
    req = urllib.request.Request(
        _YTM_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Origin": "https://music.youtube.com",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            raw = resp.read(2 * 1024 * 1024)
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise OnlineSearchError(f"YouTube Music request failed: {exc}") from exc

    tabs = ((data.get("contents") or {}).get("tabbedSearchResultsRenderer") or {}).get("tabs") or []
    sections: list[dict[str, Any]] = []
    if tabs:
        sections = (
            ((tabs[0].get("tabRenderer") or {}).get("content") or {}).get("sectionListRenderer") or {}
        ).get("contents") or []

    results: list[TrackMetadata] = []
    seen_ids: set[str] = set()
    for sec in sections:
        shelf = sec.get("musicShelfRenderer")
        if not isinstance(shelf, dict):
            continue
        for item in shelf.get("contents") or []:
            track = _parse_ytm_song_item(item, len(results) + 1)
            if track is None or track.path in seen_ids:
                continue
            seen_ids.add(track.path)
            results.append(track)
            if len(results) >= limit:
                return results
    return results


def _search_via_ytdlp_music_only(query: str, source: str, limit: int) -> list[TrackMetadata]:
    """Searches tracks via yt-dlp (SoundCloud or strict music-only YouTube fallback)."""
    yt_dlp_bin = find_yt_dlp_binary()
    if not yt_dlp_bin:
        raise OnlineSearchError(
            "yt-dlp not found. Install via `brew install yt-dlp` (or `brew install mpv`)."
        )

    is_sc = source == "soundcloud"
    fetch_count = max(1, min(30, limit))
    search_expr = f"scsearch{fetch_count}:{query}" if is_sc else f"ytsearch{max(fetch_count, 10)}:{query} Official Audio"

    cmd = [
        yt_dlp_bin,
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
        "--ignore-errors",
        "--socket-timeout",
        "10",
        search_expr,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_SUBPROCESS_ENV, timeout=20.0, check=False)
    except subprocess.TimeoutExpired as exc:
        raise OnlineSearchError("Online search timed out") from exc
    except OSError as exc:
        raise OnlineSearchError(f"Failed to launch yt-dlp: {exc}") from exc

    non_track_url_re = re.compile(
        r"/(?:channel/|c/|user/|@[^/]+$|playlist\?|sets/)|[?&]list=[^&]+$",
        re.IGNORECASE,
    )
    non_track_ie = {"youtubetab", "youtubeplaylist", "soundcloudset", "soundclouduser"}

    results: list[TrackMetadata] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue

        ie_key = str(item.get("ie_key") or "").strip().lower()
        item_type = str(item.get("_type") or "").strip().lower()
        page_url = str(item.get("webpage_url") or item.get("url") or "").strip()
        if not page_url or item_type == "playlist" or ie_key in non_track_ie:
            continue
        if non_track_url_re.search(page_url):
            continue
        if item.get("is_live") or item.get("live_status") == "is_live":
            continue
        if ("youtube.com/" in page_url or "youtu.be/" in page_url) and (
            "youtube.com/watch" not in page_url and "youtu.be/" not in page_url
        ):
            continue

        duration = float(item.get("duration") or 0.0)
        if duration > 0 and (duration < 15.0 or duration > 900.0):
            continue

        raw_title = str(item.get("track") or item.get("title") or "Untitled").strip()
        raw_artist = str(
            item.get("artist")
            or (item.get("artists")[0] if isinstance(item.get("artists"), list) and item.get("artists") else "")
            or item.get("channel")
            or item.get("uploader")
            or "Online"
        ).strip()
        if _NON_MUSIC_TITLE_RE.search(raw_title) or _NON_MUSIC_TITLE_RE.search(raw_artist):
            continue

        if not is_sc:
            # For YouTube fallback, keep only entries with explicit music metadata or audio cues
            has_music_meta = bool(item.get("track") or item.get("artist") or item.get("album"))
            is_topic_channel = raw_artist.lower().endswith("- topic")
            has_audio_tag = bool(
                re.search(r"\b(?:official\s+audio|audio|provided\s+to\s+youtube|lyric|lyrics)\b", raw_title, re.I)
            )
            if not (has_music_meta or is_topic_channel or has_audio_tag or " - " in raw_title):
                continue

        if raw_artist.lower().endswith(" - topic"):
            raw_artist = raw_artist[:-8].strip()
        artist, title = _split_artist_title(raw_title, raw_artist)

        thumb_url = _pick_thumbnail_url(item)
        src_name = "soundcloud" if is_sc else "ytmusic"
        codec_label = "SC" if is_sc else "YTM"

        results.append(
            TrackMetadata(
                path=page_url,
                title=title,
                artist=artist,
                album=str(item.get("album") or f"Online ({src_name})"),
                duration=duration,
                bitrate=0,
                sample_rate=0,
                bits_per_sample=0,
                codec=codec_label,
                track_number=len(results) + 1,
                year=str(item.get("release_year") or ""),
                has_cover=bool(thumb_url),
                mtime_ns=0,
                size=0,
                is_stream=True,
                stream_source=src_name,
                thumbnail_url=thumb_url,
            )
        )
        if len(results) >= limit:
            break

    if not results and proc.returncode != 0:
        err_msg = (proc.stderr or "").strip().splitlines()
        hint = err_msg[-1] if err_msg else "Check your network / VPN connection"
        raise OnlineSearchError(f"Online search failed: {hint}")

    return results


def search_online_tracks(
    query: str,
    source: str = "auto",
    limit: int = 18,
) -> list[TrackMetadata]:
    """Automatically selects verified studio tracks (YouTube Music Songs with smart fallback)."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    src = source.strip().lower()
    if src == "soundcloud":
        return _search_via_ytdlp_music_only(cleaned_query, source="soundcloud", limit=limit)

    target_limit = max(1, min(30, limit))
    combined: list[TrackMetadata] = []
    seen_keys: set[tuple[str, str]] = set()
    first_error: OnlineSearchError | None = None

    def _extend_unique(items: list[TrackMetadata]) -> None:
        for track in items:
            norm_key = (track.artist.strip().casefold(), track.title.strip().casefold())
            if norm_key in seen_keys:
                continue
            seen_keys.add(norm_key)
            track.track_number = len(combined) + 1
            combined.append(track)
            if len(combined) >= target_limit:
                break

    # 1. Primary: YouTube Music Songs catalog (studio tracks + square album art)
    try:
        _extend_unique(_search_ytmusic_songs(cleaned_query, limit=target_limit))
    except OnlineSearchError as exc:
        first_error = exc

    # 2. Fallback only when YouTube Music returned zero tracks
    if not combined:
        try:
            _extend_unique(_search_via_ytdlp_music_only(cleaned_query, source="ytmusic", limit=target_limit))
        except OnlineSearchError as exc:
            if first_error is None:
                first_error = exc

    if not combined:
        try:
            _extend_unique(
                _search_via_ytdlp_music_only(cleaned_query, source="soundcloud", limit=min(10, target_limit))
            )
        except OnlineSearchError as exc:
            if first_error is None:
                first_error = exc

    if not combined and first_error is not None:
        raise first_error
    return combined


def _is_youtube_url(url: str) -> bool:
    lowered = url.lower()
    return "youtube.com/" in lowered or "youtu.be/" in lowered


def _sanitize_stream_headers(raw_headers: Any) -> dict[str, str]:
    """Keeps safe HTTP headers while dropping Sec-Fetch headers that trigger CDN 403 in ffmpeg."""
    if not isinstance(raw_headers, dict):
        return {}
    return {
        str(k): str(v)
        for k, v in raw_headers.items()
        if not str(k).lower().startswith("sec-fetch-")
    }


def _stream_probe_error(url: str, http_headers: dict[str, str], is_hls: bool = False) -> str | None:
    """Returns an HTTP failure, leaving an inconclusive probe to libmpv."""
    if not url.startswith(("http://", "https://")):
        return None
    headers = dict(http_headers)
    if not is_hls:
        headers.setdefault("Range", "bytes=0-511")
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            status = int(getattr(resp, "status", 200) or 200)
    except urllib.error.HTTPError as exc:
        status = exc.code
    except (urllib.error.URLError, TimeoutError, OSError):
        # A failed connection from the probe does not establish that libmpv cannot open the stream.
        return None

    if status >= 400:
        return f"upstream stream returned HTTP {status}"
    return None


def _run_ytdlp_stream_extract(
    yt_dlp_bin: str,
    webpage_url: str,
    fmt: str,
    extra_args: list[str],
) -> tuple[dict[str, Any] | None, str]:
    cmd = [
        yt_dlp_bin,
        "--no-playlist",
        "--no-warnings",
        "--no-cache-dir",
        *extra_args,
        "-f",
        fmt,
        "-S",
        "abr,asr",
        "--dump-single-json",
        "--socket-timeout",
        "10",
        webpage_url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_SUBPROCESS_ENV, timeout=25.0, check=False)
    except subprocess.TimeoutExpired as exc:
        raise OnlineSearchError("Timed out resolving audio stream") from exc
    except OSError as exc:
        raise OnlineSearchError(f"Failed to launch yt-dlp: {exc}") from exc

    if proc.returncode != 0 or not proc.stdout.strip():
        err_lines = (proc.stderr or "").strip().splitlines()
        detail = err_lines[-1] if err_lines else "stream unavailable"
        if "DRM protected" in detail:
            raise OnlineSearchError("Track is DRM-protected (SoundCloud Go+) — pick another or press [y] for YTM")
        return None, detail

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, "Invalid yt-dlp JSON response while resolving stream"
    return data, ""


def resolve_online_stream(webpage_url: str, *, prefer_alt_client: bool = False) -> OnlineStreamInfo:
    """Resolves a direct audio stream URL via yt-dlp and verifies it is a playable music track."""
    yt_dlp_bin = find_yt_dlp_binary()
    if not yt_dlp_bin:
        raise OnlineSearchError("yt-dlp not found")

    http_fmt = "bestaudio[protocol^=http][vcodec=none]/bestaudio[protocol^=http]/bestaudio/best"
    hls_fmt = "bestaudio[protocol*=m3u8][vcodec=none]/bestaudio[vcodec=none]/bestaudio/best"

    if _is_youtube_url(webpage_url):
        if prefer_alt_client:
            strategies: list[tuple[list[str], str]] = [
                ([], http_fmt),
                ([], hls_fmt),
                (["--extractor-args", "youtube:player_client=android"], http_fmt),
            ]
        else:
            # Prefer Android mobile client first (direct audio without TV/web JS n-challenge 403s)
            strategies = [
                (["--extractor-args", "youtube:player_client=android"], http_fmt),
                ([], http_fmt),
                ([], hls_fmt),
            ]
    else:
        strategies = [([], http_fmt)]

    last_detail = "stream unavailable"
    last_probe_error = None
    for extra_args, fmt in strategies:
        data, err_detail = _run_ytdlp_stream_extract(yt_dlp_bin, webpage_url, fmt, extra_args)
        if data is None:
            if err_detail:
                last_detail = err_detail
            continue

        if data.get("is_live") or data.get("live_status") == "is_live":
            raise OnlineSearchError("Livestreams are not supported — choose a music track")

        extractor_key = str(data.get("extractor_key") or "").lower()
        raw_cats = data.get("categories")
        if "youtube" in extractor_key and isinstance(raw_cats, list) and raw_cats:
            cats_lower = {str(c).strip().lower() for c in raw_cats}
            if "music" not in cats_lower:
                raise OnlineSearchError(
                    f"Not a music track (category {', '.join(str(c) for c in raw_cats)}) — search in YTM instead"
                )

        stream_url = str(data.get("url") or "").strip()
        if not stream_url:
            last_detail = "yt-dlp did not return a playable audio stream URL"
            continue

        headers = _sanitize_stream_headers(data.get("http_headers"))
        proto = str(data.get("protocol") or "").lower()
        is_hls = "m3u8" in proto or ".m3u8" in stream_url.lower()
        probe_error = _stream_probe_error(stream_url, headers, is_hls=is_hls)
        if probe_error is not None:
            last_probe_error = probe_error
            continue

        acodec = str(data.get("acodec") or data.get("ext") or "STREAM").upper()
        if acodec == "MP4A.40.2":
            acodec = "AAC"
        abr = int(round(float(data.get("abr") or data.get("tbr") or 0.0)))
        asr = int(float(data.get("asr") or 0))
        duration = float(data.get("duration") or 0.0)
        thumb_url = _pick_thumbnail_url(data)
        subtitle_url = _pick_subtitle_url(data.get("subtitles"))

        return OnlineStreamInfo(
            stream_url=stream_url,
            codec=acodec,
            bitrate=abr,
            sample_rate=asr,
            duration=duration,
            thumbnail_url=thumb_url,
            http_headers=headers,
            subtitle_url=subtitle_url,
        )

    raise OnlineSearchError(f"Failed to resolve stream: {last_probe_error or last_detail}")


def _pick_subtitle_url(subtitles: Any) -> str:
    """Picks a manual subtitle URL (ru / en / first available) in json3 or vtt format."""
    if not isinstance(subtitles, dict) or not subtitles:
        return ""
    lang_priority = ("ru", "ru-RU", "en", "en-US", "en-GB")
    ordered_langs = [lang for lang in lang_priority if lang in subtitles] + [
        lang for lang in subtitles.keys() if lang not in lang_priority
    ]
    for lang in ordered_langs:
        entries = subtitles.get(lang)
        if not isinstance(entries, list):
            continue
        for preferred_ext in ("json3", "vtt"):
            for entry in entries:
                if isinstance(entry, dict) and entry.get("ext") == preferred_ext and entry.get("url"):
                    return str(entry["url"])
    return ""


def fetch_url_bytes(url: str, timeout: float = 6.0, max_bytes: int = 5 * 1024 * 1024) -> bytes | None:
    """Fetches URL bytes directly into RAM without writing to disk."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "MiLe/1.1 (+https://localhost)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None
            return data
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def _clean_lyrics_query(text: str) -> str:
    cleaned = NOISE_TITLE_RE.sub("", text).strip()
    cleaned = FEAT_RE.sub("", cleaned).strip()
    return cleaned


def _get_lrclib_exact(
    artist: str,
    title: str,
    album: str,
    duration: float,
    prefer_cyrillic: bool,
) -> LyricsData | None:
    """Looks up duration-matched synced lyrics via LRCLIB /api/get for tighter timing."""
    if not artist or not title or duration <= 0:
        return None
    params: dict[str, str] = {
        "artist_name": artist,
        "track_name": title,
        "duration": str(int(round(duration))),
    }
    if album and album.lower() not in ("youtube music", "online", "unknown album"):
        params["album_name"] = album
    encoded = urllib.parse.urlencode(params)
    raw = fetch_url_bytes(f"https://lrclib.net/api/get?{encoded}", timeout=4.5, max_bytes=512 * 1024)
    if not raw:
        return None
    try:
        item = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    if not isinstance(item, dict):
        return None
    synced = str(item.get("syncedLyrics") or "").strip()
    if not synced:
        return None
    if prefer_cyrillic and not _has_cyrillic(synced):
        return None
    parsed = parse_lrc(synced, source="online_lrc")
    return parsed if not parsed.is_empty else None


def _query_lrclib(query: str, duration: float, prefer_cyrillic: bool) -> LyricsData | None:
    encoded = urllib.parse.urlencode({"q": query})
    raw = fetch_url_bytes(f"https://lrclib.net/api/search?{encoded}", timeout=5.0, max_bytes=1024 * 1024)
    if not raw:
        return None
    try:
        items = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    if not isinstance(items, list) or not items:
        return None

    best_item: dict[str, Any] | None = None
    best_score: float = -1e9
    for item in items:
        if not isinstance(item, dict):
            continue
        synced = str(item.get("syncedLyrics") or "").strip()
        plain = str(item.get("plainLyrics") or "").strip()
        if not synced and not plain:
            continue
        sample_text = synced or plain
        item_dur = float(item.get("duration") or 0.0)
        # Weight duration mismatch heavily so timestamps match the exact version/edit
        dur_penalty = (abs(item_dur - duration) * 12.0) if (duration > 0 and item_dur > 0) else 0.0
        cyr_bonus = 2000.0 if (prefer_cyrillic and _has_cyrillic(sample_text)) else 0.0
        score = cyr_bonus + (1000.0 if synced else 0.0) - dur_penalty
        if score > best_score:
            best_score = score
            best_item = item

    if best_item is None:
        return None

    synced = str(best_item.get("syncedLyrics") or "").strip()
    if synced:
        parsed = parse_lrc(synced, source="online_lrc")
        if not parsed.is_empty:
            return parsed
    plain = str(best_item.get("plainLyrics") or "").strip()
    if plain:
        parsed = parse_lrc(plain, source="online_txt")
        if not parsed.is_empty:
            return parsed
    return None


def _query_netease_lrc(query: str, prefer_cyrillic: bool) -> LyricsData | None:
    """Fallback synced LRC lookup via NetEase Cloud Music search API."""
    encoded = urllib.parse.urlencode({"s": query, "type": "1", "limit": "5"})
    raw = fetch_url_bytes(
        f"https://music.163.com/api/search/get?{encoded}",
        timeout=5.0,
        max_bytes=512 * 1024,
    )
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None

    songs = (data.get("result") or {}).get("songs")
    if not isinstance(songs, list):
        return None

    fallback_plain: LyricsData | None = None
    for song in songs[:3]:
        if not isinstance(song, dict) or not song.get("id"):
            continue
        sid = song["id"]
        lrc_raw = fetch_url_bytes(
            f"https://music.163.com/api/song/lyric?id={sid}&lv=1",
            timeout=5.0,
            max_bytes=512 * 1024,
        )
        if not lrc_raw:
            continue
        try:
            lrc_json = json.loads(lrc_raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            continue
        lyric_text = str((lrc_json.get("lrc") or {}).get("lyric") or "").strip()
        if not lyric_text:
            continue
        parsed = parse_lrc(lyric_text, source="online_lrc")
        if parsed.is_empty:
            continue
        if prefer_cyrillic and not _has_cyrillic(lyric_text):
            if fallback_plain is None:
                fallback_plain = parsed
            continue
        return parsed
    return fallback_plain


def _query_lyrics_ovh(artist: str, title: str) -> LyricsData | None:
    """Plain lyrics JSON fallback via api.lyrics.ovh."""
    if not artist or not title:
        return None
    url = f"https://api.lyrics.ovh/v1/{urllib.parse.quote(artist)}/{urllib.parse.quote(title)}"
    raw = fetch_url_bytes(url, timeout=5.0, max_bytes=512 * 1024)
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    text = str(data.get("lyrics") or "").strip()
    if not text:
        return None
    parsed = parse_lrc(text, source="online_txt")
    return parsed if not parsed.is_empty else None


def _suggest_canonical_artist_title(query: str) -> tuple[str, str] | None:
    """Normalizes noisy track titles via the Deezer/lyrics.ovh suggest catalog."""
    raw = fetch_url_bytes(
        f"https://api.lyrics.ovh/suggest/{urllib.parse.quote(query)}",
        timeout=4.0,
        max_bytes=256 * 1024,
    )
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    items = data.get("data")
    if isinstance(items, list) and items:
        first = items[0]
        if isinstance(first, dict):
            t_title = str(first.get("title_short") or first.get("title") or "").strip()
            t_artist = str((first.get("artist") or {}).get("name") or "").strip()
            if t_artist and t_title:
                return t_artist, t_title
    return None


def _parse_youtube_subtitles(subtitle_url: str) -> LyricsData | None:
    """Parses YouTube subtitles (json3 or vtt) into synced LyricLine entries."""
    if not subtitle_url:
        return None
    raw = fetch_url_bytes(subtitle_url, timeout=5.0, max_bytes=1024 * 1024)
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace").strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
            lines: list[LyricLine] = []
            for ev in payload.get("events", []):
                if not isinstance(ev, dict) or "tStartMs" not in ev or not ev.get("segs"):
                    continue
                ev_start = max(0.0, float(ev["tStartMs"]) / 1000.0)
                raw_words: list[tuple[float, str]] = []
                seg_pieces: list[str] = []
                for seg in ev["segs"]:
                    seg_txt = str(seg.get("utf8") or "").replace("\n", " ")
                    seg_pieces.append(seg_txt)
                    seg_t = ev_start + max(0.0, float(seg.get("tOffsetMs") or 0.0) / 1000.0)
                    toks = seg_txt.strip().split()
                    for tok in toks:
                        raw_words.append((seg_t, tok))
                joined = "".join(seg_pieces).strip()
                if joined:
                    word_timings = tuple(
                        WordTiming(
                            start=st,
                            end=(
                                raw_words[idx + 1][0]
                                if idx + 1 < len(raw_words)
                                else (st + max(0.28, len(tok) * 0.09))
                            ),
                            text=tok,
                        )
                        for idx, (st, tok) in enumerate(raw_words)
                    )
                    lines.append(LyricLine(timestamp=ev_start, text=joined, words=word_timings))
            if lines:
                return LyricsData(lines=lines, is_synced=True, source="yt_subs")
        except Exception:
            pass
    # Fallback parser for WebVTT subtitles
    vtt_lines: list[LyricLine] = []
    ts_re = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->")
    cur_ts: float | None = None
    buf: list[str] = []
    for raw_line in text.splitlines():
        s = raw_line.strip()
        m = ts_re.match(s)
        if m:
            if cur_ts is not None and buf:
                vtt_lines.append(LyricLine(timestamp=cur_ts, text=" ".join(buf)))
            buf.clear()
            h = int(m.group(1) or 0)
            mi = int(m.group(2))
            sec = int(m.group(3))
            ms = int(m.group(4))
            cur_ts = h * 3600.0 + mi * 60.0 + sec + ms / 1000.0
        elif not s:
            if cur_ts is not None and buf:
                vtt_lines.append(LyricLine(timestamp=cur_ts, text=" ".join(buf)))
            cur_ts = None
            buf.clear()
        elif cur_ts is not None and not s.startswith(("WEBVTT", "Kind:", "Language:")):
            clean = re.sub(r"<[^>]+>", "", s).strip()
            if clean:
                buf.append(clean)
    if cur_ts is not None and buf:
        vtt_lines.append(LyricLine(timestamp=cur_ts, text=" ".join(buf)))
    return LyricsData(lines=vtt_lines, is_synced=True, source="yt_subs") if vtt_lines else None


def fetch_online_lyrics(
    artist: str,
    title: str,
    duration: float = 0.0,
    subtitle_url: str = "",
    album: str = "",
) -> LyricsData:
    """Fetches lyrics into RAM via multi-provider fallback: LRCLIB -> NetEase -> lyrics.ovh -> YouTube subs."""
    clean_title = _clean_lyrics_query(title)
    clean_artist = _clean_lyrics_query(artist)
    has_artist = bool(clean_artist) and clean_artist.lower() not in (
        "online",
        "online artist",
        "unknown artist",
        "неизвестный исполнитель",
    )

    queries: list[str] = []
    if has_artist and clean_title:
        queries.append(f"{clean_artist} {clean_title}")
    if clean_title:
        queries.append(clean_title)

    prefer_cyrillic = _has_cyrillic(f"{clean_artist} {clean_title}")

    # 1. LRCLIB exact version/duration match first, then search fallback
    if has_artist and clean_title and duration > 0:
        exact = _get_lrclib_exact(clean_artist, clean_title, album, duration, prefer_cyrillic)
        if exact is not None:
            return exact

    for query in queries:
        found = _query_lrclib(query, duration, prefer_cyrillic)
        if found is not None:
            return found

    # 2. Canonicalize noisy titles via suggest catalog, then retry LRCLIB
    canonical = _suggest_canonical_artist_title(queries[0]) if queries else None
    if canonical is not None:
        c_artist, c_title = canonical
        c_query = f"{c_artist} {c_title}"
        c_cyr = prefer_cyrillic or _has_cyrillic(c_query)
        found = _query_lrclib(c_query, duration, c_cyr)
        if found is not None:
            return found

    # 3. NetEase Cloud Music (synced LRC catalog covering Russian and international tracks)
    for query in queries:
        found = _query_netease_lrc(query, prefer_cyrillic)
        if found is not None:
            return found

    # 4. Lyrics.ovh plain lyrics
    if has_artist and clean_title:
        found = _query_lyrics_ovh(clean_artist, clean_title)
        if found is not None:
            return found
    if canonical is not None:
        found = _query_lyrics_ovh(canonical[0], canonical[1])
        if found is not None:
            return found

    # 5. Track subtitles fallback (json3/vtt)
    if subtitle_url:
        subs = _parse_youtube_subtitles(subtitle_url)
        if subs is not None:
            return subs

    return LyricsData(lines=[], is_synced=False, source="none")


def download_online_track(webpage_url: str, target_dir: Path) -> Path:
    """Explicitly downloads an online track as an MP3 file into target_dir."""
    yt_dlp_bin = find_yt_dlp_binary()
    if not yt_dlp_bin:
        raise OnlineSearchError("yt-dlp not found")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_tpl = str(target_dir / "%(artist,uploader)s - %(title)s.%(ext)s")
    cmd = [
        yt_dlp_bin,
        "--no-playlist",
        "--no-warnings",
        "-x",
        "--audio-format",
        "mp3",
        "--audio-quality",
        "0",
        "--embed-thumbnail",
        "--add-metadata",
        "--print",
        "after_move:filepath",
        "-o",
        out_tpl,
        webpage_url,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_SUBPROCESS_ENV,
            timeout=180.0,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise OnlineSearchError("Timed out saving MP3 after 180 seconds") from exc
    except OSError as exc:
        raise OnlineSearchError(f"Failed to launch yt-dlp: {exc}") from exc
    if proc.returncode != 0 or not proc.stdout.strip():
        err = (proc.stderr or "").strip().splitlines()
        raise OnlineSearchError(err[-1] if err else "Failed to save MP3")
    saved = proc.stdout.strip().splitlines()[-1].strip()
    return Path(saved)
