"""CLI smoke tests via subprocess: verify / stats / diff and exit codes."""

import os
import subprocess
import sys
import tempfile
import unittest

from agenttape import Entry, Tape

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_cli(*argv):
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "agenttape"] + list(argv),
        capture_output=True, text=True, env=env, cwd=REPO_ROOT)


def good_tape():
    return Tape([
        Entry.value(0, "search", {"q": "a"}, {"hits": [1]}),
        Entry.value(1, "fetch", {"url": "u"}, "body"),
        Entry.error(2, "fetch", {"url": "v"}, "TimeoutError", "slow"),
    ])


class TestCli(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = self._tmp.name

    def path(self, name):
        return os.path.join(self.dir, name)

    def test_verify_valid_tape_exits_0(self):
        p = self.path("good.jsonl")
        good_tape().save(p)
        proc = run_cli("verify", p)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK", proc.stdout)
        self.assertIn("3 entries", proc.stdout)

    def test_verify_seq_gap_exits_1_and_names_problem(self):
        tape = Tape([Entry.value(0, "t", {}, 1), Entry.value(2, "t", {}, 1)])
        p = self.path("gap.jsonl")
        tape.save(p)
        proc = run_cli("verify", p)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("PROBLEM", proc.stdout)
        self.assertIn("non-contiguous", proc.stdout)

    def test_verify_malformed_jsonl_exits_1_with_line_number(self):
        p = self.path("broken.jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(Entry.value(0, "t", {}, 1).to_json() + "\n")
            fh.write("not json at all\n")
        proc = run_cli("verify", p)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("line 2", proc.stderr)

    def test_stats_prints_table(self):
        p = self.path("t.jsonl")
        good_tape().save(p)
        proc = run_cli("stats", p)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for token in ("n_calls", "n_errors", "n_tools", "approx_bytes",
                      "per-tool:", "search", "fetch"):
            self.assertIn(token, proc.stdout)

    def test_diff_identical_exits_0(self):
        pa, pb = self.path("a.jsonl"), self.path("b.jsonl")
        good_tape().save(pa)
        good_tape().save(pb)
        proc = run_cli("diff", pa, pb)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("identical", proc.stdout)

    def test_diff_divergent_exits_1_and_reports_seq_reason(self):
        tape_b = good_tape()
        entries = list(tape_b)
        entries[1] = Entry.value(1, "fetch", {"url": "DIFFERENT"}, "body")
        pa, pb = self.path("a.jsonl"), self.path("b.jsonl")
        good_tape().save(pa)
        Tape(entries).save(pb)
        proc = run_cli("diff", pa, pb)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("first divergence at seq 1", proc.stdout)
        self.assertIn("reason: args", proc.stdout)
        self.assertIn("DIFFERENT", proc.stdout)

    def test_missing_file_exits_1_with_error_on_stderr(self):
        proc = run_cli("stats", self.path("nope.jsonl"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("error:", proc.stderr)


if __name__ == "__main__":
    unittest.main()
