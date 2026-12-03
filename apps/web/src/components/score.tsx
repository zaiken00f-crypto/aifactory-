import { cn } from "@/lib/cn";
import { CRITERIA_LABELS, scoreTone } from "@/lib/labels";

export function ScoreBadge({ score, className }: { score: number | null; className?: string }) {
  if (score === null) {
    return <span className={cn("font-mono text-sm text-faint", className)} title="Ещё не оценён">—</span>;
  }
  const tone = scoreTone(score);
  return (
    <span
      title="Оценка виральности, 0–100"
      className={cn(
        "inline-flex h-8 min-w-11 items-center justify-center rounded-lg px-2 font-mono text-base font-semibold tabular-nums",
        tone === "ok" && "bg-ok/15 text-ok",
        tone === "accent" && "bg-accent/15 text-accent",
        tone === "neutral" && "bg-raised text-muted",
        className,
      )}
    >
      {score}
    </span>
  );
}

export function CriteriaBreakdown({ criteria }: { criteria: Record<string, number> }) {
  return (
    <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
      {Object.entries(CRITERIA_LABELS).map(([key, label]) => {
        const value = criteria[key] ?? 0;
        return (
          <div key={key} className="flex items-center gap-3 text-xs">
            <dt className="w-40 shrink-0 truncate text-muted">{label}</dt>
            <dd className="flex flex-1 items-center gap-2">
              <span className="h-1 flex-1 overflow-hidden rounded-full bg-line">
                <span
                  className={cn("block h-full rounded-full", value >= 8 ? "bg-ok" : value >= 5 ? "bg-accent" : "bg-faint")}
                  style={{ width: `${value * 10}%` }}
                />
              </span>
              <span className="w-4 text-right font-mono tabular-nums">{value}</span>
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
