"use client";

import type { Clip } from "@clipforge/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Download, History } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ClipEditor } from "@/components/editor/clip-editor";
import { PipelineStepper } from "@/components/pipeline-stepper";
import { PlatformCopy } from "@/components/platform-copy";
import { CriteriaBreakdown, ScoreBadge } from "@/components/score";
import { Badge, Card, ErrorNote, Mono, Skeleton } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { bytes, dateTime } from "@/lib/format";

function Revisions({ clip, onRestored }: { clip: Clip; onRestored: () => void }) {
  const client = useQueryClient();
  const restore = useMutation({
    mutationFn: (number: number) => api.restoreRevision(clip.id, number),
    onSuccess: (data) => {
      client.setQueryData(keys.clip(clip.id), data);
      onRestored();
    },
  });
  if (clip.revisions.length < 2) return null;
  return (
    <Card className="p-4">
      <h2 className="flex items-center gap-2 text-sm font-medium">
        <History className="size-4 text-muted" />
        Версии монтажа
      </h2>
      <ul className="mt-2 max-h-56 divide-y divide-line overflow-y-auto text-sm">
        {clip.revisions.toReversed().map((revision) => (
          <li key={revision.number} className="flex items-center gap-4 py-2">
            <Mono className="w-8">{revision.number}</Mono>
            <span className="text-muted">{dateTime(revision.created_at)}</span>
            {revision.number === clip.revision ? (
              <Badge className="ml-auto">Текущая</Badge>
            ) : (
              <button
                type="button"
                disabled={restore.isPending}
                onClick={() => restore.mutate(revision.number)}
                className="ml-auto cursor-pointer text-muted hover:text-fg disabled:opacity-40"
              >
                Вернуть
              </button>
            )}
          </li>
        ))}
      </ul>
      {restore.error ? <ErrorNote className="mt-2">{restore.error.message}</ErrorNote> : null}
    </Card>
  );
}

export default function ClipPage() {
  const { id } = useParams<{ id: string }>();
  const [resets, setResets] = useState(0);
  const clip = useQuery({ queryKey: keys.clip(id), queryFn: () => api.clip(id) });
  const videoId = clip.data?.video_id;
  const video = useQuery({ queryKey: keys.video(videoId ?? ""), queryFn: () => api.video(videoId ?? ""), enabled: Boolean(videoId) });
  const config = useQuery({ queryKey: keys.config, queryFn: api.config, staleTime: 300_000 });

  if (clip.isPending) {
    return (
      <AppShell>
        <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
          <Skeleton className="mx-auto aspect-[9/16] w-full max-w-[340px] rounded-card" />
          <div className="space-y-4">
            <Skeleton className="h-8 w-2/3" />
            <Skeleton className="h-56 rounded-card" />
            <Skeleton className="h-32 rounded-card" />
          </div>
        </div>
      </AppShell>
    );
  }
  if (clip.error) {
    return (
      <AppShell>
        <ErrorNote>{clip.error.message === "clip not found" ? "Клип не найден" : clip.error.message}</ErrorNote>
      </AppShell>
    );
  }

  const data = clip.data;
  const failedStep = data.steps.findLast((step) => step.status === "failed");
  const filename = `${(data.title || "clip").replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 60)}.mp4`;

  return (
    <AppShell>
      <Link href={`/videos/${data.video_id}`} className="mb-4 inline-flex max-w-full items-center gap-1.5 text-sm text-muted hover:text-fg">
        <ArrowLeft className="size-4 shrink-0" />
        <span className="truncate">{data.video_title || "К видео"}</span>
      </Link>

      <div className="mb-5 flex items-start gap-3">
        <h1 className="min-w-0 flex-1 text-xl font-semibold tracking-tight text-balance md:text-2xl">{data.title || "Клип"}</h1>
        {data.candidate ? <ScoreBadge score={data.candidate.score} /> : null}
      </div>

      {failedStep ? <ErrorNote className="mb-4">{failedStep.error}</ErrorNote> : null}

      {data.edl ? (
        <ClipEditor
          key={`${data.id}-${resets}`}
          clip={data}
          edl={data.edl}
          hlsUrl={video.data?.hls_url ?? null}
          presets={config.data?.caption_presets ?? []}
        />
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-muted">Готовим монтаж: границы, кадрирование, субтитры.</p>
          <PipelineStepper steps={data.steps.slice(-1)} className="max-w-md grid-cols-1 lg:grid-cols-1 2xl:grid-cols-1" />
        </div>
      )}

      <div className="mt-6 grid gap-4 lg:ml-[364px]">
        <PlatformCopy clip={data} />

        {data.candidate?.criteria ? (
          <Card className="p-4">
            <h2 className="text-sm font-medium">Почему это сработает</h2>
            {data.candidate.why ? <p className="mt-1.5 mb-4 text-sm leading-relaxed text-muted">{data.candidate.why}</p> : null}
            <CriteriaBreakdown criteria={data.candidate.criteria} />
          </Card>
        ) : null}

        {data.renders.length > 0 ? (
          <Card className="p-4">
            <h2 className="text-sm font-medium">Рендеры</h2>
            <ul className="mt-2 divide-y divide-line text-sm">
              {data.renders.map((item) => (
                <li key={item.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
                  <span className="text-muted">{dateTime(item.created_at)}</span>
                  {item.status === "done" ? (
                    <>
                      <Mono>{bytes(item.size)}</Mono>
                      <span className="text-muted">
                        собран за <Mono>{Math.round(item.render_seconds)} с</Mono>
                      </span>
                      {item.stale ? <Badge tone="warn">Монтаж изменился</Badge> : null}
                    </>
                  ) : (
                    <Badge tone={item.status === "failed" ? "bad" : "info"}>{item.status === "failed" ? "Ошибка" : "В работе"}</Badge>
                  )}
                  {item.url ? (
                    <a href={`${item.url}?download=${encodeURIComponent(filename)}`} className="ml-auto inline-flex items-center gap-1 text-muted hover:text-fg">
                      <Download className="size-3.5" /> mp4
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          </Card>
        ) : null}

        <Revisions clip={data} onRestored={() => setResets((count) => count + 1)} />
      </div>
    </AppShell>
  );
}
