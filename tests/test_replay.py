"""Replayer: strict and fuzzy modes, divergences, error replay, isolation."""

import difflib
import math
import unittest

from agenttape import (Recorder, ReplayedToolError, Replayer, TapeDivergence,
                       canonical_json)


def record_run(agent, real_tools):
    rec = Recorder(real_tools)
    result = agent(rec.wrapped())
    return rec.tape, result


class ReplayFixture(unittest.TestCase):
    """A tiny agent loop recorded once, replayed under various conditions."""

    def setUp(self):
        self.calls = {"n": 0}

        def search(q):
            self.calls["n"] += 1
            return {"hits": [q + "!", q + "?"]}

        def fetch(url):
            self.calls["n"] += 1
            if "missing" in url:
                raise KeyError("missing")
            return {"url": url, "body": "ok"}

        self.real_tools = {"search": search, "fetch": fetch}

    @staticmethod
    def agent(tools):
        out = []
        out.append(tools["search"](q="brown fox"))
        out.append(tools["fetch"](url="http://x/1"))
        try:
            tools["fetch"](url="http://x/missing")
        except Exception as exc:
            # during recording exc is the real KeyError; during replay it is
            # ReplayedToolError carrying the original type name -- reading
            # type_name (with a fallback) makes both runs comparable.
            out.append(("err", getattr(exc, "type_name",
                                       type(exc).__name__)))
        out.append(tools["search"](q="lazy dog"))
        return out


class TestStrictReplay(ReplayFixture):

    def test_identical_rerun_serves_identical_outcomes_zero_real_calls(self):
        tape, recorded_out = record_run(self.agent, self.real_tools)
        self.assertEqual(self.calls["n"], 4)

        replayer = Replayer(tape)  # strict by default
        replayed_out = self.agent(replayer.wrapped())

        self.assertEqual(replayed_out, recorded_out)
        self.assertEqual(self.calls["n"], 4)  # real tools NOT touched again
        self.assertEqual(replayer.position, len(tape))
        self.assertEqual(replayer.substitutions, [])

    def test_error_outcome_replayed_as_replayedtoolerror(self):
        tape, _ = record_run(self.agent, self.real_tools)
        replayer = Replayer(tape[2:3])  # just the failing fetch
        stub = replayer.wrapped(["fetch"])["fetch"]
        with self.assertRaises(ReplayedToolError) as ctx:
            stub(url="http://x/missing")
        self.assertEqual(ctx.exception.type_name, "KeyError")
        self.assertEqual(ctx.exception.message, "'missing'")
        self.assertIn("KeyError", str(ctx.exception))

    def test_changed_arg_raises_divergence_with_seq_and_diff(self):
        tape, _ = record_run(self.agent, self.real_tools)
        replayer = Replayer(tape)
        tools = replayer.wrapped()
        tools["search"](q="brown fox")  # seq 0 matches
        with self.assertRaises(TapeDivergence) as ctx:
            tools["fetch"](url="http://x/CHANGED")  # seq 1 diverges
        exc = ctx.exception
        self.assertEqual(exc.seq, 1)
        self.assertEqual(exc.expected, ("fetch", {"url": "http://x/1"}))
        self.assertEqual(exc.actual, ("fetch", {"url": "http://x/CHANGED"}))
        # the unified diff names both values
        self.assertIn("http://x/1", exc.diff)
        self.assertIn("http://x/CHANGED", exc.diff)
        self.assertIn("expected-args", exc.diff)

    def test_changed_tool_name_raises_tool_mismatch(self):
        tape, _ = record_run(self.agent, self.real_tools)
        replayer = Replayer(tape)
        with self.assertRaises(TapeDivergence) as ctx:
            replayer.wrapped()["fetch"](url="http://x/1")  # tape expects search
        exc = ctx.exception
        self.assertEqual(exc.seq, 0)
        self.assertIn("tool mismatch", str(exc))
        self.assertEqual(exc.expected[0], "search")
        self.assertEqual(exc.actual[0], "fetch")

    def test_extra_call_past_end_of_tape_is_a_clear_error(self):
        tape, _ = record_run(self.agent, self.real_tools)
        replayer = Replayer(tape)
        self.agent(replayer.wrapped())  # consume the whole tape
        with self.assertRaises(TapeDivergence) as ctx:
            replayer.wrapped()["search"](q="one more")
        exc = ctx.exception
        self.assertIn("exhausted", str(exc))
        self.assertEqual(exc.seq, len(tape))
        self.assertIsNone(exc.expected)
        self.assertEqual(exc.actual, ("search", {"q": "one more"}))

    def test_replayed_value_is_a_fresh_copy_tape_not_mutated(self):
        tape, _ = record_run(self.agent, self.real_tools)
        r1 = Replayer(tape).wrapped()["search"](q="brown fox")
        r1["hits"].append("VANDALISM")
        r2 = Replayer(tape).wrapped()["search"](q="brown fox")
        self.assertEqual(r2, {"hits": ["brown fox!", "brown fox?"]})
        self.assertNotIn("VANDALISM", tape[0].outcome["value"]["hits"])

    def test_wrapped_defaults_to_distinct_tools_on_tape(self):
        tape, _ = record_run(self.agent, self.real_tools)
        stubs = Replayer(tape).wrapped()
        self.assertEqual(sorted(stubs), ["fetch", "search"])
        with self.assertRaises(TypeError):
            stubs["search"]("positional")  # kwargs only, like the recorder


