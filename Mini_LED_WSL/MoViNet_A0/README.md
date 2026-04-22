# MoViNet-A0 Custom Training Plan

This folder contains a practical starting point for training a custom
`desktop / video / mixed` video classifier with MoViNet-A0.

The plan follows TensorFlow's official MoViNet transfer-learning workflow:

- use a pre-trained MoViNet-A0 backbone
- replace the classification head with your own labels
- freeze the backbone first
- fine-tune with a smaller learning rate if needed

This package is designed for the project:

`PC HDMI output -> capture card -> Raspberry Pi -> real-time video-type classification`

## Why MoViNet-A0

MoViNet-A0 is the smallest member of the MoViNet family and is the easiest
entry point for custom video classification. It is a good first choice when:

- you want temporal modeling beyond single-frame classification
- you care about later deployment on a Raspberry Pi
- you want a lighter model before trying A1 or A2

Recommended progression:

1. Start with MoViNet-A0 and verify the data pipeline.
2. If `video` and `mixed` are still heavily confused, increase the dataset first.
3. Only then consider MoViNet-A1.

## Label Design

Recommended phase 1 labels:

- `desktop`
- `video`
- `mixed`

Why these labels fit the project better:

- `desktop` maps to text/UI-heavy scenes where halo suppression and text clarity matter most
- `video` covers passive full-screen viewing such as anime, film, TV, and long-form playback
- `mixed` covers desktop-plus-video scenes such as windowed playback, streaming pages, chat plus video, and browser layouts with embedded media

## Dataset Recommendation

The training scripts in this folder expect this structure after splitting:

```text
data/
  raw_videos_ready/
    desktop/
      *.mp4
      *.avi
    video/
      *.mp4
    mixed/
      *.mp4
  splits_h264/
    train/
      desktop/
      video/
      mixed/
    val/
      desktop/
      video/
      mixed/
    test/
      desktop/
      video/
      mixed/
```

Recommended collection target:

- at least 50 source videos per class
- ideally 150 to 300 short source videos per class
- clip diversity matters more than raw file count

Recommended source diversity:

- desktop tools, browser layouts, spreadsheets, IDEs, terminals, presentations
- full-screen passive video from anime, films, series, and documentaries
- mixed layouts such as windowed playback, browser-embedded video, and streaming pages
- bright scenes, dark scenes, subtitles, overlays, black bars, and mixed UI

Avoid these common traps:

- treating full-screen passive video and mixed desktop-plus-video scenes as the same class
- using only one type of browser layout or one desktop app for the whole `desktop` class
- letting `mixed` become a junk drawer for ambiguous clips without a consistent rule
- training on long source videos but evaluating only on short clips

## Clip Settings

Recommended starting settings:

- `num_frames = 16`
- `sample_fps = 5`
- `resolution = 224`

This means one training clip covers about 3.2 seconds of content.

Why this is a good starting point:

- short enough to fit memory comfortably
- long enough to capture motion and interface changes
- aligned with the "video type" task better than a single frame

## Environment

Create a Python environment on the training machine, then install:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Step 1: Split the Raw Dataset

Place the original videos in `data/raw_videos_ready/<class>/`.

Then run:

```bash
python split_dataset.py \
  --raw-dir data/raw_videos_ready \
  --output-dir data/splits_h264 \
  --train-ratio 0.7 \
  --val-ratio 0.15 \
  --test-ratio 0.15
```

This will create:

- `data/splits_h264/train/...`
- `data/splits_h264/val/...`
- `data/splits_h264/test/...`
- `data/splits_h264/split_manifest.json`

By default the script tries to create hard links first and falls back to file
copy if linking is not available.

## Step 2: Train the Classifier Head

```bash
python train_movinet_a0.py \
  --data-dir data/splits_h264 \
  --output-dir runs/movinet_a0_baseline \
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

## Step 3: Export the Best Run

After you choose the best run, export it for deployment:

```bash
python export_movinet_a0.py \
  --run-dir runs/movinet_a0_baseline \
  --output-dir exports/movinet_a0_baseline
```

The export script writes:

- `saved_model/`
- `model_float32.tflite`
- `model_dynamic.tflite`
- `labels.txt`
- `clip_config.json`
- `export_manifest.json`

This export is a clip-based video classifier, not a single-frame image model.
It expects a 5D input tensor shaped like:

```text
[batch, num_frames, height, width, channels]
```

For Raspberry Pi deployment, use a clip-window inference script rather than
the older single-frame image classifier script.

The script will:

- detect class names from `train/`
- download the official `movinet_a0_base` checkpoint if missing
- train a new classification head on top of the pre-trained backbone
- optionally fine-tune the backbone with a lower learning rate
- save the best model, label map, and metrics

## Recommended Training Strategy

Stage 1:

- freeze the backbone
- train only the new head
- use `learning_rate_head = 3e-4`

Stage 2:

- unfreeze the backbone
- continue training with `learning_rate_finetune = 1e-5`
- stop early if validation accuracy stops improving

Why:

- freezing first makes the head learn your classes quickly
- fine-tuning later helps adapt the motion features to your data
- this is close to the official transfer-learning flow for MoViNet

## Expected Outputs

The training script writes these files to the run directory:

- `best.keras`
- `final.keras`
- `label_map.json`
- `run_config.json`
- `history.csv`
- `history.json`
- `training_curves.png`
- `metrics.json`
- `predictions.csv`
- `confusion_matrix.png`

If TensorBoard is enabled, it also writes logs to:

- `tensorboard/head/`
- `tensorboard/finetune/`

Example:

```bash
tensorboard --logdir runs/movinet_a0_baseline/tensorboard
```

## Evaluation Notes

A good test set should include:

- clips from source videos not seen in training
- hard negatives between `video` and `mixed`
- desktop UI transitions
- subtitles, browser chrome, player controls, and overlays
- low-light and high-motion scenes

Do not rely only on clip-level accuracy. Review confusing examples such as:

- full-screen video vs browser page with a large embedded player
- static desktop slides vs paused video frames
- desktop editor with floating video preview vs true mixed consumption layouts

## Deployment Note For Raspberry Pi

This package focuses on training the `base` model because that is the
simplest official transfer-learning path.

For Raspberry Pi deployment you have two practical choices:

1. Run the trained base model on a sliding clip window.
2. After the base model works, move to a streaming MoViNet path.

Choice 1 is usually the fastest route to a working prototype.

## Official References

- TensorFlow transfer learning tutorial:
  https://www.tensorflow.org/tutorials/video/transfer_learning_with_movinet
- TensorFlow Hub streaming tutorial:
  https://www.tensorflow.org/hub/tutorials/movinet
- MoViNets paper:
  https://arxiv.org/abs/2103.11511
- TensorFlow Model Garden MoViNet weights:
  https://storage.googleapis.com/tf_model_garden/vision/movinet/movinet_a0_base.tar.gz
- tf-models-official on PyPI:
  https://pypi.org/project/tf-models-official/

## Suggested Next Step

Before training on all collected data, do a quick smoke test:

1. Prepare 10 to 20 videos per class.
2. Run one short training session.
3. Check whether the model can separate the classes at all.
4. Only then scale up the dataset and training time.
