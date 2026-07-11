"""Core data model: canonical JSON, Entry, Tape, stats.

A *tape* is an ordered list of tool-call records (Entries), stored on disk as
JSON Lines (one canonical-JSON object per line). Everything here is pure
stdlib and deterministic: no clocks, no randomness, no I/O outside
``Tape.load`` / ``Tape.save``.
"""

from __future__ import annotations

import difflib
import json
import os

VALUE = "value"
ERROR = "error"
_OUTCOME_KINDS = (VALUE, ERROR)
_REQUIRED_KEYS = ("seq", "tool", "args", "outcome")


class TapeFormatError(ValueError):
    """Raised when a tape file / JSON line cannot be parsed into Entries.

    Schema *content* problems (seq gaps, bad outcome kinds, ...) are NOT
    raised on load -- they are reported by ``Tape.validate()`` so a whole
    tape can be checked and every problem listed.
    """


def canonical_json(obj):
    """Serialize ``obj`` to compact canonical JSON (sorted keys, UTF-8 text).

    Two structurally equal JSON values always produce the same string, which
    is what recording, replay matching, and divergence detection compare.
    Raises ``TypeError``/``ValueError`` if ``obj`` is not JSON-serializable.
    """
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def _pretty_json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2)


def args_diff(expected_args, actual_args):
    """Unified diff of two args dicts, rendered as sorted pretty JSON."""
    exp = _pretty_json(expected_args).splitlines()
    act = _pretty_json(actual_args).splitlines()
    return "\n".join(difflib.unified_diff(exp, act, fromfile="expected-args",
                                          tofile="actual-args", lineterm=""))


def json_roundtrip(obj):
    """Deep-copy ``obj`` through canonical JSON.

    Freezes it against later mutation and proves it is JSON-serializable
    (raises ``TypeError``/``ValueError`` otherwise). Tuples become lists,
    exactly as they would after save + load.
    """
    return json.loads(canonical_json(obj))


class Entry:
    """One recorded tool call.

    Fields:
      seq      -- 0-based position in the recorded run (int)
      tool     -- tool name (str)
      args     -- JSON-able dict of keyword arguments
      outcome  -- ``{"kind": "value", "value": ...}`` or
                  ``{"kind": "error", "type": str, "message": str}``
      meta     -- optional JSON-able dict of caller-provided annotations
                  (e.g. a timestamp supplied by *you*; agenttape itself
                  never reads a clock)
    """

    __slots__ = ("seq", "tool", "args", "outcome", "meta")

    def __init__(self, seq, tool, args, outcome, meta=None):
        self.seq = seq
        self.tool = tool
        self.args = args
        self.outcome = outcome
        self.meta = meta

    # -- constructors -------------------------------------------------------

    @classmethod
    def value(cls, seq, tool, args, value, meta=None):
        """Entry for a call that returned ``value``."""
        return cls(seq, tool, args, {"kind": VALUE, "value": value}, meta)

    @classmethod
    def error(cls, seq, tool, args, type_name, message, meta=None):
        """Entry for a call that raised (captured as type name + message)."""
        return cls(seq, tool, args,
                   {"kind": ERROR, "type": type_name, "message": message},
                   meta)

    # -- (de)serialization --------------------------------------------------

    def to_dict(self):
        """Canonical dict form. ``meta`` is included only when not None."""
        d = {"seq": self.seq, "tool": self.tool, "args": self.args,
             "outcome": self.outcome}
        if self.meta is not None:
            d["meta"] = self.meta
        return d

    def to_json(self):
        """One canonical-JSON line (no trailing newline)."""
        return canonical_json(self.to_dict())

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict):
            raise TapeFormatError("entry must be a JSON object, got %s"
                                  % type(d).__name__)
        missing = [k for k in _REQUIRED_KEYS if k not in d]
        if missing:
            raise TapeFormatError("entry missing required key(s): %s"
                                  % ", ".join(missing))
        return cls(d["seq"], d["tool"], d["args"], d["outcome"], d.get("meta"))

    @classmethod
    def from_json(cls, line):
        try:
            d = json.loads(line)
        except ValueError as exc:
            raise TapeFormatError("invalid JSON: %s" % exc) from None
        return cls.from_dict(d)

    # -- comparison / repr --------------------------------------------------

    def __eq__(self, other):
        if not isinstance(other, Entry):
            return NotImplemented
        return self.to_dict() == other.to_dict()

    def __ne__(self, other):
        eq = self.__eq__(other)
        return eq if eq is NotImplemented else not eq

    def __repr__(self):
        kind = self.outcome.get("kind") if isinstance(self.outcome, dict) else "?"
        return "Entry(seq=%r, tool=%r, args=%r, outcome_kind=%r)" % (
            self.seq, self.tool, self.args, kind)


