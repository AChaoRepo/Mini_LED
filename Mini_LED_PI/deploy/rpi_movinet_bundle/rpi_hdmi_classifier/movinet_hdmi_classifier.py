#!/usr/bin/env python3
"""Real-time HDMI video classification with a clip-based MoViNet TFLite model."""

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
    import tensorflow as tf
except ImportError:
    tf = None

try:
    from tflite_runtime.interpreter import Interpreter
except ImportError:
    if tf is None:
        try:
            import tensorflow as tf  # type: ignore[no-redef]
        except ImportError as exc:
            tf = None
            Interpreter = None
            TFLITE_IMPORT_ERROR = exc
        else:
            Interpreter = tf.lite.Interpreter
            TFLITE_IMPORT_ERROR = None
    else:
        Interpreter = None
        Interpreter = tf.lite.Interpreter
        TFLITE_IMPORT_ERROR = None
else:
    TFLITE_IMPORT_ERROR = None


@dataclass
class ClipConfig:
    classes: List[str]
    num_frames: int
    resolution: int
    channels: int
    sample_fps: float

    @classmethod
    def load(cls, path: Path) -> "ClipConfig":
        payload = json.loads(path.read_text(encoding="utf-8"))
        classes = list(payload.get("classes") or [])
        return cls(
            classes=classes,
            num_frames=int(payload.get("num_frames", 0) or 0),
            resolution=int(payload.get("resolution", 0) or 0),
            channels=int(payload.get("channels", 3) or 3),
            sample_fps=float(payload.get("sample_fps", 0.0) or 0.0),
        )


