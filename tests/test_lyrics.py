import base64
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lyrics  # noqa: E402


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, status: int = 200):
        super().__init__(payload)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class TestLyricsCore(unittest.TestCase):
    def test_parse_lrc_basic_and_milliseconds(self):
        text = "\n".join([
            "[ar:Tech N9ne]",
            "[ti:Be Jealous]",
            "[00:05.50] First line",
            "[00:12.125] Second line",
            "[01:02.00] Third line",
            "",
        ])
        self.assertEqual(
            lyrics.parse_lrc(text),
            [
                (5.5, "First line"),
                (12.125, "Second line"),
                (62.0, "Third line"),
            ],
        )

    def test_parse_lrc_multi_timestamp_and_sorting(self):
        text = "\n".join([
            "[00:30.00][00:10.00] Chorus",
            "[00:20.00] Verse",
            "[00:xx.00] Malformed",
            "[00:05.00]   ",
        ])
        self.assertEqual(
            lyrics.parse_lrc(text),
            [
                (10.0, "Chorus"),
                (20.0, "Verse"),
                (30.0, "Chorus"),
            ],
        )

    def test_find_active_line(self):
        lines = [(5.0, "a"), (10.0, "b"), (20.0, "c")]
        self.assertEqual(lyrics.find_active_line([], 10.0), -1)
        self.assertEqual(lyrics.find_active_line(lines, 0.0), -1)
        self.assertEqual(lyrics.find_active_line(lines, 4.99), -1)
        self.assertEqual(lyrics.find_active_line(lines, 5.0), 0)
        self.assertEqual(lyrics.find_active_line(lines, 15.0), 1)
        self.assertEqual(lyrics.find_active_line(lines, 99.0), 2)

    def test_format_time(self):
        self.assertEqual(lyrics.format_time(-5), "0:00")
        self.assertEqual(lyrics.format_time(0), "0:00")
        self.assertEqual(lyrics.format_time(72.9), "1:12")
        self.assertEqual(lyrics.format_time(250.9), "4:10")
        self.assertEqual(lyrics.format_time(3605), "60:05")

    def test_fetch_lyrics_exact_hit_and_cache(self):
        calls = []

        def fake_opener(req, timeout=6):
            calls.append(req.full_url)
            body = {
                "syncedLyrics": "[00:01.00] Hello\n[00:05.00] World",
                "plainLyrics": "Hello\nWorld",
            }
            return FakeResponse(json.dumps(body).encode())

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            first = lyrics.fetch_lyrics(
                "Artist", "Title", "Album", duration=120.4, cache_dir=cache_dir, opener=fake_opener
            )
            second = lyrics.fetch_lyrics(
                "Artist", "Title", "Album", duration=120.4, cache_dir=cache_dir, opener=fake_opener
            )

        self.assertEqual(len(calls), 1)
        self.assertIn("https://lrclib.net/api/get?", calls[0])
        self.assertEqual(first["source"], "lrclib")
        self.assertEqual(first["synced"], [(1.0, "Hello"), (5.0, "World")])
        self.assertEqual(first, second)

    def test_fetch_lyrics_search_fallback_when_get_404(self):
        calls = []

        def fake_opener(req, timeout=6):
            calls.append(req.full_url)
            if "/api/get?" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
            results = [
                {"syncedLyrics": None, "plainLyrics": "Plain only"},
                {"syncedLyrics": "[00:02.00] Synced hit", "plainLyrics": "Synced hit"},
            ]
            return FakeResponse(json.dumps(results).encode())

        with tempfile.TemporaryDirectory() as tmp:
            res = lyrics.fetch_lyrics("Artist", "Title", cache_dir=Path(tmp), opener=fake_opener)

        self.assertEqual(len(calls), 2)
        self.assertIn("/api/search?", calls[1])
        self.assertEqual(res["source"], "lrclib")
        self.assertEqual(res["synced"], [(2.0, "Synced hit")])

    def test_fetch_lyrics_plain_only(self):
        def fake_opener(req, timeout=6):
            return FakeResponse(json.dumps({"syncedLyrics": "", "plainLyrics": "Line one\nLine two"}).encode())

        with tempfile.TemporaryDirectory() as tmp:
            res = lyrics.fetch_lyrics("Artist", "PlainSong", cache_dir=Path(tmp), opener=fake_opener)

        self.assertEqual(res["synced"], [])
        self.assertEqual(res["plain"], "Line one\nLine two")
        self.assertEqual(res["source"], "lrclib")

    def test_fetch_lyrics_caches_miss_and_handles_network_error(self):
        calls = []

        def fail_opener(req, timeout=6):
            calls.append(req.full_url)
            raise urllib.error.URLError("offline")

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            first = lyrics.fetch_lyrics("Artist", "Missing", cache_dir=cache_dir, opener=fail_opener)
            second = lyrics.fetch_lyrics("Artist", "Missing", cache_dir=cache_dir, opener=fail_opener)

        self.assertEqual(first, {"synced": [], "plain": "", "source": "none"})
        self.assertEqual(second, first)
        # First call fails /api/get; offline URLError should not crash
        # Cache should prevent hammering on repeat fetch
        self.assertEqual(len(calls), 1)

    def test_load_artwork_bytes(self):
        raw = b"\xff\xd8\xff\xe0fakejpeg"
        b64 = base64.b64encode(raw).decode()
        self.assertEqual(lyrics.load_artwork_bytes(f"data:image/jpeg;base64,{b64}"), raw)
        self.assertIsNone(lyrics.load_artwork_bytes("data:image/jpeg;base64,!!!notbase64!!!"))
        self.assertIsNone(lyrics.load_artwork_bytes(""))

        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(raw)
            path = Path(tf.name)
        try:
            self.assertEqual(lyrics.load_artwork_bytes(path.as_uri()), raw)
        finally:
            path.unlink(missing_ok=True)

        def fail_opener(req, timeout=6):
            raise urllib.error.URLError("nope")

        self.assertIsNone(lyrics.load_artwork_bytes("https://example.com/art.jpg", opener=fail_opener))


if __name__ == "__main__":
    unittest.main()
