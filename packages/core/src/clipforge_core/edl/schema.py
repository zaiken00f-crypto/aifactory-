"""Edit Decision List: the non-destructive description of one clip.

Analysis writes data here; preview and render only execute it. Everything that refers to
picture or sound content (segments, words, framing) is on the *source* timeline, so
deleting a word never invalidates the framing track. Overlays are on the clip timeline.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Segment(_Strict):
    src_start: float
    src_end: float

    @property
    def duration(self) -> float:
        return self.src_end - self.src_start


class EdlWord(_Strict):
    index: int  # position in the transcript
    text: str
    start: float
    end: float
    deleted: bool = False


class Viewport(_Strict):
    """Crop rectangle in normalised source coordinates (0-1, top-left origin)."""

    x: float
    y: float
    w: float
    h: float


FramingMode = Literal["single", "contain"]


class FramingKey(_Strict):
    t: float  # source time
    mode: FramingMode
    viewport: Viewport | None = None  # required for "single"
    cut: bool = False  # do not interpolate from the previous key


class ManualFraming(_Strict):
    """The owner's override. The analysed ``keys`` are kept so "auto" can be restored."""

    mode: FramingMode
    x: float = 0.5  # horizontal centre of the crop, normalised; used by "single"


class Framing(_Strict):
    analyzer_version: int = 1
    keys: list[FramingKey] = Field(default_factory=list)
    manual: ManualFraming | None = None


class Captions(_Strict):
    enabled: bool = True
    preset: str = "bold-pop"


class Overlay(_Strict):
    kind: Literal["hook", "cta"]
    text: str
    start: float | None = None  # clip time; None means "anchored to the end" for cta
    duration: float


class Audio(_Strict):
    loudnorm_lufs: float = -14.0


class Output(_Strict):
    aspect: Literal["9:16", "1:1", "16:9"] = "9:16"
    width: int = 1080
    height: int = 1920
    fps: int = 30


class SourceRef(_Strict):
    video_id: str
    width: int
    height: int
    duration: float


class Edl(_Strict):
    schema_version: int = SCHEMA_VERSION
    source: SourceRef
    segments: list[Segment]
    words: list[EdlWord]
    framing: Framing = Field(default_factory=Framing)
    captions: Captions = Field(default_factory=Captions)
    overlays: list[Overlay] = Field(default_factory=list)
    audio: Audio = Field(default_factory=Audio)
    output: Output = Field(default_factory=Output)


def edl_hash(edl: Edl) -> str:
    """Identity of an edit: two revisions with the same hash render the same file."""
    return hashlib.sha256(json.dumps(edl.model_dump(), sort_keys=True).encode()).hexdigest()
