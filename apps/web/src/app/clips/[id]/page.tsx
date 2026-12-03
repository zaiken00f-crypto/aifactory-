"use client";

import type { Clip, Render } from "@clipforge/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Copy, Download, Film, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { PipelineStepper } from "@/components/pipeline-stepper";
import { CriteriaBreakdown, ScoreBadge } from "@/components/score";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote, Mono, ProgressBar, Skeleton } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bytes, dateTime, duration } from "@/lib/format";
import { PLATFORM_LABELS } from "@/lib/labels";

interface EdlView {
  segments: unknown[];
  overlays: { kind: string; text: string }[];
  words: { deleted?: boolean }[];
}

function readEdl(edl: Clip["edl"]): EdlView {
  const raw = (edl ?? {}) as Partial<EdlView>;
  return { segments: raw.segments ?? [], overlays: raw.overlays ?? [], words: raw.words ?? [] };
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      aria-label={`Скопировать: ${label}`}
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        });
      }}
      className="flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-muted hover:bg-raised hover:text-fg"
    >
      {copied ? <Check className="size-3.5 text-ok" /> : <Copy className="size-3.5" />}
    </button>
  );
}

function PlatformCopy({ clip }: { clip: Clip }) {
  const copy = clip.candidate?.copy_by_platform ?? {};
  const platforms = Object.keys(PLATFORM_LABELS).filter((key) => copy[key]);
  const [active, setActive] = useState(platforms[0] ?? "");
  const current = copy[active];
  if (!current) return null;
  const hashtags = (current.hashtags ?? []).map((tag) => (tag.startsWith("#") ? tag : `#${tag}`)).join(" ");

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-sm font-medium">Тексты для публикации</h2>
        <div role="tablist" className="flex rounded-control border border-line p-0.5">
          {platforms.map((key) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={active === key}
              onClick={() => setActive(key)}
              className={cn("h-7 cursor-pointer rounded-lg px-2.5 text-xs", active === key ? "bg-raised text-fg" : "text-muted hover:text-fg")}
            >
              {PLATFORM_LABELS[key]}
            </button>
          ))}
        </div>
      </div>
      <dl className="mt-3 space-y-2.5 text-sm">
        {[
          { label: "Заголовок", value: current.title },
          { label: "Описание", value: current.description },
          { label: "Хэштеги", value: hashtags },
        ]
          .filter((row) => row.value)
          .map((row) => (
            <div key={row.label} className="flex items-start gap-2 rounded-control bg-bg p-2.5 pl-3">
              <div className="min-w-0 flex-1">
                <dt className="text-xs text-faint">{row.label}</dt>
                <dd className="mt-0.5 break-words whitespace-pre-wrap">{row.value}</dd>
              </div>
              <CopyButton text={row.value} label={row.label} />
            </div>
          ))}
      </dl>
    </Card>
  );
}

