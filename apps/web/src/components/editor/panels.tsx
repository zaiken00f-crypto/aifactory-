"use client";

import type { CaptionPreset } from "@clipforge/shared";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { EditState } from "@/lib/editor";

type Change = (patch: Partial<EditState>, tag: string) => void;

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1.5 flex items-baseline justify-between gap-3">
        <span className="text-muted">{label}</span>
        {hint ? <span className="text-xs text-faint">{hint}</span> : null}
      </span>
      {children}
    </label>
  );
}

const inputClass = "h-10 w-full rounded-control border border-line bg-bg px-3 text-sm outline-none placeholder:text-faint focus:border-accent";

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string }[]; onChange: (value: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-control border border-line bg-bg p-0.5">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          role="radio"
          aria-checked={value === option.id}
          onClick={() => onChange(option.id)}
          className={cn("h-7 cursor-pointer rounded-lg px-3 text-[13px] transition-colors", value === option.id ? "bg-raised text-fg" : "text-muted hover:text-fg")}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function CaptionsPanel({ state, presets, onChange }: { state: EditState; presets: CaptionPreset[]; onChange: Change }) {
  return (
    <div className="space-y-3">
      <label className="flex cursor-pointer items-center gap-2.5 text-sm">
        <input
          type="checkbox"
          checked={state.captions_enabled}
          onChange={(event) => onChange({ captions_enabled: event.target.checked }, "captions")}
          className="size-4 accent-(--color-accent)"
        />
        Показывать субтитры
      </label>
      <div role="radiogroup" aria-label="Стиль субтитров" className={cn("grid grid-cols-2 gap-2 sm:grid-cols-4", !state.captions_enabled && "opacity-45")}>
        {presets.map((preset) => {
          const sample = preset.uppercase === false ? "Сөз үлгі" : "СӨЗ ҮЛГІ";
          const [first, second] = sample.split(" ");
          return (
            <button
              key={preset.name}
              type="button"
              role="radio"
              aria-checked={state.caption_preset === preset.name}
              disabled={!state.captions_enabled}
              onClick={() => onChange({ caption_preset: preset.name }, "preset")}
              className={cn(
                "cursor-pointer rounded-control border bg-[#2b2e36] px-2 pt-3 pb-2 text-center transition-colors disabled:cursor-not-allowed",
                state.caption_preset === preset.name ? "border-accent" : "border-line hover:border-faint",
              )}
            >
              <span
                className="block text-base leading-tight [paint-order:stroke_fill]"
                style={{ fontWeight: preset.weight ?? 900, color: preset.color ?? "#fff", WebkitTextStroke: `3px ${preset.outline_color ?? "#000"}` }}
              >
                <span style={{ color: preset.highlight ?? "#FFE14A" }}>{first}</span> {preset.max_words === 1 ? "" : second}
              </span>
              <span className="mt-2 block text-xs text-muted">{preset.label || preset.name}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function OverlaysPanel({ state, onChange }: { state: EditState; onChange: Change }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Хук" hint="первые 2,4 с">
        <input
          value={state.hook_text}
          maxLength={120}
          placeholder="Без хука"
          onChange={(event) => onChange({ hook_text: event.target.value }, "hook")}
          className={inputClass}
        />
      </Field>
      <Field label="Призыв в конце" hint="клипы длиннее 8 с">
        <input
          value={state.cta_text}
          maxLength={120}
          placeholder="Без призыва"
          onChange={(event) => onChange({ cta_text: event.target.value }, "cta")}
          className={inputClass}
        />
      </Field>
    </div>
  );
}

export function FramingPanel({ state, onChange }: { state: EditState; onChange: Change }) {
  return (
    <div className="space-y-3">
      <Segmented
        label="Кадрирование"
        value={state.framing.mode}
        onChange={(mode) => onChange({ framing: { ...state.framing, mode } }, "framing-mode")}
        options={[
          { id: "auto", label: "Авто, за лицом" },
          { id: "single", label: "Вручную" },
          { id: "contain", label: "Весь кадр" },
        ]}
      />
      {state.framing.mode === "single" ? (
        <Field label="Положение кадра" hint="влево — вправо">
          <input
            type="range"
            min={0}
            max={1}
            step={0.005}
            value={state.framing.x}
            onChange={(event) => onChange({ framing: { mode: "single", x: Number(event.target.value) } }, "framing-x")}
            className="w-full accent-(--color-accent)"
          />
        </Field>
      ) : (
        <p className="text-xs text-muted">
          {state.framing.mode === "auto"
            ? "Кадр следует за самым крупным лицом; там, где лица нет, показывается весь кадр на размытом фоне."
            : "Весь исходный кадр на размытом фоне. В превью фон показан тёмным."}
        </p>
      )}
    </div>
  );
}
