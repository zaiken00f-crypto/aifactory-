"""Split a word-level transcript into sentence-like lines."""

from __future__ import annotations

from clipforge_core.transcript.models import Line, Word

_SENTENCE_END = (".", "?", "!", "…")
_CLOSERS = "\"'»”)]"


def _ends_sentence(text: str) -> bool:
    return text.rstrip(_CLOSERS).endswith(_SENTENCE_END)


def build_lines(
    words: list[Word],
    *,
    max_pause: float = 0.8,
    max_words: int = 32,
    min_words: int = 3,
) -> list[Line]:
    """Group words into lines.

    A line ends at sentence punctuation, at a speaker change, at a pause longer than
    ``max_pause`` or after ``max_words`` words. Lines shorter than ``min_words`` are kept
    attached to the following text unless a speaker change or a long pause forces a break,
    so that interjections ("Да.", "Иә.") do not flood the model with one-word lines.
    """
    lines: list[Line] = []
    first = 0
    for i, word in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else None
        count = i - first + 1
        hard = (
            nxt is None
            or nxt.speaker != word.speaker
            or nxt.start - word.end > max_pause
            or count >= max_words
        )
        soft = _ends_sentence(word.text) and count >= min_words
        if hard or soft:
            chunk = words[first : i + 1]
            lines.append(
                Line(
                    id=len(lines),
                    first_word=first,
                    last_word=i,
                    start=chunk[0].start,
                    end=chunk[-1].end,
                    speaker=chunk[0].speaker,
                    text=" ".join(w.text for w in chunk),
                )
            )
            first = i + 1
    return lines
