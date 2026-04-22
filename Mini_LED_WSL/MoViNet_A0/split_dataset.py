#!/usr/bin/env python3
"""Split raw videos into train/val/test folders for MoViNet training."""

from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Dict, List, Sequence

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split raw video files into train/val/test directories."
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        required=True,
        help="Directory with per-class source videos, e.g. data/raw_videos",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory to create train/val/test splits in",
    )
    parser.add_argument(
        "--train-ratio",
        type=float,
        default=0.7,
        help="Train split ratio. Default: 0.7",
    )
    parser.add_argument(
        "--val-ratio",
        type=float,
        default=0.15,
        help="Validation split ratio. Default: 0.15",
    )
    parser.add_argument(
        "--test-ratio",
        type=float,
        default=0.15,
        help="Test split ratio. Default: 0.15",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed. Default: 42",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "copy", "hardlink", "symlink"],
        default="auto",
        help="How to place files into split folders. Default: auto",
    )
    return parser.parse_args()


def list_class_dirs(raw_dir: Path) -> List[Path]:
    return sorted(path for path in raw_dir.iterdir() if path.is_dir())


def list_videos(class_dir: Path) -> List[Path]:
    return sorted(
        path
        for path in class_dir.iterdir()
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )


def compute_split_counts(total: int, train_ratio: float, val_ratio: float) -> Dict[str, int]:
    train_count = int(total * train_ratio)
    val_count = int(total * val_ratio)
    test_count = total - train_count - val_count

    if total >= 3:
        if train_count == 0:
            train_count = 1
        if val_count == 0:
            val_count = 1
        test_count = total - train_count - val_count
        if test_count == 0:
            if train_count > val_count:
                train_count -= 1
            else:
                val_count -= 1
            test_count = 1

    return {"train": train_count, "val": val_count, "test": test_count}


def place_file(src: Path, dst: Path, mode: str) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)

    if dst.exists():
        dst.unlink()

    modes = [mode] if mode != "auto" else ["hardlink", "symlink", "copy"]
    for candidate in modes:
        try:
            if candidate == "hardlink":
                dst.hardlink_to(src)
                return "hardlink"
            if candidate == "symlink":
                dst.symlink_to(src.resolve())
                return "symlink"
            if candidate == "copy":
                shutil.copy2(src, dst)
                return "copy"
        except OSError:
            continue

    raise RuntimeError(f"Failed to place file: {src} -> {dst}")


def main() -> int:
    args = parse_args()

    ratio_sum = args.train_ratio + args.val_ratio + args.test_ratio
    if abs(ratio_sum - 1.0) > 1e-6:
        raise ValueError("train_ratio + val_ratio + test_ratio must equal 1.0")

    if not args.raw_dir.exists():
        raise FileNotFoundError(f"Raw directory not found: {args.raw_dir}")

    random.seed(args.seed)
    manifest = {
        "raw_dir": str(args.raw_dir.resolve()),
        "output_dir": str(args.output_dir.resolve()),
        "seed": args.seed,
        "mode": args.mode,
        "classes": {},
    }

    class_dirs = list_class_dirs(args.raw_dir)
    if not class_dirs:
        raise RuntimeError(f"No class directories found in: {args.raw_dir}")

    for class_dir in class_dirs:
        class_name = class_dir.name
        videos = list_videos(class_dir)
        if len(videos) < 3:
            raise RuntimeError(
                f"Class '{class_name}' needs at least 3 videos, found {len(videos)}"
            )

        random.shuffle(videos)
        counts = compute_split_counts(len(videos), args.train_ratio, args.val_ratio)

        train_videos = videos[: counts["train"]]
        val_videos = videos[counts["train"] : counts["train"] + counts["val"]]
        test_videos = videos[counts["train"] + counts["val"] :]

        split_map = {
            "train": train_videos,
            "val": val_videos,
            "test": test_videos,
        }

        manifest["classes"][class_name] = {
            "total": len(videos),
            "train": len(train_videos),
            "val": len(val_videos),
            "test": len(test_videos),
            "files": {split: [str(path.resolve()) for path in paths] for split, paths in split_map.items()},
        }

        for split_name, split_videos in split_map.items():
            for src in split_videos:
                dst = args.output_dir / split_name / class_name / src.name
                place_file(src, dst, args.mode)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output_dir / "split_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"Split completed. Manifest written to: {manifest_path}")
    for class_name, info in manifest["classes"].items():
        print(
            f"{class_name}: total={info['total']} "
            f"train={info['train']} val={info['val']} test={info['test']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
