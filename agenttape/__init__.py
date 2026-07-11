"""agenttape -- VCR + delta-debugger for agent tool-call loops.

Record every tool call an agent makes onto a JSONL *tape*, replay the tape
later with tools stubbed out (deterministic reruns without APIs), pinpoint
the first divergence between two runs, and ddmin-minimize a failing tape to
the smallest subsequence that still reproduces the failure.

Pure Python 3.9+ stdlib. Deterministic: no clocks, no randomness, no
network, no threads.
"""

from .core import (Entry, Tape, TapeFormatError, args_diff, canonical_json,
                   stats)
from .diverge import Divergence, first_divergence
from .minimize import minimize, minimize_prefix
from .record import Recorder
from .replay import Replayer, ReplayedToolError, TapeDivergence

__version__ = "0.1.0"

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
    "__version__",
]
