"""first_divergence: earliest position where two tapes disagree."""

from __future__ import annotations

from .core import args_diff, canonical_json

REASONS = ("tool", "args", "outcome", "length")


class Divergence:
    """Where and why two tapes first differ.

    Attributes:
      seq      -- 0-based position of the first difference (equals the
                  entries' own ``seq`` for well-formed recorded tapes)
      reason   -- "tool" | "args" | "outcome" | "length"
      entry_a  -- the Entry at that position in tape A (None if A ended)
      entry_b  -- the Entry at that position in tape B (None if B ended)
      detail   -- human-readable explanation (a unified diff for "args")
    """

    __slots__ = ("seq", "reason", "entry_a", "entry_b", "detail")

    def __init__(self, seq, reason, entry_a, entry_b, detail=""):
        self.seq = seq
        self.reason = reason
        self.entry_a = entry_a
        self.entry_b = entry_b
        self.detail = detail

    def __repr__(self):
        return "Divergence(seq=%r, reason=%r)" % (self.seq, self.reason)


def first_divergence(tape_a, tape_b):
    """Earliest position where the two tapes differ, or None if identical.

    Entries are compared positionally on ``tool``, then canonical-JSON
    ``args``, then canonical-JSON ``outcome`` (in that priority order);
    ``meta`` and the entries' own ``seq`` fields are annotations and are
    deliberately ignored. If one tape is a strict prefix of the other, the
    reason is ``"length"`` and the missing side's entry is None.
    """
    n = min(len(tape_a), len(tape_b))
    for i in range(n):
        ea, eb = tape_a[i], tape_b[i]
        if ea.tool != eb.tool:
            return Divergence(i, "tool", ea, eb,
                              "tool %r != %r" % (ea.tool, eb.tool))
        if canonical_json(ea.args) != canonical_json(eb.args):
            return Divergence(i, "args", ea, eb,
                              args_diff(ea.args, eb.args))
        if canonical_json(ea.outcome) != canonical_json(eb.outcome):
            return Divergence(
                i, "outcome", ea, eb,
                "outcome %s != %s" % (canonical_json(ea.outcome),
                                      canonical_json(eb.outcome)))
    if len(tape_a) != len(tape_b):
        ea = tape_a[n] if len(tape_a) > n else None
        eb = tape_b[n] if len(tape_b) > n else None
        return Divergence(n, "length", ea, eb,
                          "tape lengths differ: %d vs %d"
                          % (len(tape_a), len(tape_b)))
    return None
