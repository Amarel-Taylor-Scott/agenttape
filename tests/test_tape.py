"""Entry / Tape: construction, JSONL roundtrip, slicing, validate()."""

import json
import os
import tempfile
import unittest

from agenttape import Entry, Tape, TapeFormatError


def ve(seq, tool="t", args=None, value=None, meta=None):
    return Entry.value(seq, tool, {} if args is None else args, value, meta)


class TestEntry(unittest.TestCase):

    def test_entry_json_roundtrip_preserves_all_fields(self):
        e = Entry.value(3, "search", {"q": "café", "n": 2},
                        {"hits": ["a", None]}, meta={"note": "hand-made"})
        e2 = Entry.from_json(e.to_json())
        self.assertEqual(e2.seq, 3)
        self.assertEqual(e2.tool, "search")
        self.assertEqual(e2.args, {"q": "café", "n": 2})
        self.assertEqual(e2.outcome,
                         {"kind": "value", "value": {"hits": ["a", None]}})
        self.assertEqual(e2.meta, {"note": "hand-made"})
        self.assertEqual(e, e2)

    def test_entry_to_dict_omits_meta_only_when_none(self):
        self.assertNotIn("meta", ve(0).to_dict())
        self.assertIn("meta", ve(0, meta={"k": 1}).to_dict())
        # canonical dict form has exactly the schema keys
        self.assertEqual(sorted(ve(0).to_dict()),
                         ["args", "outcome", "seq", "tool"])

    def test_entry_from_dict_missing_key_raises_tapeformaterror(self):
        with self.assertRaises(TapeFormatError) as ctx:
            Entry.from_dict({"seq": 0, "tool": "t", "args": {}})
        self.assertIn("outcome", str(ctx.exception))
        with self.assertRaises(TapeFormatError):
            Entry.from_dict(["not", "a", "dict"])


class TestTape(unittest.TestCase):

    def test_save_load_roundtrip_unicode_nested_null(self):
        tape = Tape()
        tape.append(Entry.value(0, "write", {"text": "naïve — 中文",
                                             "nested": {"a": [1, {"b": None}]}},
                                {"ok": True, "note": None}))
        tape.append(Entry.error(1, "fetch", {"url": None}, "KeyError",
                                "'missing ☃'", meta={"ts": 1234}))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            tape.save(path)
            loaded = Tape.load(path)
            # file really is JSONL: one JSON object per line
            with open(path, encoding="utf-8") as fh:
                lines = [ln for ln in fh.read().splitlines() if ln]
            self.assertEqual(len(lines), 2)
            for line in lines:
                self.assertIsInstance(json.loads(line), dict)
        self.assertEqual(tape, loaded)
        self.assertEqual(loaded[0].args["text"], "naïve — 中文")
        self.assertIsNone(loaded[0].outcome["value"]["note"])
        self.assertEqual(loaded[1].meta, {"ts": 1234})

    def test_slicing_returns_tape_indexing_returns_entry(self):
        tape = Tape([ve(i, tool="t%d" % i) for i in range(5)])
        sub = tape[1:4]
        self.assertIsInstance(sub, Tape)
        self.assertEqual(len(sub), 3)
        self.assertEqual([e.seq for e in sub], [1, 2, 3])
        self.assertIsInstance(tape[2], Entry)
        self.assertEqual(tape[-1].tool, "t4")

    def test_append_iteration_len_and_type_check(self):
        tape = Tape()
        self.assertEqual(len(tape), 0)
        tape.append(ve(0))
        tape.append(ve(1))
        self.assertEqual(len(tape), 2)
        self.assertEqual([e.seq for e in tape], [0, 1])
        with self.assertRaises(TypeError):
            tape.append({"seq": 2})

    def test_load_malformed_line_reports_line_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(ve(0).to_json() + "\n")
                fh.write("{this is not json\n")
            with self.assertRaises(TapeFormatError) as ctx:
                Tape.load(path)
        self.assertIn("line 2", str(ctx.exception))


class TestValidate(unittest.TestCase):

    def test_valid_tape_and_empty_tape_report_no_problems(self):
        self.assertEqual(Tape().validate(), [])
        tape = Tape([ve(0), ve(1),
                     Entry.error(2, "t", {"x": 1}, "ValueError", "bad")])
        self.assertEqual(tape.validate(), [])

    def test_seq_gap_detected(self):
        tape = Tape([ve(0), ve(1), ve(3)])
        problems = tape.validate()
        self.assertEqual(len(problems), 1)
        self.assertIn("non-contiguous", problems[0])
        self.assertIn("3", problems[0])

    def test_unknown_outcome_kind_detected(self):
        tape = Tape([Entry(0, "t", {}, {"kind": "wat", "value": 1})])
        problems = tape.validate()
        self.assertTrue(any("unknown outcome kind" in p and "wat" in p
                            for p in problems))

    def test_non_serializable_args_detected(self):
        tape = Tape([Entry(0, "t", {"s": {1, 2, 3}},
                           {"kind": "value", "value": None})])
        problems = tape.validate()
        self.assertTrue(any("args not JSON-serializable" in p
                            for p in problems))

    def test_error_outcome_missing_fields_detected(self):
        tape = Tape([Entry(0, "t", {}, {"kind": "error", "type": "E"})])
        problems = tape.validate()
        self.assertTrue(any("message" in p for p in problems))

    def test_bad_tool_and_bad_seq_type_detected(self):
        tape = Tape([Entry("0", "", {}, {"kind": "value", "value": 1})])
        problems = tape.validate()
        self.assertTrue(any("seq must be an int" in p for p in problems))
        self.assertTrue(any("tool must be a non-empty str" in p
                            for p in problems))

    def test_loaded_tape_with_bad_kind_is_loadable_then_flagged(self):
        # load is lenient about content; validate() is where schema
        # problems are reported.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"seq": 0, "tool": "t", "args": {},
                                     "outcome": {"kind": "nope"}}) + "\n")
            tape = Tape.load(path)
        self.assertEqual(len(tape), 1)
        self.assertTrue(any("unknown outcome kind" in p
                            for p in tape.validate()))


if __name__ == "__main__":
    unittest.main()
