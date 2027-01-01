# qlyrics Retractable Queue Drawer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a retractable "Up Next" queue drawer inside the bottom of `qlyrics` showing upcoming tracks on both Spotify (marking Smart Shuffle recommendations) and MPD, with click-to-jump and `×` remove actions.

**Architecture:** Add `parse_queue`, `get_queue`, `play_queue_pos`, and `remove_queue_pos` to `mpd_client.py`; add `get_queue`, `play_queue_item`, and `remove_queue_item` loopback RPC commands to `spotify_bridge.py` and `contrib/qlyrics-bridge.js`; and add a `queue_bar` toggle + `Gtk.Revealer` (`SLIDE_UP`) scrollable list above the footer in `qlyrics.py` with generation/player-identity guards on async refreshes.

**Tech Stack:** Python 3.10+ stdlib, GTK3 (`PyGObject`), `unittest`, Node.js `vm` (for JS handler tests), Spicetify extension (`qlyrics-bridge.js`).

**Spec:** [2026-12-31-queue-drawer-design.md](../specs/2026-12-31-queue-drawer-design.md)

## Global Constraints

- Zero external Python dependencies (pure stdlib + system PyGObject/GTK3).
- No drag-and-drop / reorder controls.
- No dynamic Sway window resizing when opening/closing the drawer.
- No blocking HTTP or MPD calls on the GTK main thread.
- Window minimum size remains `280×260`.
- Follow existing GitHub Dark Dimmed + orange theme (`#2d333b` header bar, `#22272e` list bg, `#444c56` border, `#cdd9e5`/`#909dab` text, `#ffa657` Smart Shuffle marker, `#f47067` delete hover).
- Changes to `contrib/qlyrics-bridge.js` must be copied to `~/.config/spicetify/Extensions/qlyrics-bridge.js` and applied with `spicetify apply`.

## Review Focus

- **Stale queue poll arriving after stop or player switch:** `_on_queue_loaded` must check `gen == self._queue_gen` and `(source, player) == (self._active_source, self._active_player)` so Spotify's queue never appears under MPD or `"Nothing playing"`.
- **MPD `playlistinfo` missing `Pos:` or `status` missing `song`:** `parse_queue` falls back to list index for `pos` and returns all entries when `current_pos is None`; negative `pos` in `play_queue_pos`/`remove_queue_pos` returns `False` without sending a command.
- **Spotify `nextTracks` containing mixed metadata shapes (or `is_recommendation` as string `"true"` vs boolean):** `cmdGetQueue` normalizes title/artist/album from `contextTrack.metadata` (skipping entries missing `uri` or `title`), treats `is_recommendation === true || is_recommendation === "true"` as recommended, caps at 50 items, and recognizes `provider === "queue" || metadata.is_queued === "true"` as queued.
- **Spotify `skipToNext` / `removeFromQueue` missing or rejecting:** `cmdPlayQueueItem` falls back from `skipToNext` → `skipTo` → `playUri`, and both play/remove handlers return `{ ok: false, error }` cleanly instead of hanging.
- **Queue item missing `title` or empty queue:** rows never crash or render blank; empty state shows `"Queue empty"`, `"Spotify bridge offline"`, or `"Nothing playing"` clearly.

---

### Task 1: MPD queue parsing and queue control helpers

**Files:**
- Modify: `mpd_client.py` (add `parse_queue`, `MPDClient.get_queue`, `MPDClient.play_queue_pos`, `MPDClient.remove_queue_pos`)
- Test: `tests/test_mpd_client.py`

**Interfaces:**
- Consumes: existing `_parse_kv`, `_finalize_track`, `MPDClient._connect`, `MPDClient._recv_until_ok`, `MPDClient.command`.
- Produces:
  - `parse_queue(playlistinfo_raw: str, current_pos: int | None) -> list[dict]`: each item has `file`, `title`, `artist`, `album`, `duration`, `pos` (`int`), `is_recommendation: False`, `is_queued: False`; returns items with `pos > current_pos` (or all if `current_pos is None`).
  - `MPDClient.get_queue(self) -> list[dict]`
  - `MPDClient.play_queue_pos(self, pos: int) -> bool`
  - `MPDClient.remove_queue_pos(self, pos: int) -> bool`

