# agenttape

> **A VCR + delta-debugger for agent tool-call loops.** Record every tool call
> an agent makes onto a *tape* (JSONL). Replay the tape later with the tools
> stubbed out — deterministic reruns without hitting a single API. When a rerun
> drifts, get the exact **first divergence** (seq, reason, unified diff). When
> a tape fails, **minimize** it with classic ddmin to the smallest subsequence
> that still reproduces the failure. Pure Python 3.9+ stdlib, zero dependencies.

## Why

Agent bugs are miserable to reproduce: the failure sat 300 tool calls deep, the
API responses that triggered it are gone, and rerunning costs money and gives
you a *different* trajectory. agenttape attacks that directly:

- **Reproduce without APIs.** A tape captures every call's args and outcome
  (including exceptions). `Replayer` serves the recorded outcomes back to your
  unchanged agent code, so the rerun is exact, free, and offline.
- **Localize instead of skim.** `first_divergence` compares two runs and hands
  you the earliest position they differ and why (`tool` / `args` / `outcome` /
  `length`) — no eyeballing two 400-line logs.
- **Shrink before you read.** `minimize` runs ddmin over the tape: a 400-call
  failing run becomes the 3 calls that actually matter, verified 1-minimal,
  before you read a single log line. (That exact 400→3 case is in the test
  suite and the quickstart below.)

**Relationship to sibling projects** — these do *static* analysis of traces;
agenttape is the *dynamic* half (replay, divergence localization, ddmin):

