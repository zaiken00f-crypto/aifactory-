"""The two LLM passes: ``understand`` (cheap, whole transcript) and ``rank`` (strong, shortlist).

This module builds requests and post-processes answers. It performs no I/O of its own; the
caller supplies a ``ModelRouter``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from clipforge_core.config import AppConfig
from clipforge_core.llm.base import Block, LLMRequest
from clipforge_core.llm.router import ModelRouter
from clipforge_core.selection import (
    Chapter,
    RankedClip,
    RankOutput,
    RawCandidate,
    ResolvedCandidate,
    UnderstandOutput,
    resolve_candidates,
)
from clipforge_core.signals import Signals
from clipforge_core.transcript.compress import estimate_tokens, render_lines, window_lines
from clipforge_core.transcript.models import Line, Word

UNDERSTAND_PROMPT = "understand/v1"
RANK_PROMPT = "rank/v1"

_LANGUAGE_NAMES = {"kk": "Kazakh", "ru": "Russian", "en": "English"}


def load_prompt(prompts_dir: Path, name: str) -> str:
    return (prompts_dir / f"{name}.md").read_text(encoding="utf-8")


@dataclass(frozen=True)
class EpisodeMap:
    language: str
    summary: str
    chapters: list[Chapter]
    candidates: list[ResolvedCandidate]


def run_understand(
    router: ModelRouter,
    config: AppConfig,
    prompts_dir: Path,
    lines: list[Line],
    words: list[Word],
    signals: Signals | None,
) -> EpisodeMap:
    policy = config.platforms.clip
    cfg = router.task("understand")
    windows = window_lines(lines, max_tokens=cfg.max_input_tokens)
    per_window_max = max(8, 40 // max(1, len(windows)))
    system = load_prompt(prompts_dir, UNDERSTAND_PROMPT).format(
        min_candidates=max(3, per_window_max // 2),
        max_candidates=per_window_max,
        target_min=int(policy.target_min_seconds),
        target_max=int(policy.target_max_seconds),
        min_seconds=int(policy.min_seconds),
        max_seconds=int(policy.max_seconds),
    )

    raw: list[RawCandidate] = []
    chapters: list[Chapter] = []
    summaries: list[str] = []
    language = "und"
    for window in windows:
        request = LLMRequest(
            system=system,
            blocks=(Block(f"<transcript>\n{render_lines(window, signals)}\n</transcript>"),),
            schema=UnderstandOutput,
        )
        output = router.complete("understand", request).parsed
        assert isinstance(output, UnderstandOutput)
        lo, hi = window[0].id, window[-1].id
        raw += [c for c in output.candidates if lo <= c.start_line <= hi and lo <= c.end_line <= hi]
        chapters += output.chapters
        summaries.append(output.summary)
        language = output.language or language

    candidates = resolve_candidates(
        raw,
        lines,
        words,
        min_seconds=policy.min_seconds,
        max_seconds=policy.max_seconds,
    )
    return EpisodeMap(
        language=language, summary=" ".join(summaries), chapters=chapters, candidates=candidates
    )


def run_rank(
    router: ModelRouter,
    config: AppConfig,
    prompts_dir: Path,
    lines: list[Line],
    signals: Signals | None,
    shortlist: list[tuple[str, ResolvedCandidate]],
    *,
    language: str,
    summary: str,
) -> dict[str, RankedClip]:
    """Score the shortlist in one comparative call. Returns clips keyed by candidate id."""
    if not shortlist:
        return {}
    policy = config.platforms.clip
    cfg = router.task("rank")
    system = load_prompt(prompts_dir, RANK_PROMPT).format(
        target_min=int(policy.target_min_seconds),
        target_max=int(policy.target_max_seconds),
        language_name=_LANGUAGE_NAMES.get(language, f"the language of the episode ({language})"),
    )
    transcript = render_lines(lines, signals)
    # The strong model gets the whole episode only when it fits; otherwise the summary
    # stands in for context and each candidate still carries its full text.
    if estimate_tokens(transcript) <= cfg.max_input_tokens:
        context = f"<transcript>\n{transcript}\n</transcript>"
    else:
        context = f"<episode_summary>\n{summary}\n</episode_summary>"

    parts: list[str] = []
    for cid, cand in shortlist:
        parts.append(
            f'<candidate id="{cid}" lines="L{cand.raw.start_line:04d}-L{cand.raw.end_line:04d}" '
            f'seconds="{cand.bounds.duration:.0f}">\n{cand.text}\n</candidate>'
        )
    request = LLMRequest(
        system=system,
        # Stable episode context first and marked cacheable: a retry or a re-rank of a
        # different shortlist re-reads it at the cached-input price.
        blocks=(Block(context, cache=True), Block("\n\n".join(parts))),
        schema=RankOutput,
    )
    output = router.complete("rank", request).parsed
    assert isinstance(output, RankOutput)
    known = {cid for cid, _ in shortlist}
    return {clip.candidate_id: clip for clip in output.clips if clip.candidate_id in known}
