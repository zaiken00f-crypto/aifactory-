"use client";

import type { CaptionPreset, Clip, Edl, EdlWord } from "@clipforge/shared";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Redo2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote, Mono } from "@/components/ui/primitives";
import { api, keys } from "@/lib/api";
import { cn } from "@/lib/cn";
import { sameState, stateFromEdl, toRequest, type EditState } from "@/lib/editor";
import { duration } from "@/lib/format";
import { ClipPreview, type PreviewHandle } from "./clip-preview";
import { CaptionsPanel, FramingPanel, OverlaysPanel, Segmented } from "./panels";
import { TranscriptEditor, type TranscriptMode } from "./transcript-editor";

interface Props {
  clip: Clip;
  edl: Edl;
  hlsUrl: string | null;
  presets: CaptionPreset[];
}

const SAVE_DELAY_MS = 450;
const COALESCE_MS = 1000;

function isTyping(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(target.tagName));
}

/** Non-destructive clip editor: every change is a new EDL revision, the preview needs no render. */
export function ClipEditor({ clip, edl, hlsUrl, presets }: Props) {
  const client = useQueryClient();
  const preview = useRef<PreviewHandle>(null);
  const lastCommit = useRef({ tag: "", at: 0 });
  const [state, setState] = useState<EditState>(() => stateFromEdl(edl, ""));
  const [saved, setSaved] = useState(state);
  const [history, setHistory] = useState<{ past: EditState[]; future: EditState[] }>({ past: [], future: [] });
  const [mode, setMode] = useState<TranscriptMode>("cut");
  const [view, setView] = useState<"preview" | "render">("preview");
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const save = useMutation({
    scope: { id: `clip-edit-${clip.id}` },
    mutationFn: (next: EditState) => api.editClip(clip.id, toRequest(next)),
    onSuccess: (data, next) => {
      setSaved(next);
      client.setQueryData(keys.clip(clip.id), data);
    },
  });
  const render = useMutation({
    mutationFn: async () => {
      if (!sameState(state, saved)) await save.mutateAsync(state);
      return api.renderClip(clip.id);
    },
    onSuccess: (data) => {
      client.setQueryData(keys.clip(clip.id), data);
      setView("render");
    },
  });

  const dirty = !sameState(state, saved);
  const saveNow = save.mutate;
  useEffect(() => {
    if (!dirty) return;
    const timer = window.setTimeout(() => saveNow(state), SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [state, dirty, saveNow]);

  const commit = useCallback((patch: Partial<EditState>, tag: string) => {
    const now = Date.now();
    const coalesce = tag === lastCommit.current.tag && now - lastCommit.current.at < COALESCE_MS;
    lastCommit.current = { tag, at: now };
    setState((current) => {
      if (!coalesce) setHistory((h) => ({ past: [...h.past.slice(-99), current], future: [] }));
      return { ...current, ...patch };
    });
  }, []);

  const undo = useCallback(() => {
    const previous = history.past.at(-1);
    if (!previous) return;
    lastCommit.current.tag = "";
    setHistory({ past: history.past.slice(0, -1), future: [state, ...history.future] });
    setState(previous);
  }, [history, state]);

  const redo = useCallback(() => {
    const next = history.future[0];
    if (!next) return;
    lastCommit.current.tag = "";
    setHistory({ past: [...history.past, state], future: history.future.slice(1) });
    setState(next);
  }, [history, state]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
        if (event.target instanceof HTMLInputElement) return; // keep native undo inside text fields
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
      } else if (event.key === " " && !isTyping(event.target)) {
        event.preventDefault();
        preview.current?.toggle();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, redo]);

  const deleted = useMemo(() => new Set(state.deleted), [state.deleted]);
  const words = edl.words;
  const onSourceTime = useCallback(
    (time: number) => {
      const word = words.find((w) => time >= w.start && time < w.end);
      setActiveIndex(word ? word.index : null);
    },
    [words],
  );

  function toggleWords(indexes: number[], makeDeleted: boolean) {
    const next = new Set(state.deleted);
    for (const index of indexes) {
      if (makeDeleted) next.add(index);
      else next.delete(index);
    }
    if (next.size >= words.length) return; // the clip needs at least one word
    commit({ deleted: [...next].sort((a, b) => a - b) }, `words-${Date.now()}`);
  }

  const latest = clip.renders[0];
  const rendering = latest?.status === "queued" || latest?.status === "running" || render.isPending;
  const upToDate = latest?.status === "done" && !latest.stale && !dirty;
  const canShowRender = latest?.status === "done" && Boolean(latest.url);
  const filename = `${(clip.title || "clip").replace(/[^\p{L}\p{N}]+/gu, "-").slice(0, 60)}.mp4`;
  const preset = presets.find((item) => item.name === (edl.captions?.preset ?? "bold-pop"));
  const cuts = Math.max(0, edl.segments.length - 1);
  const renderStep = clip.steps.findLast((step) => step.step === "render" && step.status === "running");

  return (
    <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
      <div className="space-y-3 lg:sticky lg:top-8 lg:self-start">
        {canShowRender ? (
          <div className="flex justify-center">
            <Segmented
              label="Что показывать"
              value={view}
              onChange={setView}
              options={[
                { id: "preview", label: "Превью" },
                { id: "render", label: "Готовый файл" },
              ]}
            />
          </div>
        ) : null}

        {view === "render" && canShowRender && latest?.url ? (
          <div className="mx-auto w-full max-w-[340px]">
            <video key={latest.id} src={latest.url} controls playsInline className="aspect-[9/16] w-full rounded-card border border-line bg-black" />
            {latest.stale || dirty ? <p className="mt-2 text-center text-xs text-warn">Монтаж изменился после этого рендера</p> : null}
          </div>
        ) : hlsUrl && clip.preview ? (
          <ClipPreview ref={preview} src={hlsUrl} segments={edl.segments} preview={clip.preview} preset={preset} onSourceTime={onSourceTime} />
        ) : (
          <div className="mx-auto flex aspect-[9/16] w-full max-w-[340px] items-center justify-center rounded-card border border-line bg-surface px-8 text-center text-sm text-muted">
            Превью недоступно: прокси-файл ещё не готов
          </div>
        )}

        <div className="mx-auto flex max-w-[340px] gap-2">
          <Button variant={upToDate ? "secondary" : "primary"} className="flex-1" disabled={rendering} onClick={() => render.mutate()}>
            {rendering ? `Рендерится… ${renderStep ? `${Math.round(renderStep.progress * 100)}%` : ""}` : upToDate ? "Отрендерить заново" : "Отрендерить 9:16"}
          </Button>
          {canShowRender && latest?.url ? (
            <a
              href={`${latest.url}?download=${encodeURIComponent(filename)}`}
              className={cn(
                "inline-flex h-10 items-center gap-2 rounded-control px-4 text-sm font-semibold",
                upToDate ? "bg-accent text-accent-ink hover:brightness-95" : "border border-line bg-raised text-fg",
              )}
            >
              <Download className="size-4" />
              Скачать
            </a>
          ) : null}
        </div>
        {render.error ? <ErrorNote className="mx-auto max-w-[340px]">{render.error.message}</ErrorNote> : null}
      </div>

      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" onClick={undo} disabled={history.past.length === 0} aria-label="Отменить" title="Отменить (Ctrl+Z)">
            <Undo2 className="size-4" />
          </Button>
          <Button size="sm" variant="ghost" onClick={redo} disabled={history.future.length === 0} aria-label="Вернуть" title="Вернуть (Ctrl+Shift+Z)">
            <Redo2 className="size-4" />
          </Button>
          <p className="text-xs text-muted" aria-live="polite">
            {save.error ? null : dirty || save.isPending ? "Сохраняю…" : <>Сохранено · версия <Mono>{clip.revision}</Mono></>}
          </p>
          <p className="ml-auto flex items-center gap-3 text-sm text-muted">
            <span>
              <Mono className="text-fg">{duration(clip.duration ?? 0)}</Mono>
            </span>
            <span>
              склеек: <Mono className="text-fg">{cuts}</Mono>
            </span>
            {latest?.status === "done" && (latest.stale || dirty) ? <Badge tone="warn">Рендер устарел</Badge> : null}
          </p>
        </div>
        {save.error ? (
          <ErrorNote>
            Не сохранено: {save.error.message === "the clip is too short" ? "клип получился слишком коротким" : save.error.message}
          </ErrorNote>
        ) : null}

        <Card className="p-4">
          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
            <h2 className="text-sm font-medium">Текст</h2>
            <Segmented
              label="Режим правки текста"
              value={mode}
              onChange={setMode}
              options={[
                { id: "cut", label: "Вырезать" },
                { id: "text", label: "Исправить слова" },
              ]}
            />
            <p className="ml-auto text-xs text-faint">
              {mode === "cut" ? "Клик — вырезать или вернуть · Shift — диапазон · Alt — перейти" : "Клик по слову — исправить написание в субтитрах"}
            </p>
          </div>
          <TranscriptEditor
            words={words}
            deleted={deleted}
            texts={state.texts}
            mode={mode}
            activeIndex={activeIndex}
            onToggle={toggleWords}
            onText={(index, text) => commit({ texts: { ...state.texts, [String(index)]: text } }, `text-${index}`)}
            onSeek={(word: EdlWord) => preview.current?.seekSource(word.start)}
          />
          <p className="mt-3 border-t border-line pt-3 text-xs text-muted">
            Серые слова по краям — соседний текст выпуска: кликните, чтобы расширить клип. Паузы длиннее 0,7 с укорачиваются автоматически.
          </p>
        </Card>

        <Card className="p-4">
          <h2 className="mb-3 text-sm font-medium">Субтитры</h2>
          <CaptionsPanel state={state} presets={presets} onChange={commit} />
        </Card>

        <Card className="p-4">
          <h2 className="mb-3 text-sm font-medium">Хук и призыв</h2>
          <OverlaysPanel state={state} onChange={commit} />
        </Card>

        <Card className="p-4">
          <h2 className="mb-3 text-sm font-medium">Кадр</h2>
          <FramingPanel state={state} onChange={commit} />
        </Card>
      </div>
    </div>
  );
}