class TestFuzzyReplay(ReplayFixture):

    def _one_entry_tape(self, q):
        rec = Recorder(self.real_tools)
        rec.wrapped()["search"](q=q)
        return rec.tape

    def test_small_drift_accepted_and_recorded_in_substitutions(self):
        recorded_q = "the quick brown fox jumps over the lazy dog"
        live_q = "the quick brown fox jumped over the lazy dog"
        tape = self._one_entry_tape(recorded_q)
        expected_ratio = difflib.SequenceMatcher(
            None, canonical_json({"q": recorded_q}),
            canonical_json({"q": live_q})).ratio()
        self.assertGreaterEqual(expected_ratio, 0.9)  # sanity: small drift

        replayer = Replayer(tape, mode="fuzzy")  # threshold 0.9
        out = replayer.wrapped()["search"](q=live_q)
        self.assertEqual(out, tape[0].outcome["value"])  # served anyway
        self.assertEqual(replayer.substitutions, [(0, expected_ratio)])

    def test_large_drift_still_raises(self):
        tape = self._one_entry_tape("the quick brown fox jumps")
        live_q = "completely unrelated weather query zzz"
        ratio = difflib.SequenceMatcher(
            None, canonical_json({"q": "the quick brown fox jumps"}),
            canonical_json({"q": live_q})).ratio()
        self.assertLess(ratio, 0.9)  # sanity: this drift is large

        replayer = Replayer(tape, mode="fuzzy")
        with self.assertRaises(TapeDivergence) as ctx:
            replayer.wrapped()["search"](q=live_q)
        self.assertIn("drift too large", str(ctx.exception))
        self.assertEqual(replayer.substitutions, [])

    def test_threshold_boundary_geq_accepts_just_above_rejects(self):
        recorded_q = "alpha beta gamma delta epsilon"
        live_q = "alpha beta gamma delta epsilo"
        tape = self._one_entry_tape(recorded_q)
        ratio = difflib.SequenceMatcher(
            None, canonical_json({"q": recorded_q}),
            canonical_json({"q": live_q})).ratio()
        self.assertTrue(0.0 < ratio < 1.0)

        # threshold exactly == ratio: accepted (spec is ratio >= threshold)
        at = Replayer(tape, mode="fuzzy", threshold=ratio)
        at.wrapped()["search"](q=live_q)
        self.assertEqual(at.substitutions, [(0, ratio)])

        # smallest threshold strictly above ratio: rejected
        above = Replayer(tape, mode="fuzzy",
                         threshold=math.nextafter(ratio, 1.0))
        with self.assertRaises(TapeDivergence):
            above.wrapped()["search"](q=live_q)

    def test_exact_match_in_fuzzy_mode_is_not_a_substitution(self):
        tape = self._one_entry_tape("same query")
        replayer = Replayer(tape, mode="fuzzy")
        replayer.wrapped()["search"](q="same query")
        self.assertEqual(replayer.substitutions, [])

    def test_fuzzy_never_excuses_a_tool_name_mismatch(self):
        tape = self._one_entry_tape("hello")
        replayer = Replayer(tape, mode="fuzzy")
        with self.assertRaises(TapeDivergence) as ctx:
            replayer.wrapped(["fetch"])["fetch"](q="hello")
        self.assertIn("tool mismatch", str(ctx.exception))

    def test_invalid_mode_rejected(self):
        tape = self._one_entry_tape("x")
        with self.assertRaises(ValueError):
            Replayer(tape, mode="lenient")


if __name__ == "__main__":
    unittest.main()
