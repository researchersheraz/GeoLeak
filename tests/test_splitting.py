from pathlib import Path

import pytest
from pyproj import CRS
from shapely.geometry import box

from geoleak.checks.duplicates import ExactDuplicateResult
from geoleak.models import Dataset, Sample
from geoleak.splitting import generate_spatial_splits


def rectangle(x1, y1, x2, y2):
    return box(
        500000 + x1,
        3900000 + y1,
        500000 + x2,
        3900000 + y2,
    )


def make_inputs(
    directory,
    footprints,
    digests=None,
    excluded=(),
):
    samples = tuple(
        Sample(
            str(index),
            Path(f"{index}.tif"),
            footprint=footprint,
        )
        for index, footprint in enumerate(footprints)
    )

    if digests is None:
        digests = [
            f"hash-{index}"
            for index in range(len(samples))
        ]

    hashes = {
        sample.image_path: digests[index]
        for index, sample in enumerate(samples)
        if index not in excluded
    }

    dataset = Dataset(
        image_root=directory,
        samples=samples,
        crs=CRS.from_epsg(32652),
    )

    exact = ExactDuplicateResult(hashes, ())

    return dataset, exact


def test_same_grid_block(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(10, 10, 100, 100),
            rectangle(200, 200, 300, 300),
            rectangle(2010, 10, 2100, 100),
        ],
    )

    result = generate_spatial_splits(
        dataset,
        exact,
        block_size_m=1000,
    )

    assert result.assignments["0"] == result.assignments["1"]
    assert result.group_count == 2


def test_overlap_across_grid_blocks(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(700, 0, 1050, 100),
            rectangle(900, 0, 1150, 100),
            rectangle(3000, 0, 3100, 100),
        ],
    )

    result = generate_spatial_splits(
        dataset,
        exact,
        block_size_m=1000,
    )

    assert result.assignments["0"] == result.assignments["1"]

    assert not any(
        finding.code == "footprint_overlap"
        for finding in result.findings
    )


def test_exact_duplicates_across_blocks(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(10, 10, 100, 100),
            rectangle(3000, 0, 3100, 100),
            rectangle(6000, 0, 6100, 100),
        ],
        digests=["same", "same", "different"],
    )

    result = generate_spatial_splits(
        dataset,
        exact,
    )

    assert result.assignments["0"] == result.assignments["1"]
    assert result.group_count == 2


def test_ineligible_samples_unassigned(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(0, 0, 100, 100),
            None,
            rectangle(2000, 0, 2100, 100),
        ],
        excluded=(2,),
    )

    result = generate_spatial_splits(
        dataset,
        exact,
    )

    assert result.assignments["0"] == "train"
    assert result.assignments["1"] is None
    assert result.assignments["2"] is None
    assert result.counts["unassigned"] == 2


def test_reproducible_split(tmp_path):
    footprints = [
        rectangle(
            index * 2000,
            0,
            index * 2000 + 100,
            100,
        )
        for index in range(20)
    ]

    dataset, exact = make_inputs(
        tmp_path,
        footprints,
    )

    first = generate_spatial_splits(
        dataset,
        exact,
        seed=42,
    )

    second = generate_spatial_splits(
        dataset,
        exact,
        seed=42,
    )

    assert first.assignments == second.assignments

    assert first.counts == {
        "train": 14,
        "val": 3,
        "test": 3,
        "unassigned": 0,
    }


def test_impossible_split_ratio(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(10, 10, 100, 100),
            rectangle(200, 200, 300, 300),
        ],
    )

    result = generate_spatial_splits(
        dataset,
        exact,
        block_size_m=1000,
    )

    assert result.group_count == 1

    assert any(
        finding.code == "split_ratio_deviation"
        for finding in result.findings
    )


def test_residual_proximity(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [
            rectangle(900, 0, 990, 100),
            rectangle(1010, 0, 1100, 100),
        ],
    )

    result = generate_spatial_splits(
        dataset,
        exact,
        ratios=(0.5, 0.5, 0.0),
        block_size_m=1000,
        proximity_m=25,
    )

    assert result.assignments["0"] != result.assignments["1"]

    assert any(
        finding.code == "spatial_proximity"
        for finding in result.findings
    )


def test_invalid_split_parameters(tmp_path):
    dataset, exact = make_inputs(
        tmp_path,
        [rectangle(0, 0, 100, 100)],
    )

    with pytest.raises(ValueError, match="Block size"):
        generate_spatial_splits(
            dataset,
            exact,
            block_size_m=0,
        )

    with pytest.raises(ValueError, match="ratios"):
        generate_spatial_splits(
            dataset,
            exact,
            ratios=(0.7, 0.2, 0.2),
        )
