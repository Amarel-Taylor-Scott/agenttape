---
name: agenttape
description: Pure-stdlib Python VCR recorder, Computer-Use Set-of-Mark (SoM) action-episode recorder, RFC 8785 JCS hash-chain verifier, offline replayer, first-divergence localizer, and Zeller-Hildebrandt ddmin tape minimizer.
---

# agenttape

Use this skill when recording agent tool calls or Computer-Use Set-of-Mark (`SoM`) action episodes to deterministic JSONL tapes, verifying RFC 8785 JCS SHA-256 hash chains and `0-100` analog step confidence (`70.0` default usable floor), replaying tool-call loops offline without live API calls, pinpointing the first divergence between two runs, or minimizing a failing trace into a verified 1-minimal reproducing core via `ddmin`.

## Core API and CLI

```python
from agenttape import (
    Recorder, Replayer, Tape, first_divergence, minimize, minimize_prefix, stats,
    SomEpisodeRecorder, verify_som_episode,
)
```

```bash
agenttape verify run.jsonl
agenttape stats run.jsonl
agenttape diff run_a.jsonl run_b.jsonl
agenttape verify-som cu_episode.jsonl --usable-floor 70 --json
```

## Continuous `0-100` Analog Confidence & Set-of-Mark Episodes (`v0.2.0`)

- `SomEpisodeRecorder` records each Computer-Use action (`navigate`, `click`, `type`, `scroll`, `select`, `observe`, `halt_handoff`) with OS-14 secret redaction, continuous `step_confidence_0_100` anchored at `default_usable_confidence_0_100 = 70.0` ([agenttape/config/som_episode_grid.json](agenttape/config/som_episode_grid.json)), `manifold_band` (`usable_primary`, `retained_subfloor_manifold`, or `human_handoff_required`), and chained RFC 8785 JCS SHA-256 digests (`prev_hash` -> `entry_hash`).
- Call `rec.to_tool_tape()` to convert any Computer-Use SoM episode directly into a standard `agenttape.Tape` so `minimize(tape, fails)` (`ddmin`) shrinks long GUI failures to their minimal reproducing Set-of-Mark steps.
- `Replayer(..., mode="fuzzy", threshold=0.9)` logs exact sequence-similarity ratios in `.substitutions` so argument drift is tracked continuously.

## Ecosystem Links

- [org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator): MIT pure-stdlib Org Brain workspace generator, `0-100` analog contention engine, Computer-Use screen harvester, and STDIO/HTTP MCP server.
- [replay-diff-kit](https://github.com/Amarel-Taylor-Scott/replay-diff-kit): MIT deterministic simulation and Computer-Use JCS tape divergence bisector.
- [Computer-Use 0-100% Onboarding Hub](https://app.teleionlabs.com/computer-use): Zero-API screen harvester recipe builder and Pre-Click `70%` Confidence Co-Pilot.
- [Teleion Labs](https://teleionlabs.com/): Free hosted remote MCP Org Brain with vector search, knowledge graphs, and [Analog Contention Grader](https://teleionlabs.com/grader).

## Reference Files

- Overview and API: [README.md](README.md)
- Declarative SoM episode grid: [agenttape/config/som_episode_grid.json](agenttape/config/som_episode_grid.json)
- LLM context index: [llms.txt](llms.txt)
- Academic citations and lineage: [ATTRIBUTION_AND_PRIOR_ART.md](ATTRIBUTION_AND_PRIOR_ART.md)
- License: [LICENSE](LICENSE)
