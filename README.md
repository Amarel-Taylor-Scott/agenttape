# agenttape

> **A VCR + delta-debugger for agent tool-call and Computer-Use Set-of-Mark (`SoM`) episodes.** Record every tool call or Set-of-Mark GUI action an agent makes onto a JSONL *tape*. Replay the tape later with tools stubbed out for deterministic reruns without hitting a single API. Verify tamper-evident RFC 8785 JCS SHA-256 hash chains and continuous `0-100` analog step confidence (`70.0` default usable floor). When a rerun drifts, get the exact **first divergence** (`seq`, `reason`, unified diff). When a tape fails, **minimize** it with classic `ddmin` to the smallest subsequence that still reproduces the failure. Pure Python 3.9+ stdlib, zero dependencies.

## Why

Agent bugs are hard to reproduce: the failure sat 300 tool calls or GUI clicks deep, the API responses that triggered it are gone, and rerunning costs money and gives you a *different* trajectory. `agenttape` solves that directly:

- **Reproduce without APIs.** A tape captures every call's args and outcome (including exceptions). `Replayer` serves the recorded outcomes back to your unchanged agent code, so the rerun is exact, free, and offline.
- **Record Computer-Use Set-of-Mark (`SoM`) episodes (`v0.2.0`).** `SomEpisodeRecorder` records `navigate`, `click`, `type`, `scroll`, `select`, `observe`, and `halt_handoff` steps with OS-14 secret redaction, `0-100` `step_confidence_0_100` (`70.0` default usable floor), and RFC 8785 JCS SHA-256 hash chaining (`prev_hash` -> `entry_hash`), then converts directly via `.to_tool_tape()` for offline replay and `ddmin` shrinking.
- **Localize instead of skim.** `first_divergence` compares two runs and hands you the earliest position they differ and why (`tool` / `args` / `outcome` / `length`), without eyeballing two 400-line logs.
- **Shrink before you read.** `minimize` runs `ddmin` over the tape: a 400-call failing run becomes the 3 calls that actually matter, verified 1-minimal, before you read a single log line.

**Relationship to sibling projects** (static trace analysis vs. dynamic replay and `ddmin`):

