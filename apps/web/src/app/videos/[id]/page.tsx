"use client";

import type { Candidate, CandidateStatus, Video } from "@clipforge/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, SearchX, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { CandidateCard } from "@/components/candidate-card";
import { PipelineStepper } from "@/components/pipeline-stepper";
import { Player, type PlayerHandle } from "@/components/player";
import { Button } from "@/components/ui/button";
import { VideoClips } from "@/components/video-clips";
import { Card, EmptyState, ErrorNote, Mono, Skeleton } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { cn } from "@/lib/cn";
import { duration, timecode, usd } from "@/lib/format";
import { videoTitle } from "@/lib/labels";

type Filter = "active" | "accepted" | "rejected";

const FILTERS: { id: Filter; label: string }[] = [
  { id: "active", label: "Все" },
  { id: "accepted", label: "Принятые" },
  { id: "rejected", label: "Отклонённые" },
];

function matches(candidate: Candidate, filter: Filter): boolean {
  if (filter === "active") return candidate.status !== "rejected";
  return candidate.status === filter;
}

function isTyping(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
}

function Candidates({ video, player }: { video: Video; player: React.RefObject<PlayerHandle | null> }) {
  const router = useRouter();
  const client = useQueryClient();
  const [filter, setFilter] = useState<Filter>("active");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const cards = useRef(new Map<string, HTMLElement>());
  const queryKey = keys.candidates(video.id);
  const ranked = video.steps.find((step) => step.step === "understand")?.status === "done";

  const candidates = useQuery({ queryKey, queryFn: () => api.candidates(video.id), enabled: ranked });

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: CandidateStatus }) => api.setCandidateStatus(id, status),
    onMutate: async ({ id, status }) => {
      await client.cancelQueries({ queryKey });
      const previous = client.getQueryData<Candidate[]>(queryKey);
      client.setQueryData<Candidate[]>(queryKey, (list) => list?.map((c) => (c.id === id ? { ...c, status } : c)));
      return { previous };
    },
    onError: (_error, _variables, context) => client.setQueryData(queryKey, context?.previous),
    onSettled: () => client.invalidateQueries({ queryKey }),
  });

  const createClip = useMutation({
    mutationFn: (candidateId: string) => api.createClip(candidateId),
    onSuccess: (clip) => {
      client.setQueryData(keys.clip(clip.id), clip);
      void client.invalidateQueries({ queryKey });
      router.push(`/clips/${clip.id}`);
    },
  });

  const visible = useMemo(
    () =>
      (candidates.data ?? [])
        .filter((c) => matches(c, filter))
        .sort((a, b) => (b.score ?? b.first_pass_score - 1000) - (a.score ?? a.first_pass_score - 1000)),
    [candidates.data, filter],
  );
  const selected = visible.find((c) => c.id === selectedId) ?? visible[0];

  const preview = useCallback(
    (candidate: Candidate) => player.current?.playRange(candidate.start, candidate.end),
    [player],
  );

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.metaKey || event.ctrlKey || event.altKey || isTyping(event.target) || visible.length === 0) return;
      const index = selected ? visible.findIndex((c) => c.id === selected.id) : -1;
      const move = (delta: number) => {
        const next = visible[Math.min(visible.length - 1, Math.max(0, index + delta))];
        if (!next) return;
        setSelectedId(next.id);
        cards.current.get(next.id)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      };
      switch (event.key.toLowerCase()) {
        case "j":
        case "arrowdown":
          move(1);
          break;
        case "k":
        case "arrowup":
          move(-1);
          break;
        case " ":
          if (selected) preview(selected);
          break;
        case "a":
          if (selected && !selected.clip_id) setStatus.mutate({ id: selected.id, status: selected.status === "accepted" ? "new" : "accepted" });
          break;
        case "x":
          if (selected && !selected.clip_id) setStatus.mutate({ id: selected.id, status: selected.status === "rejected" ? "new" : "rejected" });
          break;
        case "enter":
          if (!selected) return;
          if (selected.clip_id) router.push(`/clips/${selected.clip_id}`);
          else if (!createClip.isPending) createClip.mutate(selected.id);
          break;
        default:
          return;
      }
      event.preventDefault();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [visible, selected, preview, setStatus, createClip, router]);

  if (!ranked) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted">Моменты появятся, когда закончится анализ.</p>
        {video.status === "failed" ? null : (
          <>
            <Skeleton className="h-36 rounded-card" />
            <Skeleton className="h-36 rounded-card" />
            <Skeleton className="h-36 rounded-card" />
          </>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Фильтр моментов" className="flex rounded-control border border-line bg-surface p-0.5">
          {FILTERS.map((item) => {
            const count = (candidates.data ?? []).filter((c) => matches(c, item.id)).length;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={filter === item.id}
                onClick={() => setFilter(item.id)}
                className={cn(
                  "h-7 cursor-pointer rounded-lg px-3 text-[13px] transition-colors",
                  filter === item.id ? "bg-raised text-fg" : "text-muted hover:text-fg",
                )}
              >
                {item.label} <Mono className="text-faint">{count}</Mono>
              </button>
            );
          })}
        </div>
        <p className="ml-auto hidden text-xs text-faint lg:block">
          <kbd className="font-mono">J</kbd>/<kbd className="font-mono">K</kbd> выбор · <kbd className="font-mono">Пробел</kbd> просмотр ·{" "}
          <kbd className="font-mono">A</kbd> принять · <kbd className="font-mono">X</kbd> отклонить · <kbd className="font-mono">Enter</kbd> клип
        </p>
      </div>

      {createClip.error ? <ErrorNote>{createClip.error.message}</ErrorNote> : null}
      {setStatus.error ? <ErrorNote>{setStatus.error.message}</ErrorNote> : null}

      {candidates.isPending ? (
        <>
          <Skeleton className="h-36 rounded-card" />
          <Skeleton className="h-36 rounded-card" />
        </>
      ) : candidates.error ? (
        <ErrorNote>{candidates.error.message}</ErrorNote>
      ) : visible.length === 0 ? (
        <EmptyState icon={<SearchX className="size-5" />} title={filter === "active" ? "Сильных моментов не нашлось" : "Здесь пока пусто"}>
          {filter === "active" ? "Модель не нашла фрагментов, которые работают без контекста. Попробуйте перезапустить шаг «Поиск моментов»." : null}
        </EmptyState>
      ) : (
        visible.map((candidate) => (
          <CandidateCard
            key={candidate.id}
            ref={(element) => {
              if (element) cards.current.set(candidate.id, element);
              else cards.current.delete(candidate.id);
            }}
            candidate={candidate}
            sprite={video.sprite}
            selected={selected?.id === candidate.id}
            busy={createClip.isPending}
            onSelect={() => setSelectedId(candidate.id)}
            onPreview={() => preview(candidate)}
            onStatus={(status) => setStatus.mutate({ id: candidate.id, status })}
            onCreateClip={() => createClip.mutate(candidate.id)}
          />
        ))
      )}
    </div>
  );
}

