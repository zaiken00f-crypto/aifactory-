"""Assemble the first EDL revision for an accepted candidate."""

from __future__ import annotations

from clipforge_core.edl.edit import build_overlays, derive_segments
from clipforge_core.edl.schema import (
    Edl,
    EdlWord,
    Framing,
    FramingKey,
    Output,
    SourceRef,
)
from clipforge_core.edl.timeline import TimeMap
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
    context_seconds: float = 0.0,
) -> Edl:
    # Words around the clip are kept as deleted context, so the editor can extend the clip.
    lo, hi = first_word, last_word
    while lo > 0 and clip_start - words[lo - 1].start <= context_seconds:
        lo -= 1
    while hi < len(words) - 1 and words[hi + 1].end - clip_end <= context_seconds:
        hi += 1
    edl_words = [
        EdlWord(
            index=i,
            text=words[i].text,
            start=words[i].start,
            end=words[i].end,
            deleted=not first_word <= i <= last_word,
        )
        for i in range(lo, hi + 1)
    ]
    # Same derivation the editor uses, so re-saving an untouched clip changes nothing.
    segments = derive_segments(edl_words, src_duration) if edl_words else []
    overlays = build_overlays(hook_text, cta_text, TimeMap(segments).duration)
    width, height = ASPECTS[aspect]
    return Edl(
        source=SourceRef(video_id=video_id, width=src_width, height=src_height, duration=src_duration),
        segments=segments,
        words=edl_words,
        framing=Framing(keys=framing_keys),
        overlays=overlays,
        output=Output(aspect=aspect, width=width, height=height),
    )
