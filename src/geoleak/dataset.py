import csv
import math
from pathlib import Path, PurePosixPath, PureWindowsPath

from pyproj import CRS
from shapely.geometry import box

from geoleak.models import Dataset, Finding, Sample


IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".tif", ".tiff"
}

BOUND_FIELDS = ("minx", "miny", "maxx", "maxy")
REQUIRED_FIELDS = {"sample_id", "image_path", "split"}


def discover_images(root: Path) -> list[Path]:
    return sorted(
        (
            path.relative_to(root)
            for path in root.rglob("*")
            if path.suffix.lower() in IMAGE_EXTENSIONS
            and path.is_file()
            and path.resolve().is_relative_to(root)
        ),
        key=lambda path: path.as_posix(),
    )


def relative_image_path(value: str, root: Path) -> Path:
    value = value.strip().replace("\\", "/")
    path = PurePosixPath(value)

    if (
        not value
        or not path.name
        or path.is_absolute()
        or PureWindowsPath(value).drive
        or ".." in path.parts
    ):
        raise ValueError("Image path must be relative to the image directory")

    relative = Path(*path.parts)

    if relative.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image extension")

    if not (root / relative).resolve().is_relative_to(root):
        raise ValueError("Image path points outside the image directory")

    return relative


def parse_bounds(values: list[str], wgs84: bool):
    if not any(values):
        return None

    if not all(values):
        raise ValueError("Incomplete bounding box")

    minx, miny, maxx, maxy = map(float, values)

    if not all(math.isfinite(v) for v in (minx, miny, maxx, maxy)):
        raise ValueError("Bounding box contains non-finite coordinates")

    if minx >= maxx or miny >= maxy:
        raise ValueError("Bounding box has invalid dimensions")

    if wgs84:
        if not (-180 <= minx < maxx <= 180):
            raise ValueError("Longitude is outside the valid range")

        if not (-90 <= miny < maxy <= 90):
            raise ValueError("Latitude is outside the valid range")

    return box(minx, miny, maxx, maxy)


def read_csv_metadata(
    path: Path,
    root: Path,
    crs: CRS | None,
) -> tuple[list[Sample], list[Finding]]:

    samples = []
    findings = []
    seen_ids = set()

    wgs84 = crs is not None and crs.to_epsg() == 4326

    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, strict=True)
        headers = reader.fieldnames or []

        missing = REQUIRED_FIELDS.difference(headers)

        if missing:
            raise ValueError(
                "Missing CSV columns: " + ", ".join(sorted(missing))
            )

        if len(headers) != len(set(headers)):
            raise ValueError("CSV contains duplicate column names")

        bounds_present = set(BOUND_FIELDS).intersection(headers)

        if bounds_present and len(bounds_present) != len(BOUND_FIELDS):
            raise ValueError("CSV requires all four bounding box columns")

        for row in reader:
            line = reader.line_num

            if None in row:
                findings.append(Finding(
                    code="invalid_metadata_row",
                    message="Unexpected additional CSV fields",
                    details={"row": line},
                ))
                continue

            sample_id = (row.get("sample_id") or "").strip()

            if not sample_id:
                findings.append(Finding(
                    code="missing_sample_id",
                    message="Metadata row has no sample ID",
                    details={"row": line},
                ))
                continue

            if sample_id in seen_ids:
                findings.append(Finding(
                    code="duplicate_sample_id",
                    message="Sample ID is not unique",
                    sample_ids=(sample_id,),
                    details={"row": line},
                ))
                continue

            try:
                image_path = relative_image_path(
                    row.get("image_path") or "",
                    root,
                )
            except (ValueError, OSError, RuntimeError) as exc:
                findings.append(Finding(
                    code="invalid_image_path",
                    message=str(exc),
                    sample_ids=(sample_id,),
                    details={"row": line},
                ))
                continue

            split = (row.get("split") or "").strip().lower() or None

            if split == "validation":
                split = "val"

            if split is None:
                findings.append(Finding(
                    code="missing_split",
                    message="No dataset split assigned",
                    sample_ids=(sample_id,),
                ))

            footprint = None

            if bounds_present:
                values = [
                    (row.get(field) or "").strip()
                    for field in BOUND_FIELDS
                ]

                try:
                    footprint = parse_bounds(values, wgs84)

                except ValueError as exc:
                    findings.append(Finding(
                        code="invalid_footprint",
                        message=str(exc),
                        sample_ids=(sample_id,),
                        details={"row": line},
                    ))

                else:
                    if footprint is None:
                        findings.append(Finding(
                            code="missing_footprint",
                            message="Geographic footprint is missing",
                            sample_ids=(sample_id,),
                        ))

            samples.append(Sample(
                sample_id=sample_id,
                image_path=image_path,
                split=split,
                footprint=footprint,
            ))

            seen_ids.add(sample_id)

    return samples, findings


def load_dataset(
    images: str | Path,
    metadata: str | Path | None = None,
    *,
    input_crs: str | None = None,
) -> Dataset:

    root = Path(images).resolve()

    if not root.is_dir():
        raise NotADirectoryError(f"Image directory not found: {root}")

    discovered = discover_images(root)
    crs = CRS.from_user_input(input_crs) if input_crs else None

    if metadata is None:
        return Dataset(
            image_root=root,
            samples=tuple(
                Sample(
                    sample_id=path.as_posix(),
                    image_path=path,
                )
                for path in discovered
            ),
            crs=crs,
            findings=(
                Finding(
                    code="metadata_not_provided",
                    message="Dataset loaded without metadata",
                ),
            ),
        )

    metadata_path = Path(metadata).resolve()

    if metadata_path.suffix.lower() != ".csv":
        raise ValueError("Only CSV metadata is supported at this stage")

    samples, findings = read_csv_metadata(
        metadata_path, root, crs
    )

    registered = {sample.image_path for sample in samples}
    seen_ids = {sample.sample_id for sample in samples}

    for path in discovered:
        if path in registered:
            continue

        sample_id = f"unlisted:{path.as_posix()}"

        while sample_id in seen_ids:
            sample_id += "#"

        seen_ids.add(sample_id)

        samples.append(Sample(
            sample_id=sample_id,
            image_path=path,
        ))

        findings.append(Finding(
            code="missing_metadata",
            message="Image has no corresponding metadata record",
            sample_ids=(sample_id,),
            details={"image_path": path.as_posix()},
        ))

    if crs is None and any(
        sample.footprint is not None for sample in samples
    ):
        findings.append(Finding(
            code="missing_crs",
            message="Footprints are present but no CRS was specified",
        ))

    return Dataset(
        image_root=root,
        samples=tuple(samples),
        metadata_path=metadata_path,
        crs=crs,
        findings=tuple(findings),
    )
