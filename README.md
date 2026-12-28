<p align="center">
  <img src="assets/qlyrics-banner.svg" alt="qlyrics — Floating GTK3 synced-lyrics, song chooser, playlists &amp; 10-band PipeWire EQ for Sway" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/UI-GTK3%20(PyGObject)-4A86CF?style=flat-square&amp;logo=gtk&amp;logoColor=white" alt="GTK3" />
  <img src="https://img.shields.io/badge/WM-Sway%20(Wayland)-68751C?style=flat-square&amp;logo=sway&amp;logoColor=white" alt="Sway" />
  <img src="https://img.shields.io/badge/Audio-PipeWire%20%7C%20MPD%20%7C%20MPRIS-f0883e?style=flat-square" alt="PipeWire, MPD, MPRIS" />
  <img src="https://img.shields.io/badge/External%20Py%20Deps-0-57ab5a?style=flat-square" alt="Zero external Python deps" />
  <img src="https://img.shields.io/badge/Theme-GitHub%20Dark%20Dimmed%20%2B%20Orange-22272e?style=flat-square" alt="GitHub Dark Dimmed + Orange" />
</p>

**`qlyrics`** is a lightweight, floating, sticky, and resizable desktop music card built for **Sway (Wayland)** using pure Python stdlib + system GTK3 (`PyGObject`). It combines live time-synced lyrics, album artwork, a dual-source song chooser, playlist management (including Spotify **Daily Mixes / Made For You**), system volume control, and a real **10-band PipeWire biquad equalizer** in one compact window toggled with a keybind or Waybar click.

---

## Preview

```text
┌────────────────────────────────────────┐
│  [ART]  Burgundy            󰍉  󰲸  󰺢  × │
│  [64x]  $uicideboy$ · ... · Spotify    │
├────────────────────────────────────────┤
│   previous line (muted)                │
│   previous line (muted)                │
│ ▸ current synced line (#ffa657)        │
│   next line (dim)                      │
│   next line (dim)                      │
│   (click any line to seek)             │
├────────────────────────────────────────┤
│  ━━━━━━━━━━●─────────────────────────  │
│  1:12         󰒮  󰏤  󰒭       4:28    ◢ │
│  󰕾  ━━━━━━━━━━━━━━━●───────────   69%  │
└────────────────────────────────────────┘
```

Styled with a **GitHub Dark Dimmed + orange** palette:
- **Background / surface / border:** `#22272e` / `#2d333b` / `#444c56`
- **Text / muted / dim:** `#cdd9e5` / `#909dab` / `#768390`
- **Accents:** `#f0883e` (controls, progress, active pills, focus border) and `#ffa657` (active lyric line, hover states, EQ readouts)
- **Font:** `JetBrains Mono` (falls back to `DroidSansM Nerd Font` / `monospace`)

---

## What It Does

