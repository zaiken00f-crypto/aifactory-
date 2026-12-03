"""Render a transcript as compact numbered lines for an LLM.

The model never sees or returns timestamps it must be trusted on: it references line
ids, and code maps them back to word timings. The ``[mm:ss]`` stamp is informational,
so the model can judge clip length.
"""

from __future__ import annotations

from clipforge_core.signals import Signals
from clipforge_core.transcript.models import Line


def _stamp(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def render_lines(
    lines: list[Line],
    signals: Signals | None = None,
    *,
    pause_marker_at: float = 1.5,
) -> str:
    """One line per transcript line: ``L0042 [12:31] S1: text``.

    The speaker tag is printed only when the speaker changes. A ``<pause 2.1s>`` marker
    precedes a line that follows a long gap; ``<loud>`` flags lines whose audio energy is
    in the top few percent (laughter, raised voices).
    """
    loud_at = signals.loud_threshold() if signals else None
    out: list[str] = []
    prev: Line | None = None
    for line in lines:
        if prev is not None and line.start - prev.end >= pause_marker_at:
            out.append(f"<pause {line.start - prev.end:.1f}s>")
        speaker = ""
        if line.speaker and (prev is None or prev.speaker != line.speaker):
            speaker = f" {line.speaker}:"
        loud = ""
        if signals and loud_at is not None:
            energy = signals.mean_energy(line.start, line.end)
            if energy is not None and energy >= loud_at:
                loud = " <loud>"
        out.append(f"{line.label} [{_stamp(line.start)}]{speaker}{loud} {line.text}")
        prev = line
    return "\n".join(out)


def estimate_tokens(text: str) -> int:
    """Rough upper-bound token estimate used for windowing and pre-call budget checks.

    Cyrillic text tokenises to noticeably more tokens per character than English, so the
    divisor is deliberately conservative. Exact usage is recorded from provider responses.
    """
    return max(1, len(text) // 2)


def window_lines(lines: list[Line], *, max_tokens: int, overlap_lines: int = 12) -> list[list[Line]]:
    """Split lines into overlapping windows that each stay under ``max_tokens``."""
    if not lines:
        return []
    windows: list[list[Line]] = []
    start = 0
    while start < len(lines):
        budget = max_tokens
        end = start
        while end < len(lines):
            cost = estimate_tokens(lines[end].text) + 12
            if cost > budget and end > start:
                break
            budget -= cost
            end += 1
        windows.append(lines[start:end])
        if end >= len(lines):
            break
        start = max(end - overlap_lines, start + 1)
    return windows
