# Mini LED Context Pack

Last updated: 2026-04-20

This file is a handoff package for continuing the project in a new Codex
conversation without losing important context.

## Project Goal

This project uses HDMI video classification on Raspberry Pi to drive display
zone-backlight behavior, with later FPGA communication for backlight control.

The current practical deployment direction is:

- classify HDMI content on Raspberry Pi
- map classification result to a backlight control mode
- send the mode or related parameters to FPGA

## Current Label Strategy

The old `anime / movie / game` label design is no longer the preferred main
direction.

The new preferred label design is:

- `desktop`
- `video`
- `mixed`

Reason:

- `desktop` maps to text/UI-heavy content where halo suppression and text
  clarity matter most
- `video` covers passive full-screen viewing such as anime, film, series, and
  documentaries
- `mixed` covers desktop-plus-video scenes such as browser playback pages,
  windowed players, chat plus video, and embedded media layouts

For immediate deployment, the team chose to first use a simpler binary model:

- `desktop`
- `video`

This binary model is the current active model for Raspberry Pi testing.

## Important Directories

### Windows workspace root

- `E:\CodeX\Mini_LED_PI`

### Dedicated WSL sync bundle

- `E:\CodeX\Mini_LED_WSL`

This directory is the Windows-side bundle used to sync training/export files
and dataset files into WSL.

Key subtree:

- `E:\CodeX\Mini_LED_WSL\MoViNet_A0`

### Dedicated Raspberry Pi sync bundle

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle`

This directory is the Windows-side bundle used to sync scripts and model
artifacts into Raspberry Pi.

## WSL Environment

Confirmed WSL configuration:

- distro: `Ubuntu-22.04-E`
- default Python in current shell: `/home/achao/miniconda3/bin/python`
- current base Python: `3.13.12`
- training conda env: `movinet-a0`
- GPU available in WSL: `NVIDIA GeForce RTX 4060 Laptop GPU`

WSL project path currently used:

- `~/projects/Mini_LED/MoViNet_A0`

Important rule:

- training and export should be run in `conda activate movinet-a0`

## WSL Sync Bundle State

Current WSL sync directory:

- `E:\CodeX\Mini_LED_WSL\MoViNet_A0`

It already includes:

- `train_movinet_a0.py`
- `split_dataset.py`
- `export_movinet_a0.py`
- `requirements.txt`
- `README.md`
- `data/raw_videos_ready/...`
- placeholder directories:
  - `data/splits_h264`
  - `runs`
  - `exports`
  - `logs`

### Current dataset layout in WSL sync bundle

- `data/raw_videos_ready/video`
- `data/raw_videos_ready/desktop`
- `data/raw_videos_ready/mixed`

Current counts in the Windows WSL sync bundle when last checked:

- `video`: `200`
- `desktop`: `30`
- `mixed`: `0`

How this was created:

- old `anime + movie` data was merged into `video`
- old `game` data was removed from the WSL bundle

## Current Raspberry Pi Bundle State

Current Raspberry Pi sync bundle:

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle`

Important bundle scripts:

- `bootstrap_rpi.sh`
- `setup_rpi_env.sh`
- `run_saved_model.sh`
- `record_video_30s.sh`
- `record_desktop_30s.sh`
- `record_mixed_30s.sh`

Important Raspberry Pi app files:

- `rpi_hdmi_classifier/movinet_hdmi_classifier.py`
- `rpi_hdmi_classifier/record_hdmi_capture.py`

Current recording class names in the Raspberry Pi bundle are already aligned to:

- `video`
- `desktop`
- `mixed`

### Raspberry Pi target machine

- user: `hu`
- IP: `10.207.111.138`
- target base directory: `~/Mini_LED`

## Raspberry Pi Environment Notes

The Raspberry Pi was reinstalled during this work.

The environment setup was fixed to use a venv with system site packages because
system `python3-opencv` needed to be visible inside the virtual environment.

Known good validation commands on Raspberry Pi:

```bash
source ~/Mini_LED/rpi_hdmi_classifier/.venv/bin/activate
python -c "import cv2; print(cv2.__version__)"
python -c "import tensorflow as tf; print(tf.__version__)"
```

