#!/usr/bin/env python3
"""Batch-download and upscale images while preserving their aspect ratio."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, ImageOps


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Text/CSV file containing one image URL per line")
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--scale", type=float, default=2.0, help="Enlargement multiplier")
    parser.add_argument("--width", type=int, help="Target width; height is calculated automatically")
    parser.add_argument("--height", type=int, help="Target height; width is calculated automatically")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--quality", type=int, default=95, choices=range(1, 101))
    parser.add_argument("--base-url", help="Public URL corresponding to the output directory")
    return parser.parse_args()


def read_urls(path: Path) -> list[str]:
    urls: list[str] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for row in csv.reader(handle):
            if not row:
                continue
            value = row[0].strip()
            if value.startswith(("http://", "https://")):
                urls.append(value)
    return urls


def output_name(url: str, content_type: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        suffix = ".png" if "png" in content_type else ".jpg"
    digest = hashlib.sha256(url.encode()).hexdigest()[:16]
    return f"{digest}{suffix}"


def target_size(image: Image.Image, args: argparse.Namespace) -> tuple[int, int]:
    width, height = image.size
    if args.width and args.height:
        factor = min(args.width / width, args.height / height)
    elif args.width:
        factor = args.width / width
    elif args.height:
        factor = args.height / height
    else:
        factor = args.scale
    if factor <= 0:
        raise ValueError("Target dimensions and scale must be positive")
    return max(1, round(width * factor)), max(1, round(height * factor))


def process(url: str, args: argparse.Namespace) -> dict[str, str]:
    try:
        response = requests.get(url, timeout=45, headers={"User-Agent": "ImageUpscaler/1.0"})
        response.raise_for_status()
        if not response.headers.get("content-type", "").startswith("image/"):
            raise ValueError("URL did not return an image")

        with Image.open(io.BytesIO(response.content)) as opened:
            image = ImageOps.exif_transpose(opened)
            original = f"{image.width}x{image.height}"
            resized = image.resize(target_size(image, args), Image.Resampling.LANCZOS)
            name = output_name(url, response.headers.get("content-type", ""))
            destination = args.output / name

            suffix = destination.suffix.lower()
            save_args: dict[str, object] = {}
            if suffix in {".jpg", ".jpeg"}:
                if resized.mode not in {"RGB", "L"}:
                    background = Image.new("RGB", resized.size, "white")
                    if "A" in resized.getbands():
                        background.paste(resized, mask=resized.getchannel("A"))
                    else:
                        background.paste(resized)
                    resized = background
                save_args = {"quality": args.quality, "subsampling": 0, "optimize": True}
            elif suffix == ".webp":
                save_args = {"quality": args.quality, "method": 6}
            resized.save(destination, **save_args)

        result_url = f"{args.base_url.rstrip('/')}/{name}" if args.base_url else str(destination.resolve())
        return {"source_url": url, "result_url": result_url, "original_size": original,
                "result_size": f"{resized.width}x{resized.height}", "status": "ok"}
    except Exception as exc:
        return {"source_url": url, "result_url": "", "original_size": "", "result_size": "",
                "status": f"error: {exc}"}


def main() -> int:
    args = parse_args()
    if args.scale <= 0 or args.workers <= 0:
        print("--scale and --workers must be positive", file=sys.stderr)
        return 2
    urls = read_urls(args.input)
    if not urls:
        print("No image URLs found", file=sys.stderr)
        return 2

    args.output.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        jobs = {executor.submit(process, url, args): url for url in urls}
        for index, job in enumerate(as_completed(jobs), 1):
            row = job.result()
            rows.append(row)
            print(f"[{index}/{len(urls)}] {row['status']} — {jobs[job]}")

    report = args.output / "results.csv"
    with report.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_url", "result_url", "original_size", "result_size", "status"])
        writer.writeheader()
        writer.writerows(rows)
    failures = sum(row["status"] != "ok" for row in rows)
    print(f"Done: {len(rows) - failures} succeeded, {failures} failed. Report: {report}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
