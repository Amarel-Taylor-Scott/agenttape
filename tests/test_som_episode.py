"""Tests for Computer-Use Set-of-Mark (SoM) action episodes, JCS hash chains, ddmin bridge, and AST/language gates."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from agenttape import (
    SomEpisodeRecorder,
    canonical_jcs_bytes,
    cli,
    minimize,
    verify_som_episode,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestSomEpisode(unittest.TestCase):
    def test_som_episode_chain_70_default_floor_and_secret_redaction(self):
        rec = SomEpisodeRecorder()
        e0 = rec.record_step(
            "navigate",
            None,
            95.5,
            url="https://teleionlabs.com/computer-use?key=sk-secret99999999999",
            observation="Loaded Computer-Use Hub",
        )
        e1 = rec.record_step(
            "click",
            3,
            82.0,
            target_label="Evaluate Pre-Click 70% Floor",
            args={"token": "Bearer eyJhbGciOiJIUzI1NiJ9.secret"},
        )
        e2 = rec.record_step(
            "observe",
            7,
            61.25,
            target_label="Low-contrast sidebar footnote",
        )

        self.assertNotIn("sk-secret", e0["url"])
        self.assertIn("[REDACTED_SECRET]", e0["url"])
        self.assertIn("[REDACTED_SECRET]", e1["args"]["token"])
        self.assertEqual(e0["manifold_band"], "usable_primary")
        self.assertEqual(e2["manifold_band"], "retained_subfloor_manifold")
        self.assertFalse(e2["usable_at_floor"])

        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as tmp:
            tmp_path = tmp.name
        try:
            rec.save_jsonl(tmp_path)
            summary = verify_som_episode(tmp_path)
            self.assertTrue(summary["chain_valid"])
            self.assertEqual(summary["step_count"], 3)
            self.assertEqual(summary["usable_floor_0_100"], 70.0)
            self.assertEqual(summary["usable_step_count"], 2)
            self.assertEqual(summary["retained_subfloor_count"], 1)
            self.assertFalse(summary["episode_usable_at_floor"])

            # Tamper with step 1 confidence and verify JCS SHA-256 detects it
            tampered = rec.entries
            tampered[1] = dict(tampered[1], step_confidence_0_100=99.0)
            bad_summary = verify_som_episode(tampered)
            self.assertFalse(bad_summary["chain_valid"])
            self.assertTrue(any("entry_hash" in p for p in bad_summary["problems"]))
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_to_tool_tape_supports_ddmin_minimization(self):
        rec = SomEpisodeRecorder()
        for idx in range(12):
            verb = "click" if idx in (2, 8) else "scroll"
            mark = (idx + 1) if verb == "click" else None
            conf = 58.0 if idx == 8 else 91.0
            rec.record_step(verb, mark, conf, target_label=f"node-{idx}")

        tape = rec.to_tool_tape()
        self.assertEqual(tape.validate(), [])

        def fails_on_subfloor_click_pair(candidate):
            marks = [
                (e.args["som_mark_id"], e.outcome["value"]["usable_at_floor"])
                for e in candidate
                if e.tool == "cu.click"
            ]
            return (3, True) in marks and (9, False) in marks

        core = minimize(tape, fails_on_subfloor_click_pair)
        self.assertEqual(len(core), 2)
        self.assertEqual([e.seq for e in core], [2, 8])

    def test_jcs_negative_zero_and_sorted_keys(self):
        encoded = canonical_jcs_bytes({"z": -0.0, "a": [1, True, None]}).decode("utf-8")
        self.assertEqual(encoded, '{"a":[1,true,null],"z":0}')

    def test_cli_verify_som_and_require_usable_gate(self):
        rec = SomEpisodeRecorder()
        rec.record_step("navigate", None, 92.0, url="https://teleionlabs.com/")
        rec.record_step("click", 2, 84.5, target_label="Computer-Use")
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as tmp:
            tmp_path = tmp.name
        try:
            rec.save_jsonl(tmp_path)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["verify-som", tmp_path, "--require-usable", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["chain_valid"])
            self.assertTrue(payload["episode_usable_at_floor"])
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_zero_hardcoded_magic_literals_ast_gate_on_som_episode(self):
        allowed = {0, 1, -1, 0.0, 1.0}
        source = (REPO_ROOT / "agenttape" / "som_episode.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        violations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                if node.value not in allowed:
                    violations.append((node.lineno, node.value))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
                if isinstance(node.operand, ast.Constant) and isinstance(node.operand.value, (int, float)):
                    if -node.operand.value not in allowed:
                        violations.append((node.lineno, -node.operand.value))
        self.assertEqual(violations, [])

    def test_zero_em_dash_and_no_binary_shield_language(self):
        parts = [
            "rule" + "book",
            "rule" + "boot",
            r"rule\s+" + "pack",
            r"contradiction\s+" + "shield",
            r"policy\s+" + "shield",
            r"binary\s+" + "shield",
            r"live\s+" + "approved",
            "approved" + r"\s+(?:items?|rules?|records?|policies|policy|sources?)",
        ]
        banned_re = re.compile("(" + "|".join(parts) + ")", re.IGNORECASE)
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            if path.name == "test_som_episode.py":
                continue
            if path.suffix in {".py", ".md", ".txt", ".json", ".toml", ".yml"}:
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("\u2014", content, f"Em-dash in {path.relative_to(REPO_ROOT)}")
                self.assertIsNone(banned_re.search(content), f"Banned phrase in {path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    unittest.main()
