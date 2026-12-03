"use client";

import type { Video } from "@clipforge/shared";
import { useQuery } from "@tanstack/react-query";
import { Clapperboard } from "lucide-react";
import Link from "next/link";
import { AddVideoForm } from "@/components/add-video-form";
import { AppShell } from "@/components/app-shell";
import { Badge, Card, EmptyState, ErrorNote, Mono, Skeleton } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, duration, usd } from "@/lib/format";
import { activeStep, STEP_LABELS, videoTitle } from "@/lib/labels";

function StatusBadge({ video }: { video: Video }) {
  if (video.status === "ready") return <Badge tone="ok">Готово · моментов: {video.candidate_count}</Badge>;
  const step = activeStep(video.steps);
  const label = step ? (STEP_LABELS[step.step]?.title ?? step.step) : "В очереди";
  if (video.status === "failed") return <Badge tone="bad">Ошибка · {label}</Badge>;
  return (
    <Badge tone="info">
      {label}
      {step?.status === "running" && step.progress > 0 ? ` · ${Math.round(step.progress * 100)}%` : ""}
    </Badge>
  );
}

function VideoRow({ video }: { video: Video }) {
  return (
    <Link href={`/videos/${video.id}`} className="group block">
      <Card className="p-4 transition-colors group-hover:border-faint">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <p className="min-w-0 flex-1 basis-64 truncate font-medium">{videoTitle(video)}</p>
          <StatusBadge video={video} />
        </div>
        <div className="mt-3 flex gap-1" aria-hidden>
          {video.steps.map((step) => (
            <div
              key={step.id}
              className={cn(
                "h-1 flex-1 rounded-full",
                step.status === "done" && "bg-ok",
                step.status === "failed" && "bg-bad",
                step.status === "running" && "animate-pulse bg-accent",
                (step.status === "pending" || step.status === "queued") && "bg-line",
              )}
            />
          ))}
        </div>
        <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted">
          <span>{dateTime(video.created_at)}</span>
          {video.duration > 0 ? <span>{duration(video.duration)}</span> : null}
          <span>
            Клипов: <Mono>{video.clip_count}</Mono>
          </span>
          <span>
            Потрачено: <Mono>{usd(video.cost_usd)}</Mono>
          </span>
        </p>
      </Card>
    </Link>
  );
}

export default function DashboardPage() {
  const videos = useQuery({ queryKey: keys.videos, queryFn: api.videos });

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl space-y-8">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Новое видео</h1>
          <p className="mt-1 text-sm text-muted">Вставьте ссылку — сервис найдёт сильные моменты и соберёт вертикальные клипы.</p>
        </div>
        <AddVideoForm />

        <section className="space-y-3">
          <h2 className="text-sm font-medium text-muted">Видео</h2>
          {videos.isPending ? (
            <>
              <Skeleton className="h-[104px] rounded-card" />
              <Skeleton className="h-[104px] rounded-card" />
            </>
          ) : videos.error ? (
            <ErrorNote>Не удалось загрузить список: {videos.error.message}</ErrorNote>
          ) : videos.data.length === 0 ? (
            <EmptyState icon={<Clapperboard className="size-5" />} title="Пока пусто">
              Добавьте первое видео по ссылке выше. Полуторачасовой подкаст обрабатывается несколько минут.
            </EmptyState>
          ) : (
            videos.data.map((video) => <VideoRow key={video.id} video={video} />)
          )}
        </section>
      </div>
    </AppShell>
  );
}
