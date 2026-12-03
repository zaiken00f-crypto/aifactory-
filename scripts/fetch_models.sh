#!/usr/bin/env bash
# Download model files that are not kept in git. Safe to re-run.
set -euo pipefail
dir="${1:-models}"
mkdir -p "$dir"
# YuNet face detector from the OpenCV model zoo (MIT licence).
file="$dir/face_detection_yunet_2023mar.onnx"
if [ ! -s "$file" ]; then
  curl -fsSL --retry 3 -o "$file" \
    "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx" ||
    curl -fsSL --retry 3 -o "$file" \
      "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
fi
ls -l "$file"
