"""Computer-Use Set-of-Mark (SoM) action-episode recorder, 0-100 analog confidence scorer, and RFC 8785 JCS chain verifier.

Records Computer-Use GUI/browser actions with Set-of-Mark element IDs, OS-14
secret redaction, continuous ``0..100`` ``step_confidence_0_100`` anchored at
``default_usable_confidence_0_100`` (70.0 in ``som_episode_grid.json``), and a
tamper-evident RFC 8785 JCS SHA-256 hash chain. Converts cleanly into a
standard ``agenttape.Tape`` so ``first_divergence``, ``Replayer``, and
``minimize`` (``ddmin``) operate directly on recorded Computer-Use episodes.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
from pathlib import Path
from typing import Any

from .core import Entry, Tape, TapeFormatError

_GRID_PATH = Path(__file__).resolve().parent / "config" / "som_episode_grid.json"

_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]+"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]+"),
    re.compile(r"\bAKIA[0-9A-Z]+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-~+/]+=*"),
)


def load_som_episode_grid(grid_override: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load declarative SoM episode grid parameters with optional overrides."""
    raw = json.loads(_GRID_PATH.read_text(encoding="utf-8"))
    params = dict(raw.get("parameters", {}))
    if grid_override:
        params.update(grid_override)
    return params


def _format_jcs_number(val: int | float) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if not math.isfinite(val):
        raise ValueError("RFC 8785 JCS forbids NaN and Infinity")
    if val == 0.0:
        return "0"
    if val.is_integer() and abs(val) < math.ldexp(1.0, 1 + 1 + 1 + 1):
        return str(int(val))
    text = repr(float(val))
    if "e" in text or "E" in text:
        mantissa, exp_str = text.lower().split("e")
        exp = int(exp_str)
        if exp >= 0:
            text = mantissa + "e+" + str(exp)
        else:
            text = mantissa + "e-" + str(-exp)
    elif text.endswith(".0"):
        text = text[:-1 - 1]
    return text


def _serialize_jcs(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _format_jcs_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_serialize_jcs(item) for item in value) + "]"
    if isinstance(value, dict):
        parts = []
        for key in sorted(str(k) for k in value.keys()):
            parts.append(
                json.dumps(key, ensure_ascii=False, separators=(",", ":"))
                + ":"
                + _serialize_jcs(value[key])
            )
        return "{" + ",".join(parts) + "}"
    raise TypeError(f"Unsupported type for RFC 8785 JCS: {type(value).__name__}")


def canonical_jcs_bytes(value: Any) -> bytes:
    """Serialize JSON-compatible ``value`` to deterministic RFC 8785 UTF-8 bytes."""
    return _serialize_jcs(value).encode("utf-8")


def jcs_sha256_hex(value: Any) -> str:
    """Compute hex SHA-256 over RFC 8785 JCS canonical bytes."""
    return hashlib.sha256(canonical_jcs_bytes(value)).hexdigest()


def _redact_value(value: Any, token: str) -> Any:
    if isinstance(value, str):
        out = value
        for rx in _SECRET_PATTERNS:
            out = rx.sub(token, out)
        return out
    if isinstance(value, list):
        return [_redact_value(v, token) for v in value]
    if isinstance(value, tuple):
        return [_redact_value(v, token) for v in value]
    if isinstance(value, dict):
        return {str(k): _redact_value(v, token) for k, v in value.items()}
    return value


