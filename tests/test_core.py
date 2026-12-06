"""Unit tests for config, LRC parsing, queue behavior, playlists, 3D disc, and cover protocols."""

from __future__ import annotations

import dataclasses
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Local compatibility shim when invoked under older system Python (target stack is 3.11+)
if sys.version_info < (3, 10):
    _orig_dataclass = dataclasses.dataclass

    def _compat_dataclass(*args: object, **kwargs: object) -> object:
        kwargs.pop("slots", None)
        return _orig_dataclass(*args, **kwargs)  # type: ignore[arg-type]

    dataclasses.dataclass = _compat_dataclass  # type: ignore[assignment]

# Lightweight stubs if tests run prior to dependency installation
try:
    import mutagen  # noqa: F401
    import mutagen.flac  # noqa: F401
except ImportError:
    mutagen_stub = types.ModuleType("mutagen")
    mutagen_stub.File = lambda *_args, **_kwargs: None  # type: ignore[attr-defined]
    mutagen_flac_stub = types.ModuleType("mutagen.flac")
    mutagen_flac_stub.Picture = type("Picture", (), {})  # type: ignore[attr-defined]
    sys.modules["mutagen"] = mutagen_stub
    sys.modules["mutagen.flac"] = mutagen_flac_stub

try:
    import rich.repr  # noqa: F401
    import rich.style  # noqa: F401
    import rich.text  # noqa: F401
except ImportError:
    rich_stub = types.ModuleType("rich")
    rich_style_stub = types.ModuleType("rich.style")
    rich_text_stub = types.ModuleType("rich.text")

    class _DummyStyle:
        def __init__(self, **_kwargs: object) -> None:
            pass

    class _DummyText:
        def __init__(self, text: str = "") -> None:
            self.plain = text

        def append(self, text: str, style: object = None) -> None:
            self.plain += text

    rich_style_stub.Style = _DummyStyle  # type: ignore[attr-defined]
    rich_text_stub.Text = _DummyText  # type: ignore[attr-defined]
    sys.modules["rich"] = rich_stub
    sys.modules["rich.style"] = rich_style_stub
    sys.modules["rich.text"] = rich_text_stub

from mile.audio_engine import AudioEngine, AudioEngineError, _format_mpv_error  # noqa: E402
from mile.config import CoverBackend, PlayerConfig, RepeatMode, load_config, save_config  # noqa: E402
from mile.cover_renderer import (  # noqa: E402
    PreparedCover,
    TerminalProtocol,
    build_iterm2_sequence,
    build_kitty_sequence,
    compute_fitted_box,
    detect_terminal_protocol,
    render_3d_disc_frame,
)
from mile.library import MusicLibrary, PlaybackQueue, PlaylistStore, filter_track_indices  # noqa: E402
from mile.lyrics import load_lyrics_for_track, parse_lrc  # noqa: E402
from mile.metadata import TrackMetadata  # noqa: E402
from mile.online import (  # noqa: E402
    OnlineSearchError,
    _parse_ytm_song_item,
    _query_lrclib,
    fetch_online_lyrics,
    resolve_online_stream,
    search_online_tracks,
)


class ConfigTests(unittest.TestCase):
    def test_roundtrip_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = PlayerConfig(
                music_dir="~/Music",
                volume=150,
                muted=True,
                shuffle=True,
                repeat_mode=RepeatMode.ONE,
                last_track="/tmp/song.flac",
                last_position=42.5,
                cover_backend=CoverBackend.KITTY,
            )
            save_config(cfg, cfg_path)
            loaded = load_config(cfg_path)
            self.assertEqual(loaded.volume, 100)
            self.assertTrue(loaded.muted)
            self.assertTrue(loaded.shuffle)
            self.assertEqual(loaded.repeat_mode, RepeatMode.ONE)
            self.assertEqual(loaded.last_track, "/tmp/song.flac")
            self.assertAlmostEqual(loaded.last_position, 42.5)
            self.assertEqual(loaded.cover_backend, CoverBackend.KITTY)