- [agent-trace-validator](https://github.com/Amarel-Taylor-Scott/agent-trace-validator) — static schema/consistency validation of agent traces.
- [agent-trace-scorer](https://github.com/Amarel-Taylor-Scott/agent-trace-scorer) — static quality scoring of agent traces.

## Install

```bash
pip install agenttape        # zero dependencies, stdlib only
# or just vendor the package directory — it is self-contained
```

## Quickstart

**1. Record.** Wrap your real tools; run your agent as usual. Every call lands
on the tape (args canonicalized as sorted-key JSON; exceptions captured as
error outcomes *and* re-raised so your agent sees them normally).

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

**2. Replay offline.** Same agent code, tools stubbed by the tape. No network,
no keys, byte-identical outcomes.

```python
tape = Tape.load("run.jsonl")
replayer = Replayer(tape)                  # mode="strict"
assert agent(replayer.wrapped()) == status # served entirely from the tape
```

**3. Change something — replay pinpoints exactly where.**

```python
replayer = Replayer(tape)
agent(replayer.wrapped(), q="python VCR")   # drifted arg
# TapeDivergence: args mismatch at seq 0 for tool 'search'
# --- expected-args
# +++ actual-args
#    {
# -    "q": "python vcr"
# +    "q": "python VCR"
#    }
```

Or compare two recorded runs directly:

```python
from agenttape import first_divergence
d = first_divergence(tape_v1, tape_v2)
print(d.seq, d.reason)      # e.g. 0 'args'  (None if identical)
```

Tolerant reruns (prompts drift a little): `Replayer(tape, mode="fuzzy",
threshold=0.9)` accepts args whose canonical JSON is ≥ 90% similar
(`difflib.SequenceMatcher` ratio) and logs each inexact match in
`.substitutions` as `(seq, ratio)`; larger drift still raises.

**4. Minimize a failing tape.** Give `minimize` any deterministic predicate
`fails(tape) -> bool`; it returns a 1-minimal failing subsequence.

```python
from agenttape import minimize

def fails(t):                       # toy predicate: the bad trio is present
    tools = [e.tool for e in t]
    return ("open_file" in tools and "write_file" in tools
            and "close_file" in tools)

core = minimize(big_tape, fails)    # 400 entries in ...
[(e.seq, e.tool) for e in core]     # [(41, 'open_file'), (199, 'write_file'),
                                    #  (350, 'close_file')] ... 3 entries out
```

In real use, `fails` typically replays the candidate tape through your agent
and checks for the bad behavior.

**CLI:**

```bash
agenttape verify run.jsonl        # schema check; exit 1 on problems
agenttape stats  run.jsonl        # calls / errors / per-tool table / bytes
agenttape diff   a.jsonl b.jsonl  # first divergence or "identical"; exit 1 if differ
```

## Tape format

One canonical-JSON object per line:

```json
{"args":{"q":"python vcr"},"outcome":{"kind":"value","value":{"hits":["python vcr-top-hit"]}},"seq":0,"tool":"search"}
```

`outcome` is `{"kind":"value","value":...}` or
`{"kind":"error","type":"KeyError","message":"'missing'"}`. An optional
`meta` dict carries caller-provided annotations (e.g. a timestamp *you*
supply via `Recorder(tools, meta=...)` — agenttape never reads a clock).

## API

| Name | What it does |
|---|---|
| `Entry(seq, tool, args, outcome, meta=None)` | One tape record. Constructors `Entry.value(...)` / `Entry.error(...)`; `to_dict` / `to_json` / `from_dict` / `from_json`. |
| `Tape(entries=None)` | List of entries. `Tape.load(path)` / `tape.save(path)` (JSONL), `append`, iteration, `len`, indexing; slicing returns a `Tape`. |
| `tape.validate()` | List of schema problems (empty = valid): seq gaps, bad/unknown outcome kinds, non-dict or non-JSON-able args, bad meta. |
| `Recorder(tools, meta=None)` | `.wrapped()` → dict of same-named callables that run the real tool and append an entry to `.tape`; exceptions are recorded then re-raised. Keyword arguments only; args/returns must be JSON-able (checked up front for args — the tool is not called if they aren't). |
| `Replayer(tape, mode="strict", threshold=0.9)` | `.wrapped(tool_names=None)` → stub callables serving recorded outcomes **in order**. Strict: tool + canonical args must match, else `TapeDivergence`. Fuzzy: same tool, args within `SequenceMatcher` ratio ≥ threshold; accepted drift recorded in `.substitutions`. Error outcomes raise `ReplayedToolError(type_name, message)`. `.position` = next entry index. |
| `TapeDivergence` | Exception carrying `.seq`, `.expected` (`(tool, args)` or `None` if the tape was exhausted), `.actual`, `.diff` (unified diff of canonical-JSON args). |
| `ReplayedToolError` | Replay of a recorded error; `.type_name` is the *original* exception class name, `.message` the original message. The original class is not reconstructed. |
| `first_divergence(tape_a, tape_b)` | Earliest differing position as a `Divergence(seq, reason, entry_a, entry_b, detail)` with reason `"tool"` / `"args"` / `"outcome"` / `"length"`, or `None` if identical. `meta` and the entries' own `seq` fields are ignored. |
| `minimize(tape, fails)` | ddmin: 1-minimal failing subsequence (order and original `seq` numbers preserved). Raises `ValueError` if `fails(tape)` is not True. |
| `minimize_prefix(tape, fails)` | Shortest failing *prefix* via binary search — O(log n) predicate calls, but requires `fails` to be monotone over prefixes (once a prefix fails, all longer prefixes fail). |
| `stats(tape)` | `{"n_calls", "per_tool", "n_errors", "n_tools", "approx_bytes"}` — `approx_bytes` equals the saved JSONL file size exactly. |
| `canonical_json(obj)` | The compact sorted-key JSON used everywhere for matching and comparison. |

## How ddmin works

`minimize` is Zeller & Hildebrandt's *delta debugging* over the entry list.
Split the tape into `n` contiguous chunks; if any chunk alone still fails,
recurse into it; else if any complement (tape minus one chunk) still fails,
keep the complement; else double `n` (finer granularity) and repeat until
chunks are single entries. agenttape then runs an explicit final pass that
tries deleting each remaining entry one at a time, looping until no single
deletion still fails — so the returned tape is *verified* 1-minimal, not just
assumed to be. Cost is roughly O(n²) predicate calls in the worst case;
`minimize_prefix` is the O(log n) shortcut when your predicate is monotone
("the damage is done by call k").

## Guarantees, mapped to tests

Every claim above is pinned by the suite (`python3 -m unittest discover -s tests -v`, 63 tests):

| Guarantee | Test |
|---|---|
| Recording runs the real tool, appends contiguous seqs, re-raises captured exceptions | `test_record.py` (`test_real_tools_called...`, `test_exception_recorded...`) |
| JSONL roundtrip preserves everything (unicode, nesting, nulls, meta) | `test_tape.py::test_save_load_roundtrip_unicode_nested_null` |
| Strict replay = identical outcomes, zero real-tool invocations | `test_replay.py::test_identical_rerun_serves_identical_outcomes_zero_real_calls` |
| Divergences carry correct seq + a diff naming both values; extra calls past the tape end are clear errors | `test_replay.py` (`test_changed_arg...`, `test_extra_call_past_end...`) |
| Fuzzy accepts small drift (logged with ratio), rejects large drift, boundary is `>= threshold` | `test_replay.py::TestFuzzyReplay` |
| `first_divergence`: correct seq + reason for all four reasons, earliest wins, meta ignored | `test_divergence.py` |
| `minimize` returns a verified 1-minimal, order-preserving core (incl. 20 seeded random tapes with planted 1–4-entry cores) | `test_minimize.py::TestDdmin` |
| `minimize_prefix` returns the exact shortest failing prefix (off-by-one checked) | `test_minimize.py::TestMinimizePrefix` |
| `validate` catches seq gaps, unknown outcome kinds, non-serializable args | `test_tape.py::TestValidate` |
| CLI exit codes and output for verify / stats / diff | `test_cli.py` (subprocess) |
| `stats` counts and exact byte size | `test_stats.py` |

## Limitations

Honest edges — by design, not roadmap accidents:

- **In-order replay only.** The replayer serves entries strictly in recorded
  order; agents that reorder concurrent tool calls between runs will diverge
  even if the *set* of calls is identical. There is no concurrency-aware
  matching.
- **Fuzzy matching is lexical, not semantic.** The ratio is
  `difflib.SequenceMatcher` over canonical-JSON strings. `"NYC"` vs
  `"New York City"` is a large lexical drift no matter how synonymous.
- **ddmin needs a deterministic predicate.** If `fails` flips answers on the
  same tape (flaky checks, hidden state), `minimize`'s result is meaningless.
  Same for `minimize_prefix`, which additionally requires monotonicity.
- **Everything on a tape must be JSON-able.** Tool args and return values are
  canonicalized through JSON (tuples become lists; sets/objects are rejected
  with `TypeError`).
- **Wrapped tools take keyword arguments only** — positional args have no
  canonical names to record.
- **Replayed errors are stand-ins.** `ReplayedToolError` carries the original
  type *name* and message; `except KeyError:` in your agent will not catch a
  replayed KeyError — match on `exc.type_name` instead.
- Tapes from `minimize` keep their original `seq` numbers (that's the
  provenance you want), so `validate()` will — intentionally — report seq gaps
  on them.

## Ecosystem and Org Brain Integration

- **[org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator)** (MIT): Pure-stdlib Org Brain workspace generator, `0-100` analog contention engine, RFC 8785 JCS delta-pack sync, and STDIO/HTTP MCP server.
- **[replay-diff-kit](https://github.com/Amarel-Taylor-Scott/replay-diff-kit)** (MIT): Deterministic state-hash divergence bisector and JSON snapshot delta viewer.
- **[Teleion Labs](https://teleionlabs.com/)**: Free hosted remote MCP Org Brain with vector search, knowledge graphs, and interactive [Context Grader](https://app.teleionlabs.com/grader).
- See [SKILL.md](SKILL.md), [llms.txt](llms.txt), and [ATTRIBUTION_AND_PRIOR_ART.md](ATTRIBUTION_AND_PRIOR_ART.md) for agent integration and academic citations.

## License

MIT © 2026 Amarel Taylor Scott
