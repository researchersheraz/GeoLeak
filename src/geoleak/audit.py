from dataclasses import dataclass
from pathlib import Path

from pyproj import CRS

from geoleak.checks.duplicates import (
    ExactDuplicateResult,
    check_exact_duplicates,
)
from geoleak.checks.integrity import (
    IntegrityResult,
    check_integrity,
)
from geoleak.checks.near_duplicates import (
    NearDuplicateResult,
    check_near_duplicates,
)
from geoleak.checks.spatial import (
    SpatialResult,
    check_spatial,
)
from geoleak.dataset import load_dataset
from geoleak.models import Dataset, Finding


@dataclass(frozen=True, slots=True)
class AuditResult:
    dataset: Dataset
    integrity: IntegrityResult
    exact: ExactDuplicateResult
    near: NearDuplicateResult
    spatial: SpatialResult
    max_distance: int = 4
    proximity_m: float | None = 100.0

    @property
    def findings(self) -> tuple[Finding, ...]:
        return (
            self.dataset.findings
            + self.integrity.findings
            + self.exact.findings
            + self.near.findings
            + self.spatial.findings
        )


def audit_dataset(
    dataset: Dataset,
    *,
    metric_crs: str | CRS | None = None,
    max_distance: int = 4,
    proximity_m: float | None = 100.0,
) -> AuditResult:

    integrity = check_integrity(dataset)

    exact = check_exact_duplicates(
        dataset,
        integrity.readable_paths,
    )

    near = check_near_duplicates(
        dataset,
        exact,
        max_distance=max_distance,
    )

    spatial = check_spatial(
        dataset,
        metric_crs=metric_crs,
        proximity_m=proximity_m,
        eligible_paths=integrity.readable_paths,
    )

    return AuditResult(
        dataset=dataset,
        integrity=integrity,
        exact=exact,
        near=near,
        spatial=spatial,
        max_distance=max_distance,
        proximity_m=proximity_m,
    )


def run_audit(
    images: str | Path,
    metadata: str | Path | None = None,
    *,
    input_crs: str | None = None,
    metric_crs: str | CRS | None = None,
    max_distance: int = 4,
    proximity_m: float | None = 100.0,
) -> AuditResult:

    dataset = load_dataset(
        images,
        metadata,
        input_crs=input_crs,
    )

    return audit_dataset(
        dataset,
        metric_crs=metric_crs,
        max_distance=max_distance,
        proximity_m=proximity_m,
    )
