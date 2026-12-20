from dataclasses import dataclass
from math import isclose, isfinite
from pathlib import Path

from geoleak.audit import run_audit
from geoleak.checks.duplicates import check_exact_duplicates
from geoleak.checks.integrity import check_integrity
from geoleak.checks.perceptual import validate_tiff_options
from geoleak.dataset import load_dataset
from geoleak.demo import generate_demo_dataset
from geoleak.reporting import write_audit_reports, write_split_reports
from geoleak.splitting import generate_spatial_splits


@dataclass(frozen=True)
class TaskOptions:
    images: Path
    metadata: Path | None
    output: Path
    input_crs: str | None = None
    metric_crs: str | None = None
    proximity_m: float | None = 100.0
    max_distance: int = 4
    block_size_m: float = 1000.0
    ratios: tuple[float, float, float] = (0.7, 0.15, 0.15)
    seed: int = 42
    rgb_bands: tuple[int, int, int] | None = None
    value_range: tuple[float, float] | None = None


@dataclass(frozen=True)
class TaskResult:
    message: str
    output: Path
    report: Path | None = None
    images: Path | None = None
    metadata: Path | None = None


def parse_options(values, *, splitting=False):
    images_value = values.get("images", "").strip()
    output_value = values.get("output", "").strip()
    metadata_value = values.get("metadata", "").strip()

    if not images_value:
        raise ValueError("Select an image folder.")

    if not output_value:
        raise ValueError("Select an output directory.")

    images = Path(images_value).expanduser().resolve()
    output = Path(output_value).expanduser().resolve()

    metadata = (
        Path(metadata_value).expanduser().resolve()
        if metadata_value else None
    )

    if not images.is_dir():
        raise ValueError("The image folder does not exist.")

    if metadata is not None and not metadata.is_file():
        raise ValueError("The metadata file does not exist.")

    if output.is_relative_to(images):
        raise ValueError(
            "The output directory must be outside the image folder."
        )

    if output.exists() and not output.is_dir():
        raise ValueError("The output path is not a directory.")

    raw_proximity = values.get("proximity_m", "100").strip()
    proximity = float(raw_proximity) if raw_proximity else None

    if proximity is not None and (
        not isfinite(proximity) or proximity < 0
    ):
        raise ValueError("Proximity must be a non-negative number.")

    distance = 4
    block_size = 1000.0
    ratios = (0.7, 0.15, 0.15)
    seed = 42
    rgb_bands = None
    value_range = None

    if splitting:
        block_size = float(values.get("block_size_m", "1000"))

        if not isfinite(block_size) or block_size <= 0:
            raise ValueError("Block size must be greater than zero.")

        ratios = tuple(
            float(value)
            for value in values.get("ratios", "0.7 0.15 0.15")
            .replace(",", " ")
            .split()
        )

        if (
            len(ratios) != 3
            or any(not isfinite(r) or r < 0 for r in ratios)
            or not isclose(sum(ratios), 1.0, abs_tol=1e-9)
        ):
            raise ValueError(
                "Enter three non-negative split ratios that sum to 1."
            )

        seed = int(values.get("seed", "42"))

    else:
        distance = int(values.get("max_distance", "4"))

        if not 0 <= distance <= 63:
            raise ValueError(
                "Perceptual hash distance must be between 0 and 63."
            )

        raw_bands = values.get("rgb_bands", "").strip()
        raw_range = values.get("value_range", "").strip()

        try:
            if raw_bands:
                rgb_bands = tuple(
                    int(value)
                    for value in raw_bands.replace(",", " ").split()
                )

            if raw_range:
                value_range = tuple(
                    float(value)
                    for value in raw_range.replace(",", " ").split()
                )

        except ValueError as exc:
            raise ValueError(
                "Enter RGB bands as 4, 3, 2 and a "
                "value range as 0, 3000, for example."
            ) from exc

        validate_tiff_options(rgb_bands, value_range)

    return TaskOptions(
        images=images,
        metadata=metadata,
        output=output,
        input_crs=values.get("input_crs", "").strip() or None,
        metric_crs=values.get("metric_crs", "").strip() or None,
        proximity_m=proximity,
        max_distance=distance,
        rgb_bands=rgb_bands,
        value_range=value_range,
        block_size_m=block_size,
        ratios=ratios,
        seed=seed,
    )


def run_audit_task(options):
    result = run_audit(
        images=options.images,
        metadata=options.metadata,
        input_crs=options.input_crs,
        metric_crs=options.metric_crs,
        proximity_m=options.proximity_m,
        max_distance=options.max_distance,
        rgb_bands=options.rgb_bands,
        value_range=options.value_range,
    )

    write_audit_reports(result, options.output)

    return TaskResult(
        message=(
            f"Audit completed: {len(result.dataset.samples)} samples, "
            f"{len(result.findings)} findings."
        ),
        output=options.output,
        report=options.output / "audit.html",
    )


def run_split_task(options):
    dataset = load_dataset(
        options.images,
        options.metadata,
        input_crs=options.input_crs,
    )

    integrity = check_integrity(dataset)

    exact = check_exact_duplicates(
        dataset,
        integrity.readable_paths,
    )

    result = generate_spatial_splits(
        dataset,
        exact,
        block_size_m=options.block_size_m,
        ratios=options.ratios,
        seed=options.seed,
        metric_crs=options.metric_crs,
        proximity_m=options.proximity_m,
    )

    write_split_reports(dataset, result, options.output)

    counts = ", ".join(
        f"{name}: {count}"
        for name, count in result.counts.items()
    )

    return TaskResult(
        message=f"Suggested splits created. {counts}.",
        output=options.output,
    )


def run_demo_task(output):
    output = Path(output).expanduser().resolve()

    images, metadata = generate_demo_dataset(output)

    return TaskResult(
        message="Demo dataset created and ready to audit.",
        output=output,
        images=images,
        metadata=metadata,
    )
