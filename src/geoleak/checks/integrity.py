import stat
import warnings
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import rasterio
from PIL import Image
from rasterio.errors import NotGeoreferencedWarning, RasterioError
from rasterio.windows import Window

from geoleak.models import Dataset, Finding


EXPECTED_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".tif": "GTiff",
    ".tiff": "GTiff",
}


@dataclass(frozen=True, slots=True)
class IntegrityResult:
    readable_paths: frozenset[Path]
    findings: tuple[Finding, ...]


def read_tiff(path: Path, window_size: int = 1024) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)

        with rasterio.Env(GDAL_PAM_ENABLED="NO"):
            with rasterio.open(path, mode="r", driver="GTiff") as src:

                if src.count < 1:
                    raise ValueError("Raster contains no image bands")

                for row in range(0, src.height, window_size):
                    for col in range(0, src.width, window_size):
                        window = Window(
                            col,
                            row,
                            min(window_size, src.width - col),
                            min(window_size, src.height - row),
                        )

                        for band in src.indexes:
                            src.read(band, window=window)

                return src.driver


def read_standard_image(path: Path) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter(
            "error",
            Image.DecompressionBombWarning,
        )

        with Image.open(path, formats=["JPEG", "PNG"]) as image:
            detected_format = image.format
            image.verify()

        with Image.open(path, formats=["JPEG", "PNG"]) as image:
            for frame in range(getattr(image, "n_frames", 1)):
                image.seek(frame)
                image.load()

    return detected_format or "unknown"


def read_image_format(path: Path) -> str:
    if path.suffix.lower() in {".tif", ".tiff"}:
        return read_tiff(path)

    return read_standard_image(path)


def check_integrity(dataset: Dataset) -> IntegrityResult:
    root = dataset.image_root.resolve()

    records = defaultdict(list)

    for sample in dataset.samples:
        records[sample.image_path].append(sample.sample_id)

    readable = set()
    findings = []

    for relative, sample_ids in records.items():
        path = root / relative

        code = None
        message = None

        try:
            if (
                relative.is_absolute()
                or not path.resolve().is_relative_to(root)
            ):
                code = "invalid_image_path"
                message = "Image path is outside the dataset directory"

            else:
                info = path.stat()

                if not stat.S_ISREG(info.st_mode):
                    code = "not_regular_file"
                    message = "Image path does not refer to a regular file"

                elif info.st_size == 0:
                    code = "empty_file"
                    message = "Image file contains zero bytes"

                else:
                    actual_format = read_image_format(path)

                    readable.add(relative)

                    expected = EXPECTED_FORMATS.get(
                        relative.suffix.lower()
                    )

                    if expected != actual_format:
                        code = "format_mismatch"
                        message = (
                            f"Expected {expected}, "
                            f"decoded {actual_format}"
                        )

        except (FileNotFoundError, NotADirectoryError):
            code = "missing_file"
            message = "Referenced image file does not exist"

        except (
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            MemoryError,
        ) as exc:
            code = "image_not_checked"
            message = f"Image exceeds safe decoding limits: {exc}"

        except (
            OSError,
            RasterioError,
            ValueError,
            SyntaxError,
            RuntimeError,
            OverflowError,
        ) as exc:
            code = "unreadable_image"
            message = f"Image could not be decoded: {exc}"

        if code is not None:
            findings.append(Finding(
                code=code,
                message=message,
                sample_ids=tuple(sample_ids),
                details={"image_path": relative.as_posix()},
            ))

    return IntegrityResult(
        readable_paths=frozenset(readable),
        findings=tuple(findings),
    )
