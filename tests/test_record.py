"""Recorder: real tools run, entries land on the tape, exceptions re-raise."""

import unittest

from agenttape import Recorder


class TestRecorder(unittest.TestCase):

    def setUp(self):
        self.calls = {"search": 0, "fetch": 0}

        def search(q):
            self.calls["search"] += 1
            return {"hits": ["%s-1" % q, "%s-2" % q]}

        def fetch(url):
            self.calls["fetch"] += 1
            if url.endswith("missing"):
                raise KeyError("missing")
            return {"url": url, "status": 200}

        self.tools = {"search": search, "fetch": fetch}

    def test_real_tools_called_entries_appended_contiguous_seq(self):
        rec = Recorder(self.tools)
        tools = rec.wrapped()
        r1 = tools["search"](q="fox")
        r2 = tools["fetch"](url="http://x/1")
        r3 = tools["search"](q="hen")
        # real tools actually executed and returned their real values
        self.assertEqual(self.calls, {"search": 2, "fetch": 1})
        self.assertEqual(r1, {"hits": ["fox-1", "fox-2"]})
        self.assertEqual(r2["status"], 200)
        self.assertEqual(r3, {"hits": ["hen-1", "hen-2"]})
        # tape has contiguous seqs 0..2 with the right tools/outcomes
        self.assertEqual([e.seq for e in rec.tape], [0, 1, 2])
        self.assertEqual([e.tool for e in rec.tape],
                         ["search", "fetch", "search"])
        self.assertEqual(rec.tape[0].outcome,
                         {"kind": "value",
                          "value": {"hits": ["fox-1", "fox-2"]}})
        self.assertEqual(rec.tape.validate(), [])

    def test_exception_recorded_as_error_outcome_and_reraised(self):
        rec = Recorder(self.tools)
        tools = rec.wrapped()
        with self.assertRaises(KeyError) as ctx:
            tools["fetch"](url="http://x/missing")
        self.assertEqual(str(ctx.exception), "'missing'")  # same exception
        self.assertEqual(len(rec.tape), 1)
        entry = rec.tape[0]
        self.assertEqual(entry.outcome["kind"], "error")
        self.assertEqual(entry.outcome["type"], "KeyError")
        self.assertEqual(entry.outcome["message"], "'missing'")
        # recording continues after an error, seq stays contiguous
        tools["search"](q="after")
        self.assertEqual([e.seq for e in rec.tape], [0, 1])

    def test_args_are_canonicalized_and_frozen_against_mutation(self):
        rec = Recorder({"echo": lambda **kw: kw.get("payload")})
        tools = rec.wrapped()
        payload = {"b": 2, "a": [1, 2]}
        tools["echo"](payload=payload)
        payload["a"].append(99)          # caller mutates AFTER the call
        payload["c"] = "later"
        self.assertEqual(rec.tape[0].args,
                         {"payload": {"a": [1, 2], "b": 2}})

    def test_meta_static_dict_and_per_call_callable(self):
        rec = Recorder(self.tools, meta={"run": "r1"})
        rec.wrapped()["search"](q="x")
        self.assertEqual(rec.tape[0].meta, {"run": "r1"})

        seen = []

        def meta_fn(tool, args):
            seen.append((tool, args))
            return {"tool_was": tool, "ts": 1700000000}  # caller-provided

        rec2 = Recorder(self.tools, meta=meta_fn)
        rec2.wrapped()["fetch"](url="http://x/1")
        self.assertEqual(rec2.tape[0].meta,
                         {"tool_was": "fetch", "ts": 1700000000})
        self.assertEqual(seen, [("fetch", {"url": "http://x/1"})])

    def test_positional_args_rejected_before_tool_runs(self):
        rec = Recorder(self.tools)
        with self.assertRaises(TypeError) as ctx:
            rec.wrapped()["search"]("fox")
        self.assertIn("keyword arguments only", str(ctx.exception))
        self.assertEqual(self.calls["search"], 0)
        self.assertEqual(len(rec.tape), 0)

    def test_non_serializable_args_fail_fast_tool_not_called(self):
        rec = Recorder(self.tools)
        with self.assertRaises(TypeError) as ctx:
            rec.wrapped()["search"](q={1, 2, 3})
        self.assertIn("not JSON-serializable", str(ctx.exception))
        self.assertEqual(self.calls["search"], 0)  # no side effect happened
        self.assertEqual(len(rec.tape), 0)

    def test_non_serializable_return_value_raises_typeerror(self):
        rec = Recorder({"bad": lambda **kw: {1, 2}})
        with self.assertRaises(TypeError) as ctx:
            rec.wrapped()["bad"]()
        self.assertIn("returned a non-JSON-serializable value",
                      str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
