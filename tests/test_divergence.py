"""first_divergence: earliest differing position with a structured reason."""

import unittest

from agenttape import Entry, Tape, first_divergence


def ve(seq, tool="t", args=None, value="ok", meta=None):
    return Entry.value(seq, tool, {"i": seq} if args is None else args,
                       value, meta)


def base_tape(n=5):
    return Tape([ve(i) for i in range(n)])


class TestFirstDivergence(unittest.TestCase):

    def test_identical_tapes_return_none(self):
        a, b = base_tape(), base_tape()  # built independently
        self.assertIsNone(first_divergence(a, b))
        self.assertIsNone(first_divergence(Tape(), Tape()))

    def test_reason_tool_at_correct_seq(self):
        a, b = base_tape(), base_tape()
        b_entries = list(b)
        b_entries[2] = ve(2, tool="OTHER")
        d = first_divergence(a, Tape(b_entries))
        self.assertEqual(d.seq, 2)
        self.assertEqual(d.reason, "tool")
        self.assertEqual(d.entry_a.tool, "t")
        self.assertEqual(d.entry_b.tool, "OTHER")

    def test_reason_args_with_diff_detail(self):
        a, b = base_tape(), base_tape()
        b_entries = list(b)
        b_entries[3] = ve(3, args={"i": 3, "extra": "surprise"})
        d = first_divergence(a, Tape(b_entries))
        self.assertEqual(d.seq, 3)
        self.assertEqual(d.reason, "args")
        self.assertIn("surprise", d.detail)  # unified diff mentions the change

    def test_reason_outcome(self):
        a, b = base_tape(), base_tape()
        b_entries = list(b)
        b_entries[1] = Entry.error(1, "t", {"i": 1}, "TimeoutError", "slow")
        d = first_divergence(a, Tape(b_entries))
        self.assertEqual(d.seq, 1)
        self.assertEqual(d.reason, "outcome")
        self.assertIn("TimeoutError", d.detail)

    def test_reason_length_both_directions(self):
        a, b = base_tape(5), base_tape(3)
        d = first_divergence(a, b)
        self.assertEqual(d.seq, 3)
        self.assertEqual(d.reason, "length")
        self.assertIsNotNone(d.entry_a)   # A still has an entry here
        self.assertIsNone(d.entry_b)      # B ended
        d2 = first_divergence(b, a)
        self.assertEqual(d2.seq, 3)
        self.assertEqual(d2.reason, "length")
        self.assertIsNone(d2.entry_a)
        self.assertIsNotNone(d2.entry_b)

    def test_earliest_difference_wins(self):
        a, b = base_tape(), base_tape()
        b_entries = list(b)
        b_entries[1] = ve(1, args={"i": "changed"})   # earlier: args
        b_entries[4] = ve(4, tool="OTHER")            # later: tool
        d = first_divergence(a, Tape(b_entries))
        self.assertEqual(d.seq, 1)
        self.assertEqual(d.reason, "args")

    def test_meta_is_ignored(self):
        a = Tape([ve(0), ve(1, meta={"ts": 111})])
        b = Tape([ve(0, meta={"note": "annotated"}), ve(1, meta={"ts": 222})])
        self.assertIsNone(first_divergence(a, b))


if __name__ == "__main__":
    unittest.main()
