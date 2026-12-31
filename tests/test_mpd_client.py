import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mpd_client  # noqa: E402


class TestMPDClient(unittest.TestCase):
    def test_escape_arg(self):
        self.assertEqual(mpd_client.escape_arg('simple.mp3'), 'simple.mp3')
        self.assertEqual(mpd_client.escape_arg('a"b\\c'), 'a\\"b\\\\c')
        self.assertEqual(mpd_client.escape_arg('bad\r\nrm "x"\x00'), 'badrm \\"x\\"')

    def test_parse_tracks_with_tags_and_fallback_filename(self):
        raw = "\n".join([
            "directory: Tool",
            "file: mgk-summer_sonic_(2026).mp3",
            "Time: 3487",
            "duration: 3487.424",
            "file: Tool/10,000 Days (2006)/01 - Vicarious.flac",
            "Artist: Tool",
            "Album: 10,000 Days",
            "Title: Vicarious",
            "duration: 426.5",
            "OK",
        ])
        tracks = mpd_client.parse_tracks(raw)
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["title"], "mgk-summer_sonic_(2026)")
        self.assertEqual(tracks[0]["artist"], "")
        self.assertAlmostEqual(tracks[0]["duration"], 3487.424)
        self.assertEqual(tracks[1]["title"], "Vicarious")
        self.assertEqual(tracks[1]["artist"], "Tool")
        self.assertEqual(tracks[1]["album"], "10,000 Days")
        self.assertAlmostEqual(tracks[1]["duration"], 426.5)

    def test_filter_tracks_multi_term_case_insensitive(self):
        tracks = [
            {"file": "Tool/10,000 Days/05 - The Pot.flac", "title": "The Pot", "artist": "Tool", "album": "10,000 Days", "duration": 381.0},
            {"file": "Tech N9ne/Vintage Tech/06 - Be Jealous.flac", "title": "Be Jealous", "artist": "Tech N9ne", "album": "Vintage Tech", "duration": 250.9},
            {"file": "Eminem/TES/01 - White America.flac", "title": "White America", "artist": "Eminem", "album": "The Eminem Show", "duration": 324.0},
        ]
        self.assertEqual(len(mpd_client.filter_tracks(tracks, "")), 3)
        res = mpd_client.filter_tracks(tracks, "tool pot")
        self.assertEqual([t["title"] for t in res], ["The Pot"])
        res2 = mpd_client.filter_tracks(tracks, "vintage")
        self.assertEqual([t["title"] for t in res2], ["Be Jealous"])
        self.assertEqual(mpd_client.filter_tracks(tracks, "nonexistent"), [])

    def test_parse_state(self):
        status_raw = "state: play\nelapsed: 42.345\nduration: 250.9\nOK\n"
        song_raw = "file: Tech N9ne/Be Jealous.flac\nArtist: Tech N9ne\nTitle: Be Jealous\nAlbum: Vintage Tech\nduration: 250.9\nOK\n"
        state = mpd_client.parse_state(status_raw, song_raw)
        self.assertEqual(state["status"], "Playing")
        self.assertEqual(state["artist"], "Tech N9ne")
        self.assertEqual(state["title"], "Be Jealous")
        self.assertEqual(state["album"], "Vintage Tech")
        self.assertAlmostEqual(state["position"], 42.345)
        self.assertAlmostEqual(state["duration"], 250.9)
        self.assertEqual(state["source"], "mpd")

        stopped = mpd_client.parse_state("state: stop\nOK\n", "OK\n")
        self.assertIsNone(stopped)

        paused = mpd_client.parse_state("state: pause\nelapsed: 10.0\nOK\n", "file: x/y.mp3\nOK\n")
        self.assertEqual(paused["status"], "Paused")
        self.assertEqual(paused["title"], "y")

    def test_album_queue_order(self):
        tracks = [
            {"file": "Artist/AlbumA/01.flac"},
            {"file": "Artist/AlbumA/02.flac"},
            {"file": "Artist/AlbumB/01.flac"},
        ]
        files, idx = mpd_client.album_queue_for(tracks, "Artist/AlbumA/02.flac")
        self.assertEqual(files, ["Artist/AlbumA/01.flac", "Artist/AlbumA/02.flac"])
        self.assertEqual(idx, 1)

    def test_parse_playlists(self):
        raw = "\n".join([
            "playlist: Gym",
            "Last-Modified: 2026-12-28T10:00:00Z",
            "playlist: Chill Vibes",
            "Last-Modified: 2026-12-27T10:00:00Z",
            "OK",
        ])
        self.assertEqual(mpd_client.parse_playlists(raw), ["Chill Vibes", "Gym"])
        self.assertEqual(mpd_client.parse_playlists("OK\n"), [])

    def test_sanitize_playlist_name(self):
        self.assertEqual(mpd_client.sanitize_playlist_name("  Late Night  "), "Late Night")
        self.assertEqual(mpd_client.sanitize_playlist_name("a/b\\c"), "abc")
        self.assertEqual(mpd_client.sanitize_playlist_name("   "), "")
        self.assertEqual(mpd_client.sanitize_playlist_name(".."), "")
        self.assertEqual(mpd_client.sanitize_playlist_name(".\n"), "")
        self.assertEqual(mpd_client.sanitize_playlist_name("Mix\r\nrm all"), "Mixrm all")

    def test_parse_state_includes_random(self):
        song_raw = "file: a/b.flac\nTitle: Song\nOK\n"
        on = mpd_client.parse_state("state: play\nrandom: 1\nOK\n", song_raw)
        self.assertTrue(on["random"])
        off = mpd_client.parse_state("state: play\nrandom: 0\nOK\n", song_raw)
        self.assertFalse(off["random"])
        missing = mpd_client.parse_state("state: play\nOK\n", song_raw)
        self.assertFalse(missing["random"])

    def test_set_random_sends_command(self):
        client = mpd_client.MPDClient()
        sent = []
        client.command = lambda *args: (sent.append(args), "OK\n")[1]
        self.assertTrue(client.set_random(True))
        self.assertTrue(client.set_random(False))
        self.assertEqual(sent, [("random 1",), ("random 0",)])
        client.command = lambda *args: "ACK [50@0] {} fail\n"
        self.assertFalse(client.set_random(True))
        client.command = lambda *args: None
        self.assertFalse(client.set_random(False))

    def test_parse_queue_filters_upcoming_and_preserves_pos(self):
        raw = "\n".join([
            "file: a/01.flac", "Title: One", "Artist: A", "Pos: 0",
            "file: a/02.flac", "Title: Two", "Artist: A", "Pos: 1",
            "file: a/03.flac", "Title: Three", "Artist: A", "Pos: 2",
            "OK",
        ])
        upcoming = mpd_client.parse_queue(raw, 0)
        self.assertEqual([t["title"] for t in upcoming], ["Two", "Three"])
        self.assertEqual([t["pos"] for t in upcoming], [1, 2])
        self.assertFalse(upcoming[0]["is_recommendation"])
        self.assertFalse(upcoming[0]["is_queued"])
        self.assertEqual(mpd_client.parse_queue(raw, 2), [])
        all_items = mpd_client.parse_queue(raw, None)
        self.assertEqual([t["pos"] for t in all_items], [0, 1, 2])

    def test_parse_queue_falls_back_to_index_without_pos(self):
        raw = "file: x/01.mp3\nTitle: Alpha\nfile: x/02.mp3\nTitle: Beta\nOK\n"
        items = mpd_client.parse_queue(raw, 0)
        self.assertEqual([(t["title"], t["pos"]) for t in items], [("Beta", 1)])

    def test_parse_queue_caps_at_50_items(self):
        lines = []
        for i in range(70):
            lines.extend([f"file: a/{i:02d}.flac", f"Title: T{i}", f"Pos: {i}"])
        lines.append("OK")
        items = mpd_client.parse_queue("\n".join(lines), 0)
        self.assertEqual(len(items), 50)
        self.assertEqual(items[0]["pos"], 1)
        self.assertEqual(items[-1]["pos"], 50)

    def test_play_and_remove_queue_pos(self):
        client = mpd_client.MPDClient()
        sent = []
        client.command = lambda *args: (sent.append(args), "OK\n")[1]
        self.assertTrue(client.play_queue_pos(3))
        self.assertTrue(client.remove_queue_pos(2))
        self.assertFalse(client.play_queue_pos(-1))
        self.assertFalse(client.remove_queue_pos(-1))
        self.assertEqual(sent, [("play 3",), ("delete 2",)])


if __name__ == "__main__":
    unittest.main()
