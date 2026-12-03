"""Assemble the first EDL revision for an accepted candidate."""

from __future__ import annotations

from clipforge_core.edl.schema import (
    Edl,
    EdlWord,
    Framing,
    FramingKey,
    Output,
    Overlay,
    SourceRef,
)
from clipforge_core.edl.timeline import TimeMap, build_segments
from clipforge_core.transcript.models import Word

ASPECTS: dict[str, tuple[int, int]] = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}


def build_edl(
    *,
    video_id: str,
    src_width: int,
    src_height: int,
    src_duration: float,
    words: list[Word],
    first_word: int,
    last_word: int,
    clip_start: float,
    clip_end: float,
    framing_keys: list[FramingKey],
    hook_text: str,
    cta_text: str,
    aspect: str = "9:16",
) -> Edl:
    edl_words = [
        EdlWord(index=i, text=words[i].text, start=words[i].start, end=words[i].end)
        for i in range(first_word, last_word + 1)
    ]
    segments = build_segments(edl_words, clip_start=clip_start, clip_end=min(clip_end, src_duration))
    duration = TimeMap(segments).duration
    overlays: list[Overlay] = []
    if hook_text.strip():
        overlays.append(Overlay(kind="hook", text=hook_text.strip(), start=0.0, duration=min(2.4, duration)))
    if cta_text.strip() and duration > 8:
        overlays.append(Overlay(kind="cta", text=cta_text.strip(), start=None, duration=2.6))
    width, height = ASPECTS[aspect]
    return Edl(
        source=SourceRef(video_id=video_id, width=src_width, height=src_height, duration=src_duration),
        segments=segments,
        words=edl_words,
        framing=Framing(keys=framing_keys),
        overlays=overlays,
        output=Output(aspect=aspect, width=width, height=height),  # type: ignore[arg-type]
    )
