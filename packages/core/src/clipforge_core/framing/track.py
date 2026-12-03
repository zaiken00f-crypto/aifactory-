"""Turn sampled face detections into a serialisable framing track.

Analysis and rendering are separate: this module only produces ``FramingKey`` data.

Per shot (between scene cuts) the camera follows one subject. The horizontal path is
median-filtered, smoothed with a zero-phase (forward + backward) exponential filter and
held still inside a dead zone, then simplified to a handful of keys. The smoothing
pipeline follows GrepCut/OpenClipper ``shot-smoothing.util.ts`` (MIT) and the dead-zone
idea from NaufalRizqullah/opensource-clipping ``render_hybrid.py`` (MIT); both are
re-implemented here.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from itertools import pairwise

from clipforge_core.edl.schema import FramingKey, Viewport


@dataclass(frozen=True)
class Face:
    cx: float  # normalised centre
    cy: float
    w: float
    h: float
    score: float = 1.0

    @property
    def area(self) -> float:
        return self.w * self.h


@dataclass(frozen=True)
class FaceSample:
    t: float  # source time
    faces: tuple[Face, ...] = field(default_factory=tuple)


def crop_size(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[float, float]:
    """Largest normalised crop of the source with the output aspect ratio."""
    src_ar = src_w / src_h
    out_ar = out_w / out_h
    if src_ar > out_ar:
        return out_ar / src_ar, 1.0
    return 1.0, src_ar / out_ar


def _median3(values: list[float]) -> list[float]:
    if len(values) < 3:
        return values[:]
    out = values[:]
    for i in range(1, len(values) - 1):
        out[i] = sorted(values[i - 1 : i + 2])[1]
    return out


def _zero_phase_ema(values: list[float], alpha: float) -> list[float]:
    if not values:
        return []
    fwd = values[:]
    for i in range(1, len(fwd)):
        fwd[i] = fwd[i - 1] + alpha * (fwd[i] - fwd[i - 1])
    for i in range(len(fwd) - 2, -1, -1):
        fwd[i] = fwd[i + 1] + alpha * (fwd[i] - fwd[i + 1])
    return fwd


def _deadzone(values: list[float], zone: float) -> list[float]:
    """Hold the camera still until the subject leaves a zone around the current centre."""
    if not values:
        return []
    out = [values[0]]
    for v in values[1:]:
        cam = out[-1]
        if v > cam + zone:
            cam = v - zone
        elif v < cam - zone:
            cam = v + zone
        out.append(cam)
    return out


def _simplify(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Ramer-Douglas-Peucker on (t, x)."""
    if len(points) <= 2:
        return points
    (t0, x0), (t1, x1) = points[0], points[-1]
    span = t1 - t0
    worst, index = 0.0, 0
    for i in range(1, len(points) - 1):
        t, x = points[i]
        expected = x0 + (x1 - x0) * ((t - t0) / span if span > 0 else 0.0)
        if abs(x - expected) > worst:
            worst, index = abs(x - expected), i
    if worst <= eps:
        return [points[0], points[-1]]
    left = _simplify(points[: index + 1], eps)
    return left[:-1] + _simplify(points[index:], eps)


def _pick_subject(faces: tuple[Face, ...], previous: Face | None) -> Face | None:
    """Largest face, with stickiness so the camera does not flip between two people."""
    if not faces:
        return None
    largest = max(faces, key=lambda f: f.area)
    if previous is None:
        return largest
    nearest = min(faces, key=lambda f: abs(f.cx - previous.cx))
    if abs(nearest.cx - previous.cx) < 0.12 and largest.area < nearest.area * 1.6:
        return nearest
    return largest


def build_framing(
    samples: list[FaceSample],
    scene_cuts: list[float],
    *,
    start: float,
    end: float,
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    min_presence: float = 0.5,
    alpha: float = 0.25,
    deadzone: float = 0.035,
    static_range: float = 0.03,
    jump: float = 0.18,
    simplify_eps: float = 0.006,
) -> list[FramingKey]:
    """Build framing keys (source time) for the range ``start``..``end``."""
    cw, ch = crop_size(src_w, src_h, out_w, out_h)
    if cw >= 0.999 and ch >= 0.999:
        full = Viewport(x=0.0, y=0.0, w=1.0, h=1.0)
        return [FramingKey(t=start, mode="single", viewport=full, cut=True)]

    edges = [start, *[c for c in sorted(scene_cuts) if start < c < end], end]
    keys: list[FramingKey] = []
    for shot_start, shot_end in itertools.pairwise(edges):
        shot = [s for s in samples if shot_start <= s.t < shot_end]
        xs: list[float] = []
        ys: list[float] = []
        ts: list[float] = []
        previous: Face | None = None
        hits = 0
        for sample in shot:
            subject = _pick_subject(sample.faces, previous)
            if subject is not None:
                previous = subject
                hits += 1
            if previous is not None:
                ts.append(sample.t)
                xs.append(previous.cx)
                ys.append(previous.cy)
        if not shot or hits / len(shot) < min_presence or not xs:
            keys.append(FramingKey(t=shot_start, mode="contain", cut=True))
            continue

        # A subject cannot cross a fifth of the frame between two samples: such a jump is a
        # scene cut the detector missed or a switch to another person, so treat it as a cut.
        filtered = _median3(xs)
        breaks = [0]
        breaks += [i for i in range(1, len(filtered)) if abs(filtered[i] - filtered[i - 1]) > jump]
        breaks.append(len(filtered))
        half = cw / 2
        cy = sorted(ys)[len(ys) // 2]
        top = min(1.0 - ch, max(0.0, cy - ch * 0.42)) if ch < 1.0 else 0.0
        for lo, hi in pairwise(breaks):
            part_start = shot_start if lo == 0 else ts[lo]
            smooth = _deadzone(_zero_phase_ema(filtered[lo:hi], alpha), deadzone)
            smooth = [min(1.0 - half, max(half, x)) for x in smooth]
            if max(smooth) - min(smooth) < static_range:
                path = [(part_start, sorted(smooth)[len(smooth) // 2])]
            else:
                path = _simplify(list(zip(ts[lo:hi], smooth, strict=True)), simplify_eps)
                path[0] = (part_start, path[0][1])
            for i, (t, x) in enumerate(path):
                keys.append(
                    FramingKey(
                        t=t,
                        mode="single",
                        viewport=Viewport(x=round(x - half, 5), y=round(top, 5), w=cw, h=ch),
                        cut=i == 0,
                    )
                )
    return keys
