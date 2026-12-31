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

    def test_queue_roundtrip_and_validation(self):
        import time

        bridge = SpotifyBridge(port=0)
        self.assertFalse(bridge.get_queue()["ok"])
        self.assertFalse(bridge.play_queue_item("")["ok"])
        self.assertFalse(bridge.remove_queue_item("")["ok"])

        self.assertTrue(bridge.start())
        try:
            base = f"http://127.0.0.1:{bridge.port}"
            received = []
            replies = [
                {"ok": True, "tracks": [{"uri": "spotify:track:1", "uid": "u1", "title": "Next"}]},
                {"ok": True},
                {"ok": True},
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

            q = bridge.get_queue()
            p = bridge.play_queue_item("spotify:track:1", "u1")
            r = bridge.remove_queue_item("spotify:track:1", "u1")
            t.join(timeout=3)

            self.assertEqual([c["action"] for c in received], ["get_queue", "play_queue_item", "remove_queue_item"])
            self.assertEqual(received[1]["payload"], {"uri": "spotify:track:1", "uid": "u1"})
            self.assertEqual(received[2]["payload"], {"uri": "spotify:track:1", "uid": "u1"})
            self.assertEqual(q, replies[0])
            self.assertTrue(p["ok"])
            self.assertTrue(r["ok"])
        finally:
            bridge.stop()

    def test_bridge_js_queue_handlers(self):
        import subprocess

        bridge_js = Path(__file__).resolve().parent.parent / "contrib" / "qlyrics-bridge.js"
        script = r"""
const fs = require("fs");
const vm = require("vm");
const bridgePath = process.argv[1];
const calls = { skipToNext: [], skipTo: [], playUri: [], removeFromQueue: [] };
const results = {};
const cmds = [
  { id: "1", action: "get_queue", payload: {} },
  { id: "2", action: "play_queue_item", payload: { uri: "spotify:track:1", uid: "u1" } },
  { id: "3", action: "remove_queue_item", payload: { uri: "spotify:track:2", uid: "u2" } },
];
let idx = 0;

const nextTracks = [
  { provider: "queue", contextTrack: { uri: "spotify:track:1", uid: "u1", metadata: { title: "One", artist_name: "Art 1", album_title: "Alb 1" } } },
  { provider: "context", contextTrack: { uri: "spotify:track:2", uid: "u2", metadata: { title: "Two", artist_name: "Art 2", is_recommendation: "true" } } },
  { provider: "context", contextTrack: { uri: "", metadata: { title: "Missing URI" } } },
  { provider: "context", contextTrack: { uri: "spotify:track:3", metadata: {} } },
];
for (let i = 4; i < 65; i++) {
  nextTracks.push({ provider: "context", contextTrack: { uri: `spotify:track:${i}`, uid: `u${i}`, metadata: { title: `T${i}`, artist_name: "A", is_recommendation: i === 4 } } });
}

const fetchMock = async (url, opts) => {
  if (url.endsWith("/poll")) {
    if (idx < cmds.length) {
      const cmd = cmds[idx++];
      return { ok: true, json: async () => cmd };
    }
    return new Promise(() => {});
  }
  if (url.endsWith("/reply")) {
    const body = JSON.parse(opts.body);
    results[body.id] = body.result;
    if (Object.keys(results).length === cmds.length) {
      process.stdout.write(JSON.stringify({ results, calls }));
      process.exit(0);
    }
    return { ok: true, json: async () => ({ ok: true }) };
  }
  throw new Error("unexpected " + url);
};

const ctx = {
  console, setTimeout, clearTimeout, URL, fetch: fetchMock, window: {},
  Spicetify: {
    CosmosAsync: {},
    Queue: { nextTracks },
    Player: { playUri: async (u) => { calls.playUri.push(u); } },
    Platform: {
      PlayerAPI: {
        skipToNext: async (item) => { calls.skipToNext.push(item); throw new Error("nope"); },
        skipTo: async (item) => { calls.skipTo.push(item); },
        removeFromQueue: async (items) => { calls.removeFromQueue.push(items); },
      },
    },
  },
};
ctx.window.Spicetify = ctx.Spicetify;
vm.runInNewContext(fs.readFileSync(bridgePath, "utf8"), ctx);
"""
        proc = subprocess.run(["node", "-e", script, str(bridge_js)], capture_output=True, text=True, timeout=5, check=True)
        data = json.loads(proc.stdout)
        tracks = data["results"]["1"]["tracks"]
        self.assertTrue(data["results"]["1"]["ok"])
        self.assertEqual(len(tracks), 50)
        self.assertEqual(tracks[0]["title"], "One")
        self.assertTrue(tracks[0]["is_queued"])
        self.assertFalse(tracks[0]["is_recommendation"])
        self.assertEqual(tracks[1]["title"], "Two")
        self.assertTrue(tracks[1]["is_recommendation"])
        self.assertTrue(tracks[2]["is_recommendation"])
        self.assertEqual(data["calls"]["skipToNext"], [{"uri": "spotify:track:1", "uid": "u1"}])
        self.assertEqual(data["calls"]["skipTo"], [{"uri": "spotify:track:1", "uid": "u1"}])
        self.assertEqual(data["calls"]["removeFromQueue"], [[{"uri": "spotify:track:2", "uid": "u2"}]])


if __name__ == "__main__":
    unittest.main()
