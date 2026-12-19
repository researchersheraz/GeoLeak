from pathlib import Path

import pytest
from pyproj import CRS
from shapely.geometry import box

from geoleak.checks.spatial import check_spatial
from geoleak.models import Dataset, Sample


def make_dataset(
    directory,
    footprints,
    splits,
    crs="EPSG:32652",
):
    samples = tuple(
        Sample(
            str(index),
            Path(f"{index}.tif"),
            split,
            footprint,
        )
        for index, (footprint, split) in enumerate(
            zip(footprints, splits)
        )
    )

    return Dataset(
        image_root=directory,
        samples=samples,
        crs=CRS.from_user_input(crs) if crs else None,
    )


def rectangle(x1, y1, x2, y2):
    return box(
        500000 + x1,
        3900000 + y1,
        500000 + x2,
        3900000 + y2,
    )


def test_overlap_metrics(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(50, 0, 150, 100),
        ],
        ["train", "test"],
    )

    result = check_spatial(dataset)

    assert len(result.findings) == 1

    finding = result.findings[0]

    assert finding.code == "footprint_overlap"
    assert finding.details["cross_split"] is True
    assert finding.details["intersection_area_m2"] == 5000
    assert finding.details["iou"] == pytest.approx(1 / 3)
    assert finding.details["overlap_coefficient"] == 0.5


def test_containment(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(10, 10, 30, 30),
        ],
        ["train", "test"],
    )

    result = check_spatial(dataset)
    details = result.findings[0].details

    assert details["iou"] == pytest.approx(0.04)
    assert details["overlap_coefficient"] == 1


def test_proximity_threshold(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(130, 0, 230, 100),
        ],
        ["train", "test"],
    )

    result = check_spatial(dataset, proximity_m=30)

    assert len(result.findings) == 1
    assert result.findings[0].code == "spatial_proximity"
    assert result.findings[0].details["distance_m"] == 30

    strict = check_spatial(dataset, proximity_m=29.9)

    assert not strict.findings


def test_touching_footprints(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(100, 0, 200, 100),
        ],
        ["train", "test"],
    )

    result = check_spatial(dataset, proximity_m=0)

    assert result.findings[0].code == "spatial_proximity"
    assert result.findings[0].details["distance_m"] == 0


def test_same_split_overlap(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(50, 0, 150, 100),
        ],
        ["train", "train"],
    )

    finding = check_spatial(dataset).findings[0]

    assert finding.code == "footprint_overlap"
    assert finding.details["cross_split"] is False


def test_same_split_proximity_ignored(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(110, 0, 210, 100),
        ],
        ["train", "train"],
    )

    assert not check_spatial(dataset).findings


def test_unknown_split_overlap(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(50, 0, 150, 100),
        ],
        ["train", None],
    )

    finding = check_spatial(dataset).findings[0]

    assert finding.details["split_status"] == "unknown"
    assert finding.details["cross_split"] is False


def test_automatic_utm(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            box(126.80, 35.10, 126.81, 35.11),
            box(126.805, 35.10, 126.815, 35.11),
        ],
        ["train", "test"],
        crs="EPSG:4326",
    )

    result = check_spatial(dataset)

    assert result.crs.to_epsg() == 32652
    assert result.findings[0].code == "footprint_overlap"
    assert result.findings[0].details["intersection_area_m2"] > 0


def test_missing_crs(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [rectangle(0, 0, 100, 100)],
        ["train"],
        crs=None,
    )

    result = check_spatial(dataset)

    assert result.crs is None
    assert not result.footprints
    assert result.findings[0].code == "spatial_check_skipped"


def test_multiple_utm_zones(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            box(126.8, 35.1, 126.81, 35.11),
            box(120.8, 35.1, 120.81, 35.11),
        ],
        ["train", "test"],
        crs="EPSG:4326",
    )

    result = check_spatial(dataset)

    assert result.crs is None

    assert result.findings[0].code == "spatial_check_skipped"


def test_invalid_metric_crs(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [rectangle(0, 0, 100, 100)],
        ["train"],
    )

    with pytest.raises(ValueError, match="projected CRS"):
        check_spatial(
            dataset,
            metric_crs="EPSG:4326",
        )


def test_eligible_paths(tmp_path):
    dataset = make_dataset(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            rectangle(50, 0, 150, 100),
        ],
        ["train", "test"],
    )

    result = check_spatial(
        dataset,
        eligible_paths={Path("0.tif")},
    )

    assert set(result.footprints) == {"0"}
    assert not result.findings
