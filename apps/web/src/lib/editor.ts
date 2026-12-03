import type { ClipEdit, Edl, PreviewKey, Segment } from "@clipforge/shared";

/** The editable state of a clip, as the API's `ClipEdit` with every field present. */
export interface EditState {
  deleted: number[];
  texts: Record<string, string>;
  captions_enabled: boolean;
  caption_preset: string;
  hook_text: string;
  cta_text: string;
  framing: { mode: "auto" | "single" | "contain"; x: number };
}

export function stateFromEdl(edl: Edl, fallbackCta: string): EditState {
  const hook = edl.overlays?.find((overlay) => overlay.kind === "hook");
  const cta = edl.overlays?.find((overlay) => overlay.kind === "cta");
  const manual = edl.framing?.manual;
  return {
    deleted: edl.words.filter((word) => word.deleted).map((word) => word.index),
    texts: {},
    captions_enabled: edl.captions?.enabled ?? true,
    caption_preset: edl.captions?.preset ?? "bold-pop",
    hook_text: hook?.text ?? "",
    cta_text: cta?.text ?? fallbackCta,
    framing: manual ? { mode: manual.mode, x: manual.x ?? 0.5 } : { mode: "auto", x: 0.5 },
  };
}

export function toRequest(state: EditState): ClipEdit {
  return { ...state };
}

export function sameState(a: EditState, b: EditState): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function clipDuration(segments: Segment[]): number {
  return segments.reduce((sum, segment) => sum + (segment.src_end - segment.src_start), 0);
}

/** Clip time for a source time; removed ranges snap to the next kept frame. */
export function toClipTime(segments: Segment[], sourceTime: number): number {
  let cursor = 0;
  for (const segment of segments) {
    if (sourceTime < segment.src_start) return cursor;
    if (sourceTime <= segment.src_end) return cursor + (sourceTime - segment.src_start);
    cursor += segment.src_end - segment.src_start;
  }
  return cursor;
}

export function toSourceTime(segments: Segment[], clipTime: number): number {
  let cursor = 0;
  for (const segment of segments) {
    const length = segment.src_end - segment.src_start;
    if (clipTime <= cursor + length) return segment.src_start + Math.max(0, clipTime - cursor);
    cursor += length;
  }
  return segments.at(-1)?.src_end ?? 0;
}

export interface Crop {
  mode: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Framing in force at a source time, interpolated between keys unless the next one is a cut. */
export function cropAt(keys: PreviewKey[], sourceTime: number): Crop {
  let previous = keys[0];
  let next: PreviewKey | undefined;
  for (const key of keys) {
    if (key.t <= sourceTime) previous = key;
    else {
      next = key;
      break;
    }
  }
  if (!previous) return { mode: "contain", x: 0, y: 0, w: 1, h: 1 };
  if (previous.mode !== "single" || !next || next.cut || next.mode !== "single" || sourceTime <= previous.t) {
    return previous;
  }
  const f = (sourceTime - previous.t) / (next.t - previous.t);
  return { ...previous, x: previous.x + (next.x - previous.x) * f, y: previous.y + (next.y - previous.y) * f };
}
