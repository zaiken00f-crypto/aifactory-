"""Candidate schemas returned by the LLM steps and the code that turns them into clips.

The models reference transcript line ids only. Boundaries, durations, de-duplication and
the final 0-100 score are computed here, deterministically.

Windowing, word-boundary snapping and overlap de-duplication follow the approach of
mutonby/openshorts ``clip_selection.py`` (MIT), re-implemented for line-id references.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from clipforge_core.signals import Signals
from clipforge_core.transcript.models import Line, Word

# --- LLM contracts -----------------------------------------------------------------


class Chapter(BaseModel):
    title: str
    start_line: int
    end_line: int


class RawCandidate(BaseModel):
    start_line: int
    end_line: int
    title: str
    reason: str
    score: int = Field(description="0-100 first-pass estimate of short-form potential")


class UnderstandOutput(BaseModel):
    """First pass: cheap model, compressed transcript in, structure + raw candidates out."""

    language: str
    summary: str
    chapters: list[Chapter]
    candidates: list[RawCandidate]


CRITERIA: tuple[str, ...] = (
    "hook",  # strength of the first 3 seconds
    "standalone",  # understandable without the rest of the episode
    "emotion",  # emotional peak or conflict
    "payoff",  # the thought completes and lands
    "pace",  # tempo and density of speech
    "length_fit",  # duration suits the platforms
    "loop",  # rewatch / loop potential
    "debate",  # likely to trigger comments and disagreement
)


class CriteriaScores(BaseModel):
    hook: int
    standalone: int
    emotion: int
    payoff: int
    pace: int
    length_fit: int
    loop: int
    debate: int


class PlatformCopy(BaseModel):
    title: str
    description: str
    hashtags: list[str]


class RankedClip(BaseModel):
    candidate_id: str
    scores: CriteriaScores
    hook_text: str
    why: str
    youtube_shorts: PlatformCopy
    tiktok: PlatformCopy
    reels: PlatformCopy


class RankOutput(BaseModel):
    """Second pass: strong model compares the whole shortlist at once."""

    clips: list[RankedClip]


# --- Deterministic post-processing -------------------------------------------------


class Boundaries(BaseModel):
    start: float
    end: float
    first_word: int
    last_word: int

    @property
    def duration(self) -> float:
        return self.end - self.start


def resolve_boundaries(
    start_line: int,
    end_line: int,
    lines: list[Line],
    words: list[Word],
    *,
    lead: float = 0.15,
    tail: float = 0.35,
) -> Boundaries | None:
    """Map a line range to source times, padding into the surrounding silence.

    Padding never eats more than half of the gap to the neighbouring word, so a clip
    cannot start or end inside someone else's speech.
    """
    if not lines or not words:
        return None
    lo = max(0, min(start_line, end_line))
    hi = min(len(lines) - 1, max(start_line, end_line))
    if lo > hi:
        return None
    first = lines[lo].first_word
    last = lines[hi].last_word
    gap_before = words[first].start - (words[first - 1].end if first > 0 else 0.0)
    gap_after = words[last + 1].start - words[last].end if last + 1 < len(words) else tail * 2
    start = words[first].start - min(lead, max(0.0, gap_before) / 2)
    end = words[last].end + min(tail, max(0.0, gap_after) / 2)
    return Boundaries(start=max(0.0, start), end=end, first_word=first, last_word=last)


def overlap_ratio(a: Boundaries, b: Boundaries) -> float:
    inter = min(a.end, b.end) - max(a.start, b.start)
    shorter = min(a.duration, b.duration)
    return max(0.0, inter) / shorter if shorter > 0 else 0.0


class ResolvedCandidate(BaseModel):
    raw: RawCandidate
    bounds: Boundaries
    text: str


def resolve_candidates(
    raw: list[RawCandidate],
    lines: list[Line],
    words: list[Word],
    *,
    min_seconds: float,
    max_seconds: float,
    max_overlap: float = 0.5,
    limit: int | None = None,
) -> list[ResolvedCandidate]:
    """Validate, bound, de-duplicate and order raw candidates by first-pass score."""
    resolved: list[ResolvedCandidate] = []
    for cand in sorted(raw, key=lambda c: c.score, reverse=True):
        bounds = resolve_boundaries(cand.start_line, cand.end_line, lines, words)
        if bounds is None or not (min_seconds <= bounds.duration <= max_seconds):
            continue
        if any(overlap_ratio(bounds, kept.bounds) > max_overlap for kept in resolved):
            continue
        text = " ".join(w.text for w in words[bounds.first_word : bounds.last_word + 1])
        resolved.append(ResolvedCandidate(raw=cand, bounds=bounds, text=text))
        if limit is not None and len(resolved) >= limit:
            break
    return resolved


DEFAULT_WEIGHTS: dict[str, float] = {
    "hook": 0.24,
    "standalone": 0.16,
    "emotion": 0.14,
    "payoff": 0.14,
    "pace": 0.08,
    "length_fit": 0.08,
    "loop": 0.06,
    "debate": 0.10,
}


def virality_score(scores: CriteriaScores, weights: dict[str, float] | None = None) -> int:
    """Weighted 0-100 total from eight 0-10 criteria. The total is never asked of the model."""
    w = weights or DEFAULT_WEIGHTS
    total_weight = sum(w.get(name, 0.0) for name in CRITERIA)
    if total_weight <= 0:
        return 0
    values: dict[str, int] = scores.model_dump()
    acc = sum(max(0, min(10, values[name])) * w.get(name, 0.0) for name in CRITERIA)
    return round(acc / total_weight * 10)


def pause_seconds(bounds: Boundaries, signals: Signals) -> float:
    """Total detected silence inside the clip; shown in the UI as removable dead air."""
    total = 0.0
    for s, e in signals.silences:
        total += max(0.0, min(e, bounds.end) - max(s, bounds.start))
    return total