- [ ] **Step 1: Write failing tests in `tests/test_mpd_client.py`**

Add tests in `TestMPDClient`:
```python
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
    self.assertEqual(mpd_client.parse_queue(raw, 2), [])
    all_items = mpd_client.parse_queue(raw, None)
    self.assertEqual([t["pos"] for t in all_items], [0, 1, 2])

def test_parse_queue_falls_back_to_index_without_pos(self):
    raw = "file: x/01.mp3\nTitle: Alpha\nfile: x/02.mp3\nTitle: Beta\nOK\n"
    items = mpd_client.parse_queue(raw, 0)
    self.assertEqual([(t["title"], t["pos"]) for t in items], [("Beta", 1)])

def test_play_and_remove_queue_pos(self):
    client = mpd_client.MPDClient()
    sent = []
    client.command = lambda *args: (sent.append(args), "OK\n")[1]
    self.assertTrue(client.play_queue_pos(3))
    self.assertTrue(client.remove_queue_pos(2))
    self.assertFalse(client.play_queue_pos(-1))
    self.assertFalse(client.remove_queue_pos(-1))
    self.assertEqual(sent, [("play 3",), ("delete 2",)])
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_mpd_client -v`
Expected: FAIL (`AttributeError: module 'mpd_client' has no attribute 'parse_queue'`).

- [ ] **Step 3: Implement `parse_queue`, `get_queue`, `play_queue_pos`, and `remove_queue_pos` in `mpd_client.py`**

Parse `file:` blocks keeping `Pos:` (falling back to enumeration index); filter `pos > current_pos` when `current_pos is not None`. `get_queue()` queries `status` (parsing `song` int or `None`) and `playlistinfo` on a single socket connection (returning `[]` on `OSError`). `play_queue_pos(pos)` / `remove_queue_pos(pos)` reject `pos < 0` and send `f"play {pos}"` / `f"delete {pos}"`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest tests.test_mpd_client -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add mpd_client.py tests/test_mpd_client.py
git commit -m "feat(mpd): add queue parsing and play/remove position helpers"
```

---

### Task 2: Spotify bridge queue RPC methods & Spicetify extension handlers

**Files:**
- Modify: `spotify_bridge.py` (`SpotifyBridge.get_queue`, `SpotifyBridge.play_queue_item`, `SpotifyBridge.remove_queue_item`)
- Modify: `contrib/qlyrics-bridge.js` (`cmdGetQueue`, `cmdPlayQueueItem`, `cmdRemoveQueueItem`, register in `HANDLERS`)
- Test: `tests/test_spotify_bridge.py`

**Interfaces:**
- Consumes: existing `SpotifyBridge._call(action, payload=None, timeout=8.0) -> dict`.
- Produces:
  - `SpotifyBridge.get_queue(self) -> dict` — calls action `"get_queue"`.
  - `SpotifyBridge.play_queue_item(self, uri: str, uid: str = "") -> dict` — rejects empty `uri`, calls `"play_queue_item"` with `{"uri": uri, "uid": uid}`.
  - `SpotifyBridge.remove_queue_item(self, uri: str, uid: str = "") -> dict` — rejects empty `uri`, calls `"remove_queue_item"` with `{"uri": uri, "uid": uid}`.
  - JS handlers `get_queue`, `play_queue_item`, `remove_queue_item`.

- [ ] **Step 1: Write failing tests in `tests/test_spotify_bridge.py`**

Add tests in `TestSpotifyBridge`:
- `test_queue_roundtrip`: fake Spicetify handles `get_queue`, `play_queue_item`, and `remove_queue_item` sequentially and asserts exact actions, payloads, and return values.
- `test_queue_rejects_empty_uri_and_disconnected_get`: verifies empty `uri` returns `{"ok": False, ...}` locally and disconnected `get_queue()` returns `{"ok": False, ...}`.
- `test_bridge_js_queue_handlers`: runs Node `vm` against `contrib/qlyrics-bridge.js` verifying:
  - `get_queue` extracts `title`, `artist`, `album`, `uri`, `uid`, sets `is_recommendation: true` for `"true"` or `true`, sets `is_queued: true` for `provider === "queue"`, skips items without `uri`/`title`, and caps at 50 items.
  - `play_queue_item` calls `PlayerAPI.skipToNext({ uri, uid })` (and falls back to `skipTo` if `skipToNext` is absent or throws).
  - `remove_queue_item` calls `PlayerAPI.removeFromQueue([{ uri, uid }])`.

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_spotify_bridge -v`
Expected: FAIL (`AttributeError: 'SpotifyBridge' object has no attribute 'get_queue'` and JS handler unknown action).

