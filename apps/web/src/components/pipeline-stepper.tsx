"use client";

import type { Step } from "@clipforge/shared";
import { Check, CircleDashed, Loader2, RotateCw, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { usd } from "@/lib/format";
import { STEP_LABELS } from "@/lib/labels";
import { Mono, ProgressBar } from "./ui/primitives";

function StepIcon({ status }: { status: string }) {
  const base = "flex size-6 shrink-0 items-center justify-center rounded-full";
  if (status === "done") return <span className={cn(base, "bg-ok/15 text-ok")}><Check className="size-3.5" strokeWidth={3} /></span>;
  if (status === "failed") return <span className={cn(base, "bg-bad/15 text-bad")}><X className="size-3.5" strokeWidth={3} /></span>;
  if (status === "running") return <span className={cn(base, "bg-accent/15 text-accent")}><Loader2 className="size-3.5 animate-spin" strokeWidth={3} /></span>;
  return <span className={cn(base, "bg-raised text-faint")}><CircleDashed className="size-3.5" /></span>;
}

interface Props {
  steps: Step[];
  onRetry?: (step: Step) => void;
  retrying?: boolean;
  className?: string;
}

/** Pipeline status: one cell per step with progress, cost and an individual restart. */
export function PipelineStepper({ steps, onRetry, retrying, className }: Props) {
  return (
    <ol className={cn("grid grid-cols-2 gap-2 lg:grid-cols-3 2xl:grid-cols-6", className)}>
      {steps.map((step) => {
        const label = STEP_LABELS[step.step] ?? { title: step.step, hint: "" };
        const canRetry = onRetry && (step.status === "failed" || step.status === "done");
        return (
          <li
            key={step.id}
            className={cn(
              "group relative rounded-control border bg-surface p-3",
              step.status === "failed" ? "border-bad/40" : step.status === "running" ? "border-accent/40" : "border-line",
            )}
          >
            <div className="flex items-center gap-2">
              <StepIcon status={step.status} />
              <span className={cn("truncate text-sm font-medium", step.status === "pending" && "text-muted")}>{label.title}</span>
              {canRetry ? (
                <button
                  type="button"
                  title="Перезапустить шаг и всё, что от него зависит"
                  aria-label={`Перезапустить шаг «${label.title}»`}
                  disabled={retrying}
                  onClick={() => onRetry(step)}
                  className={cn(
                    "ml-auto flex size-6 cursor-pointer items-center justify-center rounded-md text-muted hover:bg-raised hover:text-fg disabled:opacity-40",
                    step.status === "done" && "opacity-0 group-hover:opacity-100 focus-visible:opacity-100",
                  )}
                >
                  <RotateCw className="size-3.5" />
                </button>
              ) : null}
            </div>
            <p
              className={cn(
                "mt-2 line-clamp-2 text-xs leading-4 sm:min-h-8",
                step.status === "failed" ? "text-bad" : "text-muted",
                step.status !== "failed" && step.status !== "running" && "hidden sm:block",
              )}
            >
              {step.status === "failed" ? step.error : step.status === "running" && step.message ? step.message : label.hint}
            </p>
            <div className="mt-2 flex h-4 items-center gap-2 text-xs text-faint">
              {step.status === "running" ? (
                <>
                  <ProgressBar value={step.progress} className="flex-1" />
                  <Mono>{Math.round(step.progress * 100)}%</Mono>
                </>
              ) : step.status === "done" ? (
                <>
                  <Mono>{usd(step.cost_usd)}</Mono>
                  {step.cached ? <span>из кэша</span> : null}
                </>
              ) : step.status === "queued" ? (
                <span>в очереди</span>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
