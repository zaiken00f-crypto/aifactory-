// Friendly aliases over the generated OpenAPI types. `api.d.ts` is generated: never edit it by hand.
import type { components } from "./api";

type Schemas = components["schemas"];

export type Video = Schemas["VideoOut"];
export type VideoCreate = Schemas["VideoCreate"];
export type Step = Schemas["StepOut"];
export type Sprite = Schemas["SpriteOut"];
export type Chapter = Schemas["ChapterOut"];
export type Candidate = Schemas["CandidateOut"];
export type PlatformCopy = Schemas["PlatformCopyOut"];
export type Clip = Schemas["ClipOut"];
export type Render = Schemas["RenderOut"];
export type Edl = Schemas["Edl"];
export type EdlWord = Schemas["EdlWord"];
export type Segment = Schemas["Segment"];
export type ClipEdit = Schemas["ClipEdit"];
export type Preview = Schemas["Preview"];
export type PreviewKey = Schemas["PreviewKey"];
export type CaptionPreset = Schemas["CaptionPreset"];
export type Revision = Schemas["RevisionOut"];
export type Costs = Schemas["CostsOut"];
export type CostBucket = Schemas["CostBucket"];
export type ModelCall = Schemas["CallOut"];
export type AppConfig = Schemas["ConfigOut"];
export type Me = Schemas["MeOut"];

export type StepStatus = "pending" | "queued" | "running" | "done" | "failed";
export type CandidateStatus = "new" | "accepted" | "rejected";

/** Payload of a server-sent event on /api/v1/events. */
export interface LiveEvent {
  event: "step" | "video";
  video_id?: string;
  clip_id?: string | null;
  step_id?: string;
  step?: string;
  status?: string;
  progress?: number;
  message?: string;
  error?: string | null;
}
