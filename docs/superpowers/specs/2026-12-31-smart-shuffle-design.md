# qlyrics Smart Shuffle — Short Design

## Intent & Why
Add a Smart Shuffle button to `qlyrics` so the user can shuffle their queue and mix in recommended tracks just like Spotify's Smart Shuffle, directly from the floating card.

## Goals
- Add a single compact cycling shuffle button next to `prev / play-pause / next` in the `qlyrics` footer controls row.
- On **Spotify** (via the Spicetify loopback bridge), cycle `Off → Shuffle → Smart Shuffle → Off` using Spotify's native Smart Shuffle API, keeping state in sync with Spotify itself.
- On **MPD**, cycle `Off ↔ Shuffle` using MPD's native `random 0/1` flag.
- On ineligible Spotify contexts (or if Spotify's internal Smart Shuffle API isn't available after a client update), fall back cleanly to plain shuffle (`Off ↔ Shuffle`) instead of failing silently.
- Distinct visual states matching the existing GitHub Dark Dimmed + orange theme: muted (`#768390`/`#909dab`) for Off, orange (`#f0883e`) for Shuffle, bright amber (`#ffa657`) + sparkle glyph for Smart Shuffle, plus tooltips describing the current/next state.
- Unit tests covering `mpd_client` random state parsing/toggling and `spotify_bridge` shuffle commands, plus `qlyrics` state-cycling logic.

## Non-Goals / Anti-Goals
- No DIY recommendation engine for MPD or Spotify (we use Spotify's real Smart Shuffle recommendations).
- No changes to Spotify's own UI or DOM clicking.
- No blocking HTTP calls on the GTK main thread.
- No new external Python dependencies.

## Constraints
- Spotify Desktop `1.3.4.258` / Spicetify `2.46.7`: `xpui-modules.js` exposes `smartShuffle` on `PlayerAPI._state` and `context_enhancement: "RECOMMENDATION"` via `PlayerAPI._contextPlayer.setOptions` (and `ShuffleAPI` internally). Changes to `contrib/qlyrics-bridge.js` require copying to `~/.config/spicetify/Extensions/qlyrics-bridge.js` and running `spicetify apply` (+ Spotify reload).
- Non-Spotify MPRIS players only have `playerctl shuffle` (`On`/`Off`/`Toggle`), so plain shuffle can be used there when active (or disabled if unsupported).
- Window minimum width is `280px`; the controls row must stay compact.

## Approaches Considered
1. **Native Spotify Smart Shuffle via Spicetify bridge — Chosen:** Adds `get_shuffle_state` / `set_shuffle_mode` actions to `qlyrics-bridge.js` and `spotify_bridge.py`, plus `random` support in `mpd_client.py`. Gives real Spotify recommendations, stays synced with Spotify, and has the fewest moving parts.
2. **DIY recommendation queue via search + `addToQueue` — Not chosen:** Worse recommendations than Spotify's native Smart Shuffle and conflicts with manual skips/queue state.
3. **Click Spotify's DOM shuffle button — Not chosen:** Fragile across Spotify UI/popup changes and unreliable for reading or targeting modes.

## Decided Design
- **UI (`qlyrics.py`):**
  - Single compact button beside `next` inside `btns` (same style family as `.qlyrics-ctrl`), cycling:
    - Spotify (when bridge connected & Smart Shuffle eligible): `off → shuffle → smart → off`
    - Spotify (ineligible / fallback) & MPD: `off → shuffle → off`
    - Other MPRIS players: `playerctl shuffle Toggle` (`off ↔ shuffle`)
  - Poll shuffle state periodically off the GTK main thread (for Spotify via bridge) and from MPD `status` (`random: 0/1`) so toggles made directly inside Spotify or MPD stay reflected.
  - Styles:
    - `off`: `.qlyrics-ctrl` (muted, `󰒝` or `󰒟` dimmed)
    - `shuffle`: `.qlyrics-ctrl-shuffle` (`#f0883e`, `󰒟`)
    - `smart`: `.qlyrics-ctrl-smart` (`#ffa657`, `󰒟` + `󰜶`/sparkle glyph)
- **Spicetify bridge (`contrib/qlyrics-bridge.js`):**
  - `get_shuffle_state`: returns `{ ok: true, mode: "off"|"shuffle"|"smart", can_smart: boolean, context_uri: string }`. Reads `PlayerAPI._state` (`shuffle`, `smartShuffle`, `context.metadata.enhanced_context`, `restrictions.canToggleSmartShuffle`).
  - `set_shuffle_mode` (`{ mode: "off"|"shuffle"|"smart" }`):
    - Resolves `ShuffleAPI` if exposed, else uses `PlayerAPI._contextPlayer.setOptions({ shufflingContext: { value }, modes: { context_enhancement: "RECOMMENDATION"|"NONE" } })` (matching Spotify's internal `AR.setShuffle`, including `updateContext` for Liked Songs when toggling Smart Shuffle).
    - Falls back to `Spicetify.Player.setShuffle(mode !== "off")` if `smart` is unsupported or errors, returning the resulting effective mode and `can_smart`.
- **Python bridge (`spotify_bridge.py`):**
  - Add `get_shuffle_state()` and `set_shuffle_mode(mode)`.
- **MPD client (`mpd_client.py`):**
  - Include `"random": status_map.get("random") == "1"` in `parse_state(...)`.
  - Add `set_random(enabled: bool) -> bool` sending `random 1` / `random 0`.

## Left to Builder
- Exact Nerd Font glyph pair for smart shuffle (confirm it renders cleanly in `JetBrains Mono` / `DroidSansM Nerd Font`).
- Debounce/poll cadence for `get_shuffle_state` (e.g., every ~2s on a background thread when Spotify is active and bridge is connected, plus immediately after clicking).
- Exact error/hint feedback in the existing status/tooltip if Spotify reports a context isn't Smart Shuffle eligible.
- Re-installing `contrib/qlyrics-bridge.js` into `~/.config/spicetify/Extensions/` and running `spicetify apply` so the user only has to reload Spotify to try it live.
