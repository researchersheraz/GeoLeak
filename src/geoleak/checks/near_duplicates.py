from __future__ import annotations

import stat
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from PIL import Image
from rasterio.errors import RasterioError

from geoleak.checks.duplicates import ExactDuplicateResult
from geoleak.checks.perceptual import (
    hamming_distance,
    hash_image,
    validate_tiff_options,
)
from geoleak.models import Dataset, Finding, Sample


DEFAULT_MAX_DISTANCE = 4


@dataclass(slots=True)
class _Node:
    value: int
    keys: set[str] = field(default_factory=set)
    children: dict[int, _Node] = field(default_factory=dict)


class BKTree:
    def __init__(self):
        self.root: _Node | None = None

    def add(self, value: int, key: str) -> None:
        if self.root is None:
            self.root = _Node(value, {key})
            return

        node = self.root

        while True:
            distance = hamming_distance(value, node.value)

            if distance == 0:
                node.keys.add(key)
                return

            if distance not in node.children:
                node.children[distance] = _Node(
                    value,
                    {key},
                )
                return

            node = node.children[distance]

    def search(
        self,
        value: int,
        max_distance: int,
    ) -> dict[str, int]:

        if (
            not isinstance(max_distance, int)
            or not 0 <= max_distance <= 64
        ):
            raise ValueError(
                "Maximum distance must be between 0 and 64"
            )

        matches = {}
        stack = [self.root] if self.root is not None else []

        while stack:
            node = stack.pop()
            distance = hamming_distance(value, node.value)

            if distance <= max_distance:
                for key in node.keys:
                    matches[key] = min(
                        matches.get(key, distance),
                        distance,
                    )

            for edge, child in node.children.items():
                if abs(distance - edge) <= max_distance:
                    stack.append(child)

        return matches


@dataclass(frozen=True, slots=True)
class NearDuplicateResult:
    hashes: dict[str, tuple[int, ...]]
    findings: tuple[Finding, ...]


def near_duplicate_finding(
    first_hash: str,
    second_hash: str,
    first_samples: list[Sample],
    second_samples: list[Sample],
    distance: int,
    max_distance: int,
) -> Finding:

    first_splits = Counter(
        sample.split
        for sample in first_samples
        if sample.split is not None
    )

    second_splits = Counter(
        sample.split
        for sample in second_samples
        if sample.split is not None
    )

    pair_count = (
        len(first_samples) * len(second_samples)
    )

    known_pairs = (
        sum(first_splits.values())
        * sum(second_splits.values())
    )

    within_split_pairs = sum(
        count * second_splits.get(split, 0)
        for split, count in first_splits.items()
    )

    cross_split_pairs = (
        known_pairs - within_split_pairs
    )

    unknown_split_pairs = (
        pair_count - known_pairs
    )

    first_ids = sorted(
        sample.sample_id for sample in first_samples
    )

    second_ids = sorted(
        sample.sample_id for sample in second_samples
    )

    message = (
        "Potential near duplicate: "
        f"perceptual fingerprints differ by {distance} bits"
    )

    if cross_split_pairs:
        message += " across dataset splits"

    return Finding(
        code="near_duplicate",
        message=message,
        sample_ids=tuple(sorted(first_ids + second_ids)),
        details={
            "method": "phash_dct64_d4",
            "evidence": "potential",
            "sha256_a": first_hash,
            "sha256_b": second_hash,
            "sample_ids_a": first_ids,
            "sample_ids_b": second_ids,
            "image_paths_a": sorted({
                sample.image_path.as_posix()
                for sample in first_samples
            }),
            "image_paths_b": sorted({
                sample.image_path.as_posix()
                for sample in second_samples
            }),
            "hamming_distance": distance,
            "max_distance": max_distance,
            "pair_count": pair_count,
            "within_split_pair_count": within_split_pairs,
            "cross_split_pair_count": cross_split_pairs,
            "unknown_split_pair_count": unknown_split_pairs,
            "cross_split": cross_split_pairs > 0,
        },
    )


def check_near_duplicates(
    dataset: Dataset,
    exact: ExactDuplicateResult,
    *,
    max_distance: int = DEFAULT_MAX_DISTANCE,
    rgb_bands: tuple[int, int, int] | None = None,
    value_range: tuple[float, float] | None = None,
) -> NearDuplicateResult:
    validate_tiff_options(rgb_bands, value_range)


    if (
        not isinstance(max_distance, int)
        or not 0 <= max_distance <= 63
    ):
        raise ValueError(
            "Maximum distance must be between 0 and 63"
        )

    root = dataset.image_root.resolve()
    groups = defaultdict(list)

    for sample in dataset.samples:
        digest = exact.hashes.get(sample.image_path)

        if digest is not None:
            groups[digest].append(sample)

    tree = BKTree()
    hashes = {}
    findings = []

    for digest, samples in sorted(groups.items()):
        relative = min(
            (sample.image_path for sample in samples),
            key=lambda path: path.as_posix(),
        )

        path = root / relative

        try:
            resolved = path.resolve(strict=True)

            if (
                relative.is_absolute()
                or not resolved.is_relative_to(root)
            ):
                raise ValueError(
                    "Image path is outside the dataset directory"
                )

            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError("Image is not a regular file")

            if rgb_bands is None and value_range is None:
                fingerprints = hash_image(path)
            else:
                fingerprints = hash_image(
                    path,
                    rgb_bands=rgb_bands,
                    value_range=value_range,
                )

        except (
            OSError,
            RasterioError,
            ValueError,
            RuntimeError,
            SyntaxError,
            OverflowError,
            MemoryError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            findings.append(Finding(
                code="perceptual_hash_skipped",
                message=str(exc),
                sample_ids=tuple(sorted(
                    sample.sample_id
                    for sample in samples
                )),
                details={
                    "sha256": digest,
                    "image_path": relative.as_posix(),
                },
            ))
            continue

        hashes[digest] = fingerprints
        matches = {}

        for fingerprint in fingerprints:
            candidates = tree.search(
                fingerprint,
                max_distance,
            )

            for other_digest, distance in candidates.items():
                matches[other_digest] = min(
                    matches.get(other_digest, distance),
                    distance,
                )

        for other_digest, distance in sorted(matches.items()):
            findings.append(
                near_duplicate_finding(
                    other_digest,
                    digest,
                    groups[other_digest],
                    samples,
                    distance,
                    max_distance,
                )
            )

        for fingerprint in fingerprints:
            tree.add(fingerprint, digest)

    return NearDuplicateResult(
        hashes=hashes,
        findings=tuple(findings),
    )
