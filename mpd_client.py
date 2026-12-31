"""Lightweight pure-stdlib MPD protocol client for qlyrics."""

from __future__ import annotations

import os
import socket
from pathlib import PurePosixPath


def escape_arg(value: str) -> str:
    cleaned = value.replace("\r", "").replace("\n", "").replace("\x00", "")
    return cleaned.replace("\\", "\\\\").replace('"', '\\"')


def _parse_kv(raw: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for line in raw.splitlines():
        if line == "OK" or line.startswith("ACK ") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        pairs.append((key.strip(), val.strip()))
    return pairs


def _finalize_track(entry: dict[str, str]) -> dict:
    fpath = entry.get("file", "")
    title = entry.get("Title") or PurePosixPath(fpath).stem
    artist = entry.get("Artist") or entry.get("AlbumArtist") or ""
    album = entry.get("Album") or ""
    dur_raw = entry.get("duration") or entry.get("Time") or "0"
    try:
        duration = max(0.0, float(dur_raw))
    except ValueError:
        duration = 0.0
    return {
        "file": fpath,
        "title": title,
        "artist": artist,
        "album": album,
        "duration": duration,
    }


def parse_tracks(raw: str) -> list[dict]:
    """Parse MPD `listallinfo` / `search` output into normalized track dicts."""
    tracks: list[dict] = []
    current: dict[str, str] | None = None
    for key, val in _parse_kv(raw):
        if key == "file":
            if current is not None:
                tracks.append(_finalize_track(current))
            current = {"file": val}
        elif key in ("directory", "playlist"):
            if current is not None:
                tracks.append(_finalize_track(current))
                current = None
        elif current is not None:
            current[key] = val
    if current is not None:
        tracks.append(_finalize_track(current))
    return tracks


def filter_tracks(tracks: list[dict], query: str) -> list[dict]:
    """Case-insensitive multi-term substring match across title, artist, album, and path."""
    terms = [t.lower() for t in (query or "").split() if t.strip()]
    if not terms:
        return list(tracks)
    result: list[dict] = []
    for t in tracks:
        hay = " ".join((
            t.get("title", ""),
            t.get("artist", ""),
            t.get("album", ""),
            t.get("file", ""),
        )).lower()
        if all(term in hay for term in terms):
            result.append(t)
    return result


def sanitize_playlist_name(name: str) -> str:
    """Trim whitespace and strip path separators, traversal dots, and control characters."""
    cleaned = (name or "").replace("\r", "").replace("\n", "").replace("\x00", "")
    cleaned = cleaned.replace("/", "").replace("\\", "").strip()
    if cleaned in (".", ".."):
        return ""
    return cleaned


def parse_playlists(raw: str) -> list[str]:
    """Parse MPD `listplaylists` output into sorted playlist names."""
    names = [val for key, val in _parse_kv(raw) if key == "playlist" and val]
    return sorted(names, key=str.lower)


def parse_queue(playlistinfo_raw: str, current_pos: int | None, limit: int = 50) -> list[dict]:
    """Parse MPD `playlistinfo` output into upcoming queue items preserving Pos."""
    items: list[dict] = []
    current: dict[str, str] | None = None
    idx = 0

    def flush(entry: dict[str, str], fallback_pos: int) -> None:
        if len(items) >= limit:
            return
        track = _finalize_track(entry)
        try:
            pos = int(entry["Pos"]) if "Pos" in entry else fallback_pos
        except ValueError:
            pos = fallback_pos
        if current_pos is not None and pos <= current_pos:
            return
        track["pos"] = pos
        track["is_recommendation"] = False
        track["is_queued"] = False
        items.append(track)

    for key, val in _parse_kv(playlistinfo_raw):
        if key == "file":
            if current is not None:
                flush(current, idx)
                idx += 1
            current = {"file": val}
        elif current is not None:
            current[key] = val
    if current is not None:
        flush(current, idx)
    return items


def album_queue_for(tracks: list[dict], target_file: str) -> tuple[list[str], int]:
    """Return all tracks sharing target_file's directory and the index of target_file."""
    target_dir = str(PurePosixPath(target_file).parent)
    same_dir = [t["file"] for t in tracks if str(PurePosixPath(t["file"]).parent) == target_dir]
    if target_file not in same_dir:
        return [target_file], 0
    return same_dir, same_dir.index(target_file)


def parse_state(status_raw: str, song_raw: str) -> dict | None:
    """Parse MPD `status` and `currentsong` outputs into qlyrics state dict."""
    status_map = dict(_parse_kv(status_raw))
    raw_state = status_map.get("state", "stop")
    if raw_state not in ("play", "pause"):
        return None

    song_map = dict(_parse_kv(song_raw))
    fpath = song_map.get("file", "")
    if not fpath:
        return None

    track = _finalize_track(song_map)
    try:
        position = max(0.0, float(status_map.get("elapsed") or "0"))
    except ValueError:
        position = 0.0
    try:
        duration = max(0.0, float(status_map.get("duration") or track["duration"]))
    except ValueError:
        duration = track["duration"]

    return {
        "status": "Playing" if raw_state == "play" else "Paused",
        "artist": track["artist"],
        "title": track["title"],
        "album": track["album"],
        "duration": duration,
        "position": position,
        "art_url": "",
        "file": fpath,
        "source": "mpd",
        "random": status_map.get("random") == "1",
    }


class MPDClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 6600, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def _connect(self) -> socket.socket:
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.settimeout(self.timeout)
        banner = self._recv_line(sock)
        if not banner.startswith(b"OK MPD"):
            sock.close()
            raise OSError(f"Unexpected MPD banner: {banner!r}")
        return sock

    @staticmethod
    def _recv_line(sock: socket.socket) -> bytes:
        buf = bytearray()
        while True:
            ch = sock.recv(1)
            if not ch:
                break
            buf.extend(ch)
            if ch == b"\n":
                break
        return bytes(buf)

    @staticmethod
    def _recv_until_ok(sock: socket.socket) -> bytes:
        chunks = []
        buf = bytearray()
        while True:
            data = sock.recv(65536)
            if not data:
                break
            buf.extend(data)
            if buf.endswith(b"OK\n") or b"\nACK " in buf or buf.startswith(b"ACK "):
                chunks.append(bytes(buf))
                break
        return b"".join(chunks)

    def command(self, *lines: str) -> str | None:
        try:
            with self._connect() as sock:
                payload = "\n".join(lines) + "\n"
                sock.sendall(payload.encode("utf-8"))
                return self._recv_until_ok(sock).decode("utf-8", errors="replace")
        except OSError:
            return None

    def list_tracks(self) -> list[dict]:
        raw = self.command("listallinfo")
        if not raw:
            return []
        return parse_tracks(raw)

    def get_state(self) -> dict | None:
        try:
            with self._connect() as sock:
                sock.sendall(b"status\n")
                status_raw = self._recv_until_ok(sock).decode("utf-8", errors="replace")
                sock.sendall(b"currentsong\n")
                song_raw = self._recv_until_ok(sock).decode("utf-8", errors="replace")
                return parse_state(status_raw, song_raw)
        except OSError:
            return None

    def play_track(self, file_path: str, queue_files: list[str] | None = None, start_index: int = 0) -> bool:
        files = queue_files if queue_files else [file_path]
        idx = start_index if 0 <= start_index < len(files) else 0
        cmds = ["command_list_begin", "clear"]
        for fp in files:
            cmds.append(f'add "{escape_arg(fp)}"')
        cmds.append(f"play {idx}")
        cmds.append("command_list_end")
        resp = self.command(*cmds)
        return resp is not None and not resp.startswith("ACK ")

    def set_random(self, enabled: bool) -> bool:
        resp = self.command(f"random {1 if enabled else 0}")
        return resp is not None and not resp.startswith("ACK ")

    def get_queue(self) -> list[dict]:
        try:
            with self._connect() as sock:
                sock.sendall(b"status\n")
                status_raw = self._recv_until_ok(sock).decode("utf-8", errors="replace")
                status_map = dict(_parse_kv(status_raw))
                song_raw = status_map.get("song")
                try:
                    current_pos = int(song_raw) if song_raw is not None else None
                except ValueError:
                    current_pos = None
                if current_pos is not None:
                    cmd = f"playlistinfo {current_pos + 1}:{current_pos + 51}\n".encode("utf-8")
                else:
                    cmd = b"playlistinfo 0:50\n"
                sock.sendall(cmd)
                pl_raw = self._recv_until_ok(sock).decode("utf-8", errors="replace")
                if pl_raw.startswith("ACK "):
                    return []
                return parse_queue(pl_raw, current_pos)
        except OSError:
            return []

    def play_queue_pos(self, pos: int) -> bool:
        if pos < 0:
            return False
        resp = self.command(f"play {pos}")
        return resp is not None and not resp.startswith("ACK ")

    def remove_queue_pos(self, pos: int) -> bool:
        if pos < 0:
            return False
        resp = self.command(f"delete {pos}")
        return resp is not None and not resp.startswith("ACK ")

    def list_playlists(self) -> list[str]:
        raw = self.command("listplaylists")
        if not raw:
            return []
        return parse_playlists(raw)

    def list_playlist_tracks(self, name: str) -> list[dict]:
        clean = sanitize_playlist_name(name)
        if not clean:
            return []
        raw = self.command(f'listplaylistinfo "{escape_arg(clean)}"')
        if not raw or raw.startswith("ACK "):
            return []
        return parse_tracks(raw)

    def add_to_playlist(self, name: str, file_path: str) -> bool:
        clean = sanitize_playlist_name(name)
        if not clean or not file_path:
            return False
        resp = self.command(f'playlistadd "{escape_arg(clean)}" "{escape_arg(file_path)}"')
        return resp is not None and not resp.startswith("ACK ")

    def remove_from_playlist(self, name: str, position: int) -> bool:
        clean = sanitize_playlist_name(name)
        if not clean or position < 0:
            return False
        resp = self.command(f'playlistdelete "{escape_arg(clean)}" {position}')
        return resp is not None and not resp.startswith("ACK ")

    def create_playlist(self, name: str, seed_file: str = "") -> bool:
        clean = sanitize_playlist_name(name)
        if not clean:
            return False
        if seed_file:
            return self.add_to_playlist(clean, seed_file)
        # MPD has no empty-create command: seed with the first track, then clear.
        if clean in self.list_playlists():
            return True
        tracks = self.list_tracks()
        if not tracks:
            return False
        escaped = escape_arg(clean)
        resp = self.command(
            f'playlistadd "{escaped}" "{escape_arg(tracks[0]["file"])}"',
        )
        if resp is None or resp.startswith("ACK "):
            return False
        cleared = self.command(f'playlistclear "{escaped}"')
        return cleared is not None and not cleared.startswith("ACK ")

    def delete_playlist(self, name: str) -> bool:
        clean = sanitize_playlist_name(name)
        if not clean:
            return False
        resp = self.command(f'rm "{escape_arg(clean)}"')
        return resp is not None and not resp.startswith("ACK ")

    def play_playlist(self, name: str, start_index: int = 0) -> bool:
        clean = sanitize_playlist_name(name)
        if not clean:
            return False
        idx = max(0, start_index)
        resp = self.command(
            "command_list_begin",
            "clear",
            f'load "{escape_arg(clean)}"',
            f"play {idx}",
            "command_list_end",
        )
        return resp is not None and not resp.startswith("ACK ")

    def get_album_art(self, file_path: str) -> bytes | None:
        """Fetch embedded or folder artwork via MPD readpicture/albumart."""
        escaped = escape_arg(file_path)
        for cmd in ("readpicture", "albumart"):
            data = self._fetch_binary(cmd, escaped)
            if data:
                return data
        return None

    def _fetch_binary(self, cmd: str, escaped_path: str) -> bytes | None:
        try:
            with self._connect() as sock:
                out = bytearray()
                offset = 0
                total_size = None
                while True:
                    sock.sendall(f'{cmd} "{escaped_path}" {offset}\n'.encode("utf-8"))
                    headers: dict[str, str] = {}
                    while True:
                        line = self._recv_line(sock).decode("utf-8", errors="replace").strip()
                        if not line or line == "OK" or line.startswith("ACK "):
                            if line.startswith("ACK ") or line == "OK":
                                return bytes(out) if out else None
                            break
                        if ":" not in line:
                            continue
                        k, v = line.split(":", 1)
                        k, v = k.strip(), v.strip()
                        headers[k] = v
                        if k == "binary":
                            bin_len = int(v)
                            remaining = bin_len
                            chunk = bytearray()
                            while remaining > 0:
                                part = sock.recv(min(65536, remaining))
                                if not part:
                                    return None
                                chunk.extend(part)
                                remaining -= len(part)
                            out.extend(chunk)
                            # Trailing newline + OK\n
                            self._recv_until_ok(sock)
                            total_size = int(headers.get("size", bin_len))
                            offset = len(out)
                            if offset >= total_size or bin_len == 0:
                                return bytes(out) if out else None
                            break
                    else:
                        return None
                    if total_size is None and "binary" not in headers:
                        return None
        except (OSError, ValueError):
            return None