class LyricsTests(unittest.TestCase):
    def test_parse_lrc_multitags_offset_and_binary_search(self) -> None:
        raw = """
        [ti:Demo Track]
        [ar:Artist]
        [offset:500]
        [00:05.00]First <00:05.50>line
        [00:10.00][00:30.25]Chorus line
        [00:20.00]Verse two
        """
        lyrics = parse_lrc(raw, source="lrc")
        self.assertTrue(lyrics.is_synced)
        # Sorted timestamps after -500ms offset: 4.5, 9.5, 19.5, 29.75
        self.assertEqual(len(lyrics.lines), 4)
        self.assertAlmostEqual(lyrics.lines[0].timestamp or 0.0, 4.5)
        self.assertEqual(lyrics.lines[0].text, "First line")
        self.assertEqual(lyrics.lines[1].text, "Chorus line")
        self.assertEqual(lyrics.lines[3].text, "Chorus line")

        self.assertIsNone(lyrics.active_index(2.0))
        self.assertEqual(lyrics.active_index(4.5), 0)
        self.assertEqual(lyrics.active_index(12.0), 1)
        self.assertEqual(lyrics.active_index(20.0), 2)
        self.assertEqual(lyrics.active_index(35.0), 3)

        # Enhanced LRC word timing and proportional word progression on standard lines
        self.assertEqual(lyrics.active_word_index(0, 4.6), 0)
        self.assertEqual(lyrics.active_word_index(0, 5.1), 1)
        self.assertEqual(lyrics.active_word_index(1, 9.6), 0)
        self.assertGreaterEqual(lyrics.active_word_index(1, 13.5) or 0, 1)

    def test_unsynced_fallback(self) -> None:
        lyrics = parse_lrc("Line A\n\nLine B\n", source="txt")
        self.assertFalse(lyrics.is_synced)
        self.assertEqual(len(lyrics.lines), 3)
        self.assertIsNone(lyrics.active_index(10.0))

    def test_sidecar_lrc_and_txt_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            track = Path(tmp) / "song.flac"
            track.write_bytes(b"")
            txt = Path(tmp) / "song.txt"
            txt.write_text("Plain txt line", encoding="utf-8")
            self.assertEqual(load_lyrics_for_track(track).source, "txt")

            lrc = Path(tmp) / "song.lrc"
            lrc.write_text("[00:01.00]Synced lrc line", encoding="utf-8")
            loaded = load_lyrics_for_track(track)
            self.assertEqual(loaded.source, "lrc")
            self.assertTrue(loaded.is_synced)
            self.assertEqual(loaded.active_index(1.5), 0)


class QueueTests(unittest.TestCase):
    def _make_tracks(self, count: int) -> list[TrackMetadata]:
        return [
            TrackMetadata(
                path=f"/music/t{i}.mp3",
                title=f"Track {i}",
                artist="Band" if i % 2 == 0 else "Solo",
                album="Album",
                duration=180.0,
                bitrate=320,
                sample_rate=44100,
                bits_per_sample=0,
                codec="MP3",
                track_number=i + 1,
                year="2024",
                has_cover=False,
                mtime_ns=1,
                size=1000,
            )
            for i in range(count)
        ]

    def test_repeat_modes_and_history(self) -> None:
        tracks = self._make_tracks(3)
        q = PlaybackQueue(shuffle=False, repeat_mode=RepeatMode.OFF)
        q.set_tracks(tracks)
        q.select_index(0)

        self.assertEqual(q.next_track(manual=False).path, "/music/t1.mp3")  # type: ignore[union-attr]
        self.assertEqual(q.next_track(manual=False).path, "/music/t2.mp3")  # type: ignore[union-attr]
        self.assertIsNone(q.next_track(manual=False))

        q.repeat_mode = RepeatMode.ONE
        self.assertEqual(q.next_track(manual=False).path, "/music/t2.mp3")  # type: ignore[union-attr]
        q.repeat_mode = RepeatMode.ALL
        self.assertEqual(q.next_track(manual=False).path, "/music/t0.mp3")  # type: ignore[union-attr]
        self.assertEqual(q.previous_track().path, "/music/t2.mp3")  # type: ignore[union-attr]

    def test_filter_tracks(self) -> None:
        tracks = self._make_tracks(4)
        self.assertEqual(filter_track_indices(tracks, "solo track"), [1, 3])

    def test_shuffle_repeats_without_immediate_duplicate(self) -> None:
        tracks = self._make_tracks(3)
        q = PlaybackQueue(shuffle=True, repeat_mode=RepeatMode.ALL)
        q.set_tracks(tracks)
        q.select_index(0)
        seen = [q.current_track().path]  # type: ignore[union-attr]
        for _ in range(2):
            seen.append(q.next_track(manual=False).path)  # type: ignore[union-attr]
        self.assertEqual(len(set(seen)), 3)
        last = q.current_track().path  # type: ignore[union-attr]
        nxt = q.next_track(manual=False).path  # type: ignore[union-attr]
        self.assertNotEqual(last, nxt)

    def test_library_scan_skips_appledouble_and_uses_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            music = root / "Music"
            music.mkdir()
            (music / "._ghost.mp3").write_bytes(b"appledouble")
            song = music / "track.flac"
            song.write_bytes(b"fake-flac")
            cache_path = root / "cache.json"

            lib = MusicLibrary(cache_path=cache_path)
            first = lib.scan(music)
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0].codec, "FLAC")
            self.assertTrue(cache_path.exists())

            with patch("mile.library.read_metadata", side_effect=AssertionError("Should hit cache")):
                second = lib.scan(music)
            self.assertEqual(len(second), 1)


