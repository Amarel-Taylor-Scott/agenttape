"""minimize (ddmin) and minimize_prefix: 1-minimality, order, boundaries."""

import random
import unittest

from agenttape import Entry, Tape, minimize, minimize_prefix


def ve(seq, tool):
    return Entry.value(seq, tool, {"i": seq}, "ok")


def ee(seq, tool):
    return Entry.error(seq, tool, {"i": seq}, "RuntimeError", "boom")


def assert_one_minimal(testcase, result, fails):
    """fails(result) is True and removing ANY single entry makes it False."""
    testcase.assertTrue(fails(result))
    entries = list(result)
    for i in range(len(entries)):
        smaller = Tape(entries[:i] + entries[i + 1:])
        testcase.assertFalse(
            fails(smaller),
            "not 1-minimal: still fails without entry seq=%r"
            % entries[i].seq)


class TestDdmin(unittest.TestCase):

    def test_forty_entry_tape_shrinks_to_exact_three_entry_core(self):
        # 40 entries with unique filler tools; the failure core is the
        # tools a, f, q planted (once each) at positions 7, 19, 33.
        tools = ["filler%02d" % i for i in range(40)]
        tools[7], tools[19], tools[33] = "a", "f", "q"
        tape = Tape([ve(i, tools[i]) for i in range(40)])

        def fails(t):
            interesting = [e.tool for e in t if e.tool in ("a", "f", "q")]
            return interesting == ["a", "f", "q"]  # all present, in order

        self.assertTrue(fails(tape))
        result = minimize(tape, fails)
        self.assertEqual([e.tool for e in result], ["a", "f", "q"])
        self.assertEqual([e.seq for e in result], [7, 19, 33])  # provenance
        assert_one_minimal(self, result, fails)

    def test_error_predicate_shrinks_to_single_error_entry(self):
        entries = [ve(i, "tool%d" % (i % 5)) for i in range(20)]
        entries[13] = ee(13, "flaky")
        tape = Tape(entries)

        def fails(t):
            return any(e.outcome.get("kind") == "error" for e in t)

        result = minimize(tape, fails)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].seq, 13)
        self.assertEqual(result[0].outcome["kind"], "error")
        assert_one_minimal(self, result, fails)

    def test_property_20_seeded_random_tapes_always_one_minimal(self):
        rng = random.Random(20260711)
        for trial in range(20):
            n = rng.randint(15, 40)
            core_size = rng.randint(1, 4)
            core_seqs = sorted(rng.sample(range(n), core_size))
            tape = Tape([ve(i, "noise%d" % i) for i in range(n)])

            core_set = frozenset(core_seqs)

            def fails(t, _core=core_set):
                return _core.issubset(e.seq for e in t)

            result = minimize(tape, fails)
            result_seqs = [e.seq for e in result]
            # exactly the planted core, in original order (superset-free)
            self.assertEqual(result_seqs, core_seqs,
                             "trial %d: %r != %r"
                             % (trial, result_seqs, core_seqs))
            self.assertEqual(result_seqs, sorted(result_seqs))
            assert_one_minimal(self, result, fails)

    def test_input_that_does_not_fail_raises_valueerror(self):
        tape = Tape([ve(i, "t") for i in range(5)])
        with self.assertRaises(ValueError):
            minimize(tape, lambda t: False)

    def test_relative_order_and_original_seqs_preserved(self):
        tape = Tape([ve(i, "keep" if i % 7 == 0 else "drop%d" % i)
                     for i in range(30)])

        def fails(t):
            return sum(1 for e in t if e.tool == "keep") >= 3

        result = minimize(tape, fails)
        seqs = [e.seq for e in result]
        self.assertEqual(seqs, sorted(seqs))            # order preserved
        self.assertTrue(set(seqs).issubset(range(30)))  # original seqs kept
        self.assertEqual(len(result), 3)
        self.assertTrue(all(e.tool == "keep" for e in result))
        assert_one_minimal(self, result, fails)

    def test_degenerate_predicate_failing_on_empty_returns_empty(self):
        tape = Tape([ve(i, "t") for i in range(6)])
        result = minimize(tape, lambda t: True)
        self.assertEqual(len(result), 0)

    def test_minimize_is_deterministic(self):
        tape = Tape([ve(i, "abcde"[i % 5]) for i in range(25)])

        def fails(t):
            tools = [e.tool for e in t]
            return "b" in tools and "d" in tools

        r1 = minimize(tape, fails)
        r2 = minimize(tape, fails)
        self.assertEqual(r1, r2)
        assert_one_minimal(self, r1, fails)


class TestMinimizePrefix(unittest.TestCase):

    def test_length_predicate_exact_boundary(self):
        tape = Tape([ve(i, "t") for i in range(12)])

        def fails(t):
            return len(t) >= 5  # monotone over prefixes

        result = minimize_prefix(tape, fails)
        self.assertEqual(len(result), 5)
        self.assertEqual([e.seq for e in result], [0, 1, 2, 3, 4])
        # off-by-one: one shorter must pass, the returned length must fail
        self.assertFalse(fails(tape[:4]))
        self.assertTrue(fails(tape[:5]))

    def test_first_bad_call_predicate_boundary(self):
        tools = ["ok"] * 12
        tools[7] = "bad"
        tape = Tape([ve(i, tools[i]) for i in range(12)])

        def fails(t):
            return any(e.tool == "bad" for e in t)  # monotone

        result = minimize_prefix(tape, fails)
        self.assertEqual(len(result), 8)          # entries 0..7 inclusive
        self.assertEqual(result[-1].tool, "bad")
        self.assertFalse(fails(tape[:7]))

    def test_only_full_tape_fails_returns_full_tape(self):
        tape = Tape([ve(i, "t") for i in range(9)])
        result = minimize_prefix(tape, lambda t: len(t) >= 9)
        self.assertEqual(len(result), 9)

    def test_non_failing_full_tape_raises_valueerror(self):
        tape = Tape([ve(i, "t") for i in range(4)])
        with self.assertRaises(ValueError):
            minimize_prefix(tape, lambda t: False)

    def test_failing_empty_prefix_returns_empty_tape(self):
        tape = Tape([ve(i, "t") for i in range(4)])
        result = minimize_prefix(tape, lambda t: True)
        self.assertEqual(len(result), 0)


if __name__ == "__main__":
    unittest.main()
