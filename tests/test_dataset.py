from pathlib import Path

import pytest

from geoleak.dataset import load_dataset


def test_folder_without_metadata(tmp_path):
    (tmp_path / "a.png").touch()
    (tmp_path / "b.TIF").touch()
    (tmp_path / "notes.txt").touch()

    dataset = load_dataset(tmp_path)

    assert len(dataset.samples) == 2
    assert dataset.samples[0].image_path == Path("a.png")
    assert dataset.crs is None
    assert dataset.findings[0].code == "metadata_not_provided"


def test_csv_preserves_missing_and_unlisted_images(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    (images / "a.tif").touch()
    (images / "unlisted.png").touch()

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split,minx,miny,maxx,maxy\n"
        "001,a.tif,train,126.8,35.1,126.81,35.11\n"
        "002,missing.tif,test,126.9,35.2,126.91,35.21\n",
        encoding="utf-8",
    )

    dataset = load_dataset(
        images, metadata, input_crs="EPSG:4326"
    )

    assert len(dataset.samples) == 3
    assert dataset.crs.to_epsg() == 4326
    assert dataset.samples[0].footprint.is_valid
    assert dataset.samples[1].image_path == Path("missing.tif")

    codes = {finding.code for finding in dataset.findings}

    assert "missing_metadata" in codes


def test_duplicate_and_unsafe_paths(tmp_path):
    (tmp_path / "a.png").touch()

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split\n"
        "001,a.png,train\n"
        "001,b.png,test\n"
        "002,../outside.png,test\n",
        encoding="utf-8",
    )

    dataset = load_dataset(tmp_path, metadata)

    codes = {finding.code for finding in dataset.findings}

    assert len(dataset.samples) == 1
    assert "duplicate_sample_id" in codes
    assert "invalid_image_path" in codes


def test_invalid_footprint_preserves_sample(tmp_path):
    (tmp_path / "a.png").touch()

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split,minx,miny,maxx,maxy\n"
        "001,a.png,train,10,10,5,5\n",
        encoding="utf-8",
    )

    dataset = load_dataset(
        tmp_path, metadata, input_crs="EPSG:4326"
    )

    assert len(dataset.samples) == 1
    assert dataset.samples[0].footprint is None
    assert dataset.findings[0].code == "invalid_footprint"


def test_missing_crs(tmp_path):
    (tmp_path / "a.png").touch()

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split,minx,miny,maxx,maxy\n"
        "001,a.png,train,10,10,15,15\n",
        encoding="utf-8",
    )

    dataset = load_dataset(tmp_path, metadata)

    assert dataset.crs is None
    assert dataset.findings[0].code == "missing_crs"


def test_same_file_in_multiple_splits(tmp_path):
    (tmp_path / "a.png").touch()

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split\n"
        "001,a.png,train\n"
        "002,a.png,test\n",
        encoding="utf-8",
    )

    dataset = load_dataset(tmp_path, metadata)

    assert len(dataset.samples) == 2
    assert dataset.samples[0].split == "train"
    assert dataset.samples[1].split == "test"


def test_invalid_csv_header(tmp_path):
    metadata = tmp_path / "metadata.csv"
    metadata.write_text("filename,label\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Missing CSV columns"):
        load_dataset(tmp_path, metadata)
