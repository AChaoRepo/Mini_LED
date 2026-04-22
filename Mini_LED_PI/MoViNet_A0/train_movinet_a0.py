#!/usr/bin/env python3
"""Fine-tune MoViNet-A0 on a custom video classification dataset.

Expected dataset layout:

data/splits/
  train/<class_name>/*.mp4
  val/<class_name>/*.mp4
  test/<class_name>/*.mp4

This script follows TensorFlow's official MoViNet transfer-learning recipe:
- load a pre-trained MoViNet-A0 backbone
- replace the classifier head
- train the new head first
- optionally fine-tune the backbone
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import tarfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, List, Sequence, Tuple

import cv2
import numpy as np
import tensorflow as tf
try:
    import tf_keras as keras
except ImportError:  # pragma: no cover - fallback for environments without tf_keras
    keras = tf.keras
from official.projects.movinet.modeling import movinet
from official.projects.movinet.modeling import movinet_model


AUTOTUNE = tf.data.AUTOTUNE
VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}
PRETRAINED_URL = (
    "https://storage.googleapis.com/tf_model_garden/vision/movinet/"
    "movinet_{model_id}_base.tar.gz"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fine-tune a MoViNet-A0 classifier on custom videos."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="Directory containing train/ val/ test/ split folders.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory to save checkpoints and reports.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(".cache"),
        help="Directory for downloaded pre-trained weights.",
    )
    parser.add_argument(
        "--model-id",
        default="a0",
        choices=["a0"],
        help="MoViNet model id. This package is prepared for a0.",
    )
    parser.add_argument(
        "--resolution",
        type=int,
        default=224,
        help="Square frame resolution. Default: 224",
    )
    parser.add_argument(
        "--num-frames",
        type=int,
        default=16,
        help="Frames per video clip. Default: 16",
    )
    parser.add_argument(
        "--sample-fps",
        type=float,
        default=5.0,
        help="Sampling FPS from source videos. Default: 5.0",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=4,
        help="Batch size. Default: 4",
    )
    parser.add_argument(
        "--epochs-head",
        type=int,
        default=10,
        help="Epochs for frozen-backbone training. Default: 10",
    )
    parser.add_argument(
        "--epochs-finetune",
        type=int,
        default=5,
        help="Epochs for fine-tuning the backbone. Default: 5",
    )
    parser.add_argument(
        "--learning-rate-head",
        type=float,
        default=1e-3,
        help="Learning rate for head training. Default: 1e-3",
    )
    parser.add_argument(
        "--learning-rate-finetune",
        type=float,
        default=1e-5,
        help="Learning rate for fine-tuning. Default: 1e-5",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed. Default: 42",
    )
    parser.add_argument(
        "--download-retries",
        type=int,
        default=3,
        help="Retry count for downloading pre-trained weights. Default: 3",
    )
    parser.add_argument(
        "--no-tensorboard",
        action="store_true",
        help="Disable TensorBoard log generation.",
    )
    parser.add_argument(
        "--num-parallel-calls",
        type=int,
        default=2,
        help="Parallel calls for dataset map(). Use 0 for AUTOTUNE. Default: 2",
    )
    parser.add_argument(
        "--prefetch-buffer",
        type=int,
        default=2,
        help="Prefetch buffer size. Use 0 for AUTOTUNE. Default: 2",
    )
    parser.add_argument(
        "--mixed-precision",
        action="store_true",
        help="Enable mixed_float16 policy to reduce GPU memory usage.",
    )
    return parser.parse_args()


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    tf.random.set_seed(seed)


def configure_runtime(enable_mixed_precision: bool) -> None:
    for gpu in tf.config.list_physical_devices("GPU"):
        try:
            tf.config.experimental.set_memory_growth(gpu, True)
        except Exception as exc:
            print(f"Could not enable memory growth for {gpu}: {exc}")

    if enable_mixed_precision:
        keras.mixed_precision.set_global_policy("mixed_float16")
        print("Mixed precision enabled: mixed_float16")


def list_classes(train_dir: Path) -> List[str]:
    classes = sorted(path.name for path in train_dir.iterdir() if path.is_dir())
    if not classes:
        raise RuntimeError(f"No class directories found in: {train_dir}")
    return classes


def collect_examples(split_dir: Path, class_names: Sequence[str]) -> Tuple[List[str], List[int]]:
    file_paths: List[str] = []
    label_ids: List[int] = []

    for class_id, class_name in enumerate(class_names):
        class_dir = split_dir / class_name
        if not class_dir.exists():
            continue
        files = sorted(
            path
            for path in class_dir.iterdir()
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
        )
        file_paths.extend(str(path.resolve()) for path in files)
        label_ids.extend([class_id] * len(files))

    return file_paths, label_ids


def resize_with_pad(image: np.ndarray, size: int) -> np.ndarray:
    h, w = image.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((size, size, 3), dtype=np.uint8)

    scale = min(size / w, size / h)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)

    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    top = (size - new_h) // 2
    left = (size - new_w) // 2
    canvas[top : top + new_h, left : left + new_w] = resized
    return canvas


def sample_clip(
    video_path: str,
    num_frames: int,
    sample_fps: float,
    resolution: int,
    training: bool,
) -> np.ndarray:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return np.zeros((num_frames, resolution, resolution, 3), dtype=np.float32)

    source_fps = cap.get(cv2.CAP_PROP_FPS)
    if not source_fps or math.isnan(source_fps) or source_fps <= 0:
        source_fps = 30.0

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        total_frames = 1

    total_duration = total_frames / source_fps
    clip_duration = (num_frames - 1) / sample_fps if num_frames > 1 else 0.0
    max_start = max(0.0, total_duration - clip_duration)

    if training and max_start > 0:
        start_time = random.uniform(0.0, max_start)
    else:
        start_time = max_start / 2.0

    frames: List[np.ndarray] = []
    last_good = np.zeros((resolution, resolution, 3), dtype=np.uint8)

    for i in range(num_frames):
        target_time = start_time + (i / sample_fps if sample_fps > 0 else 0.0)
        target_index = min(total_frames - 1, max(0, int(round(target_time * source_fps))))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_index)
        ok, frame = cap.read()
        if ok and frame is not None:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frame = resize_with_pad(frame, resolution)
            last_good = frame
        frames.append(last_good.copy())

    cap.release()
    return np.asarray(frames, dtype=np.float32) / 255.0


def load_example(
    path: tf.Tensor,
    label: tf.Tensor,
    num_frames: int,
    sample_fps: float,
    resolution: int,
    training: bool,
) -> Tuple[tf.Tensor, tf.Tensor]:
    def _load(path_value: bytes, label_value: np.int32) -> Tuple[np.ndarray, np.ndarray]:
        clip = sample_clip(
            video_path=path_value.decode("utf-8"),
            num_frames=num_frames,
            sample_fps=sample_fps,
            resolution=resolution,
            training=training,
        )
        return clip, np.asarray(label_value, dtype=np.int32)

    clip, out_label = tf.numpy_function(
        _load, [path, label], Tout=[tf.float32, tf.int32]
    )
    clip.set_shape((num_frames, resolution, resolution, 3))
    out_label.set_shape(())
    return clip, out_label


def build_dataset(
    file_paths: Sequence[str],
    label_ids: Sequence[int],
    batch_size: int,
    num_frames: int,
    sample_fps: float,
    resolution: int,
    training: bool,
    num_parallel_calls: int,
    prefetch_buffer: int,
) -> tf.data.Dataset:
    if not file_paths:
        raise RuntimeError("Dataset split is empty.")

    ds = tf.data.Dataset.from_tensor_slices((list(file_paths), list(label_ids)))
    if training:
        ds = ds.shuffle(len(file_paths), reshuffle_each_iteration=True)

    map_parallelism = AUTOTUNE if num_parallel_calls <= 0 else num_parallel_calls
    prefetch_value = AUTOTUNE if prefetch_buffer <= 0 else prefetch_buffer

    ds = ds.map(
        lambda path, label: load_example(
            path=path,
            label=label,
            num_frames=num_frames,
            sample_fps=sample_fps,
            resolution=resolution,
            training=training,
        ),
        num_parallel_calls=map_parallelism,
    )
    ds = ds.batch(batch_size)
    ds = ds.prefetch(prefetch_value)
    return ds


def is_valid_tar_archive(path: Path) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    try:
        with tarfile.open(path, "r:*") as tar:
            tar.next()
        return True
    except (tarfile.TarError, OSError):
        return False


def download_pretrained_weights(url: str, tar_path: Path, retries: int) -> None:
    temp_path = tar_path.with_suffix(".download")
    for attempt in range(1, retries + 1):
        if temp_path.exists():
            temp_path.unlink()
        try:
            print(f"Downloading pre-trained checkpoint from: {url} (attempt {attempt}/{retries})")
            urllib.request.urlretrieve(url, temp_path)
            if not is_valid_tar_archive(temp_path):
                raise RuntimeError(f"Downloaded file is not a valid tar archive: {temp_path}")
            temp_path.replace(tar_path)
            return
        except Exception as exc:
            if temp_path.exists():
                temp_path.unlink()
            if attempt == retries:
                raise RuntimeError(f"Failed to download a valid checkpoint from: {url}") from exc
            print(f"Download attempt failed: {exc}")


def ensure_pretrained_weights(model_id: str, cache_dir: Path, retries: int) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_dir = cache_dir / f"movinet_{model_id}_base"
    checkpoint_path = tf.train.latest_checkpoint(str(checkpoint_dir))
    if checkpoint_path:
        return checkpoint_dir

    tar_path = cache_dir / f"movinet_{model_id}_base.tar.gz"
    url = PRETRAINED_URL.format(model_id=model_id)
    if tar_path.exists() and not is_valid_tar_archive(tar_path):
        print(f"Removing invalid checkpoint archive: {tar_path}")
        tar_path.unlink()
    if not tar_path.exists():
        download_pretrained_weights(url=url, tar_path=tar_path, retries=retries)

    print(f"Extracting checkpoint: {tar_path}")
    with tarfile.open(tar_path, "r:*") as tar:
        tar.extractall(cache_dir)

    checkpoint_path = tf.train.latest_checkpoint(str(checkpoint_dir))
    if not checkpoint_path:
        raise RuntimeError(f"Could not find checkpoint after extraction in: {checkpoint_dir}")
    return checkpoint_dir


def build_model(
    model_id: str,
    num_classes: int,
    num_frames: int,
    resolution: int,
    cache_dir: Path,
    download_retries: int,
) -> Tuple[tf.keras.Model, tf.keras.Model]:
    keras.backend.clear_session()

    backbone = movinet.Movinet(model_id=model_id)
    backbone.trainable = False

    pretrain_model = movinet_model.MovinetClassifier(backbone=backbone, num_classes=600)
    pretrain_model.build([None, None, None, None, 3])

    checkpoint_dir = ensure_pretrained_weights(
        model_id=model_id,
        cache_dir=cache_dir,
        retries=download_retries,
    )
    checkpoint = tf.train.Checkpoint(model=pretrain_model)
    status = checkpoint.restore(tf.train.latest_checkpoint(str(checkpoint_dir)))
    status.assert_existing_objects_matched()

    model = movinet_model.MovinetClassifier(backbone=backbone, num_classes=num_classes)
    model.build([None, num_frames, resolution, resolution, 3])
    return model, backbone


def compile_model(model: tf.keras.Model, learning_rate: float) -> None:
    model.compile(
        optimizer=keras.optimizers.Adam(learning_rate=learning_rate),
        loss=keras.losses.SparseCategoricalCrossentropy(from_logits=True),
        metrics=[
            keras.metrics.SparseCategoricalAccuracy(name="accuracy"),
            keras.metrics.SparseTopKCategoricalAccuracy(k=2, name="top2_accuracy"),
        ],
    )


def write_label_map(class_names: Sequence[str], output_dir: Path) -> None:
    label_map = {str(i): name for i, name in enumerate(class_names)}
    (output_dir / "label_map.json").write_text(
        json.dumps(label_map, indent=2), encoding="utf-8"
    )


def make_json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(key): make_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [make_json_safe(item) for item in value]
    return str(value)


def write_run_config(
    args: argparse.Namespace,
    class_names: Sequence[str],
    train_paths: Sequence[str],
    val_paths: Sequence[str],
    test_paths: Sequence[str],
    output_dir: Path,
) -> None:
    payload = {
        "args": make_json_safe(vars(args)),
        "classes": list(class_names),
        "counts": {
            "train": len(train_paths),
            "val": len(val_paths),
            "test": len(test_paths),
        },
    }
    (output_dir / "run_config.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )


def flatten_history(
    history: keras.callbacks.History,
    stage: str,
    epoch_offset: int = 0,
) -> List[dict[str, Any]]:
    if not history.history:
        return []

    row_count = len(next(iter(history.history.values())))
    rows: List[dict[str, Any]] = []
    for idx in range(row_count):
        row: dict[str, Any] = {"stage": stage, "epoch": epoch_offset + idx + 1}
        for key, values in history.history.items():
            row[key] = float(values[idx])
        rows.append(row)
    return rows


def write_history(history_rows: List[dict], output_dir: Path) -> None:
    if not history_rows:
        return
    fieldnames = list(history_rows[0].keys())
    with (output_dir / "history.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(history_rows)
    (output_dir / "history.json").write_text(
        json.dumps(history_rows, indent=2), encoding="utf-8"
    )


def get_plotting_backend():
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        return plt
    except Exception as exc:
        print(f"Skipping plot generation because matplotlib is unavailable: {exc}")
        return None


def plot_history(history_rows: List[dict], output_dir: Path) -> None:
    if not history_rows:
        return

    plt = get_plotting_backend()
    if plt is None:
        return

    metric_specs = [
        ("loss", "Loss"),
        ("accuracy", "Accuracy"),
        ("top2_accuracy", "Top-2 Accuracy"),
    ]
    fig, axes = plt.subplots(1, len(metric_specs), figsize=(18, 5))

    epochs = [row["epoch"] for row in history_rows]
    for ax, (metric_key, title) in zip(axes, metric_specs):
        train_values = [row.get(metric_key) for row in history_rows]
        val_values = [row.get(f"val_{metric_key}") for row in history_rows]
        ax.plot(epochs, train_values, marker="o", label=metric_key)
        if any(value is not None for value in val_values):
            ax.plot(epochs, val_values, marker="o", label=f"val_{metric_key}")
        ax.set_title(title)
        ax.set_xlabel("Epoch")
        ax.grid(True, alpha=0.3)
        ax.legend()

    fig.tight_layout()
    fig.savefig(output_dir / "training_curves.png", dpi=160)
    plt.close(fig)


def evaluate_model(model: tf.keras.Model, test_ds: tf.data.Dataset, output_dir: Path) -> None:
    metrics = model.evaluate(test_ds, return_dict=True, verbose=1)
    (output_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )


def build_callbacks(
    output_dir: Path,
    stage_name: str,
    enable_tensorboard: bool,
) -> List[keras.callbacks.Callback]:
    callbacks: List[keras.callbacks.Callback] = [
        keras.callbacks.EarlyStopping(
            monitor="val_accuracy",
            patience=4,
            mode="max",
            restore_best_weights=True,
        ),
        keras.callbacks.ReduceLROnPlateau(
            monitor="val_loss",
            factor=0.5,
            patience=2,
            min_lr=1e-7,
        ),
        keras.callbacks.ModelCheckpoint(
            filepath=str(output_dir / "best.keras"),
            monitor="val_accuracy",
            mode="max",
            save_best_only=True,
        ),
        keras.callbacks.TerminateOnNaN(),
    ]
    if enable_tensorboard:
        callbacks.append(
            keras.callbacks.TensorBoard(
                log_dir=str(output_dir / "tensorboard" / stage_name),
                histogram_freq=1,
                update_freq="epoch",
            )
        )
    return callbacks


def save_test_predictions(
    test_paths: Sequence[str],
    test_labels: Sequence[int],
    pred_ids: Sequence[int],
    class_names: Sequence[str],
    output_dir: Path,
) -> None:
    with (output_dir / "predictions.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["path", "true_id", "true_label", "pred_id", "pred_label", "correct"],
        )
        writer.writeheader()
        for path, true_id, pred_id in zip(test_paths, test_labels, pred_ids):
            writer.writerow(
                {
                    "path": path,
                    "true_id": true_id,
                    "true_label": class_names[true_id],
                    "pred_id": pred_id,
                    "pred_label": class_names[pred_id],
                    "correct": int(true_id == pred_id),
                }
            )


def plot_confusion_matrix(
    matrix: np.ndarray,
    class_names: Sequence[str],
    output_dir: Path,
) -> None:
    plt = get_plotting_backend()
    if plt is None:
        return

    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(matrix, cmap="Blues")
    ax.set_xticks(range(len(class_names)))
    ax.set_yticks(range(len(class_names)))
    ax.set_xticklabels(class_names, rotation=30, ha="right")
    ax.set_yticklabels(class_names)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("Confusion Matrix")
    fig.colorbar(im, ax=ax)

    for row in range(matrix.shape[0]):
        for col in range(matrix.shape[1]):
            ax.text(col, row, int(matrix[row, col]), ha="center", va="center")

    fig.tight_layout()
    fig.savefig(output_dir / "confusion_matrix.png", dpi=160)
    plt.close(fig)


def evaluate_with_details(
    model: tf.keras.Model,
    test_ds: tf.data.Dataset,
    test_paths: Sequence[str],
    test_labels: Sequence[int],
    class_names: Sequence[str],
    output_dir: Path,
) -> None:
    metrics = model.evaluate(test_ds, return_dict=True, verbose=1)
    logits = model.predict(test_ds, verbose=1)
    pred_ids = np.argmax(logits, axis=1)
    true_ids = np.asarray(test_labels, dtype=np.int32)
    matrix = tf.math.confusion_matrix(
        true_ids,
        pred_ids,
        num_classes=len(class_names),
    ).numpy()

    per_class = []
    for idx, class_name in enumerate(class_names):
        total = int(matrix[idx].sum())
        correct = int(matrix[idx, idx])
        per_class.append(
            {
                "class_id": idx,
                "class_name": class_name,
                "samples": total,
                "correct": correct,
                "recall": (correct / total) if total else 0.0,
            }
        )

    payload = {
        "metrics": metrics,
        "classes": list(class_names),
        "confusion_matrix": matrix.tolist(),
        "per_class": per_class,
    }
    (output_dir / "metrics.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    save_test_predictions(test_paths, test_labels, pred_ids.tolist(), class_names, output_dir)
    plot_confusion_matrix(matrix, class_names, output_dir)


def main() -> int:
    args = parse_args()
    configure_runtime(enable_mixed_precision=args.mixed_precision)
    seed_everything(args.seed)

    train_dir = args.data_dir / "train"
    val_dir = args.data_dir / "val"
    test_dir = args.data_dir / "test"

    class_names = list_classes(train_dir)
    train_paths, train_labels = collect_examples(train_dir, class_names)
    val_paths, val_labels = collect_examples(val_dir, class_names)
    test_paths, test_labels = collect_examples(test_dir, class_names)

    if not train_paths:
        raise RuntimeError("No training files found.")
    if not val_paths:
        raise RuntimeError("No validation files found.")
    if not test_paths:
        raise RuntimeError("No test files found.")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_label_map(class_names, args.output_dir)
    write_run_config(
        args=args,
        class_names=class_names,
        train_paths=train_paths,
        val_paths=val_paths,
        test_paths=test_paths,
        output_dir=args.output_dir,
    )

    print(f"Classes: {class_names}")
    print(
        f"Train={len(train_paths)} Val={len(val_paths)} Test={len(test_paths)} "
        f"num_frames={args.num_frames} sample_fps={args.sample_fps}"
    )

    train_ds = build_dataset(
        file_paths=train_paths,
        label_ids=train_labels,
        batch_size=args.batch_size,
        num_frames=args.num_frames,
        sample_fps=args.sample_fps,
        resolution=args.resolution,
        training=True,
        num_parallel_calls=args.num_parallel_calls,
        prefetch_buffer=args.prefetch_buffer,
    )
    val_ds = build_dataset(
        file_paths=val_paths,
        label_ids=val_labels,
        batch_size=args.batch_size,
        num_frames=args.num_frames,
        sample_fps=args.sample_fps,
        resolution=args.resolution,
        training=False,
        num_parallel_calls=args.num_parallel_calls,
        prefetch_buffer=args.prefetch_buffer,
    )
    test_ds = build_dataset(
        file_paths=test_paths,
        label_ids=test_labels,
        batch_size=args.batch_size,
        num_frames=args.num_frames,
        sample_fps=args.sample_fps,
        resolution=args.resolution,
        training=False,
        num_parallel_calls=args.num_parallel_calls,
        prefetch_buffer=args.prefetch_buffer,
    )

    model, backbone = build_model(
        model_id=args.model_id,
        num_classes=len(class_names),
        num_frames=args.num_frames,
        resolution=args.resolution,
        cache_dir=args.cache_dir,
        download_retries=args.download_retries,
    )

    history_rows: List[dict] = []

    print("Stage 1: training classification head with frozen backbone")
    compile_model(model, learning_rate=args.learning_rate_head)
    history_head = model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=args.epochs_head,
        callbacks=build_callbacks(
            output_dir=args.output_dir,
            stage_name="head",
            enable_tensorboard=not args.no_tensorboard,
        ),
        verbose=1,
    )
    history_rows.extend(flatten_history(history_head, stage="head"))

    if args.epochs_finetune > 0:
        print("Stage 2: fine-tuning full backbone with a smaller learning rate")
        backbone.trainable = True
        compile_model(model, learning_rate=args.learning_rate_finetune)
        history_ft = model.fit(
            train_ds,
            validation_data=val_ds,
            epochs=args.epochs_head + args.epochs_finetune,
            initial_epoch=args.epochs_head,
            callbacks=build_callbacks(
                output_dir=args.output_dir,
                stage_name="finetune",
                enable_tensorboard=not args.no_tensorboard,
            ),
            verbose=1,
        )
        history_rows.extend(
            flatten_history(
                history_ft,
                stage="finetune",
                epoch_offset=args.epochs_head,
            )
        )

    write_history(history_rows, args.output_dir)
    plot_history(history_rows, args.output_dir)
    evaluate_with_details(
        model=model,
        test_ds=test_ds,
        test_paths=test_paths,
        test_labels=test_labels,
        class_names=class_names,
        output_dir=args.output_dir,
    )
    model.save(args.output_dir / "final.keras")
    print(f"Training completed. Outputs saved to: {args.output_dir}")
    if not args.no_tensorboard:
        print(
            "TensorBoard logs saved to: "
            f"{args.output_dir / 'tensorboard'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
