# MoViNet-A0 Custom Training Plan

This folder contains a practical starting point for training a custom
`anime / movie / game` video classifier with MoViNet-A0.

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
2. If `anime` and `game` are still heavily confused, increase the dataset first.
3. Only then consider MoViNet-A1.

## Label Design

Phase 1 labels:

- `anime`
- `movie`
- `game`

If the 3-way classifier is unstable, phase 2 usually improves results:

- `anime`
- `movie`
- `game`
- `desktop_or_browser`
- `other`

This helps because menu screens, launchers, browser tabs, and mixed UI content
otherwise get forced into the wrong class.

## Dataset Recommendation

The training scripts in this folder expect this structure after splitting:

```text
data/
  raw_videos/
    anime/
      *.mp4
      *.avi
    movie/
      *.mp4
    game/
      *.mp4
  splits/
    train/
      anime/
      movie/
      game/
    val/
      anime/
      movie/
      game/
    test/
      anime/
      movie/
      game/
```

Recommended collection target:

- at least 50 source videos per class
- ideally 150 to 300 short source videos per class
- clip diversity matters more than raw file count

Recommended source diversity:

- different animation styles
- different game genres and UI layouts
- different film color grading and scene pacing
- full-screen and non-full-screen playback
- bright scenes, dark scenes, subtitles, overlays, HUDs

Avoid these common traps:

- using only one game title for the whole `game` class
- using only one anime art style
- mixing trailers, cutscenes, streams, and gameplay without enough variety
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

Place the original videos in `data/raw_videos/<class>/`.

Then run:

```bash
python split_dataset.py \
  --raw-dir data/raw_videos \
  --output-dir data/splits \
  --train-ratio 0.7 \
  --val-ratio 0.15 \
  --test-ratio 0.15
```

This will create:

- `data/splits/train/...`
- `data/splits/val/...`
- `data/splits/test/...`
- `data/splits/split_manifest.json`

By default the script tries to create hard links first and falls back to file
copy if linking is not available.

## Step 2: Train the Classifier Head

```bash
python train_movinet_a0.py \
  --data-dir data/splits \
  --output-dir runs/movinet_a0_anime_movie_game \
  --epochs-head 10 \
  --epochs-finetune 5 \
  --batch-size 4 \
  --num-frames 16 \
  --sample-fps 5 \
  --resolution 224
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
- use `learning_rate_head = 1e-3`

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
tensorboard --logdir runs/movinet_a0_smoke/tensorboard
```

## Evaluation Notes

A good test set should include:

- clips from source videos not seen in training
- hard negatives such as animated game cutscenes
- desktop UI transitions
- subtitles and overlays
- low-light and high-motion scenes

Do not rely only on clip-level accuracy. Review confusing examples such as:

- anime opening vs stylized game cutscene
- movie scene vs realistic game cinematic
- anime gameplay stream vs anime playback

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
