"""PipeWire volume and 10-band biquad EQ controller for qlyrics."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

EQ_NODE_NAME = "effect_input.qlyrics_eq"
EQ_STATE_PATH = Path.home() / ".config" / "qlyrics" / "eq.json"

BANDS: list[tuple[str, int]] = [
    ("31", 31),
    ("62", 62),
    ("125", 125),
    ("250", 250),
    ("500", 500),
    ("1k", 1000),
    ("2k", 2000),
    ("4k", 4000),
    ("8k", 8000),
    ("16k", 16000),
]

PRESETS: dict[str, list[float]] = {
    "Flat":   [0.0,  0.0,  0.0,  0.0,  0.0,  0.0,  0.0,  0.0,  0.0,  0.0],
    "Bass":   [6.0,  5.0,  4.0,  2.0,  0.0,  0.0,  0.0,  0.0,  0.0,  0.0],
    "Vocal":  [-2.0, -2.0, -1.0, 1.0,  3.0,  4.0,  3.0,  1.0,  0.0,  -1.0],
    "Treble": [0.0,  0.0,  0.0,  0.0,  0.0,  1.0,  2.0,  4.0,  5.0,  6.0],
    "Rock":   [4.0,  3.0,  1.0,  -1.0, -2.0, -1.0, 1.0,  3.0,  4.0,  4.0],
    "Night":  [3.0,  2.0,  1.0,  0.0,  -1.0, -1.0, 0.0,  1.0,  1.0,  0.0],
}

_VOL_RE = re.compile(r"Volume:\s*([0-9.]+)")
_ID_RE = re.compile(r"^\s*id\s+(\d+),")


def _run(cmd: list[str], timeout: float = 2.0) -> str | None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        if proc.returncode != 0:
            return None
        return proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return None


def parse_wpctl_volume(raw: str) -> tuple[float, bool] | None:
    match = _VOL_RE.search(raw or "")
    if not match:
        return None
    try:
        vol = max(0.0, min(1.5, float(match.group(1))))
    except ValueError:
        return None
    muted = "[MUTED]" in raw
    return vol, muted


def format_pw_params(gains: list[float]) -> str:
    parts = []
    for idx, gain in enumerate(gains[: len(BANDS)], start=1):
        clamped = max(-12.0, min(12.0, float(gain)))
        parts.append(f'"eq_band_{idx}:Gain" {clamped:.2f}')
    return "{ params = [ " + " ".join(parts) + " ] }"


def get_volume() -> tuple[float, bool] | None:
    out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    if not out:
        return None
    return parse_wpctl_volume(out)


def set_volume(level: float) -> None:
    clamped = max(0.0, min(1.0, float(level)))
    _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{clamped:.2f}"])


def toggle_mute() -> None:
    _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])


def find_eq_node_id() -> int | None:
    out = _run(["pw-dump"], timeout=3.0)
    if not out:
        return None
    try:
        nodes = json.loads(out)
    except ValueError:
        return None
    for obj in nodes:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = obj.get("info", {}).get("props", {})
        if props.get("node.name") == EQ_NODE_NAME:
            try:
                return int(obj["id"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def get_default_sink_id() -> int | None:
    out = _run(["wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"])
    if not out:
        return None
    first = out.splitlines()[0] if out.splitlines() else ""
    match = _ID_RE.match(first)
    return int(match.group(1)) if match else None


def load_eq_state(path: Path | None = None) -> dict:
    p = path or EQ_STATE_PATH
    default = {"enabled": False, "gains": [0.0] * len(BANDS), "prev_sink_id": None}
    if not p.exists():
        return default
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        gains = [max(-12.0, min(12.0, float(x))) for x in data.get("gains", [])]
        if len(gains) != len(BANDS):
            gains = [0.0] * len(BANDS)
        return {
            "enabled": bool(data.get("enabled", False)),
            "gains": gains,
            "prev_sink_id": data.get("prev_sink_id"),
        }
    except (OSError, ValueError, TypeError):
        return default


def save_eq_state(state: dict, path: Path | None = None) -> None:
    p = path or EQ_STATE_PATH
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        pass


def apply_gains(gains: list[float], node_id: int | None = None) -> bool:
    eq_id = node_id if node_id is not None else find_eq_node_id()
    if eq_id is None:
        return False
    pod = format_pw_params(gains)
    return _run(["pw-cli", "set-param", str(eq_id), "Props", pod]) is not None


def set_eq_enabled(enabled: bool, state: dict) -> dict:
    eq_id = find_eq_node_id()
    if eq_id is None:
        return state
    if enabled:
        cur_id = get_default_sink_id()
        if cur_id is not None and cur_id != eq_id:
            state["prev_sink_id"] = cur_id
        _run(["wpctl", "set-default", str(eq_id)])
        apply_gains(state["gains"], node_id=eq_id)
        state["enabled"] = True
    else:
        prev = state.get("prev_sink_id")
        if prev is not None and prev != eq_id:
            _run(["wpctl", "set-default", str(prev)])
        state["enabled"] = False
    save_eq_state(state)
    return state
