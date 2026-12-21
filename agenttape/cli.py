"""Command-line interface: agenttape verify | stats | diff | verify-som."""

from __future__ import annotations

import argparse
import json
import sys

from .core import Tape, TapeFormatError, canonical_json, stats
from .diverge import first_divergence
from .som_episode import verify_som_episode


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="agenttape",
        description="Inspect agent tool-call and Computer-Use SoM tapes (JSONL): "
                    "schema check, stats, first divergence, and JCS chain check.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser(
        "verify", help="schema-check a tape; exit 1 if any problem")
    p_verify.add_argument("tape", help="path to a .jsonl tape")

    p_stats = sub.add_parser(
        "stats", help="print call/tool/error/byte counts for a tape")
    p_stats.add_argument("tape", help="path to a .jsonl tape")

    p_diff = sub.add_parser(
        "diff", help="print the first divergence between two tapes; "
                     "exit 1 if they differ")
    p_diff.add_argument("tape_a", help="path to tape A (.jsonl)")
    p_diff.add_argument("tape_b", help="path to tape B (.jsonl)")

    p_som = sub.add_parser(
        "verify-som",
        help="verify RFC 8785 JCS hash chain and 0..100 analog confidence on a "
             "Computer-Use Set-of-Mark JSONL episode")
    p_som.add_argument("episode", help="path to a SoM episode .jsonl file")
    p_som.add_argument("--usable-floor", type=float, default=None,
                       help="usable confidence floor on 0..100 scale (default: 70.0)")
    p_som.add_argument("--require-usable", action="store_true",
                       help="also exit 1 when any step is below usable-floor or requests human handoff")
    p_som.add_argument("--json", action="store_true", dest="as_json",
                       help="emit full verification receipt as JSON")

    args = parser.parse_args(argv)

    try:
        if args.command == "verify":
            return _cmd_verify(args.tape)
        if args.command == "stats":
            return _cmd_stats(args.tape)
        if args.command == "verify-som":
            return _cmd_verify_som(
                args.episode,
                usable_floor=args.usable_floor,
                require_usable=args.require_usable,
                as_json=args.as_json,
            )
        return _cmd_diff(args.tape_a, args.tape_b)
    except (TapeFormatError, OSError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1


def _cmd_verify_som(path, *, usable_floor=None, require_usable=False, as_json=False):
    summary = verify_som_episode(path, usable_floor_0_100=usable_floor)
    ok = summary["chain_valid"] and (not require_usable or summary["episode_usable_at_floor"])
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    if not summary["chain_valid"]:
        for problem in summary["problems"]:
            print("PROBLEM: %s" % problem)
        print("%s: INVALID JCS CHAIN (%d problems)" % (path, len(summary["problems"])))
        return 1
    print(
        "%s: OK (%d steps, mean=%.2f, min=%.2f, floor=%.2f, usable_at_floor=%s)"
        % (
            path,
            summary["step_count"],
            summary["mean_confidence_0_100"],
            summary["min_confidence_0_100"],
            summary["usable_floor_0_100"],
            summary["episode_usable_at_floor"],
        )
    )
    return 0 if ok else 1


def _cmd_verify(path):
    tape = Tape.load(path)
    problems = tape.validate()
    if problems:
        for problem in problems:
            print("PROBLEM: %s" % problem)
        print("%s: INVALID (%d problem%s in %d entr%s)"
              % (path, len(problems), "" if len(problems) == 1 else "s",
                 len(tape), "y" if len(tape) == 1 else "ies"))
        return 1
    print("%s: OK (%d entr%s, schema valid)"
          % (path, len(tape), "y" if len(tape) == 1 else "ies"))
    return 0


def _cmd_stats(path):
    tape = Tape.load(path)
    s = stats(tape)
    rows = [("n_calls", s["n_calls"]),
            ("n_errors", s["n_errors"]),
            ("n_tools", s["n_tools"]),
            ("approx_bytes", s["approx_bytes"])]
    width = max(len(k) for k, _ in rows)
    for key, val in rows:
        print("%-*s  %d" % (width, key, val))
    if s["per_tool"]:
        print("per-tool:")
        tool_width = max(len(t) for t in s["per_tool"])
        for tool, count in s["per_tool"].items():
            print("  %-*s  %d" % (tool_width, tool, count))
    return 0


def _cmd_diff(path_a, path_b):
    tape_a = Tape.load(path_a)
    tape_b = Tape.load(path_b)
    div = first_divergence(tape_a, tape_b)
    if div is None:
        print("identical (%d entr%s)"
              % (len(tape_a), "y" if len(tape_a) == 1 else "ies"))
        return 0
    print("first divergence at seq %d (reason: %s)" % (div.seq, div.reason))
    print("  a: %s" % _summarize(div.entry_a))
    print("  b: %s" % _summarize(div.entry_b))
    if div.detail:
        print(div.detail)
    return 1


def _summarize(entry):
    if entry is None:
        return "<no entry -- tape ended>"
    kind = entry.outcome.get("kind") if isinstance(entry.outcome, dict) \
        else "?"
    return "%s(%s) -> %s" % (entry.tool, canonical_json(entry.args), kind)
