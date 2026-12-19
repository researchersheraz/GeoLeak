import random
import shutil

import numpy as np
import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from geoleak.checks import near_duplicates
from geoleak.checks.duplicates import check_exact_duplicates
from geoleak.checks.integrity import check_integrity
from geoleak.checks.near_duplicates import (
    BKTree,
    check_near_duplicates,
)
from geoleak.checks.perceptual import hamming_distance
from geoleak.dataset import load_dataset


def pixels(seed=42):
    return np.random.default_rng(seed).integers(
        20,
        236,
        size=(32, 32),
        dtype=np.uint8,
    )


def write_metadata(directory, rows):
    path = directory / "metadata.csv"

    path.write_text(
        "sample_id,image_path,split\n" + rows,
        encoding="utf-8",
    )

    return path


def exact_result(dataset):
    integrity = check_integrity(dataset)

    return check_exact_duplicates(
        dataset,
        integrity.readable_paths,
    )


def audit_near(dataset, max_distance=4):
    return check_near_duplicates(
        dataset,
        exact_result(dataset),
        max_distance=max_distance,
    )


def test_bk_tree_matches_brute_force():
    rng = random.Random(42)
    base = rng.getrandbits(64)

    entries = [
        (rng.getrandbits(64), f"random-{i}")
        for i in range(100)
    ]

    entries.extend(
        (
            base ^ sum(
                1 << bit
                for bit in rng.sample(
                    range(64),
                    i % 8,
                )
            ),
            f"group-{i % 10}",
        )
        for i in range(80)
    )

    tree = BKTree()

    for value, key in entries:
        tree.add(value, key)

    queries = [
        base,
        base ^ 3,
        *[value for value, _ in entries[:10]],
    ]

    for query in queries:
        for radius in (0, 4, 8, 64):
            expected = {}

            for value, key in entries:
                distance = hamming_distance(
                    query,
                    value,
                )

                if distance <= radius:
                    expected[key] = min(
                        expected.get(key, distance),
                        distance,
                    )

            assert tree.search(query, radius) == expected


def test_empty_index():
    tree = BKTree()

    assert tree.search(0, 4) == {}


def test_invalid_threshold(tmp_path):
    dataset = load_dataset(tmp_path)
    exact = exact_result(dataset)

    for threshold in (-1, 64):
        with pytest.raises(
            ValueError,
            match="0 and 63",
        ):
            check_near_duplicates(
                dataset,
                exact,
                max_distance=threshold,
            )


def test_rotated_image_match(tmp_path):
    original = pixels()

    Image.fromarray(original).save(
        tmp_path / "a.png"
    )

    Image.fromarray(np.rot90(original)).save(
        tmp_path / "b.png"
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,b.png,test\n",
    )

    result = audit_near(
        load_dataset(tmp_path, metadata),
        max_distance=0,
    )

    assert len(result.findings) == 1

    finding = result.findings[0]

    assert finding.code == "near_duplicate"
    assert finding.details["hamming_distance"] == 0
    assert finding.details["cross_split_pair_count"] == 1


def test_exact_duplicates_not_repeated(tmp_path):
    Image.fromarray(pixels()).save(
        tmp_path / "a.png"
    )

    shutil.copyfile(
        tmp_path / "a.png",
        tmp_path / "b.png",
    )

    dataset = load_dataset(tmp_path)
    exact = exact_result(dataset)

    assert exact.findings[0].code == "exact_duplicate"

    result = check_near_duplicates(
        dataset,
        exact,
    )

    assert len(result.hashes) == 1
    assert not result.findings


def test_group_pair_counts(tmp_path):
    image = Image.fromarray(pixels())

    image.save(tmp_path / "a.png")

    info = PngInfo()
    info.add_text("description", "Different file encoding")

    image.save(
        tmp_path / "b.png",
        pnginfo=info,
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,a.png,\n"
        "003,b.png,train\n"
        "004,b.png,val\n",
    )

    result = audit_near(
        load_dataset(tmp_path, metadata)
    )

    assert len(result.findings) == 1

    details = result.findings[0].details

    assert details["pair_count"] == 4
    assert details["within_split_pair_count"] == 1
    assert details["cross_split_pair_count"] == 1
    assert details["unknown_split_pair_count"] == 2


def test_unrelated_images(tmp_path):
    Image.fromarray(pixels(42)).save(
        tmp_path / "a.png"
    )

    Image.fromarray(pixels(99)).save(
        tmp_path / "b.png"
    )

    result = audit_near(
        load_dataset(tmp_path)
    )

    assert len(result.hashes) == 2
    assert not result.findings


def test_low_texture_image_reported(tmp_path):
    Image.new("L", (32, 32), 128).save(
        tmp_path / "uniform.png"
    )

    result = audit_near(
        load_dataset(tmp_path)
    )

    assert not result.hashes

    assert (
        result.findings[0].code
        == "perceptual_hash_skipped"
    )


def test_missing_file_after_exact_hashing(tmp_path):
    path = tmp_path / "a.png"

    Image.fromarray(pixels()).save(path)

    dataset = load_dataset(tmp_path)
    exact = exact_result(dataset)

    path.unlink()

    result = check_near_duplicates(
        dataset,
        exact,
    )

    assert not result.hashes
    assert len(result.findings) == 1

    assert (
        result.findings[0].code
        == "perceptual_hash_skipped"
    )


def test_threshold_respected(tmp_path, monkeypatch):
    Image.fromarray(pixels(42)).save(
        tmp_path / "a.png"
    )

    Image.fromarray(pixels(99)).save(
        tmp_path / "b.png"
    )

    dataset = load_dataset(tmp_path)
    exact = exact_result(dataset)

    def fake_hash(path):
        if path.name == "a.png":
            return (0b000,)

        return (0b111,)

    monkeypatch.setattr(
        near_duplicates,
        "hash_image",
        fake_hash,
    )

    strict = check_near_duplicates(
        dataset,
        exact,
        max_distance=2,
    )

    relaxed = check_near_duplicates(
        dataset,
        exact,
        max_distance=3,
    )

    assert not strict.findings
    assert len(relaxed.findings) == 1

    assert (
        relaxed.findings[0].details["hamming_distance"]
        == 3
    )
