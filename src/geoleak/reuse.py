import argparse
import json
import sys
from dataclasses import asdict
from math import isfinite
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import ColorInterp

from geoleak.checks.reuse import (
    DEFAULT_THRESHOLD,
    MIN_OVERLAP,
    PATCH,
    find_reuse,
)


MAX_SIDE = 4096


def read_rgb(path):
    path = Path(path)

    if path.suffix.lower() in {".tif", ".tiff"}:
        with rasterio.open(path) as src:
            if max(src.width, src.height) > MAX_SIDE:
                raise ValueError("Image exceeds size limit.")

            if src.count == 1:
                indexes = [1]

            elif (
                src.count in (3, 4)
                and src.colorinterp[:3] == (
                    ColorInterp.red,
                    ColorInterp.green,
                    ColorInterp.blue,
                )
            ):
                indexes = [1, 2, 3]

                if src.count == 4:
                    if src.colorinterp[3] != ColorInterp.alpha:
                        raise ValueError(
                            "Unsupported fourth raster band."
                        )

                    if not np.all(src.read(4) == 255):
                        raise ValueError(
                            "Transparent pixels are unsupported."
                        )
            else:
                raise ValueError(
                    "Expected grayscale or RGB TIFF imagery."
                )

            if any(
                src.dtypes[i - 1] != "uint8"
                for i in indexes
            ):
                raise ValueError("Only uint8 rasters are supported.")

            if not np.all(src.read_masks(indexes) == 255):
                raise ValueError(
                    "Images with invalid pixels are unsupported."
                )

            data = src.read(indexes)

        if len(indexes) == 1:
            data = np.repeat(data, 3, axis=0)

        return np.ascontiguousarray(
            np.moveaxis(data, 0, -1)
        )

    with Image.open(path) as image:
        if image.format not in {"PNG", "JPEG"}:
            raise ValueError("Expected PNG, JPEG or TIFF.")

        if max(image.size) > MAX_SIDE:
            raise ValueError("Image exceeds size limit.")

        if image.mode not in {"L", "RGB", "RGBA"}:
            raise ValueError("Unsupported image mode.")

        if "transparency" in image.info:
            raise ValueError(
                "Transparent pixels are unsupported."
            )

        if image.mode == "RGBA":
            if image.getchannel("A").getextrema() != (255, 255):
                raise ValueError(
                    "Transparent pixels are unsupported."
                )

        return np.asarray(image.convert("RGB")).copy()


def verify_pair(
    first,
    second,
    *,
    threshold=DEFAULT_THRESHOLD,
    resize=False,
):
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            'Install optional dependencies: pip install "geoleak[reuse]"'
        ) from exc

    if not isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError("Threshold must be in (0, 1].")

    a = read_rgb(first)
    b = read_rgb(second)

    if a.shape != b.shape:
        raise ValueError(
            "Both images must have the same dimensions."
        )

    height, width = a.shape[:2]

    if height != width:
        raise ValueError("Only square images are supported.")

    resized = height != PATCH

    if resized:
        if not resize or height < PATCH:
            raise ValueError(
                "Expected 128x128 images. Larger square images "
                "require explicit --resize."
            )

        a = cv2.resize(
            a,
            (PATCH, PATCH),
            interpolation=cv2.INTER_AREA,
        )

        b = cv2.resize(
            b,
            (PATCH, PATCH),
            interpolation=cv2.INTER_AREA,
        )

    match = find_reuse(a, b)

    if match is None:
        status = "no_valid_overlap"
    elif match.score >= threshold:
        status = "potential_reuse"
    else:
        status = "below_threshold"

    return {
        "method": "overlap_normalized_ncc_d4",
        "image_a": Path(first).name,
        "image_b": Path(second).name,
        "original_size": [height, width],
        "analysis_size": PATCH,
        "resized": resized,
        "threshold": threshold,
        "minimum_overlap": MIN_OVERLAP,
        "status": status,
        "match": asdict(match) if match else None,
        "evidence": "potential",
        "calibration": (
            "Threshold calibrated on 128x128 SpaceNet 7 patches. "
            "Not validated universally."
        ),
        "limitation": (
            "Resized image scores are exploratory."
            if resized else
            "Correlation does not establish shared source identity."
        ),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify potential image reuse between two images."
    )

    parser.add_argument("image_a", type=Path)
    parser.add_argument("image_b", type=Path)

    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
    )

    parser.add_argument(
        "--resize",
        action="store_true",
        help="Downsample larger square images to 128x128.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        help="Write results to a new JSON file.",
    )

    args = parser.parse_args(argv)

    try:
        report = verify_pair(
            args.image_a,
            args.image_b,
            threshold=args.threshold,
            resize=args.resize,
        )

        content = json.dumps(
            report,
            indent=2,
            allow_nan=False,
        )

        if args.output is not None:
            with args.output.open(
                "x", encoding="utf-8"
            ) as f:
                f.write(content + "\n")

        print(content)

    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
