# Raspberry Pi HDMI Video Classifier

This folder contains a ready-to-run Raspberry Pi script for:

`PC HDMI output -> USB capture card -> Raspberry Pi /dev/video0 -> OpenCV -> TFLite classification`

## Files

- `hdmi_video_classifier.py`
  Main script
- `movinet_hdmi_classifier.py`
  Clip-based MoViNet TFLite inference for exported video models
- `record_hdmi_capture.py`
  HDMI recording tool with preview, warmup, and timed capture

## Dependencies

Install the system packages first:

```bash
sudo apt update
sudo apt install python3 python3-opencv python3-pip python3-rpi.gpio ffmpeg
```

Install Python packages:

```bash
pip3 install numpy tflite-runtime
```

If you already use `tensorflow`, you can skip `tflite-runtime`.

For `movinet_hdmi_classifier.py`, prefer installing full `tensorflow`.
The exported MoViNet TFLite model may depend on Select TF ops, which are not
available in the minimal `tflite-runtime` package.

## Preview Only

You can verify HDMI capture before adding a model:

```bash
python3 hdmi_video_classifier.py
```

This uses the defaults:

```bash
python3 hdmi_video_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG
```

Press `q` or `Esc` to exit.

## Run Classification

Prepare two files:

- `model.tflite`
- `labels.txt`

Example `labels.txt`:

```text
ppt
game
webpage
movie
other
```

Run:

```bash
python3 hdmi_video_classifier.py \
  --model model.tflite \
  --labels labels.txt
```

## Useful Arguments

- `--infer-every 5`
  Run inference every 5 frames
- `--smooth-window 8`
  Smooth results with a rolling vote window
- `--no-preview`
  Disable the OpenCV window and print results in the terminal
- `--log-jsonl result.jsonl`
  Append prediction logs to a JSONL file
- `--input-mean 127.5 --input-std 127.5`
  Common setting for float models that expect values in `[-1, 1]`

## Full Example

```bash
python3 hdmi_video_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --model model.tflite \
  --labels labels.txt \
  --infer-every 5 \
  --smooth-window 8
```

For SSH or headless use:

```bash
python3 hdmi_video_classifier.py \
  --model model.tflite \
  --labels labels.txt \
  --no-preview
```

## Run MoViNet Clip Classification

Use this path for exports created by:

- `MoViNet_A0/export_movinet_a0.py`

Prepare these files on the Raspberry Pi:

- `model_float32.tflite` or `model_dynamic.tflite`
- `labels.txt`
- `clip_config.json`

Example:

```bash
python3 movinet_hdmi_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --model model_float32.tflite \
  --clip-config clip_config.json \
  --labels labels.txt
```

If the TFLite export fails at runtime with Select TF ops or Flex delegate
errors, use the exported SavedModel instead:

```bash
python3 movinet_hdmi_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --saved-model saved_model \
  --clip-config clip_config.json \
  --labels labels.txt
```

For SSH or headless use:

```bash
python3 movinet_hdmi_classifier.py \
  --model model_float32.tflite \
  --clip-config clip_config.json \
  --labels labels.txt \
  --no-preview
```

## Optional FPGA GPIO Output

`movinet_hdmi_classifier.py` can optionally drive Raspberry Pi GPIO outputs
with the `stable_label` so the FPGA can switch local-dimming profiles.

Recommended signaling:

- one-hot
- active-low
- `desktop`, `video`, and optional `mixed`

Example:

```bash
python3 movinet_hdmi_classifier.py \
  --device /dev/video0 \
  --width 1280 \
  --height 720 \
  --fps 30 \
  --fourcc MJPG \
  --saved-model saved_model \
  --clip-config clip_config.json \
  --labels labels.txt \
  --no-preview \
  --gpio-desktop-pin 17 \
  --gpio-video-pin 27 \
  --gpio-mixed-pin 22
```

Important:

- GPIO numbering uses BCM numbering
- `--gpio-active-high` is available, but the Mini LED FPGA integration path
  expects active-low outputs
- the Raspberry Pi side is 3.3 V while the FPGA mode-input bank is 2.5 V, so
  a level shifter is required

## Notes

- The script is built for single-frame image classification models.
- It works well for tasks such as classifying the current screen content:
  `ppt`, `game`, `webpage`, `movie`, `other`
- It is not a temporal action-recognition model.
- MoViNet exports from `MoViNet_A0/export_movinet_a0.py` are clip-based video
  models with 5D input tensors, so they are not directly compatible with this
  single-frame script. Use `movinet_hdmi_classifier.py` for those exports.
- Recommended capture setting on Raspberry Pi: `1280x720 + MJPG + 30fps`
- Quantized TFLite models usually perform best on Raspberry Pi.
- For the next dataset iteration in this project, prefer collecting
  `desktop / video / mixed` samples instead of `anime / movie / game`.
