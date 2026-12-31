#!/usr/bin/env python3
"""Floating, sticky, borderless GTK3 music & synced-lyrics card for Sway (MPD + MPRIS)."""

from __future__ import annotations

import signal
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from lyrics import (  # noqa: E402
    fetch_lyrics,
    find_active_line,
    format_time,
    load_artwork_bytes,
)
from audio_ctl import (  # noqa: E402
    BANDS as EQ_BANDS,
    PRESETS as EQ_PRESETS,
    apply_gains as eq_apply_gains,
    get_volume as sys_get_volume,
    load_eq_state,
    save_eq_state,
    set_eq_enabled,
    set_volume as sys_set_volume,
    toggle_mute as sys_toggle_mute,
)
from mpd_client import MPDClient, album_queue_for, filter_tracks, sanitize_playlist_name  # noqa: E402
from spotify_bridge import SpotifyBridge  # noqa: E402

CSS = b"""
window.qlyrics-window {
    background-color: #22272e;
    color: #cdd9e5;
    font-family: "JetBrains Mono", "DroidSansM Nerd Font", monospace;
    border: 1px solid #444c56;
}

.qlyrics-header {
    background-color: #2d333b;
    border-bottom: 1px solid #444c56;
    padding: 10px 12px;
}

.qlyrics-art-fallback {
    background-color: #22272e;
    border: 1px solid #444c56;
    color: #f0883e;
    font-size: 22px;
    border-radius: 6px;
}

.qlyrics-title {
    color: #cdd9e5;
    font-size: 13px;
    font-weight: 700;
}

.qlyrics-subtitle {
    color: #909dab;
    font-size: 11px;
}

.qlyrics-icon-btn {
    background: transparent;
    color: #909dab;
    border: none;
    box-shadow: none;
    padding: 2px 6px;
    min-width: 0;
    min-height: 0;
    font-size: 13px;
}

.qlyrics-icon-btn:hover {
    color: #ffa657;
}

.qlyrics-icon-btn-active {
    color: #f0883e;
}

.qlyrics-close:hover {
    color: #f47067;
}

.qlyrics-scroll {
    background-color: #22272e;
}

.qlyrics-lyrics-box {
    padding: 14px 12px;
}

.qlyrics-line {
    color: #768390;
    font-size: 12px;
    padding: 3px 4px;
}

.qlyrics-line-past {
    color: #909dab;
    font-size: 12px;
    padding: 3px 4px;
}

.qlyrics-line-active {
    color: #ffa657;
    font-size: 13px;
    font-weight: 700;
    padding: 5px 4px;
}

.qlyrics-line-btn:hover label {
    color: #cdd9e5;
}

.qlyrics-status {
    color: #909dab;
    font-size: 12px;
    padding: 24px 12px;
}

.qlyrics-plain {
    color: #cdd9e5;
    font-size: 12px;
    padding: 8px 4px;
}

.qlyrics-chooser-box {
    background-color: #22272e;
    padding: 8px 10px 6px 10px;
}

entry.qlyrics-search {
    background-color: #2d333b;
    color: #cdd9e5;
    border: 1px solid #444c56;
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 12px;
    box-shadow: none;
    caret-color: #f0883e;
}

entry.qlyrics-search:focus {
    border-color: #f0883e;
}

.qlyrics-track-row {
    padding: 6px 8px;
    border-radius: 4px;
    background-color: transparent;
}

.qlyrics-track-row:hover {
    background-color: #2d333b;
}

.qlyrics-track-title {
    color: #cdd9e5;
    font-size: 12px;
    font-weight: 600;
}

.qlyrics-track-meta {
    color: #909dab;
    font-size: 10px;
}

.qlyrics-track-dur {
    color: #768390;
    font-size: 10px;
}

.qlyrics-chooser-hint {
    color: #909dab;
    font-size: 10px;
    padding: 4px 2px 2px 2px;
}

.qlyrics-row-btn {
    background: transparent;
    color: #909dab;
    border: none;
    box-shadow: none;
    padding: 1px 6px;
    min-width: 0;
    min-height: 0;
    font-size: 12px;
}

.qlyrics-row-btn:hover {
    color: #ffa657;
}

.qlyrics-row-del:hover {
    color: #f47067;
}

.qlyrics-pl-create-btn {
    background-color: #2d333b;
    color: #f0883e;
    border: 1px solid #444c56;
    border-radius: 4px;
    padding: 4px 9px;
    min-width: 0;
    min-height: 0;
    font-size: 12px;
    box-shadow: none;
}

.qlyrics-pl-create-btn:hover {
    border-color: #f0883e;
    color: #ffa657;
}

.qlyrics-resize-grip {
    color: #768390;
    font-size: 11px;
    padding: 0 3px 0 0;
}

.qlyrics-resize-grip:hover {
    color: #f0883e;
}

.qlyrics-eq-page {
    background-color: #22272e;
    padding: 10px 10px 6px 10px;
}

.qlyrics-eq-preset {
    background-color: #2d333b;
    color: #adbac7;
    border: 1px solid #444c56;
    border-radius: 3px;
    padding: 2px 5px;
    min-width: 0;
    min-height: 0;
    font-size: 10px;
    box-shadow: none;
}

.qlyrics-eq-preset:hover {
    color: #ffa657;
    border-color: #f0883e;
}

.qlyrics-src-btn {
    background-color: #2d333b;
    color: #909dab;
    border: 1px solid #444c56;
    border-radius: 3px;
    padding: 2px 8px;
    min-width: 0;
    min-height: 0;
    font-size: 10px;
    box-shadow: none;
}

.qlyrics-src-btn-active {
    color: #22272e;
    background-color: #f0883e;
    border-color: #f0883e;
    font-weight: 700;
}

.qlyrics-eq-band-lbl {
    color: #909dab;
    font-size: 9px;
}

.qlyrics-eq-db {
    color: #ffa657;
    font-size: 9px;
}

scale.qlyrics-eq-slider trough {
    background-color: #373e47;
    min-width: 4px;
    border-radius: 2px;
}

scale.qlyrics-eq-slider highlight {
    background-color: #f0883e;
    min-width: 4px;
    border-radius: 2px;
}

scale.qlyrics-eq-slider slider {
    background-color: #ffa657;
    min-width: 10px;
    min-height: 10px;
    margin: -3px;
    border-radius: 50%;
    border: none;
    box-shadow: none;
}

scale.qlyrics-vol trough {
    background-color: #373e47;
    min-height: 3px;
    border-radius: 2px;
}

scale.qlyrics-vol highlight {
    background-color: #f0883e;
    min-height: 3px;
    border-radius: 2px;
}

scale.qlyrics-vol slider {
    background-color: #cdd9e5;
    min-width: 8px;
    min-height: 8px;
    margin: -3px;
    border-radius: 50%;
    border: none;
    box-shadow: none;
}

.qlyrics-footer {
    background-color: #2d333b;
    border-top: 1px solid #444c56;
    padding: 8px 12px 10px 12px;
}

scale.qlyrics-progress trough {
    background-color: #373e47;
    min-height: 4px;
    border-radius: 2px;
}

scale.qlyrics-progress highlight {
    background-color: #f0883e;
    min-height: 4px;
    border-radius: 2px;
}

scale.qlyrics-progress slider {
    background-color: #ffa657;
    min-width: 10px;
    min-height: 10px;
    margin: -3px;
    border-radius: 50%;
    border: none;
    box-shadow: none;
}

.qlyrics-time {
    color: #909dab;
    font-size: 10px;
}

.qlyrics-ctrl {
    background: transparent;
    color: #cdd9e5;
    border: none;
    box-shadow: none;
    padding: 2px 10px;
    min-width: 0;
    min-height: 0;
    font-size: 15px;
}

.qlyrics-ctrl:hover {
    color: #ffa657;
}

.qlyrics-ctrl-play {
    font-size: 17px;
    color: #f0883e;
}

.qlyrics-ctrl-shuffle-btn {
    padding: 2px 6px;
    font-size: 14px;
}

.qlyrics-ctrl-shuffle-off {
    color: #768390;
}

.qlyrics-ctrl-shuffle {
    color: #f0883e;
}

.qlyrics-ctrl-smart {
    color: #ffa657;
}

.qlyrics-queue-bar {
    background-color: #2d333b;
    color: #909dab;
    border: none;
    border-top: 1px solid #444c56;
    border-radius: 0;
    box-shadow: none;
    padding: 3px 12px;
    min-width: 0;
    min-height: 0;
    font-size: 10px;
}

.qlyrics-queue-bar:hover {
    color: #ffa657;
}

.qlyrics-queue-scroll {
    background-color: #22272e;
    border-top: 1px solid #373e47;
}

.qlyrics-queue-list {
    padding: 2px 0;
}

.qlyrics-queue-row {
    padding: 3px 8px 3px 12px;
}

.qlyrics-queue-row:hover {
    background-color: #2d333b;
}

.qlyrics-queue-title {
    color: #cdd9e5;
    font-size: 11px;
}

.qlyrics-queue-artist {
    color: #768390;
    font-size: 10px;
}

.qlyrics-queue-rec {
    color: #ffa657;
    font-size: 10px;
}

.qlyrics-queue-queued {
    color: #f0883e;
    font-size: 10px;
}

.qlyrics-queue-empty {
    color: #768390;
    font-size: 10px;
    padding: 12px 10px;
}
"""

SEP = "\x1f"
META_FMT = (
    "{{playerName}}" + SEP +
    "{{status}}" + SEP +
    "{{artist}}" + SEP +
    "{{title}}" + SEP +
    "{{album}}" + SEP +
    "{{mpris:length}}" + SEP +
    "{{position}}" + SEP +
    "{{mpris:artUrl}}" + SEP +
    "{{mpris:trackid}}"
)
MAX_CHOOSER_RESULTS = 150


def trackid_to_spotify_uri(track_id: str) -> str:
    tid = (track_id or "").strip().strip("'\"")
    if tid.startswith("spotify:track:"):
        return tid
    if "/com/spotify/track/" in tid:
        return "spotify:track:" + tid.split("/com/spotify/track/", 1)[1].strip("/")
    return ""


def next_shuffle_mode(current: str, source: str, player: str, can_smart: bool) -> str:
    if source == "mpris" and player == "spotify" and can_smart:
        return {"off": "shuffle", "shuffle": "smart", "smart": "off"}.get(current, "shuffle")
    return "off" if current in ("shuffle", "smart") else "shuffle"


