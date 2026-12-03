"use client";

import type { Clip, LiveEvent, Step, Video } from "@clipforge/shared";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { keys } from "./api";

function patchStep(steps: Step[], event: LiveEvent): Step[] {
  return steps.map((step) =>
    step.id === event.step_id
      ? {
          ...step,
          status: "running",
          progress: event.progress ?? step.progress,
          message: event.message || step.message,
        }
      : step,
  );
}

function apply(client: QueryClient, event: LiveEvent): void {
  const { video_id: videoId, clip_id: clipId } = event;
  if (event.event === "step" && event.status === "running") {
    // Progress ticks are frequent: patch the cache instead of refetching.
    if (clipId) {
      client.setQueryData<Clip>(keys.clip(clipId), (clip) =>
        clip ? { ...clip, steps: patchStep(clip.steps, event) } : clip,
      );
    } else if (videoId) {
      client.setQueryData<Video>(keys.video(videoId), (video) =>
        video ? { ...video, steps: patchStep(video.steps, event) } : video,
      );
    }
    return;
  }
  void client.invalidateQueries({ queryKey: keys.videos });
  void client.invalidateQueries({ queryKey: keys.costs });
  if (videoId) {
    void client.invalidateQueries({ queryKey: keys.video(videoId) });
    void client.invalidateQueries({ queryKey: keys.candidates(videoId) });
    void client.invalidateQueries({ queryKey: keys.clips(videoId) });
  }
  if (clipId) void client.invalidateQueries({ queryKey: keys.clip(clipId) });
}

/** One EventSource for the whole app. State is refetched on every (re)connect. */
export function useLiveEvents(): void {
  const client = useQueryClient();
  useEffect(() => {
    const source = new EventSource("/api/v1/events");
    let connectedOnce = false;
    source.addEventListener("ready", () => {
      if (connectedOnce) void client.invalidateQueries();
      connectedOnce = true;
    });
    source.addEventListener("message", (message) => {
      try {
        apply(client, JSON.parse(message.data as string) as LiveEvent);
      } catch {
        // A malformed event is ignored; the next refetch corrects the view.
      }
    });
    return () => source.close();
  }, [client]);
}
