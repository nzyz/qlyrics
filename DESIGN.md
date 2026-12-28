# qlyrics — Short Design

## Intent & Why
A compact, toggleable floating desktop card for Sway showing what's currently playing via `playerctl` alongside live-synced scrolling lyrics.

## Goals
- Works with any MPRIS player (`playerctl`: Jellyfin Desktop, MPD, Spotify, browsers, etc.).
- Shows album art (handles `data:` base64, `file://`, and `http(s)://`), track title, artist/album, live progress bar (`elapsed / total`), and `prev / play-pause / next` controls.
- Fetches synced LRC lyrics from **LRCLIB** (`lrclib.net/api/get`, falling back to `/api/search` and plain lyrics) on a background thread, cached in `~/.cache/qlyrics/`.
- Clicking a synced lyric line seeks to that timestamp (`playerctl position`).
- Styled to match Sway/Waybar (`#161616` bg, `#1e1e1e` surface, `#343434` border, `#d1d5da` fg, `#959da5` muted, `#39c5cf` accent, `JetBrains Mono`).
- Floating, sticky, borderless Sway window (`360x420`) toggled with `$mod+m` or right-clicking `custom/media` in Waybar.

## Non-Goals / Anti-Goals
- No Waybar lyric ticker line (keeps the bar uncluttered).
- No new system packages or heavy toolkits (uses existing Python 3, GTK3, `playerctl`).
- No UI freezes during lyric/artwork fetches.

## Approaches Considered
1. **Floating desktop card (GTK3 + Sway rules) — Chosen:** richest view with album art + multi-line lyrics, zero new packages, leaves Waybar clean.
2. **Waybar single-line ticker (`custom/lyrics`) — Not chosen:** right side of Waybar is already busy and only shows one line.
3. **Both together — Not chosen:** extra moving parts not needed right now.

## Defaults / Left to Builder
- Files: `~/projects/qlyrics/qlyrics.py` + `~/.local/bin/qlyrics` toggle script.
- Sway config additions: `for_window [app_id="qlyrics"]` (or `class="Qlyrics"` fallback for XWayland/GTK3 `set_wmclass` / `prgname`) floating, sticky, borderless, `360x420`, plus `bindsym $mod+m exec ~/.local/bin/qlyrics`.
- Waybar addition: `"on-click-right": "~/.local/bin/qlyrics"` on `custom/media`.
- Clean empty state when nothing is playing, and `"No synced lyrics found"` / plain-text fallback when LRCLIB misses.
- Seeking and dragging work natively; keyboard `Escape` or `q` closes the card cleanly.
