"""Group live words into caption cues on the clip timeline."""

from __future__ import annotations

from dataclasses import dataclass

from clipforge_core.captions.presets import CaptionPreset
from clipforge_core.edl.schema import EdlWord
from clipforge_core.edl.timeline import TimeMap

_BREAK_AFTER = (".", "?", "!", "…", ",", ";", ":")


@dataclass(frozen=True)
class CueWord:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Cue:
    words: tuple[CueWord, ...]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def _display(text: str, uppercase: bool) -> str:
    cleaned = text.strip().strip("\"«»“”")
    return cleaned.upper() if uppercase else cleaned


def build_cues(words: list[EdlWord], timemap: TimeMap, preset: CaptionPreset) -> list[Cue]:
    """Map live words to clip time and pack them into short cues.

    A cue closes when it reaches ``max_words`` or ``max_chars``, after punctuation, or
    before a pause longer than ``max_gap``. Each cue stays on screen until the next one
    starts (capped), so captions do not flicker between words.
    """
    mapped: list[CueWord] = []
    for w in words:
        if w.deleted:
            continue
        start = timemap.to_clip(w.start)
        end = timemap.to_clip(w.end)
        if start is None and end is None:
            continue
        s = start if start is not None else timemap.to_clip_clamped(w.start)
        e = end if end is not None else timemap.to_clip_clamped(w.end)
        text = _display(w.text, preset.uppercase)
        if text and e > s:
            mapped.append(CueWord(text, s, e))

    cues: list[Cue] = []
    current: list[CueWord] = []
    raw_last = ""
    for i, cw in enumerate(mapped):
        chars = sum(len(x.text) for x in current) + len(current) + len(cw.text)
        if current and (
            len(current) >= preset.max_words
            or chars > preset.max_chars
            or cw.start - current[-1].end > preset.max_gap
            or raw_last.endswith(_BREAK_AFTER)
        ):
            cues.append(Cue(tuple(current)))
            current = []
        current.append(cw)
        raw_last = cw.text
        if i == len(mapped) - 1:
            cues.append(Cue(tuple(current)))
    return cues
