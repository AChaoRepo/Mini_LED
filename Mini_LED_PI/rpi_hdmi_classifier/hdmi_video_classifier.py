#!/usr/bin/env python3
"""Real-time HDMI video classification for Raspberry Pi.

This script is designed for the workflow:
PC HDMI output -> USB capture card -> Raspberry Pi `/dev/video0`

Features:
- Reads HDMI capture via OpenCV/V4L2
- Prefers MJPG + 1280x720 for better Raspberry Pi performance
- Runs TensorFlow Lite classification on sampled frames
- Smooths predictions with a rolling vote window
- Works in preview-only mode when no model is provided
- Optional JSONL logging for predictions
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, List, Optional, Sequence, Tuple

import cv2
import numpy as np

try:
    from tflite_runtime.interpreter import Interpreter
except ImportError:
    try:
        import tensorflow as tf
    except ImportError as exc:
        tf = None
        Interpreter = None
        TFLITE_IMPORT_ERROR = exc
    else:
        Interpreter = tf.lite.Interpreter
        TFLITE_IMPORT_ERROR = None
else:
    TFLITE_IMPORT_ERROR = None


@dataclass
class Prediction:
    class_id: int
    label: str
    score: float
    stable_label: str
    stable_class_id: int
    top_items: List[Tuple[str, float]]


class TFLiteClassifier:
    def __init__(
        self,
        model_path: Path,
        labels_path: Optional[Path],
        input_mean: float,
        input_std: float,
    ) -> None:
        if Interpreter is None:
            raise RuntimeError(
                "Cannot import a TFLite interpreter. Install `tflite-runtime` "
                "or `tensorflow` first."
            ) from TFLITE_IMPORT_ERROR

        if not model_path.exists():
            raise FileNotFoundError(f"Model file not found: {model_path}")

        self.interpreter = Interpreter(model_path=str(model_path))
        self.interpreter.allocate_tensors()

        self.input_details = self.interpreter.get_input_details()[0]
        self.output_details = self.interpreter.get_output_details()[0]

        input_shape = list(self.input_details["shape"])
        if len(input_shape) != 4:
            raise ValueError(
                f"Expected a 4D input tensor, got shape {input_shape}. "
                "This script assumes a standard image classification model."
            )

        self.input_height = int(input_shape[1])
        self.input_width = int(input_shape[2])
        self.input_channels = int(input_shape[3])
        if self.input_channels != 3:
            raise ValueError(
                f"Expected 3 input channels, got {self.input_channels}. "
                "Only RGB image classification models are supported."
            )

        self.input_mean = input_mean
        self.input_std = input_std
        self.input_dtype = self.input_details["dtype"]
        self.output_dtype = self.output_details["dtype"]
        self.labels = self._load_labels(labels_path)

    def _load_labels(self, labels_path: Optional[Path]) -> List[str]:
        output_size = int(np.prod(self.output_details["shape"])) or 0

        if labels_path is None:
            return [f"class_{idx}" for idx in range(output_size)]

        if not labels_path.exists():
            raise FileNotFoundError(f"Labels file not found: {labels_path}")

        labels = [
            line.strip()
            for line in labels_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

        if not labels:
            raise ValueError(f"Labels file is empty: {labels_path}")

        if output_size and len(labels) != output_size:
            print(
                "Warning: labels count does not match model output size. "
                f"labels={len(labels)}, outputs={output_size}.",
                file=sys.stderr,
            )

        return labels

    def _prepare_input(self, frame: np.ndarray) -> np.ndarray:
        resized = cv2.resize(frame, (self.input_width, self.input_height))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)

        if np.issubdtype(self.input_dtype, np.floating):
            data = rgb.astype(np.float32)
            data = (data - self.input_mean) / self.input_std
        elif self.input_dtype == np.uint8:
            # Most uint8 image models, including the hosted MobileNetV2
            # quantized TFLite model, expect raw 0..255 RGB input.
            data = rgb.astype(np.uint8)
        else:
            scale, zero_point = self.input_details["quantization"]
            if scale:
                data = rgb.astype(np.float32)
                data = (data - self.input_mean) / self.input_std
                data = data / scale + zero_point
                dtype_info = np.iinfo(self.input_dtype)
                data = np.clip(data, dtype_info.min, dtype_info.max).astype(self.input_dtype)
            else:
                data = rgb.astype(self.input_dtype)

        return np.expand_dims(data, axis=0)

    def _dequantize_output(self, scores: np.ndarray) -> np.ndarray:
        if np.issubdtype(scores.dtype, np.floating):
            return scores.astype(np.float32)

        scale, zero_point = self.output_details["quantization"]
        if scale:
            return scale * (scores.astype(np.float32) - zero_point)

        return scores.astype(np.float32)

    def predict(
        self,
        frame: np.ndarray,
        history: Deque[int],
        top_k: int,
    ) -> Prediction:
        input_tensor = self._prepare_input(frame)
        self.interpreter.set_tensor(self.input_details["index"], input_tensor)
        self.interpreter.invoke()

        raw_output = self.interpreter.get_tensor(self.output_details["index"])
        scores = np.squeeze(raw_output)
        scores = self._dequantize_output(scores)
        scores = np.ravel(scores)

        class_id = int(np.argmax(scores))
        score = float(scores[class_id])
        history.append(class_id)

        stable_class_id = collections.Counter(history).most_common(1)[0][0]
        stable_label = self._label_for(stable_class_id)

        best_ids = np.argsort(scores)[::-1][: max(1, top_k)]
        top_items = [
            (self._label_for(int(idx)), float(scores[int(idx)]))
            for idx in best_ids
        ]

        return Prediction(
            class_id=class_id,
            label=self._label_for(class_id),
            score=score,
            stable_label=stable_label,
            stable_class_id=stable_class_id,
            top_items=top_items,
        )

    def _label_for(self, class_id: int) -> str:
        if 0 <= class_id < len(self.labels):
            return self.labels[class_id]
        return f"class_{class_id}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run real-time HDMI video classification on Raspberry Pi."
    )
    parser.add_argument(
        "--device",
        default="/dev/video0",
        help="V4L2 device path or camera index. Default: /dev/video0",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=1280,
        help="Capture width. Default: 1280",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=720,
        help="Capture height. Default: 720",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=30,
        help="Requested capture FPS. Default: 30",
    )
    parser.add_argument(
        "--fourcc",
        default="MJPG",
        help="Capture format FourCC. Default: MJPG",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=None,
        help="Path to a .tflite classification model. If omitted, preview-only mode is used.",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        default=None,
        help="Optional labels txt file, one class per line.",
    )
    parser.add_argument(
        "--input-mean",
        type=float,
        default=0.0,
        help="Input normalization mean for float models. Default: 0.0",
    )
    parser.add_argument(
        "--input-std",
        type=float,
        default=255.0,
        help="Input normalization std for float models. Default: 255.0",
    )
    parser.add_argument(
        "--infer-every",
        type=int,
        default=5,
        help="Run inference once every N frames. Default: 5",
    )
    parser.add_argument(
        "--smooth-window",
        type=int,
        default=8,
        help="Prediction smoothing window size. Default: 8",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=3,
        help="How many top predictions to display. Default: 3",
    )
    parser.add_argument(
        "--log-jsonl",
        type=Path,
        default=None,
        help="Optional path to append JSONL prediction logs.",
    )
    parser.add_argument(
        "--no-preview",
        action="store_true",
        help="Disable cv2.imshow() preview and print results to the console only.",
    )
    parser.add_argument(
        "--print-every",
        type=int,
        default=1,
        help="Print every N inference results in console mode. Default: 1",
    )
    return parser.parse_args()


def coerce_device(device_arg: str) -> str | int:
    try:
        return int(device_arg)
    except ValueError:
        return device_arg


def open_capture(device: str | int, width: int, height: int, fps: int, fourcc: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc[:4]))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def draw_text_block(frame: np.ndarray, lines: Sequence[str], origin: Tuple[int, int]) -> None:
    x, y = origin
    for idx, line in enumerate(lines):
        y_pos = y + idx * 28
        cv2.putText(
            frame,
            line,
            (x, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (0, 0, 0),
            4,
            cv2.LINE_AA,
        )
        cv2.putText(
            frame,
            line,
            (x, y_pos),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (80, 255, 80),
            2,
            cv2.LINE_AA,
        )


def append_log(log_path: Path, prediction: Prediction) -> None:
    record = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "class_id": prediction.class_id,
        "label": prediction.label,
        "score": round(prediction.score, 6),
        "stable_class_id": prediction.stable_class_id,
        "stable_label": prediction.stable_label,
        "top_items": [
            {"label": label, "score": round(score, 6)}
            for label, score in prediction.top_items
        ],
    }
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    args = parse_args()

    classifier: Optional[TFLiteClassifier] = None
    if args.model is not None:
        classifier = TFLiteClassifier(
            model_path=args.model,
            labels_path=args.labels,
            input_mean=args.input_mean,
            input_std=args.input_std,
        )

    if classifier is None and args.no_preview:
        print(
            "Nothing to do: --no-preview requires --model so the script has results to print.",
            file=sys.stderr,
        )
        return 2

    device = coerce_device(str(args.device))
    cap = open_capture(device, args.width, args.height, args.fps, args.fourcc)

    if not cap.isOpened():
        print(f"Failed to open video device: {args.device}", file=sys.stderr)
        return 1

    history: Deque[int] = collections.deque(maxlen=max(1, args.smooth_window))
    frame_count = 0
    infer_count = 0
    last_prediction: Optional[Prediction] = None
    last_preview_time = time.time()
    preview_fps = 0.0

    print("Video capture started.")
    print(
        f"Device={args.device}, size={args.width}x{args.height}, "
        f"fps={args.fps}, fourcc={args.fourcc}"
    )
    if classifier is None:
        print("Preview-only mode: no model loaded.")
    else:
        print(
            f"Classifier ready: input={classifier.input_width}x{classifier.input_height}, "
            f"infer_every={args.infer_every}, smooth_window={args.smooth_window}"
        )

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("Failed to read frame from capture device.", file=sys.stderr)
                break

            frame_count += 1
            now = time.time()
            elapsed = max(1e-6, now - last_preview_time)
            preview_fps = 0.9 * preview_fps + 0.1 * (1.0 / elapsed)
            last_preview_time = now

            should_infer = (
                classifier is not None
                and frame_count % max(1, args.infer_every) == 0
            )

            if should_infer:
                infer_count += 1
                last_prediction = classifier.predict(
                    frame=frame,
                    history=history,
                    top_k=args.top_k,
                )

                if args.log_jsonl is not None:
                    append_log(args.log_jsonl, last_prediction)

                if args.no_preview and infer_count % max(1, args.print_every) == 0:
                    top_text = ", ".join(
                        f"{label}:{score:.3f}"
                        for label, score in last_prediction.top_items
                    )
                    print(
                        f"[{time.strftime('%H:%M:%S')}] "
                        f"raw={last_prediction.label}({last_prediction.score:.3f}) "
                        f"stable={last_prediction.stable_label} "
                        f"top={top_text}"
                    )

            if not args.no_preview:
                overlay = [
                    f"Preview FPS: {preview_fps:.1f}",
                    f"Frame: {frame_count}",
                ]
                if classifier is None:
                    overlay.append("Mode: preview only")
                    overlay.append("Add --model xxx.tflite to enable classification")
                elif last_prediction is None:
                    overlay.append("Model loaded, waiting for first inference...")
                else:
                    overlay.append(
                        f"Stable: {last_prediction.stable_label} "
                        f"(raw {last_prediction.label}:{last_prediction.score:.3f})"
                    )
                    for idx, (label, score) in enumerate(last_prediction.top_items, start=1):
                        overlay.append(f"Top{idx}: {label} {score:.3f}")

                draw_text_block(frame, overlay, origin=(20, 40))
                cv2.imshow("Raspberry Pi HDMI Video Classifier", frame)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break

    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        cap.release()
        if not args.no_preview:
            cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
