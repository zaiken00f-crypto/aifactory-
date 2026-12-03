"""Build the ffmpeg invocation that executes an EDL in a single pass.

Pure function: takes an EDL and file paths, returns argv. No process is started here.

Graph: one fast-seeked input per keep-segment -> concat -> framing (animated crop and/or
blurred "contain" composite) -> ASS captions -> encode. Audio: concat -> loudnorm ->
limiter. The single-pass loudnorm target follows the measurements documented in
mutonby/openshorts ``ffmpeg_utils.py`` (MIT).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path

from clipforge_core.edl.schema import Edl, FramingKey
from clipforge_core.edl.timeline import TimeMap
from clipforge_core.framing.manual import effective_keys

MAX_CROP_KEYS = 80


@dataclass(frozen=True)
class ClipKey:
    """A framing key on the clip timeline, in source pixels."""

    t: float
    mode: str
    x: float
    y: float
    cut: bool


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def framing_on_clip_timeline(edl: Edl, timemap: TimeMap) -> list[ClipKey]:
    """Project source-time framing keys onto the clip timeline.

    Keys that fall inside removed ranges are dropped; the key in force at each segment
    start is re-emitted there as a cut, so the picture never interpolates across a jump.
    """
    src_w, src_h = edl.source.width, edl.source.height
    keys = sorted(effective_keys(edl), key=lambda k: k.t)

    def to_clip_key(key: FramingKey, t: float, cut: bool) -> ClipKey:
        vp = key.viewport
        x = vp.x * src_w if vp else 0.0
        y = vp.y * src_h if vp else 0.0
        return ClipKey(t=t, mode=key.mode, x=x, y=y, cut=cut)

    def interpolated(t_src: float) -> tuple[FramingKey, float, float] | None:
        """Key in force at ``t_src`` with its interpolated viewport origin (normalised)."""
        prev: FramingKey | None = None
        nxt: FramingKey | None = None
        for key in keys:
            if key.t <= t_src:
                prev = key
            else:
                nxt = key
                break
        if prev is None:
            prev = keys[0] if keys else None
        if prev is None:
            return None
        if prev.viewport is None or prev.mode != "single":
            return prev, 0.0, 0.0
        x, y = prev.viewport.x, prev.viewport.y
        if (
            nxt is not None
            and not nxt.cut
            and nxt.mode == "single"
            and nxt.viewport is not None
            and nxt.t > prev.t
            and t_src > prev.t
        ):
            f = (t_src - prev.t) / (nxt.t - prev.t)
            x += (nxt.viewport.x - x) * f
            y += (nxt.viewport.y - y) * f
        return prev, x, y

    out: list[ClipKey] = []
    for seg in edl.segments:
        seg_clip_start = timemap.to_clip_clamped(seg.src_start)
        at_start = interpolated(seg.src_start)
        if at_start is not None:
            key, x, y = at_start
            out.append(ClipKey(seg_clip_start, key.mode, x * src_w, y * src_h, True))
        for key in keys:
            if seg.src_start < key.t < seg.src_end:
                t = timemap.to_clip(key.t)
                if t is not None:
                    out.append(to_clip_key(key, t, key.cut))
    if not out:
        out.append(ClipKey(0.0, "contain", 0.0, 0.0, True))
    return out


def _piecewise(points: list[tuple[float, float, bool]], frame: float) -> str:
    """Flat ffmpeg expression for a piecewise-linear function of ``t``.

    ``points`` are (t, value, cut). A cut becomes a one-frame ramp. The sum-of-clipped-ramps
    form avoids deeply nested ``if()`` calls.
    """
    if not points:
        return "0"
    terms = [f"{points[0][1]:.2f}"]
    for (t0, v0, _), (t1, v1, cut) in itertools.pairwise(points):
        delta = v1 - v0
        if abs(delta) < 0.5:
            continue
        ramp_start = max(t0, t1 - frame) if cut else t0
        span = max(t1 - ramp_start, frame / 2)
        terms.append(f"{delta:.2f}*clip((t-{ramp_start:.3f})/{span:.3f},0,1)")
    return "+".join(terms).replace("+-", "-")


def _thin(points: list[tuple[float, float, bool]], limit: int) -> list[tuple[float, float, bool]]:
    if len(points) <= limit:
        return points
    cuts = [p for p in points if p[2]]
    rest = [p for p in points if not p[2]]
    step = max(1, len(rest) // max(1, limit - len(cuts)))
    return sorted(cuts + rest[::step], key=lambda p: p[0])


def _intervals(keys: list[ClipKey], mode: str, duration: float) -> list[tuple[float, float]]:
    spans: list[tuple[float, float]] = []
    for key, nxt in zip(keys, [*keys[1:], None], strict=True):
        if key.mode != mode:
            continue
        end = nxt.t if nxt is not None else duration
        if spans and abs(spans[-1][1] - key.t) < 1e-6:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((key.t, end))
    return [(s, e) for s, e in spans if e > s]


def build_render_command(
    edl: Edl,
    *,
    source: Path,
    ass_file: Path | None,
    output: Path,
    fonts_dir: Path | None = None,
    video_encoder: str = "libx264",
    preset: str = "fast",
    crf: int = 19,
) -> list[str]:
    if not edl.segments:
        raise ValueError("EDL has no segments to render")
    timemap = TimeMap(edl.segments)
    out_w, out_h, fps = edl.output.width, edl.output.height, edl.output.fps
    frame = 1.0 / fps

    args: list[str] = ["ffmpeg", "-hide_banner", "-y", "-nostdin"]
    for seg in edl.segments:
        args += ["-ss", f"{seg.src_start:.3f}", "-t", f"{seg.duration:.3f}", "-i", str(source)]

    graph: list[str] = []
    n = len(edl.segments)
    for i in range(n):
        graph.append(f"[{i}:v]fps={fps},setpts=PTS-STARTPTS,setsar=1[v{i}]")
        graph.append(
            f"[{i}:a]aresample=48000,asetpts=PTS-STARTPTS,"
            f"afade=t=in:d=0.012,areverse,afade=t=in:d=0.012,areverse[a{i}]"
        )
    pairs = "".join(f"[v{i}][a{i}]" for i in range(n))
    graph.append(f"{pairs}concat=n={n}:v=1:a=1[vcat][acat]")

    keys = framing_on_clip_timeline(edl, timemap)
    single = _intervals(keys, "single", timemap.duration)
    contain = _intervals(keys, "contain", timemap.duration)

    first_vp = next((k.viewport for k in effective_keys(edl) if k.viewport is not None), None)
    crop_w = _even((first_vp.w if first_vp else 1.0) * edl.source.width)
    crop_h = _even((first_vp.h if first_vp else 1.0) * edl.source.height)

    def single_chain(src: str, dst: str) -> str:
        pts = [(k.t, k.x, k.cut) for k in keys if k.mode == "single"]
        pts_y = [(k.t, k.y, k.cut) for k in keys if k.mode == "single"]
        x_expr = _piecewise(_thin(pts, MAX_CROP_KEYS), frame)
        y_expr = _piecewise(_thin(pts_y, MAX_CROP_KEYS), frame)
        max_x = max(0, edl.source.width - crop_w)
        max_y = max(0, edl.source.height - crop_h)
        return (
            f"[{src}]crop=w={crop_w}:h={crop_h}:"
            f"x='clip({x_expr},0,{max_x})':y='clip({y_expr},0,{max_y})',"
            f"scale={out_w}:{out_h}:flags=lanczos[{dst}]"
        )

    def contain_chain(src: str, dst: str) -> list[str]:
        return [
            f"[{src}]split=2[cbg][cfg]",
            # Blur a quarter-size copy and scale it back up: same look, a fraction of the cost.
            f"[cbg]scale={out_w // 4}:{out_h // 4}:force_original_aspect_ratio=increase,"
            f"crop={out_w // 4}:{out_h // 4},boxblur=8:2,eq=brightness=-0.08,"
            f"scale={out_w}:{out_h}:flags=bilinear[cbgb]",
            f"[cfg]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:flags=lanczos[cfgs]",
            f"[cbgb][cfgs]overlay=(W-w)/2:(H-h)/2[{dst}]",
        ]

    if single and contain:
        graph.append("[vcat]split=2[vs_in][vc_in]")
        graph.append(single_chain("vs_in", "vs"))
        graph += contain_chain("vc_in", "vc")
        enable = "+".join(f"between(t,{s:.3f},{e - frame / 2:.3f})" for s, e in single)
        graph.append(f"[vc][vs]overlay=0:0:enable='{enable}'[vframed]")
    elif single:
        graph.append(single_chain("vcat", "vframed"))
    else:
        graph += contain_chain("vcat", "vframed")

    tail = "[vframed]"
    if ass_file is not None:
        ass = f"ass='{_filter_path(ass_file)}'"
        if fonts_dir is not None:
            ass += f":fontsdir='{_filter_path(fonts_dir)}'"
        graph.append(f"{tail}{ass}[vsub]")
        tail = "[vsub]"
    graph.append(f"{tail}format=yuv420p[vout]")
    graph.append(
        f"[acat]loudnorm=I={edl.audio.loudnorm_lufs:.1f}:TP=-1.5:LRA=11,"
        f"alimiter=limit=0.94,aresample=48000[aout]"
    )

    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]"]
    args += ["-c:v", video_encoder]
    if video_encoder == "libx264":
        args += ["-preset", preset, "-crf", str(crf), "-profile:v", "high", "-level", "4.1"]
    args += [
        "-r",
        str(fps),
        "-g",
        str(fps * 2),
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        "-t",
        f"{timemap.duration:.3f}",
        "-progress",
        "pipe:1",
        "-loglevel",
        "error",
        str(output),
    ]
    return args


def _filter_path(path: Path) -> str:
    """Escape a path for use inside a quoted filtergraph option."""
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
