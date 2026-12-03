"""Provider-independent transcript types.

Every STT adapter normalises its response into ``Transcript``. All times are seconds
on the source timeline.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Word(BaseModel):
    text: str
    start: float
    end: float
    speaker: str | None = None


class Transcript(BaseModel):
    language: str | None = None
    duration: float = 0.0
    provider: str = ""
    model: str = ""
    words: list[Word] = Field(default_factory=list)


class Line(BaseModel):
    """A sentence-like run of words. Lines are what the LLM sees and references by id."""

    id: int
    first_word: int
    last_word: int  # inclusive
    start: float
    end: float
    speaker: str | None = None
    text: str

    @property
    def label(self) -> str:
        return f"L{self.id:04d}"
