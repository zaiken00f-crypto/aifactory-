"""Face sampling with OpenCV's YuNet detector (MIT model, CPU)."""

from __future__ import annotations

from pathlib import Path

import cv2
import structlog

from clipforge_core.framing.track import Face, FaceSample

log = structlog.get_logger()
YUNET_FILE = "face_detection_yunet_2023mar.onnx"


def sample_faces(
    video: Path,
    model_dir: Path,
    *,
    start: float,
    end: float,
    rate: float = 4.0,
    min_score: float = 0.6,
    min_height: float = 0.06,
) -> list[FaceSample]:
    """Detect faces at ``rate`` samples per second between ``start`` and ``end``.

    Returns samples with empty face lists when the model file is absent, which makes the
    framing step fall back to the blurred "contain" layout instead of failing.
    """
    model = model_dir / YUNET_FILE
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise RuntimeError(f"cannot open {video.name} for face analysis")
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
    detector = None
    if model.is_file():
        detector = cv2.FaceDetectorYN.create(str(model), "", (width, height), min_score, 0.3, 50)
    else:
        log.warning("faces.model_missing", path=str(model))

    stride = max(1, round(fps / rate))
    capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start) * 1000)
    samples: list[FaceSample] = []
    index = 0
    try:
        while True:
            t = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            ok, frame = capture.read()
            if not ok or t > end:
                break
            if index % stride == 0:
                faces: list[Face] = []
                if detector is not None:
                    _, found = detector.detect(frame)
                    for row in found if found is not None else []:
                        x, y, w, h, score = (
                            float(row[0]),
                            float(row[1]),
                            float(row[2]),
                            float(row[3]),
                            float(row[-1]),
                        )
                        if h / height < min_height:
                            continue
                        faces.append(
                            Face(
                                cx=(x + w / 2) / width,
                                cy=(y + h / 2) / height,
                                w=w / width,
                                h=h / height,
                                score=score,
                            )
                        )
                samples.append(FaceSample(t=t, faces=tuple(faces)))
            index += 1
    finally:
        capture.release()
    return samples
