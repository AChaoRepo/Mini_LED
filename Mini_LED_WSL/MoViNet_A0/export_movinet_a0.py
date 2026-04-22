#!/usr/bin/env python3
"""Export a trained MoViNet run for deployment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple

import tensorflow as tf

try:
    import tf_keras as keras
except ImportError:  # pragma: no cover - fallback for environments without tf_keras
    keras = tf.keras

from official.projects.movinet.modeling import movinet
from official.projects.movinet.modeling import movinet_model


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export a trained MoViNet-A0 run to SavedModel and TFLite."
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        required=True,
        help="Training run directory that contains best.keras and label_map.json.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory to write exported artifacts.",
    )
    parser.add_argument(
        "--model-path",
        type=Path,
        default=None,
        help="Path to the .keras model. Default: <run-dir>/best.keras",
    )
    parser.add_argument(
        "--skip-savedmodel",
        action="store_true",
        help="Skip SavedModel export.",
    )
    parser.add_argument(
        "--skip-tflite-float",
        action="store_true",
        help="Skip float32 TFLite export.",
    )
    parser.add_argument(
        "--skip-tflite-dynamic",
        action="store_true",
        help="Skip dynamic-range TFLite export.",
    )
    return parser.parse_args()


def load_label_names(label_map_path: Path) -> List[str]:
    raw_map = json.loads(label_map_path.read_text(encoding="utf-8"))
    return [name for _, name in sorted(raw_map.items(), key=lambda item: int(item[0]))]


def load_run_config(run_dir: Path) -> Dict[str, object]:
    config_path = run_dir / "run_config.json"
    if not config_path.exists():
        return {}
    return json.loads(config_path.read_text(encoding="utf-8"))


def get_run_value(run_config: Dict[str, object], key: str, default: object = None) -> object:
    if key in run_config:
        return run_config[key]
    args = run_config.get("args")
    if isinstance(args, dict) and key in args:
        return args[key]
    return default


def resolve_input_spec(model: keras.Model, run_config: Dict[str, object]) -> Tuple[int, int]:
    input_shape = getattr(model, "input_shape", None)
    if input_shape and len(input_shape) == 5:
        num_frames = int(input_shape[1])
        resolution = int(input_shape[2])
        if num_frames > 0 and resolution > 0:
            return num_frames, resolution

    num_frames = int(run_config.get("num_frames", 0) or 0)
    resolution = int(run_config.get("resolution", 0) or 0)
    if num_frames <= 0 or resolution <= 0:
        raise RuntimeError(
            "Could not determine input shape from the model or run_config.json."
        )

    model.build([None, num_frames, resolution, resolution, 3])
    return num_frames, resolution


def build_movinet_model(
    model_id: str,
    num_classes: int,
    num_frames: int,
    resolution: int,
) -> keras.Model:
    backbone = movinet.Movinet(model_id=model_id)
    model = movinet_model.MovinetClassifier(backbone=backbone, num_classes=num_classes)
    model.build([None, num_frames, resolution, resolution, 3])
    return model


def try_load_full_model(model_path: Path) -> keras.Model:
    custom_objects = {
        "Movinet": movinet.Movinet,
        "MovinetClassifier": movinet_model.MovinetClassifier,
    }
    with keras.utils.custom_object_scope(custom_objects):
        return keras.models.load_model(model_path, compile=False)


def load_export_model(
    model_path: Path,
    labels: List[str],
    run_config: Dict[str, object],
) -> Tuple[keras.Model, int, int]:
    try:
        model = try_load_full_model(model_path)
        num_frames, resolution = resolve_input_spec(model, run_config)
    except Exception as exc:
        model_id = str(get_run_value(run_config, "model_id", "a0"))
        num_frames = int(get_run_value(run_config, "num_frames", 0) or 0)
        resolution = int(get_run_value(run_config, "resolution", 0) or 0)
        if num_frames <= 0 or resolution <= 0:
            raise RuntimeError(
                "Full-model load failed, and run_config.json does not contain a usable "
                "model shape fallback."
            ) from exc

        model = build_movinet_model(
            model_id=model_id,
            num_classes=len(labels),
            num_frames=num_frames,
            resolution=resolution,
        )
        model.load_weights(model_path)

    inputs = keras.Input(
        shape=(num_frames, resolution, resolution, 3),
        dtype=tf.float32,
        name="video",
    )
    logits = model(inputs, training=False)
    probabilities = keras.layers.Softmax(name="probabilities")(logits)
    export_model = keras.Model(inputs=inputs, outputs=probabilities, name="movinet_export")
    return export_model, num_frames, resolution


def write_labels(labels: List[str], output_dir: Path) -> Path:
    labels_path = output_dir / "labels.txt"
    labels_path.write_text("\n".join(labels) + "\n", encoding="utf-8")
    return labels_path


def write_clip_config(
    output_dir: Path,
    labels: List[str],
    num_frames: int,
    resolution: int,
    run_config: Dict[str, object],
) -> Path:
    payload = {
        "classes": labels,
        "num_frames": num_frames,
        "resolution": resolution,
        "channels": 3,
        "sample_fps": get_run_value(run_config, "sample_fps"),
    }
    config_path = output_dir / "clip_config.json"
    config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return config_path


def export_saved_model(model: keras.Model, output_dir: Path, num_frames: int, resolution: int) -> Path:
    saved_model_dir = output_dir / "saved_model"

    @tf.function(
        input_signature=[
            tf.TensorSpec(
                shape=[1, num_frames, resolution, resolution, 3],
                dtype=tf.float32,
                name="video",
            )
        ]
    )
    def serve(video: tf.Tensor) -> Dict[str, tf.Tensor]:
        probabilities = model(video, training=False)
        class_ids = tf.argmax(probabilities, axis=-1, output_type=tf.int32)
        return {
            "probabilities": probabilities,
            "class_ids": class_ids,
        }

    tf.saved_model.save(model, str(saved_model_dir), signatures={"serving_default": serve})
    return saved_model_dir


def build_tflite_converter(saved_model_dir: Path) -> tf.lite.TFLiteConverter:
    converter = tf.lite.TFLiteConverter.from_saved_model(str(saved_model_dir))
    converter.target_spec.supported_ops = [
        tf.lite.OpsSet.TFLITE_BUILTINS,
        tf.lite.OpsSet.SELECT_TF_OPS,
    ]
    converter._experimental_lower_tensor_list_ops = False
    return converter


def export_tflite(saved_model_dir: Path, output_path: Path, dynamic_range: bool) -> Path:
    converter = build_tflite_converter(saved_model_dir)
    if dynamic_range:
        converter.optimizations = [tf.lite.Optimize.DEFAULT]
    model_bytes = converter.convert()
    output_path.write_bytes(model_bytes)
    return output_path


def write_manifest(
    output_dir: Path,
    run_dir: Path,
    model_path: Path,
    labels: List[str],
    num_frames: int,
    resolution: int,
    run_config: Dict[str, object],
    artifacts: Dict[str, str],
) -> None:
    payload = {
        "run_dir": str(run_dir.resolve()),
        "model_path": str(model_path.resolve()),
        "classes": labels,
        "num_frames": num_frames,
        "resolution": resolution,
        "sample_fps": get_run_value(run_config, "sample_fps"),
        "artifacts": artifacts,
    }
    (output_dir / "export_manifest.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def main() -> int:
    args = parse_args()
    run_dir = args.run_dir.resolve()
    output_dir = args.output_dir.resolve()
    model_path = (args.model_path or (run_dir / "best.keras")).resolve()
    label_map_path = run_dir / "label_map.json"

    if not run_dir.exists():
        raise FileNotFoundError(f"Run directory not found: {run_dir}")
    if not model_path.exists():
        raise FileNotFoundError(f"Model file not found: {model_path}")
    if not label_map_path.exists():
        raise FileNotFoundError(f"Label map not found: {label_map_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    labels = load_label_names(label_map_path)
    run_config = load_run_config(run_dir)
    export_model, num_frames, resolution = load_export_model(model_path, labels, run_config)

    artifacts: Dict[str, str] = {}
    artifacts["labels"] = str(write_labels(labels, output_dir).resolve())
    artifacts["clip_config"] = str(
        write_clip_config(output_dir, labels, num_frames, resolution, run_config).resolve()
    )

    saved_model_dir = output_dir / "saved_model"
    if not args.skip_savedmodel or not args.skip_tflite_float or not args.skip_tflite_dynamic:
        artifacts["saved_model"] = str(
            export_saved_model(export_model, output_dir, num_frames, resolution).resolve()
        )

    if not args.skip_tflite_float:
        float_path = output_dir / "model_float32.tflite"
        artifacts["tflite_float32"] = str(
            export_tflite(saved_model_dir, float_path, dynamic_range=False).resolve()
        )

    if not args.skip_tflite_dynamic:
        dynamic_path = output_dir / "model_dynamic.tflite"
        artifacts["tflite_dynamic"] = str(
            export_tflite(saved_model_dir, dynamic_path, dynamic_range=True).resolve()
        )

    write_manifest(
        output_dir=output_dir,
        run_dir=run_dir,
        model_path=model_path,
        labels=labels,
        num_frames=num_frames,
        resolution=resolution,
        run_config=run_config,
        artifacts=artifacts,
    )

    print(f"Export completed: {output_dir}")
    for name, path in artifacts.items():
        print(f"- {name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
