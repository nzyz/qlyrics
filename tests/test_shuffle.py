import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qlyrics import next_shuffle_mode  # noqa: E402


class TestShuffleLogic(unittest.TestCase):
    def test_spotify_cycles_off_shuffle_smart_off_when_eligible(self):
        self.assertEqual(next_shuffle_mode("off", "mpris", "spotify", True), "shuffle")
        self.assertEqual(next_shuffle_mode("shuffle", "mpris", "spotify", True), "smart")
        self.assertEqual(next_shuffle_mode("smart", "mpris", "spotify", True), "off")

    def test_spotify_skips_smart_when_ineligible(self):
        self.assertEqual(next_shuffle_mode("off", "mpris", "spotify", False), "shuffle")
        self.assertEqual(next_shuffle_mode("shuffle", "mpris", "spotify", False), "off")
        self.assertEqual(next_shuffle_mode("smart", "mpris", "spotify", False), "off")

    def test_mpd_and_other_mpris_cycle_off_shuffle_only(self):
        self.assertEqual(next_shuffle_mode("off", "mpd", "", False), "shuffle")
        self.assertEqual(next_shuffle_mode("shuffle", "mpd", "", True), "off")
        self.assertEqual(next_shuffle_mode("off", "mpris", "jellyfin", True), "shuffle")
        self.assertEqual(next_shuffle_mode("shuffle", "mpris", "jellyfin", True), "off")

    def test_unknown_current_state_resets_cleanly(self):
        self.assertEqual(next_shuffle_mode("weird", "mpris", "spotify", True), "shuffle")
        self.assertEqual(next_shuffle_mode("weird", "mpd", "", False), "shuffle")


if __name__ == "__main__":
    unittest.main()