@dataclass
class Prediction:
    class_id: int
    label: str
    score: float
    stable_label: str
    stable_class_id: int
    top_items: List[Tuple[str, float]]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run real-time HDMI video classification with a MoViNet TFLite model."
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
        help="Path to a MoViNet .tflite model. If omitted, preview-only mode is used.",
    )
    parser.add_argument(
        "--saved-model",
        type=Path,
        default=None,
        help="Path to an exported SavedModel directory. Prefer this if TFLite export needs Select TF ops.",
    )
    parser.add_argument(
        "--clip-config",
        type=Path,
        default=None,
        help="Path to clip_config.json exported with the model.",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        default=None,
        help="Optional labels.txt. Defaults to classes from clip_config.json.",
    )
    parser.add_argument(
        "--sample-fps",
        type=float,
        default=None,
        help="Override clip sample FPS. Default: use clip_config.json",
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
        default=4,
        help="Run inference once every N captured frames. Default: 4",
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
    parser.add_argument(
        "--gpio-desktop-pin",
        type=int,
        default=None,
        help="Optional BCM GPIO pin asserted for the stable `desktop` label.",
    )
    parser.add_argument(
        "--gpio-video-pin",
        type=int,
        default=None,
        help="Optional BCM GPIO pin asserted for the stable `video` label.",
    )
    parser.add_argument(
        "--gpio-mixed-pin",
        type=int,
        default=None,
        help="Optional BCM GPIO pin asserted for the stable `mixed` label.",
    )
    parser.add_argument(
        "--gpio-active-high",
        action="store_true",
        help="Drive the selected label pin high instead of low. Default: active-low one-hot.",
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


class OneHotGpioOutput:
    def __init__(
        self,
        desktop_pin: Optional[int],
        video_pin: Optional[int],
        mixed_pin: Optional[int],
        active_low: bool,
    ) -> None:
        if desktop_pin is None or video_pin is None:
            raise ValueError(
                "GPIO output requires at least --gpio-desktop-pin and --gpio-video-pin."
            )

        try:
            import RPi.GPIO as GPIO  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "GPIO output was requested, but RPi.GPIO is not available. "
                "Install `python3-rpi.gpio` or run inside Raspberry Pi OS with "
                "system site-packages enabled."
            ) from exc

        self.GPIO = GPIO
        self.active_low = active_low
        self.pin_map = {
            "desktop": int(desktop_pin),
            "video": int(video_pin),
        }
        if mixed_pin is not None:
            self.pin_map["mixed"] = int(mixed_pin)

        self.GPIO.setwarnings(False)
        self.GPIO.setmode(self.GPIO.BCM)
        for pin in self.pin_map.values():
            self.GPIO.setup(pin, self.GPIO.OUT, initial=self._inactive_level())

        self._last_label: Optional[str] = None
        self.write(None)

    def _active_level(self) -> int:
        return self.GPIO.LOW if self.active_low else self.GPIO.HIGH

    def _inactive_level(self) -> int:
        return self.GPIO.HIGH if self.active_low else self.GPIO.LOW

    def write(self, label: Optional[str]) -> None:
        if label == self._last_label:
            return

        inactive = self._inactive_level()
        active = self._active_level()

        for pin in self.pin_map.values():
            self.GPIO.output(pin, inactive)

        if label in self.pin_map:
            self.GPIO.output(self.pin_map[label], active)

        self._last_label = label

    def close(self) -> None:
        try:
            self.write(None)
        finally:
            self.GPIO.cleanup(list(self.pin_map.values()))


class MovinetTFLiteClassifier:
    def __init__(
        self,
        model_path: Path,
        clip_config: Optional[ClipConfig],
        labels_path: Optional[Path],
        sample_fps_override: Optional[float],
        input_mean: float,
        input_std: float,
    ) -> None:
        if Interpreter is None:
            raise RuntimeError(
                "Cannot import a TFLite interpreter. Install `tflite-runtime` "
                "or `tensorflow` first. For MoViNet exports from this project, "
                "full `tensorflow` is usually required because the exported "
                "TFLite model may depend on Select TF ops."
            ) from TFLITE_IMPORT_ERROR

        if not model_path.exists():
            raise FileNotFoundError(f"Model file not found: {model_path}")

        self.interpreter = Interpreter(model_path=str(model_path))
        self.interpreter.allocate_tensors()

        self.input_details = self.interpreter.get_input_details()[0]
        self.output_details = self.interpreter.get_output_details()[0]

        input_shape = list(self.input_details["shape"])
        if len(input_shape) != 5:
            raise ValueError(
                f"Expected a 5D input tensor, got shape {input_shape}. "
                "This script assumes a clip-based MoViNet export."
            )

        self.input_dtype = self.input_details["dtype"]
        self.output_dtype = self.output_details["dtype"]
        self.input_mean = input_mean
        self.input_std = input_std

        self.num_frames = self._resolve_dim(input_shape[1], clip_config.num_frames if clip_config else 0)
        self.input_height = self._resolve_dim(input_shape[2], clip_config.resolution if clip_config else 0)
        self.input_width = self._resolve_dim(input_shape[3], clip_config.resolution if clip_config else 0)
        self.input_channels = self._resolve_dim(input_shape[4], clip_config.channels if clip_config else 3)

        if self.input_channels != 3:
            raise ValueError(
                f"Expected 3 input channels, got {self.input_channels}. "
                "Only RGB clip classification models are supported."
            )

        config_labels = clip_config.classes if clip_config else []
        self.labels = self._load_labels(labels_path, config_labels)
        self.sample_fps = sample_fps_override
        if self.sample_fps is None and clip_config is not None:
            self.sample_fps = clip_config.sample_fps
        if self.sample_fps is None or self.sample_fps <= 0:
            raise ValueError("A positive sample FPS is required via --clip-config or --sample-fps.")

    @staticmethod
    def _resolve_dim(model_dim: int, fallback: int) -> int:
        if int(model_dim) > 0:
            return int(model_dim)
        if fallback > 0:
            return int(fallback)
        raise ValueError("Could not resolve a required model dimension.")

    def _load_labels(self, labels_path: Optional[Path], fallback: Sequence[str]) -> List[str]:
        output_size = int(np.prod(self.output_details["shape"])) or 0

        if labels_path is not None:
            if not labels_path.exists():
                raise FileNotFoundError(f"Labels file not found: {labels_path}")
            labels = [
                line.strip()
                for line in labels_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        else:
            labels = list(fallback)

        if not labels:
            labels = [f"class_{idx}" for idx in range(output_size)]

        if output_size and len(labels) != output_size:
            print(
                "Warning: labels count does not match model output size. "
                f"labels={len(labels)}, outputs={output_size}.",
                file=sys.stderr,
            )

        return labels

    def _prepare_frame(self, frame: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb = resize_with_pad(rgb, self.input_height)

        if np.issubdtype(self.input_dtype, np.floating):
            data = rgb.astype(np.float32)
            data = (data - self.input_mean) / self.input_std
            return data

        if self.input_dtype == np.uint8:
            return rgb.astype(np.uint8)

        scale, zero_point = self.input_details["quantization"]
        if scale:
            data = rgb.astype(np.float32)
            data = (data - self.input_mean) / self.input_std
            data = data / scale + zero_point
            dtype_info = np.iinfo(self.input_dtype)
            return np.clip(data, dtype_info.min, dtype_info.max).astype(self.input_dtype)

        return rgb.astype(self.input_dtype)

    def _prepare_clip(self, frames: Sequence[np.ndarray]) -> np.ndarray:
        if len(frames) != self.num_frames:
            raise ValueError(
                f"Expected {self.num_frames} frames, got {len(frames)}."
            )

        clip = np.stack([self._prepare_frame(frame) for frame in frames], axis=0)
        return np.expand_dims(clip, axis=0)

    def _dequantize_output(self, scores: np.ndarray) -> np.ndarray:
        if np.issubdtype(scores.dtype, np.floating):
            return scores.astype(np.float32)

        scale, zero_point = self.output_details["quantization"]
        if scale:
            return scale * (scores.astype(np.float32) - zero_point)

        return scores.astype(np.float32)

    def predict(
        self,
        frames: Sequence[np.ndarray],
        history: Deque[int],
        top_k: int,
    ) -> Prediction:
        input_tensor = self._prepare_clip(frames)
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


class MovinetSavedModelClassifier:
    def __init__(
        self,
        saved_model_path: Path,
        clip_config: Optional[ClipConfig],
        labels_path: Optional[Path],
        sample_fps_override: Optional[float],
        input_mean: float,
        input_std: float,
    ) -> None:
        if tf is None:
            raise RuntimeError(
                "TensorFlow is required for SavedModel inference, but it is not installed."
            )
        if not saved_model_path.exists():
            raise FileNotFoundError(f"SavedModel directory not found: {saved_model_path}")

        self.saved_model = tf.saved_model.load(str(saved_model_path))
        self.infer = self.saved_model.signatures["serving_default"]
        structured_inputs = self.infer.structured_input_signature[1]
        video_spec = structured_inputs.get("video")
        if video_spec is None:
            raise RuntimeError("SavedModel serving signature does not expose a 'video' input.")

        input_shape = list(video_spec.shape)
        if len(input_shape) != 5:
            raise ValueError(
                f"Expected a 5D SavedModel input tensor, got shape {input_shape}."
            )

        config_labels = clip_config.classes if clip_config else []
        self.labels = self._load_labels(labels_path, config_labels)
        self.num_frames = self._resolve_dim(input_shape[1], clip_config.num_frames if clip_config else 0)
        self.input_height = self._resolve_dim(input_shape[2], clip_config.resolution if clip_config else 0)
        self.input_width = self._resolve_dim(input_shape[3], clip_config.resolution if clip_config else 0)
        self.input_channels = self._resolve_dim(input_shape[4], clip_config.channels if clip_config else 3)
        self.input_mean = input_mean
        self.input_std = input_std
        self.sample_fps = sample_fps_override
        if self.sample_fps is None and clip_config is not None:
            self.sample_fps = clip_config.sample_fps
        if self.sample_fps is None or self.sample_fps <= 0:
            raise ValueError("A positive sample FPS is required via --clip-config or --sample-fps.")

    @staticmethod
    def _resolve_dim(model_dim: int, fallback: int) -> int:
        if int(model_dim) > 0:
            return int(model_dim)
        if fallback > 0:
            return int(fallback)
        raise ValueError("Could not resolve a required model dimension.")

    def _load_labels(self, labels_path: Optional[Path], fallback: Sequence[str]) -> List[str]:
        if labels_path is not None:
            if not labels_path.exists():
                raise FileNotFoundError(f"Labels file not found: {labels_path}")
            labels = [
                line.strip()
                for line in labels_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        else:
            labels = list(fallback)

        if not labels:
            raise ValueError("Could not determine labels. Provide --labels or clip_config.json.")
        return labels

    def _prepare_frame(self, frame: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb = resize_with_pad(rgb, self.input_height)
        data = rgb.astype(np.float32)
        data = (data - self.input_mean) / self.input_std
        return data

    def _prepare_clip(self, frames: Sequence[np.ndarray]) -> tf.Tensor:
        if len(frames) != self.num_frames:
            raise ValueError(
                f"Expected {self.num_frames} frames, got {len(frames)}."
            )
        clip = np.stack([self._prepare_frame(frame) for frame in frames], axis=0)
        clip = np.expand_dims(clip, axis=0)
        return tf.convert_to_tensor(clip, dtype=tf.float32)

    def predict(
        self,
        frames: Sequence[np.ndarray],
        history: Deque[int],
        top_k: int,
    ) -> Prediction:
        outputs = self.infer(video=self._prepare_clip(frames))
        probabilities = None
        class_ids = None
        for key, value in outputs.items():
            if key == "probabilities":
                probabilities = value.numpy()
            elif key == "class_ids":
                class_ids = value.numpy()

        if probabilities is None:
            probabilities = next(iter(outputs.values())).numpy()

        scores = np.squeeze(probabilities).astype(np.float32)
        scores = np.ravel(scores)
        if class_ids is not None:
            class_id = int(np.squeeze(class_ids))
        else:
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


def select_clip_frames(
    frames: Sequence[np.ndarray],
    num_frames: int,
    frame_stride: int,
) -> List[np.ndarray]:
    clip_span = 1 + (num_frames - 1) * frame_stride
    if len(frames) < clip_span:
        raise ValueError("Not enough frames buffered to build a clip.")

    start = len(frames) - clip_span
    return [frames[start + idx * frame_stride] for idx in range(num_frames)]


def main() -> int:
    args = parse_args()

    clip_config = None
    if args.clip_config is not None:
        if not args.clip_config.exists():
            print(f"clip_config.json not found: {args.clip_config}", file=sys.stderr)
            return 2
        clip_config = ClipConfig.load(args.clip_config)

    classifier = None
    if args.saved_model is not None:
        classifier = MovinetSavedModelClassifier(
            saved_model_path=args.saved_model,
            clip_config=clip_config,
            labels_path=args.labels,
            sample_fps_override=args.sample_fps,
            input_mean=args.input_mean,
            input_std=args.input_std,
        )
    elif args.model is not None:
        classifier = MovinetTFLiteClassifier(
            model_path=args.model,
            clip_config=clip_config,
            labels_path=args.labels,
            sample_fps_override=args.sample_fps,
            input_mean=args.input_mean,
            input_std=args.input_std,
        )

    gpio_requested = any(
        pin is not None
        for pin in (args.gpio_desktop_pin, args.gpio_video_pin, args.gpio_mixed_pin)
    )
    gpio_output: Optional[OneHotGpioOutput] = None

    if gpio_requested and classifier is None:
        print(
            "GPIO output requires --model or --saved-model so the script has a label to transmit.",
            file=sys.stderr,
        )
        return 2

    if gpio_requested:
        try:
            gpio_output = OneHotGpioOutput(
                desktop_pin=args.gpio_desktop_pin,
                video_pin=args.gpio_video_pin,
                mixed_pin=args.gpio_mixed_pin,
                active_low=not args.gpio_active_high,
            )
        except (ValueError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 2

    if classifier is None and args.no_preview:
        print(
            "Nothing to do: --no-preview requires --model or --saved-model so the script has results to print.",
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

    frame_buffer: Deque[np.ndarray] = collections.deque(maxlen=max(120, args.fps * 4))
    frame_stride = 1
    required_frames = 0
    if classifier is not None:
        frame_stride = max(1, int(round(args.fps / classifier.sample_fps)))
        required_frames = 1 + (classifier.num_frames - 1) * frame_stride
        frame_buffer = collections.deque(maxlen=max(required_frames * 2, args.fps * 4))

    print("Video capture started.")
    print(
        f"Device={args.device}, size={args.width}x{args.height}, "
        f"fps={args.fps}, fourcc={args.fourcc}"
    )
    if classifier is None:
        print("Preview-only mode: no model loaded.")
    else:
        print(
            "Classifier ready: "
            f"clip={classifier.num_frames}x{classifier.input_height}x{classifier.input_width}, "
            f"sample_fps={classifier.sample_fps:.2f}, infer_every={args.infer_every}, "
            f"frame_stride={frame_stride}"
        )
        if gpio_output is not None:
            pin_items = ", ".join(
                f"{label}={pin}"
                for label, pin in gpio_output.pin_map.items()
            )
            level_text = "active-low" if not args.gpio_active_high else "active-high"
            print(f"GPIO output ready: {pin_items} ({level_text})")

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("Failed to read frame from capture device.", file=sys.stderr)
                break

            frame_buffer.append(frame.copy())
            frame_count += 1
            now = time.time()
            elapsed = max(1e-6, now - last_preview_time)
            preview_fps = 0.9 * preview_fps + 0.1 * (1.0 / elapsed)
            last_preview_time = now

            should_infer = (
                classifier is not None
                and frame_count % max(1, args.infer_every) == 0
                and len(frame_buffer) >= required_frames
            )

            if should_infer:
                infer_count += 1
                clip_frames = select_clip_frames(
                    frames=list(frame_buffer),
                    num_frames=classifier.num_frames,
                    frame_stride=frame_stride,
                )
                last_prediction = classifier.predict(
                    frames=clip_frames,
                    history=history,
                    top_k=args.top_k,
                )

                if gpio_output is not None:
                    gpio_output.write(last_prediction.stable_label)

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
                    overlay.append("Add --model/--saved-model and --clip-config to enable MoViNet")
                else:
                    overlay.append(
                        f"Buffer: {len(frame_buffer)}/{required_frames} "
                        f"stride={frame_stride}"
                    )
                    if last_prediction is None:
                        overlay.append("Model loaded, waiting for first clip...")
                    else:
                        overlay.append(
                            f"Stable: {last_prediction.stable_label} "
                            f"(raw {last_prediction.label}:{last_prediction.score:.3f})"
                        )
                        for idx, (label, score) in enumerate(last_prediction.top_items, start=1):
                            overlay.append(f"Top{idx}: {label} {score:.3f}")

                draw_text_block(frame, overlay, origin=(20, 40))
                cv2.imshow("Raspberry Pi MoViNet HDMI Classifier", frame)

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break

    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        cap.release()
        if gpio_output is not None:
            gpio_output.close()
        if not args.no_preview:
            cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