export default function VideoPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const client = useQueryClient();
  const player = useRef<PlayerHandle>(null);
  const video = useQuery({ queryKey: keys.video(id), queryFn: () => api.video(id) });

  const retry = useMutation({
    mutationFn: (stepId: string) => api.retryStep(id, stepId),
    onSuccess: (data) => client.setQueryData(keys.video(id), data),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteVideo(id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.videos });
      router.push("/");
    },
  });

  return (
    <AppShell>
      <Link href="/" className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg">
        <ArrowLeft className="size-4" />
        Все видео
      </Link>

      {video.isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-28 rounded-card" />
          <Skeleton className="aspect-video max-w-xl rounded-card" />
        </div>
      ) : video.error ? (
        <ErrorNote>{video.error.message === "video not found" ? "Видео не найдено" : video.error.message}</ErrorNote>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
            <div className="min-w-0 flex-1 basis-80">
              <h1 className="text-xl font-semibold tracking-tight text-balance md:text-2xl">{videoTitle(video.data)}</h1>
              <p className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
                {video.data.duration > 0 ? <span>{duration(video.data.duration)}</span> : null}
                <span>
                  Потрачено <Mono className="text-fg">{usd(video.data.cost_usd)}</Mono> из <Mono>{usd(video.data.budget_usd)}</Mono>
                </span>
                {video.data.source_url.startsWith("http") ? (
                  <a href={video.data.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-fg">
                    Источник <ExternalLink className="size-3.5" />
                  </a>
                ) : null}
                {video.data.source_deleted ? <span className="text-warn">Исходник удалён по сроку хранения</span> : null}
              </p>
            </div>
            <Button
              variant="danger"
              size="sm"
              disabled={remove.isPending}
              onClick={() => {
                if (window.confirm("Удалить видео, его клипы и файлы?")) remove.mutate();
              }}
            >
              <Trash2 className="size-3.5" />
              Удалить
            </Button>
          </div>

          <PipelineStepper steps={video.data.steps} retrying={retry.isPending} onRetry={(step) => retry.mutate(step.id)} />
          {retry.error ? <ErrorNote>{retry.error.message}</ErrorNote> : null}
          {remove.error ? <ErrorNote>{remove.error.message}</ErrorNote> : null}

          <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            <div className="space-y-4 xl:sticky xl:top-8 xl:self-start">
              {video.data.hls_url ? (
                <Player ref={player} src={video.data.hls_url} />
              ) : (
                <div className="flex aspect-video items-center justify-center rounded-card border border-line bg-surface text-sm text-muted">
                  Превью появится после шага «Прокси»
                </div>
              )}
              <VideoClips videoId={video.data.id} />
              {video.data.summary ? (
                <Card className="p-4">
                  <h2 className="text-sm font-medium">О чём выпуск</h2>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted">{video.data.summary}</p>
                  {video.data.chapters.length > 0 ? (
                    <ul className="mt-3 space-y-0.5 border-t border-line pt-3">
                      {video.data.chapters.map((chapter) => (
                        <li key={`${chapter.start}-${chapter.title}`}>
                          <button
                            type="button"
                            onClick={() => player.current?.playRange(chapter.start)}
                            className="flex w-full cursor-pointer gap-3 rounded-md px-1.5 py-1 text-left text-sm hover:bg-raised"
                          >
                            <Mono className="w-14 shrink-0 text-muted">{timecode(chapter.start)}</Mono>
                            <span>{chapter.title}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </Card>
              ) : null}
            </div>

            <section aria-label="Моменты">
              <Candidates video={video.data} player={player} />
            </section>
          </div>
        </div>
      )}
    </AppShell>
  );
}
