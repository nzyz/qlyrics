import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qlyrics import QLyricsWindow, next_shuffle_mode  # noqa: E402

BRIDGE_JS = Path(__file__).resolve().parent.parent / "contrib" / "qlyrics-bridge.js"


class _DummyStyleCtx:
    def __init__(self):
        self.classes = set()

    def add_class(self, c):
        self.classes.add(c)

    def remove_class(self, c):
        self.classes.discard(c)


class _DummyButton:
    def __init__(self):
        self.label = ""
        self.tooltip = ""
        self.ctx = _DummyStyleCtx()

    def get_style_context(self):
        return self.ctx

    def set_label(self, label):
        self.label = label

    def set_tooltip_text(self, text):
        self.tooltip = text


def _run_bridge_cmd(action: str, payload: dict, state: dict, set_options_ret=None) -> tuple[dict, dict]:
    script = r"""
const fs = require("fs");
const vm = require("vm");
const args = JSON.parse(process.argv[1]);
const calls = { setShuffle: [], updateContext: [], setOptions: [] };
let replied = null;
let polled = false;

const fetchMock = async (url, opts) => {
  if (url.endsWith("/poll")) {
    if (!polled) {
      polled = true;
      return { ok: true, json: async () => ({ id: "1", action: args.action, payload: args.payload }) };
    }
    return new Promise(() => {});
  }
  if (url.endsWith("/reply")) {
    replied = JSON.parse(opts.body).result;
    process.stdout.write(JSON.stringify({ replied, calls }));
    process.exit(0);
  }
  throw new Error("unexpected fetch: " + url);
};

const ctx = {
  console,
  setTimeout,
  clearTimeout,
  URL,
  fetch: fetchMock,
  window: {},
  Spicetify: {
    CosmosAsync: {},
    Player: {
      setShuffle: async (v) => { calls.setShuffle.push(v); },
    },
    Platform: {
      PlayerAPI: {
        _state: args.state,
        _contextPlayer: {
          setOptions: async (opts) => {
            calls.setOptions.push(opts);
            return args.setOptionsRet;
          },
        },
        updateContext: async (a, b) => {
          calls.updateContext.push(b);
        },
      },
    },
  },
};
ctx.window.Spicetify = ctx.Spicetify;
vm.runInNewContext(fs.readFileSync(args.bridgePath, "utf8"), ctx);
"""
    cfg = json.dumps({
        "bridgePath": str(BRIDGE_JS),
        "action": action,
        "payload": payload,
        "state": state,
        "setOptionsRet": set_options_ret,
    })
    proc = subprocess.run(["node", "-e", script, cfg], capture_output=True, text=True, timeout=5, check=True)
    data = json.loads(proc.stdout)
    return data["replied"], data["calls"]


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

    def test_bridge_falls_back_when_set_options_returns_error(self):
        state = {
            "shuffle": False,
            "smartShuffle": False,
            "context": {"uri": "spotify:playlist:123", "metadata": {}},
            "restrictions": {"canToggleSmartShuffle": True},
        }
        res, calls = _run_bridge_cmd(
            "set_shuffle_mode", {"mode": "smart"}, state, set_options_ret={"error": 1, "reasons": "forbidden"}
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "shuffle")
        self.assertFalse(res["can_smart"])
        self.assertTrue(res["fallback"])
        self.assertEqual(calls["setShuffle"], [True])

    def test_bridge_updates_context_for_collection_tracks_uri(self):
        state = {
            "shuffle": False,
            "smartShuffle": False,
            "context": {"uri": "spotify:user:alice:collection:tracks", "metadata": {}},
            "restrictions": {"canToggleSmartShuffle": True},
        }
        res, calls = _run_bridge_cmd("set_shuffle_mode", {"mode": "smart"}, state, set_options_ret={"error": 0})
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "smart")
        self.assertEqual(len(calls["updateContext"]), 1)
        self.assertEqual(
            calls["updateContext"][0]["url"],
            "context://spotify:playlist:37i9dQZF1F5p3rmiWPIYgZ?spotify-apply-lenses=enhance",
        )

    def test_stale_spotify_poll_and_reply_ignored_after_player_switch_or_reset(self):
        win = QLyricsWindow.__new__(QLyricsWindow)
        win._shuffle_btn = _DummyButton()
        win._active_source = "mpris"
        win._active_player = "spotify"
        win._shuffle_mode = "smart"
        win._can_smart_shuffle = True
        win._shuffle_gen = 3
        win._shuffle_poll_counter = 5
        win._shuffle_tooltip_override = "old"

        # Reset must clear state AND bump generation so in-flight replies are dropped
        win._reset_shuffle_state()
        self.assertEqual(win._shuffle_mode, "off")
        self.assertFalse(win._can_smart_shuffle)
        self.assertEqual(win._shuffle_poll_counter, 0)
        self.assertEqual(win._shuffle_gen, 4)

        # Reply from generation 3 must be ignored
        win._on_spotify_shuffle_polled(3, {"ok": True, "mode": "smart", "can_smart": True})
        self.assertEqual(win._shuffle_mode, "off")

        # Even matching generation from Spotify must be ignored if active player is now different
        win._active_source = "mpris"
        win._active_player = "jellyfin"
        win._on_spotify_shuffle_polled(4, {"ok": True, "mode": "smart", "can_smart": True})
        self.assertEqual(win._shuffle_mode, "off")
        win._apply_shuffle_reply(4, {"ok": True, "mode": "smart", "can_smart": True}, "mpris", "spotify")
        self.assertEqual(win._shuffle_mode, "off")


if __name__ == "__main__":
    unittest.main()
