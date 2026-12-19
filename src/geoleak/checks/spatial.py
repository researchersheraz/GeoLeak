import math
from collections.abc import Collection, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from pyproj import CRS, Transformer
from pyproj.exceptions import ProjError
from shapely import get_coordinates, transform
from shapely.errors import ShapelyError
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from geoleak.models import Dataset, Finding


WGS84 = CRS.from_epsg(4326)
DEFAULT_PROXIMITY_M = 100.0


@dataclass(frozen=True, slots=True)
class SpatialResult:
    crs: CRS | None
    footprints: dict[str, BaseGeometry]
    findings: tuple[Finding, ...]


def is_metre_projection(crs: CRS) -> bool:
    axes = crs.axis_info

    return (
        crs.is_projected
        and len(axes) >= 2
        and all(
            axis.unit_conversion_factor is not None
            and math.isclose(
                axis.unit_conversion_factor,
                1.0,
                rel_tol=0,
                abs_tol=1e-12,
            )
            for axis in axes[:2]
        )
    )


def valid_footprint(geometry: BaseGeometry) -> bool:
    return (
        geometry.geom_type in {"Polygon", "MultiPolygon"}
        and not geometry.has_z
        and not geometry.is_empty
        and np.isfinite(get_coordinates(geometry)).all()
        and geometry.is_valid
        and math.isfinite(geometry.area)
        and geometry.area > 0
    )