- [ ] **Step 3: Implement `get_queue`, `play_queue_item`, `remove_queue_item` in `spotify_bridge.py` and `contrib/qlyrics-bridge.js`**

- In `spotify_bridge.py`, add the three methods with empty-`uri` validation on play/remove.
- In `contrib/qlyrics-bridge.js`:
  - `cmdGetQueue()`: reads `Spicetify.Queue?.nextTracks` (falling back to `Spicetify.Platform?.PlayerAPI?._state?.nextTracks`), maps each item's `contextTrack || item`, extracts `uri`, `uid`, `title` (`meta.title || t.name`), `artist` (`meta.artist_name || meta.artist || ...`), `album` (`meta.album_title || meta.album || ""`), `is_recommendation` (`meta.is_recommendation === true || meta.is_recommendation === "true"`), `is_queued` (`item.provider === "queue" || meta.is_queued === true || meta.is_queued === "true"`), skips items lacking `uri` or `title`, slices to `50`, returns `{ ok: true, tracks }`.
  - `cmdPlayQueueItem({ uri, uid })`: tries `PlayerAPI.skipToNext({ uri, uid })`, then `PlayerAPI.skipTo({ uri, uid })`, then `Spicetify.Player.playUri(uri)`.
  - `cmdRemoveQueueItem({ uri, uid })`: tries `PlayerAPI.removeFromQueue([{ uri, uid }])`, else `Spicetify.removeFromQueue([{ uri, uid }])`.
  - Register all three in `HANDLERS`.

- [ ] **Step 4: Run tests and JS syntax check**

Run: `python3 -m unittest tests.test_spotify_bridge -v && node --check contrib/qlyrics-bridge.js`
Expected: PASS and exit 0.

- [ ] **Step 5: Commit**

```bash
git add spotify_bridge.py contrib/qlyrics-bridge.js tests/test_spotify_bridge.py
git commit -m "feat(spotify): add queue list, play, and remove bridge RPC handlers"
```

---

### Task 3: Retractable bottom queue drawer in `qlyrics.py`

**Files:**
- Modify: `qlyrics.py` (CSS classes, queue bar + `Gtk.Revealer`, `u` shortcut, async refresh/jump/remove, gen/player-identity guards)
- Test: `tests/test_queue_ui.py`

**Interfaces:**
- Consumes:
  - `MPDClient.get_queue() -> list[dict]`, `play_queue_pos(pos: int) -> bool`, `remove_queue_pos(pos: int) -> bool` from Task 1.
  - `SpotifyBridge.get_queue() -> dict`, `play_queue_item(uri: str, uid: str = "") -> dict`, `remove_queue_item(uri: str, uid: str = "") -> dict` from Task 2.
- Produces:
  - Collapsible drawer (`self._queue_bar`, `self._queue_revealer`, `self._queue_list`, `self._queue_open`) directly above `footer`.
  - Guarded methods `_reset_queue_state()`, `_on_queue_loaded(gen, source, player, items, error_msg="")`.

