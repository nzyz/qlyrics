"""Pure-Python lyrics parsing, LRCLIB fetching/caching, and artwork decoding."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

USER_AGENT = "qlyrics/1.0 (https://lrclib.net)"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "qlyrics"
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_ART_BYTES = 10 * 1024 * 1024

_TIMESTAMP_RE = re.compile(r"\[(\d+):(\d{2})(?:\.(\d{1,3}))?\]")
_TAG_PREFIX_RE = re.compile(r"^(?:\[[^\]]*\])+")


def parse_lrc(lrc_text: str) -> list[tuple[float, str]]:
    """Parse LRC text into chronologically sorted (seconds, lyric) tuples."""
    if not lrc_text:
        return []

    parsed: list[tuple[float, str]] = []
    for raw_line in lrc_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        timestamps = list(_TIMESTAMP_RE.finditer(line))
        if not timestamps:
            continue
        lyric = _TAG_PREFIX_RE.sub("", line).strip()
        if not lyric:
            continue
        for match in timestamps:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
            frac_raw = match.group(3)
            if frac_raw is None:
                frac = 0.0
            else:
                frac = int(frac_raw) / (10 ** len(frac_raw))
            total = minutes * 60 + seconds + frac
            parsed.append((total, lyric))

    parsed.sort(key=lambda item: item[0])
    return parsed


def find_active_line(lines: list[tuple[float, str]], position: float) -> int:
    """Return index of the latest line with timestamp <= position, or -1."""
    active = -1
    for idx, (ts, _) in enumerate(lines):
        if ts <= position:
            active = idx
        else:
            break
    return active


def format_time(seconds: float) -> str:
    """Format seconds as m:ss, clamping negatives to 0:00."""
    whole = max(0, int(seconds))
    mins, secs = divmod(whole, 60)
    return f"{mins}:{secs:02d}"


def cache_key(artist: str, title: str, album: str = "") -> str:
    raw = "\x1f".join(part.strip().lower() for part in (artist, title, album))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _http_get_json(url: str, opener: Callable) -> object | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(req, timeout=6) as resp:
        raw = resp.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise ValueError("Response too large")
        return json.loads(raw.decode("utf-8"))


def _result_from_item(item: dict) -> dict:
    synced_raw = item.get("syncedLyrics") or ""
    plain_raw = (item.get("plainLyrics") or "").strip()
    synced = parse_lrc(synced_raw)
    if synced or plain_raw:
        return {"synced": synced, "plain": plain_raw, "source": "lrclib"}
    return {"synced": [], "plain": "", "source": "none"}


def fetch_lyrics(
    artist: str,
    title: str,
    album: str = "",
    duration: float = 0.0,
    cache_dir: Path | None = None,
    opener: Callable | None = None,
) -> dict:
    """Fetch lyrics from cache or LRCLIB, returning {'synced', 'plain', 'source'}."""
    artist = (artist or "").strip()
    title = (title or "").strip()
    album = (album or "").strip()
    if not title:
        return {"synced": [], "plain": "", "source": "none"}

    cdir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
    cpath = cdir / f"{cache_key(artist, title, album)}.json"
    if cpath.exists():
        try:
            cached = json.loads(cpath.read_text(encoding="utf-8"))
            cached["synced"] = [(float(ts), str(text)) for ts, text in cached.get("synced", [])]
            return cached
        except (OSError, ValueError, TypeError):
            pass

    http_open = opener or urllib.request.urlopen
    result = {"synced": [], "plain": "", "source": "none"}

    params = {"track_name": title, "artist_name": artist}
    if album:
        params["album_name"] = album
    if duration > 0:
        params["duration"] = str(round(duration))

    try_search = False
    try:
        data = _http_get_json(f"https://lrclib.net/api/get?{urllib.parse.urlencode(params)}", http_open)
        if isinstance(data, dict):
            result = _result_from_item(data)
            if result["source"] == "none":
                try_search = True
    except urllib.error.HTTPError as err:
        if err.code == 404:
            try_search = True
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        try_search = False

    if try_search:
        query = f"{artist} {title}".strip()
        try:
            hits = _http_get_json(
                f"https://lrclib.net/api/search?{urllib.parse.urlencode({'q': query})}",
                http_open,
            )
            if isinstance(hits, list):
                best_plain = None
                for item in hits:
                    if not isinstance(item, dict):
                        continue
                    candidate = _result_from_item(item)
                    if candidate["synced"]:
                        result = candidate
                        break
                    if candidate["plain"] and best_plain is None:
                        best_plain = candidate
                else:
                    if best_plain is not None:
                        result = best_plain
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError):
            pass

    try:
        cdir.mkdir(parents=True, exist_ok=True)
        cpath.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass

    return result


def load_artwork_bytes(art_url: str, opener: Callable | None = None) -> bytes | None:
    """Decode artwork bytes from data:, file://, or http(s):// URLs."""
    url = (art_url or "").strip()
    if not url:
        return None

    if url.startswith("data:"):
        try:
            _, payload = url.split(",", 1)
            return base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error):
            return None

    if url.startswith("file://"):
        parsed = urllib.parse.urlparse(url)
        try:
            return Path(urllib.parse.unquote(parsed.path)).read_bytes()
        except OSError:
            return None

    if url.startswith(("http://", "https://")):
        http_open = opener or urllib.request.urlopen
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with http_open(req, timeout=6) as resp:
                raw = resp.read(MAX_ART_BYTES + 1)
                if len(raw) > MAX_ART_BYTES:
                    return None
                return raw
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError):
            return None

    return None
