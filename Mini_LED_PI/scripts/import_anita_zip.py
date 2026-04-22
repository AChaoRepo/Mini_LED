#!/usr/bin/env python3
"""Convert Anita Dataset color frame sequences into MP4 clips for training."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path


COLOR_FRAME_RE = re.compile(r"^(?P<work>[^/]+)/color/(?P<scene>[^/]+)/(?P<frame>\d+)\.png$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import Anita color frame sequences from a zip file as MP4 clips."
    )
    parser.add_argument(
        "--zip-path",
        type=Path,
        required=True,
        help="Path to AnitaDataset.zip",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Destination directory for generated anime MP4 files.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        required=True,
        help="Temporary extraction directory used scene-by-scene.",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        required=True,
        help="Directory for import logs and manifests.",
    )
    parser.add_argument(
        "--ffmpeg",
        type=Path,
        default=Path("ffmpeg"),
        help="Path to ffmpeg executable. Default: ffmpeg",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=24,
        help="Frame rate for generated clips. Default: 24",
    )
    parser.add_argument(
        "--min-frames",
        type=int,
        default=8,
        help="Minimum number of frames required to generate a clip. Default: 8",
    )
    parser.add_argument(
        "--max-scenes",
        type=int,
        default=None,
        help="Optional limit for the number of scenes to convert.",
    )
    parser.add_argument(
        "--keep-extracted",
        action="store_true",
        help="Keep extracted PNG frames instead of deleting them after conversion.",
    )
    parser.add_argument(
        "--overwrite-existing",
        action="store_true",
        help="Overwrite existing MP4 outputs for matching Anita scenes.",
    )
    return parser.parse_args()


def collect_scenes(zip_path: Path) -> dict[tuple[str, str], list[zipfile.ZipInfo]]:
    scenes: dict[tuple[str, str], list[zipfile.ZipInfo]] = defaultdict(list)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            match = COLOR_FRAME_RE.match(info.filename)
            if match:
                key = (match.group("work"), match.group("scene"))
                scenes[key].append(info)
    return scenes


def scene_sort_key(item: tuple[tuple[str, str], list[zipfile.ZipInfo]]) -> tuple[str, str]:
    (work, scene), _ = item
    return work, scene


def extract_scene_frames(
    zip_path: Path,
    infos: list[zipfile.ZipInfo],
    scene_dir: Path,
) -> list[Path]:
    scene_dir.mkdir(parents=True, exist_ok=True)
    frame_paths: list[Path] = []
    with zipfile.ZipFile(zip_path) as zf:
        for index, info in enumerate(sorted(infos, key=lambda x: x.filename)):
            frame_path = scene_dir / f"{index:04d}.png"
            with zf.open(info) as src, frame_path.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            frame_paths.append(frame_path)
    return frame_paths


def build_dest_name(index: int, work: str, scene: str) -> str:
    safe_work = re.sub(r"[^A-Za-z0-9._-]", "_", work)
    safe_scene = re.sub(r"[^A-Za-z0-9._-]", "_", scene)
    return f"anime_anita_{index:03d}_{safe_work}_{safe_scene}.mp4"


def run_ffmpeg(ffmpeg: Path, fps: int, input_pattern: Path, output_path: Path) -> None:
    command = [
        str(ffmpeg),
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(input_pattern),
        "-vf",
        "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    subprocess.run(command, check=True)


def cleanup_dir(path: Path, retries: int = 5, delay_seconds: float = 0.5) -> bool:
    for _ in range(retries):
        try:
            shutil.rmtree(path)
            return True
        except PermissionError:
            time.sleep(delay_seconds)
    return False


def delete_file(path: Path, retries: int = 5, delay_seconds: float = 0.5) -> bool:
    for _ in range(retries):
        try:
            path.unlink()
            return True
        except PermissionError:
            time.sleep(delay_seconds)
    return False


def main() -> int:
    args = parse_args()

    if not args.zip_path.exists():
        raise FileNotFoundError(f"Zip file not found: {args.zip_path}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.work_dir.mkdir(parents=True, exist_ok=True)
    args.log_dir.mkdir(parents=True, exist_ok=True)

    scenes = sorted(collect_scenes(args.zip_path).items(), key=scene_sort_key)
    if not scenes:
        raise RuntimeError(f"No Anita color scenes found in: {args.zip_path}")

    if args.max_scenes is not None:
        scenes = scenes[: args.max_scenes]

    imported: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []
    cleanup_failures: list[dict[str, object]] = []

    for index, ((work, scene), infos) in enumerate(scenes, start=1):
        if len(infos) < args.min_frames:
            skipped.append(
                {
                    "work": work,
                    "scene": scene,
                    "reason": "too_few_frames",
                    "frame_count": len(infos),
                }
            )
            continue

        dest_name = build_dest_name(index, work, scene)
        dest_path = args.output_dir / dest_name
        if dest_path.exists():
            if not args.overwrite_existing:
                skipped.append(
                    {
                        "work": work,
                        "scene": scene,
                        "reason": "already_exists",
                        "output": str(dest_path.resolve()),
                    }
                )
                continue
            deleted = delete_file(dest_path)
            if not deleted:
                skipped.append(
                    {
                        "work": work,
                        "scene": scene,
                        "reason": "overwrite_delete_failed",
                        "output": str(dest_path.resolve()),
                    }
                )
                continue

        scene_dir = args.work_dir / f"{work}__{scene}"
        if scene_dir.exists():
            deleted = cleanup_dir(scene_dir)
            if not deleted:
                skipped.append(
                    {
                        "work": work,
                        "scene": scene,
                        "reason": "stale_temp_dir_delete_failed",
                        "temporary_dir": str(scene_dir.resolve()),
                    }
                )
                continue

        frame_paths = extract_scene_frames(args.zip_path, infos, scene_dir)
        try:
            run_ffmpeg(
                ffmpeg=args.ffmpeg,
                fps=args.fps,
                input_pattern=scene_dir / "%04d.png",
                output_path=dest_path,
            )
        except subprocess.CalledProcessError as exc:
            skipped.append(
                {
                    "work": work,
                    "scene": scene,
                    "reason": "ffmpeg_failed",
                    "returncode": exc.returncode,
                }
            )
            if dest_path.exists():
                dest_path.unlink()
        else:
            imported.append(
                {
                    "index": len(imported) + 1,
                    "work": work,
                    "scene": scene,
                    "frame_count": len(frame_paths),
                    "output": str(dest_path.resolve()),
                }
            )
        finally:
            if not args.keep_extracted and scene_dir.exists():
                deleted = cleanup_dir(scene_dir)
                if not deleted:
                    cleanup_failures.append(
                        {
                            "work": work,
                            "scene": scene,
                            "reason": "cleanup_failed",
                            "temporary_dir": str(scene_dir.resolve()),
                        }
                    )

    (args.log_dir / "anita_import_manifest.json").write_text(
        json.dumps(imported, indent=2),
        encoding="utf-8",
    )
    (args.log_dir / "anita_import_skipped.json").write_text(
        json.dumps(skipped, indent=2),
        encoding="utf-8",
    )
    (args.log_dir / "anita_import_cleanup_failures.json").write_text(
        json.dumps(cleanup_failures, indent=2),
        encoding="utf-8",
    )

    print(f"Imported clips: {len(imported)}")
    print(f"Skipped scenes: {len(skipped)}")
    print(f"Cleanup failures: {len(cleanup_failures)}")
    print(f"Manifest: {args.log_dir / 'anita_import_manifest.json'}")
    print(f"Skipped log: {args.log_dir / 'anita_import_skipped.json'}")
    print(f"Cleanup log: {args.log_dir / 'anita_import_cleanup_failures.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
