# qlyrics Retractable Queue Drawer — Short Design

## Intent & Why
Add a retractable "Up Next" queue drawer at the bottom of `qlyrics` so the user can see upcoming tracks (including Spotify Smart Shuffle recommendations), jump directly to any queued track, and remove tracks from the queue without leaving the floating card.

## Goals
- Slim clickable toggle bar (`▸ Up Next (N)` / `▾ Up Next (N)`) docked inside the bottom of the card, right above the footer progress bar.
- Retractable `Gtk.Revealer` (`SLIDE_UP`) containing a compact scrollable list (~`140px` tall), collapsed by default on launch.
- Keyboard shortcut `u` toggles the drawer open/closed (when not typing in a text entry).
- Works live on both backends:
  - **Spotify** (via Spicetify bridge): lists `nextTracks` from `Spicetify.Queue` / `PlayerAPI._state`, marks Smart Shuffle recommendation tracks with `󰓎`, jumps via `PlayerAPI.skipToNext({ uri, uid })` (falling back to `skipTo`), and removes via `PlayerAPI.removeFromQueue([{ uri, uid }])`.
  - **MPD**: lists upcoming queue tracks from `playlistinfo` (tracks after `song` index from `status`, or full queue with current position noted), jumps via `play <pos>`, and removes via `delete <pos>`.
- Clean empty states (`"Queue empty"`, `"Spotify bridge offline"`, `"Nothing playing"`).
- Refreshes automatically when expanded (on track change, after click/remove, and periodically in the background off the GTK main thread).
- Pure unit tests for MPD queue parsing and Spotify bridge queue RPCs, plus JS bridge tests via Node `vm`.

## Non-Goals / Anti-Goals
- No drag-and-drop / move reordering in the queue.
- No dynamic Sway window resizing when opening/closing the drawer (keeps bottom-right placement anchored and avoids pushing controls off-screen).
- No blocking HTTP or MPD calls on the GTK main thread.
- No new external Python dependencies.

## Constraints
- Window minimum size remains `280×260`; the drawer must collapse gracefully and scroll inside available height.
- Changes to `contrib/qlyrics-bridge.js` must be copied to `~/.config/spicetify/Extensions/qlyrics-bridge.js` and applied with `spicetify apply`.
- Follow existing GitHub Dark Dimmed + orange theme (`#2d333b` header bar, `#22272e` list bg, `#444c56` border, `#cdd9e5`/`#909dab` text, `#ffa657` Smart Shuffle marker, `#f47067` delete hover).

## Approaches Considered
1. **Inline collapsible `Gtk.Revealer` drawer inside the card — Chosen:** Smooth animation, keeps the bottom-right Sway window anchored and never fights manual resizing/positioning; borrows ~`140px` from the lyrics pane while open.
2. **Grow/shrink window height dynamically on toggle — Not chosen:** Pushes a bottom-right anchored Sway window off-screen unless fighting Sway with `swaymsg move` commands.

## Decided Design
- **UI (`qlyrics.py`):**
  - Dock a `queue_bar` button (`▸ Up Next`) + `Gtk.Revealer` (`transition_type=SLIDE_UP`, `reveal_child=False`) directly above `footer` inside `root`.
  - Row layout: clickable `EventBox` (title · artist, subtle `󰓎` amber icon if `is_recommendation`, subtle queued indicator if user-queued) + `×` remove button.
  - Clicking the row jumps to that track and triggers a refresh; clicking `×` removes that track and refreshes.
  - Queue poll uses a generation counter (`_queue_gen`) and `(source, player)` guard so stale replies after stop, player switch, or click never overwrite newer state.
  - `u` toggles the drawer (outside text entries).
- **MPD (`mpd_client.py`):**
  - `parse_queue(playlistinfo_raw: str, current_pos: int | None) -> list[dict]`: parses tracks keeping each item's exact queue `pos` (from MPD's `Pos:` field, falling back to list index) and returns upcoming items after `current_pos` (or all items if `current_pos is None`).
  - `MPDClient.get_queue() -> list[dict]`: reads `status` (for `song` index) and `playlistinfo` in one connection.
  - `MPDClient.play_queue_pos(pos: int) -> bool`: sends `play <pos>`.
  - `MPDClient.remove_queue_pos(pos: int) -> bool`: sends `delete <pos>`.
- **Spotify bridge (`spotify_bridge.py` & `contrib/qlyrics-bridge.js`):**
  - `get_queue()`: returns `{ ok: true, tracks: [{ uri, uid, title, artist, album, is_recommendation, is_queued }] }` (capped at e.g. 50 upcoming tracks).
  - `play_queue_item(uri, uid="")`: calls `PlayerAPI.skipToNext({ uri, uid })` (falling back to `skipTo` / `playUri`).
  - `remove_queue_item(uri, uid="")`: calls `PlayerAPI.removeFromQueue([{ uri, uid }])`.

## Left to Builder
- Exact drawer height (`~135-150px` when open, capped nicely at smaller window sizes).
- Polling cadence when the drawer is expanded (e.g., every ~3s off-thread on Spotify, plus immediately on expand/track change/action).
- Whether to show queue count badge `(N)` when collapsed (show count once loaded, plain `Up Next` before first load).
- Exact Nerd Font icon for Smart Shuffle badge (`󰓎`, already verified installed in `JetBrainsMono Nerd Font`).
