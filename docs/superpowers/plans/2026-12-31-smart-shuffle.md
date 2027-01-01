# qlyrics Smart Shuffle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a compact cycling Smart Shuffle button to the `qlyrics` footer that toggles Spotify's native Smart Shuffle (`Off → Shuffle → Smart Shuffle → Off`) via the Spicetify bridge and plain shuffle (`Off ↔ Shuffle`) on MPD and other MPRIS players.

**Architecture:** Expose `random` state/control in `mpd_client.py`, add `get_shuffle_state` and `set_shuffle_mode` loopback RPC commands in `spotify_bridge.py` and `contrib/qlyrics-bridge.js`, and wire a single cycling button plus background state sync into `qlyrics.py` with a pure `next_shuffle_mode` helper.

**Tech Stack:** Python 3.10+ stdlib, GTK3 (`PyGObject`), `unittest`, `playerctl`, Spicetify JavaScript extension (`qlyrics-bridge.js`).

**Spec:** [2026-12-31-smart-shuffle-design.md](../specs/2026-12-31-smart-shuffle-design.md)

## Global Constraints

- Zero external Python dependencies (pure stdlib + system PyGObject/GTK3).
- No DIY recommendation engine for MPD or Spotify; use Spotify's real Smart Shuffle (`context_enhancement: "RECOMMENDATION"` / `ShuffleAPI`).
- No Spotify DOM clicking.
- No blocking HTTP calls on the GTK main thread.
- Window minimum width is `280px`; the footer controls row must remain compact.
- Follow existing GitHub Dark Dimmed + orange theme (`#768390`/`#909dab` muted, `#f0883e` shuffle, `#ffa657` smart shuffle).
- Changes to `contrib/qlyrics-bridge.js` must be copied to `~/.config/spicetify/Extensions/qlyrics-bridge.js` and applied with `spicetify apply`.

## Review Focus

- **Ineligible Spotify context (album/radio/artist) when user requests `"smart"`:** `cmdSetShuffleMode` must not error out; it falls back cleanly to plain shuffle (`"shuffle"`) and returns `{ ok: true, mode: "shuffle", can_smart: false }` so the UI never gets stuck showing `"smart"`.
- **Disconnected Spotify bridge or stale poll reply:** `qlyrics` must never block the UI thread or overwrite a newer user click with an older in-flight `get_shuffle_state` response (guard with a generation counter).
- **Spotify `setOptions` rejecting/missing on future client updates:** `cmdSetShuffleMode` catches internal errors and falls back to `Spicetify.Player.setShuffle(mode !== "off")`, returning the resulting effective mode and `can_smart: false`.
- **MPD `status` missing `random` field or stopped:** `parse_state` defaults `"random"` to `False` when absent and still returns `None` when `state` is `stop`.
- **Unknown/stale `current` mode value passed to `next_shuffle_mode`:** resets cleanly to `"shuffle"` (or `"off"` on `"smart"`), never raises or stalls on an invalid state.

---

### Task 1: MPD random state parsing and setter

**Files:**
- Modify: `mpd_client.py` (`parse_state`, add `MPDClient.set_random`)
- Test: `tests/test_mpd_client.py`

**Interfaces:**
- Consumes: existing `MPDClient.command(*lines: str) -> str | None` and `_parse_kv(raw: str)`.
- Produces:
  - `parse_state(...) -> dict | None`: includes `"random": bool` (`True` iff `status_map.get("random") == "1"`).
  - `MPDClient.set_random(self, enabled: bool) -> bool`: sends `"random 1"` or `"random 0"`, returns `True` on non-ACK response.

- [ ] **Step 1: Write failing tests in `tests/test_mpd_client.py`**

Add tests in `TestMPDClient`:
```python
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
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_mpd_client -v`
Expected: FAIL (`KeyError: 'random'` and `AttributeError: 'MPDClient' object has no attribute 'set_random'`).

- [ ] **Step 3: Implement `random` in `parse_state` and `MPDClient.set_random(self, enabled: bool) -> bool` in `mpd_client.py`**

