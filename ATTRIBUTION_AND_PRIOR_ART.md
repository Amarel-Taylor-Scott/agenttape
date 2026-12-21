# Attribution and Prior Art

`agenttape` is a clean-room, zero-dependency Python implementation inspired by foundational work in automated debugging, deterministic record/replay, and agent evaluation:

1. **Delta Debugging (`ddmin`)**: Andreas Zeller and Ralf Hildebrandt, *"Simplifying and Isolating Failure-Inducing Input"*, IEEE Transactions on Software Engineering, Vol. 28, No. 2 (2002), pp. 183-200. The `minimize()` algorithm implements classic chunk/complement reduction followed by a verified 1-minimal single-entry deletion pass.
2. **Monotone Prefix Bisection**: Binary-search failure localization over ordered execution traces (`minimize_prefix()`), standard in regression bisection (`git bisect`) and deterministic trace analysis.
3. **VCR / Cassette Record-and-Replay Testing**: Inspired by HTTP/RPC record-and-replay testing libraries such as Ruby `vcr` and Python `vcrpy`, adapted specifically for canonical-JSON agent tool-call envelopes with exception fidelity.
4. **Canonical JSON Serialization**: Deterministic sorted-key compact JSON encoding aligned with canonical representation principles (IETF RFC 8785 JCS).

## Related Open-Source Tools

- [org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator) (MIT): Self-contained Org Brain workspaces, 0-100 analog epistemic scoring, and RFC 8785 JCS delta sync.
- [replay-diff-kit](https://github.com/Amarel-Taylor-Scott/replay-diff-kit) (MIT): Deterministic FNV-1a state-hash divergence bisector and snapshot delta viewer.
- [Teleion Labs](https://teleionlabs.com/): Free hosted remote MCP Org Brain.

No external library code is vendored in this repository. All source code is MIT-licensed.
