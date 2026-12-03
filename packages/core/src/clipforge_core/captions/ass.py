"""Generate an ASS subtitle script: word-highlight captions plus hook and CTA overlays.

One Dialogue event per spoken word shows the whole cue with the active word recoloured.
The approach follows mutonby/openshorts ``subtitles.py`` (MIT); the implementation is new.
"""

from __future__ import annotations

from clipforge_core.captions.cues import Cue
from clipforge_core.captions.presets import CaptionPreset
from clipforge_core.edl.schema import Overlay

_TRAILING = ".,;:"


def _ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    hours, rest = divmod(cs, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _ass_color(hex_rgb: str, alpha: int = 0) -> str:
    """``#RRGGBB`` -> ASS ``&HAABBGGRR``."""
    value = hex_rgb.lstrip("#")
    r, g, b = value[0:2], value[2:4], value[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _wrap(text: str, max_chars: int) -> str:
    """Greedy wrap with ASS hard line breaks."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > max_chars:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return "\\N".join(lines)


def build_ass(
    cues: list[Cue],
    overlays: list[Overlay],
    preset: CaptionPreset,
    *,
    width: int,
    height: int,
    clip_duration: float,
    max_hold: float = 1.2,
) -> str:
    scale = width / 1080
    size = round(preset.size * scale)
    hook_size = round(preset.hook_size * scale)
    outline = round(preset.outline * scale, 1)
    bold = -1 if preset.weight >= 600 else 0
    base = _ass_color(preset.color)
    hi = _ass_color(preset.highlight)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{preset.font},{size},{base},{base},{_ass_color(preset.outline_color)},&H80000000,{bold},0,0,0,100,100,0,0,1,{outline},{preset.shadow},5,60,60,0,1
Style: Hook,{preset.font},{hook_size},&H00FFFFFF,&H00FFFFFF,{_ass_color(preset.hook_box_color)},{_ass_color(preset.hook_box_color)},{bold},0,0,0,100,100,0,0,3,{round(18 * scale)},0,5,80,80,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    cx = width // 2
    cap_y = round(height * preset.position_y)
    hook_y = round(height * preset.hook_position_y)
    events: list[str] = []

    for ci, cue in enumerate(cues):
        next_start = cues[ci + 1].start if ci + 1 < len(cues) else clip_duration
        cue_end = min(next_start, cue.end + max_hold)
        for wi, word in enumerate(cue.words):
            start = word.start
            end = cue.words[wi + 1].start if wi + 1 < len(cue.words) else cue_end
            if end <= start:
                continue
            parts: list[str] = []
            for wj, other in enumerate(cue.words):
                text = _escape(other.text.rstrip(_TRAILING))
                parts.append(f"{{\\c{hi}}}{text}{{\\c{base}}}" if wj == wi else text)
            pop = "{\\fscx108\\fscy108\\t(0,90,\\fscx100\\fscy100)}" if wi == 0 else ""
            events.append(
                f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Caption,,0,0,0,,"
                f"{{\\an5\\pos({cx},{cap_y})}}{pop}{' '.join(parts)}"
            )

    for overlay in overlays:
        if not overlay.text.strip():
            continue
        if overlay.start is None:
            start = max(0.0, clip_duration - overlay.duration)
        else:
            start = overlay.start
        end = min(clip_duration, start + overlay.duration)
        if end <= start:
            continue
        text = _wrap(_escape(overlay.text), 26)
        events.append(
            f"Dialogue: 2,{_ass_time(start)},{_ass_time(end)},Hook,,0,0,0,,"
            f"{{\\an5\\pos({cx},{hook_y})\\fad(120,160)}}{text}"
        )

    return header + "\n".join(events) + "\n"