Observed working versions at one point:

- OpenCV: `4.10.0`
- TensorFlow: `2.21.0`

## Binary Model Training Result

The current deployment model is the binary `desktop / video` model.

Training strategy used:

1. Keep the full `desktop` set
2. Temporarily downsample `video` for a more balanced binary baseline
3. Train MoViNet-A0 with the previously validated stable config

### Binary training prep commands used in WSL

```bash
cd ~/projects/Mini_LED/MoViNet_A0
conda activate movinet-a0

rm -rf data/raw_videos_ready_binary
mkdir -p data/raw_videos_ready_binary/desktop
mkdir -p data/raw_videos_ready_binary/video

cp data/raw_videos_ready/desktop/* data/raw_videos_ready_binary/desktop/
find data/raw_videos_ready/video -maxdepth 1 -type f | shuf | head -n 60 | while read f; do
  cp "$f" data/raw_videos_ready_binary/video/
done
```

### Split command used

```bash
rm -rf data/splits_video_desktop
python split_dataset.py \
  --raw-dir data/raw_videos_ready_binary \
  --output-dir data/splits_video_desktop \
  --train-ratio 0.7 \
  --val-ratio 0.15 \
  --test-ratio 0.15
```

### Training command used

```bash
rm -rf runs/movinet_a0_video_desktop_baseline
python train_movinet_a0.py \
  --data-dir data/splits_video_desktop \
  --output-dir runs/movinet_a0_video_desktop_baseline \
  --epochs-head 3 \
  --epochs-finetune 0 \
  --batch-size 1 \
  --num-frames 8 \
  --sample-fps 4 \
  --resolution 172 \
  --num-parallel-calls 1 \
  --prefetch-buffer 1 \
  --learning-rate-head 3e-4
```

### Binary training result

Run directory:

- `~/projects/Mini_LED/MoViNet_A0/runs/movinet_a0_video_desktop_baseline`

Observed metrics:

- `accuracy = 1.0`
- `top2_accuracy = 1.0`

Confusion matrix:

```json
[
  [5, 0],
  [0, 9]
]
```

Classes:

- `desktop`
- `video`

Note:

- the test set was still small, so this is not the final statistical proof
- but it strongly validated that `desktop / video` is a much better immediate
  deployment direction than the old 3-way content taxonomy

## Binary Model Export

Export command used:

```bash
rm -rf exports/movinet_a0_video_desktop_baseline
python export_movinet_a0.py \
  --run-dir runs/movinet_a0_video_desktop_baseline \
  --output-dir exports/movinet_a0_video_desktop_baseline
```

Export result directory:

- `~/projects/Mini_LED/MoViNet_A0/exports/movinet_a0_video_desktop_baseline`

Expected exported artifacts:

- `clip_config.json`
- `export_manifest.json`
- `labels.txt`
- `model_dynamic.tflite`
- `model_float32.tflite`
- `saved_model/`

## Bundle Update For Raspberry Pi

The Raspberry Pi bundle was updated to point `run_saved_model.sh` to the new
binary model directory:

- `models/movinet_a0_video_desktop_baseline/`

Current bundle script path:

- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`

It now launches:

- `models/movinet_a0_video_desktop_baseline/saved_model`
- `models/movinet_a0_video_desktop_baseline/clip_config.json`
- `models/movinet_a0_video_desktop_baseline/labels.txt`

The old model directory still exists in the bundle:

- `models/movinet_a0_baseline/`

But the intended primary deployment target is now:

- `models/movinet_a0_video_desktop_baseline/`

## WSL To Bundle Copy Command Used For Binary Model

This was the recommended WSL command to copy the exported binary model into the
Windows Raspberry Pi bundle:

```bash
cd ~/projects/Mini_LED/MoViNet_A0

rm -rf /mnt/e/CodeX/Mini_LED_PI/deploy/rpi_movinet_bundle/rpi_hdmi_classifier/models/movinet_a0_video_desktop_baseline
mkdir -p /mnt/e/CodeX/Mini_LED_PI/deploy/rpi_movinet_bundle/rpi_hdmi_classifier/models/movinet_a0_video_desktop_baseline

