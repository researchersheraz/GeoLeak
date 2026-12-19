import warnings
from collections.abc import Collection
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageOps
from rasterio.enums import ColorInterp, Resampling
from rasterio.errors import NotGeoreferencedWarning


THUMBNAIL_SIZE = 32
HASH_SIZE = 8
MIN_TEXTURE_STD = 1.0


def dct_basis(size: int, frequencies: int) -> np.ndarray:
    x = np.arange(size)
    k = np.arange(frequencies)[:, None]

    basis = np.sqrt(2 / size) * np.cos(
        np.pi * k * (x + 0.5) / size
    )

    basis[0] /= np.sqrt(2)

    return basis


DCT_BASIS = dct_basis(THUMBNAIL_SIZE, HASH_SIZE)


def read_standard_thumbnail(path: Path) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter(
            "error",
            Image.DecompressionBombWarning,
        )

        with Image.open(path, formats=["JPEG", "PNG"]) as source:
            image = ImageOps.exif_transpose(source)

            if image.mode not in {
                "1", "L", "LA", "P", "RGB", "RGBA", "CMYK"
            }:
                raise ValueError(
                    f"Unsupported image mode: {image.mode}"
                )

            if (
                "A" in image.getbands()
                or "transparency" in image.info
            ):
                rgba = image.convert("RGBA")

                background = Image.new(
                    "RGBA",
                    rgba.size,
                    "white",
                )

                image = Image.alpha_composite(
                    background,
                    rgba,
                )

            thumbnail = image.convert("L").resize(
                (THUMBNAIL_SIZE, THUMBNAIL_SIZE),
                Image.Resampling.LANCZOS,
            )

            return np.asarray(thumbnail, dtype=np.float64)


def read_tiff_thumbnail(path: Path) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)

        with rasterio.Env(GDAL_PAM_ENABLED="NO"):
            with rasterio.open(path, driver="GTiff") as src:
                colors = src.colorinterp

                rgb = (
                    ColorInterp.red,
                    ColorInterp.green,
                    ColorInterp.blue,
                )

                if all(channel in colors for channel in rgb):
                    indices = tuple(
                        colors.index(channel) + 1
                        for channel in rgb
                    )

                elif src.count == 1 and colors[0] in {
                    ColorInterp.gray,
                    ColorInterp.undefined,
                }:
                    indices = (1,)

                elif src.count == 3 and all(
                    color in {
                        ColorInterp.gray,
                        ColorInterp.undefined,
                    }
                    for color in colors
                ):
                    indices = (1, 2, 3)

                else:
                    raise ValueError(
                        "TIFF has no supported grayscale or RGB bands"
                    )

                if any(
                    src.dtypes[index - 1] != "uint8"
                    for index in indices
                ):
                    raise ValueError(
                        "Only 8-bit TIFF color bands are supported"
                    )

                data = src.read(
                    indices,
                    out_shape=(
                        len(indices),
                        THUMBNAIL_SIZE,
                        THUMBNAIL_SIZE,
                    ),
                    out_dtype="float32",
                    resampling=Resampling.average,
                ).astype(np.float64)

    if len(indices) == 1:
        return data[0]

    return (
        0.299 * data[0]
        + 0.587 * data[1]
        + 0.114 * data[2]
    )


def read_thumbnail(path: Path) -> np.ndarray:
    if path.suffix.lower() in {".tif", ".tiff"}:
        return read_tiff_thumbnail(path)

    return read_standard_thumbnail(path)


def dct_hash(image: np.ndarray) -> int:
    coefficients = (
        DCT_BASIS @ image @ DCT_BASIS.T
    ).ravel()

    median = np.median(coefficients[1:])

    bits = coefficients > median
    bits[0] = False

    return int.from_bytes(
        np.packbits(bits).tobytes(),
        byteorder="big",
    )


def perceptual_hashes(image: np.ndarray) -> tuple[int, ...]:
    image = np.asarray(image, dtype=np.float64)

    expected_shape = (
        THUMBNAIL_SIZE,
        THUMBNAIL_SIZE,
    )

    if image.shape != expected_shape:
        raise ValueError(
            f"Expected thumbnail shape {expected_shape}"
        )

    if not np.isfinite(image).all():
        raise ValueError("Thumbnail contains non-finite values")

    if image.std() < MIN_TEXTURE_STD:
        raise ValueError(
            "Low-texture image has an unreliable perceptual fingerprint"
        )

    hashes = set()

    for rotation in range(4):
        rotated = np.rot90(image, rotation)

        hashes.add(dct_hash(rotated))
        hashes.add(dct_hash(np.fliplr(rotated)))

    return tuple(sorted(hashes))


def hash_image(path: Path) -> tuple[int, ...]:
    return perceptual_hashes(
        read_thumbnail(path)
    )


def hamming_distance(first: int, second: int) -> int:
    return (first ^ second).bit_count()


def minimum_hamming_distance(
    first: Collection[int],
    second: Collection[int],
) -> int:

    return min(
        hamming_distance(a, b)
        for a in first
        for b in second
    )
