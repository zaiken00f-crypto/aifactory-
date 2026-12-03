"use client";

import Hls from "hls.js";
import { useEffect, useImperativeHandle, useRef, type Ref } from "react";

export interface PlayerHandle {
  /** Play the source from `start`; pause automatically at `end` when given. */
  playRange: (start: number, end?: number) => void;
  toggle: () => void;
}

export function Player({ src, ref }: { src: string; ref: Ref<PlayerHandle> }) {
  const video = useRef<HTMLVideoElement>(null);
  const stopAt = useRef<number | null>(null);

  useEffect(() => {
    const element = video.current;
    if (!element) return;
    if (element.canPlayType("application/vnd.apple.mpegurl")) {
      element.src = src;
      return;
    }
    if (!Hls.isSupported()) return;
    const hls = new Hls({ maxBufferLength: 20 });
    hls.loadSource(src);
    hls.attachMedia(element);
    return () => hls.destroy();
  }, [src]);

  useImperativeHandle(ref, () => ({
    playRange(start, end) {
      const element = video.current;
      if (!element) return;
      stopAt.current = end ?? null;
      element.currentTime = start;
      void element.play().catch(() => undefined);
    },
    toggle() {
      const element = video.current;
      if (!element) return;
      if (element.paused) void element.play().catch(() => undefined);
      else element.pause();
    },
  }));

  return (
    <video
      ref={video}
      controls
      playsInline
      preload="metadata"
      className="aspect-video w-full rounded-card border border-line bg-black"
      onTimeUpdate={(event) => {
        if (stopAt.current !== null && event.currentTarget.currentTime >= stopAt.current) {
          event.currentTarget.pause();
          stopAt.current = null;
        }
      }}
      onSeeking={(event) => {
        // A manual seek outside the previewed range cancels the auto-stop.
        if (stopAt.current !== null && event.currentTarget.currentTime > stopAt.current) stopAt.current = null;
      }}
    />
  );
}
