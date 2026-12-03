import type { Step, Video } from "@clipforge/shared";

export const STEP_LABELS: Record<string, { title: string; hint: string }> = {
  ingest: { title: "Загрузка", hint: "Скачиваем исходник" },
  proxy: { title: "Прокси", hint: "Превью 480p, аудио, раскадровка" },
  transcribe: { title: "Транскрипт", hint: "Речь в текст с таймингом слов" },
  signals: { title: "Сигналы", hint: "Паузы, громкость, склейки — локально" },
  understand: { title: "Поиск моментов", hint: "Дешёвая модель читает транскрипт" },
  rank: { title: "Оценка", hint: "Сильная модель оценивает шорт-лист" },
  edit: { title: "Монтаж", hint: "Границы, паузы, кадрирование, субтитры" },
  render: { title: "Рендер", hint: "ffmpeg собирает 9:16" },
};

export const CRITERIA_LABELS: Record<string, string> = {
  hook: "Хук в первые секунды",
  standalone: "Понятен без контекста",
  emotion: "Эмоция",
  payoff: "Развязка",
  pace: "Темп",
  length_fit: "Длина",
  loop: "Пересматриваемость",
  debate: "Повод для комментариев",
};

export const PLATFORM_LABELS: Record<string, string> = {
  youtube_shorts: "YouTube Shorts",
  tiktok: "TikTok",
  reels: "Reels",
};

export function videoTitle(video: Pick<Video, "title" | "source_url">): string {
  return video.title || video.source_url.replace(/^https?:\/\/(www\.)?/, "");
}

export function activeStep(steps: Step[]): Step | undefined {
  return (
    steps.find((s) => s.status === "failed") ??
    steps.find((s) => s.status === "running") ??
    steps.find((s) => s.status === "queued")
  );
}

export function scoreTone(score: number): "ok" | "accent" | "neutral" {
  if (score >= 75) return "ok";
  if (score >= 55) return "accent";
  return "neutral";
}