class Tape:
    """An ordered list of Entries with JSONL persistence.

    Slicing returns a new ``Tape`` (entries shared, list copied); integer
    indexing returns the ``Entry``.
    """

    def __init__(self, entries=None):
        self._entries = list(entries) if entries is not None else []

    # -- persistence --------------------------------------------------------

    @classmethod
    def load(cls, path):
        """Load a JSONL tape. Raises ``TapeFormatError`` (with the line
        number) on malformed lines; schema problems are left to ``validate``.
        """
        entries = []
        with open(os.fspath(path), "r", encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(Entry.from_json(line))
                except TapeFormatError as exc:
                    raise TapeFormatError("%s: line %d: %s"
                                          % (path, lineno, exc)) from None
        return cls(entries)

    def save(self, path):
        """Write the tape as JSONL (UTF-8, one canonical line per entry)."""
        with open(os.fspath(path), "w", encoding="utf-8",
                  newline="\n") as fh:
            for entry in self._entries:
                fh.write(entry.to_json() + "\n")

    # -- list-like behavior -------------------------------------------------

    def append(self, entry):
        if not isinstance(entry, Entry):
            raise TypeError("Tape.append expects an Entry, got %s"
                            % type(entry).__name__)
        self._entries.append(entry)

    def __len__(self):
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return Tape(self._entries[index])
        return self._entries[index]

    def __eq__(self, other):
        if not isinstance(other, Tape):
            return NotImplemented
        return self._entries == other._entries

    def __ne__(self, other):
        eq = self.__eq__(other)
        return eq if eq is NotImplemented else not eq

    def __repr__(self):
        return "Tape(%d entries)" % len(self._entries)

    # -- schema check -------------------------------------------------------

    def validate(self):
        """Return a list of schema problems (empty list == valid).

        Checks per entry: ``seq`` is an int and consecutive entries ascend
        by exactly 1 (the starting value is unconstrained, so contiguous
        slices stay valid); ``tool`` is a non-empty str; ``args`` is a
        JSON-serializable dict; ``outcome`` is a dict whose ``kind`` is
        ``"value"`` (with a ``value`` key) or ``"error"`` (with str ``type``
        and ``message``); ``meta`` is None or a JSON-serializable dict.

        Note: tapes produced by ``minimize()`` keep their *original* seq
        numbers for provenance, so they will (intentionally) report seq gaps.
        """
        problems = []
        prev_seq = None
        for i, e in enumerate(self._entries):
            where = "entry %d" % i

            # seq
            if isinstance(e.seq, bool) or not isinstance(e.seq, int):
                problems.append("%s: seq must be an int, got %r"
                                % (where, e.seq))
            else:
                if prev_seq is not None and e.seq != prev_seq + 1:
                    problems.append(
                        "%s: non-contiguous seq: %d follows %d "
                        "(expected %d)" % (where, e.seq, prev_seq,
                                           prev_seq + 1))
                prev_seq = e.seq

            # tool
            if not isinstance(e.tool, str) or not e.tool:
                problems.append("%s: tool must be a non-empty str, got %r"
                                % (where, e.tool))

            # args
            if not isinstance(e.args, dict):
                problems.append("%s: args must be a dict, got %s"
                                % (where, type(e.args).__name__))
            else:
                err = _serialization_problem(e.args)
                if err:
                    problems.append("%s: args not JSON-serializable: %s"
                                    % (where, err))

            # outcome
            problems.extend("%s: %s" % (where, p)
                            for p in _outcome_problems(e.outcome))

            # meta
            if e.meta is not None:
                if not isinstance(e.meta, dict):
                    problems.append("%s: meta must be a dict or None, got %s"
                                    % (where, type(e.meta).__name__))
                else:
                    err = _serialization_problem(e.meta)
                    if err:
                        problems.append("%s: meta not JSON-serializable: %s"
                                        % (where, err))
        return problems


def _serialization_problem(obj):
    try:
        canonical_json(obj)
    except (TypeError, ValueError) as exc:
        return str(exc)
    return None


def _outcome_problems(outcome):
    if not isinstance(outcome, dict):
        return ["outcome must be a dict, got %s" % type(outcome).__name__]
    kind = outcome.get("kind")
    if kind not in _OUTCOME_KINDS:
        return ["unknown outcome kind %r (expected 'value' or 'error')"
                % (kind,)]
    problems = []
    if kind == VALUE:
        if "value" not in outcome:
            problems.append("value outcome missing 'value' key")
        else:
            err = _serialization_problem(outcome["value"])
            if err:
                problems.append("outcome value not JSON-serializable: %s"
                                % err)
    else:  # error
        for key in ("type", "message"):
            if not isinstance(outcome.get(key), str):
                problems.append("error outcome %r must be a str, got %r"
                                % (key, outcome.get(key)))
    return problems


def stats(tape):
    """Summary statistics for a tape.

    Returns a dict with keys:
      n_calls       -- number of entries
      per_tool      -- {tool_name: count}, sorted by tool name
      n_errors      -- entries whose outcome kind is "error"
      n_tools       -- number of distinct tool names
      approx_bytes  -- exact size in bytes of the tape saved as JSONL
                       (sum of UTF-8 line lengths + newlines)
    """
    per_tool = {}
    n_errors = 0
    approx_bytes = 0
    for e in tape:
        per_tool[e.tool] = per_tool.get(e.tool, 0) + 1
        if isinstance(e.outcome, dict) and e.outcome.get("kind") == ERROR:
            n_errors += 1
        approx_bytes += len(e.to_json().encode("utf-8")) + 1
    return {
        "n_calls": len(tape),
        "per_tool": dict(sorted(per_tool.items())),
        "n_errors": n_errors,
        "n_tools": len(per_tool),
        "approx_bytes": approx_bytes,
    }