class SomEpisodeRecorder:
    """Append-only RFC 8785 JCS hash-chained Computer-Use Set-of-Mark episode recorder."""

    def __init__(
        self,
        *,
        usable_floor_0_100: float | None = None,
        grid: dict[str, Any] | None = None,
    ) -> None:
        self._cfg = load_som_episode_grid(grid)
        full_scale = float(self._cfg["full_scale_0_100"])
        round_digits = int(self._cfg["round_digits"])
        default_floor = float(self._cfg["default_usable_confidence_0_100"])
        raw_floor = default_floor if usable_floor_0_100 is None else float(usable_floor_0_100)
        self.usable_floor_0_100 = round(max(0.0, min(full_scale, raw_floor)), round_digits)
        self._entries: list[dict[str, Any]] = []

    @property
    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def record_step(
        self,
        verb: str,
        som_mark_id: int | None,
        step_confidence_0_100: float,
        *,
        target_label: str = "",
        url: str = "",
        args: dict[str, Any] | None = None,
        observation: Any = None,
        handoff_state: str = "autonomous",
    ) -> dict[str, Any]:
        """Append one Set-of-Mark action step and stamp its chained JCS SHA-256 hash."""
        supported = set(self._cfg["supported_verbs"])
        if verb not in supported:
            raise ValueError(f"Unsupported SoM verb {verb!r}; expected one of {sorted(supported)}")
        if som_mark_id is not None:
            if isinstance(som_mark_id, bool) or not isinstance(som_mark_id, int) or som_mark_id < 1:
                raise ValueError(f"som_mark_id must be int >= 1 or None, got {som_mark_id!r}")

        full_scale = float(self._cfg["full_scale_0_100"])
        round_digits = int(self._cfg["round_digits"])
        redaction_token = str(self._cfg["secret_redaction_token"])

        clamped_conf = round(
            max(0.0, min(full_scale, float(step_confidence_0_100))),
            round_digits,
        )
        is_handoff = handoff_state == "human_handoff_required"
        usable_at_floor = (not is_handoff) and (clamped_conf >= self.usable_floor_0_100)
        if is_handoff:
            manifold_band = "human_handoff_required"
        elif usable_at_floor:
            manifold_band = "usable_primary"
        else:
            manifold_band = "retained_subfloor_manifold"

        seq = len(self._entries)
        prev_hash = (
            str(self._cfg["genesis_prev_hash"])
            if seq == 0
            else str(self._entries[-1]["entry_hash"])
        )

        body: dict[str, Any] = {
            "schema": str(self._cfg["schema_id"]),
            "seq": seq,
            "verb": verb,
            "som_mark_id": som_mark_id,
            "target_label": _redact_value(str(target_label), redaction_token),
            "url": _redact_value(str(url), redaction_token),
            "args": _redact_value(dict(args or {}), redaction_token),
            "observation": _redact_value(observation, redaction_token),
            "handoff_state": str(handoff_state),
            "step_confidence_0_100": clamped_conf,
            "usable_floor_0_100": self.usable_floor_0_100,
            "usable_at_floor": usable_at_floor,
            "manifold_band": manifold_band,
            "prev_hash": prev_hash,
        }
        entry_hash = "sha256:" + jcs_sha256_hex(body)
        sealed = {**body, "entry_hash": entry_hash}
        self._entries.append(sealed)
        return dict(sealed)

    def save_jsonl(self, path: str | os.PathLike[str]) -> None:
        """Persist the episode as RFC 8785 JCS JSON Lines."""
        with open(os.fspath(path), "w", encoding="utf-8", newline="\n") as fh:
            for item in self._entries:
                fh.write(canonical_jcs_bytes(item).decode("utf-8") + "\n")

    def to_tool_tape(self) -> Tape:
        """Convert the SoM episode into a standard ``agenttape.Tape`` for replay/ddmin."""
        tool_entries: list[Entry] = []
        for item in self._entries:
            tool_args = {
                "som_mark_id": item["som_mark_id"],
                "target_label": item["target_label"],
                "url": item["url"],
                "args": item["args"],
            }
            outcome_val = {
                "observation": item["observation"],
                "handoff_state": item["handoff_state"],
                "step_confidence_0_100": item["step_confidence_0_100"],
                "usable_at_floor": item["usable_at_floor"],
                "manifold_band": item["manifold_band"],
            }
            meta = {
                "prev_hash": item["prev_hash"],
                "entry_hash": item["entry_hash"],
                "usable_floor_0_100": item["usable_floor_0_100"],
            }
            tool_entries.append(
                Entry.value(item["seq"], "cu." + str(item["verb"]), tool_args, outcome_val, meta=meta)
            )
        return Tape(tool_entries)