class AudioEngineTests(unittest.TestCase):
    def test_missing_mpv_raises_clean_error(self) -> None:
        with patch("mile.audio_engine._mpv", None):
            with self.assertRaises(AudioEngineError):
                AudioEngine()


class CoverRendererTests(unittest.TestCase):
    def test_terminal_autodetect(self) -> None:
        with patch("mile.cover_renderer.shutil.which", return_value="/opt/homebrew/bin/chafa"):
            self.assertEqual(
                detect_terminal_protocol("auto", {"TERM_PROGRAM": "ghostty"}),
                TerminalProtocol.KITTY,
            )
            self.assertEqual(
                detect_terminal_protocol("auto", {"KITTY_WINDOW_ID": "1"}),
                TerminalProtocol.KITTY,
            )
            self.assertEqual(
                detect_terminal_protocol("auto", {"TERM_PROGRAM": "WezTerm"}),
                TerminalProtocol.KITTY,
            )
            self.assertEqual(
                detect_terminal_protocol("auto", {"TERM_PROGRAM": "iTerm.app"}),
                TerminalProtocol.ITERM2,
            )
            self.assertEqual(
                detect_terminal_protocol("auto", {"LC_TERMINAL": "iTerm2"}),
                TerminalProtocol.ITERM2,
            )
            self.assertEqual(
                detect_terminal_protocol("auto", {"TERM_PROGRAM": "Apple_Terminal"}),
                TerminalProtocol.CHAFA,
            )

        with patch("mile.cover_renderer.shutil.which", return_value=None), patch(
            "mile.cover_renderer.os.path.isfile", return_value=False
        ):
            self.assertEqual(
                detect_terminal_protocol("auto", {"TERM_PROGRAM": "Apple_Terminal"}),
                TerminalProtocol.HALFBLOCK,
            )

        self.assertEqual(detect_terminal_protocol("ascii", {}), TerminalProtocol.ASCII)

    def test_aspect_fit_and_escape_sequences(self) -> None:
        cols, rows, ox, oy = compute_fitted_box(1000, 1000, 30, 15, cell_aspect=2.0)
        self.assertEqual((cols, rows, ox, oy), (30, 15, 0, 0))

        kitty_seq = build_kitty_sequence(b"\x89PNG\r\n\x1a\n" + b"0" * 5000, 3, 5, 20, 10)
        self.assertIn("\x1b_Ga=d,d=I,i=1,q=2\x1b\\", kitty_seq)
        self.assertIn("\x1b7\x1b[5;3H", kitty_seq)
        self.assertIn("a=T,f=100,t=d,i=1,p=1,c=20,r=10,C=1,q=2,m=1;", kitty_seq)
        self.assertTrue(kitty_seq.endswith("\x1b8"))

        iterm_seq = build_iterm2_sequence(b"PNGDATA", 4, 6, 20, 10, clear_box=(2, 4, 24, 12))
        self.assertIn("\x1b]1337;File=inline=1;width=20;height=10;preserveAspectRatio=1;size=7:", iterm_seq)
        self.assertTrue(iterm_seq.endswith("\x1b8"))


