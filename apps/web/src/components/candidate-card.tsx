"use client";

import type { Candidate, Sprite } from "@clipforge/shared";
import { Check, ChevronDown, Play, Scissors, X } from "lucide-react";
import Link from "next/link";
import { useState, type Ref } from "react";
import { cn } from "@/lib/cn";
import { duration, timecode } from "@/lib/format";
import { CriteriaBreakdown, ScoreBadge } from "./score";
import { Button } from "./ui/button";
import { Badge, Mono } from "./ui/primitives";

function Thumbnail({ sprite, time }: { sprite: Sprite | null; time: number }) {
  if (!sprite) return <div className="aspect-video w-full rounded-lg bg-raised" />;
  const index = Math.min(sprite.cols * sprite.rows - 1, Math.floor(time / sprite.interval));
  const col = index % sprite.cols;
  const row = Math.floor(index / sprite.cols);
  return (
    <div
      aria-hidden
      className="aspect-video w-full rounded-lg bg-raised bg-no-repeat"
      style={{
        backgroundImage: `url(${sprite.url})`,
        backgroundSize: `${sprite.cols * 100}% ${sprite.rows * 100}%`,
        backgroundPosition: `${sprite.cols > 1 ? (col / (sprite.cols - 1)) * 100 : 0}% ${sprite.rows > 1 ? (row / (sprite.rows - 1)) * 100 : 0}%`,
      }}
    />
  );
}

interface Props {
  candidate: Candidate;
  sprite: Sprite | null;
  selected: boolean;
  busy: boolean;
  ref?: Ref<HTMLElement>;
  onSelect: () => void;
  onPreview: () => void;
  onStatus: (status: "new" | "accepted" | "rejected") => void;
  onCreateClip: () => void;
}

export function CandidateCard({ candidate, sprite, selected, busy, ref, onSelect, onPreview, onStatus, onCreateClip }: Props) {
  const [open, setOpen] = useState(false);
  const rejected = candidate.status === "rejected";

  return (
    <article
      ref={ref}
      onClick={onSelect}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "scroll-mt-24 rounded-card border bg-surface p-3 transition-[border-color,opacity] sm:p-4",
        selected ? "border-accent/60" : "border-line",
        rejected && "opacity-55",
      )}
    >
      <div className="flex gap-3 sm:gap-4">
        <button
          type="button"
          onClick={onPreview}
          aria-label="Посмотреть фрагмент"
          className="group relative w-28 shrink-0 cursor-pointer self-start sm:w-40"
        >
          <Thumbnail sprite={sprite} time={candidate.start + 1} />
          <span className="absolute inset-0 flex items-center justify-center rounded-lg bg-black/35 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
            <Play className="size-6 fill-white text-white" />
          </span>
          <Mono className="absolute right-1 bottom-1 rounded bg-black/75 px-1 text-[11px] text-white">{duration(candidate.duration)}</Mono>
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-3">
            <h3 className="min-w-0 flex-1 text-[15px] leading-snug font-medium">{candidate.title}</h3>
            <ScoreBadge score={candidate.score} />
          </div>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
            <Mono>
              {timecode(candidate.start)}–{timecode(candidate.end)}
            </Mono>
            {candidate.status === "accepted" ? <Badge tone="ok" className="h-5">Принят</Badge> : null}
            {rejected ? <Badge className="h-5">Отклонён</Badge> : null}
          </p>
          {candidate.hook_text ? (
            <p className="mt-2 text-sm">
              <span className="mr-1.5 text-xs font-medium tracking-wide text-accent uppercase">Хук</span>
              {candidate.hook_text}
            </p>
          ) : null}
          <p className="mt-1.5 line-clamp-2 text-sm text-muted">{candidate.why || candidate.reason}</p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {candidate.clip_id ? (
          <Link
            href={`/clips/${candidate.clip_id}`}
            className="inline-flex h-8 items-center gap-1.5 rounded-control bg-accent px-3 text-[13px] font-semibold text-accent-ink hover:brightness-95"
          >
            <Scissors className="size-3.5" />
            Открыть клип
          </Link>
        ) : (
          <Button size="sm" variant="primary" disabled={busy} onClick={onCreateClip}>
            <Scissors className="size-3.5" />
            Сделать клип
          </Button>
        )}
        {!candidate.clip_id ? (
          <>
            <Button size="sm" disabled={busy} aria-pressed={candidate.status === "accepted"} onClick={() => onStatus(candidate.status === "accepted" ? "new" : "accepted")}>
              <Check className="size-3.5" />
              {candidate.status === "accepted" ? "Снять отметку" : "Принять"}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} aria-pressed={rejected} onClick={() => onStatus(rejected ? "new" : "rejected")}>
              <X className="size-3.5" />
              {rejected ? "Вернуть" : "Отклонить"}
            </Button>
          </>
        ) : null}
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
          className="ml-auto inline-flex h-8 cursor-pointer items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:text-fg"
        >
          Разбор
          <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
        </button>
      </div>

      {open ? (
        <div className="mt-3 space-y-4 border-t border-line pt-4">
          {candidate.criteria ? (
            <CriteriaBreakdown criteria={candidate.criteria} />
          ) : (
            <p className="text-xs text-muted">Первичная оценка дешёвой модели: {candidate.first_pass_score}/100. В шорт-лист для детальной оценки не попал.</p>
          )}
          {candidate.why ? <p className="text-sm text-muted">{candidate.why}</p> : null}
          <p className="rounded-control bg-bg p-3 text-sm leading-relaxed text-muted">{candidate.text}</p>
        </div>
      ) : null}
    </article>
  );
}
