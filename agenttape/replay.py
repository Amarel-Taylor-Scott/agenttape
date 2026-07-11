"""Replayer: serve recorded outcomes in order, with strict or fuzzy matching."""

from __future__ import annotations

import difflib

from .core import (ERROR, VALUE, TapeFormatError, args_diff, canonical_json,
                   json_roundtrip)


class TapeDivergence(AssertionError):
    """The live run called something the tape did not record next.

    Attributes:
      seq       -- seq of the tape entry that failed to match (for a call
                   past the end of the tape: last seq + 1, or 0 if empty)
      expected  -- ``(tool, args)`` from the tape, or None if exhausted
      actual    -- ``(tool, args)`` of the live call
      diff      -- unified diff of the two canonical-JSON args ("" if the
                   args were not what differed)
    """

    def __init__(self, message, seq, expected, actual, diff=""):
        full = message if not diff else message + "\n" + diff
        super().__init__(full)
        self.seq = seq
        self.expected = expected
        self.actual = actual
        self.diff = diff


class ReplayedToolError(Exception):
    """A recorded error outcome, re-raised during replay.

    Carries the *original* exception type name (``type_name``) and message
    (``message``); the original class itself is deliberately not
    reconstructed (it may not be importable, and instantiating arbitrary
    types from a tape would be unsafe).
    """

    def __init__(self, type_name, message):
        super().__init__("%s: %s" % (type_name, message) if message
                         else type_name)
        self.type_name = type_name
        self.message = message


class Replayer:
    """Serve a tape's recorded outcomes IN ORDER, no real tools involved.

    ``Replayer(tape).wrapped()`` returns a dict of stub callables (one per
    tool name; pass an explicit iterable of names to control the set --
    default is every distinct tool on the tape). Each call, to *any* wrapped
    tool, consumes the next tape entry:

      * ``mode="strict"`` (default): the called tool name AND the canonical
        JSON of its kwargs must equal the entry's, else ``TapeDivergence``.
      * ``mode="fuzzy"``: the tool name must still match exactly, but args
        may differ up to ``difflib.SequenceMatcher`` ratio >= ``threshold``
        (default 0.9) on the canonical JSON strings. Accepted inexact
        matches are appended to ``.substitutions`` as ``(seq, ratio)``;
        below-threshold drift still raises ``TapeDivergence``.

    A matched entry's outcome is then served: ``value`` outcomes are
    returned as a fresh deep copy; ``error`` outcomes raise
    ``ReplayedToolError(type_name, message)``. A call after the last entry
    raises ``TapeDivergence`` (the tape is exhausted).

    ``.position`` is the index of the next entry to serve.
    """

    def __init__(self, tape, mode="strict", threshold=0.9):
        if mode not in ("strict", "fuzzy"):
            raise ValueError("mode must be 'strict' or 'fuzzy', got %r"
                             % (mode,))
        self.tape = tape
        self.mode = mode
        self.threshold = threshold
        self.position = 0
        self.substitutions = []

    def wrapped(self, tool_names=None):
        """Dict of same-named stub callables serving recorded outcomes."""
        if tool_names is None:
            seen = []
            for entry in self.tape:
                if entry.tool not in seen:
                    seen.append(entry.tool)
            tool_names = seen
        return {name: self._make_stub(name) for name in tool_names}

    # ------------------------------------------------------------------

    def _make_stub(self, name):
        def stub(*args, **kwargs):
            if args:
                raise TypeError(
                    "agenttape-replayed tool %r accepts keyword arguments "
                    "only (got %d positional)" % (name, len(args)))
            return self._serve(name, kwargs)

        stub.__name__ = name
        stub.__qualname__ = name
        return stub

    def _serve(self, name, kwargs):
        actual_canon = canonical_json(kwargs)
        actual_args = json_roundtrip(kwargs)

        if self.position >= len(self.tape):
            n = len(self.tape)
            seq = (self.tape[n - 1].seq + 1) if n else 0
            raise TapeDivergence(
                "tape exhausted at seq %d: live run made an extra call "
                "%s(%s) but the tape has only %d entr%s"
                % (seq, name, actual_canon, n, "y" if n == 1 else "ies"),
                seq=seq, expected=None, actual=(name, actual_args))

        entry = self.tape[self.position]
        expected_canon = canonical_json(entry.args)

        if name != entry.tool:
            raise TapeDivergence(
                "tool mismatch at seq %s: tape recorded %r, live run "
                "called %r" % (entry.seq, entry.tool, name),
                seq=entry.seq, expected=(entry.tool, entry.args),
                actual=(name, actual_args),
                diff=args_diff(entry.args, actual_args))

        if actual_canon != expected_canon:
            diff = args_diff(entry.args, actual_args)
            if self.mode == "fuzzy":
                ratio = difflib.SequenceMatcher(
                    None, expected_canon, actual_canon).ratio()
                if ratio >= self.threshold:
                    self.substitutions.append((entry.seq, ratio))
                else:
                    raise TapeDivergence(
                        "args drift too large at seq %s for tool %r: "
                        "similarity %.4f < threshold %.4f"
                        % (entry.seq, name, ratio, self.threshold),
                        seq=entry.seq, expected=(entry.tool, entry.args),
                        actual=(name, actual_args), diff=diff)
            else:
                raise TapeDivergence(
                    "args mismatch at seq %s for tool %r"
                    % (entry.seq, name),
                    seq=entry.seq, expected=(entry.tool, entry.args),
                    actual=(name, actual_args), diff=diff)

        self.position += 1
        return self._outcome_of(entry)

    @staticmethod
    def _outcome_of(entry):
        outcome = entry.outcome
        kind = outcome.get("kind") if isinstance(outcome, dict) else None
        if kind == VALUE:
            return json_roundtrip(outcome.get("value"))
        if kind == ERROR:
            raise ReplayedToolError(outcome.get("type", "Exception"),
                                    outcome.get("message", ""))
        raise TapeFormatError("seq %r: unknown outcome kind %r"
                              % (entry.seq, kind))
