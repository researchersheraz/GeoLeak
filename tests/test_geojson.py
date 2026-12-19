import json

import pytest

from geoleak.dataset import load_dataset


POLYGON = {
    "type": "Polygon",
    "coordinates": [[
        [126.80, 35.10],
        [126.81, 35.10],
        [126.81, 35.11],
        [126.80, 35.11],
        [126.80, 35.10],
    ]],
}


def feature(sample_id, image_path, split, geometry):
    return {
        "type": "Feature",
        "properties": {
            "sample_id": sample_id,
            "image_path": image_path,
            "split": split,
        },
        "geometry": geometry,
    }


def write_collection(directory, features, **extra):
    path = directory / "metadata.geojson"

    document = {
        "type": "FeatureCollection",
        "features": features,
        **extra,
    }

    path.write_text(
        json.dumps(document),
        encoding="utf-8",
    )

    return path


def test_polygon_and_multipolygon(tmp_path):
    (tmp_path / "a.tif").touch()
    (tmp_path / "b.tif").touch()

    multipolygon = {
        "type": "MultiPolygon",
        "coordinates": [
            POLYGON["coordinates"],
            [[
                [126.82, 35.12],
                [126.83, 35.12],
                [126.83, 35.13],
                [126.82, 35.13],
                [126.82, 35.12],
            ]],
        ],
    }

    metadata = write_collection(tmp_path, [
        feature("001", "a.tif", "train", POLYGON),
        feature("002", "b.tif", "validation", multipolygon),
    ])

    dataset = load_dataset(tmp_path, metadata)

    assert len(dataset.samples) == 2
    assert dataset.crs.to_epsg() == 4326
    assert dataset.samples[0].footprint.geom_type == "Polygon"
    assert dataset.samples[1].footprint.geom_type == "MultiPolygon"
    assert dataset.samples[1].split == "val"
    assert not dataset.findings


@pytest.mark.parametrize(
    "geometry,code",
    [
        (None, "missing_footprint"),
        (
            {"type": "Point", "coordinates": [10, 10]},
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [0, 0], [1, 1], [0, 1],
                    [1, 0], [0, 0],
                ]],
            },
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [0, 0], [1, 0], [1, 1], [0, 1],
                ]],
            },
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [181, 0], [182, 0], [182, 1],
                    [181, 1], [181, 0],
                ]],
            },
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [179, 0], [-179, 0], [-179, 1],
                    [179, 1], [179, 0],
                ]],
            },
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [0, 0, 1], [1, 0, 1], [1, 1, 1],
                    [0, 1, 1], [0, 0, 1],
                ]],
            },
            "invalid_footprint",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[
                    [0, 0], [1, 0], [float("nan"), 1],
                    [0, 1], [0, 0],
                ]],
            },
            "invalid_footprint",
        ),
    ],
)
def test_invalid_geometry_preserves_sample(
    tmp_path, geometry, code
):
    (tmp_path / "a.tif").touch()

    metadata = write_collection(tmp_path, [
        feature("001", "a.tif", "train", geometry),
    ])

    dataset = load_dataset(tmp_path, metadata)

    assert len(dataset.samples) == 1
    assert dataset.samples[0].footprint is None
    assert dataset.findings[0].code == code


def test_shared_metadata_validation(tmp_path):
    (tmp_path / "a.png").touch()
    (tmp_path / "unlisted.png").touch()

    metadata = write_collection(tmp_path, [
        feature(1, "a.png", "train", POLYGON),
        feature("1", "b.png", "test", POLYGON),
        feature("2", "../outside.png", "test", POLYGON),
        feature("3", "missing.tif", None, None),
        None,
    ])

    dataset = load_dataset(tmp_path, metadata)

    codes = {finding.code for finding in dataset.findings}

    assert len(dataset.samples) == 3

    assert {
        "duplicate_sample_id",
        "invalid_image_path",
        "missing_split",
        "missing_footprint",
        "invalid_metadata_row",
        "missing_metadata",
    }.issubset(codes)


def test_incompatible_crs(tmp_path):
    metadata = write_collection(tmp_path, [])

    with pytest.raises(ValueError, match="WGS84"):
        load_dataset(
            tmp_path,
            metadata,
            input_crs="EPSG:3857",
        )


def test_legacy_crs(tmp_path):
    metadata = write_collection(
        tmp_path,
        [],
        crs={
            "type": "name",
            "properties": {"name": "EPSG:3857"},
        },
    )

    with pytest.raises(ValueError, match="Legacy"):
        load_dataset(tmp_path, metadata)


def test_invalid_document(tmp_path):
    metadata = tmp_path / "metadata.geojson"

    metadata.write_text(
        json.dumps(POLYGON),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="FeatureCollection"):
        load_dataset(tmp_path, metadata)
