"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link2, ShieldAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api, keys } from "@/lib/api";
import { Button } from "./ui/button";
import { Card, ErrorNote } from "./ui/primitives";

function sourceKind(url: string): "youtube" | "drive" | "unknown" {
  if (/^https:\/\/((www|m)\.)?(youtube\.com|youtu\.be)\//i.test(url)) return "youtube";
  if (/^https:\/\/(drive|docs)\.google\.com\//i.test(url)) return "drive";
  return "unknown";
}

export function AddVideoForm() {
  const router = useRouter();
  const client = useQueryClient();
  const [url, setUrl] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const trimmed = url.trim();
  const kind = sourceKind(trimmed);

  const create = useMutation({
    mutationFn: () => api.createVideo({ url: trimmed, rights_confirmed: confirmed, title: "" }),
    onSuccess: (video) => {
      void client.invalidateQueries({ queryKey: keys.videos });
      router.push(`/videos/${video.id}`);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (trimmed && confirmed) create.mutate();
  }

  return (
    <Card className="p-4 md:p-5">
      <form onSubmit={submit} className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <label className="relative flex-1">
            <span className="sr-only">Ссылка на видео</span>
            <Link2 className="pointer-events-none absolute top-3 left-3 size-4 text-faint" />
            <input
              value={url}
              onChange={(event) => {
                setUrl(event.target.value);
                setConfirmed(false);
              }}
              placeholder="Ссылка на YouTube или Google Drive"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              className="h-10 w-full rounded-control border border-line bg-bg pr-3 pl-9 text-sm outline-none placeholder:text-faint focus:border-accent"
            />
          </label>
          <Button type="submit" variant="primary" disabled={!trimmed || !confirmed || create.isPending}>
            {create.isPending ? "Добавляю…" : "Найти клипы"}
          </Button>
        </div>

        {trimmed ? (
          <div className="rounded-control border border-warn/30 bg-warn/8 p-3 text-sm">
            <p className="flex gap-2 text-warn">
              <ShieldAlert className="mt-0.5 size-4 shrink-0" />
              <span>
                Скачивайте только своё видео или контент, на использование которого у вас есть права.
                {kind === "drive" ? " Файл на Google Drive должен быть открыт по ссылке." : ""}
                {kind === "unknown" ? " Поддерживаются ссылки YouTube и Google Drive." : ""}
              </span>
            </p>
            <label className="mt-2.5 flex cursor-pointer items-center gap-2.5 pl-6 text-fg">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
                className="size-4 accent-(--color-accent)"
              />
              Это мой контент или у меня есть права на него
            </label>
          </div>
        ) : null}

        {create.error ? <ErrorNote>{create.error.message}</ErrorNote> : null}
      </form>
    </Card>
  );
}
