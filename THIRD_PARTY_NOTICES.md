# Third-party notices

ClipForge contains no code copied from other projects. The modules below re-implement
approaches documented in MIT-licensed repositories; each file names its source in a header.

| ClipForge module | Approach from | Licence |
|---|---|---|
| `packages/core/src/clipforge_core/framing/track.py` | GrepCut/OpenClipper `shot-smoothing.util.ts` (median + zero-phase smoothing); NaufalRizqullah/opensource-clipping `render_hybrid.py` (dead zone) | MIT |
| `packages/core/src/clipforge_core/selection.py` | mutonby/openshorts `clip_selection.py` (boundary snapping, overlap filtering) | MIT |
| `packages/core/src/clipforge_core/render/ffmpeg.py` | mutonby/openshorts `ffmpeg_utils.py` (single-pass loudness target) | MIT |
| `packages/core/src/clipforge_core/captions/ass.py` | mutonby/openshorts `subtitles.py` (per-word ASS events) | MIT |

## Runtime components

| Component | Licence | Note |
|---|---|---|
| FFmpeg | LGPL/GPL (distribution build) | Invoked as a separate process |
| yt-dlp | Unlicense | |
| Deno | MIT | JavaScript runtime required by yt-dlp for YouTube |
| OpenCV, YuNet face detector (`face_detection_yunet_2023mar.onnx`) | Apache-2.0, MIT | Model downloaded by `scripts/fetch_models.sh`, not stored in git |
| Inter typeface | SIL OFL 1.1 | Caption and UI font |
| JetBrains Mono typeface | SIL OFL 1.1 | UI font |
| bgutil-ytdlp-pot-provider | GPL-3.0 | Optional, not installed by default; runs as a separate plugin and sidecar |

Python and JavaScript dependencies are listed with their versions in `uv.lock` and `pnpm-lock.yaml`.
