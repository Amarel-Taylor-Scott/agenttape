"""agenttape: VCR + delta-debugger for agent tool-call and Computer-Use SoM episodes.

Record every tool call or Set-of-Mark (SoM) Computer-Use action onto a JSONL
tape, replay the tape offline with tools stubbed out, pinpoint the first
divergence between two runs, ddmin-minimize a failing tape to its 1-minimal
reproducing core, and verify RFC 8785 JCS SHA-256 hash chains with continuous
0..100 analog step confidence.

Pure Python 3.9+ stdlib. Deterministic: no clocks, no randomness, no network.
"""

from .core import (Entry, Tape, TapeFormatError, args_diff, canonical_json,
                   stats)
from .diverge import Divergence, first_divergence
from .minimize import minimize, minimize_prefix
from .record import Recorder
from .replay import Replayer, ReplayedToolError, TapeDivergence
from .som_episode import (
    SomEpisodeRecorder,
    canonical_jcs_bytes,
    jcs_sha256_hex,
    load_som_episode_grid,
    load_som_episode_jsonl,
    verify_som_episode,
)

__version__ = "0.2.0"

__all__ = [
    "Entry",
    "Tape",
    "TapeFormatError",
    "canonical_json",
    "args_diff",
    "stats",
    "Recorder",
    "Replayer",
    "TapeDivergence",
    "ReplayedToolError",
    "Divergence",
    "first_divergence",
    "minimize",
    "minimize_prefix",
    "SomEpisodeRecorder",
    "canonical_jcs_bytes",
    "jcs_sha256_hex",
    "load_som_episode_grid",
    "load_som_episode_jsonl",
    "verify_som_episode",
    "__version__",
]
