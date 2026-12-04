"use client";

import type { Clip } from "@clipforge/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";
import { api, keys } from "@/lib/api";
import { duration } from "@/lib/format";
import { Button } from "./ui/button";
import { Badge, Card, ErrorNote, Mono } from "./ui/primitives";

function clipState(clip: Clip): { label: string; tone: "neutral" | "ok" | "bad" | "info" | "warn" } {
  const failed = clip.steps.findLast((step) => step.status === "failed");
  const latest = clip.renders[0];
  if (!clip.edl) return failed ? { label: "Ошибка монтажа", tone: "bad" } : { label: "Монтируется", tone: "info" };
  if (!latest) return { label: "Не отрендерен", tone: "neutral" };
  if (latest.status === "queued" || latest.status === "running") return { label: "Рендерится", tone: "info" };
  if (latest.status === "failed") return { label: "Ошибка рендера", tone: "bad" };
  return latest.stale ? { label: "Рендер устарел", tone: "warn" } : { label: "Готов", tone: "ok" };
}

/** Clips of one video with the two batch actions: make clips from accepted moments, render all. */
export function VideoClips({ videoId }: { videoId: string }) {
  const client = useQueryClient();
  const clips = useQuery({ queryKey: keys.clips(videoId), queryFn: () => api.clips(videoId) });
  const candidates = useQuery({ queryKey: keys.candidates(videoId), queryFn: () => api.candidates(videoId) });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.clips(videoId) });
    void client.invalidateQueries({ queryKey: keys.candidates(videoId) });
  };
  const create = useMutation({ mutationFn: () => api.createClipsForAccepted(videoId), onSuccess: refresh });
  const renderAll = useMutation({
    mutationFn: () => api.renderAll(videoId),
    onSuccess: (data) => client.setQueryData(keys.clips(videoId), data),
  });

  const pending = (candidates.data ?? []).filter((c) => c.status === "accepted" && !c.clip_id).length;
  const list = clips.data ?? [];
  const toRender = list.filter((clip) => clip.edl && (!clip.renders[0] || clip.renders[0].stale || clip.renders[0].status === "failed")).length;
  if (list.length === 0 && pending === 0) return null;

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-sm font-medium">
          Клипы <Mono className="text-faint">{list.length}</Mono>
        </h2>
        {pending > 0 ? (
          <Button size="sm" variant="primary" disabled={create.isPending} onClick={() => create.mutate()}>
            Сделать из принятых · {pending}
          </Button>
        ) : null}
        {toRender > 0 ? (
          <Button size="sm" disabled={renderAll.isPending} onClick={() => renderAll.mutate()}>
            Отрендерить все · {toRender}
          </Button>
        ) : null}
      </div>
      {create.error ? <ErrorNote className="mt-2">{create.error.message}</ErrorNote> : null}
      {renderAll.error ? <ErrorNote className="mt-2">{renderAll.error.message}</ErrorNote> : null}
      {list.length > 0 ? (
        <ul className="mt-2 divide-y divide-line">
          {list.map((clip) => {
            const state = clipState(clip);
            const latest = clip.renders[0];
            return (
              <li key={clip.id} className="flex items-center gap-3 py-2 text-sm">
                <Link href={`/clips/${clip.id}`} className="min-w-0 flex-1 truncate hover:text-accent">
                  {clip.title || "Клип"}
                </Link>
                {clip.duration ? <Mono className="text-muted">{duration(clip.duration)}</Mono> : null}
                <Badge tone={state.tone}>{state.label}</Badge>
                {latest?.status === "done" && latest.url ? (
                  <a href={`${latest.url}?download=clip-${clip.id}.mp4`} aria-label="Скачать клип" className="text-muted hover:text-fg">
                    <Download className="size-4" />
                  </a>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}
