import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-card border border-line bg-surface", className)} {...props} />;
}

type Tone = "neutral" | "ok" | "bad" | "info" | "warn" | "accent";

const tones: Record<Tone, string> = {
  neutral: "bg-raised text-muted",
  ok: "bg-ok/12 text-ok",
  bad: "bg-bad/12 text-bad",
  info: "bg-info/12 text-info",
  warn: "bg-warn/12 text-warn",
  accent: "bg-accent/15 text-accent",
};

export function Badge({ tone = "neutral", className, ...props }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-xs font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
      {...props}
    />
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn(
        "animate-shimmer rounded-control bg-[linear-gradient(90deg,var(--color-raised)_25%,var(--color-line)_50%,var(--color-raised)_75%)] bg-[length:200%_100%]",
        className,
      )}
    />
  );
}

export function ProgressBar({ value, tone = "accent", className }: { value: number; tone?: "accent" | "ok" | "bad"; className?: string }) {
  const color = tone === "ok" ? "bg-ok" : tone === "bad" ? "bg-bad" : "bg-accent";
  return (
    <div className={cn("h-1 overflow-hidden rounded-full bg-line", className)} role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn("h-full rounded-full transition-[width] duration-300", color)} style={{ width: `${Math.round(Math.min(1, Math.max(0, value)) * 100)}%` }} />
    </div>
  );
}

export function EmptyState({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-card border border-dashed border-line px-6 py-14 text-center">
      <div className="mb-4 flex size-12 items-center justify-center rounded-full bg-raised text-muted">{icon}</div>
      <p className="font-medium">{title}</p>
      {children ? <div className="mt-1.5 max-w-md text-sm text-muted">{children}</div> : null}
    </div>
  );
}

export function ErrorNote({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p role="alert" className={cn("rounded-control border border-bad/30 bg-bad/8 px-3 py-2 text-sm text-bad", className)}>
      {children}
    </p>
  );
}

export function Mono({ className, ...props }: HTMLAttributes<HTMLSpanElement>) {
  return <span className={cn("font-mono text-[0.92em] tabular-nums", className)} {...props} />;
}
