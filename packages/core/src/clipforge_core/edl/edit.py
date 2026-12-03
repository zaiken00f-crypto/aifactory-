"""Apply an owner's edit to an EDL. Pure: returns a new document, never mutates.

The editor works on words. Words around the clip are stored in the EDL as deleted
"context", so trimming, extending and cutting are all the same operation: choosing which
words are alive. Segments, overlays and caption timing are then derived again.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from clipforge_core.edl.schema import Captions, Edl, EdlWord, ManualFraming, Overlay, Segment
from clipforge_core.edl.timeline import TimeMap, build_segments

LEAD = 0.15
TAIL = 0.35
HOOK_SECONDS = 2.4
CTA_SECONDS = 2.6
CTA_MIN_CLIP = 8.0
MAX_WORD_CHARS = 60
MAX_OVERLAY_CHARS = 120


class EditError(ValueError):
    """The edit cannot be applied. The message is shown to the owner."""


class FramingChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["auto", "single", "contain"] = "auto"
    x: float = Field(default=0.5, ge=0.0, le=1.0)


class ClipEdit(BaseModel):
    """The complete editable state of a clip. Saving is idempotent: send all of it."""

    model_config = ConfigDict(extra="forbid")

    deleted: list[int]  # transcript indexes of the words that are cut
    texts: dict[int, str] = Field(default_factory=dict)  # caption spelling fixes
    captions_enabled: bool = True
    caption_preset: str = "bold-pop"
    hook_text: str = ""
    cta_text: str = ""
    framing: FramingChoice = Field(default_factory=FramingChoice)


def clip_bounds(words: list[EdlWord], src_duration: float) -> tuple[float, float]:
    """Clip start and end around the live words: a little air, never into a neighbour word."""
    live = [w for w in words if not w.deleted]
    if not live:
        raise EditError("the clip needs at least one word")
    by_index = {w.index: w for w in words}
    first, last = live[0], live[-1]
    before = by_index.get(first.index - 1)
    after = by_index.get(last.index + 1)
    lead = LEAD if before is None else min(LEAD, max(0.0, first.start - before.end) / 2)
    tail = TAIL if after is None else min(TAIL, max(0.0, after.start - last.end) / 2)
    return max(0.0, first.start - lead), min(src_duration, last.end + tail)


def derive_segments(words: list[EdlWord], src_duration: float) -> list[Segment]:
    start, end = clip_bounds(words, src_duration)
    return build_segments(words, clip_start=start, clip_end=end)


def build_overlays(hook_text: str, cta_text: str, duration: float) -> list[Overlay]:
    overlays: list[Overlay] = []
    hook, cta = _one_line(hook_text, MAX_OVERLAY_CHARS), _one_line(cta_text, MAX_OVERLAY_CHARS)
    if hook:
        overlays.append(Overlay(kind="hook", text=hook, start=0.0, duration=min(HOOK_SECONDS, duration)))
    if cta and duration > CTA_MIN_CLIP:
        overlays.append(Overlay(kind="cta", text=cta, start=None, duration=CTA_SECONDS))
    return overlays


def _one_line(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def apply_edit(edl: Edl, edit: ClipEdit, *, min_seconds: float = 1.0, max_seconds: float = 180.0) -> Edl:
    deleted = set(edit.deleted)
    words: list[EdlWord] = []
    for word in edl.words:
        text = word.text
        if word.index in edit.texts:
            text = _one_line(edit.texts[word.index], MAX_WORD_CHARS) or word.text
        words.append(word.model_copy(update={"text": text, "deleted": word.index in deleted}))

    segments = derive_segments(words, edl.source.duration)
    duration = TimeMap(segments).duration
    if duration < min_seconds:
        raise EditError("the clip is too short")
    if duration > max_seconds:
        raise EditError(f"the clip is longer than {max_seconds:.0f} seconds")

    manual = None
    if edit.framing.mode != "auto":
        manual = ManualFraming(mode=edit.framing.mode, x=round(edit.framing.x, 4))
    return edl.model_copy(
        update={
            "words": words,
            "segments": segments,
            "captions": Captions(enabled=edit.captions_enabled, preset=edit.caption_preset),
            "overlays": build_overlays(edit.hook_text, edit.cta_text, duration),
            "framing": edl.framing.model_copy(update={"manual": manual}),
        }
    )
