"""Deterministic offline provider for tests and local end-to-end runs without API keys.

It reads line ids and candidate ids out of the prompt and fabricates schema-valid output.
It makes no claim about quality; it exists so the pipeline can be exercised for free.
"""

from __future__ import annotations

import re

from clipforge_core.config import TaskModel
from clipforge_core.llm.base import LLMRequest, LLMResult, Usage
from clipforge_core.selection import (
    Chapter,
    CriteriaScores,
    PlatformCopy,
    RankedClip,
    RankOutput,
    RawCandidate,
    UnderstandOutput,
)
from clipforge_core.transcript.compress import estimate_tokens

_LINE = re.compile(r"^L(\d{4}) \[(\d+):(\d{2})(?::(\d{2}))?\]", re.MULTILINE)
_CANDIDATE = re.compile(r'<candidate id="([^"]+)"')


def _seconds(a: str, b: str, c: str | None) -> int:
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


class FakeProvider:
    name = "fake"

    def __init__(self, clip_seconds: int = 30) -> None:
        self._clip_seconds = clip_seconds

    def complete(self, request: LLMRequest, cfg: TaskModel) -> LLMResult:
        prompt = request.prompt_text
        parsed: UnderstandOutput | RankOutput
        if request.schema is UnderstandOutput:
            parsed = self._understand(prompt)
        elif request.schema is RankOutput:
            parsed = self._rank(prompt)
        else:
            raise NotImplementedError(f"fake provider has no fixture for {request.schema.__name__}")
        usage = Usage(
            input_tokens=estimate_tokens(prompt),
            output_tokens=estimate_tokens(parsed.model_dump_json()),
        )
        return LLMResult(parsed=parsed, usage=usage, provider=self.name, model=cfg.model)

    def _understand(self, prompt: str) -> UnderstandOutput:
        stamps = [(int(m[1]), _seconds(m[2], m[3], m[4])) for m in _LINE.finditer(prompt)]
        candidates: list[RawCandidate] = []
        i = 0
        while i < len(stamps):
            j = i
            while j + 1 < len(stamps) and stamps[j + 1][1] - stamps[i][1] < self._clip_seconds:
                j += 1
            if j > i:
                candidates.append(
                    RawCandidate(
                        start_line=stamps[i][0],
                        end_line=stamps[j][0],
                        title=f"Fragment {len(candidates) + 1}",
                        reason="Offline fixture candidate.",
                        score=90 - (len(candidates) * 7) % 50,
                    )
                )
            i = j + 1 + (j - i)  # leave a gap so candidates do not touch
        last = stamps[-1][0] if stamps else 0
        return UnderstandOutput(
            language="und",
            summary="Offline fixture summary.",
            chapters=[Chapter(title="Whole episode", start_line=0, end_line=last)],
            candidates=candidates[:40],
        )

    def _rank(self, prompt: str) -> RankOutput:
        clips: list[RankedClip] = []
        for n, cid in enumerate(dict.fromkeys(_CANDIDATE.findall(prompt))):
            base = 8 - n % 4
            copy = PlatformCopy(title=f"Clip {n + 1}", description="Offline fixture.", hashtags=["#clip"])
            clips.append(
                RankedClip(
                    candidate_id=cid,
                    scores=CriteriaScores(
                        hook=base,
                        standalone=base,
                        emotion=base - 1,
                        payoff=base,
                        pace=7,
                        length_fit=8,
                        loop=5,
                        debate=base - 2,
                    ),
                    hook_text=f"Hook {n + 1}",
                    why="Offline fixture ranking.",
                    youtube_shorts=copy,
                    tiktok=copy,
                    reels=copy,
                )
            )
        return RankOutput(clips=clips)
