import math
import random
from collections import defaultdict
from dataclasses import dataclass, replace

from pyproj import CRS
from shapely.errors import ShapelyError

from geoleak.checks.duplicates import ExactDuplicateResult
from geoleak.checks.spatial import (
    candidate_pairs,
    prepare_spatial,
    spatial_findings,
    validate_proximity,
)
from geoleak.models import Dataset, Finding


SPLIT_NAMES = ("train", "val", "test")


@dataclass(frozen=True, slots=True)
class SplitResult:
    assignments: dict[str, str | None]
    counts: dict[str, int]
    requested_ratios: dict[str, float]
    achieved_ratios: dict[str, float]
    crs: CRS | None
    block_size_m: float
    group_count: int
    findings: tuple[Finding, ...]
    seed: int = 42
    proximity_m: float | None = 100.0


class DisjointSet:
    def __init__(self, keys):
        self.parent = {key: key for key in keys}
        self.size = {key: 1 for key in keys}

    def find(self, key):
        while self.parent[key] != key:
            self.parent[key] = self.parent[
                self.parent[key]
            ]
            key = self.parent[key]

        return key

    def union(self, first, second):
        a = self.find(first)
        b = self.find(second)

        if a == b:
            return

        if self.size[a] < self.size[b]:
            a, b = b, a

        self.parent[b] = a
        self.size[a] += self.size[b]


def validate_ratios(ratios):
    if (
        len(ratios) != 3
        or any(
            not math.isfinite(value) or value < 0
            for value in ratios
        )
        or not math.isclose(
            sum(ratios),
            1.0,
            rel_tol=0,
            abs_tol=1e-9,
        )
    ):
        raise ValueError(
            "Three non-negative split ratios must sum to one"
        )


def build_groups(
    dataset: Dataset,
    exact: ExactDuplicateResult,
    footprints,
    block_size_m: float,
) -> list[list[str]]:

    ids = sorted(footprints)
    components = DisjointSet(ids)

    blocks = {}
    duplicates = {}

    samples = {
        sample.sample_id: sample
        for sample in dataset.samples
    }

    for sample_id in ids:
        centroid = footprints[sample_id].centroid

        block = (
            math.floor(centroid.x / block_size_m),
            math.floor(centroid.y / block_size_m),
        )

        if block in blocks:
            components.union(
                sample_id,
                blocks[block],
            )
        else:
            blocks[block] = sample_id

        sample = samples[sample_id]
        digest = exact.hashes[sample.image_path]

        if digest in duplicates:
            components.union(
                sample_id,
                duplicates[digest],
            )
        else:
            duplicates[digest] = sample_id

    for first_id, second_id, first, second in candidate_pairs(
        footprints
    ):
        try:
            if first.intersection(second).area > 0:
                components.union(
                    first_id,
                    second_id,
                )

        except ShapelyError as exc:
            raise ValueError(
                "Cannot safely assign an unevaluated "
                "footprint pair to different splits"
            ) from exc

    groups = defaultdict(list)

    for sample_id in ids:
        root = components.find(sample_id)
        groups[root].append(sample_id)

    return list(groups.values())


def generate_spatial_splits(
    dataset: Dataset,
    exact: ExactDuplicateResult,
    *,
    block_size_m: float = 1000.0,
    ratios: tuple[float, float, float] = (0.70, 0.15, 0.15),
    seed: int = 42,
    metric_crs: str | CRS | None = None,
    proximity_m: float | None = 100.0,
) -> SplitResult:

    if (
        not math.isfinite(block_size_m)
        or block_size_m <= 0
    ):
        raise ValueError(
            "Block size must be finite and positive"
        )

    validate_ratios(ratios)
    validate_proximity(proximity_m)

    requested = dict(zip(SPLIT_NAMES, ratios))

    prepared = prepare_spatial(
        dataset,
        metric_crs=metric_crs,
        eligible_paths=exact.hashes.keys(),
    )

    findings = list(prepared.findings)

    assignments = {
        sample.sample_id: None
        for sample in dataset.samples
    }

    counts = {
        split: 0
        for split in SPLIT_NAMES
    }

    groups = build_groups(
        dataset,
        exact,
        prepared.footprints,
        block_size_m,
    )

    rng = random.Random(seed)

    rng.shuffle(groups)
    groups.sort(key=len, reverse=True)

    total = len(prepared.footprints)

    targets = {
        split: requested[split] * total
        for split in SPLIT_NAMES
    }

    active = [
        split
        for split in SPLIT_NAMES
        if requested[split] > 0
    ]

    for index, group in enumerate(groups):
        remaining = len(groups) - index

        empty = [
            split for split in active
            if counts[split] == 0
        ]

        choices = (
            empty
            if empty and remaining == len(empty)
            else active
        )

        destination = max(
            choices,
            key=lambda split: (
                targets[split] - counts[split]
            ),
        )

        for sample_id in group:
            assignments[sample_id] = destination

        counts[destination] += len(group)

    achieved = {
        split: counts[split] / total if total else 0.0
        for split in SPLIT_NAMES
    }

    unassigned = sorted(
        sample_id
        for sample_id, split in assignments.items()
        if split is None
    )

    counts["unassigned"] = len(unassigned)

    if unassigned:
        findings.append(Finding(
            "split_unassigned",
            "Samples without a verified readable file, hash "
            "or valid projected footprint were not assigned",
            tuple(unassigned),
            {"sample_count": len(unassigned)},
        ))

    if total and (
        any(
            abs(achieved[split] - requested[split]) > 0.05
            for split in SPLIT_NAMES
        )
        or any(counts[split] == 0 for split in active)
    ):
        findings.append(Finding(
            "split_ratio_deviation",
            "Spatial and duplicate groups prevent the "
            "requested split proportions",
            details={
                "requested_ratios": requested,
                "achieved_ratios": achieved,
                "group_count": len(groups),
            },
        ))

    proposed = replace(
        dataset,
        samples=tuple(
            replace(
                sample,
                split=assignments[sample.sample_id],
            )
            for sample in dataset.samples
        ),
    )

    findings.extend(
        spatial_findings(
            proposed,
            prepared.footprints,
            proximity_m=proximity_m,
            cross_split_only=True,
        )
    )

    return SplitResult(
        assignments=assignments,
        counts=counts,
        requested_ratios=requested,
        achieved_ratios=achieved,
        crs=prepared.crs,
        block_size_m=block_size_m,
        group_count=len(groups),
        findings=tuple(findings),
        seed=seed,
        proximity_m=proximity_m,
    )
