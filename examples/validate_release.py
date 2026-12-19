import csv
import hashlib
import json
import tempfile
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from geoleak.audit import run_audit
from geoleak.reporting import (
    build_audit_report,
    write_audit_reports,
    write_split_reports,
)
from geoleak.splitting import generate_spatial_splits


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = (
    ROOT / "results"
    / f"release_validation_{datetime.now():%Y%m%d_%H%M%S}"
)


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(
            f, "sha256"
        ).hexdigest()


def snapshot(directory):
    return {
        path.relative_to(directory).as_posix():
            file_hash(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def validate_case(
    name,
    directory,
    input_crs,
    metric_crs,
    proximity,
    block_size,
    expected_samples,
    expected_readable,
    expected_pairs,
):
    print(f"\nValidating {name}...")

    images = directory / "images"

    metadata = (
        directory / "metadata.csv"
        if input_crs is not None
        else directory / "metadata.geojson"
    )

    original_metadata = metadata.read_bytes()
    original_images = snapshot(images)

    audit_options = {
        "input_crs": input_crs,
        "metric_crs": metric_crs,
        "proximity_m": proximity,
        "max_distance": 4,
    }

    start = perf_counter()

    initial = run_audit(
        images,
        metadata,
        **audit_options,
    )

    initial_time = perf_counter() - start

    before = build_audit_report(initial)

    assert before["coverage"]["samples"] == expected_samples
    assert before["coverage"]["readable_paths"] == expected_readable

    for code, count in expected_pairs.items():
        observed = before["summary"][
            "cross_split_pairs"
        ].get(code, 0)

        assert observed == count, (
            f"{name}: {code}: "
            f"expected {count}, observed {observed}"
        )

    split_options = {
        "block_size_m": block_size,
        "ratios": (0.7, 0.15, 0.15),
        "seed": 42,
        "metric_crs": metric_crs,
        "proximity_m": proximity,
    }

    start = perf_counter()

    split = generate_spatial_splits(
        initial.dataset,
        initial.exact,
        **split_options,
    )

    split_time = perf_counter() - start

    repeated = generate_spatial_splits(
        initial.dataset,
        initial.exact,
        **split_options,
    )

    assert split.assignments == repeated.assignments

    output = OUTPUT / name

    write_audit_reports(
        initial,
        output / "initial",
    )

    write_split_reports(
        initial.dataset,
        split,
        output / "split",
    )

    proposed = (
        output / "split"
        / f"suggested_metadata{metadata.suffix}"
    )

    corrected = run_audit(
        images,
        proposed,
        **audit_options,
    )

    after = build_audit_report(corrected)

    assert after["coverage"]["samples"] == expected_samples
    assert after["coverage"]["readable_paths"] == expected_readable

    assert not any(
        after["summary"]["cross_split_pairs"].values()
    ), "Remaining cross-split findings"

    assert metadata.read_bytes() == original_metadata
    assert snapshot(images) == original_images

    write_audit_reports(
        corrected,
        output / "corrected",
    )

    result = {
        "samples": expected_samples,
        "readable_images": expected_readable,
        "initial_cross_split_pairs": (
            before["summary"]["cross_split_pairs"]
        ),
        "corrected_cross_split_pairs": (
            after["summary"]["cross_split_pairs"]
        ),
        "split_counts": split.counts,
        "audit_seconds": round(initial_time, 3),
        "split_seconds": round(split_time, 3),
        "deterministic_splits": True,
        "source_images_unchanged": True,
        "source_metadata_unchanged": True,
        "passed": True,
    }

    print(json.dumps(result, indent=2))

    return result


def validate_scale(rows=25, columns=40):
    print("\nRunning 1,000-image performance test...")

    rng = np.random.default_rng(42)

    with tempfile.TemporaryDirectory(
        prefix="geoleak_scale_"
    ) as directory:

        directory = Path(directory)
        images = directory / "images"
        images.mkdir()

        metadata = directory / "metadata.csv"

        with metadata.open(
            "w", newline="", encoding="utf-8"
        ) as f:

            writer = csv.writer(f)

            writer.writerow([
                "sample_id",
                "image_path",
                "split",
                "minx",
                "miny",
                "maxx",
                "maxy",
            ])

            for row in range(rows):
                for col in range(columns):
                    index = row * columns + col
                    filename = f"tile_{index:04d}.png"

                    image = rng.integers(
                        0,
                        256,
                        size=(64, 64, 3),
                        dtype=np.uint8,
                    )

                    Image.fromarray(image).save(
                        images / filename,
                        compress_level=1,
                    )

                    x = 300000 + col * 120
                    y = 3900000 + row * 120

                    split = (
                        "train"
                        if (row + col) % 2 == 0
                        else "test"
                    )

                    writer.writerow([
                        f"sample_{index:04d}",
                        filename,
                        split,
                        x,
                        y,
                        x + 100,
                        y + 100,
                    ])

        start = perf_counter()

        audit = run_audit(
            images,
            metadata,
            input_crs="EPSG:32652",
            proximity_m=100,
        )

        elapsed = perf_counter() - start

        report = build_audit_report(audit)

        sample_count = rows * columns

        expected_proximity = (
            rows * (columns - 1)
            + columns * (rows - 1)
        )

        assert report["coverage"]["samples"] == sample_count
        assert report["coverage"]["readable_paths"] == sample_count
        assert report["coverage"]["projected_footprints"] == sample_count

        assert report["summary"]["finding_counts"].get(
            "exact_duplicate", 0
        ) == 0

        assert report["summary"]["finding_counts"].get(
            "footprint_overlap", 0
        ) == 0

        observed_proximity = report["summary"][
            "cross_split_pairs"
        ].get("spatial_proximity", 0)

        assert observed_proximity == expected_proximity, (
            f"Expected {expected_proximity} proximity pairs, "
            f"observed {observed_proximity}"
        )

        start = perf_counter()

        write_audit_reports(
            audit,
            OUTPUT / "scale",
        )

        reporting_time = perf_counter() - start

    result = {
        "samples": sample_count,
        "image_size": [64, 64],
        "expected_proximity_pairs": expected_proximity,
        "detected_proximity_pairs": observed_proximity,
        "audit_seconds": round(elapsed, 3),
        "report_seconds": round(reporting_time, 3),
        "images_per_second": round(
            sample_count / max(elapsed, 1e-9),
            2,
        ),
        "passed": True,
    }

    print(json.dumps(result, indent=2))

    return result


def main():
    OUTPUT.mkdir(parents=True, exist_ok=False)

    synthetic = validate_case(
        name="synthetic",
        directory=ROOT / "data" / "geoleak_demo",
        input_crs="EPSG:32652",
        metric_crs=None,
        proximity=100,
        block_size=1000,
        expected_samples=11,
        expected_readable=9,
        expected_pairs={
            "exact_duplicate": 1,
            "near_duplicate": 2,
            "footprint_overlap": 5,
            "spatial_proximity": 3,
        },
    )

    spacenet = validate_case(
        name="spacenet7",
        directory=(
            ROOT / "data" / "processed" / "spacenet7_audit"
        ),
        input_crs=None,
        metric_crs="EPSG:6933",
        proximity=None,
        block_size=100000,
        expected_samples=42,
        expected_readable=42,
        expected_pairs={
            "exact_duplicate": 0,
            "near_duplicate": 9,
            "footprint_overlap": 21,
        },
    )

    scale = validate_scale()

    summary = {
        "synthetic": synthetic,
        "spacenet7": spacenet,
        "scale_test": scale,
        "passed": True,
    }

    path = OUTPUT / "validation.json"

    path.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )

    print("\nAll release validation checks passed.")
    print(f"Report: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
