"""Resolve the framing that is actually in force: the manual override or the analysed track."""

from __future__ import annotations

from clipforge_core.edl.schema import Edl, FramingKey, Viewport
from clipforge_core.framing.track import crop_size


def effective_keys(edl: Edl) -> list[FramingKey]:
    manual = edl.framing.manual
    if manual is None:
        return edl.framing.keys
    start = edl.segments[0].src_start if edl.segments else 0.0
    if manual.mode == "contain":
        return [FramingKey(t=start, mode="contain", cut=True)]
    cw, ch = crop_size(edl.source.width, edl.source.height, edl.output.width, edl.output.height)
    x = min(1.0 - cw, max(0.0, manual.x - cw / 2))
    # Keep the vertical placement the analysis chose, when it chose one.
    analysed = next((k.viewport for k in edl.framing.keys if k.viewport is not None), None)
    y = min(1.0 - ch, max(0.0, analysed.y)) if analysed is not None else (1.0 - ch) / 2
    viewport = Viewport(x=round(x, 5), y=round(y, 5), w=cw, h=ch)
    return [FramingKey(t=start, mode="single", viewport=viewport, cut=True)]
