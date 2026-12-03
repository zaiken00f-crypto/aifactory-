"""Declarative caption presets.

A preset is data: the ASS renderer and the browser preview both read the same object.
Colours are ``#RRGGBB``. Sizes are in output pixels for a 1080-wide frame and scale
with the output width.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class CaptionPreset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    font: str = "Inter"
    weight: int = 900
    size: int = 84
    uppercase: bool = True
    color: str = "#FFFFFF"
    highlight: str = "#FFE14A"  # colour of the word being spoken
    outline_color: str = "#000000"
    outline: float = 7.0
    shadow: float = 0.0
    # Vertical centre of the caption block as a fraction of frame height.
    position_y: float = 0.72
    max_words: int = 3
    max_chars: int = 18
    max_gap: float = 0.45  # start a new cue after a pause this long
    hook_size: int = 72
    hook_position_y: float = 0.16
    hook_box_color: str = "#111111"

    label: str = ""


BUILTIN: dict[str, CaptionPreset] = {
    "bold-pop": CaptionPreset(name="bold-pop", label="Bold pop"),
    "clean": CaptionPreset(
        name="clean",
        label="Clean",
        weight=700,
        size=64,
        uppercase=False,
        highlight="#7CFFB2",
        outline=5.0,
        max_words=4,
        max_chars=24,
    ),
    "neon": CaptionPreset(
        name="neon",
        label="Neon",
        size=80,
        highlight="#3DF5FF",
        outline_color="#1A0B3B",
        outline=8.0,
        position_y=0.68,
    ),
    "one-word": CaptionPreset(
        name="one-word",
        label="One word",
        size=112,
        highlight="#FFFFFF",
        outline=9.0,
        position_y=0.62,
        max_words=1,
        max_chars=14,
    ),
}


def get_preset(name: str) -> CaptionPreset:
    return BUILTIN.get(name, BUILTIN["bold-pop"])
