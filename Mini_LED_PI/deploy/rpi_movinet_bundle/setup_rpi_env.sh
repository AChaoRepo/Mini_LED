#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${ROOT_DIR}/rpi_hdmi_classifier"

sudo apt update
sudo apt install -y python3-venv python3-full python3-opencv python3-rpi.gpio ffmpeg python3-virtualenv

cd "${APP_DIR}"

if [[ -e .venv && ! -d .venv ]]; then
  echo ".venv exists but is not a directory: ${APP_DIR}/.venv" >&2
  exit 1
fi

if [[ -d .venv ]]; then
  rm -rf .venv
fi

if ! python3 -m venv .venv --copies --system-site-packages; then
  echo "python3 -m venv failed, retrying with virtualenv --always-copy..."
  rm -rf .venv
  python3 -m virtualenv --always-copy --system-site-packages .venv
fi

if [[ ! -f .venv/bin/activate ]]; then
  echo "Virtual environment creation failed: ${APP_DIR}/.venv/bin/activate not found" >&2
  exit 1
fi

source .venv/bin/activate

python -m pip install --upgrade pip setuptools wheel
python -m pip install -r "${ROOT_DIR}/requirements-rpi.txt"
python -c "import cv2; print('opencv', cv2.__version__)"

mkdir -p logs captures outputs

echo "Raspberry Pi environment is ready."
echo "Activate it with: source ${APP_DIR}/.venv/bin/activate"
