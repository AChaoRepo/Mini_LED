#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${ROOT_DIR}/rpi_hdmi_classifier"

cd "${APP_DIR}"
source .venv/bin/activate

GPIO_ARGS=()
if [[ -n "${GPIO_DESKTOP_PIN:-}" || -n "${GPIO_VIDEO_PIN:-}" || -n "${GPIO_MIXED_PIN:-}" ]]; then
  : "${GPIO_DESKTOP_PIN:?Set GPIO_DESKTOP_PIN when enabling the FPGA GPIO link.}"
  : "${GPIO_VIDEO_PIN:?Set GPIO_VIDEO_PIN when enabling the FPGA GPIO link.}"

  GPIO_ARGS+=(--gpio-desktop-pin "${GPIO_DESKTOP_PIN}")
  GPIO_ARGS+=(--gpio-video-pin "${GPIO_VIDEO_PIN}")

  if [[ -n "${GPIO_MIXED_PIN:-}" ]]; then
    GPIO_ARGS+=(--gpio-mixed-pin "${GPIO_MIXED_PIN}")
  fi

  if [[ "${GPIO_ACTIVE_HIGH:-0}" == "1" ]]; then
    GPIO_ARGS+=(--gpio-active-high)
  fi
fi

python movinet_hdmi_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --saved-model models/movinet_a0_video_desktop_baseline/saved_model \
  --clip-config models/movinet_a0_video_desktop_baseline/clip_config.json \
  --labels models/movinet_a0_video_desktop_baseline/labels.txt \
  --no-preview \
  "${GPIO_ARGS[@]}"
