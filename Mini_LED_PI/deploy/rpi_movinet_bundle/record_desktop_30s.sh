#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${ROOT_DIR}/rpi_hdmi_classifier"
CAPTURE_DIR="captures/raw/desktop"
PREFIX="desktop_hdmi_"

cd "${APP_DIR}"
source .venv/bin/activate

mkdir -p "${CAPTURE_DIR}"

max_index=0
shopt -s nullglob
for path in "${CAPTURE_DIR}"/"${PREFIX}"*.mp4; do
  name="$(basename "${path}")"
  number="${name#${PREFIX}}"
  number="${number%.mp4}"
  if [[ "${number}" =~ ^[0-9]+$ ]] && (( 10#${number} > max_index )); then
    max_index=$((10#${number}))
  fi
done
shopt -u nullglob

next_index=$(printf "%04d" $((max_index + 1)))
output_path="${CAPTURE_DIR}/${PREFIX}${next_index}.mp4"

echo "Recording to ${output_path}"

python record_hdmi_capture.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --warmup 10 \
  --duration 30 \
  --output "${output_path}"
