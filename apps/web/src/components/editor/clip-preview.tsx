"use client";

import type { CaptionPreset, Preview, Segment } from "@clipforge/shared";
import { Pause, Play } from "lucide-react";
import { useCallback, useEffect, useImperativeHandle, useRef, useState, type CSSProperties, type Ref } from "react";
import { cn } from "@/lib/cn";
import { cropAt, toClipTime, toSourceTime } from "@/lib/editor";
import { timecode } from "@/lib/format";
import { useHls } from "@/lib/use-hls";

export interface PreviewHandle {
  toggle: () => void;
  seekSource: (sourceTime: number) => void;
}

interface Props {
  ref: Ref<PreviewHandle>;
  src: string;
  segments: Segment[];
  preview: Preview;
  preset: CaptionPreset | undefined;
  /** Called a few times per second with the source time under the playhead. */
  onSourceTime?: (sourceTime: number) => void;
}

const EPSILON = 0.03;

/** Plays the EDL straight from the proxy: jumps over cuts, crops with CSS, draws captions in the DOM. */
export function ClipPreview({ ref, src, segments, preview, preset, onSourceTime }: Props) {
  const video = useRef<HTMLVideoElement>(null);
  const lastReport = useRef(0);
  const [sourceTime, setSourceTime] = useState(segments[0]?.src_start ?? 0);
  const [playing, setPlaying] = useState(false);
  useHls(video, src);

  const first = segments[0]?.src_start ?? 0;
  const clipTime = toClipTime(segments, sourceTime);
  const duration = preview.duration;

  const seekSource = useCallback((time: number) => {
    const element = video.current;
    if (!element) return;
    element.currentTime = time;
    setSourceTime(time);
  }, []);

  const toggle = useCallback(() => {
    const element = video.current;
    if (!element) return;
    if (!element.paused) {
      element.pause();
      return;
    }
    const inside = segments.some((s) => element.currentTime >= s.src_start && element.currentTime < s.src_end - EPSILON);
    if (!inside) element.currentTime = first;
    void element.play().catch(() => undefined);
  }, [segments, first]);

  useImperativeHandle(ref, () => ({ toggle, seekSource }), [toggle, seekSource]);

  // Park the playhead on the first kept frame once the stream is ready, and after edits that remove it.
  useEffect(() => {
    const element = video.current;
    if (!element || !element.paused) return;
    const inside = segments.some((s) => element.currentTime >= s.src_start && element.currentTime <= s.src_end);
    if (!inside) seekSource(first);
  }, [segments, first, seekSource]);

  useEffect(() => {
    let frame = 0;
    const tick = () => {
      const element = video.current;
      if (element && !element.paused) {
        const time = element.currentTime;
        const index = segments.findIndex((s) => time < s.src_end - EPSILON);
        const segment = segments[index];
        if (!segment) {
          element.pause();
          element.currentTime = first;
        } else if (time < segment.src_start - EPSILON) {
          element.currentTime = segment.src_start;
        }
        setSourceTime(element.currentTime);
        if (onSourceTime && performance.now() - lastReport.current > 120) {
          lastReport.current = performance.now();
          onSourceTime(element.currentTime);
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [segments, first, onSourceTime]);

  const crop = cropAt(preview.framing, sourceTime);
  const videoStyle: CSSProperties =
    crop.mode === "single"
      ? {
          width: `${100 / crop.w}%`,
          height: `${100 / crop.h}%`,
          left: `${(-crop.x / crop.w) * 100}%`,
          top: `${(-crop.y / crop.h) * 100}%`,
          objectFit: "fill",
        }
      : { width: "100%", height: "100%", left: 0, top: 0, objectFit: "contain" };

  const cue = preview.cues.find((c) => clipTime >= c.start && clipTime < c.end);
  const activeWord = cue ? cue.words.findLastIndex((word) => clipTime >= word.start) : -1;
  const overlays = preview.overlays.filter((o) => clipTime >= o.start && clipTime < o.end);
  const scale = (px: number) => `${(px / 1080) * 100}cqw`;

  const starts = segments.map((_, index) => segments.slice(0, index).reduce((sum, s) => sum + (s.src_end - s.src_start), 0));
  return (
    <div className="mx-auto w-full max-w-[340px]">
      <div
        className="relative aspect-[9/16] w-full cursor-pointer overflow-hidden rounded-card border border-line bg-[#101114] [container-type:inline-size]"
        onClick={toggle}
        role="button"
        tabIndex={0}
        aria-label={playing ? "Пауза" : "Воспроизвести превью"}
        onKeyDown={(event) => {
          if (event.key === "Enter") toggle();
        }}
      >
        <video
          ref={video}
          playsInline
          preload="auto"
          className="absolute max-w-none"
          style={videoStyle}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onSeeked={(event) => setSourceTime(event.currentTarget.currentTime)}
        />
        {overlays.map((overlay) => (
          <p
            key={overlay.kind}
            className="absolute left-1/2 w-max max-w-[86%] -translate-x-1/2 -translate-y-1/2 text-center leading-tight font-black text-white"
            style={{
              top: `${(preset?.hook_position_y ?? 0.16) * 100}%`,
              fontSize: scale(preset?.hook_size ?? 72),
              background: preset?.hook_box_color ?? "#111111",
              padding: `${scale(14)} ${scale(26)}`,
            }}
          >
            {overlay.text}
          </p>
        ))}
        {cue && preset ? (
          <p
            className="absolute left-1/2 w-[92%] -translate-x-1/2 -translate-y-1/2 text-center leading-[1.15] [paint-order:stroke_fill]"
            style={{
              top: `${(preset.position_y ?? 0.72) * 100}%`,
              fontSize: scale(preset.size ?? 84),
              fontWeight: preset.weight ?? 900,
              color: preset.color ?? "#fff",
              WebkitTextStroke: `${scale((preset.outline ?? 7) * 2)} ${preset.outline_color ?? "#000"}`,
            }}
          >
            {cue.words.map((word, index) => (
              <span key={`${word.start}-${index}`} style={index === activeWord ? { color: preset.highlight ?? "#FFE14A" } : undefined}>
                {word.text}{" "}
              </span>
            ))}
          </p>
        ) : null}
        {!playing ? (
          <span className="absolute top-1/2 left-1/2 flex size-14 -translate-1/2 items-center justify-center rounded-full bg-black/55">
            <Play className="size-6 translate-x-0.5 fill-white text-white" />
          </span>
        ) : null}
      </div>

      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          onClick={toggle}
          aria-label={playing ? "Пауза" : "Воспроизвести"}
          className="flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full bg-raised hover:bg-line"
        >
          {playing ? <Pause className="size-4 fill-current" /> : <Play className="size-4 translate-x-px fill-current" />}
        </button>
        <div
          className="relative flex h-7 flex-1 cursor-pointer items-center gap-[3px]"
          role="slider"
          tabIndex={0}
          aria-label="Позиция в клипе"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(clipTime)}
          onClick={(event) => {
            const box = event.currentTarget.getBoundingClientRect();
            seekSource(toSourceTime(segments, ((event.clientX - box.left) / box.width) * duration));
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowRight") seekSource(toSourceTime(segments, Math.min(duration, clipTime + 1)));
            if (event.key === "ArrowLeft") seekSource(toSourceTime(segments, Math.max(0, clipTime - 1)));
          }}
        >
          {segments.map((segment, index) => {
            const length = segment.src_end - segment.src_start;
            const start = starts[index] ?? 0;
            const played = Math.min(1, Math.max(0, (clipTime - start) / length));
            return (
              <span key={segment.src_start} className="relative h-2 overflow-hidden rounded-sm bg-line" style={{ flexGrow: length, flexBasis: 0 }}>
                <span className={cn("absolute inset-y-0 left-0 bg-accent")} style={{ width: `${played * 100}%` }} />
              </span>
            );
          })}
        </div>
        <span className="shrink-0 font-mono text-xs text-muted tabular-nums">
          {timecode(clipTime)} / {timecode(duration)}
        </span>
      </div>
    </div>
  );
}
