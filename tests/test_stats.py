"""stats(): counts and byte size on mixed and empty tapes."""

import os
import tempfile
import unittest

from agenttape import Entry, Tape, stats


class TestStats(unittest.TestCase):

    def test_mixed_tape_counts(self):
        tape = Tape([
            Entry.value(0, "search", {"q": "a"}, {"hits": []}),
            Entry.value(1, "fetch", {"url": "u1"}, "body"),
            Entry.error(2, "fetch", {"url": "u2"}, "TimeoutError", "slow"),
            Entry.value(3, "search", {"q": "b"}, {"hits": ["x"]}),
            Entry.error(4, "write", {"path": "p"}, "OSError", "denied"),
        ])
        s = stats(tape)
        self.assertEqual(s["n_calls"], 5)
        self.assertEqual(s["n_errors"], 2)
        self.assertEqual(s["n_tools"], 3)
        self.assertEqual(s["per_tool"],
                         {"fetch": 2, "search": 2, "write": 1})
        self.assertEqual(list(s["per_tool"]), ["fetch", "search", "write"])

    def test_approx_bytes_equals_saved_file_size(self):
        tape = Tape([
            Entry.value(0, "write", {"text": "unicode: ☃ 中文"}, None),
            Entry.value(1, "write", {"text": "plain"}, [1, 2, 3]),
        ])
        s = stats(tape)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            tape.save(path)
            self.assertEqual(s["approx_bytes"], os.path.getsize(path))

    def test_empty_tape(self):
        s = stats(Tape())
        self.assertEqual(s, {"n_calls": 0, "per_tool": {}, "n_errors": 0,
                             "n_tools": 0, "approx_bytes": 0})


if __name__ == "__main__":
    unittest.main()