function Preview({ clip, latest }: { clip: Clip; latest: Render | undefined }) {
  const running = clip.steps.findLast((step) => step.status === "running" || step.status === "queued");
  return (
    <div className="mx-auto aspect-[9/16] w-full max-w-[340px] overflow-hidden rounded-card border border-line bg-black">
      {latest?.status === "done" && latest.url ? (
        <video key={latest.id} src={latest.url} controls playsInline className="size-full" />
      ) : (
        <div className="flex size-full flex-col items-center justify-center gap-3 px-8 text-center text-sm text-muted">
          {running ? (
            <>
              <Loader2 className="size-6 animate-spin text-accent" />
              <p>{running.step === "render" ? "Рендерим клип" : "Готовим монтаж"}</p>
              <ProgressBar value={running.progress} className="w-full" />
            </>
          ) : (
            <>
              <Film className="size-6" />
              <p>Нажмите «Отрендерить», чтобы собрать вертикальный клип с субтитрами</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default function ClipPage() {
  const { id } = useParams<{ id: string }>();
  const client = useQueryClient();
  const clip = useQuery({ queryKey: keys.clip(id), queryFn: () => api.clip(id) });
  const render = useMutation({
    mutationFn: () => api.renderClip(id),
    onSuccess: (data) => client.setQueryData(keys.clip(id), data),
  });

  if (clip.isPending) {
    return (
      <AppShell>
        <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
          <Skeleton className="mx-auto aspect-[9/16] w-full max-w-[340px] rounded-card" />
          <div className="space-y-4">
            <Skeleton className="h-8 w-2/3" />
            <Skeleton className="h-40 rounded-card" />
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
  const edl = readEdl(data.edl);
  const latest = data.renders[0];
  const rendering = latest?.status === "queued" || latest?.status === "running";
  const upToDate = latest?.status === "done" && !latest.stale;
  const failedStep = data.steps.findLast((step) => step.status === "failed");
  const removedWords = edl.words.filter((word) => word.deleted).length;
  const filename = `${(data.title || "clip").replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 60)}.mp4`;

  return (
    <AppShell>
      <Link href={`/videos/${data.video_id}`} className="mb-4 inline-flex max-w-full items-center gap-1.5 text-sm text-muted hover:text-fg">
        <ArrowLeft className="size-4 shrink-0" />
        <span className="truncate">{data.video_title || "К видео"}</span>
      </Link>

      <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
        <div className="space-y-3 lg:sticky lg:top-8 lg:self-start">
          <Preview clip={data} latest={latest} />
          <div className="mx-auto flex max-w-[340px] gap-2">
            <Button variant={upToDate ? "secondary" : "primary"} className="flex-1" disabled={!data.edl || rendering || render.isPending} onClick={() => render.mutate()}>
              {rendering ? "Рендерится…" : upToDate ? "Отрендерить заново" : "Отрендерить 9:16"}
            </Button>
            {latest?.status === "done" && latest.url ? (
              <a
                href={`${latest.url}?download=${encodeURIComponent(filename)}`}
                className="inline-flex h-10 items-center gap-2 rounded-control bg-accent px-4 text-sm font-semibold text-accent-ink hover:brightness-95"
              >
                <Download className="size-4" />
                Скачать
              </a>
            ) : null}
          </div>
          {render.error ? <ErrorNote className="mx-auto max-w-[340px]">{render.error.message}</ErrorNote> : null}
        </div>

        <div className="min-w-0 space-y-4">
          <div className="flex items-start gap-3">
            <h1 className="min-w-0 flex-1 text-xl font-semibold tracking-tight text-balance md:text-2xl">{data.title || "Клип"}</h1>
            {data.candidate ? <ScoreBadge score={data.candidate.score} /> : null}
          </div>

          {failedStep ? <ErrorNote>{failedStep.error}</ErrorNote> : null}
          {data.steps.length > 0 ? <PipelineStepper steps={data.steps.slice(-2)} className="lg:grid-cols-2 2xl:grid-cols-2" /> : null}

          {data.edl ? (
            <Card className="p-4">
              <h2 className="text-sm font-medium">Монтаж</h2>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-faint">Длительность</dt>
                  <dd><Mono>{duration(data.duration ?? 0)}</Mono></dd>
                </div>
                <div>
                  <dt className="text-xs text-faint">Склеек</dt>
                  <dd><Mono>{Math.max(0, edl.segments.length - 1)}</Mono></dd>
                </div>
                <div>
                  <dt className="text-xs text-faint">Убрано слов</dt>
                  <dd><Mono>{removedWords}</Mono></dd>
                </div>
                <div>
                  <dt className="text-xs text-faint">Версия</dt>
                  <dd><Mono>{data.revision}</Mono></dd>
                </div>
              </dl>
              {edl.overlays.filter((overlay) => overlay.text).length > 0 ? (
                <ul className="mt-3 space-y-1.5 border-t border-line pt-3 text-sm">
                  {edl.overlays.filter((overlay) => overlay.text).map((overlay) => (
                    <li key={overlay.kind} className="flex gap-2">
                      <span className="w-10 shrink-0 text-xs leading-5 font-medium tracking-wide text-accent uppercase">{overlay.kind === "hook" ? "Хук" : "CTA"}</span>
                      <span>{overlay.text}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </Card>
          ) : null}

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
                        <span className="text-muted">собран за <Mono>{Math.round(item.render_seconds)} с</Mono></span>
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
        </div>
      </div>
    </AppShell>
  );
}
