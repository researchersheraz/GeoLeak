import csv
import json
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path, PurePosixPath, PureWindowsPath

from pyproj import CRS
from shapely.errors import ShapelyError
from shapely.geometry import box, shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from geoleak.models import Dataset, Finding, Sample


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
BOUND_FIELDS = ("minx", "miny", "maxx", "maxy")
REQUIRED_FIELDS = {"sample_id", "image_path", "split"}

WGS84 = CRS.from_epsg(4326)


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
        raise ValueError(
            "Image path must be relative to the image directory"
        )

    relative = Path(*path.parts)

    if relative.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image extension")

    if not (root / relative).resolve().is_relative_to(root):
        raise ValueError(
            "Image path points outside the image directory"
        )

    return relative


def parse_bounds(
    values: list[str],
    wgs84: bool,
) -> BaseGeometry | None:

    if not any(values):
        return None

    if not all(values):
        raise ValueError("Incomplete bounding box")

    minx, miny, maxx, maxy = map(float, values)

    if not all(
        math.isfinite(v) for v in (minx, miny, maxx, maxy)
    ):
        raise ValueError("Bounding box contains non-finite coordinates")

    if minx >= maxx or miny >= maxy:
        raise ValueError("Bounding box has invalid dimensions")

    if wgs84:
        if not (-180 <= minx < maxx <= 180):
            raise ValueError("Longitude is outside the valid range")

        if not (-90 <= miny < maxy <= 90):
            raise ValueError("Latitude is outside the valid range")

        if maxx - minx > 180:
            raise ValueError(
                "Bounding boxes spanning over 180 degrees "
                "are not supported"
            )

    return box(minx, miny, maxx, maxy)


def parse_geometry(value: object) -> BaseGeometry | None:
    if value is None:
        return None

    if not isinstance(value, dict):
        raise ValueError("Geometry must be an object")

    geometry_type = value.get("type")
    coordinates = value.get("coordinates")

    if geometry_type == "Polygon":
        polygons = [coordinates]

    elif geometry_type == "MultiPolygon":
        polygons = coordinates

    else:
        raise ValueError(
            "Only Polygon and MultiPolygon footprints are supported"
        )

    if not isinstance(polygons, list) or not polygons:
        raise ValueError("Geometry contains no polygons")

    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("Polygon contains no rings")

        for ring in polygon:
            if not isinstance(ring, list) or len(ring) < 4:
                raise ValueError(
                    "Polygon ring requires at least four positions"
                )

            if ring[0] != ring[-1]:
                raise ValueError("Polygon ring is not closed")

            for position in ring:
                if (
                    not isinstance(position, list)
                    or len(position) != 2
                ):
                    raise ValueError(
                        "Only two-dimensional coordinates are supported"
                    )

                if not all(
                    isinstance(v, (int, float))
                    and not isinstance(v, bool)
                    and math.isfinite(v)
                    for v in position
                ):
                    raise ValueError("Invalid coordinate value")

                lon, lat = position

                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    raise ValueError(
                        "Coordinate is outside the WGS84 range"
                    )

            if any(
                abs(a[0] - b[0]) > 180
                for a, b in zip(ring, ring[1:])
            ):
                raise ValueError(
                    "Unsplit antimeridian-crossing geometry "
                    "is not supported"
                )

    geometry = shape(value)

    if geometry.is_empty:
        raise ValueError("Geometry is empty")

    if not geometry.is_valid:
        raise ValueError(explain_validity(geometry))

    if geometry.area <= 0:
        raise ValueError("Geometry has no area")

    return geometry


def parse_sample(
    properties: dict,
    root: Path,
    seen_ids: set[str],
    findings: list[Finding],
    location: dict,
) -> Sample | None:

    raw_id = properties.get("sample_id")

    if (
        not isinstance(raw_id, (str, int))
        or isinstance(raw_id, bool)
        or not str(raw_id).strip()
    ):
        findings.append(Finding(
            "missing_sample_id",
            "Metadata record has no valid sample ID",
            details=location,
        ))
        return None

    sample_id = str(raw_id).strip()

    if sample_id in seen_ids:
        findings.append(Finding(
            "duplicate_sample_id",
            "Sample ID is not unique",
            (sample_id,),
            location,
        ))
        return None

    try:
        raw_path = properties.get("image_path")

        if not isinstance(raw_path, str):
            raise ValueError("Image path must be a string")

        image_path = relative_image_path(raw_path, root)

    except (ValueError, OSError, RuntimeError) as exc:
        findings.append(Finding(
            "invalid_image_path",
            str(exc),
            (sample_id,),
            location,
        ))
        return None

    raw_split = properties.get("split")

    split = (
        raw_split.strip().lower()
        if isinstance(raw_split, str)
        else None
    )

    split = split or None

    if split == "validation":
        split = "val"

    if split is None:
        findings.append(Finding(
            "missing_split",
            "No valid dataset split assigned",
            (sample_id,),
            location,
        ))

    seen_ids.add(sample_id)

    return Sample(
        sample_id=sample_id,
        image_path=image_path,
        split=split,
    )