def run_playerctl(*args: str, timeout: float = 1.5) -> str | None:
    try:
        proc = subprocess.run(
            ["playerctl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return None


def parse_mpris_state() -> dict | None:
    out = run_playerctl("metadata", "--format", META_FMT)
    if not out:
        return None
    parts = out.rstrip("\n").split(SEP, 8)
    if len(parts) != 9:
        return None
    player, status, artist, title, album, length_raw, pos_raw, art_url, track_id = parts
    try:
        duration = float(length_raw) / 1_000_000.0 if length_raw else 0.0
    except ValueError:
        duration = 0.0
    try:
        position = float(pos_raw) / 1_000_000.0 if pos_raw else 0.0
    except ValueError:
        position = 0.0
    sp_uri = trackid_to_spotify_uri(track_id)
    return {
        "player": player.strip().lower(),
        "status": status.strip(),
        "artist": artist.strip(),
        "title": title.strip(),
        "album": album.strip(),
        "duration": max(0.0, duration),
        "position": max(0.0, position),
        "art_url": art_url.strip(),
        "spotify_uri": sp_uri,
        "file": "",
        "source": "mpris",
    }


def make_square_pixbuf(raw_bytes: bytes, size: int = 64) -> GdkPixbuf.Pixbuf | None:
    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.write(raw_bytes)
        loader.close()
        pb = loader.get_pixbuf()
        if pb is None:
            return None
        w, h = pb.get_width(), pb.get_height()
        if w <= 0 or h <= 0:
            return None
        side = min(w, h)
        x = (w - side) // 2
        y = (h - side) // 2
        cropped = pb.new_subpixbuf(x, y, side, side)
        return cropped.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    except GLib.Error:
        return None


class QLyricsWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="qlyrics")
        self.set_wmclass("qlyrics", "Qlyrics")
        self.set_default_size(360, 420)
        self.set_size_request(280, 260)
        self.set_resizable(True)
        self.set_decorated(False)
        self.get_style_context().add_class("qlyrics-window")

        self._mpd = MPDClient()
        self._spotify = SpotifyBridge()
        self._spotify.start()
        self._active_source = "mpris"
        self._active_player = ""
        self._browse_source = "spotify"
        self._track_key: tuple[str, str, str, str] | None = None
        self._generation = 0
        self._synced_lines: list[tuple[float, str]] = []
        self._line_widgets: list[tuple[Gtk.EventBox, Gtk.Label, float]] = []
        self._active_idx = -1
        self._duration = 0.0
        self._seeking = False
        self._vol_dragging = False
        self._eq_state = load_eq_state()
        self._eq_apply_source: int | None = None
        self._eq_sliders: list[Gtk.Scale] = []
        self._eq_db_labels: list[Gtk.Label] = []
        self._eq_updating_ui = False
        self._page = "lyrics"
        self._current_mpd_file = ""
        self._current_spotify_uri = ""
        self._open_playlist: str | None = None
        self._open_sp_playlist: tuple[str, str] | None = None
        self._search_timer: int | None = None
        self._sp_search_gen = 0
        self._library: list[dict] | None = None
        self._library_loading = False
        self._shuffle_mode = "off"
        self._can_smart_shuffle = False
        self._shuffle_gen = 0
        self._shuffle_poll_inflight = False
        self._shuffle_poll_counter = 0
        self._shuffle_tooltip_override = ""
        self._queue_open = False
        self._queue_items: list[dict] = []
        self._queue_loaded = False
        self._queue_gen = 0
        self._queue_poll_inflight = False
        self._queue_poll_counter = 0
        self._queue_error = ""

        self._build_ui()
        self.connect("key-press-event", self._on_key_press)
        self.connect("destroy", self._on_destroy)

        self._tick()
        GLib.timeout_add(250, self._tick)

    def _build_ui(self) -> None:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)

        # Header (draggable)
        header_event = Gtk.EventBox()
        header_event.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        header_event.connect("button-press-event", self._on_header_press)
        root.pack_start(header_event, False, False, 0)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.get_style_context().add_class("qlyrics-header")
        header_event.add(header)

        self._art_stack = Gtk.Stack()
        self._art_stack.set_size_request(64, 64)
        self._art_image = Gtk.Image()
        self._art_fallback = Gtk.Label(label="󰎈")
        self._art_fallback.set_size_request(64, 64)
        self._art_fallback.get_style_context().add_class("qlyrics-art-fallback")
        self._art_stack.add_named(self._art_fallback, "fallback")
        self._art_stack.add_named(self._art_image, "image")
        self._art_stack.set_visible_child_name("fallback")
        header.pack_start(self._art_stack, False, False, 0)

        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        meta_box.set_valign(Gtk.Align.CENTER)
        header.pack_start(meta_box, True, True, 0)

        self._title_lbl = Gtk.Label(label="Nothing playing")
        self._title_lbl.set_xalign(0)
        self._title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._title_lbl.get_style_context().add_class("qlyrics-title")
        meta_box.pack_start(self._title_lbl, False, False, 0)

        self._subtitle_lbl = Gtk.Label(label="Start a player or pick a song")
        self._subtitle_lbl.set_xalign(0)
        self._subtitle_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._subtitle_lbl.get_style_context().add_class("qlyrics-subtitle")
        meta_box.pack_start(self._subtitle_lbl, False, False, 0)

        header_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        header_btns.set_valign(Gtk.Align.START)
        header.pack_end(header_btns, False, False, 0)

        self._search_btn = Gtk.Button(label="󰍉")
        self._search_btn.set_tooltip_text("Search songs (/)")
        self._search_btn.set_can_focus(False)
        self._search_btn.get_style_context().add_class("qlyrics-icon-btn")
        self._search_btn.connect("clicked", lambda *_: self._toggle_page("chooser"))
        header_btns.pack_start(self._search_btn, False, False, 0)

        self._playlists_btn = Gtk.Button(label="󰲸")
        self._playlists_btn.set_tooltip_text("Playlists (p)")
        self._playlists_btn.set_can_focus(False)
        self._playlists_btn.get_style_context().add_class("qlyrics-icon-btn")
        self._playlists_btn.connect("clicked", lambda *_: self._toggle_page("playlists"))
        header_btns.pack_start(self._playlists_btn, False, False, 0)

        self._eq_btn = Gtk.Button(label="󰺢")
        self._eq_btn.set_tooltip_text("Equalizer (e)")
        self._eq_btn.set_can_focus(False)
        self._eq_btn.get_style_context().add_class("qlyrics-icon-btn")
        self._eq_btn.connect("clicked", lambda *_: self._toggle_page("eq"))
        header_btns.pack_start(self._eq_btn, False, False, 0)

        close_btn = Gtk.Button(label="×")
        close_btn.set_tooltip_text("Close (Esc / q)")
        close_btn.set_can_focus(False)
        close_btn.get_style_context().add_class("qlyrics-icon-btn")
        close_btn.get_style_context().add_class("qlyrics-close")
        close_btn.connect("clicked", lambda *_: self.destroy())
        header_btns.pack_start(close_btn, False, False, 0)

        # Body stack: lyrics <-> MPD song chooser
        self._body_stack = Gtk.Stack()
        self._body_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        root.pack_start(self._body_stack, True, True, 0)

        # Page 1: Lyrics
        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroll.get_style_context().add_class("qlyrics-scroll")
        self._body_stack.add_named(self._scroll, "lyrics")

        self._lyrics_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._lyrics_box.get_style_context().add_class("qlyrics-lyrics-box")
        self._scroll.add(self._lyrics_box)
        self._show_status("Nothing playing")

        # Page 2: Song chooser (Spotify | MPD)
        chooser = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        chooser.get_style_context().add_class("qlyrics-chooser-box")
        self._body_stack.add_named(chooser, "chooser")

        src_row_1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        chooser.pack_start(src_row_1, False, False, 0)
        self._ch_sp_btn = Gtk.Button(label="Spotify")
        self._ch_sp_btn.set_can_focus(False)
        self._ch_sp_btn.get_style_context().add_class("qlyrics-src-btn")
        self._ch_sp_btn.connect("clicked", lambda *_: self._set_browse_source("spotify"))
        src_row_1.pack_start(self._ch_sp_btn, False, False, 0)
        self._ch_mpd_btn = Gtk.Button(label="MPD")
        self._ch_mpd_btn.set_can_focus(False)
        self._ch_mpd_btn.get_style_context().add_class("qlyrics-src-btn")
        self._ch_mpd_btn.connect("clicked", lambda *_: self._set_browse_source("mpd"))
        src_row_1.pack_start(self._ch_mpd_btn, False, False, 0)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Search songs, artists, albums…")
        self._search_entry.get_style_context().add_class("qlyrics-search")
        self._search_entry.connect("search-changed", self._on_search_changed)
        self._search_entry.connect("activate", self._on_search_activate)
        chooser.pack_start(self._search_entry, False, False, 0)

        self._chooser_hint = Gtk.Label(label="Type to search…")
        self._chooser_hint.set_xalign(0)
        self._chooser_hint.set_ellipsize(Pango.EllipsizeMode.END)
        self._chooser_hint.get_style_context().add_class("qlyrics-chooser-hint")
        chooser.pack_start(self._chooser_hint, False, False, 0)

        self._chooser_scroll = Gtk.ScrolledWindow()
        self._chooser_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._chooser_scroll.get_style_context().add_class("qlyrics-scroll")
        chooser.pack_start(self._chooser_scroll, True, True, 0)

        self._chooser_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._chooser_scroll.add(self._chooser_list)

        # Page 3: Playlists (Spotify | MPD)
        playlists_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        playlists_page.get_style_context().add_class("qlyrics-chooser-box")
        self._body_stack.add_named(playlists_page, "playlists")

        src_row_2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        playlists_page.pack_start(src_row_2, False, False, 0)
        self._pl_sp_btn = Gtk.Button(label="Spotify")
        self._pl_sp_btn.set_can_focus(False)
        self._pl_sp_btn.get_style_context().add_class("qlyrics-src-btn")
        self._pl_sp_btn.connect("clicked", lambda *_: self._set_browse_source("spotify"))
        src_row_2.pack_start(self._pl_sp_btn, False, False, 0)
        self._pl_mpd_btn = Gtk.Button(label="MPD")
        self._pl_mpd_btn.set_can_focus(False)
        self._pl_mpd_btn.get_style_context().add_class("qlyrics-src-btn")
        self._pl_mpd_btn.connect("clicked", lambda *_: self._set_browse_source("mpd"))
        src_row_2.pack_start(self._pl_mpd_btn, False, False, 0)

        pl_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        playlists_page.pack_start(pl_top, False, False, 0)

        self._pl_entry = Gtk.Entry()
        self._pl_entry.set_placeholder_text("New playlist name…")
        self._pl_entry.get_style_context().add_class("qlyrics-search")
        self._pl_entry.connect("activate", lambda *_: self._create_playlist_from_entry())
        pl_top.pack_start(self._pl_entry, True, True, 0)

        pl_add_btn = Gtk.Button(label="+")
        pl_add_btn.set_tooltip_text("Create playlist")
        pl_add_btn.set_can_focus(False)
        pl_add_btn.get_style_context().add_class("qlyrics-pl-create-btn")
        pl_add_btn.connect("clicked", lambda *_: self._create_playlist_from_entry())
        pl_top.pack_start(pl_add_btn, False, False, 0)

        self._pl_header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        playlists_page.pack_start(self._pl_header_row, False, False, 0)

        self._pl_back_btn = Gtk.Button(label="← Back")
        self._pl_back_btn.set_can_focus(False)
        self._pl_back_btn.get_style_context().add_class("qlyrics-row-btn")
        self._pl_back_btn.connect("clicked", lambda *_: self._show_playlists_list())
        self._pl_header_row.pack_start(self._pl_back_btn, False, False, 0)

        self._pl_hint = Gtk.Label(label="")
        self._pl_hint.set_xalign(0)
        self._pl_hint.set_ellipsize(Pango.EllipsizeMode.END)
        self._pl_hint.get_style_context().add_class("qlyrics-chooser-hint")
        self._pl_header_row.pack_start(self._pl_hint, True, True, 0)

        self._pl_add_cur_btn = Gtk.Button(label="+ Current")
        self._pl_add_cur_btn.set_tooltip_text("Add currently playing MPD song")
        self._pl_add_cur_btn.set_can_focus(False)
        self._pl_add_cur_btn.get_style_context().add_class("qlyrics-row-btn")
        self._pl_add_cur_btn.connect("clicked", self._on_add_current_clicked)
        self._pl_header_row.pack_end(self._pl_add_cur_btn, False, False, 0)

        pl_scroll = Gtk.ScrolledWindow()
        pl_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        pl_scroll.get_style_context().add_class("qlyrics-scroll")
        playlists_page.pack_start(pl_scroll, True, True, 0)

        self._pl_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pl_scroll.add(self._pl_list)

        # Page 4: 10-band PipeWire equalizer
        eq_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        eq_page.get_style_context().add_class("qlyrics-eq-page")
        self._body_stack.add_named(eq_page, "eq")

        eq_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        eq_page.pack_start(eq_top, False, False, 0)

        eq_title = Gtk.Label(label="10-Band EQ")
        eq_title.set_xalign(0)
        eq_title.get_style_context().add_class("qlyrics-track-title")
        eq_top.pack_start(eq_title, False, False, 0)

        self._eq_status_lbl = Gtk.Label(label="Active" if self._eq_state["enabled"] else "Bypassed")
        self._eq_status_lbl.set_xalign(0)
        self._eq_status_lbl.get_style_context().add_class("qlyrics-track-meta")
        eq_top.pack_start(self._eq_status_lbl, True, True, 0)

        self._eq_switch = Gtk.Switch()
        self._eq_switch.set_active(bool(self._eq_state["enabled"]))
        self._eq_switch.connect("state-set", self._on_eq_toggled)
        eq_top.pack_end(self._eq_switch, False, False, 0)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        eq_page.pack_start(preset_row, False, False, 0)
        for pname, pgains in EQ_PRESETS.items():
            pbtn = Gtk.Button(label=pname)
            pbtn.set_can_focus(False)
            pbtn.get_style_context().add_class("qlyrics-eq-preset")
            pbtn.connect("clicked", self._make_preset_handler(pgains))
            preset_row.pack_start(pbtn, True, True, 0)

        bands_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        eq_page.pack_start(bands_box, True, True, 0)
        for i, (label_txt, _freq) in enumerate(EQ_BANDS):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            gain = self._eq_state["gains"][i]
            db_lbl = Gtk.Label(label=f"{gain:+.0f}")
            db_lbl.get_style_context().add_class("qlyrics-eq-db")
            col.pack_start(db_lbl, False, False, 0)

            slider = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -12.0, 12.0, 0.5)
            slider.set_inverted(True)
            slider.set_draw_value(False)
            slider.set_can_focus(False)
            slider.set_value(gain)
            slider.get_style_context().add_class("qlyrics-eq-slider")
            slider.connect("value-changed", self._make_band_changed_handler(i))
            col.pack_start(slider, True, True, 0)

            f_lbl = Gtk.Label(label=label_txt)
            f_lbl.get_style_context().add_class("qlyrics-eq-band-lbl")
            col.pack_start(f_lbl, False, False, 0)

            bands_box.pack_start(col, True, True, 0)
            self._eq_sliders.append(slider)
            self._eq_db_labels.append(db_lbl)

        self._body_stack.set_visible_child_name("lyrics")

        # Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        footer.get_style_context().add_class("qlyrics-footer")
        root.pack_end(footer, False, False, 0)

        # Retractable Up Next queue drawer (immediately above footer)
        queue_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.pack_end(queue_box, False, False, 0)

        self._queue_bar = Gtk.Button(label="▸ Up Next")
        self._queue_bar.set_can_focus(False)
        self._queue_bar.get_style_context().add_class("qlyrics-queue-bar")
        bar_child = self._queue_bar.get_child()
        if isinstance(bar_child, Gtk.Label):
            bar_child.set_xalign(0)
        self._queue_bar.connect("clicked", self._toggle_queue)
        self._queue_bar.set_tooltip_text("Toggle queue (u)")
        queue_box.pack_start(self._queue_bar, False, False, 0)

        self._queue_revealer = Gtk.Revealer()
        self._queue_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self._queue_revealer.set_transition_duration(180)
        self._queue_revealer.set_reveal_child(False)
        queue_box.pack_start(self._queue_revealer, False, False, 0)

        queue_scroll = Gtk.ScrolledWindow()
        queue_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        queue_scroll.set_min_content_height(0)
        queue_scroll.set_max_content_height(145)
        queue_scroll.set_propagate_natural_height(True)
        queue_scroll.get_style_context().add_class("qlyrics-queue-scroll")
        self._queue_revealer.add(queue_scroll)

        self._queue_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._queue_list.get_style_context().add_class("qlyrics-queue-list")
        queue_scroll.add(self._queue_list)

        self._progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 0.5)
        self._progress.set_draw_value(False)
        self._progress.set_can_focus(False)
        self._progress.get_style_context().add_class("qlyrics-progress")
        self._progress.connect("button-press-event", self._on_seek_start)
        self._progress.connect("button-release-event", self._on_seek_end)
        footer.pack_start(self._progress, False, False, 0)

        controls_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        footer.pack_start(controls_row, False, False, 0)

        self._elapsed_lbl = Gtk.Label(label="0:00")
        self._elapsed_lbl.set_xalign(0)
        self._elapsed_lbl.get_style_context().add_class("qlyrics-time")
        controls_row.pack_start(self._elapsed_lbl, True, True, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        controls_row.pack_start(btns, False, False, 0)

        prev_btn = Gtk.Button(label="󰒮")
        prev_btn.set_can_focus(False)
        prev_btn.get_style_context().add_class("qlyrics-ctrl")
        prev_btn.connect("clicked", lambda *_: self._transport("previous"))
        btns.pack_start(prev_btn, False, False, 0)

        self._play_btn = Gtk.Button(label="󰐊")
        self._play_btn.set_can_focus(False)
        self._play_btn.get_style_context().add_class("qlyrics-ctrl")
        self._play_btn.get_style_context().add_class("qlyrics-ctrl-play")
        self._play_btn.connect("clicked", lambda *_: self._transport("play-pause"))
        btns.pack_start(self._play_btn, False, False, 0)

        next_btn = Gtk.Button(label="󰒭")
        next_btn.set_can_focus(False)
        next_btn.get_style_context().add_class("qlyrics-ctrl")
        next_btn.connect("clicked", lambda *_: self._transport("next"))
        btns.pack_start(next_btn, False, False, 0)

        self._shuffle_btn = Gtk.Button(label="󰒟")
        self._shuffle_btn.set_can_focus(False)
        self._shuffle_btn.get_style_context().add_class("qlyrics-ctrl")
        self._shuffle_btn.get_style_context().add_class("qlyrics-ctrl-shuffle-btn")
        self._shuffle_btn.get_style_context().add_class("qlyrics-ctrl-shuffle-off")
        self._shuffle_btn.set_tooltip_text("Shuffle: Off (click to shuffle)")
        self._shuffle_btn.connect("clicked", self._on_shuffle_clicked)
        btns.pack_start(self._shuffle_btn, False, False, 0)

        right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self._total_lbl = Gtk.Label(label="0:00")
        self._total_lbl.set_xalign(1)
        self._total_lbl.get_style_context().add_class("qlyrics-time")
        right_box.pack_start(self._total_lbl, True, True, 0)

        grip = Gtk.EventBox()
        grip.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        grip.connect("button-press-event", self._on_resize_press)
        grip.connect("realize", lambda w: w.get_window().set_cursor(
            Gdk.Cursor.new_from_name(w.get_display(), "se-resize")
        ) if w.get_window() else None)
        grip_lbl = Gtk.Label(label="◢")
        grip_lbl.set_tooltip_text("Drag to resize")
        grip_lbl.get_style_context().add_class("qlyrics-resize-grip")
        grip.add(grip_lbl)
        right_box.pack_end(grip, False, False, 0)

        controls_row.pack_end(right_box, True, True, 0)

        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        footer.pack_start(vol_row, False, False, 0)

        self._mute_btn = Gtk.Button(label="󰕾")
        self._mute_btn.set_tooltip_text("Toggle mute")
        self._mute_btn.set_can_focus(False)
        self._mute_btn.get_style_context().add_class("qlyrics-row-btn")
        self._mute_btn.connect("clicked", self._on_mute_clicked)
        vol_row.pack_start(self._mute_btn, False, False, 0)

        self._vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self._vol_scale.set_draw_value(False)
        self._vol_scale.set_can_focus(False)
        self._vol_scale.get_style_context().add_class("qlyrics-vol")
        self._vol_scale.connect("button-press-event", self._on_vol_drag_start)
        self._vol_scale.connect("button-release-event", self._on_vol_drag_end)
        self._vol_scale.connect("value-changed", self._on_vol_changed)
        vol_row.pack_start(self._vol_scale, True, True, 0)

        self._vol_lbl = Gtk.Label(label="--%")
        self._vol_lbl.set_width_chars(4)
        self._vol_lbl.set_xalign(1)
        self._vol_lbl.get_style_context().add_class("qlyrics-time")
        vol_row.pack_end(self._vol_lbl, False, False, 0)

    # --- Backend helpers ---

    def _on_destroy(self, *_args) -> None:
        self._spotify.stop()
        Gtk.main_quit()

    def _current_state(self) -> dict | None:
        mpd_state = self._mpd.get_state()
        mpris_state = parse_mpris_state()
        # Prefer whichever backend is actively Playing
        if mpris_state and mpris_state["status"] == "Playing":
            return mpris_state
        if mpd_state and mpd_state["status"] == "Playing":
            return mpd_state
        if mpris_state:
            return mpris_state
        return mpd_state

    def _transport(self, action: str) -> None:
        if self._active_source == "mpd":
            if action == "play-pause":
                self._mpd.command("pause")
            elif action == "next":
                self._mpd.command("next")
            elif action == "previous":
                self._mpd.command("previous")
        else:
            run_playerctl(action)
        GLib.idle_add(self._tick)

    def _seek(self, target: float) -> None:
        target = max(0.0, min(self._duration, target)) if self._duration > 0 else max(0.0, target)
        if self._active_source == "mpd":
            self._mpd.command(f"seekcur {target:.2f}")
        else:
            run_playerctl("position", f"{target:.2f}")

    def _update_shuffle_ui(self) -> None:
        ctx = self._shuffle_btn.get_style_context()
        for cls in ("qlyrics-ctrl-shuffle-off", "qlyrics-ctrl-shuffle", "qlyrics-ctrl-smart"):
            ctx.remove_class(cls)
        if self._shuffle_mode == "smart":
            self._shuffle_btn.set_label("󰒟󰓎")
            ctx.add_class("qlyrics-ctrl-smart")
            tip = "Smart Shuffle: On (click to turn off)"
        elif self._shuffle_mode == "shuffle":
            self._shuffle_btn.set_label("󰒟")
            ctx.add_class("qlyrics-ctrl-shuffle")
            if self._active_source == "mpris" and self._active_player == "spotify" and self._can_smart_shuffle:
                tip = "Shuffle: On (click for Smart Shuffle)"
            else:
                tip = "Shuffle: On (click to turn off)"
        else:
            self._shuffle_btn.set_label("󰒟")
            ctx.add_class("qlyrics-ctrl-shuffle-off")
            tip = "Shuffle: Off (click to shuffle)"
        if self._shuffle_tooltip_override:
            tip = self._shuffle_tooltip_override
        self._shuffle_btn.set_tooltip_text(tip)

    def _reset_shuffle_state(self) -> None:
        self._shuffle_gen += 1
        self._shuffle_mode = "off"
        self._can_smart_shuffle = False
        self._shuffle_poll_counter = 0
        self._shuffle_tooltip_override = ""
        self._update_shuffle_ui()

    def _on_shuffle_clicked(self, *_args) -> None:
        self._shuffle_gen += 1
        gen = self._shuffle_gen
        source = self._active_source
        player = self._active_player
        target = next_shuffle_mode(self._shuffle_mode, source, player, self._can_smart_shuffle)
        self._shuffle_tooltip_override = ""
        self._shuffle_mode = target
        self._update_shuffle_ui()

        def worker() -> None:
            if source == "mpd":
                ok = self._mpd.set_random(target != "off")
                if not ok:
                    GLib.idle_add(self._apply_shuffle_reply, gen, {"ok": False}, source, player)
            elif source == "mpris" and player == "spotify":
                if self._spotify.is_connected():
                    res = self._spotify.set_shuffle_mode(target)
                    GLib.idle_add(self._apply_shuffle_reply, gen, res, source, player)
                else:
                    run_playerctl("shuffle", "On" if target != "off" else "Off")
            else:
                run_playerctl("shuffle", "On" if target != "off" else "Off")

        threading.Thread(target=worker, daemon=True).start()

    def _apply_shuffle_reply(self, gen: int, res: dict, source: str, player: str = "") -> bool:
        if (
            gen != self._shuffle_gen
            or not res.get("ok")
            or (source, player) != (self._active_source, self._active_player)
        ):
            return False
        mode = res.get("mode")
        if mode in ("off", "shuffle", "smart"):
            self._shuffle_mode = mode
        if source == "mpris" and "can_smart" in res:
            self._can_smart_shuffle = bool(res.get("can_smart"))
        if res.get("fallback"):
            self._shuffle_tooltip_override = "Smart Shuffle unavailable here — using Shuffle"
        else:
            self._shuffle_tooltip_override = ""
        self._update_shuffle_ui()
        return False

    def _poll_spotify_shuffle_async(self) -> None:
        if self._shuffle_poll_inflight or not self._spotify.is_connected():
            return
        self._shuffle_poll_inflight = True
        gen = self._shuffle_gen

        def worker() -> None:
            try:
                res = self._spotify.get_shuffle_state()
                GLib.idle_add(self._on_spotify_shuffle_polled, gen, res)
            finally:
                GLib.idle_add(self._clear_shuffle_poll_flag)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_shuffle_poll_flag(self) -> bool:
        self._shuffle_poll_inflight = False
        return False

    def _on_spotify_shuffle_polled(self, gen: int, res: dict) -> bool:
        if (
            gen != self._shuffle_gen
            or not res.get("ok")
            or (self._active_source, self._active_player) != ("mpris", "spotify")
        ):
            return False
        mode = res.get("mode")
        can_smart = bool(res.get("can_smart"))
        changed = (mode in ("off", "shuffle", "smart") and mode != self._shuffle_mode) or (
            can_smart != self._can_smart_shuffle
        )
        if mode in ("off", "shuffle", "smart"):
            self._shuffle_mode = mode
        self._can_smart_shuffle = can_smart
        if changed:
            self._shuffle_tooltip_override = ""
            self._update_shuffle_ui()
        return False

    # --- Retractable queue drawer ---

    def _update_queue_bar_label(self) -> None:
        arrow = "▾" if self._queue_open else "▸"
        suffix = f" ({len(self._queue_items)})" if self._queue_loaded else ""
        self._queue_bar.set_label(f"{arrow} Up Next{suffix}")

    def _reset_queue_state(self) -> None:
        self._queue_gen += 1
        self._queue_items = []
        self._queue_loaded = False
        self._queue_poll_counter = 0
        self._queue_error = ""
        self._update_queue_bar_label()
        self._render_queue()

    def _toggle_queue(self, *_args) -> None:
        self._queue_open = not self._queue_open
        self._queue_revealer.set_reveal_child(self._queue_open)
        self._update_queue_bar_label()
        if self._queue_open:
            self._render_queue()
            self._refresh_queue_async()

    def _refresh_queue_async(self) -> None:
        if self._queue_poll_inflight:
            return
        if self._track_key is None:
            self._queue_error = "Nothing playing"
            self._queue_items = []
            self._queue_loaded = False
            self._update_queue_bar_label()
            self._render_queue()
            return
        source = self._active_source
        player = self._active_player
        if source == "mpris" and player == "spotify" and not self._spotify.is_connected():
            self._queue_error = "Spotify bridge offline"
            self._queue_items = []
            self._queue_loaded = False
            self._update_queue_bar_label()
            self._render_queue()
            return
        if source != "mpd" and not (source == "mpris" and player == "spotify"):
            self._queue_error = "Queue unavailable for this player"
            self._queue_items = []
            self._queue_loaded = False
            self._update_queue_bar_label()
            self._render_queue()
            return

        self._queue_poll_inflight = True
        gen = self._queue_gen

        def worker() -> None:
            try:
                if source == "mpd":
                    items = self._mpd.get_queue()
                    GLib.idle_add(self._on_queue_loaded, gen, source, player, items, "")
                else:
                    res = self._spotify.get_queue()
                    if res.get("ok"):
                        GLib.idle_add(self._on_queue_loaded, gen, source, player, res.get("tracks", []), "")
                    else:
                        GLib.idle_add(
                            self._on_queue_loaded,
                            gen,
                            source,
                            player,
                            [],
                            res.get("error", "Could not load queue"),
                        )
            finally:
                GLib.idle_add(self._clear_queue_poll_flag)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_queue_poll_flag(self) -> bool:
        self._queue_poll_inflight = False
        return False

    def _on_queue_loaded(
        self, gen: int, source: str, player: str, items: list[dict], error_msg: str = ""
    ) -> bool:
        if gen != self._queue_gen or (source, player) != (self._active_source, self._active_player):
            return False
        new_items = list(items)
        new_loaded = not error_msg
        changed = (
            new_items != self._queue_items
            or error_msg != self._queue_error
            or new_loaded != self._queue_loaded
        )
        self._queue_items = new_items
        self._queue_error = error_msg
        self._queue_loaded = new_loaded
        self._update_queue_bar_label()
        if changed:
            self._render_queue()
        return False

    def _render_queue(self) -> None:
        for child in self._queue_list.get_children():
            self._queue_list.remove(child)
        if self._queue_error:
            lbl = Gtk.Label(label=self._queue_error)
            lbl.set_xalign(0)
            lbl.get_style_context().add_class("qlyrics-queue-empty")
            self._queue_list.pack_start(lbl, False, False, 0)
            self._queue_list.show_all()
            return
        if not self._queue_items:
            msg = "Loading queue…" if not self._queue_loaded else "Queue empty"
            lbl = Gtk.Label(label=msg)
            lbl.set_xalign(0)
            lbl.get_style_context().add_class("qlyrics-queue-empty")
            self._queue_list.pack_start(lbl, False, False, 0)
            self._queue_list.show_all()
            return

        for item in self._queue_items:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.get_style_context().add_class("qlyrics-queue-row")

            ev = Gtk.EventBox()
            ev.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            ev.connect("button-press-event", self._make_play_queue_handler(item))

            info = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            title_lbl = Gtk.Label(label=item.get("title") or "Untitled")
            title_lbl.set_xalign(0)
            title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            title_lbl.get_style_context().add_class("qlyrics-queue-title")
            info.pack_start(title_lbl, False, True, 0)

            artist = item.get("artist") or ""
            if artist:
                art_lbl = Gtk.Label(label=f"· {artist}")
                art_lbl.set_xalign(0)
                art_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                art_lbl.get_style_context().add_class("qlyrics-queue-artist")
                info.pack_start(art_lbl, True, True, 0)

            ev.add(info)
            row.pack_start(ev, True, True, 0)

            if item.get("is_recommendation"):
                rec_lbl = Gtk.Label(label="󰓎")
                rec_lbl.set_tooltip_text("Smart Shuffle recommendation")
                rec_lbl.get_style_context().add_class("qlyrics-queue-rec")
                row.pack_start(rec_lbl, False, False, 0)
            elif item.get("is_queued"):
                q_lbl = Gtk.Label(label="󰐑")
                q_lbl.set_tooltip_text("Added to queue")
                q_lbl.get_style_context().add_class("qlyrics-queue-queued")
                row.pack_start(q_lbl, False, False, 0)

            del_btn = Gtk.Button(label="×")
            del_btn.set_tooltip_text("Remove from queue")
            del_btn.set_can_focus(False)
            del_btn.get_style_context().add_class("qlyrics-row-btn")
            del_btn.get_style_context().add_class("qlyrics-row-del")
            del_btn.connect("clicked", self._make_remove_queue_handler(item))
            row.pack_end(del_btn, False, False, 0)

            self._queue_list.pack_start(row, False, False, 0)
        self._queue_list.show_all()

    def _make_play_queue_handler(self, item: dict):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._play_queue_entry(item)
                return True
            return False
        return handler

    def _play_queue_entry(self, item: dict) -> None:
        source = self._active_source
        player = self._active_player
        self._queue_gen += 1

        def worker() -> None:
            if source == "mpd":
                self._mpd.play_queue_pos(int(item.get("pos", -1)))
            elif source == "mpris" and player == "spotify":
                self._spotify.play_queue_item(item.get("uri", ""), item.get("uid", ""))
            GLib.idle_add(self._refresh_queue_async)
            GLib.idle_add(self._tick_once)

        threading.Thread(target=worker, daemon=True).start()

    def _make_remove_queue_handler(self, item: dict):
        def handler(*_args) -> None:
            self._remove_queue_entry(item)
        return handler

    def _remove_queue_entry(self, item: dict) -> None:
        source = self._active_source
        player = self._active_player
        self._queue_gen += 1

        def worker() -> None:
            if source == "mpd":
                self._mpd.remove_queue_pos(int(item.get("pos", -1)))
            elif source == "mpris" and player == "spotify":
                self._spotify.remove_queue_item(item.get("uri", ""), item.get("uid", ""))
            GLib.idle_add(self._refresh_queue_async)

        threading.Thread(target=worker, daemon=True).start()

    # --- Page switching & song chooser ---

    def _toggle_page(self, page: str) -> None:
        if self._page == page:
            self._set_page("lyrics")
        else:
            self._set_page(page)

    def _set_browse_source(self, source: str) -> None:
        self._browse_source = source
        self._open_playlist = None
        self._open_sp_playlist = None
        self._sync_source_buttons()
        if self._page == "chooser":
            if source == "mpd":
                if self._library is None and not self._library_loading:
                    self._load_library_async()
                else:
                    self._populate_chooser(self._search_entry.get_text())
            else:
                self._refresh_spotify_search()
        elif self._page == "playlists":
            self._show_playlists_list()

    def _sync_source_buttons(self) -> None:
        sp_active = self._browse_source == "spotify"
        for btn, on in (
            (self._ch_sp_btn, sp_active),
            (self._ch_mpd_btn, not sp_active),
            (self._pl_sp_btn, sp_active),
            (self._pl_mpd_btn, not sp_active),
        ):
            ctx = btn.get_style_context()
            if on:
                ctx.add_class("qlyrics-src-btn-active")
            else:
                ctx.remove_class("qlyrics-src-btn-active")

    def _set_page(self, page: str) -> None:
        self._page = page
        search_ctx = self._search_btn.get_style_context()
        pl_ctx = self._playlists_btn.get_style_context()
        eq_ctx = self._eq_btn.get_style_context()
        search_ctx.remove_class("qlyrics-icon-btn-active")
        pl_ctx.remove_class("qlyrics-icon-btn-active")
        eq_ctx.remove_class("qlyrics-icon-btn-active")
        self._body_stack.set_visible_child_name(page)

        if page in ("chooser", "playlists"):
            if self._active_source == "mpd":
                self._browse_source = "mpd"
            elif self._active_player == "spotify":
                self._browse_source = "spotify"
            self._sync_source_buttons()

        if page == "chooser":
            search_ctx.add_class("qlyrics-icon-btn-active")
            self._search_entry.grab_focus()
            if self._browse_source == "mpd":
                if self._library is None and not self._library_loading:
                    self._load_library_async()
                else:
                    self._populate_chooser(self._search_entry.get_text())
            else:
                self._refresh_spotify_search()
        elif page == "playlists":
            pl_ctx.add_class("qlyrics-icon-btn-active")
            self._pl_entry.grab_focus()
            if self._browse_source == "mpd" and self._open_playlist:
                self._show_playlist_tracks(self._open_playlist)
            elif self._browse_source == "spotify" and self._open_sp_playlist:
                self._show_spotify_playlist_tracks(*self._open_sp_playlist)
            else:
                self._show_playlists_list()
        elif page == "eq":
            eq_ctx.add_class("qlyrics-icon-btn-active")

    def _load_library_async(self) -> None:
        self._library_loading = True
        self._chooser_hint.set_text("Loading MPD library…")

        def worker() -> None:
            tracks = self._mpd.list_tracks()
            GLib.idle_add(self._on_library_loaded, tracks)

        threading.Thread(target=worker, daemon=True).start()

    def _on_library_loaded(self, tracks: list[dict]) -> bool:
        self._library_loading = False
        self._library = tracks
        self._populate_chooser(self._search_entry.get_text())
        return False

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        if self._browse_source == "mpd":
            if self._library is not None:
                self._populate_chooser(entry.get_text())
        else:
            if self._search_timer is not None:
                GLib.source_remove(self._search_timer)
            self._search_timer = GLib.timeout_add(280, self._refresh_spotify_search)

    def _on_search_activate(self, entry: Gtk.SearchEntry) -> None:
        if self._browse_source == "mpd":
            if not self._library:
                return
            matches = filter_tracks(self._library, entry.get_text())
            if matches:
                self._play_mpd_track(matches[0])
        else:
            self._refresh_spotify_search()

    def _clear_chooser_list(self) -> None:
        for child in self._chooser_list.get_children():
            self._chooser_list.remove(child)

    def _refresh_spotify_search(self) -> bool:
        self._search_timer = None
        if self._browse_source != "spotify":
            return False
        q = self._search_entry.get_text().strip()
        if not self._spotify.is_connected():
            self._clear_chooser_list()
            self._chooser_hint.set_text("Spotify bridge offline — restart Spotify once")
            return False
        if not q:
            self._clear_chooser_list()
            self._chooser_hint.set_text("Type to search Spotify…")
            return False
        self._sp_search_gen += 1
        gen = self._sp_search_gen
        self._chooser_hint.set_text("Searching Spotify…")

        def worker() -> None:
            res = self._spotify.search(q)
            GLib.idle_add(self._render_spotify_search, gen, res)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _render_spotify_search(self, gen: int, res: dict) -> bool:
        if gen != self._sp_search_gen or self._browse_source != "spotify":
            return False
        self._clear_chooser_list()
        if not res.get("ok"):
            self._chooser_hint.set_text(res.get("error", "Spotify search failed"))
            return False
        tracks = res.get("tracks") or []
        self._chooser_hint.set_text(f"{len(tracks)} Spotify result{'s' if len(tracks) != 1 else ''}")
        for track in tracks:
            eb = Gtk.EventBox()
            eb.get_style_context().add_class("qlyrics-track-row")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            eb.add(row)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            row.pack_start(text_col, True, True, 0)
            t_lbl = Gtk.Label(label=track["title"])
            t_lbl.set_xalign(0)
            t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            t_lbl.get_style_context().add_class("qlyrics-track-title")
            text_col.pack_start(t_lbl, False, False, 0)
            meta = " · ".join(p for p in (track["artist"], track["album"]) if p)
            m_lbl = Gtk.Label(label=meta)
            m_lbl.set_xalign(0)
            m_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            m_lbl.get_style_context().add_class("qlyrics-track-meta")
            text_col.pack_start(m_lbl, False, False, 0)

            d_lbl = Gtk.Label(label=format_time(track["duration"]))
            d_lbl.set_valign(Gtk.Align.CENTER)
            d_lbl.get_style_context().add_class("qlyrics-track-dur")
            row.pack_end(d_lbl, False, False, 0)

            add_btn = Gtk.Button(label="+")
            add_btn.set_tooltip_text("Add to Spotify playlist")
            add_btn.set_can_focus(False)
            add_btn.set_valign(Gtk.Align.CENTER)
            add_btn.get_style_context().add_class("qlyrics-row-btn")
            add_btn.connect("clicked", self._make_spotify_add_menu_handler(track["uri"]))
            row.pack_end(add_btn, False, False, 0)

            eb.connect("button-press-event", self._make_spotify_play_handler(track["uri"]))
            self._chooser_list.pack_start(eb, False, False, 0)
        self._chooser_list.show_all()
        return False

    def _make_spotify_play_handler(self, uri: str):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._play_spotify_uri(uri)
                return True
            return False
        return handler

    def _play_spotify_uri(self, uri: str, context_uri: str = "") -> None:
        mpd_state = self._mpd.get_state()
        if mpd_state and mpd_state["status"] == "Playing":
            self._mpd.command("pause 1")
        self._set_page("lyrics")

        def worker() -> None:
            self._spotify.play_uri(uri, context_uri=context_uri)
            GLib.idle_add(self._tick)

        threading.Thread(target=worker, daemon=True).start()

    def _make_spotify_add_menu_handler(self, track_uri: str):
        def handler(btn: Gtk.Button) -> None:
            if not self._spotify.is_connected():
                self._chooser_hint.set_text("Spotify bridge offline — restart Spotify once")
                return

            def worker() -> None:
                res = self._spotify.list_playlists()
                GLib.idle_add(self._show_spotify_add_menu, btn, track_uri, res)

            threading.Thread(target=worker, daemon=True).start()
        return handler

    def _show_spotify_add_menu(self, btn: Gtk.Button, track_uri: str, res: dict) -> bool:
        menu = Gtk.Menu()
        playlists = [pl for pl in (res.get("playlists") or []) if not pl.get("isMix")] if res.get("ok") else []
        for pl in playlists:
            item = Gtk.MenuItem(label=pl["name"])
            item.connect("activate", self._make_sp_add_to_pl_handler(pl["uri"], pl["name"], track_uri))
            menu.append(item)
        if playlists:
            menu.append(Gtk.SeparatorMenuItem())
        new_item = Gtk.MenuItem(label="+ New Spotify playlist…")
        new_item.connect("activate", lambda *_: self._prompt_new_playlist(track_uri, source="spotify"))
        menu.append(new_item)
        menu.show_all()
        menu.popup_at_widget(btn, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)
        return False

    def _make_sp_add_to_pl_handler(self, pl_uri: str, pl_name: str, track_uri: str):
        def handler(*_args) -> None:
            def worker() -> None:
                res = self._spotify.add_to_playlist(pl_uri, track_uri)
                msg = f"Added to {pl_name}" if res.get("ok") else res.get("error", "Add failed")
                GLib.idle_add(self._set_hints, msg)
            threading.Thread(target=worker, daemon=True).start()
        return handler

    def _set_hints(self, msg: str) -> bool:
        self._chooser_hint.set_text(msg)
        self._pl_hint.set_text(msg)
        return False

    def _populate_chooser(self, query: str) -> None:
        for child in self._chooser_list.get_children():
            self._chooser_list.remove(child)
        if not self._library:
            self._chooser_hint.set_text("MPD library empty or unreachable")
            return

        matches = filter_tracks(self._library, query)
        shown = matches[:MAX_CHOOSER_RESULTS]
        if len(matches) > MAX_CHOOSER_RESULTS:
            self._chooser_hint.set_text(
                f"Showing {len(shown)} of {len(matches)} matches · type to narrow"
            )
        else:
            self._chooser_hint.set_text(f"{len(matches)} track{'s' if len(matches) != 1 else ''} in MPD")

        for track in shown:
            eb = Gtk.EventBox()
            eb.get_style_context().add_class("qlyrics-track-row")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            eb.add(row)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            row.pack_start(text_col, True, True, 0)

            t_lbl = Gtk.Label(label=track["title"])
            t_lbl.set_xalign(0)
            t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            t_lbl.get_style_context().add_class("qlyrics-track-title")
            text_col.pack_start(t_lbl, False, False, 0)

            meta = " · ".join(p for p in (track["artist"], track["album"]) if p) or track["file"]
            m_lbl = Gtk.Label(label=meta)
            m_lbl.set_xalign(0)
            m_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            m_lbl.get_style_context().add_class("qlyrics-track-meta")
            text_col.pack_start(m_lbl, False, False, 0)

            d_lbl = Gtk.Label(label=format_time(track["duration"]))
            d_lbl.set_valign(Gtk.Align.CENTER)
            d_lbl.get_style_context().add_class("qlyrics-track-dur")
            row.pack_end(d_lbl, False, False, 0)

            add_btn = Gtk.Button(label="+")
            add_btn.set_tooltip_text("Add to playlist")
            add_btn.set_can_focus(False)
            add_btn.set_valign(Gtk.Align.CENTER)
            add_btn.get_style_context().add_class("qlyrics-row-btn")
            add_btn.connect("clicked", self._make_add_menu_handler(track))
            row.pack_end(add_btn, False, False, 0)

            eb.connect("button-press-event", self._make_play_handler(track))
            self._chooser_list.pack_start(eb, False, False, 0)

        self._chooser_list.show_all()

    def _make_add_menu_handler(self, track: dict):
        def handler(btn: Gtk.Button) -> None:
            menu = Gtk.Menu()
            playlists = self._mpd.list_playlists()
            for name in playlists:
                item = Gtk.MenuItem(label=name)
                item.connect("activate", self._make_add_to_playlist_handler(name, track["file"]))
                menu.append(item)
            if playlists:
                menu.append(Gtk.SeparatorMenuItem())
            new_item = Gtk.MenuItem(label="+ New playlist…")
            new_item.connect("activate", lambda *_: self._prompt_new_playlist(track["file"]))
            menu.append(new_item)
            menu.show_all()
            menu.popup_at_widget(btn, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)
        return handler

    def _make_add_to_playlist_handler(self, name: str, file_path: str):
        def handler(*_args) -> None:
            ok = self._mpd.add_to_playlist(name, file_path)
            msg = f"Added to {name}" if ok else f"Failed to add to {name}"
            self._chooser_hint.set_text(msg)
            self._pl_hint.set_text(msg)
        return handler

    def _prompt_new_playlist(self, seed_file: str = "", source: str = "mpd") -> None:
        dlg = Gtk.Dialog(
            title="New Spotify playlist" if source == "spotify" else "New playlist",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Create", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        entry = Gtk.Entry()
        entry.set_placeholder_text("Playlist name")
        entry.set_activates_default(True)
        box.add(entry)
        dlg.show_all()
        resp = dlg.run()
        name = sanitize_playlist_name(entry.get_text())
        dlg.destroy()
        if resp == Gtk.ResponseType.OK and name:
            if source == "spotify":
                def worker() -> None:
                    res = self._spotify.create_playlist(name, seed_uri=seed_file)
                    msg = f"Created '{name}'" if res.get("ok") else res.get("error", "Create failed")
                    GLib.idle_add(self._set_hints, msg)
                    if self._page == "playlists" and self._browse_source == "spotify":
                        GLib.idle_add(self._show_playlists_list)
                threading.Thread(target=worker, daemon=True).start()
            else:
                ok = self._mpd.create_playlist(name, seed_file=seed_file)
                msg = f"Created '{name}'" if ok else f"Failed to create '{name}'"
                self._chooser_hint.set_text(msg)
                self._pl_hint.set_text(msg)
                if self._page == "playlists":
                    self._show_playlists_list()

    # --- Playlists page ---

    def _clear_pl_list(self) -> None:
        for child in self._pl_list.get_children():
            self._pl_list.remove(child)

    def _create_playlist_from_entry(self) -> None:
        name = sanitize_playlist_name(self._pl_entry.get_text())
        if not name:
            return
        self._pl_entry.set_text("")
        if self._browse_source == "spotify":
            def worker() -> None:
                res = self._spotify.create_playlist(name)
                msg = f"Created '{name}'" if res.get("ok") else res.get("error", "Create failed")
                GLib.idle_add(self._set_hints, msg)
                if res.get("ok"):
                    GLib.idle_add(self._show_playlists_list)
            threading.Thread(target=worker, daemon=True).start()
            return
        ok = self._mpd.create_playlist(name)
        if ok:
            self._show_playlists_list()
            self._pl_hint.set_text(f"Created '{name}'")
        else:
            self._pl_hint.set_text(f"Failed to create '{name}'")

    def _on_add_current_clicked(self, btn: Gtk.Button) -> None:
        if self._browse_source == "spotify":
            if not self._current_spotify_uri:
                return
            if self._open_sp_playlist:
                pl_uri, pl_name = self._open_sp_playlist
                def worker() -> None:
                    res = self._spotify.add_to_playlist(pl_uri, self._current_spotify_uri)
                    if res.get("ok"):
                        GLib.idle_add(self._show_spotify_playlist_tracks, pl_uri, pl_name)
                    else:
                        GLib.idle_add(self._set_hints, res.get("error", "Add failed"))
                threading.Thread(target=worker, daemon=True).start()
            else:
                self._make_spotify_add_menu_handler(self._current_spotify_uri)(btn)
            return
        if not self._current_mpd_file:
            return
        if self._open_playlist:
            ok = self._mpd.add_to_playlist(self._open_playlist, self._current_mpd_file)
            if ok:
                self._show_playlist_tracks(self._open_playlist)
            else:
                self._pl_hint.set_text("Failed to add current song")
        else:
            self._make_add_menu_handler({"file": self._current_mpd_file})(btn)

    def _show_playlists_list(self) -> None:
        self._open_playlist = None
        self._open_sp_playlist = None
        self._pl_back_btn.hide()
        self._clear_pl_list()

        if self._browse_source == "spotify":
            self._pl_add_cur_btn.set_visible(bool(self._current_spotify_uri))
            if not self._spotify.is_connected():
                self._pl_hint.set_text("Spotify bridge offline — restart Spotify once")
                return
            self._pl_hint.set_text("Loading Spotify playlists…")

            def worker() -> None:
                res = self._spotify.list_playlists()
                GLib.idle_add(self._render_spotify_playlists, res)

            threading.Thread(target=worker, daemon=True).start()
            return

        self._pl_add_cur_btn.set_visible(bool(self._current_mpd_file))

        names = self._mpd.list_playlists()
        self._pl_hint.set_text(
            f"{len(names)} playlist{'s' if len(names) != 1 else ''}" if names else "No playlists yet"
        )
        for name in names:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.get_style_context().add_class("qlyrics-track-row")

            eb = Gtk.EventBox()
            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            n_lbl = Gtk.Label(label=name)
            n_lbl.set_xalign(0)
            n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            n_lbl.get_style_context().add_class("qlyrics-track-title")
            info_col.pack_start(n_lbl, False, False, 0)
            count = len(self._mpd.list_playlist_tracks(name))
            c_lbl = Gtk.Label(label=f"{count} track{'s' if count != 1 else ''}")
            c_lbl.set_xalign(0)
            c_lbl.get_style_context().add_class("qlyrics-track-meta")
            info_col.pack_start(c_lbl, False, False, 0)
            eb.add(info_col)
            eb.connect("button-press-event", self._make_open_playlist_handler(name))
            row.pack_start(eb, True, True, 0)

            play_btn = Gtk.Button(label="󰐊")
            play_btn.set_tooltip_text(f"Play {name}")
            play_btn.set_can_focus(False)
            play_btn.get_style_context().add_class("qlyrics-row-btn")
            play_btn.connect("clicked", self._make_play_playlist_handler(name))
            row.pack_start(play_btn, False, False, 0)

            del_btn = Gtk.Button(label="󰆴")
            del_btn.set_tooltip_text(f"Delete {name}")
            del_btn.set_can_focus(False)
            del_btn.get_style_context().add_class("qlyrics-row-btn")
            del_btn.get_style_context().add_class("qlyrics-row-del")
            del_btn.connect("clicked", self._make_delete_playlist_handler(name))
            row.pack_start(del_btn, False, False, 0)

            self._pl_list.pack_start(row, False, False, 0)

        self._pl_list.show_all()

    def _show_playlist_tracks(self, name: str) -> None:
        self._open_playlist = name
        self._pl_back_btn.show()
        self._pl_add_cur_btn.set_visible(bool(self._current_mpd_file))
        self._clear_pl_list()

        tracks = self._mpd.list_playlist_tracks(name)
        self._pl_hint.set_text(f"{name} · {len(tracks)} track{'s' if len(tracks) != 1 else ''}")
        for idx, track in enumerate(tracks):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.get_style_context().add_class("qlyrics-track-row")

            eb = Gtk.EventBox()
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            t_lbl = Gtk.Label(label=track["title"])
            t_lbl.set_xalign(0)
            t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            t_lbl.get_style_context().add_class("qlyrics-track-title")
            col.pack_start(t_lbl, False, False, 0)
            meta = " · ".join(p for p in (track["artist"], track["album"]) if p) or track["file"]
            m_lbl = Gtk.Label(label=meta)
            m_lbl.set_xalign(0)
            m_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            m_lbl.get_style_context().add_class("qlyrics-track-meta")
            col.pack_start(m_lbl, False, False, 0)
            eb.add(col)
            eb.connect("button-press-event", self._make_play_playlist_index_handler(name, idx))
            row.pack_start(eb, True, True, 0)

            rm_btn = Gtk.Button(label="×")
            rm_btn.set_tooltip_text("Remove from playlist")
            rm_btn.set_can_focus(False)
            rm_btn.get_style_context().add_class("qlyrics-row-btn")
            rm_btn.get_style_context().add_class("qlyrics-row-del")
            rm_btn.connect("clicked", self._make_remove_track_handler(name, idx))
            row.pack_end(rm_btn, False, False, 0)

            self._pl_list.pack_start(row, False, False, 0)

        self._pl_list.show_all()

    def _render_spotify_playlists(self, res: dict) -> bool:
        if self._browse_source != "spotify" or self._open_sp_playlist is not None:
            return False
        self._clear_pl_list()
        if not res.get("ok"):
            self._pl_hint.set_text(res.get("error", "Failed to load playlists"))
            return False
        playlists = res.get("playlists") or []
        self._pl_hint.set_text(f"{len(playlists)} Spotify playlist{'s' if len(playlists) != 1 else ''}")
        for pl in playlists:
            uri, name, count = pl["uri"], pl["name"], pl.get("count", 0)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.get_style_context().add_class("qlyrics-track-row")

            eb = Gtk.EventBox()
            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            n_lbl = Gtk.Label(label=name)
            n_lbl.set_xalign(0)
            n_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            n_lbl.get_style_context().add_class("qlyrics-track-title")
            info_col.pack_start(n_lbl, False, False, 0)
            count = pl.get("count", 0)
            is_mix = bool(pl.get("isMix"))
            sub = "Made for You" if (is_mix and not count) else f"{count} track{'s' if count != 1 else ''}"
            if is_mix and count:
                sub = f"Made for You · {sub}"
            c_lbl = Gtk.Label(label=sub)
            c_lbl.set_xalign(0)
            c_lbl.get_style_context().add_class("qlyrics-track-meta")
            info_col.pack_start(c_lbl, False, False, 0)
            eb.add(info_col)
            eb.connect("button-press-event", self._make_open_sp_pl_handler(uri, name))
            row.pack_start(eb, True, True, 0)

            play_btn = Gtk.Button(label="󰐊")
            play_btn.set_tooltip_text(f"Play {name}")
            play_btn.set_can_focus(False)
            play_btn.get_style_context().add_class("qlyrics-row-btn")
            play_btn.connect("clicked", lambda *_, u=uri: self._start_spotify_playlist(u))
            row.pack_start(play_btn, False, False, 0)

            if not is_mix:
                del_btn = Gtk.Button(label="󰆴")
                del_btn.set_tooltip_text(f"Remove {name}")
                del_btn.set_can_focus(False)
                del_btn.get_style_context().add_class("qlyrics-row-btn")
                del_btn.get_style_context().add_class("qlyrics-row-del")
                del_btn.connect("clicked", lambda *_, u=uri: self._delete_spotify_playlist(u))
                row.pack_start(del_btn, False, False, 0)

            self._pl_list.pack_start(row, False, False, 0)
        self._pl_list.show_all()
        return False

    def _make_open_sp_pl_handler(self, uri: str, name: str):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._show_spotify_playlist_tracks(uri, name)
                return True
            return False
        return handler

    def _show_spotify_playlist_tracks(self, uri: str, name: str) -> None:
        self._open_sp_playlist = (uri, name)
        self._pl_back_btn.show()
        self._pl_add_cur_btn.set_visible(bool(self._current_spotify_uri))
        self._clear_pl_list()
        self._pl_hint.set_text(f"Loading {name}…")

        def worker() -> None:
            res = self._spotify.list_playlist_tracks(uri)
            GLib.idle_add(self._render_spotify_playlist_tracks, uri, name, res)

        threading.Thread(target=worker, daemon=True).start()

    def _render_spotify_playlist_tracks(self, uri: str, name: str, res: dict) -> bool:
        if self._open_sp_playlist != (uri, name):
            return False
        self._clear_pl_list()
        if not res.get("ok"):
            self._pl_hint.set_text(res.get("error", "Failed to load tracks"))
            return False
        tracks = res.get("tracks") or []
        self._pl_hint.set_text(f"{name} · {len(tracks)} track{'s' if len(tracks) != 1 else ''}")
        for track in tracks:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.get_style_context().add_class("qlyrics-track-row")

            eb = Gtk.EventBox()
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            t_lbl = Gtk.Label(label=track["title"])
            t_lbl.set_xalign(0)
            t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            t_lbl.get_style_context().add_class("qlyrics-track-title")
            col.pack_start(t_lbl, False, False, 0)
            meta = " · ".join(p for p in (track["artist"], track["album"]) if p)
            m_lbl = Gtk.Label(label=meta)
            m_lbl.set_xalign(0)
            m_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            m_lbl.get_style_context().add_class("qlyrics-track-meta")
            col.pack_start(m_lbl, False, False, 0)
            eb.add(col)
            eb.connect("button-press-event", self._make_play_sp_pl_track_handler(uri, track["uri"]))
            row.pack_start(eb, True, True, 0)

            rm_btn = Gtk.Button(label="×")
            rm_btn.set_tooltip_text("Remove from playlist")
            rm_btn.set_can_focus(False)
            rm_btn.get_style_context().add_class("qlyrics-row-btn")
            rm_btn.get_style_context().add_class("qlyrics-row-del")
            rm_btn.connect(
                "clicked",
                lambda *_, u=uri, n=name, tu=track["uri"], uid=track.get("uid", ""): self._remove_spotify_track(u, n, tu, uid),
            )
            row.pack_end(rm_btn, False, False, 0)
            self._pl_list.pack_start(row, False, False, 0)
        self._pl_list.show_all()
        return False

    def _make_play_sp_pl_track_handler(self, pl_uri: str, track_uri: str):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._start_spotify_playlist(pl_uri, track_uri)
                return True
            return False
        return handler

    def _start_spotify_playlist(self, pl_uri: str, track_uri: str = "") -> None:
        mpd_state = self._mpd.get_state()
        if mpd_state and mpd_state["status"] == "Playing":
            self._mpd.command("pause 1")
        self._set_page("lyrics")

        def worker() -> None:
            self._spotify.play_playlist(pl_uri, track_uri=track_uri)
            GLib.idle_add(self._tick)

        threading.Thread(target=worker, daemon=True).start()

    def _delete_spotify_playlist(self, pl_uri: str) -> None:
        def worker() -> None:
            self._spotify.delete_playlist(pl_uri)
            GLib.idle_add(self._show_playlists_list)
        threading.Thread(target=worker, daemon=True).start()

    def _remove_spotify_track(self, pl_uri: str, pl_name: str, track_uri: str, uid: str) -> None:
        def worker() -> None:
            self._spotify.remove_from_playlist(pl_uri, track_uri, uid)
            GLib.idle_add(self._show_spotify_playlist_tracks, pl_uri, pl_name)
        threading.Thread(target=worker, daemon=True).start()

    def _make_open_playlist_handler(self, name: str):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._show_playlist_tracks(name)
                return True
            return False
        return handler

    def _make_play_playlist_handler(self, name: str):
        def handler(*_args) -> None:
            self._start_playlist(name, 0)
        return handler

    def _make_play_playlist_index_handler(self, name: str, idx: int):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._start_playlist(name, idx)
                return True
            return False
        return handler

    def _start_playlist(self, name: str, idx: int) -> None:
        mpris = parse_mpris_state()
        if mpris and mpris["status"] == "Playing":
            run_playerctl("pause")
        self._set_page("lyrics")

        def worker() -> None:
            self._mpd.play_playlist(name, start_index=idx)
            GLib.idle_add(self._tick)

        threading.Thread(target=worker, daemon=True).start()

    def _make_delete_playlist_handler(self, name: str):
        def handler(*_args) -> None:
            self._mpd.delete_playlist(name)
            self._show_playlists_list()
        return handler

    def _make_remove_track_handler(self, name: str, idx: int):
        def handler(*_args) -> None:
            self._mpd.remove_from_playlist(name, idx)
            self._show_playlist_tracks(name)
        return handler

    def _make_play_handler(self, track: dict):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._play_mpd_track(track)
                return True
            return False
        return handler

    def _play_mpd_track(self, track: dict) -> None:
        mpris = parse_mpris_state()
        if mpris and mpris["status"] == "Playing":
            run_playerctl("pause")

        queue_files, idx = album_queue_for(self._library or [], track["file"])
        self._set_page("lyrics")

        def worker() -> None:
            self._mpd.play_track(track["file"], queue_files=queue_files, start_index=idx)
            GLib.idle_add(self._tick)

        threading.Thread(target=worker, daemon=True).start()

    # --- UI events ---

    def _on_header_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
            return True
        return False

    def _on_resize_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1:
            self.begin_resize_drag(
                Gdk.WindowEdge.SOUTH_EAST, event.button, int(event.x_root), int(event.y_root), event.time
            )
            return True
        return False

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            if self._page == "playlists" and (self._open_playlist or self._open_sp_playlist):
                self._show_playlists_list()
            elif self._page != "lyrics":
                self._set_page("lyrics")
            else:
                self.destroy()
            return True
        if self._search_entry.has_focus() or self._pl_entry.has_focus():
            return False
        if event.keyval == Gdk.KEY_slash:
            self._set_page("chooser")
            return True
        if event.keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self._toggle_page("playlists")
            return True
        if event.keyval in (Gdk.KEY_e, Gdk.KEY_E):
            self._toggle_page("eq")
            return True
        if event.keyval in (Gdk.KEY_u, Gdk.KEY_U):
            self._toggle_queue()
            return True
        if event.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.destroy()
            return True
        return False

    def _on_seek_start(self, *_args) -> bool:
        self._seeking = True
        return False

    def _on_seek_end(self, scale: Gtk.Scale, *_args) -> bool:
        self._seeking = False
        if self._duration > 0:
            self._seek(scale.get_value())
        return False

    # --- Volume & EQ ---

    def _on_mute_clicked(self, *_args) -> None:
        sys_toggle_mute()
        self._sync_volume_ui()

    def _on_vol_drag_start(self, *_args) -> bool:
        self._vol_dragging = True
        return False

    def _on_vol_drag_end(self, scale: Gtk.Scale, *_args) -> bool:
        self._vol_dragging = False
        sys_set_volume(scale.get_value() / 100.0)
        return False

    def _on_vol_changed(self, scale: Gtk.Scale) -> None:
        if not self._vol_dragging:
            return
        pct = int(round(scale.get_value()))
        self._vol_lbl.set_text(f"{pct}%")
        sys_set_volume(pct / 100.0)

    def _sync_volume_ui(self) -> None:
        if self._vol_dragging:
            return
        info = sys_get_volume()
        if info is None:
            return
        vol, muted = info
        pct = int(round(vol * 100))
        self._vol_scale.set_value(min(100, pct))
        self._vol_lbl.set_text("MUTE" if muted else f"{pct}%")
        if muted or pct == 0:
            self._mute_btn.set_label("󰖁")
        elif pct < 50:
            self._mute_btn.set_label("󰖀")
        else:
            self._mute_btn.set_label("󰕾")

    def _on_eq_toggled(self, _switch: Gtk.Switch, state: bool) -> bool:
        def worker() -> None:
            new_state = set_eq_enabled(state, dict(self._eq_state))
            GLib.idle_add(self._after_eq_toggled, new_state)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _after_eq_toggled(self, new_state: dict) -> bool:
        self._eq_state = new_state
        self._eq_status_lbl.set_text("Active" if new_state["enabled"] else "Bypassed")
        self._sync_volume_ui()
        return False

    def _make_preset_handler(self, gains: list[float]):
        def handler(*_args) -> None:
            self._eq_updating_ui = True
            try:
                for i, g in enumerate(gains):
                    self._eq_state["gains"][i] = float(g)
                    self._eq_sliders[i].set_value(float(g))
                    self._eq_db_labels[i].set_text(f"{g:+.0f}")
            finally:
                self._eq_updating_ui = False
            self._schedule_eq_apply()
        return handler

    def _make_band_changed_handler(self, idx: int):
        def handler(scale: Gtk.Scale) -> None:
            if self._eq_updating_ui:
                return
            val = round(scale.get_value() * 2.0) / 2.0
            self._eq_state["gains"][idx] = val
            self._eq_db_labels[idx].set_text(f"{val:+.0f}")
            self._schedule_eq_apply()
        return handler

    def _schedule_eq_apply(self) -> None:
        if self._eq_apply_source is not None:
            GLib.source_remove(self._eq_apply_source)
        self._eq_apply_source = GLib.timeout_add(50, self._flush_eq_gains)

    def _flush_eq_gains(self) -> bool:
        self._eq_apply_source = None
        gains = list(self._eq_state["gains"])
        state_copy = dict(self._eq_state)

        def worker() -> None:
            eq_apply_gains(gains)
            save_eq_state(state_copy)

        threading.Thread(target=worker, daemon=True).start()
        return False

    # --- Lyrics rendering ---

    def _clear_lyrics_box(self) -> None:
        for child in self._lyrics_box.get_children():
            self._lyrics_box.remove(child)
        self._line_widgets.clear()
        self._active_idx = -1

    def _show_status(self, message: str) -> None:
        self._clear_lyrics_box()
        self._synced_lines = []
        lbl = Gtk.Label(label=message)
        lbl.set_justify(Gtk.Justification.CENTER)
        lbl.set_line_wrap(True)
        lbl.get_style_context().add_class("qlyrics-status")
        self._lyrics_box.pack_start(lbl, True, True, 0)
        self._lyrics_box.show_all()

    def _render_lyrics(self, data: dict) -> None:
        self._clear_lyrics_box()
        synced = data.get("synced") or []
        plain = (data.get("plain") or "").strip()

        if synced:
            self._synced_lines = synced
            for ts, text in synced:
                eb = Gtk.EventBox()
                eb.get_style_context().add_class("qlyrics-line-btn")
                lbl = Gtk.Label(label=text)
                lbl.set_xalign(0)
                lbl.set_line_wrap(True)
                lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                lbl.get_style_context().add_class("qlyrics-line")
                eb.add(lbl)
                eb.connect("button-press-event", self._make_seek_handler(ts))
                self._lyrics_box.pack_start(eb, False, False, 0)
                self._line_widgets.append((eb, lbl, ts))
            self._lyrics_box.show_all()
            return

        if plain:
            self._synced_lines = []
            lbl = Gtk.Label(label=plain)
            lbl.set_xalign(0)
            lbl.set_line_wrap(True)
            lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_selectable(True)
            lbl.get_style_context().add_class("qlyrics-plain")
            self._lyrics_box.pack_start(lbl, False, False, 0)
            self._lyrics_box.show_all()
            return

        self._show_status("No lyrics found")

    def _make_seek_handler(self, ts: float):
        def handler(_widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
            if event.button == 1:
                self._seek(ts)
                return True
            return False
        return handler

    def _update_active_line(self, position: float) -> None:
        if not self._synced_lines or not self._line_widgets:
            return
        idx = find_active_line(self._synced_lines, position)
        if idx == self._active_idx:
            return

        self._active_idx = idx
        for i, (_eb, lbl, _ts) in enumerate(self._line_widgets):
            ctx = lbl.get_style_context()
            ctx.remove_class("qlyrics-line")
            ctx.remove_class("qlyrics-line-past")
            ctx.remove_class("qlyrics-line-active")
            text = self._synced_lines[i][1]
            if i == idx:
                ctx.add_class("qlyrics-line-active")
                lbl.set_text(f"▸ {text}")
            elif i < idx:
                ctx.add_class("qlyrics-line-past")
                lbl.set_text(text)
            else:
                ctx.add_class("qlyrics-line")
                lbl.set_text(text)

        if 0 <= idx < len(self._line_widgets):
            GLib.idle_add(self._scroll_to_line, idx)

    def _scroll_to_line(self, idx: int) -> bool:
        if idx < 0 or idx >= len(self._line_widgets):
            return False
        eb = self._line_widgets[idx][0]
        alloc = eb.get_allocation()
        vadj = self._scroll.get_vadjustment()
        page = vadj.get_page_size()
        if page > 0 and alloc.height > 0:
            target = alloc.y - (page - alloc.height) / 2.0
            target = max(0.0, min(target, vadj.get_upper() - page))
            vadj.set_value(target)
        return False

    def _start_track_fetch(self, state: dict, generation: int) -> None:
        artist = state["artist"]
        title = state["title"]
        album = state["album"]
        duration = state["duration"]
        art_url = state["art_url"]
        file_path = state["file"]
        source = state["source"]

        def worker() -> None:
            if source == "mpd" and file_path:
                art_bytes = self._mpd.get_album_art(file_path)
            else:
                art_bytes = load_artwork_bytes(art_url) if art_url else None
            GLib.idle_add(self._apply_artwork, generation, art_bytes)
            data = fetch_lyrics(artist, title, album, duration=duration)
            GLib.idle_add(self._apply_lyrics, generation, data)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_artwork(self, generation: int, art_bytes: bytes | None) -> bool:
        if generation != self._generation:
            return False
        if art_bytes:
            pb = make_square_pixbuf(art_bytes, size=64)
            if pb is not None:
                self._art_image.set_from_pixbuf(pb)
                self._art_stack.set_visible_child_name("image")
                return False
        self._art_stack.set_visible_child_name("fallback")
        return False

    def _apply_lyrics(self, generation: int, data: dict) -> bool:
        if generation != self._generation:
            return False
        self._render_lyrics(data)
        return False

    def _tick_once(self) -> bool:
        self._tick()
        return False

    def _tick(self) -> bool:
        self._sync_volume_ui()
        state = self._current_state()
        if not state or not state["title"]:
            if self._track_key is not None:
                self._track_key = None
                self._current_mpd_file = ""
                self._current_spotify_uri = ""
                self._active_player = ""
                self._generation += 1
                self._duration = 0.0
                self._title_lbl.set_text("Nothing playing")
                self._subtitle_lbl.set_text("Start a player or pick a song")
                self._art_stack.set_visible_child_name("fallback")
                self._elapsed_lbl.set_text("0:00")
                self._total_lbl.set_text("0:00")
                self._play_btn.set_label("󰐊")
                self._progress.set_range(0, 1)
                self._progress.set_value(0)
                self._reset_shuffle_state()
                self._reset_queue_state()
                if self._queue_open:
                    self._queue_error = "Nothing playing"
                    self._render_queue()
                self._show_status("Nothing playing")
            return True

        prev_identity = (self._active_source, self._active_player)
        self._active_source = state["source"]
        self._active_player = state.get("player", "")
        if (self._active_source, self._active_player) != prev_identity:
            self._reset_shuffle_state()
            self._reset_queue_state()
            if self._queue_open:
                self._refresh_queue_async()
        self._current_mpd_file = state["file"] if state["source"] == "mpd" else ""
        self._current_spotify_uri = state.get("spotify_uri", "") if state["source"] == "mpris" else ""
        status = state["status"]
        self._play_btn.set_label("󰏤" if status == "Playing" else "󰐊")

        if self._active_source == "mpd":
            mpd_mode = "shuffle" if state.get("random") else "off"
            if mpd_mode != self._shuffle_mode or self._can_smart_shuffle:
                self._shuffle_mode = mpd_mode
                self._can_smart_shuffle = False
                self._shuffle_tooltip_override = ""
                self._update_shuffle_ui()
        elif self._active_source == "mpris" and self._active_player == "spotify":
            self._shuffle_poll_counter += 1
            if self._shuffle_poll_counter >= 8:
                self._shuffle_poll_counter = 0
                self._poll_spotify_shuffle_async()

        key = (state["source"], state["artist"], state["title"], state["album"])
        if key != self._track_key:
            self._track_key = key
            self._generation += 1
            self._shuffle_poll_counter = 0
            if self._active_source == "mpris" and self._active_player == "spotify":
                self._poll_spotify_shuffle_async()
            if self._queue_open:
                self._queue_poll_counter = 0
                self._refresh_queue_async()
            self._title_lbl.set_text(state["title"])
            sub_parts = [p for p in (state["artist"], state["album"]) if p]
            if state["source"] == "mpd":
                sub_parts.append("MPD")
            elif self._active_player == "spotify":
                sub_parts.append("Spotify")
            self._subtitle_lbl.set_text(" · ".join(sub_parts) if sub_parts else "Unknown artist")
            self._art_stack.set_visible_child_name("fallback")
            self._show_status("Loading lyrics…")
            self._start_track_fetch(state, self._generation)

        if self._queue_open:
            self._queue_poll_counter += 1
            if self._queue_poll_counter >= 12:
                self._queue_poll_counter = 0
                self._refresh_queue_async()

        self._duration = state["duration"]
        pos = state["position"]
        self._elapsed_lbl.set_text(format_time(pos))
        self._total_lbl.set_text(format_time(self._duration))
        if not self._seeking:
            if self._duration > 0:
                self._progress.set_range(0, self._duration)
                self._progress.set_value(min(pos, self._duration))
            else:
                self._progress.set_range(0, 1)
                self._progress.set_value(0)

        self._update_active_line(pos)
        return True


def main() -> None:
    GLib.set_prgname("qlyrics")
    GLib.set_application_name("qlyrics")

    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    signal.signal(signal.SIGTERM, lambda *_: Gtk.main_quit())

    win = QLyricsWindow()
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
