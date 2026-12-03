"use client";

import type { Clip } from "@clipforge/shared";
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/cn";
import { PLATFORM_LABELS } from "@/lib/labels";
import { Card } from "./ui/primitives";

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

export function PlatformCopy({ clip }: { clip: Clip }) {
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
