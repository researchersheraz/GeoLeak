import hashlib
import stat
from collections import Counter, defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from math import comb
from pathlib import Path

from geoleak.models import Dataset, Finding, Sample


CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class ExactDuplicateResult:
    hashes: dict[Path, str]
    findings: tuple[Finding, ...]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            digest.update(chunk)

    return digest.hexdigest()


def duplicate_group(
    digest: str,
    samples: list[Sample],
) -> Finding:

    split_counts = Counter(
        sample.split
        for sample in samples
        if sample.split is not None
    )

    sample_count = len(samples)
    known_count = sum(split_counts.values())

    pair_count = comb(sample_count, 2)
    known_pairs = comb(known_count, 2)

    within_split_pairs = sum(
        comb(count, 2)
        for count in split_counts.values()
    )

    cross_split_pairs = known_pairs - within_split_pairs
    unknown_split_pairs = pair_count - known_pairs

    image_paths = sorted({
        sample.image_path.as_posix()
        for sample in samples
    })

    message = (
        f"{sample_count} samples share an identical "
        "SHA-256 file fingerprint"
    )

    if cross_split_pairs:
        message += " across dataset splits"

    return Finding(
        code="exact_duplicate",
        message=message,
        sample_ids=tuple(
            sorted(sample.sample_id for sample in samples)
        ),
        details={
            "method": "sha256",
            "sha256": digest,
            "image_paths": image_paths,
            "unique_path_count": len(image_paths),
            "sample_count": sample_count,
            "split_counts": dict(sorted(split_counts.items())),
            "unknown_split_count": sample_count - known_count,
            "pair_count": pair_count,
            "within_split_pair_count": within_split_pairs,
            "cross_split_pair_count": cross_split_pairs,
            "unknown_split_pair_count": unknown_split_pairs,
            "cross_split": cross_split_pairs > 0,
        },
    )


def check_exact_duplicates(
    dataset: Dataset,
    readable_paths: Collection[Path],
) -> ExactDuplicateResult:

    root = dataset.image_root.resolve()
    eligible = set(readable_paths)

    records = defaultdict(list)

    for sample in dataset.samples:
        if sample.image_path in eligible:
            records[sample.image_path].append(sample)

    hashes = {}
    groups = defaultdict(list)
    findings = []

    for relative, samples in sorted(
        records.items(),
        key=lambda item: item[0].as_posix(),
    ):
        try:
            path = (root / relative).resolve(strict=True)

            if (
                relative.is_absolute()
                or not path.is_relative_to(root)
            ):
                raise ValueError(
                    "Image path is outside the dataset directory"
                )

            info = path.stat()

            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Image is not a regular file")

            if info.st_size == 0:
                raise ValueError("Image file is empty")

            digest = sha256_file(path)

        except (OSError, ValueError, RuntimeError) as exc:
            findings.append(Finding(
                code="image_hash_failed",
                message=f"Image could not be hashed: {exc}",
                sample_ids=tuple(
                    sample.sample_id for sample in samples
                ),
                details={
                    "image_path": relative.as_posix(),
                },
            ))
            continue

        hashes[relative] = digest
        groups[digest].extend(samples)

    for digest, samples in sorted(groups.items()):
        if len(samples) > 1:
            findings.append(
                duplicate_group(digest, samples)
            )

    return ExactDuplicateResult(
        hashes=hashes,
        findings=tuple(findings),
    )