def projection_function(source: CRS, target: CRS):
    transformer = Transformer.from_crs(
        source,
        target,
        always_xy=True,
    )

    def project(coords: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(
            coords[:, 0], coords[:, 1], errcheck=True
        )
        return np.column_stack((x, y))

    return project


def local_utm(
    footprints: list[BaseGeometry],
    source: CRS,
) -> CRS:

    project = projection_function(source, WGS84)

    geographic = [
        transform(geometry, project)
        for geometry in footprints
    ]

    if not all(
        valid_footprint(geometry)
        for geometry in geographic
    ):
        raise ValueError(
            "Could not determine a valid geographic extent"
        )

    min_lon = min(g.bounds[0] for g in geographic)
    min_lat = min(g.bounds[1] for g in geographic)
    max_lon = max(g.bounds[2] for g in geographic)
    max_lat = max(g.bounds[3] for g in geographic)

    if not (
        -180 <= min_lon <= max_lon <= 180
        and -80 <= min_lat <= max_lat <= 84
    ):
        raise ValueError(
            "Dataset is outside the supported automatic UTM extent"
        )

    def zone(longitude):
        return min(
            60,
            int((longitude + 180) // 6) + 1,
        )

    first_zone = zone(min_lon)
    last_zone = zone(max_lon)

    if first_zone != last_zone:
        raise ValueError(
            "Dataset spans multiple UTM zones. "
            "Specify an appropriate metric CRS."
        )

    if min_lat < 0 < max_lat:
        raise ValueError(
            "Dataset spans both hemispheres. "
            "Specify an appropriate metric CRS."
        )

    prefix = 32600 if min_lat >= 0 else 32700

    return CRS.from_epsg(prefix + first_zone)


def prepare_spatial(
    dataset: Dataset,
    *,
    metric_crs: str | CRS | None = None,
    eligible_paths: Collection[Path] | None = None,
) -> SpatialResult:

    target = (
        CRS.from_user_input(metric_crs)
        if metric_crs is not None
        else None
    )

    if target is not None and not is_metre_projection(target):
        raise ValueError(
            "Metric CRS must be a projected CRS using metres"
        )

    eligible = (
        set(eligible_paths)
        if eligible_paths is not None
        else None
    )

    footprints = {}
    findings = []

    for sample in dataset.samples:
        if (
            eligible is not None
            and sample.image_path not in eligible
        ):
            continue

        if sample.footprint is None:
            continue

        if not valid_footprint(sample.footprint):
            findings.append(Finding(
                "spatial_projection_failed",
                "Footprint is not a valid two-dimensional polygon",
                (sample.sample_id,),
            ))
            continue

        footprints[sample.sample_id] = sample.footprint

    if not footprints or dataset.crs is None:
        reason = (
            "No eligible geographic footprints"
            if not footprints
            else "Input coordinate reference system is missing"
        )

        findings.append(Finding(
            "spatial_check_skipped",
            reason,
        ))

        return SpatialResult(
            None,
            {},
            tuple(findings),
        )

    if target is None:
        try:
            if (
                is_metre_projection(dataset.crs)
                and dataset.crs.to_epsg() != 3857
            ):
                target = dataset.crs

            else:
                target = local_utm(
                    list(footprints.values()),
                    dataset.crs,
                )

        except (
            ValueError,
            ProjError,
            ShapelyError,
            OverflowError,
        ) as exc:
            findings.append(Finding(
                "spatial_check_skipped",
                str(exc),
            ))

            return SpatialResult(
                None,
                {},
                tuple(findings),
            )

    if target.to_epsg() == 3857:
        findings.append(Finding(
            "metric_crs_warning",
            "Web Mercator can distort ground areas and distances",
        ))

    same_crs = dataset.crs.equals(
        target,
        ignore_axis_order=True,
    )

    project = (
        None
        if same_crs
        else projection_function(dataset.crs, target)
    )

    projected = {}

    for sample_id, geometry in footprints.items():
        try:
            result = (
                geometry
                if project is None
                else transform(geometry, project)
            )

            if not valid_footprint(result):
                raise ValueError(
                    "Projected footprint is invalid"
                )

            projected[sample_id] = result

        except (
            ValueError,
            ProjError,
            ShapelyError,
            OverflowError,
        ) as exc:
            findings.append(Finding(
                "spatial_projection_failed",
                str(exc),
                (sample_id,),
            ))

    return SpatialResult(
        target,
        projected,
        tuple(findings),
    )


def candidate_pairs(
    footprints: dict[str, BaseGeometry],
    search_distance: float = 0.0,
) -> Iterator[
    tuple[str, str, BaseGeometry, BaseGeometry]
]:

    ids = sorted(footprints)
    geometries = [footprints[sample_id] for sample_id in ids]

    if not geometries:
        return

    tree = STRtree(geometries)

    for i, geometry in enumerate(geometries):
        minx, miny, maxx, maxy = geometry.bounds

        search_area = box(
            minx - search_distance,
            miny - search_distance,
            maxx + search_distance,
            maxy + search_distance,
        )

        for j in sorted(tree.query(search_area)):
            j = int(j)

            if j <= i:
                continue

            yield (
                ids[i],
                ids[j],
                geometry,
                geometries[j],
            )


def validate_proximity(proximity_m: float | None):
    if proximity_m is not None and (
        not math.isfinite(proximity_m)
        or proximity_m < 0
    ):
        raise ValueError(
            "Proximity threshold must be finite and non-negative"
        )


def spatial_findings(
    dataset: Dataset,
    footprints: dict[str, BaseGeometry],
    *,
    proximity_m: float | None = DEFAULT_PROXIMITY_M,
    cross_split_only: bool = False,
) -> tuple[Finding, ...]:

    validate_proximity(proximity_m)

    samples = {
        sample.sample_id: sample
        for sample in dataset.samples
    }

    findings = []
    radius = proximity_m or 0.0

    for first_id, second_id, first, second in candidate_pairs(
        footprints,
        radius,
    ):
        a = samples[first_id]
        b = samples[second_id]

        if a.split is None or b.split is None:
            status = "unknown"

        elif a.split == b.split:
            status = "within_split"

        else:
            status = "cross_split"

        cross_split = status == "cross_split"

        if cross_split_only and not cross_split:
            continue

        details = {
            "image_paths": [
                a.image_path.as_posix(),
                b.image_path.as_posix(),
            ],
            "splits": [a.split, b.split],
            "split_status": status,
            "cross_split": cross_split,
            "pair_count": 1,
            "cross_split_pair_count": int(cross_split),
            "within_split_pair_count": int(
                status == "within_split"
            ),
            "unknown_split_pair_count": int(
                status == "unknown"
            ),
        }

        try:
            area = (
                first.intersection(second).area
                if first.intersects(second)
                else 0.0
            )

            if area > 0:
                union_area = (
                    first.area + second.area - area
                )

                details.update({
                    "evidence": "confirmed_geometry",
                    "intersection_area_m2": area,
                    "area_a_m2": first.area,
                    "area_b_m2": second.area,
                    "iou": min(1.0, area / union_area),
                    "overlap_coefficient": min(
                        1.0,
                        area / min(first.area, second.area),
                    ),
                    "distance_m": 0.0,
                })

                findings.append(Finding(
                    "footprint_overlap",
                    "Supplied geographic footprints overlap",
                    (first_id, second_id),
                    details,
                ))

            elif cross_split and proximity_m is not None:
                distance = first.distance(second)

                if distance <= proximity_m:
                    details.update({
                        "evidence": "potential",
                        "distance_m": distance,
                        "threshold_m": proximity_m,
                    })

                    findings.append(Finding(
                        "spatial_proximity",
                        "Samples from different splits are "
                        "geographically close",
                        (first_id, second_id),
                        details,
                    ))

        except ShapelyError as exc:
            findings.append(Finding(
                "spatial_pair_failed",
                str(exc),
                (first_id, second_id),
            ))

    return tuple(findings)


def check_spatial(
    dataset: Dataset,
    *,
    metric_crs: str | CRS | None = None,
    proximity_m: float | None = DEFAULT_PROXIMITY_M,
    eligible_paths: Collection[Path] | None = None,
) -> SpatialResult:

    validate_proximity(proximity_m)

    prepared = prepare_spatial(
        dataset,
        metric_crs=metric_crs,
        eligible_paths=eligible_paths,
    )

    findings = spatial_findings(
        dataset,
        prepared.footprints,
        proximity_m=proximity_m,
    )

    return replace(
        prepared,
        findings=prepared.findings + findings,
    )
