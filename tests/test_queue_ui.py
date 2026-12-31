import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qlyrics import QLyricsWindow  # noqa: E402


class _DummyButton:
    def __init__(self):
        self.label = ""

    def set_label(self, label):
        self.label = label


class _DummyRevealer:
    def __init__(self):
        self.revealed = False

    def set_reveal_child(self, val):
        self.revealed = bool(val)


class TestQueueUI(unittest.TestCase):
    def _make_window(self):
        win = QLyricsWindow.__new__(QLyricsWindow)
        win._active_source = "mpris"
        win._active_player = "spotify"
        win._queue_open = False
        win._queue_items = []
        win._queue_loaded = False
        win._queue_gen = 0
        win._queue_poll_inflight = False
        win._queue_poll_counter = 0
        win._queue_error = ""
        win._queue_bar = _DummyButton()
        win._queue_revealer = _DummyRevealer()
        win._render_calls = 0
        win._render_queue = lambda: setattr(win, "_render_calls", win._render_calls + 1)
        return win

    def test_queue_reset_bumps_gen_and_clears_state(self):
        win = self._make_window()
        win._queue_items = [{"title": "Song"}]
        win._queue_loaded = True
        win._queue_gen = 2
        win._queue_poll_counter = 7
        win._queue_error = "old error"

        win._reset_queue_state()
        self.assertEqual(win._queue_gen, 3)
        self.assertEqual(win._queue_items, [])
        self.assertFalse(win._queue_loaded)
        self.assertEqual(win._queue_poll_counter, 0)
        self.assertEqual(win._queue_error, "")
        self.assertEqual(win._queue_bar.label, "▸ Up Next")

        win._queue_open = True
        win._update_queue_bar_label()
        self.assertEqual(win._queue_bar.label, "▾ Up Next")

    def test_stale_queue_reply_dropped_on_gen_or_player_mismatch(self):
        win = self._make_window()
        win._queue_gen = 5
        sample = [{"title": "Track A"}, {"title": "Track B"}]

        # Stale generation
        win._on_queue_loaded(4, "mpris", "spotify", sample)
        self.assertEqual(win._queue_items, [])
        self.assertFalse(win._queue_loaded)

        # Mismatched player identity
        win._on_queue_loaded(5, "mpd", "", sample)
        self.assertEqual(win._queue_items, [])
        self.assertFalse(win._queue_loaded)

        # Matching gen + identity updates state and bar label count
        win._on_queue_loaded(5, "mpris", "spotify", sample)
        self.assertEqual(win._queue_items, sample)
        self.assertTrue(win._queue_loaded)
        self.assertEqual(win._queue_bar.label, "▸ Up Next (2)")
        self.assertEqual(win._render_calls, 1)

        # Identical reply does not rebuild rows redundantly
        win._on_queue_loaded(5, "mpris", "spotify", list(sample))
        self.assertEqual(win._render_calls, 1)

    def test_tick_updates_track_when_queue_closed_and_does_not_refetch_when_open(self):
        class _DummyLabel:
            def __init__(self):
                self.text = ""

            def set_text(self, text):
                self.text = text

            def set_label(self, text):
                self.text = text

        class _DummyStack:
            def set_visible_child_name(self, _name):
                pass

        class _DummyProgress:
            def set_range(self, _lo, _hi):
                pass

            def set_value(self, _v):
                pass

        win = self._make_window()
        win._sync_volume_ui = lambda: None
        win._track_key = None
        win._generation = 0
        win._seeking = False
        win._title_lbl = _DummyLabel()
        win._subtitle_lbl = _DummyLabel()
        win._art_stack = _DummyStack()
        win._elapsed_lbl = _DummyLabel()
        win._total_lbl = _DummyLabel()
        win._play_btn = _DummyLabel()
        win._progress = _DummyProgress()
        win._show_status = lambda _msg: None
        win._update_active_line = lambda _pos: None
        win._reset_shuffle_state = lambda: None
        win._poll_spotify_shuffle_async = lambda: None
        win._refresh_queue_async = lambda: None
        win._shuffle_mode = "off"
        win._can_smart_shuffle = False
        win._shuffle_poll_counter = 0
        fetches = []
        win._start_track_fetch = lambda st, gen: fetches.append((st["title"], gen))
        sample_state = {
            "source": "mpris",
            "player": "spotify",
            "status": "Playing",
            "artist": "Art",
            "title": "Song 1",
            "album": "Alb",
            "duration": 180.0,
            "position": 10.0,
            "file": "",
            "spotify_uri": "spotify:track:1",
        }
        win._current_state = lambda: sample_state

        # Drawer closed: track info MUST still update
        win._queue_open = False
        win._tick()
        self.assertEqual(win._title_lbl.text, "Song 1")
        self.assertEqual(len(fetches), 1)

        # Drawer open on same track: MUST NOT refetch every tick
        win._queue_open = True
        win._tick()
        win._tick()
        self.assertEqual(len(fetches), 1)

        # Stopping while drawer is open must show "Nothing playing", not "Loading queue…"
        win._current_state = lambda: None
        win._tick()
        self.assertEqual(win._queue_error, "Nothing playing")

    def test_tick_once_returns_false(self):
        win = self._make_window()
        calls = []
        win._tick = lambda: (calls.append(1), True)[1]
        self.assertFalse(win._tick_once())
        self.assertEqual(calls, [1])

    def test_play_queue_entry_schedules_tick_once_not_tick(self):
        import qlyrics

        win = self._make_window()
        win._active_source = "mpd"
        win._mpd = type("M", (), {"play_queue_pos": lambda _self, _pos: True})()
        scheduled = []
        orig_idle_add = qlyrics.GLib.idle_add
        qlyrics.GLib.idle_add = lambda fn, *args: scheduled.append(fn)
        try:
            win._play_queue_entry({"pos": 1})
            import time
            for _ in range(20):
                if len(scheduled) >= 2:
                    break
                time.sleep(0.01)
        finally:
            qlyrics.GLib.idle_add = orig_idle_add
        self.assertIn(win._tick_once, scheduled)
        self.assertNotIn(win._tick, scheduled)


if __name__ == "__main__":
    unittest.main()