def load_som_episode_jsonl(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Load a Set-of-Mark JSONL episode from disk."""
    rows: list[dict[str, Any]] = []
    with open(os.fspath(path), "r", encoding="utf-8") as fh:
        for lineno, raw_line in enumerate(fh, 1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except ValueError as exc:
                raise TapeFormatError(f"{path}: line {lineno}: invalid JSON: {exc}") from None
            if not isinstance(parsed, dict):
                raise TapeFormatError(f"{path}: line {lineno}: expected JSON object")
            rows.append(parsed)
    return rows


def verify_som_episode(
    entries_or_path: list[dict[str, Any]] | str | os.PathLike[str],
    *,
    usable_floor_0_100: float | None = None,
    grid: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify RFC 8785 JCS hash-chain integrity and compute 0-100 analog episode metrics."""
    cfg = load_som_episode_grid(grid)
    full_scale = float(cfg["full_scale_0_100"])
    round_digits = int(cfg["round_digits"])
    default_floor = float(cfg["default_usable_confidence_0_100"])
    floor_val = default_floor if usable_floor_0_100 is None else float(usable_floor_0_100)
    clamped_floor = round(max(0.0, min(full_scale, floor_val)), round_digits)

    if isinstance(entries_or_path, (str, os.PathLike)):
        entries = load_som_episode_jsonl(entries_or_path)
    else:
        entries = list(entries_or_path)

    problems: list[str] = []
    expected_prev = str(cfg["genesis_prev_hash"])
    confidences: list[float] = []
    usable_count = 0
    subfloor_count = 0
    handoff_count = 0

    for idx, item in enumerate(entries):
        if not isinstance(item, dict):
            problems.append(f"step {idx}: expected dict, got {type(item).__name__}")
            continue
        if item.get("seq") != idx:
            problems.append(f"step {idx}: expected seq {idx}, got {item.get('seq')!r}")
        actual_prev = str(item.get("prev_hash", ""))
        if not hmac.compare_digest(actual_prev, expected_prev):
            problems.append(f"step {idx}: prev_hash mismatch")

        claimed_hash = item.get("entry_hash")
        body = {k: v for k, v in item.items() if k != "entry_hash"}
        recomputed = "sha256:" + jcs_sha256_hex(body)
        if not isinstance(claimed_hash, str) or not hmac.compare_digest(claimed_hash, recomputed):
            problems.append(f"step {idx}: entry_hash JCS SHA-256 mismatch")
        expected_prev = claimed_hash if isinstance(claimed_hash, str) else recomputed

        raw_conf = float(item.get("step_confidence_0_100", 0.0))
        clamped_conf = round(max(0.0, min(full_scale, raw_conf)), round_digits)
        confidences.append(clamped_conf)

        if item.get("handoff_state") == "human_handoff_required":
            handoff_count += 1
        elif clamped_conf >= clamped_floor:
            usable_count += 1
        else:
            subfloor_count += 1

    if confidences:
        mean_conf = round(sum(confidences) / len(confidences), round_digits)
        min_conf = round(min(confidences), round_digits)
    else:
        mean_conf = 0.0
        min_conf = 0.0

    chain_valid = len(problems) == 0
    episode_usable = (
        chain_valid
        and len(entries) > 0
        and handoff_count == 0
        and min_conf >= clamped_floor
    )
    head_hash = expected_prev if entries else str(cfg["genesis_prev_hash"])

    summary_body: dict[str, Any] = {
        "schema": str(cfg["summary_schema_id"]),
        "step_count": len(entries),
        "usable_floor_0_100": clamped_floor,
        "mean_confidence_0_100": mean_conf,
        "min_confidence_0_100": min_conf,
        "usable_step_count": usable_count,
        "retained_subfloor_count": subfloor_count,
        "handoff_step_count": handoff_count,
        "chain_valid": chain_valid,
        "episode_usable_at_floor": episode_usable,
        "head_hash": head_hash,
        "problems": problems,
    }
    summary_sha = "sha256:" + jcs_sha256_hex(summary_body)
    return {**summary_body, "summary_sha256": summary_sha}
