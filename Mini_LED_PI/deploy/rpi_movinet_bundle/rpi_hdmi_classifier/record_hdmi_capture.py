#!/usr/bin/env python3
"""Record HDMI capture to disk while showing a live preview window."""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Record /dev/video0 while showing a preview window."
    )
    parser.add_argument("--device", default="/dev/video0", help="V4L2 device path. Default: /dev/video0")
    parser.add_argument("--width", type=int, default=1280, help="Capture width. Default: 1280")
    parser.add_argument("--height", type=int, default=720, help="Capture height. Default: 720")
    parser.add_argument("--fps", type=int, default=30, help="Capture FPS. Default: 30")
    parser.add_argument("--fourcc", default="MJPG", help="Capture FourCC. Default: MJPG")
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output video path, for example captures/raw/movie/movie_hdmi_0001.mp4",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=30.0,
        help="Max recording duration in seconds. Default: 30",
    )
    parser.add_argument(
        "--warmup",
        type=float,
        default=0.0,
        help="Preview-only warmup time before recording starts. Default: 0",
    )
    parser.add_argument(
        "--writer-fourcc",
        default="mp4v",
        help="VideoWriter codec FourCC. Default: mp4v",
    )
    parser.add_argument(
        "--no-preview",
        action="store_true",
        help="Disable preview window and record headless.",
    )
    return parser.parse_args()


def open_capture(device: str, width: int, height: int, fps: int, fourcc: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc[:4]))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def draw_overlay(frame, elapsed: float, output_name: str) -> None:
    timer_text = f"REC {elapsed:05.1f}s"
    cv2.circle(frame, (28, 28), 10, (0, 0, 255), thickness=-1)
    cv2.putText(
        frame,
        timer_text,
        (50, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        timer_text,
        (50, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        output_name,
        (20, frame.shape[0] - 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        output_name,
        (20, frame.shape[0] - 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (80, 255, 80),
        2,
        cv2.LINE_AA,
    )


def draw_warmup_overlay(frame, elapsed: float, warmup: float, output_name: str) -> None:
    timer_text = f"WARMUP {elapsed:05.1f}/{warmup:05.1f}s"
    cv2.circle(frame, (28, 28), 10, (0, 200, 255), thickness=-1)
    cv2.putText(
        frame,
        timer_text,
        (50, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        timer_text,
        (50, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"Waiting to start recording: {output_name}",
        (20, frame.shape[0] - 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        frame,
        f"Waiting to start recording: {output_name}",
        (20, frame.shape[0] - 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (80, 255, 80),
        2,
        cv2.LINE_AA,
    )


def build_writer(output: Path, writer_fourcc: str, writer_fps: float, width: int, height: int) -> cv2.VideoWriter:
    writer = cv2.VideoWriter(
        str(output),
        cv2.VideoWriter_fourcc(*writer_fourcc[:4]),
        float(writer_fps),
        (width, height),
    )
    if not writer.isOpened():
        raise RuntimeError(
            f"Failed to open VideoWriter for: {output}. "
            f"Try a different --writer-fourcc, for example XVID or MJPG."
        )
    return writer


def main() -> int:
    args = parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    cap = open_capture(
        device=str(args.device),
        width=args.width,
        height=args.height,
        fps=args.fps,
        fourcc=args.fourcc,
    )
    if not cap.isOpened():
        raise SystemExit(f"Failed to open capture device: {args.device}")

    print("Recording started.")
    print(f"Device={args.device}, size={args.width}x{args.height}, fps={args.fps}, fourcc={args.fourcc}")
    print(f"Output={args.output}")
    if args.warmup > 0:
        print(f"Warmup={args.warmup:.1f}s (preview only, not recorded)")
    print("Press q or Esc to stop early.")

    warmup_start = time.time()
    warmup_frame_count = 0
    warmup_elapsed = 0.0
    writer = None
    writer_fps = 0.0
    record_start = None
    record_frame_count = 0

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                print("Failed to read frame from capture device.")
                break

            now = time.time()
            if record_start is None:
                warmup_frame_count += 1
                warmup_elapsed = now - warmup_start

                if not args.no_preview:
                    preview = frame.copy()
                    draw_warmup_overlay(
                        preview,
                        elapsed=warmup_elapsed,
                        warmup=max(args.warmup, 0.0),
                        output_name=args.output.name,
                    )
                    cv2.imshow("HDMI Capture Recorder", preview)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break

                if warmup_elapsed < args.warmup:
                    continue

                writer_fps = warmup_frame_count / max(warmup_elapsed, 1e-6)
                writer_fps = max(1.0, writer_fps)
                try:
                    writer = build_writer(
                        output=args.output,
                        writer_fourcc=args.writer_fourcc,
                        writer_fps=writer_fps,
                        width=args.width,
                        height=args.height,
                    )
                except RuntimeError as exc:
                    cap.release()
                    raise SystemExit(str(exc))

                record_start = now
                print(f"Warmup completed. Measured capture FPS={writer_fps:.2f}")
                print("Recording phase started.")

            writer.write(frame)
            record_frame_count += 1

            record_elapsed = now - record_start
            if not args.no_preview:
                preview = frame.copy()
                draw_overlay(preview, elapsed=record_elapsed, output_name=args.output.name)
                cv2.imshow("HDMI Capture Recorder", preview)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break

            if record_elapsed >= args.duration:
                break
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if not args.no_preview:
            cv2.destroyAllWindows()

    if record_start is None:
        print("Recording did not start. No file was written.")
        return 0

    total_seconds = max(1e-6, time.time() - record_start)
    print(
        f"Recording finished. frames={record_frame_count}, "
        f"duration={total_seconds:.2f}s, avg_fps={record_frame_count / total_seconds:.2f}, "
        f"writer_fps={writer_fps:.2f}"
    )
    print(f"Saved to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