- [ ] **Step 1: Write failing tests in `tests/test_queue_ui.py`**

Using minimal dummy widget stubs via `QLyricsWindow.__new__(QLyricsWindow)`:
- `test_queue_reset_bumps_gen_and_clears_state`: verifies `_reset_queue_state()` increments `_queue_gen`, resets `_queue_items = []`, `_queue_loaded = False`, and updates bar label to `"▸ Up Next"` (or `"▾ Up Next"` when open).
- `test_stale_queue_reply_dropped_on_gen_or_player_mismatch`: verifies `_on_queue_loaded` drops replies with stale `gen` or mismatched `(source, player)`, and updates `_queue_items` + bar count `(N)` when matching.

- [ ] **Step 2: Run tests to verify failure**

Run: `python3 -m unittest tests.test_queue_ui -v`
Expected: FAIL (`AttributeError: 'QLyricsWindow' object has no attribute '_reset_queue_state'`).

- [ ] **Step 3: Implement retractable queue drawer CSS, widgets, `u` shortcut, and async sync in `qlyrics.py`**

- Add CSS classes:
  - `.qlyrics-queue-bar` (slim `#2d333b` top/bottom bordered `#444c56` bar, `#909dab` 10px font, hover `#ffa657`, compact padding `3px 12px`)
  - `.qlyrics-queue-revealer` / `.qlyrics-queue-scroll` (`background-color: #22272e;`)
  - `.qlyrics-queue-row` (`padding: 3px 10px;`), hover highlight
  - `.qlyrics-queue-rec` (`color: #ffa657;` for `󰓎` Smart Shuffle badge)
- Pack `queue_box` (`queue_bar` + `Gtk.Revealer` with `SLIDE_UP`, `reveal_child=False`, `ScrolledWindow` with `set_min_content_height(130)` / `set_max_content_height(145)` / `set_propagate_natural_height(True)`) into `root` right before `footer` (using `pack_end` right after `footer` so it sits immediately above `footer`).
- Track in `__init__`: `_queue_open = False`, `_queue_items = []`, `_queue_loaded = False`, `_queue_gen = 0`, `_queue_poll_inflight = False`, `_queue_poll_counter = 0`, `_queue_error = ""`.
- Toggle handler `_toggle_queue()`: flips `_queue_open`, sets `reveal_child`, updates bar label, and triggers `_refresh_queue_async()` when opening. Bind `u`/`U` in `_on_key_press` (outside text entries).
- Row rendering: clickable `EventBox` with title + muted artist (ellipsized), `󰓎` badge if `is_recommendation`, and `×` remove button (`.qlyrics-row-btn`, `.qlyrics-row-del`). Clicking row jumps (`_mpd.play_queue_pos(pos)` or `_spotify.play_queue_item(uri, uid)`); clicking `×` removes (`_mpd.remove_queue_pos(pos)` or `_spotify.remove_queue_item(uri, uid)`), then refreshes queue on completion.
- In `_tick()`:
  - Call `_reset_queue_state()` on stop or player identity change (and trigger `_refresh_queue_async()` immediately if `_queue_open`).
  - When `_queue_open`: refresh on `_track_key` change and every ~12 ticks (~3s) if not already in-flight.
  - On non-MPD/non-Spotify players: show `"Queue unavailable for this player"`.

- [ ] **Step 4: Run full unit test suite**

Run: `python3 -m unittest discover -s tests -v`
Expected: PASS (all tests green).

- [ ] **Step 5: Install updated Spicetify extension and apply**

Run: `cp contrib/qlyrics-bridge.js ~/.config/spicetify/Extensions/qlyrics-bridge.js && spicetify apply`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add qlyrics.py tests/test_queue_ui.py
git commit -m "feat(ui): add retractable Up Next queue drawer with jump and remove"
```
