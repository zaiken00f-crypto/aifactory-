"""Derive keep-segments from words and map source time to clip time."""

from __future__ import annotations

from dataclasses import dataclass

from clipforge_core.edl.schema import EdlWord, Segment


def build_segments(
    words: list[EdlWord],
    *,
    clip_start: float,
    clip_end: float,
    max_gap: float = 0.7,
    keep_gap: float = 0.3,
    edit_pad: float = 0.04,
    min_segment: float = 0.12,
) -> list[Segment]:
    """Compute keep-ranges for the live (non-deleted) words.

    * A pause longer than ``max_gap`` between two live words is shortened to ``keep_gap``.
    * Deleted words are removed with a tiny ``edit_pad`` so neighbouring consonants survive.
    * The first and last segments extend to the clip boundaries (which already include
      lead/tail padding into silence).
    """
    live = [w for w in words if not w.deleted]
    if not live:
        return []
    by_index = {w.index: w for w in words}
    segments: list[Segment] = []
    seg_start = min(clip_start, live[0].start)
    for prev, nxt in zip(live, live[1:], strict=False):
        gap = nxt.start - prev.end
        removed_between = any(
            by_index[i].deleted for i in range(prev.index + 1, nxt.index) if i in by_index
        )
        if removed_between:
            pad = min(edit_pad, max(0.0, gap) / 2)
            segments.append(Segment(src_start=seg_start, src_end=prev.end + pad))
            seg_start = nxt.start - pad
        elif gap > max_gap:
            segments.append(Segment(src_start=seg_start, src_end=prev.end + keep_gap / 2))
            seg_start = nxt.start - keep_gap / 2
    segments.append(Segment(src_start=seg_start, src_end=max(clip_end, live[-1].end)))
    return [s for s in segments if s.duration >= min_segment]


@dataclass(frozen=True)
class _Span:
    src_start: float
    src_end: float
    clip_start: float


class TimeMap:
    """Source-time <-> clip-time mapping for a list of keep-segments."""

    def __init__(self, segments: list[Segment]) -> None:
        self._spans: list[_Span] = []
        cursor = 0.0
        for seg in segments:
            self._spans.append(_Span(seg.src_start, seg.src_end, cursor))
            cursor += seg.duration
        self.duration = cursor

    def to_clip(self, t: float) -> float | None:
        """Clip time for a source time, or None when ``t`` falls in a removed range."""
        for span in self._spans:
            if span.src_start <= t <= span.src_end:
                return span.clip_start + (t - span.src_start)
        return None

    def to_clip_clamped(self, t: float) -> float:
        """Like ``to_clip`` but snaps removed ranges to the next kept frame."""
        for span in self._spans:
            if t < span.src_start:
                return span.clip_start
            if t <= span.src_end:
                return span.clip_start + (t - span.src_start)
        return self.duration

    def joins(self) -> list[float]:
        """Clip times where two segments meet (a jump cut in the picture)."""
        return [span.clip_start for span in self._spans[1:]]