cp -r exports/movinet_a0_video_desktop_baseline/. \
  /mnt/e/CodeX/Mini_LED_PI/deploy/rpi_movinet_bundle/rpi_hdmi_classifier/models/movinet_a0_video_desktop_baseline/
```

## Windows To Raspberry Pi Sync Commands

These were the recommended PowerShell commands for updating the Raspberry Pi
with the new binary model and related scripts:

```powershell
scp E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh hu@10.207.111.138:~/Mini_LED/
scp E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\README.md hu@10.207.111.138:~/Mini_LED/
scp -r E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\models\movinet_a0_video_desktop_baseline hu@10.207.111.138:~/Mini_LED/rpi_hdmi_classifier/models/
scp E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\rpi_hdmi_classifier\movinet_hdmi_classifier.py hu@10.207.111.138:~/Mini_LED/rpi_hdmi_classifier/
```

Then on Raspberry Pi:

```bash
ssh hu@10.207.111.138
cd ~/Mini_LED
sed -i 's/\r$//' run_saved_model.sh
sed -i 's/\r$//' rpi_hdmi_classifier/movinet_hdmi_classifier.py
chmod +x run_saved_model.sh
bash run_saved_model.sh
```

## Raspberry Pi Model Runtime Status

Most recent user report:

- the new binary model outputs stable and correct classification results on
  Raspberry Pi

That means the project can now use the current binary classifier for actual
mode-based display behavior while continuing to collect more data for future
expansion.

## Recording Scripts For New Data

Current Raspberry Pi recording scripts in the bundle:

- `record_video_30s.sh`
- `record_desktop_30s.sh`
- `record_mixed_30s.sh`

These scripts:

- auto-increment output filenames
- use warmup before recording
- record with preview
- write to:
  - `captures/raw/video/...`
  - `captures/raw/desktop/...`
  - `captures/raw/mixed/...`

## Recommended Data Collection Guidance

### `desktop`

Record:

- browser pages
- spreadsheets
- terminals
- IDEs
- presentations
- settings pages
- multi-window desktop layouts

Avoid:

- large visible video regions dominating the screen

### `video`

Record:

- anime full-screen playback
- movies
- series
- documentaries
- bright and dark scenes
- with and without subtitles

### `mixed`

Record:

- browser pages with embedded video
- windowed player plus desktop UI
- chat plus video
- streaming pages with sidebars/comments/recommendations

## Important Design Decision

The project is no longer limited to semantic classes like `anime / movie / game`.

The deeper design conclusion from this session was:

- backlight control should ultimately map to backlight-control-relevant modes,
  not just content genres

Useful long-term categories discussed:

- `desktop_ui`
- `video_dark`
- `video_bright`
- `game_hud`
- `mixed_screen`

But for now the chosen practical path is:

- deploy binary `desktop / video`
- continue collecting `desktop / video / mixed`
- later revisit 3-class or mode-specific classifiers

## FPGA Communication Topic

The next major topic requested by the user is:

- analyze how Raspberry Pi classification results should communicate with FPGA

Important note:

- this conversation could not directly read another conversation named
  `Mini_LED_FPGA`
- any new session should either:
  - inspect the local codebase for FPGA-related files, or
  - ask the user to paste the important FPGA communication details from that
    conversation

## Recommended Prompt For A New Session

If starting a new Codex conversation, tell it:

```text
Please read E:\CodeX\Mini_LED_PI\docs\MINI_LED_CONTEXT_PACK_2026-04-20.md first, then continue from the current Mini LED project state.
```

## Key Local Files To Read First In A New Session

- `E:\CodeX\Mini_LED_PI\docs\MINI_LED_CONTEXT_PACK_2026-04-20.md`
- `E:\CodeX\Mini_LED_WSL\README.md`
- `E:\CodeX\Mini_LED_WSL\MoViNet_A0\README.md`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\README.md`
- `E:\CodeX\Mini_LED_PI\deploy\rpi_movinet_bundle\run_saved_model.sh`

