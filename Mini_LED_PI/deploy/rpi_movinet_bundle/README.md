# Raspberry Pi MoViNet Bundle

This folder is a clean transfer bundle for Raspberry Pi deployment.

Recommended target layout on the Raspberry Pi:

```text
~/Mini_LED/
└─ rpi_hdmi_classifier/
   ├─ .venv/
   ├─ movinet_hdmi_classifier.py
   ├─ README.md
   ├─ models/
   │  ├─ movinet_a0_baseline/
   │  └─ movinet_a0_video_desktop_baseline/
   ├─ logs/
   ├─ captures/
   └─ outputs/
```

## What To Transfer

Transfer the whole `rpi_hdmi_classifier/` folder in this bundle.

The bundle already includes:

- the latest `movinet_hdmi_classifier.py`
- exported MoViNet model artifacts
- `saved_model/` for the recommended deployment path
- labels and clip config

The primary deployment target is now:

- `models/movinet_a0_video_desktop_baseline/`

This is the current `desktop / video` binary classifier.

## Recommended FPGA Link

For the current Mini LED project, the preferred Raspberry Pi -> FPGA link is:

- three Raspberry Pi GPIO outputs
- one-hot label signaling
- active-low levels
- a 3.3 V -> 2.5 V level shifter between Raspberry Pi and FPGA

Recommended semantic mapping on the FPGA side:

- `desktop` -> `ave_mode`
- `video` -> `max_mode`
- `mixed` -> `cor_mode`

Why this is the preferred link:

- the classifier only needs to send a very low-rate mode result
- latency and determinism are better than UART parsing for this use case
- it reuses existing FPGA mode-input pins with almost no extra logic
- it leaves `led_mode[1:0]` free for board-level backlight-demo selection

## Recommended First Run

On Raspberry Pi:

```bash
cd ~/Mini_LED
sed -i 's/\r$//' bootstrap_rpi.sh
chmod +x bootstrap_rpi.sh
bash bootstrap_rpi.sh

bash run_saved_model.sh
```

If you want the classifier to drive FPGA scene-mode GPIOs, export the pins
before running:

```bash
export GPIO_DESKTOP_PIN=17
export GPIO_VIDEO_PIN=27
export GPIO_MIXED_PIN=22
bash run_saved_model.sh
```

Notes:

- the script transmits the `stable_label`, not the raw per-inference label
- for the current binary model, only `desktop` and `video` will be asserted
- if `mixed` is not part of the model output yet, its pin remains inactive
- do not wire Raspberry Pi 3.3 V GPIOs directly into the FPGA 2.5 V bank

The recommended path is `SavedModel`, not the TFLite export, because the
current TFLite export may require Select TF ops that are not available in the
default interpreter on Raspberry Pi.

## Record With Preview

To collect your own HDMI dataset while keeping a live preview window:

```bash
cd ~/Mini_LED/rpi_hdmi_classifier
source .venv/bin/activate

python record_hdmi_capture.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --warmup 10 \
  --duration 30 \
  --output captures/raw/video/video_hdmi_0001.mp4
```

For the current data collection plan, use:

- `record_video_30s.sh`
- `record_desktop_30s.sh`
- `record_mixed_30s.sh`

## Files In This Bundle

- `bootstrap_rpi.sh`
- `requirements-rpi.txt`
- `setup_rpi_env.sh`
- `run_saved_model.sh`
- `record_video_30s.sh`
- `record_mixed_30s.sh`
- `record_desktop_30s.sh`
- `rpi_hdmi_classifier/`