### 1. Live Synced Lyrics & Playback Card
- Follows whichever backend is **actively playing** — prefers **MPD** or **MPRIS** (`playerctl`: Spotify, Jellyfin Desktop, browsers, etc.) based on live playback state so a paused player never hides an active one.
- Fetches time-synced LRC lyrics from **[LRCLIB](https://lrclib.net)** (`/api/get` with automatic `/api/search` fallback) on a background thread so the UI never freezes.
- Falls back cleanly to **plain lyrics** or `"No lyrics found"`, and **caches every result** (including misses) in `~/.cache/qlyrics/`.
- Parses standard `[mm:ss.xx]`, millisecond `[mm:ss.xxx]`, and multi-timestamp lines (`[00:10.00][01:20.00] chorus`), ignores metadata tags, and sorts chronologically.
- Uses a **track generation counter** so rapid skipping never lets stale lyrics or artwork overwrite the current track.
- **Click any synced lyric line** or drag the progress bar to seek immediately.
- Displays **album art** from embedded `data:image/...;base64,...` URLs (e.g. Jellyfin Desktop), `file://`, `http(s)://` (e.g. Spotify), or MPD's binary `readpicture`/`albumart` protocol.

### 2. Song Chooser (`󰍉` or `/`)
Switch seamlessly between **Spotify** and **MPD** right at the top of the page (auto-selects whichever source is currently playing):
- **MPD:** instant multi-term, case-insensitive search across title, artist, album, and file path (`listallinfo`). Clicking a song queues its **entire album** starting at that track so `prev`/`next` work naturally, and pauses any active MPRIS player.
- **Spotify:** live debounced search through a **zero-API-key Spicetify loopback bridge** (GraphQL `searchTracks` / `searchDesktop` / `searchModalResults` with `CosmosAsync` fallback). Clicking a track plays it in Spotify and pauses MPD.

### 3. Playlists Maker & Adder (`󰲸` or `p`)
- **MPD playlists** (saved natively in `~/.local/share/mpd/playlists/*.m3u`): create empty or seeded playlists, browse playlists with track counts, click to open/play at any track, add tracks from search (`+`) or the currently playing track (`+ Current`), remove individual tracks (`×`), and delete playlists (`󰆴`).
- **Spotify playlists** (via Spicetify): same full management **plus** algorithmic **Made For You / Daily Mixes** (`Daily Mix 1–6`, `Discover Weekly`, `Release Radar`, `daylist`, `On Repeat`, `Repeat Rewind`) surfaced at the top with delete and add-to-playlist safely disabled on read-only mixes.

### 4. Volume Control & 10-Band PipeWire Equalizer (`󰺢` or `e`)
- **Footer volume bar:** mute toggle (`󰕾` / `󰖀` / `󰖁`), `0–100%` slider synced live with `wpctl @DEFAULT_AUDIO_SINK@`, and percentage/`MUTE` readout.
- **10-band stereo biquad EQ:** runs on PipeWire's built-in `filter-chain.service` (no LADSPA/LV2 plugin packages required!) across `31`, `62`, `125`, `250`, `500`, `1k`, `2k`, `4k`, `8k`, `16k` Hz (`-12` to `+12 dB`).
  - Live real-time updates via `pw-cli set-param` (50 ms debounce, zero audio dropouts).
  - **On / Off bypass switch** that remembers and restores your previous default sink when disabled.
  - **6 built-in presets:** `Flat`, `Bass`, `Vocal`, `Treble`, `Rock`, `Night`.
  - Persists enabled state, gains, and previous sink in `~/.config/qlyrics/eq.json`.

### 5. Floating, Sticky & Resizable
- Borderless floating Sway window pinned across workspaces (`sticky enable`).
- Drag anywhere on the **header** to move.
- Drag the bottom-right **`◢`** resize grip (or **`$mod+right-click-drag`**) to resize (`280×260` minimum); lyric lines reflow dynamically to the window width.

---

## Architecture

```mermaid
flowchart LR
    UI["qlyrics.py (GTK3)"] --> LY["lyrics.py"]
    UI --> MPD["mpd_client.py"]
    UI --> SP["spotify_bridge.py\n127.0.0.1:47123"]
    UI --> AU["audio_ctl.py"]
    UI --> PCTL["playerctl (MPRIS)"]

    LY --> LRCLIB["LRCLIB API"]
    LY --> CACHE["~/.cache/qlyrics/"]
    MPD --> MPDD["MPD (127.0.0.1:6600)"]
    SP <-->|long-poll HTTP| EXT["Spicetify Extension\nqlyrics-bridge.js"]
    EXT --> SPOTIFY["Spotify Desktop"]
    AU --> PW["PipeWire filter-chain\n(10-band biquad EQ)"]
    AU --> WP["wpctl (volume / sink)"]
```

- **Zero external Python dependencies:** everything runs on Python's standard library + system `PyGObject` (GTK3).
- **Zero API keys or OAuth apps:** LRCLIB is public, MPD is local, and Spotify uses your existing Spicetify session over loopback.

---

## Requirements

### Core
- Linux + **Sway** (Wayland) — works on other window managers with matching floating rules
- **Python 3.10+** with **PyGObject (`python3-gi`)** and **GTK 3**
- **`playerctl`**
- A Nerd Font (e.g. `JetBrains Mono` / `DroidSansM Nerd Font`) for icons

### Optional integrations
- **MPD** listening on `127.0.0.1:6600` (for local song chooser & playlists)
- **PipeWire** with `filter-chain.service` + `wpctl` + `pw-cli` + `pw-dump` (for volume bar & 10-band EQ)
- **Spotify Desktop** with **[Spicetify](https://spicetify.app)** (for Spotify song chooser, playlists, and Daily Mixes)

---

## Installation & Setup

### 1. Clone the repository
```bash
git clone https://github.com/nzyz/qlyrics.git ~/projects/qlyrics
chmod +x ~/projects/qlyrics/qlyrics.py ~/projects/qlyrics/contrib/qlyrics
```

### 2. Install the toggle wrapper
```bash
install -Dm755 ~/projects/qlyrics/contrib/qlyrics ~/.local/bin/qlyrics
```
The wrapper tracks the running instance via `${XDG_RUNTIME_DIR:-/tmp}/qlyrics.pid` so invoking it toggles the card open/closed cleanly.

### 3. Add Sway window rules & keybind (`~/.config/sway/config`)
```text
# Floating music & synced lyrics card (qlyrics)
for_window [app_id="qlyrics"] floating enable, sticky enable, border none, move position 100 ppt 100 ppt, move left 376 px, move up 436 px
bindsym $mod+m exec ~/.local/bin/qlyrics
```
Validate and reload Sway:
```bash
sway -C && swaymsg reload
```

### 4. Hook up Waybar right-click (optional, `~/.config/waybar/config.jsonc`)
Inside your existing `"custom/media"` module:
```jsonc
"on-click-right": "~/.local/bin/qlyrics"
```

### 5. Enable the 10-band PipeWire EQ (optional)
```bash
mkdir -p ~/.config/pipewire/filter-chain.conf.d
cp ~/projects/qlyrics/contrib/10-qlyrics-eq.conf ~/.config/pipewire/filter-chain.conf.d/
systemctl --user enable --now filter-chain.service
systemctl --user restart filter-chain.service
```
Your existing default audio sink stays untouched until you flip the **EQ** switch **On** inside `qlyrics`.

### 6. Enable the Spicetify bridge (optional, for Spotify chooser & playlists)
```bash
cp ~/projects/qlyrics/contrib/qlyrics-bridge.js ~/.config/spicetify/Extensions/
spicetify config extensions qlyrics-bridge.js
spicetify apply
```
Restart Spotify once (or press **`Ctrl+Shift+R`** inside Spotify) so it loads `qlyrics-bridge.js`.

---

## Controls & Shortcuts

| Input | Action |
| --- | --- |
| `$mod+m` / Waybar right-click | Toggle `qlyrics` open / closed |
| `󰍉` button or `/` | Open / toggle **Song Chooser** (`Spotify \| MPD`) |
| `󰲸` button or `p` | Open / toggle **Playlists** (`Spotify \| MPD`) |
| `󰺢` button or `e` | Open / toggle **10-Band EQ** |
| `Enter` (in MPD search) | Play top matching track |
| `+` (on track row) | Add track to an existing or brand-new playlist |
| `+ Current` (on Playlists page) | Add the currently playing track |
| Click lyric line / drag scrub bar | Seek to position |
| Click `󰕾` / drag volume bar | Mute toggle / adjust default sink volume |
| Drag header | Move window |
| Drag `◢` grip (or `$mod+right-drag`) | Resize window (`280×260` min) |
| `Esc` | Step back (tracks → playlists → lyrics → close) |
| `q` / `×` | Close window |

---

## Files & Data Locations

### Repository layout
```text
qlyrics/
├── assets/
│   └── qlyrics-banner.svg      # Header logo banner
├── contrib/
│   ├── qlyrics                 # Toggle launcher script (-> ~/.local/bin/qlyrics)
│   ├── 10-qlyrics-eq.conf      # 10-band PipeWire filter-chain config
│   └── qlyrics-bridge.js       # Spicetify extension for Spotify integration
├── docs/superpowers/plans/     # Implementation plan
├── tests/
│   ├── test_audio_ctl.py
│   ├── test_lyrics.py
│   ├── test_mpd_client.py
│   └── test_spotify_bridge.py
├── audio_ctl.py                # wpctl volume + PipeWire biquad EQ controller
├── lyrics.py                   # LRC parser, LRCLIB fetcher/cache, artwork decoder
├── mpd_client.py               # Pure-stdlib MPD TCP client + playlist operations
├── spotify_bridge.py           # Loopback HTTP long-poll server for Spicetify
├── qlyrics.py                  # GTK3 UI & main loop
├── DESIGN.md                   # Original short design doc
└── README.md
```

### Runtime files
| Path | Purpose |
| --- | --- |
| `~/.cache/qlyrics/<sha256>.json` | Cached LRCLIB synced/plain lyrics and misses |
| `~/.config/qlyrics/eq.json` | Saved EQ enabled state, 10 band gains, and previous default sink |
| `${XDG_RUNTIME_DIR:-/tmp}/qlyrics.pid` | PID file for the toggle wrapper |
| `~/.local/share/mpd/playlists/*.m3u` | MPD playlists managed by `qlyrics` |

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

Covers LRC parsing (centiseconds, milliseconds, multi-tag lines, malformed lines), active-line lookup, time formatting, LRCLIB `/api/get` → `/api/search` fallback and caching, artwork decoding (`data:`, `file://`, `http(s)://`), MPD parsing/filtering/album-queueing/playlist helpers, `wpctl` volume parsing, PipeWire parameter clamping, and the Spotify loopback bridge round-trip.

---

## Troubleshooting

- **`Spotify bridge offline — restart Spotify once`:** Press **`Ctrl+Shift+R`** inside Spotify (or quit and reopen it) after running `spicetify apply`. Confirm the bridge is listening with `curl http://127.0.0.1:47123/health`.
- **Spotify search returns empty / error:** Ensure Spotify has finished loading and `qlyrics-bridge.js` was refreshed with `spicetify apply` + `Ctrl+Shift+R`. Spotify updates occasionally rotate internal GraphQL query schemas; `qlyrics-bridge.js` tries GraphQL (`searchTracks`, `searchDesktop`, `searchModalResults`) and falls back to `CosmosAsync` `/v1/search`.
- **Daily Mixes not showing:** They are pulled from `LibraryAPI`, `RootlistAPI`, GraphQL `home`/`madeForYou`/`browsePage`, and `"Daily Mix"` search; make sure you reloaded Spotify after updating `qlyrics-bridge.js`.
- **Missing lyrics after being offline:** Offline misses are cached in `~/.cache/qlyrics/` to avoid retrying every poll. Remove the corresponding `.json` file (or clear `~/.cache/qlyrics/`) and reopen the track.
- **No audio after toggling EQ:** Switch EQ **Off** to restore the saved default sink, or inspect active sinks with `wpctl status` and reset manually with `wpctl set-default <sink-id>`.

---

## Security & Privacy Notes

- The Spotify bridge binds strictly to loopback (`127.0.0.1:47123`) — never exposed to the LAN.
- No Spotify Developer credentials, tokens, or personal data are stored by `qlyrics`.
- Only outbound requests are to `lrclib.net` (for lyrics) and artwork URLs exposed by your active player.
