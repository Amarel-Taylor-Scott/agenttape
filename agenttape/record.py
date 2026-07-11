"""Recorder: wrap real tools so every call lands on a tape."""

from __future__ import annotations

from .core import ERROR, VALUE, Entry, Tape, json_roundtrip


class Recorder:
    """Wrap a dict of real tools; every call is executed AND recorded.

    ``Recorder(tools).wrapped()`` returns a dict of same-named callables.
    Each wrapped callable:

      * accepts **keyword arguments only** (agent tool calls are JSON
        objects; positional args have no canonical names) -- positional
        arguments raise ``TypeError`` before the real tool runs;
      * canonicalizes the args (JSON round-trip with sorted keys) *before*
        invoking the real tool, so non-JSON-able args fail fast with
        ``TypeError`` and no side effect happens;
      * calls the real tool and appends an ``Entry`` to ``self.tape``:
        a ``value`` outcome on return (the return value must be
        JSON-serializable), or an ``error`` outcome capturing the exception
        type name and message -- and then **re-raises** the exception
        unchanged;
      * returns the real tool's original return value.

    ``meta`` may be None, a JSON-able dict recorded on every entry, or a
    callable ``meta(tool_name, canonical_args) -> dict | None`` evaluated
    per call (this is the hook for caller-provided timestamps; agenttape
    never reads a clock itself).
    """

    def __init__(self, tools, meta=None):
        self._tools = dict(tools)
        self._meta = meta
        self.tape = Tape()

    def wrapped(self):
        """Dict of same-named recording callables."""
        return {name: self._make_wrapper(name, fn)
                for name, fn in self._tools.items()}

    # ------------------------------------------------------------------

    def _make_wrapper(self, name, fn):
        def wrapper(*args, **kwargs):
            if args:
                raise TypeError(
                    "agenttape-recorded tool %r accepts keyword arguments "
                    "only (got %d positional)" % (name, len(args)))
            try:
                canon_args = json_roundtrip(kwargs)
            except (TypeError, ValueError) as exc:
                raise TypeError(
                    "args for tool %r are not JSON-serializable: %s"
                    % (name, exc)) from None
            seq = len(self.tape)
            meta = self._eval_meta(name, canon_args)
            try:
                result = fn(**kwargs)
            except Exception as exc:
                self.tape.append(Entry(
                    seq, name, canon_args,
                    {"kind": ERROR, "type": type(exc).__name__,
                     "message": str(exc)},
                    meta))
                raise
            try:
                value = json_roundtrip(result)
            except (TypeError, ValueError) as exc:
                raise TypeError(
                    "tool %r returned a non-JSON-serializable value: %s"
                    % (name, exc)) from None
            self.tape.append(Entry(seq, name, canon_args,
                                   {"kind": VALUE, "value": value}, meta))
            return result

        wrapper.__name__ = name
        wrapper.__qualname__ = name
        return wrapper

    def _eval_meta(self, name, canon_args):
        meta = self._meta(name, canon_args) if callable(self._meta) \
            else self._meta
        if meta is None:
            return None
        if not isinstance(meta, dict):
            raise TypeError("meta must be a dict or None, got %s"
                            % type(meta).__name__)
        try:
            return json_roundtrip(meta)
        except (TypeError, ValueError) as exc:
            raise TypeError("meta is not JSON-serializable: %s" % exc) \
                from None