class OnlineSearchTests(unittest.TestCase):
    def test_search_and_resolve_parse(self) -> None:
        # 1. Verify YouTube Music Songs item parsing
        ytm_item = {
            "musicResponsiveListItemRenderer": {
                "playlistItemData": {"videoId": "fK4JFrcPP2I"},
                "thumbnail": {
                    "musicThumbnailRenderer": {
                        "thumbnail": {
                            "thumbnails": [{"url": "https://lh3.googleusercontent.com/abc=w120-h120-l90-rj"}]
                        }
                    }
                },
                "flexColumns": [
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Henny+"}]}}},
                    {
                        "musicResponsiveListItemFlexColumnRenderer": {
                            "text": {
                                "runs": [
                                    {"text": "9mice"},
                                    {"text": " • "},
                                    {"text": "Henny+"},
                                    {"text": " • "},
                                    {"text": "2:39"},
                                ]
                            }
                        }
                    },
                ],
            }
        }
        ytm_track = _parse_ytm_song_item(ytm_item, 1)
        self.assertIsNotNone(ytm_track)
        self.assertEqual(ytm_track.title, "Henny+")  # type: ignore[union-attr]
        self.assertEqual(ytm_track.artist, "9mice")  # type: ignore[union-attr]
        self.assertEqual(ytm_track.album, "Henny+")  # type: ignore[union-attr]
        self.assertAlmostEqual(ytm_track.duration, 159.0)  # type: ignore[union-attr]
        self.assertEqual(ytm_track.path, "https://music.youtube.com/watch?v=fK4JFrcPP2I")  # type: ignore[union-attr]
        self.assertIn("=w544-h544-l90-rj", ytm_track.thumbnail_url)  # type: ignore[union-attr]

        # 2. Verify yt-dlp fallback drops channels and non-music videos
        channel_row = (
            '{"title": "Artist Channel", "ie_key": "YoutubeTab", '
            '"webpage_url": "https://www.youtube.com/channel/UC123456"}'
        )
        vlog_row = (
            '{"title": "Travel Vlog and Interview 2025", "duration": 620, '
            '"uploader": "VlogChannel", "webpage_url": "https://www.youtube.com/watch?v=v999"}'
        )
        fake_row = (
            '{"title": "Artist Name - Track Title (Official Video)", "duration": 215, '
            '"uploader": "Artist - Topic", "webpage_url": "https://www.youtube.com/watch?v=1", '
            '"thumbnails": [{"url": "https://example.com/thumb.jpg", "width": 360}]}'
        )
        fake_proc = types.SimpleNamespace(
            returncode=0, stdout=channel_row + "\n" + vlog_row + "\n" + fake_row + "\n", stderr=""
        )
        with (
            patch("mile.online._search_ytmusic_songs", return_value=[]),
            patch("mile.online.find_yt_dlp_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            patch("mile.online.subprocess.run", return_value=fake_proc),
        ):
            tracks = search_online_tracks("Artist Name", source="auto", limit=5)
            self.assertEqual(len(tracks), 1)
            self.assertEqual(tracks[0].artist, "Artist Name")
            self.assertEqual(tracks[0].title, "Track Title")
            self.assertTrue(tracks[0].is_stream)
            self.assertEqual(tracks[0].thumbnail_url, "https://example.com/thumb.jpg")

        # 3. Verify valid YouTube Music Songs results never pull SoundCloud/YT fallback behind them
        with (
            patch("mile.online._search_ytmusic_songs", return_value=[ytm_track]),
            patch("mile.online._search_via_ytdlp_music_only") as ytdlp_mock,
        ):
            pure_ytm = search_online_tracks("Henny+", source="auto", limit=10)
            self.assertEqual(len(pure_ytm), 1)
            self.assertEqual(pure_ytm[0].path, ytm_track.path)  # type: ignore[union-attr]
            ytdlp_mock.assert_not_called()

        # 3. Verify Music category enforcement, header sanitization, and 403 probe fallback in resolve_online_stream
        resolve_json_403 = (
            '{"url": "https://bad.example.com/403.webm", "acodec": "opus", '
            '"abr": 128, "asr": 48000, "duration": 215, "categories": ["Music"], '
            '"extractor_key": "Youtube", "http_headers": {"User-Agent": "TestUA", "Sec-Fetch-Mode": "navigate"}}'
        )
        resolve_json_ok = (
            '{"url": "https://cdn.example.com/audio.webm", "acodec": "opus", '
            '"abr": 145.5, "asr": 48000, "duration": 215, "categories": ["Music"], '
            '"extractor_key": "Youtube", "http_headers": {"User-Agent": "TestUA", "Sec-Fetch-Mode": "navigate"}}'
        )
        fake_proc_403 = types.SimpleNamespace(returncode=0, stdout=resolve_json_403, stderr="")
        fake_proc_ok = types.SimpleNamespace(returncode=0, stdout=resolve_json_ok, stderr="")
        with (
            patch("mile.online.find_yt_dlp_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            patch("mile.online.subprocess.run", side_effect=[fake_proc_403, fake_proc_ok]),
            patch("mile.online._stream_probe_error", side_effect=["upstream stream returned HTTP 403", None]),
        ):
            info = resolve_online_stream("https://music.youtube.com/watch?v=1")
            self.assertEqual(info.stream_url, "https://cdn.example.com/audio.webm")
            self.assertEqual(info.codec, "OPUS")
            self.assertEqual(info.bitrate, 146)
            self.assertEqual(info.sample_rate, 48000)
            self.assertNotIn("Sec-Fetch-Mode", info.http_headers)
            self.assertEqual(info.http_headers.get("User-Agent"), "TestUA")

        compact_err = _format_mpv_error(
            "[stream] Failed to open https://rr2.googlevideo.com/videoplayback?expire=999&sig=ABCDEF"
        )
        self.assertEqual(compact_err, "mpv playback error: [stream] Failed to open https://rr2.googlevideo.com/videoplayback?...")

        bad_video_json = (
            '{"url": "https://cdn.example.com/v.webm", "acodec": "opus", '
            '"duration": 300, "categories": ["Gaming"], "extractor_key": "Youtube"}'
        )
        fake_bad = types.SimpleNamespace(returncode=0, stdout=bad_video_json, stderr="")
        with (
            patch("mile.online.find_yt_dlp_binary", return_value="/opt/homebrew/bin/yt-dlp"),
            patch("mile.online.subprocess.run", return_value=fake_bad),
            patch("mile.online._stream_probe_error", return_value=None),
        ):
            with self.assertRaises(OnlineSearchError):
                resolve_online_stream("https://www.youtube.com/watch?v=bad")

    def test_stream_resolution_reports_probe_failure(self) -> None:
        from urllib.error import HTTPError

        stream_url = "https://cdn.example.com/audio.webm"
        track_url = "https://soundcloud.com/artist/track"
        cases = [
            (HTTPError(stream_url, code, "test error", {}, None), f"HTTP {code}")
            for code in (401, 403, 404, 410, 503)
        ]
        for error, message in cases:
            with (
                self.subTest(message=message),
                patch("mile.online.find_yt_dlp_binary", return_value="yt-dlp"),
                patch("mile.online._run_ytdlp_stream_extract", return_value=({"url": stream_url}, "")),
                patch("mile.online.urllib.request.urlopen", side_effect=error),
                self.assertRaisesRegex(OnlineSearchError, message),
            ):
                resolve_online_stream(track_url)

    def test_stream_resolution_leaves_inconclusive_probe_to_player(self) -> None:
        from urllib.error import URLError

        stream_url = "https://cdn.example.com/audio.webm"
        track_url = "https://soundcloud.com/artist/track"
        for error in (TimeoutError(), URLError(TimeoutError()), URLError("connection failed")):
            with (
                self.subTest(error=error),
                patch("mile.online.find_yt_dlp_binary", return_value="yt-dlp"),
                patch("mile.online._run_ytdlp_stream_extract", return_value=({"url": stream_url}, "")),
                patch("mile.online.urllib.request.urlopen", side_effect=error),
            ):
                self.assertEqual(resolve_online_stream(track_url).stream_url, stream_url)

    def test_russian_lyrics_cyrillic_priority_and_fallbacks(self) -> None:
        lrclib_payload = (
            '[{"id": 1, "duration": 240, "plainLyrics": "Warm place..."},'
            '{"id": 2, "duration": 240, "syncedLyrics": "[00:44.75] Тёплое место"}]'
        ).encode("utf-8")
        with patch("mile.online.fetch_url_bytes", return_value=lrclib_payload):
            res = _query_lrclib("Кино Группа крови", duration=240.0, prefer_cyrillic=True)
        self.assertIsNotNone(res)
        self.assertTrue(res.is_synced)  # type: ignore[union-attr]
        self.assertIn("Тёплое место", res.lines[0].text)  # type: ignore[union-attr]

        json3_sub = '{"events":[{"tStartMs":1500,"segs":[{"utf8":"Привет, мир"}]}]}'.encode("utf-8")

        def _fake_fetch(url: str, **_kwargs: object) -> bytes | None:
            if "subs.example" in url:
                return json3_sub
            return None

        with patch("mile.online.fetch_url_bytes", side_effect=_fake_fetch):
            sub_lyrics = fetch_online_lyrics(
                "Группа",
                "Неизвестная песня",
                subtitle_url="https://subs.example/ru.json3",
            )
        self.assertEqual(sub_lyrics.source, "yt_subs")
        self.assertIn("Привет, мир", sub_lyrics.lines[0].text)


class PlaylistAnd3DDiscTests(unittest.TestCase):
    def test_playlist_store_crud_and_persistence(self) -> None:
        t1 = TrackMetadata(
            path="https://example.com/1",
            title="Группа крови",
            artist="Кино",
            album="Online",
            duration=240.0,
            bitrate=128,
            sample_rate=48000,
            bits_per_sample=0,
            codec="OPUS",
            track_number=0,
            year="",
            has_cover=True,
            mtime_ns=0,
            size=0,
            is_stream=True,
        )
        t2 = TrackMetadata(
            path="/music/song2.mp3",
            title="Звезда",
            artist="Кино",
            album="Звезда по имени Солнце",
            duration=210.0,
            bitrate=320,
            sample_rate=44100,
            bits_per_sample=0,
            codec="MP3",
            track_number=1,
            year="1989",
            has_cover=False,
            mtime_ns=1,
            size=100,
        )
        with tempfile.TemporaryDirectory() as tmp:
            pl_file = Path(tmp) / "playlists.json"
            store = PlaylistStore(file_path=pl_file)
            self.assertIn("Favorites", store.names())
            self.assertTrue(store.create_playlist("Russian Rock"))
            self.assertTrue(store.add_track(t1))
            self.assertFalse(store.add_track(t1))  # deduplicated by path
            self.assertTrue(store.add_track(t2))
            self.assertEqual(store.move_track(1, -1), 0)
            self.assertEqual(store.get_tracks()[0].title, "Звезда")

            reloaded = PlaylistStore(file_path=pl_file)
            self.assertEqual(reloaded.active_playlist, "Russian Rock")
            self.assertEqual(len(reloaded.get_tracks()), 2)
            self.assertTrue(reloaded.remove_track(0))
            self.assertTrue(reloaded.delete_playlist("Russian Rock"))
            self.assertFalse(reloaded.delete_playlist("Favorites"))

    def test_3d_disc_three_axis_poses(self) -> None:
        size = 32
        rgb = bytes([210, 120, 80] * (size * size))
        lum = bytes([185] * (size * size))
        prepared = PreparedCover(size=size, rgb_bytes=rgb, lum_bytes=lum)

        front = render_3d_disc_frame(prepared, 44, 22, ax=0.0, ay=0.0, az=0.0, colored=True)
        tilted = render_3d_disc_frame(prepared, 44, 22, ax=0.85, ay=0.65, az=1.2, colored=True)
        edge_on = render_3d_disc_frame(prepared, 44, 22, ax=0.0, ay=1.55, az=0.0, colored=False)

        self.assertNotEqual(front.plain, tilted.plain)
        self.assertIn("\n", front.plain)
        self.assertGreater(len(edge_on.plain.strip()), 5)
        self.assertLessEqual(len(front.plain.splitlines()), 22)


if __name__ == "__main__":
    unittest.main()
