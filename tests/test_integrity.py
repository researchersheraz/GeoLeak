from pathlib import Path

import numpy as np
import pytest
import rasterio
from PIL import Image
from rasterio.transform import from_origin

from geoleak.checks.integrity import check_integrity
from geoleak.dataset import load_dataset


def write_metadata(directory, rows):
    path = directory / "metadata.csv"

    path.write_text(
        "sample_id,image_path,split\n" + rows,
        encoding="utf-8",
    )

    return path


def test_valid_png_and_jpeg(tmp_path):
    Image.new("RGB", (32, 32), "red").save(
        tmp_path / "a.png"
    )

    Image.new("RGB", (32, 32), "blue").save(
        tmp_path / "b.jpg"
    )

    result = check_integrity(load_dataset(tmp_path))

    assert result.readable_paths == {
        Path("a.png"),
        Path("b.jpg"),
    }

    assert not result.findings


def test_valid_multiband_tiff(tmp_path):
    path = tmp_path / "image.tif"

    data = np.arange(
        2 * 17 * 1030,
        dtype=np.uint16,
    ).reshape(2, 17, 1030)

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=1030,
        height=17,
        count=2,
        dtype="uint16",
        crs="EPSG:32652",
        transform=from_origin(500000, 3900000, 1, 1),
    ) as dst:
        dst.write(data)

    result = check_integrity(load_dataset(tmp_path))

    assert result.readable_paths == {Path("image.tif")}
    assert not result.findings


def test_missing_file(tmp_path):
    metadata = write_metadata(
        tmp_path,
        "001,missing.png,train\n",
    )

    result = check_integrity(
        load_dataset(tmp_path, metadata)
    )

    assert not result.readable_paths
    assert result.findings[0].code == "missing_file"


def test_empty_file(tmp_path):
    (tmp_path / "empty.png").touch()

    result = check_integrity(load_dataset(tmp_path))

    assert not result.readable_paths
    assert result.findings[0].code == "empty_file"


@pytest.mark.parametrize("extension", ["png", "tif"])
def test_invalid_image_bytes(tmp_path, extension):
    path = tmp_path / f"invalid.{extension}"
    path.write_bytes(b"This is not an image.")

    result = check_integrity(load_dataset(tmp_path))

    assert not result.readable_paths
    assert result.findings[0].code == "unreadable_image"


def test_truncated_jpeg(tmp_path):
    path = tmp_path / "truncated.jpg"

    pixels = np.random.default_rng(42).integers(
        0,
        256,
        size=(64, 64, 3),
        dtype=np.uint8,
    )

    Image.fromarray(pixels).save(path)

    data = path.read_bytes()

    path.write_bytes(
        data[:len(data) * 2 // 3]
    )

    result = check_integrity(load_dataset(tmp_path))

    assert not result.readable_paths
    assert result.findings[0].code == "unreadable_image"


def test_repeated_file_reference(tmp_path):
    (tmp_path / "bad.png").write_bytes(b"invalid")

    metadata = write_metadata(
        tmp_path,
        "001,bad.png,train\n"
        "002,bad.png,test\n",
    )

    result = check_integrity(
        load_dataset(tmp_path, metadata)
    )

    assert len(result.findings) == 1
    assert result.findings[0].sample_ids == ("001", "002")


def test_format_mismatch(tmp_path):
    path = tmp_path / "wrong.jpg"

    Image.new("RGB", (32, 32)).save(
        path,
        format="PNG",
    )

    result = check_integrity(load_dataset(tmp_path))

    assert Path("wrong.jpg") in result.readable_paths
    assert result.findings[0].code == "format_mismatch"


def test_directory_referenced_as_file(tmp_path):
    (tmp_path / "folder.png").mkdir()

    metadata = write_metadata(
        tmp_path,
        "001,folder.png,train\n",
    )

    result = check_integrity(
        load_dataset(tmp_path, metadata)
    )

    assert not result.readable_paths
    assert result.findings[0].code == "not_regular_file"


def test_image_size_safety_limit(tmp_path, monkeypatch):
    Image.new("RGB", (11, 11)).save(
        tmp_path / "large.png"
    )

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)

    result = check_integrity(load_dataset(tmp_path))

    assert not result.readable_paths
    assert result.findings[0].code == "image_not_checked"
