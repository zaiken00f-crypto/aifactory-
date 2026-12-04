import type { AppConfig, Candidate, CandidateStatus, Clip, ClipEdit, Costs, Me, Video, VideoCreate } from "@clipforge/shared";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function describe(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item: unknown) => (typeof item === "object" && item && "msg" in item ? String(item.msg) : ""))
      .filter(Boolean)
      .join("; ");
  }
  return fallback;
}

async function request<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method: init.method ?? "GET",
    credentials: "same-origin",
    headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  if (response.status === 401 && !window.location.pathname.startsWith("/login")) {
    window.location.assign("/login");
  }
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const detail = typeof payload === "object" && payload && "detail" in payload ? payload.detail : null;
    throw new ApiError(response.status, describe(detail, `Ошибка ${response.status}`));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  me: () => request<Me>("/auth/me"),
  login: (password: string) => request<Me>("/auth/login", { method: "POST", body: { password } }),
  logout: () => request<Me>("/auth/logout", { method: "POST" }),

  videos: () => request<Video[]>("/videos"),
  video: (id: string) => request<Video>(`/videos/${id}`),
  createVideo: (body: VideoCreate) => request<Video>("/videos", { method: "POST", body }),
  deleteVideo: (id: string) => request<void>(`/videos/${id}`, { method: "DELETE" }),
  retryStep: (videoId: string, stepId: string) =>
    request<Video>(`/videos/${videoId}/steps/${stepId}/retry`, { method: "POST" }),

  candidates: (videoId: string) => request<Candidate[]>(`/videos/${videoId}/candidates`),
  setCandidateStatus: (id: string, status: CandidateStatus) =>
    request<Candidate>(`/candidates/${id}`, { method: "PATCH", body: { status } }),
  createClip: (candidateId: string) => request<Clip>(`/candidates/${candidateId}/clip`, { method: "POST" }),

  clips: (videoId?: string) => request<Clip[]>(`/clips${videoId ? `?video_id=${videoId}` : ""}`),
  clip: (id: string) => request<Clip>(`/clips/${id}`),
  createClipsForAccepted: (videoId: string) => request<Clip[]>(`/videos/${videoId}/clips`, { method: "POST" }),
  renderAll: (videoId: string) => request<Clip[]>(`/videos/${videoId}/renders`, { method: "POST" }),
  renderClip: (id: string) => request<Clip>(`/clips/${id}/render`, { method: "POST" }),
  editClip: (id: string, body: ClipEdit) => request<Clip>(`/clips/${id}/edit`, { method: "PUT", body }),
  restoreRevision: (id: string, number: number) =>
    request<Clip>(`/clips/${id}/revisions/${number}/restore`, { method: "POST" }),

  costs: () => request<Costs>("/costs"),
  config: () => request<AppConfig>("/config"),
};

export const keys = {
  me: ["me"] as const,
  videos: ["videos"] as const,
  video: (id: string) => ["video", id] as const,
  candidates: (videoId: string) => ["candidates", videoId] as const,
  clips: (videoId: string) => ["clips", videoId] as const,
  clip: (id: string) => ["clip", id] as const,
  costs: ["costs"] as const,
  config: ["config"] as const,
};