def attach_footprint(
    sample: Sample,
    parser: Callable[[], BaseGeometry | None],
    findings: list[Finding],
    location: dict,
) -> Sample:

    try:
        footprint = parser()

    except (ValueError, TypeError, OverflowError, ShapelyError) as exc:
        findings.append(Finding(
            "invalid_footprint",
            str(exc),
            (sample.sample_id,),
            location,
        ))
        return sample

    if footprint is None:
        findings.append(Finding(
            "missing_footprint",
            "Geographic footprint is missing",
            (sample.sample_id,),
            location,
        ))

    return replace(sample, footprint=footprint)


def read_csv_metadata(
    path: Path,
    root: Path,
    crs: CRS | None,
) -> tuple[list[Sample], list[Finding]]:

    samples = []
    findings = []
    seen_ids = set()

    wgs84 = (
        crs is not None
        and crs.equals(WGS84, ignore_axis_order=True)
    )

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
            raise ValueError(
                "CSV requires all four bounding box columns"
            )

        for row in reader:
            location = {"row": reader.line_num}

            if None in row:
                findings.append(Finding(
                    "invalid_metadata_row",
                    "Unexpected additional CSV fields",
                    details=location,
                ))
                continue

            sample = parse_sample(
                row, root, seen_ids, findings, location
            )

            if sample is None:
                continue

            if bounds_present:
                values = [
                    (row.get(field) or "").strip()
                    for field in BOUND_FIELDS
                ]

                sample = attach_footprint(
                    sample,
                    lambda: parse_bounds(values, wgs84),
                    findings,
                    location,
                )

            samples.append(sample)

    return samples, findings


def read_geojson_metadata(
    path: Path,
    root: Path,
) -> tuple[list[Sample], list[Finding]]:

    with path.open(encoding="utf-8-sig") as f:
        document = json.load(f)

    if (
        not isinstance(document, dict)
        or document.get("type") != "FeatureCollection"
        or not isinstance(document.get("features"), list)
    ):
        raise ValueError(
            "GeoJSON metadata must be a FeatureCollection"
        )

    if "crs" in document:
        raise ValueError(
            "Legacy GeoJSON CRS declarations are not supported. "
            "Use WGS84 coordinates."
        )

    samples = []
    findings = []
    seen_ids = set()

    for index, feature in enumerate(document["features"], start=1):
        location = {"feature": index}

        if (
            not isinstance(feature, dict)
            or feature.get("type") != "Feature"
            or not isinstance(feature.get("properties"), dict)
        ):
            findings.append(Finding(
                "invalid_metadata_row",
                "Invalid GeoJSON feature or properties",
                details=location,
            ))
            continue

        sample = parse_sample(
            feature["properties"],
            root,
            seen_ids,
            findings,
            location,
        )

        if sample is None:
            continue

        sample = attach_footprint(
            sample,
            lambda: parse_geometry(feature.get("geometry")),
            findings,
            location,
        )

        samples.append(sample)

    return samples, findings


def load_dataset(
    images: str | Path,
    metadata: str | Path | None = None,
    *,
    input_crs: str | None = None,
) -> Dataset:

    root = Path(images).resolve()

    if not root.is_dir():
        raise NotADirectoryError(
            f"Image directory not found: {root}"
        )

    discovered = discover_images(root)
    crs = CRS.from_user_input(input_crs) if input_crs else None

    if metadata is None:
        return Dataset(
            image_root=root,
            samples=tuple(
                Sample(path.as_posix(), path)
                for path in discovered
            ),
            crs=crs,
            findings=(
                Finding(
                    "metadata_not_provided",
                    "Dataset loaded without metadata",
                ),
            ),
        )

    metadata_path = Path(metadata).resolve()
    extension = metadata_path.suffix.lower()

    if extension == ".csv":
        samples, findings = read_csv_metadata(
            metadata_path, root, crs
        )

    elif extension in {".geojson", ".json"}:
        if (
            crs is not None
            and not crs.equals(WGS84, ignore_axis_order=True)
        ):
            raise ValueError(
                "GeoJSON coordinates must use WGS84"
            )

        crs = WGS84

        samples, findings = read_geojson_metadata(
            metadata_path, root
        )

    else:
        raise ValueError(
            "Metadata must be a CSV or GeoJSON file"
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

        samples.append(Sample(sample_id, path))

        findings.append(Finding(
            "missing_metadata",
            "Image has no corresponding metadata record",
            (sample_id,),
            {"image_path": path.as_posix()},
        ))

    if crs is None and any(
        sample.footprint is not None for sample in samples
    ):
        findings.append(Finding(
            "missing_crs",
            "Footprints are present but no CRS was specified",
        ))

    return Dataset(
        image_root=root,
        samples=tuple(samples),
        metadata_path=metadata_path,
        crs=crs,
        findings=tuple(findings),
    )
