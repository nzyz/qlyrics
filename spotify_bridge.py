"""Loopback-only HTTP long-poll bridge between qlyrics and Spicetify."""

from __future__ import annotations

import json
import queue
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 47123
ALLOWED_ORIGINS = frozenset({
    "https://xpui.app.spotify.com",
    "https://open.spotify.com",
})
MAX_REPLY_BYTES = 2 * 1024 * 1024


class _BridgeState:
    def __init__(self) -> None:
        self.commands: queue.Queue[dict] = queue.Queue()
        self.lock = threading.Lock()
        self.pending: dict[str, tuple[threading.Event, dict]] = {}
        self.last_poll = 0.0

    def is_connected(self) -> bool:
        import time
        return (time.monotonic() - self.last_poll) < 18.0

    def touch_poll(self) -> None:
        import time
        self.last_poll = time.monotonic()

    def call(self, action: str, payload: dict | None = None, timeout: float = 8.0) -> dict:
        req_id = uuid.uuid4().hex
        event = threading.Event()
        holder: dict = {}
        with self.lock:
            self.pending[req_id] = (event, holder)
        self.commands.put({"id": req_id, "action": action, "payload": payload or {}})
        ok = event.wait(timeout=timeout)
        with self.lock:
            self.pending.pop(req_id, None)
        if not ok:
            return {"ok": False, "error": "Spotify bridge timeout"}
        return holder.get("result", {"ok": False, "error": "Empty bridge reply"})

    def deliver(self, req_id: str, result: dict) -> bool:
        with self.lock:
            entry = self.pending.get(req_id)
            if entry is None:
                return False
            event, holder = entry
            holder["result"] = result
            event.set()
            return True


def _make_handler(state: _BridgeState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _check_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return True
            return origin in ALLOWED_ORIGINS

        def _send_cors(self) -> None:
            origin = self.headers.get("Origin")
            if origin and origin in ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def _send_json(self, code: int, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self._send_cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self) -> None:  # noqa: N802
            if not self._check_origin():
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            self._send_cors()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_origin():
                self._send_json(403, {"ok": False, "error": "Origin not allowed"})
                return
            if self.path == "/health":
                self._send_json(200, {"ok": True, "connected": state.is_connected()})
                return
            if self.path == "/poll":
                state.touch_poll()
                try:
                    cmd = state.commands.get(timeout=12.0)
                    self._send_json(200, cmd)
                except queue.Empty:
                    self._send_json(200, {"id": None})
                return
            self._send_json(404, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_origin():
                self._send_json(403, {"ok": False, "error": "Origin not allowed"})
                return
            if self.path != "/reply":
                self._send_json(404, {"ok": False, "error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0:
                    self._send_json(400, {"ok": False, "error": "Invalid Content-Length"})
                    return
                if length > MAX_REPLY_BYTES:
                    self._send_json(413, {"ok": False, "error": "Payload too large"})
                    return
                raw = self.rfile.read(length) if length > 0 else b"{}"
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json(400, {"ok": False, "error": "Invalid JSON"})
                return
            req_id = data.get("id")
            result = data.get("result")
            if not isinstance(req_id, str) or not isinstance(result, dict):
                self._send_json(400, {"ok": False, "error": "Missing id/result"})
                return
            delivered = state.deliver(req_id, result)
            self._send_json(200, {"ok": delivered})

    return Handler


class SpotifyBridge:
    """Local HTTP long-poll server letting Spicetify talk to qlyrics."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
        self.host = host
        self.port = port
        self._state = _BridgeState()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self._server is not None:
            return True
        try:
            self._server = ThreadingHTTPServer((self.host, self.port), _make_handler(self._state))
            self._server.daemon_threads = True
            self.port = self._server.server_address[1]
        except OSError:
            self._server = None
            return False
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except OSError:
                pass
            self._server = None

    def is_connected(self) -> bool:
        return self._state.is_connected()

    def _call(self, action: str, payload: dict | None = None, timeout: float = 8.0) -> dict:
        if not self.is_connected():
            return {"ok": False, "error": "Spotify bridge not connected"}
        return self._state.call(action, payload, timeout=timeout)

    def search(self, query: str) -> dict:
        return self._call("search", {"q": query})

    def play_uri(self, uri: str, context_uri: str = "") -> dict:
        return self._call("play_uri", {"uri": uri, "context_uri": context_uri})

    def list_playlists(self) -> dict:
        return self._call("list_playlists")

    def list_playlist_tracks(self, uri: str) -> dict:
        return self._call("list_playlist_tracks", {"uri": uri})

    def create_playlist(self, name: str, seed_uri: str = "") -> dict:
        return self._call("create_playlist", {"name": name, "seed_uri": seed_uri})

    def add_to_playlist(self, playlist_uri: str, track_uri: str) -> dict:
        return self._call("add_to_playlist", {"uri": playlist_uri, "track_uri": track_uri})

    def remove_from_playlist(self, playlist_uri: str, track_uri: str, uid: str = "") -> dict:
        return self._call(
            "remove_from_playlist",
            {"uri": playlist_uri, "track_uri": track_uri, "uid": uid},
        )

    def delete_playlist(self, playlist_uri: str) -> dict:
        return self._call("delete_playlist", {"uri": playlist_uri})

    def play_playlist(self, playlist_uri: str, track_uri: str = "") -> dict:
        return self._call("play_playlist", {"uri": playlist_uri, "track_uri": track_uri})

    def get_shuffle_state(self) -> dict:
        return self._call("get_shuffle_state")

    def set_shuffle_mode(self, mode: str) -> dict:
        if mode not in ("off", "shuffle", "smart"):
            return {"ok": False, "error": f"Invalid shuffle mode: {mode}"}
        return self._call("set_shuffle_mode", {"mode": mode})

    def get_queue(self) -> dict:
        return self._call("get_queue")

    def play_queue_item(self, uri: str, uid: str = "") -> dict:
        if not uri:
            return {"ok": False, "error": "Missing uri"}
        return self._call("play_queue_item", {"uri": uri, "uid": uid})

    def remove_queue_item(self, uri: str, uid: str = "") -> dict:
        if not uri:
            return {"ok": False, "error": "Missing uri"}
        return self._call("remove_queue_item", {"uri": uri, "uid": uid})
