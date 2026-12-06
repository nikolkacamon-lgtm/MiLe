"""Regression tests for failures when exporting an online track."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mile.online import OnlineSearchError, download_online_track


class DownloadOnlineTrackTests(unittest.TestCase):
    @patch("mile.online.find_yt_dlp_binary", return_value="yt-dlp")
    @patch(
        "mile.online.subprocess.run",
        side_effect=subprocess.TimeoutExpired("yt-dlp", 180),
    )
    def test_timeout_becomes_online_search_error(self, _run, _find_binary):
        with tempfile.TemporaryDirectory() as target_dir:
            with self.assertRaisesRegex(OnlineSearchError, "Timed out saving MP3"):
                download_online_track("https://example.com/track", Path(target_dir))

    @patch("mile.online.find_yt_dlp_binary", return_value="yt-dlp")
    @patch("mile.online.subprocess.run", side_effect=OSError("Permission denied"))
    def test_launch_failure_becomes_online_search_error(self, _run, _find_binary):
        with tempfile.TemporaryDirectory() as target_dir:
            with self.assertRaisesRegex(OnlineSearchError, "Failed to launch yt-dlp"):
                download_online_track("https://example.com/track", Path(target_dir))
