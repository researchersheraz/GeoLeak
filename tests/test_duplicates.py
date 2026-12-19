import shutil
from pathlib import Path

from PIL import Image
from PIL.PngImagePlugin import PngInfo

from geoleak.checks.duplicates import (
    check_exact_duplicates,
    sha256_file,
)
from geoleak.checks.integrity import check_integrity
from geoleak.dataset import load_dataset


def write_metadata(directory, rows):
    path = directory / "metadata.csv"

    path.write_text(
        "sample_id,image_path,split\n" + rows,
        encoding="utf-8",
    )

    return path


def audit_exact(dataset):
    integrity = check_integrity(dataset)

    return check_exact_duplicates(
        dataset,
        integrity.readable_paths,
    )


def test_sha256_known_digest(tmp_path):
    path = tmp_path / "sample.bin"
    path.write_bytes(b"abc")

    assert sha256_file(path) == (
        "ba7816bf8f01cfea414140de5dae2223"
        "b00361a396177a9cb410ff61f20015ad"
    )


def test_cross_split_duplicates(tmp_path):
    Image.new("RGB", (32, 32), "red").save(
        tmp_path / "a.png"
    )

    shutil.copyfile(
        tmp_path / "a.png",
        tmp_path / "b.png",
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,b.png,test\n",
    )

    result = audit_exact(
        load_dataset(tmp_path, metadata)
    )

    assert len(result.findings) == 1

    finding = result.findings[0]

    assert finding.code == "exact_duplicate"
    assert finding.sample_ids == ("001", "002")
    assert finding.details["cross_split"] is True
    assert finding.details["cross_split_pair_count"] == 1
    assert len(result.hashes) == 2


def test_same_file_multiple_splits(tmp_path):
    Image.new("RGB", (32, 32)).save(
        tmp_path / "a.png"
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,a.png,test\n",
    )

    result = audit_exact(
        load_dataset(tmp_path, metadata)
    )

    assert len(result.hashes) == 1
    assert len(result.findings) == 1

    details = result.findings[0].details

    assert details["unique_path_count"] == 1
    assert details["sample_count"] == 2
    assert details["cross_split_pair_count"] == 1


def test_duplicate_group_pair_counts(tmp_path):
    Image.new("RGB", (32, 32)).save(
        tmp_path / "a.png"
    )

    shutil.copyfile(
        tmp_path / "a.png",
        tmp_path / "b.png",
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,b.png,train\n"
        "003,b.png,val\n"
        "004,a.png,\n",
    )

    result = audit_exact(
        load_dataset(tmp_path, metadata)
    )

    details = result.findings[0].details

    assert details["sample_count"] == 4
    assert details["pair_count"] == 6
    assert details["within_split_pair_count"] == 1
    assert details["cross_split_pair_count"] == 2
    assert details["unknown_split_pair_count"] == 3


def test_distinct_images(tmp_path):
    Image.new("RGB", (32, 32), "red").save(
        tmp_path / "a.png"
    )

    Image.new("RGB", (32, 32), "blue").save(
        tmp_path / "b.png"
    )

    result = audit_exact(load_dataset(tmp_path))

    assert len(result.hashes) == 2
    assert not result.findings


def test_same_pixels_different_file_bytes(tmp_path):
    image = Image.new("RGB", (32, 32), "red")

    image.save(tmp_path / "a.png")

    metadata = PngInfo()
    metadata.add_text("description", "Second encoding")

    image.save(
        tmp_path / "b.png",
        pnginfo=metadata,
    )

    result = audit_exact(load_dataset(tmp_path))

    assert result.hashes[Path("a.png")] != (
        result.hashes[Path("b.png")]
    )

    assert not result.findings


def test_unreadable_image_excluded(tmp_path):
    Image.new("RGB", (32, 32)).save(
        tmp_path / "valid.png"
    )

    (tmp_path / "invalid.png").write_bytes(
        b"invalid image"
    )

    result = audit_exact(load_dataset(tmp_path))

    assert set(result.hashes) == {Path("valid.png")}
    assert not result.findings


def test_missing_file_after_integrity_check(tmp_path):
    path = tmp_path / "a.png"
    Image.new("RGB", (32, 32)).save(path)

    dataset = load_dataset(tmp_path)
    integrity = check_integrity(dataset)

    path.unlink()

    result = check_exact_duplicates(
        dataset,
        integrity.readable_paths,
    )

    assert not result.hashes
    assert result.findings[0].code == "image_hash_failed"


def test_duplicates_within_same_split(tmp_path):
    Image.new("RGB", (32, 32)).save(
        tmp_path / "a.png"
    )

    shutil.copyfile(
        tmp_path / "a.png",
        tmp_path / "b.png",
    )

    metadata = write_metadata(
        tmp_path,
        "001,a.png,train\n"
        "002,b.png,train\n",
    )

    result = audit_exact(
        load_dataset(tmp_path, metadata)
    )

    details = result.findings[0].details

    assert details["cross_split"] is False
    assert details["within_split_pair_count"] == 1
    assert details["cross_split_pair_count"] == 0
