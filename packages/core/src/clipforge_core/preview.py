"""Everything the browser needs to play an EDL without rendering it.

The browser never re-implements cue packing or framing rules: it only executes this data,
the same way ffmpeg executes the EDL.
"""

from __future__ import annotations

from pydantic import BaseModel

from clipforge_core.captions.cues import build_cues
from clipforge_core.captions.presets import get_preset
from clipforge_core.edl.schema import Edl
from clipforge_core.edl.timeline import TimeMap
from clipforge_core.framing.manual import effective_keys


class PreviewWord(BaseModel):
    text: str
    start: float
    end: float


class PreviewCue(BaseModel):
    start: float
    end: float  # clip time until which the cue stays on screen
    words: list[PreviewWord]


class PreviewKey(BaseModel):
    t: float  # source time
    mode: str
    x: float
    y: float
    w: float
    h: float
    cut: bool


class PreviewOverlay(BaseModel):
    kind: str
    text: str
    start: float
    end: float


class Preview(BaseModel):
    duration: float
    cues: list[PreviewCue]
    framing: list[PreviewKey]
    overlays: list[PreviewOverlay]


def build_preview(edl: Edl, *, max_hold: float = 1.2) -> Preview:
    timemap = TimeMap(edl.segments)
    duration = timemap.duration
    cues = build_cues(edl.words, timemap, get_preset(edl.captions.preset)) if edl.captions.enabled else []
    preview_cues: list[PreviewCue] = []
    for i, cue in enumerate(cues):
        next_start = cues[i + 1].start if i + 1 < len(cues) else duration
        preview_cues.append(
            PreviewCue(
                start=round(cue.start, 3),
                end=round(min(next_start, cue.end + max_hold), 3),
                words=[
                    PreviewWord(text=w.text, start=round(w.start, 3), end=round(w.end, 3)) for w in cue.words
                ],
            )
        )
    keys = [
        PreviewKey(
            t=k.t,
            mode=k.mode,
            x=k.viewport.x if k.viewport else 0.0,
            y=k.viewport.y if k.viewport else 0.0,
            w=k.viewport.w if k.viewport else 1.0,
            h=k.viewport.h if k.viewport else 1.0,
            cut=k.cut,
        )
        for k in effective_keys(edl)
    ]
    overlays = []
    for overlay in edl.overlays:
        start = max(0.0, duration - overlay.duration) if overlay.start is None else overlay.start
        end = min(duration, start + overlay.duration)
        if overlay.text.strip() and end > start:
            overlays.append(PreviewOverlay(kind=overlay.kind, text=overlay.text, start=start, end=end))
    return Preview(duration=round(duration, 3), cues=preview_cues, framing=keys, overlays=overlays)
