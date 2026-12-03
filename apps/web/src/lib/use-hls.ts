"use client";

import Hls from "hls.js";
import { useEffect, type RefObject } from "react";

/** Attach an HLS stream to a <video>, natively where supported. */
export function useHls(video: RefObject<HTMLVideoElement | null>, src: string | null): void {
  useEffect(() => {
    const element = video.current;
    if (!element || !src) return;
    if (element.canPlayType("application/vnd.apple.mpegurl")) {
      element.setAttribute("src", src);
      return;
    }
    if (!Hls.isSupported()) return;
    const hls = new Hls({ maxBufferLength: 20 });
    hls.loadSource(src);
    hls.attachMedia(element);
    return () => hls.destroy();
  }, [video, src]);
}
