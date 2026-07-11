"""Tape minimization: classic ddmin plus a cheap shortest-failing-prefix.

Both functions treat ``fails`` as a black-box predicate over tapes and call
it many times, so it MUST be deterministic (same tape -> same answer) or
the result is meaningless. Returned tapes preserve the relative order of
entries AND their original ``seq`` numbers, so you can see exactly which
recorded calls make up the failure core.
"""

from __future__ import annotations

from .core import Tape


def minimize(tape, fails):
    """Shrink ``tape`` to a 1-minimal failing subsequence (Zeller's ddmin).

    ``fails(candidate_tape) -> bool`` must be True for the input tape
    (otherwise ``ValueError``) and deterministic. The result satisfies:

      * ``fails(result)`` is True, and
      * removing ANY single remaining entry makes ``fails`` False
        (1-minimality -- enforced by a final single-removal pass, not just
        assumed from the ddmin schedule).

    Relative order is preserved; entries keep their original ``seq``. The
    degenerate case ``fails(empty tape)`` being True returns an empty tape.
    Deterministic: no randomness, fixed iteration order.
    """
    entries = list(tape)

    def check(candidate):
        return bool(fails(Tape(candidate)))

    if check([]):
        return Tape([])
    if not check(entries):
        raise ValueError("minimize: fails(tape) must be True for the "
                         "input tape")

    # --- ddmin proper ---------------------------------------------------
    n = 2
    while len(entries) >= 2:
        chunks = _split(entries, n)
        reduced = False

        # reduce to subset
        for chunk in chunks:
            if check(chunk):
                entries = chunk
                n = 2
                reduced = True
                break

        # reduce to complement (only informative when n > 2; for n == 2
        # the complements are the same two chunks just tested)
        if not reduced and n > 2:
            for i in range(len(chunks)):
                complement = [e for j, chunk in enumerate(chunks)
                              if j != i for e in chunk]
                if check(complement):
                    entries = complement
                    n = max(n - 1, 2)
                    reduced = True
                    break

        # increase granularity
        if not reduced:
            if n >= len(entries):
                break
            n = min(len(entries), n * 2)

    # --- final 1-minimality pass (required, not optional) ---------------
    improved = True
    while improved:
        improved = False
        for i in range(len(entries)):
            candidate = entries[:i] + entries[i + 1:]
            if check(candidate):
                entries = candidate
                improved = True
                break

    return Tape(entries)


def minimize_prefix(tape, fails):
    """Shortest failing PREFIX of ``tape`` via binary search.

    Much cheaper than ``minimize`` -- O(log n) predicate calls -- but only
    correct when ``fails`` is *monotone over prefixes*: if a prefix fails,
    every longer prefix must also fail (e.g. "the bad call has already
    happened by now"). For non-monotone predicates use ``minimize``.

    ``fails(full tape)`` must be True (otherwise ``ValueError``). Returns
    the shortest prefix (as a Tape, original entries and seqs) for which
    ``fails`` is True; an empty tape if ``fails(empty)`` is True.
    """
    entries = list(tape)

    def check(k):
        return bool(fails(Tape(entries[:k])))

    if check(0):
        return Tape([])
    if not check(len(entries)):
        raise ValueError("minimize_prefix: fails(tape) must be True for "
                         "the full tape")

    lo, hi = 1, len(entries)
    while lo < hi:
        mid = (lo + hi) // 2
        if check(mid):
            hi = mid
        else:
            lo = mid + 1
    return Tape(entries[:lo])


def _split(seq, n):
    """Split ``seq`` into ``n`` contiguous chunks as evenly as possible."""
    k, m = divmod(len(seq), n)
    chunks = []
    start = 0
    for j in range(n):
        size = k + (1 if j < m else 0)
        if size:
            chunks.append(seq[start:start + size])
            start += size
    return chunks
