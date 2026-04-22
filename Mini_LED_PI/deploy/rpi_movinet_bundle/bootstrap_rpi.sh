#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${ROOT_DIR}/rpi_hdmi_classifier"

normalize_file() {
  local target="$1"
  if [[ -f "${target}" ]]; then
    sed -i 's/\r$//' "${target}"
  fi
}

normalize_glob() {
  local pattern="$1"
  shopt -s nullglob
  for file in ${pattern}; do
    normalize_file "${file}"
  done
  shopt -u nullglob
}

echo "== Raspberry Pi MoViNet bootstrap =="
echo "ROOT_DIR=${ROOT_DIR}"
echo "APP_DIR=${APP_DIR}"

if [[ ! -d "${APP_DIR}" ]]; then
  echo "Missing application directory: ${APP_DIR}" >&2
  exit 1
fi

echo "Normalizing line endings..."
normalize_glob "${ROOT_DIR}/*.sh"
normalize_glob "${APP_DIR}/*.py"
normalize_glob "${APP_DIR}/*.md"

chmod +x "${ROOT_DIR}/setup_rpi_env.sh"
chmod +x "${ROOT_DIR}/run_saved_model.sh"
if [[ -f "${ROOT_DIR}/record_video_30s.sh" ]]; then chmod +x "${ROOT_DIR}/record_video_30s.sh"; fi
if [[ -f "${ROOT_DIR}/record_mixed_30s.sh" ]]; then chmod +x "${ROOT_DIR}/record_mixed_30s.sh"; fi
if [[ -f "${ROOT_DIR}/record_desktop_30s.sh" ]]; then chmod +x "${ROOT_DIR}/record_desktop_30s.sh"; fi

echo "Setting up Python environment..."
bash "${ROOT_DIR}/setup_rpi_env.sh"

echo "Verifying TensorFlow..."
source "${APP_DIR}/.venv/bin/activate"
python -c "import tensorflow as tf; print('tensorflow', tf.__version__)"

echo "Ensuring runtime directories..."
mkdir -p "${APP_DIR}/logs" "${APP_DIR}/captures" "${APP_DIR}/outputs"

echo
echo "Bootstrap completed."
echo "Next commands:"
echo "  cd ${ROOT_DIR}"
echo "  bash run_saved_model.sh"
echo "Or start recording:"
echo "  bash record_video_30s.sh"
echo "  bash record_mixed_30s.sh"
echo "  bash record_desktop_30s.sh"
