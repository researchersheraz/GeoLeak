import numpy as np
import pytest
import rasterio
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from rasterio.transform import from_origin

from geoleak.checks.perceptual import (
    hamming_distance,
    hash_image,
    minimum_hamming_distance,
    perceptual_hashes,
)


def sample_pixels():
    return np.random.default_rng(42).integers(
        20,
        236,
        size=(32, 32),
        dtype=np.uint8,
    )


def write_tiff(path, data, **options):
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=data.shape[2],
        height=data.shape[1],
        count=data.shape[0],
        dtype=data.dtype.name,
        crs="EPSG:32652",
        transform=from_origin(500000, 3900000, 1, 1),
        **options,
    ) as dst:
        dst.write(data)


def test_hamming_distance():
    assert hamming_distance(0b1011, 0b1100) == 3
    assert hamming_distance(0b1011, 0b1011) == 0


def test_deterministic_fingerprint():
    pixels = sample_pixels()

    first = perceptual_hashes(pixels)
    second = perceptual_hashes(pixels)

    assert first == second
    assert 1 <= len(first) <= 8

    assert all(
        0 <= value < 2**64
        for value in first
    )


def test_rotation_and_reflection():
    pixels = sample_pixels()

    original = perceptual_hashes(pixels)

    assert original == perceptual_hashes(
        np.rot90(pixels)
    )

    assert original == perceptual_hashes(
        np.fliplr(pixels)
    )


def test_same_visual_content_different_file_bytes(tmp_path):
    image = Image.fromarray(sample_pixels())

    first = tmp_path / "a.png"
    second = tmp_path / "b.png"

    image.save(first)

    metadata = PngInfo()
    metadata.add_text("description", "Reencoded image")

    image.save(second, pnginfo=metadata)

    assert first.read_bytes() != second.read_bytes()
    assert hash_image(first) == hash_image(second)


def test_jpeg_recompression(tmp_path):
    image = Image.fromarray(sample_pixels())

    png = tmp_path / "original.png"
    jpeg = tmp_path / "compressed.jpg"

    image.save(png)
    image.save(jpeg, quality=95)

    distance = minimum_hamming_distance(
        hash_image(png),
        hash_image(jpeg),
    )

    assert distance <= 8


def test_uniform_image_skipped():
    pixels = np.full((32, 32), 128)

    with pytest.raises(ValueError, match="Low-texture"):
        perceptual_hashes(pixels)


def test_invalid_image_shape():
    pixels = np.zeros((64, 64))

    with pytest.raises(ValueError, match="thumbnail shape"):
        perceptual_hashes(pixels)


def test_single_band_geotiff(tmp_path):
    path = tmp_path / "gray.tif"
    pixels = sample_pixels()

    write_tiff(path, pixels[None, :, :])

    assert hash_image(path) == perceptual_hashes(pixels)


def test_rgb_geotiff(tmp_path):
    path = tmp_path / "rgb.tif"

    pixels = sample_pixels()
    data = np.stack([pixels, pixels, pixels])

    write_tiff(path, data, photometric="RGB")

    hashes = hash_image(path)

    assert minimum_hamming_distance(
        hashes,
        perceptual_hashes(pixels),
    ) <= 2


def test_uint16_tiff_skipped(tmp_path):
    path = tmp_path / "uint16.tif"

    pixels = sample_pixels().astype(np.uint16) * 16

    write_tiff(path, pixels[None, :, :])

    with pytest.raises(ValueError, match="8-bit"):
        hash_image(path)


def test_transparent_png(tmp_path):
    pixels = sample_pixels()

    rgba = np.repeat(
        pixels[:, :, None],
        4,
        axis=2,
    )

    rgba[:, :, 3] = 255
    rgba[:16, :, 3] = 0

    modified = rgba.copy()
    modified[:16, :, :3] = 0

    first = tmp_path / "first.png"
    second = tmp_path / "second.png"

    Image.fromarray(rgba).save(first)
    Image.fromarray(modified).save(second)

    assert hash_image(first) == hash_image(second)