In `parse_state`, add `"random": status_map.get("random") == "1"` to the returned dict.
In `MPDClient`, add `set_random(self, enabled: bool) -> bool` sending `f"random {1 if enabled else 0}"` and returning `resp is not None and not resp.startswith("ACK ")`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest tests.test_mpd_client -v`
Expected: PASS (all tests in `test_mpd_client`).

- [ ] **Step 5: Commit**

```bash
git add mpd_client.py tests/test_mpd_client.py
git commit -m "feat(mpd): parse random state and add set_random helper"
```

---

### Task 2: Spotify bridge shuffle RPC methods & Spicetify extension handlers

**Files:**
- Modify: `spotify_bridge.py` (`SpotifyBridge.get_shuffle_state`, `SpotifyBridge.set_shuffle_mode`)
- Modify: `contrib/qlyrics-bridge.js` (`cmdGetShuffleState`, `cmdSetShuffleMode`, register in `HANDLERS`)
- Test: `tests/test_spotify_bridge.py`

**Interfaces:**
- Consumes: existing `SpotifyBridge._call(action, payload=None, timeout=8.0) -> dict`.
- Produces:
  - `SpotifyBridge.get_shuffle_state(self) -> dict` — calls action `"get_shuffle_state"` with no payload.
  - `SpotifyBridge.set_shuffle_mode(self, mode: str) -> dict` — calls action `"set_shuffle_mode"` with payload `{"mode": mode}` where `mode` is `"off"`, `"shuffle"`, or `"smart"` (invalid values rejected locally returning `{"ok": False, "error": "Invalid shuffle mode"}`).
  - JS handler `get_shuffle_state` -> `{ ok: true, mode: "off"|"shuffle"|"smart", can_smart: boolean, context_uri: string }`.
  - JS handler `set_shuffle_mode` (`{ mode }`) -> `{ ok: true, mode: "off"|"shuffle"|"smart", can_smart: boolean, fallback?: boolean }`.

- [ ] **Step 1: Write failing tests in `tests/test_spotify_bridge.py`**

Add tests in `TestSpotifyBridge`:
```python
def test_shuffle_state_and_mode_roundtrip(self):
    # Start bridge, fake Spicetify handles two sequential /poll commands:
    # 1) get_shuffle_state -> {"ok": True, "mode": "smart", "can_smart": True, "context_uri": "spotify:playlist:1"}
    # 2) set_shuffle_mode {"mode": "smart"} -> {"ok": True, "mode": "shuffle", "can_smart": False, "fallback": True}
    # Assert both actions, payloads, and returned dicts match exactly.

def test_set_shuffle_mode_rejects_invalid_mode(self):
    bridge = SpotifyBridge(port=0)
    res = bridge.set_shuffle_mode("bogus")
    self.assertFalse(res["ok"])
    self.assertIn("Invalid", res["error"])
```
Also verify disconnected `get_shuffle_state()` returns `{"ok": False, ...}`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_spotify_bridge -v`
Expected: FAIL (`AttributeError: 'SpotifyBridge' object has no attribute 'get_shuffle_state'`).

- [ ] **Step 3: Implement `SpotifyBridge.get_shuffle_state` and `SpotifyBridge.set_shuffle_mode` in `spotify_bridge.py`**

Validate `mode in ("off", "shuffle", "smart")` before calling `self._call("set_shuffle_mode", {"mode": mode})`.

- [ ] **Step 4: Implement `cmdGetShuffleState` and `cmdSetShuffleMode` in `contrib/qlyrics-bridge.js`**

- Helper `readShuffleState()` reads `Spicetify.Platform.PlayerAPI._state`:
  - `mode`: `"smart"` if `state.smartShuffle || state.context?.metadata?.enhanced_context === "true"`, else `"shuffle"` if `state.shuffle === true`, else `"off"`.
  - `can_smart`: `Boolean(state.restrictions && state.restrictions.canToggleSmartShuffle)` (defaulting `true` if `state.smartShuffle` is already on).
  - `context_uri`: `state.context?.uri || ""`.
- `cmdGetShuffleState()`: returns `{ ok: true, ...readShuffleState() }` (or `{ ok: false, error: "No player state" }` if unavailable).
- `cmdSetShuffleMode(payload)`:
  - Validates `mode` in `("off", "shuffle", "smart")`; reads current state.
  - If `mode === "smart"` and `!can_smart` (ineligible context like album/radio): fall back to `Spicetify.Player.setShuffle(true)` and return `{ ok: true, mode: "shuffle", can_smart: false, fallback: true }`.
  - Otherwise prefer `Spicetify.Platform.ShuffleAPI?.setShuffle(contextUri, modeNum)` (where `0=OFF, 1=ON, 2=SMART_SHUFFLE`) if available, else call `Spicetify.Platform.PlayerAPI._contextPlayer.setOptions({ shufflingContext: { value: mode !== "off" }, modes: { context_enhancement: mode === "smart" ? "RECOMMENDATION" : "NONE" } })`.
  - When toggling Smart Shuffle on Liked Songs (`spotify:collection` / `spotify:user:...:collection`), call `PlayerAPI.updateContext(null, { uri: contextUri, url })` safely inside try/catch if needed.
  - Catch any internal API failure and fall back to `Spicetify.Player.setShuffle(mode !== "off")`, returning `{ ok: true, mode: mode === "off" ? "off" : "shuffle", can_smart: false, fallback: true }`.
- Register `get_shuffle_state` and `set_shuffle_mode` in `HANDLERS`.

- [ ] **Step 5: Run Python tests and JS syntax check**

Run: `python3 -m unittest tests.test_spotify_bridge -v && node --check contrib/qlyrics-bridge.js`
Expected: Python tests PASS and `node --check` exits 0 with no errors.

- [ ] **Step 6: Commit**

```bash
git add spotify_bridge.py contrib/qlyrics-bridge.js tests/test_spotify_bridge.py
git commit -m "feat(spotify): add get_shuffle_state and set_shuffle_mode bridge RPC"
```

