import json

import numpy as np
import pytest
from PIL import Image


pytest.importorskip("cv2")

from geoleak.checks.reuse import find_reuse
from geoleak.reuse import verify_pair, main


def random_image(seed=42, shape=(128, 128, 3)):
    return np.random.default_rng(seed).integers(
        0,
        256,
        size=shape,
        dtype=np.uint8,
    )


def test_identical_images():
    image = random_image()
    result = find_reuse(image, image)

    assert result.score > 0.999
    assert result.overlap_fraction == 1.0
    assert result.shift_x == 0
    assert result.shift_y == 0


def test_partial_overlap_and_rotation():
    source = random_image(
        shape=(128, 192, 3)
    )

    a = source[:, :128].copy()
    b = source[:, 64:].copy()

    b = np.ascontiguousarray(np.rot90(b))

    result = find_reuse(a, b)

    assert result.score > 0.999
    assert result.overlap_fraction == pytest.approx(0.5)


def test_unrelated_images():
    a = random_image(seed=42)
    b = random_image(seed=43)

    result = find_reuse(a, b)

    assert result.score < 0.9


def test_constant_images():
    image = np.zeros(
        (128, 128, 3),
        dtype=np.uint8,
    )

    assert find_reuse(image, image) is None


def test_rejects_unsupported_size(tmp_path):
    image = random_image(
        shape=(256, 256, 3)
    )

    a = tmp_path / "a.png"
    b = tmp_path / "b.png"

    Image.fromarray(image).save(a)
    Image.fromarray(image).save(b)

    with pytest.raises(ValueError, match="128x128"):
        verify_pair(a, b)


def test_explicit_resize(tmp_path):
    image = random_image(
        shape=(256, 256, 3)
    )

    a = tmp_path / "a.png"
    b = tmp_path / "b.png"

    Image.fromarray(image).save(a)
    Image.fromarray(image).save(b)

    result = verify_pair(a, b, resize=True)

    assert result["resized"]
    assert result["status"] == "potential_reuse"
    assert result["analysis_size"] == 128


def test_cli_output(tmp_path):
    image = random_image()

    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    output = tmp_path / "reuse.json"

    Image.fromarray(image).save(a)
    Image.fromarray(image).save(b)

    arguments = [
        str(a),
        str(b),
        "--output",
        str(output),
    ]

    assert main(arguments) == 0

    result = json.loads(
        output.read_text(encoding="utf-8")
    )

    assert result["status"] == "potential_reuse"
    assert result["evidence"] == "potential"

    assert main(arguments) == 1
