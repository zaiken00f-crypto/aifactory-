"use client";

import type { EdlWord } from "@clipforge/shared";
import { useRef, useState } from "react";
import { cn } from "@/lib/cn";

export type TranscriptMode = "cut" | "text";

interface Props {
  words: EdlWord[];
  deleted: Set<number>;
  texts: Record<string, string>;
  mode: TranscriptMode;
  activeIndex: number | null;
  onToggle: (indexes: number[], makeDeleted: boolean) => void;
  onText: (index: number, text: string) => void;
  onSeek: (word: EdlWord) => void;
}

/** The clip as text. Clicking a word cuts or restores it; words outside the clip extend it. */
export function TranscriptEditor({ words, deleted, texts, mode, activeIndex, onToggle, onText, onSeek }: Props) {
  const anchor = useRef<number | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const live = words.filter((word) => !deleted.has(word.index));
  const firstLive = live[0]?.index ?? Infinity;
  const lastLive = live.at(-1)?.index ?? -Infinity;

  function click(word: EdlWord, event: React.MouseEvent) {
    if (event.altKey || event.metaKey || event.ctrlKey) {
      onSeek(word);
      return;
    }
    if (mode === "text") {
      if (!deleted.has(word.index)) setEditing(word.index);
      return;
    }
    const makeDeleted = !deleted.has(word.index);
    const outside = word.index < firstLive || word.index > lastLive;
    if (outside && Number.isFinite(firstLive)) {
      // A word beyond the clip edge extends the clip up to it, without leaving a hole.
      const [from, to] = word.index < firstLive ? [word.index, firstLive - 1] : [lastLive + 1, word.index];
      onToggle(words.filter((w) => w.index >= from && w.index <= to).map((w) => w.index), false);
    } else if (event.shiftKey && anchor.current !== null) {
      const [from, to] = [Math.min(anchor.current, word.index), Math.max(anchor.current, word.index)];
      onToggle(words.filter((w) => w.index >= from && w.index <= to).map((w) => w.index), deleted.has(anchor.current));
    } else {
      onToggle([word.index], makeDeleted);
    }
    anchor.current = word.index;
  }

  return (
    <p className="max-h-[420px] overflow-y-auto text-[15px] leading-8" lang="kk">
      {words.map((word) => {
        const isDeleted = deleted.has(word.index);
        const outside = word.index < firstLive || word.index > lastLive;
        const text = texts[String(word.index)] ?? word.text;
        if (editing === word.index) {
          return (
            <input
              key={word.index}
              autoFocus
              defaultValue={text}
              aria-label="Текст слова в субтитрах"
              size={Math.max(3, text.length)}
              className="mx-0.5 h-7 rounded-md border border-accent bg-bg px-1.5 text-[15px] outline-none"
              onBlur={(event) => {
                const value = event.target.value.trim();
                if (value && value !== text) onText(word.index, value);
                setEditing(null);
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.currentTarget.blur();
                if (event.key === "Escape") setEditing(null);
              }}
            />
          );
        }
        return (
          <button
            key={word.index}
            type="button"
            onClick={(event) => click(word, event)}
            aria-pressed={mode === "cut" ? !isDeleted : undefined}
            title={mode === "cut" ? (isDeleted ? "Вернуть в клип" : "Вырезать") : "Исправить текст"}
            className={cn(
              "cursor-pointer rounded px-[3px] py-0.5 transition-colors hover:bg-raised",
              isDeleted && outside && "text-faint/70",
              isDeleted && !outside && "text-faint line-through decoration-bad/70",
              !isDeleted && word.index === activeIndex && "bg-accent/25",
              mode === "text" && isDeleted && "cursor-default hover:bg-transparent",
            )}
          >
            {text}
          </button>
        );
      })}
    </p>
  );
}