---

### Task 3: Cycling Smart Shuffle button & state sync in `qlyrics.py`

**Files:**
- Modify: `qlyrics.py` (CSS classes, `next_shuffle_mode` helper, `QLyricsWindow` button, click handler, MPD/Spotify/MPRIS sync)
- Test: `tests/test_shuffle.py`

**Interfaces:**
- Consumes:
  - `MPDClient.set_random(enabled: bool) -> bool` and `state["random"]` from Task 1.
  - `SpotifyBridge.get_shuffle_state() -> dict` and `SpotifyBridge.set_shuffle_mode(mode: str) -> dict` from Task 2.
  - Existing `run_playerctl(*args: str) -> str | None`.
- Produces:
  - Pure helper `next_shuffle_mode(current: str, source: str, player: str, can_smart: bool) -> str` in `qlyrics.py`.
  - Footer button `self._shuffle_btn` beside `next_btn` in `btns` box.

- [ ] **Step 1: Write failing tests in `tests/test_shuffle.py`**

```python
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
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_shuffle -v`
Expected: FAIL (`ImportError: cannot import name 'next_shuffle_mode' from 'qlyrics'`).

- [ ] **Step 3: Implement `next_shuffle_mode`, CSS classes, button, click handler, and background state sync in `qlyrics.py`**

- Add CSS classes:
  - `.qlyrics-ctrl-shuffle` (`color: #f0883e;`)
  - `.qlyrics-ctrl-smart` (`color: #ffa657;`)
  - `.qlyrics-ctrl-shuffle-off` (`color: #768390;`)
- Add `next_shuffle_mode(current: str, source: str, player: str, can_smart: bool) -> str`:
  - If `source == "mpris" and player == "spotify" and can_smart`: map `{"off": "shuffle", "shuffle": "smart", "smart": "off"}`, default `"shuffle"`.
  - Else: `"off"` if `current in ("shuffle", "smart")` else `"shuffle"`.
- Track in `QLyricsWindow.__init__`:
  - `self._shuffle_mode = "off"`
  - `self._can_smart_shuffle = False`
  - `self._shuffle_gen = 0`
  - `self._shuffle_poll_inflight = False`
  - `self._shuffle_poll_counter = 0`
- Place `self._shuffle_btn` right after `next_btn` in `btns` (compact padding so `280px` min width stays clean), connected to `self._on_shuffle_clicked`.
- `_update_shuffle_ui()` sets label (`󰒟` for off/shuffle, `󰒟󰓎` or `󰒟` + sparkle glyph for smart — verify glyph renders cleanly; tighten button padding if needed), toggles `.qlyrics-ctrl-shuffle-off` / `.qlyrics-ctrl-shuffle` / `.qlyrics-ctrl-smart`, and updates tooltip (`"Shuffle: Off (click to shuffle)"`, `"Shuffle: On (click for Smart Shuffle)"` / `"(click to turn off)"`, `"Smart Shuffle: On (click to turn off)"`).
- `_on_shuffle_clicked()`:
  - Increments `self._shuffle_gen`, computes `target = next_shuffle_mode(...)`, optimistically updates UI.
  - On `"mpd"`: runs `self._mpd.set_random(target != "off")` on a daemon thread (or fast call + sync).
  - On Spotify (`self._active_source == "mpris" and self._active_player == "spotify"`): calls `self._spotify.set_shuffle_mode(target)` on a daemon thread; if bridge disconnected, falls back to `run_playerctl("shuffle", "Toggle")`; on reply matching `gen`, updates `self._shuffle_mode`, `self._can_smart_shuffle`, and tooltip (noting plain-shuffle fallback if `res.get("fallback")`).
  - On other MPRIS players: runs `run_playerctl("shuffle", "On" if target != "off" else "Off")` on a daemon thread.
- In `_tick()`:
  - On MPD: sync `self._shuffle_mode = "shuffle" if state.get("random") else "off"` and `self._can_smart_shuffle = False` directly.
  - On Spotify (bridge connected): every ~8 ticks (~2s) if not already in-flight, spawn a daemon thread calling `self._spotify.get_shuffle_state()`, applying result via `GLib.idle_add` only if `gen == self._shuffle_gen`.
  - When nothing is playing: reset button to `"off"`.

- [ ] **Step 4: Run full unit test suite**

Run: `python3 -m unittest discover -s tests -v`
Expected: PASS (all existing + new tests pass).

- [ ] **Step 5: Install updated Spicetify extension and apply**

Run: `cp contrib/qlyrics-bridge.js ~/.config/spicetify/Extensions/qlyrics-bridge.js && spicetify apply`
Expected: exit 0; note to user to reload Spotify (`Ctrl+Shift+R` or restart) to activate the updated bridge.

- [ ] **Step 6: Commit**

```bash
git add qlyrics.py tests/test_shuffle.py
git commit -m "feat(ui): add cycling Smart Shuffle button with Spotify and MPD sync"
```
