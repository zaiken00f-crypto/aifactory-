"use client";

import type { CostBucket } from "@clipforge/shared";
import { useQuery } from "@tanstack/react-query";
import { Receipt } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Card, EmptyState, ErrorNote, Mono, Skeleton } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { dateTime, usd } from "@/lib/format";
import { STEP_LABELS } from "@/lib/labels";

function Buckets({ title, items, label }: { title: string; items: CostBucket[]; label?: (bucket: CostBucket) => string }) {
  const max = Math.max(...items.map((item) => item.cost_usd), 0.000001);
  return (
    <Card className="p-4">
      <h2 className="text-sm font-medium">{title}</h2>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted">Нет данных</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {items.slice(0, 8).map((item) => (
            <li key={item.key} className="text-sm">
              <div className="flex items-baseline gap-3">
                <span className="min-w-0 flex-1 truncate">{label ? label(item) : item.label}</span>
                <span className="text-xs text-faint">{item.calls} выз.</span>
                <Mono>{usd(item.cost_usd)}</Mono>
              </div>
              <div className="mt-1 h-1 rounded-full bg-line">
                <div className="h-full rounded-full bg-accent" style={{ width: `${(item.cost_usd / max) * 100}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function CostsPage() {
  const costs = useQuery({ queryKey: keys.costs, queryFn: api.costs });
  const config = useQuery({ queryKey: keys.config, queryFn: api.config, staleTime: 300_000 });

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Расходы</h1>
            <p className="mt-1 text-sm text-muted">Каждый вызов модели записывается: задача, токены, время и цена.</p>
          </div>
          {costs.data ? (
            <p className="text-right">
              <span className="block text-xs text-faint">Всего</span>
              <Mono className="text-3xl font-semibold">{usd(costs.data.total_usd)}</Mono>
            </p>
          ) : null}
        </div>

        {costs.isPending ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <Skeleton className="h-44 rounded-card" />
            <Skeleton className="h-44 rounded-card" />
            <Skeleton className="h-44 rounded-card" />
          </div>
        ) : costs.error ? (
          <ErrorNote>{costs.error.message}</ErrorNote>
        ) : costs.data.recent.length === 0 ? (
          <EmptyState icon={<Receipt className="size-5" />} title="Вызовов моделей ещё не было">
            Расходы появятся после обработки первого видео.
          </EmptyState>
        ) : (
          <>
            <div className="grid gap-4 lg:grid-cols-3">
              <Buckets title="По видео" items={costs.data.by_video} />
              <Buckets title="По моделям" items={costs.data.by_model} />
              <Buckets title="По шагам" items={costs.data.by_step} label={(bucket) => STEP_LABELS[bucket.key]?.title ?? bucket.label} />
            </div>

            <Card className="overflow-hidden">
              <h2 className="px-4 pt-4 text-sm font-medium">Последние вызовы</h2>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[720px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-faint">
                      <th className="px-4 py-2 font-normal">Время</th>
                      <th className="px-2 py-2 font-normal">Шаг</th>
                      <th className="px-2 py-2 font-normal">Модель</th>
                      <th className="px-2 py-2 text-right font-normal">Вход</th>
                      <th className="px-2 py-2 text-right font-normal">Выход</th>
                      <th className="px-2 py-2 text-right font-normal">Сек.</th>
                      <th className="px-4 py-2 text-right font-normal">Цена</th>
                    </tr>
                  </thead>
                  <tbody>
                    {costs.data.recent.map((call) => (
                      <tr key={call.id} className="border-b border-line/60 last:border-0">
                        <td className="px-4 py-2 whitespace-nowrap text-muted">{dateTime(call.created_at)}</td>
                        <td className="px-2 py-2">{STEP_LABELS[call.step]?.title ?? call.step}</td>
                        <td className="px-2 py-2">
                          <Mono className={call.ok ? "" : "text-bad"} title={call.error ?? undefined}>{call.model}</Mono>
                        </td>
                        <td className="px-2 py-2 text-right">
                          <Mono>{call.audio_seconds > 0 ? `${Math.round(call.audio_seconds / 60)} мин` : call.input_tokens.toLocaleString("ru-RU")}</Mono>
                        </td>
                        <td className="px-2 py-2 text-right"><Mono>{call.output_tokens.toLocaleString("ru-RU")}</Mono></td>
                        <td className="px-2 py-2 text-right"><Mono>{(call.duration_ms / 1000).toFixed(1)}</Mono></td>
                        <td className="px-4 py-2 text-right"><Mono>{usd(call.cost_usd)}</Mono></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </>
        )}

        {config.data ? (
          <Card className="p-4">
            <h2 className="text-sm font-medium">Модели</h2>
            <p className="mt-1 text-xs text-muted">
              Меняются в <Mono>config/models.yaml</Mono> без правки кода. Цены проверены {config.data.pricing_verified_at}. Лимит на видео:{" "}
              <Mono>{usd(config.data.budget_per_video)}</Mono>.
            </p>
            <ul className="mt-3 divide-y divide-line text-sm">
              {config.data.models.map((model) => (
                <li key={model.task} className="flex flex-wrap items-center gap-x-4 py-2">
                  <span className="w-40">{STEP_LABELS[model.task]?.title ?? model.task}</span>
                  <Mono>{model.model}</Mono>
                  <span className="ml-auto text-xs text-faint">{model.provider}</span>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
      </div>
    </AppShell>
  );
}
