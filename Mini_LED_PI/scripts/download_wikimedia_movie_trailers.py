from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from urllib.error import HTTPError
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "Mini_LED_PI movie dataset builder/1.0"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download movie trailers from a Wikimedia Commons category."
    )
    parser.add_argument(
        "--category",
        default="Category:Film_trailers_in_the_public_domain",
        help="Wikimedia Commons category title. Default: Category:Film_trailers_in_the_public_domain",
    )
    parser.add_argument(
        "--download-dir",
        type=Path,
        required=True,
        help="Directory to store downloaded originals.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory to store imported training files.",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        required=True,
        help="Directory to store download manifests.",
    )
    parser.add_argument(
        "--prefix",
        default="movie_wikimedia",
        help="Filename prefix for imported files. Default: movie_wikimedia",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of files to download.",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=0.3,
        help="Pause between downloads to be polite. Default: 0.3",
    )
    parser.add_argument(
        "--overwrite-existing",
        action="store_true",
        help="Overwrite existing imported files with the same destination name.",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=6,
        help="Maximum retries for transient download/API errors. Default: 6",
    )
    return parser.parse_args()


def fetch_json(url: str, max_retries: int) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            request = Request(
                url,
                headers={"User-Agent": USER_AGENT},
            )
            with urlopen(request) as response:
                return json.load(response)
        except HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == max_retries - 1:
                raise
            retry_after = exc.headers.get("Retry-After")
            wait_seconds = float(retry_after) if retry_after else min(60.0, 2.0 * (attempt + 1))
            time.sleep(wait_seconds)
    assert last_error is not None
    raise last_error


def api_get(params: dict[str, Any], max_retries: int) -> dict[str, Any]:
    query = urlencode(params)
    return fetch_json(f"{COMMONS_API}?{query}", max_retries=max_retries)


def collect_category_files(category: str, max_retries: int) -> list[str]:
    titles: list[str] = []
    cmcontinue: str | None = None
    while True:
        params: dict[str, Any] = {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category,
            "cmtype": "file",
            "cmlimit": "500",
            "format": "json",
        }
        if cmcontinue:
            params["cmcontinue"] = cmcontinue
        payload = api_get(params, max_retries=max_retries)
        members = payload.get("query", {}).get("categorymembers", [])
        titles.extend(item["title"] for item in members)
        cmcontinue = payload.get("continue", {}).get("cmcontinue")
        if not cmcontinue:
            break
    return titles


def collect_file_urls(titles: list[str], max_retries: int) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for start in range(0, len(titles), 50):
        chunk = titles[start : start + 50]
        payload = api_get(
            {
                "action": "query",
                "prop": "imageinfo",
                "iiprop": "url",
                "titles": "|".join(chunk),
                "format": "json",
            },
            max_retries=max_retries,
        )
        pages = payload.get("query", {}).get("pages", {})
        for page in pages.values():
            title = page.get("title")
            info = page.get("imageinfo", [])
            if title and info:
                mapping[title] = info[0]["url"]
    return mapping


def safe_slug(name: str) -> str:
    name = name.replace("File:", "")
    name = re.sub(r"\.[A-Za-z0-9]+$", "", name)
    name = name.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    return name.strip("_")


def download_file(url: str, destination: Path, max_retries: int) -> None:
    temp_path = destination.with_suffix(destination.suffix + ".part")
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            request = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(request) as response, temp_path.open("wb") as f:
                shutil.copyfileobj(response, f)
            temp_path.replace(destination)
            return
        except HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == max_retries - 1:
                if temp_path.exists():
                    temp_path.unlink(missing_ok=True)
                raise
            retry_after = exc.headers.get("Retry-After")
            wait_seconds = float(retry_after) if retry_after else min(60.0, 2.0 * (attempt + 1))
            time.sleep(wait_seconds)
        except Exception as exc:
            last_error = exc
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            if attempt == max_retries - 1:
                raise
            time.sleep(min(10.0, 2.0 * (attempt + 1)))
    assert last_error is not None
    raise last_error


def main() -> int:
    args = parse_args()
    args.download_dir.mkdir(parents=True, exist_ok=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.log_dir.mkdir(parents=True, exist_ok=True)

    titles = collect_category_files(args.category, max_retries=args.max_retries)
    if args.limit is not None:
        titles = titles[: args.limit]
    if not titles:
        raise RuntimeError(f"No files found in category: {args.category}")

    urls = collect_file_urls(titles, max_retries=args.max_retries)
    manifest: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for index, title in enumerate(titles, start=1):
        url = urls.get(title)
        if not url:
            skipped.append({"title": title, "reason": "missing_url"})
            continue

        extension = Path(url).suffix or ".webm"
        slug = safe_slug(title)
        source_path = args.download_dir / f"{slug}{extension}"
        if not source_path.exists():
            download_file(url, source_path, max_retries=args.max_retries)
            time.sleep(args.sleep_seconds)

        dest_name = f"{args.prefix}_{index:03d}_{slug}{extension}"
        dest_path = args.output_dir / dest_name
        if dest_path.exists() and not args.overwrite_existing:
            skipped.append(
                {
                    "title": title,
                    "reason": "already_exists",
                    "output": str(dest_path.resolve()),
                }
            )
            continue
        if dest_path.exists():
            dest_path.unlink()

        shutil.copy2(source_path, dest_path)
        manifest.append(
            {
                "index": index,
                "title": title,
                "url": url,
                "downloaded": str(source_path.resolve()),
                "output": str(dest_path.resolve()),
                "size": dest_path.stat().st_size,
            }
        )

    manifest_path = args.log_dir / "movie_wikimedia_import_manifest.json"
    skipped_path = args.log_dir / "movie_wikimedia_import_skipped.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    skipped_path.write_text(json.dumps(skipped, indent=2), encoding="utf-8")

    print(f"Imported files: {len(manifest)}")
    print(f"Skipped files: {len(skipped)}")
    print(f"Manifest: {manifest_path}")
    print(f"Skipped log: {skipped_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - CLI safety net
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
