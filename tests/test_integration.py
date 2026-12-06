"""Integration tests for Pillow, chafa, mutagen, libmpv, and headless Textual UI."""

from __future__ import annotations

import shutil
import sys
import tempfile
import threading
import unittest
import wave
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import os

# Tests must not need a sound card (CI runners have none) and must not play audio aloud.
os.environ.setdefault("MILE_AO", "null")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class IntegrationTests(unittest.TestCase):
    def _make_png_bytes(self, width: int = 64, height: int = 64) -> bytes:
        from PIL import Image

        img = Image.new("RGBA", (width, height), (80, 140, 220, 255))
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def _make_wav_file(self, path: Path, duration_sec: float = 1.5, sample_rate: int = 22050) -> None:
        frames = int(duration_sec * sample_rate)
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"\x00\x00" * frames)

    def test_real_pillow_and_chafa_cover_rendering(self) -> None:
        from mile.cover_renderer import CoverRenderer, TerminalProtocol

        png = self._make_png_bytes()

        ascii_renderer = CoverRenderer(preferred_backend="ascii")
        res_ascii = ascii_renderer.render(png, box_width=16, box_height=8)
        self.assertEqual(res_ascii.protocol, TerminalProtocol.ASCII)
        self.assertTrue(res_ascii.has_image)
        self.assertIsNotNone(res_ascii.renderable)
        self.assertTrue(all(ord(ch) < 128 for ch in res_ascii.renderable.plain))  # type: ignore[union-attr]

        half_renderer = CoverRenderer(preferred_backend="halfblock")
        res_half = half_renderer.render(png, box_width=16, box_height=8)
        self.assertEqual(res_half.protocol, TerminalProtocol.HALFBLOCK)
        self.assertTrue(res_half.has_image)
        self.assertIsNotNone(res_half.renderable)
        self.assertIn("▀", res_half.renderable.plain)  # type: ignore[union-attr]

        with patch.dict("os.environ"):
            # A developer running the tests inside Windows Terminal must not change the result.
            import os

            os.environ.pop("WT_SESSION", None)
            kitty_renderer = CoverRenderer(preferred_backend="kitty")
        res_kitty = kitty_renderer.render(png, box_width=16, box_height=8, region_x=2, region_y=3)
        self.assertEqual(res_kitty.protocol, TerminalProtocol.KITTY)
        self.assertIsNotNone(res_kitty.escape_sequence)
        self.assertIn("\x1b_Ga=T,f=100", res_kitty.escape_sequence)  # type: ignore[arg-type]

        if shutil.which("chafa"):
            chafa_renderer = CoverRenderer(preferred_backend="chafa")
            res_chafa = chafa_renderer.render(png, box_width=16, box_height=8)
            self.assertEqual(res_chafa.protocol, TerminalProtocol.CHAFA)
            self.assertTrue(res_chafa.has_image)
            self.assertIsNotNone(res_chafa.renderable)

        disc_frames = ascii_renderer.render_disc_frames(png, box_width=36, box_height=18, num_frames=12)
        self.assertEqual(len(disc_frames), 12)
        self.assertNotEqual(disc_frames[0].plain, disc_frames[3].plain)
        self.assertTrue(all(ord(ch) < 128 for ch in disc_frames[0].plain))

    def test_real_wav_metadata_folder_cover_and_lyrics(self) -> None:
        from mile.lyrics import load_lyrics_for_track
        from mile.metadata import extract_cover_bytes, read_metadata

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav_path = root / "01 - Demo Song.wav"
            self._make_wav_file(wav_path)
            (root / "cover.png").write_bytes(self._make_png_bytes(48, 48))
            (root / "01 - Demo Song.lrc").write_text("[00:00.20]Hello macOS\n[00:01.00]Line two\n", encoding="utf-8")

            meta = read_metadata(wav_path)
            self.assertEqual(meta.codec, "WAV")
            self.assertEqual(meta.sample_rate, 22050)
            self.assertGreater(meta.duration, 1.0)
            self.assertTrue(meta.has_cover)

            cover = extract_cover_bytes(wav_path)
            self.assertIsNotNone(cover)

            lyrics = load_lyrics_for_track(wav_path)
            self.assertTrue(lyrics.is_synced)
            self.assertEqual(lyrics.active_index(0.5), 0)
            self.assertEqual(lyrics.active_index(1.2), 1)

    def test_real_id3_tags_apic_and_sylt_extraction(self) -> None:
        from mutagen.id3 import APIC, SYLT, TALB, TIT2, TPE1, Encoding
        from mutagen.wave import WAVE

        from mile.lyrics import load_lyrics_for_track
        from mile.metadata import extract_cover_bytes, read_metadata

        with tempfile.TemporaryDirectory() as tmp:
            wav_with_id3 = Path(tmp) / "tagged.wav"
            self._make_wav_file(wav_with_id3)

            png_bytes = self._make_png_bytes(32, 32)
            audio = WAVE(str(wav_with_id3))
            if audio.tags is None:
                audio.add_tags()
            assert audio.tags is not None
            audio.tags.add(TIT2(encoding=Encoding.UTF8, text=["Midnight City"]))
            audio.tags.add(TPE1(encoding=Encoding.UTF8, text=["Synth Band"]))
            audio.tags.add(TALB(encoding=Encoding.UTF8, text=["Neon Album"]))
            audio.tags.add(APIC(encoding=Encoding.UTF8, mime="image/png", type=3, desc="Cover", data=png_bytes))
            audio.tags.add(
                SYLT(
                    encoding=Encoding.UTF8,
                    lang="eng",
                    format=2,
                    type=1,
                    desc="Synced",
                    text=[("First line", 500), ("Second line", 1200)],
                )
            )
            audio.save()

            meta = read_metadata(wav_with_id3)
            self.assertEqual(meta.title, "Midnight City")
            self.assertEqual(meta.artist, "Synth Band")
            self.assertEqual(meta.album, "Neon Album")
            self.assertTrue(meta.has_cover)

            extracted_cover = extract_cover_bytes(wav_with_id3)
            self.assertEqual(extracted_cover, png_bytes)

            lyrics = load_lyrics_for_track(wav_with_id3)
            self.assertTrue(lyrics.is_synced)
            self.assertEqual(lyrics.source, "embedded_sylt")
            self.assertEqual(lyrics.active_index(0.8), 0)
            self.assertEqual(lyrics.active_index(1.5), 1)

    def test_real_libmpv_audio_engine(self) -> None:
        from mile import audio_engine
        from mile.audio_engine import AudioEngine

        if audio_engine._mpv is None:  # noqa: SLF001
            detail = f"libmpv is not available: {audio_engine._MPV_IMPORT_ERROR}"  # noqa: SLF001
            if os.environ.get("MILE_REQUIRE_LIBMPV") == "1":
                self.fail(detail)
            self.skipTest(detail)

        playback_done = threading.Event()
        errors: list[str] = []

        def on_error(message: str) -> None:
            errors.append(message)
            playback_done.set()

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "tone.wav"
            self._make_wav_file(wav_path)

            engine = AudioEngine(
                volume=65,
                muted=False,
                on_track_finished=playback_done.set,
                on_error=on_error,
            )
            try:
                engine.load(wav_path, start_pos=0.0, paused=True)
                snap = engine.get_snapshot()
                self.assertEqual(snap.volume, 65)
                self.assertFalse(snap.muted)
                self.assertEqual(engine.set_volume(40), 40)
                self.assertTrue(engine.toggle_mute())
                engine.play()
                self.assertTrue(playback_done.wait(timeout=10), "WAV playback did not reach EOF")
                self.assertEqual(errors, [])
            finally:
                engine.shutdown()


class TextualAppPilotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        from mile import audio_engine

        if audio_engine._mpv is None:  # noqa: SLF001
            self.skipTest(f"libmpv is not available: {audio_engine._MPV_IMPORT_ERROR}")  # noqa: SLF001

    async def test_headless_app_navigation_and_modals(self) -> None:
        from PIL import Image

        from mile.app import (
            CenteredLyricsView,
            DiscCoverWidget,
            HelpScreen,
            MusicPlayerApp,
            TrackMenuScreen,
            TrackMenuTable,
        )
        from mile.config import PlayerConfig

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            music_dir = root / "Music"
            music_dir.mkdir()
            wav_path = music_dir / "sample.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(22050)
                wf.writeframes(b"\x00\x00" * 22050)

            buf = BytesIO()
            Image.new("RGB", (32, 32), (100, 80, 200)).save(buf, format="PNG")
            (music_dir / "cover.png").write_bytes(buf.getvalue())
            (music_dir / "sample.lrc").write_text(
                "[00:00.10]First center line\n[00:01.00]Second dim line\n",
                encoding="utf-8",
            )

            cfg_file = root / "config.json"
            cache_file = root / "library_cache.json"

            def _load() -> PlayerConfig:
                return PlayerConfig(music_dir=str(music_dir), volume=70)

            def _save(cfg: PlayerConfig) -> None:
                from mile.config import save_config

                save_config(cfg, cfg_file)

            with (
                patch("mile.app.load_config", side_effect=_load),
                patch("mile.app.save_config", side_effect=_save),
                patch("mile.library.DEFAULT_CACHE_FILE", cache_file),
            ):
                pl_file = root / "playlists.json"
                app = MusicPlayerApp(music_dir_override=music_dir, playlists_file_override=pl_file)
                async with app.run_test(size=(120, 36)) as pilot:
                    await pilot.pause(0.4)
                    disc = app.query_one("#disc-cover", DiscCoverWidget)
                    disc_pane = app.query_one("#disc-pane")
                    lyrics_view = app.query_one("#lyrics-view", CenteredLyricsView)
                    self.assertFalse(disc._spinning)
                    self.assertFalse(disc_pane.border_title)

                    # Verify 3-axis rotation stops while paused and advances on all 3 axes when playing
                    start_angles = disc.angles
                    disc.advance_spin()
                    self.assertEqual(disc.angles, start_angles)

                    # Verify centered active lyrics & word-level highlight without box borders
                    lyrics_view.update_position(0.20)
                    self.assertEqual(lyrics_view._active_word_idx, 0)
                    rendered_lyrics = lyrics_view.render().plain
                    self.assertIn("F I R S T   C E N T E R   L I N E", rendered_lyrics)
                    self.assertIn("Second dim line", rendered_lyrics)
                    self.assertNotIn("+----", rendered_lyrics)

                    lyrics_view.update_position(0.70)
                    self.assertGreaterEqual(lyrics_view._active_word_idx or 0, 1)

                    seek = app.query_one("#seek-bar")
                    badges = app.query_one("#status-badges")
                    footer = app.query_one("#main-footer")
                    compact_footer = app.query_one("#compact-footer")
                    await pilot.resize_terminal(48, 18)
                    self.assertTrue(app.screen.has_class("compact-player"))
                    self.assertLessEqual(disc_pane.region.bottom, lyrics_view.region.y)
                    self.assertGreater(lyrics_view.region.height, disc_pane.region.height)
                    self.assertEqual(seek.region.width, badges.region.width)
                    self.assertLess(seek.region.y, badges.region.y)
                    self.assertTrue(compact_footer.display)
                    self.assertFalse(footer.display)
                    await pilot.resize_terminal(120, 36)
                    self.assertFalse(app.screen.has_class("compact-player"))
                    self.assertLessEqual(disc_pane.region.right, lyrics_view.region.x)
                    self.assertEqual(seek.region.y, badges.region.y)
                    self.assertTrue(footer.display)
                    self.assertFalse(compact_footer.display)

                    await pilot.press("s")
                    self.assertTrue(app.config.shuffle)

                    await pilot.press("r")
                    self.assertEqual(app.config.repeat_mode.value, "all")

                    await pilot.press("minus")
                    self.assertEqual(app.config.volume, 65)

                    await pilot.press("m")
                    self.assertTrue(app.config.muted)

                    # Add current track to active playlist via hotkey a
                    await pilot.press("a")
                    self.assertEqual(len(app.playlists.get_tracks()), 1)

                    # Open track selection drawer top-left (Tab)
                    await pilot.press("tab")
                    await pilot.pause(0.1)
                    self.assertIsInstance(app.screen, TrackMenuScreen)
                    menu_table = app.screen.query_one("#menu-table", TrackMenuTable)
                    self.assertEqual(menu_table.row_count, 1)

                    # Cycle to Playlists tab (Tab), create playlist, then switch to Online tab (Tab)
                    await pilot.press("tab")
                    await pilot.pause(0.1)
                    self.assertEqual(app._browse_mode, "playlist")
                    self.assertEqual(menu_table.row_count, 1)

                    # Create a new playlist inside menu (n -> type name -> Enter)
                    await pilot.press("n")
                    await pilot.pause(0.05)
                    for ch in "rockmix":
                        await pilot.press(ch)
                    await pilot.press("enter")
                    await pilot.pause(0.1)
                    self.assertEqual(app.playlists.active_playlist, "rockmix")
                    self.assertIn("rockmix", app.playlists.names())

                    await pilot.press("tab")
                    await pilot.pause(0.1)
                    self.assertEqual(app._browse_mode, "online")

                    await pilot.press("escape")
                    await pilot.pause(0.1)
                    self.assertNotIsInstance(app.screen, TrackMenuScreen)

                    # Verify 3-axis disc rotation starts and pauses with Play/Pause
                    await pilot.press("space")
                    await pilot.pause(0.15)
                    self.assertTrue(disc._spinning)
                    angles_before = disc.angles
                    disc.advance_spin()
                    angles_after = disc.angles
                    for before, after in zip(angles_before, angles_after):
                        self.assertNotAlmostEqual(before, after)

                    await pilot.press("space")
                    await pilot.pause(0.15)
                    self.assertFalse(disc._spinning)

                    # Open online search via o, type 'queen' without triggering quit hotkey q
                    await pilot.press("o")
                    await pilot.pause(0.1)
                    self.assertIsInstance(app.screen, TrackMenuScreen)
                    await pilot.press("q", "u", "e", "e", "n")
                    await pilot.pause(0.05)
                    self.assertTrue(app.is_running)
                    self.assertEqual(app._online_query, "queen")
                    await pilot.press("escape")
                    await pilot.pause(0.1)

                    await pilot.press("?")
                    await pilot.pause(0.1)
                    self.assertIsInstance(app.screen, HelpScreen)
                    await pilot.press("escape")
                    await pilot.pause(0.1)
                    self.assertNotIsInstance(app.screen, HelpScreen)

                    await pilot.press("c")
                    self.assertEqual(app.config.cover_backend.value, "auto")

                    await pilot.press("q")
                    await pilot.pause(0.1)
                self.assertTrue(cfg_file.exists())
                self.assertTrue(pl_file.exists())

    async def test_online_queue_preserved_on_tab_browse_and_auto_skips_bad_track(self) -> None:
        from mile.app import MusicPlayerApp, TrackMenuScreen
        from mile.config import PlayerConfig, RepeatMode, save_config
        from mile.lyrics import LyricsData
        from mile.metadata import TrackMetadata
        from mile.online import OnlineSearchError, OnlineStreamInfo

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            music_dir = root / "Music"
            music_dir.mkdir()
            wav_a = root / "a.wav"
            wav_c = root / "c.wav"
            IntegrationTests._make_wav_file(IntegrationTests(), wav_a, duration_sec=10.0)
            IntegrationTests._make_wav_file(IntegrationTests(), wav_c, duration_sec=10.0)

            t0 = TrackMetadata(
                path="https://music.youtube.com/watch?v=good0",
                title="Henny+",
                artist="9mice",
                album="Online",
                duration=10.0,
                bitrate=128,
                sample_rate=22050,
                bits_per_sample=0,
                codec="AAC",
                track_number=0,
                year="",
                has_cover=False,
                mtime_ns=0,
                size=0,
                is_stream=True,
            )
            t1_bad = TrackMetadata(
                path="https://soundcloud.com/artist/drm-locked",
                title="Broken Track",
                artist="Other",
                album="Online",
                duration=10.0,
                bitrate=128,
                sample_rate=44100,
                bits_per_sample=0,
                codec="STREAM",
                track_number=0,
                year="",
                has_cover=False,
                mtime_ns=0,
                size=0,
                is_stream=True,
            )
            t2 = TrackMetadata(
                path="https://music.youtube.com/watch?v=good2",
                title="Smokey Eyes",
                artist="kai angel",
                album="Online",
                duration=10.0,
                bitrate=128,
                sample_rate=22050,
                bits_per_sample=0,
                codec="AAC",
                track_number=0,
                year="",
                has_cover=False,
                mtime_ns=0,
                size=0,
                is_stream=True,
            )
            other_search = [
                TrackMetadata(
                    path="https://music.youtube.com/watch?v=other9",
                    title="Other Song",
                    artist="Other Artist",
                    album="Online",
                    duration=10.0,
                    bitrate=128,
                    sample_rate=22050,
                    bits_per_sample=0,
                    codec="AAC",
                    track_number=0,
                    year="",
                    has_cover=False,
                    mtime_ns=0,
                    size=0,
                    is_stream=True,
                )
            ]

            def _fake_search(query: str, source: str = "auto", limit: int = 20) -> list[TrackMetadata]:
                if "other" in query.lower():
                    return other_search[:limit]
                return [t0, t1_bad, t2][:limit]

            alt_calls: list[str] = []

            def _fake_resolve(url: str, *, prefer_alt_client: bool = False) -> OnlineStreamInfo:
                if prefer_alt_client:
                    alt_calls.append(url)
                if "good0" in url:
                    return OnlineStreamInfo(
                        stream_url=str(wav_a),
                        codec="WAV",
                        bitrate=352,
                        sample_rate=22050,
                        duration=10.0,
                        thumbnail_url="",
                        http_headers={},
                    )
                if "good2" in url:
                    return OnlineStreamInfo(
                        stream_url=str(wav_c),
                        codec="WAV",
                        bitrate=352,
                        sample_rate=22050,
                        duration=10.0,
                        thumbnail_url="",
                        http_headers={},
                    )
                raise OnlineSearchError("Audio unavailable: DRM-protected")

            cfg_file = root / "config.json"
            cache_file = root / "library_cache.json"
            pl_file = root / "playlists.json"

            def _load() -> PlayerConfig:
                return PlayerConfig(
                    music_dir=str(music_dir),
                    volume=50,
                    repeat_mode=RepeatMode.ALL,
                )

            def _save(cfg: PlayerConfig) -> None:
                save_config(cfg, cfg_file)

            with (
                patch("mile.app.load_config", side_effect=_load),
                patch("mile.app.save_config", side_effect=_save),
                patch("mile.library.DEFAULT_CACHE_FILE", cache_file),
                patch("mile.app.search_online_tracks", side_effect=_fake_search),
                patch("mile.app.resolve_online_stream", side_effect=_fake_resolve),
                patch("mile.app.fetch_url_bytes", return_value=None),
                patch("mile.app.fetch_online_lyrics", return_value=LyricsData(lines=[], is_synced=False, source="none")),
            ):
                app = MusicPlayerApp(music_dir_override=music_dir, playlists_file_override=pl_file)
                async with app.run_test(size=(120, 36)) as pilot:
                    await pilot.pause(0.25)
                    # Open menu, search "hen", select row 0 (t0)
                    await pilot.press("o")
                    await pilot.pause(0.1)
                    self.assertIsInstance(app.screen, TrackMenuScreen)
                    for ch in "hen":
                        await pilot.press(ch)
                    await pilot.press("enter")
                    await pilot.pause(0.25)
                    await pilot.press("enter")
                    await pilot.pause(0.35)

                    self.assertIsNotNone(app._playing_track)
                    self.assertEqual(app._playing_track.path, t0.path)  # type: ignore[union-attr]
                    self.assertEqual(len(app.queue.tracks), 3)

                    # Browsing LOCAL (empty!) and PLAYLISTS without selecting must NOT wipe active queue
                    await pilot.press("tab")
                    await pilot.pause(0.08)
                    await pilot.press("tab")
                    await pilot.pause(0.08)
                    self.assertEqual(app._browse_mode, "local")
                    await pilot.press("tab")
                    await pilot.pause(0.08)
                    self.assertEqual(app._browse_mode, "playlist")
                    await pilot.press("escape")
                    await pilot.pause(0.1)
                    self.assertEqual([t.path for t in app.queue.tracks], [t0.path, t1_bad.path, t2.path])

                    # Searching another query without selecting a row must NOT hijack active queue
                    await pilot.press("o")
                    await pilot.pause(0.1)
                    for ch in "other":
                        await pilot.press(ch)
                    await pilot.press("enter")
                    await pilot.pause(0.25)
                    await pilot.press("escape")
                    await pilot.pause(0.1)
                    self.assertEqual([t.path for t in app.queue.tracks], [t0.path, t1_bad.path, t2.path])

                    # Next hotkey (n) over unplayable t1_bad auto-skips to t2 without erroring out
                    await pilot.press("n")
                    await pilot.pause(0.45)
                    self.assertEqual(app._playing_track.path, t2.path)  # type: ignore[union-attr]
                    assert app.audio is not None
                    self.assertFalse(app.audio.get_snapshot().idle)

                    # Natural EOF wraps cleanly to t0 (RepeatMode.ALL)
                    app._handle_track_finished()
                    await pilot.pause(0.45)
                    self.assertEqual(app._playing_track.path, t0.path)  # type: ignore[union-attr]
                    self.assertFalse(app.audio.get_snapshot().idle)

                    # Previous hotkey (b) wraps backwards skipping t1_bad to land cleanly on t2
                    await pilot.press("b")
                    await pilot.pause(0.45)
                    self.assertEqual(app._playing_track.path, t2.path)  # type: ignore[union-attr]
                    self.assertFalse(app.audio.get_snapshot().idle)

                    # Transient mpv stream error retries THAT SAME track with alternate client first
                    app._attempting_auto_nav = False
                    app._retried_current_stream = False
                    app._handle_audio_error_ui("mpv playback error: HTTP 403")
                    await pilot.pause(0.45)
                    self.assertIn(t2.path, alt_calls)
                    self.assertEqual(app._playing_track.path, t2.path)  # type: ignore[union-attr]
                    self.assertFalse(app.audio.get_snapshot().idle)

                    # Second failure on manual playback stays stopped cleanly (never loops endlessly)
                    app._handle_audio_error_ui("mpv playback error: HTTP 403")
                    await pilot.pause(0.2)
                    self.assertEqual(app._playing_track.path, t2.path)  # type: ignore[union-attr]

                    await pilot.press("q")
                    await pilot.pause(0.1)


if __name__ == "__main__":
    unittest.main()