- [agent-trace-validator](https://github.com/Amarel-Taylor-Scott/agent-trace-validator): static schema/consistency validation of agent traces.
- [agent-trace-scorer](https://github.com/Amarel-Taylor-Scott/agent-trace-scorer): static quality scoring of agent traces.

## Install

```bash
pip install agenttape        # zero dependencies, stdlib only
# or vendor the package directory directly; it is self-contained
```

## Quickstart

**1. Record tool calls.** Wrap your real tools; run your agent as usual. Every call lands on the tape (args canonicalized as sorted-key JSON; exceptions captured as error outcomes *and* re-raised so your agent sees them normally).

```python
from agenttape import Recorder, Replayer, Tape, TapeDivergence

def search(q):
    return {"hits": [q + "-top-hit"]}

def fetch(url):
    return {"status": 200, "body": "<html>...</html>"}

def agent(tools, q="python vcr"):
    hits = tools["search"](q=q)["hits"]
    page = tools["fetch"](url="https://example.org/" + hits[0])
    return page["status"]

rec = Recorder({"search": search, "fetch": fetch})
status = agent(rec.wrapped())     # real tools actually run here
rec.tape.save("run.jsonl")
```

**2. Replay offline.** Same agent code, tools stubbed by the tape. No network, no keys, byte-identical outcomes.

```python
tape = Tape.load("run.jsonl")
replayer = Replayer(tape)                  # mode="strict"
assert agent(replayer.wrapped()) == status # served entirely from the tape
```

**3. Record and verify a Computer-Use Set-of-Mark (`SoM`) episode (`v0.2.0`).**

```python
from agenttape import SomEpisodeRecorder, verify_som_episode

som = SomEpisodeRecorder()  # default_usable_confidence_0_100 = 70.0
som.record_step("navigate", None, 96.5, url="https://teleionlabs.com/computer-use")
som.record_step("click", 4, 88.0, target_label="Run Pre-Click Check", args={"button": "left"})
som.save_jsonl("cu_episode.jsonl")

summary = verify_som_episode("cu_episode.jsonl")
assert summary["chain_valid"] is True
assert summary["episode_usable_at_floor"] is True

tool_tape = som.to_tool_tape()  # ready for Replayer, first_divergence, and minimize (ddmin)
```

**4. Minimize a failing tape with `ddmin`.** Give `minimize` any deterministic predicate `fails(tape) -> bool`; it returns a verified 1-minimal failing subsequence.

```python
from agenttape import minimize

def fails(t):
    tools = [e.tool for e in t]
    return ("open_file" in tools and "write_file" in tools and "close_file" in tools)

core = minimize(big_tape, fails)
```

**CLI:**

```bash
agenttape verify run.jsonl                                # schema check; exit 1 on problems
agenttape stats  run.jsonl                                # calls / errors / per-tool table / bytes
agenttape diff   a.jsonl b.jsonl                          # first divergence or "identical"
agenttape verify-som cu_episode.jsonl --usable-floor 70   # RFC 8785 JCS chain + 0-100 confidence check
```

## API

| Name | What it does |
|---|---|
| `Entry(seq, tool, args, outcome, meta=None)` | One tape record. Constructors `Entry.value(...)` / `Entry.error(...)`; `to_dict` / `to_json` / `from_dict` / `from_json`. |
| `Tape(entries=None)` | List of entries. `Tape.load(path)` / `tape.save(path)` (JSONL), `append`, iteration, `len`, indexing; slicing returns a `Tape`. |
| `tape.validate()` | List of schema problems (empty = valid): seq gaps, bad/unknown outcome kinds, non-dict or non-JSON-able args, bad meta. |
| `Recorder(tools, meta=None)` | `.wrapped()` returns dict of same-named callables that run the real tool and append an entry to `.tape`; exceptions are recorded then re-raised. Keyword arguments only; args/returns must be JSON-able (checked up front for args so the tool is not called if they are not). |
| `Replayer(tape, mode="strict", threshold=0.9)` | `.wrapped(tool_names=None)` returns stub callables serving recorded outcomes in order. Fuzzy mode accepts `SequenceMatcher` ratio `>= threshold` and logs `(seq, ratio)` in `.substitutions`. |
| `first_divergence(tape_a, tape_b)` | Earliest differing position as `Divergence(seq, reason, entry_a, entry_b, detail)` with reason `"tool"` / `"args"` / `"outcome"` / `"length"`, or `None` if identical. |
| `minimize(tape, fails)` | `ddmin`: verified 1-minimal failing subsequence (order and original `seq` numbers preserved). |
| `minimize_prefix(tape, fails)` | Shortest failing prefix via `O(log n)` binary search for monotone failure predicates. |
| `SomEpisodeRecorder(usable_floor_0_100=None)` | Records Computer-Use Set-of-Mark steps with OS-14 secret redaction, `0-100` analog confidence (`70.0` default floor), RFC 8785 JCS SHA-256 hash chaining, `.save_jsonl()`, and `.to_tool_tape()`. |
| `verify_som_episode(entries_or_path)` | Verifies RFC 8785 JCS hash-chain linkage and returns `0-100` analog episode metrics (`mean_confidence_0_100`, `min_confidence_0_100`, `episode_usable_at_floor`, `summary_sha256`). |
| `stats(tape)` | `{"n_calls", "per_tool", "n_errors", "n_tools", "approx_bytes"}` where `approx_bytes` equals the saved JSONL file size exactly. |

## Limitations

Honest edges by design:

- **In-order replay only.** The replayer serves entries strictly in recorded order; concurrent tool calls reordered between runs will diverge.
- **Fuzzy matching is lexical, not semantic.** The ratio is `difflib.SequenceMatcher` over canonical-JSON strings.
- **`ddmin` requires a deterministic predicate.** Flaky predicates produce meaningless reductions.
- **Everything on a tape must be JSON-able, and wrapped tools take keyword arguments only.**
- **Replayed errors are stand-ins (`ReplayedToolError`).** Match on `exc.type_name` rather than catching the original exception class.
- **Tapes from `minimize` preserve original `seq` numbers for provenance**, so `validate()` intentionally reports seq gaps on minimized subsets.

## Ecosystem and Org Brain Integration

- **[org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator)** (MIT): Pure-stdlib Org Brain workspace generator, `0-100` analog contention engine, Computer-Use screen harvester, RFC 8785 JCS delta-pack sync, and STDIO/HTTP MCP server.
- **[replay-diff-kit](https://github.com/Amarel-Taylor-Scott/replay-diff-kit)** (MIT): Deterministic state-hash and Computer-Use JCS tape divergence bisector.
- **[Computer-Use 0-100% Onboarding Hub](https://app.teleionlabs.com/computer-use)**: Zero-API screen harvester recipe builder and Pre-Click `70%` Confidence Co-Pilot.
- **[Teleion Labs](https://teleionlabs.com/)**: Free hosted remote MCP Org Brain with vector search, knowledge graphs, and [Analog Contention Grader](https://teleionlabs.com/grader).
- See [SKILL.md](SKILL.md), [llms.txt](llms.txt), and [ATTRIBUTION_AND_PRIOR_ART.md](ATTRIBUTION_AND_PRIOR_ART.md) for agent integration and academic citations.

## License

MIT (c) 2026 Amarel Taylor Scott
