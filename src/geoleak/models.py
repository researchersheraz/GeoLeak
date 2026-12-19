from dataclasses import dataclass, field
from pathlib import Path

from pyproj import CRS
from shapely.geometry.base import BaseGeometry


@dataclass(frozen=True, slots=True)
class Sample:
    sample_id: str
    image_path: Path
    split: str | None = None
    footprint: BaseGeometry | None = None


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    message: str
    sample_ids: tuple[str, ...] = ()
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Dataset:
    image_root: Path
    samples: tuple[Sample, ...]
    metadata_path: Path | None = None
    crs: CRS | None = None
    findings: tuple[Finding, ...] = ()
