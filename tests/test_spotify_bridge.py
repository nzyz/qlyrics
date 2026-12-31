import json
import sys
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spotify_bridge import SpotifyBridge  # noqa: E402


class TestSpotifyBridge(unittest.TestCase):
    def test_poll_and_reply_roundtrip(self):
        bridge = SpotifyBridge(port=0)
        self.assertTrue(bridge.start())
        try:
            base = f"http://127.0.0.1:{bridge.port}"
            received = {}

            def fake_spicetify():
                with urllib.request.urlopen(f"{base}/poll", timeout=5) as resp:
                    cmd = json.loads(resp.read().decode())
                received["cmd"] = cmd
                reply = json.dumps({
                    "id": cmd["id"],
                    "result": {"ok": True, "tracks": [{"uri": "spotify:track:abc", "title": "Song"}]},
                }).encode()
                req = urllib.request.Request(
                    f"{base}/reply", data=reply, headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

            t = threading.Thread(target=fake_spicetify, daemon=True)
            t.start()
            # Wait briefly so fake client marks bridge connected via /poll
            import time
            for _ in range(20):
                if bridge.is_connected():
                    break
                time.sleep(0.05)

            res = bridge.search("test song")
            t.join(timeout=3)
            self.assertEqual(received["cmd"]["action"], "search")
            self.assertEqual(received["cmd"]["payload"], {"q": "test song"})
            self.assertTrue(res["ok"])
            self.assertEqual(res["tracks"][0]["title"], "Song")
        finally:
            bridge.stop()

    def test_disconnected_returns_error(self):
        bridge = SpotifyBridge(port=0)
        self.assertFalse(bridge.is_connected())
        res = bridge.search("anything")
        self.assertFalse(res["ok"])

    def test_rejects_disallowed_origin_and_oversized_reply(self):
        import urllib.error

        bridge = SpotifyBridge(port=0)
        self.assertTrue(bridge.start())
        try:
            base = f"http://127.0.0.1:{bridge.port}"
            bad_req = urllib.request.Request(
                f"{base}/health", headers={"Origin": "https://evil.example"}
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            ok_req = urllib.request.Request(
                f"{base}/health", headers={"Origin": "https://xpui.app.spotify.com"}
            )
            with urllib.request.urlopen(ok_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(
                    resp.headers.get("Access-Control-Allow-Origin"),
                    "https://xpui.app.spotify.com",
                )

            big_req = urllib.request.Request(
                f"{base}/reply",
                data=b"{}",
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(3 * 1024 * 1024),
                },
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(big_req, timeout=5)
            self.assertEqual(ctx.exception.code, 413)
        finally:
            bridge.stop()

    def test_shuffle_state_and_mode_roundtrip(self):
        import time

        bridge = SpotifyBridge(port=0)
        self.assertTrue(bridge.start())
        try:
            base = f"http://127.0.0.1:{bridge.port}"
            received = []
            replies = [
                {"ok": True, "mode": "smart", "can_smart": True, "context_uri": "spotify:playlist:1"},
                {"ok": True, "mode": "shuffle", "can_smart": False, "fallback": True},
            ]

            def fake_spicetify():
                for reply_body in replies:
                    with urllib.request.urlopen(f"{base}/poll", timeout=5) as resp:
                        cmd = json.loads(resp.read().decode())
                    received.append(cmd)
                    reply = json.dumps({"id": cmd["id"], "result": reply_body}).encode()
                    req = urllib.request.Request(
                        f"{base}/reply", data=reply, headers={"Content-Type": "application/json"}
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        self.assertEqual(resp.status, 200)

            t = threading.Thread(target=fake_spicetify, daemon=True)
            t.start()
            for _ in range(20):
                if bridge.is_connected():
                    break
                time.sleep(0.05)

            state_res = bridge.get_shuffle_state()
            set_res = bridge.set_shuffle_mode("smart")
            t.join(timeout=3)

            self.assertEqual(received[0]["action"], "get_shuffle_state")
            self.assertEqual(received[0]["payload"], {})
            self.assertEqual(state_res, replies[0])
            self.assertEqual(received[1]["action"], "set_shuffle_mode")
            self.assertEqual(received[1]["payload"], {"mode": "smart"})
            self.assertEqual(set_res, replies[1])
        finally:
            bridge.stop()

    def test_set_shuffle_mode_rejects_invalid_mode_and_disconnected_get(self):
        bridge = SpotifyBridge(port=0)
        res = bridge.set_shuffle_mode("bogus")
        self.assertFalse(res["ok"])
        self.assertIn("Invalid", res["error"])
        self.assertFalse(bridge.get_shuffle_state()["ok"])


if __name__ == "__main__":
    unittest.main()
