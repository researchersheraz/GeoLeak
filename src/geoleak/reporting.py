import csv

import io

import json
import os
import re

from collections import Counter

from pathlib import Path



from jinja2 import Environment, PackageLoader, select_autoescape

from shapely.geometry import mapping



from geoleak import __version__

from geoleak.audit import AuditResult
from geoleak.basemap import (
    basemap_preview, preview_transform,
)

from geoleak.models import Dataset, Finding

from geoleak.splitting import SplitResult





SCHEMA_VERSION = "1.0"



CLASSIFICATIONS = {

    "exact_duplicate": (

        "confirmed", "Matching file fingerprints"

    ),

    "footprint_overlap": (

        "confirmed", "Overlapping supplied footprints"

    ),

    "near_duplicate": (

        "potential", "Potential near duplicate"

    ),

    "spatial_proximity": (

        "potential", "Potential spatial dependence"

    ),

    "missing_file": (

        "issue", "Missing file"

    ),

    "empty_file": (

        "issue", "Empty file"

    ),

    "unreadable_image": (

        "issue", "Unreadable image"

    ),

    "format_mismatch": (

        "issue", "Image format mismatch"

    ),

    "image_not_checked": (

        "skipped", "Image not evaluated"

    ),

    "perceptual_hash_skipped": (

        "skipped", "Perceptual hash unavailable"

    ),

    "spatial_check_skipped": (

        "skipped", "Spatial checks unavailable"

    ),

    "spatial_projection_failed": (

        "skipped", "Projection failed"

    ),

    "spatial_pair_failed": (

        "skipped", "Spatial pair not evaluated"

    ),

}





def crs_name(crs):

    return crs.to_string() if crs is not None else None





def path_redactions(dataset):
    roots = [
        (dataset.image_root.resolve(), "[image directory]"),
    ]

    if dataset.metadata_path is not None:
        metadata = dataset.metadata_path.resolve()

        roots.extend([
            (metadata, "[metadata file]"),
            (metadata.parent, "[metadata directory]"),
        ])

    patterns = {}

    for path, label in roots:
        if path == Path(path.anchor):
            continue

        variants = {
            str(path),
            path.as_posix(),
            str(path).replace("\\", "\\\\"),
        }

        for value in variants:
            patterns[value] = label

    flags = re.IGNORECASE if os.name == "nt" else 0

    return tuple(
        (re.compile(re.escape(value), flags), patterns[value])
        for value in sorted(patterns, key=len, reverse=True)
    )


def redact_paths(value, redactions):
    if isinstance(value, str):
        for pattern, replacement in redactions:
            value = pattern.sub(replacement, value)

        return value

    if isinstance(value, dict):
        return {
            key: redact_paths(item, redactions)
            for key, item in value.items()
        }

    if isinstance(value, (tuple, list)):
        return [
            redact_paths(item, redactions)
            for item in value
        ]

    return value


def finding_record(finding: Finding, redactions=()) -> dict:

    classification, label = CLASSIFICATIONS.get(

        finding.code,

        ("review", "Review required"),

    )



    return {

        "code": finding.code,

        "message": redact_paths(finding.message, redactions),

        "sample_ids": list(finding.sample_ids),

        "classification": classification,

        "classification_label": label,

        "details": redact_paths(finding.details, redactions),

    }





def summarize_findings(findings) -> dict:

    counts = Counter()

    cross_split = Counter()



    for finding in findings:

        counts[finding.code] += 1



        pairs = finding.details.get(

            "cross_split_pair_count",

            0,

        )



        if pairs:

            cross_split[finding.code] += pairs



    return {

        "finding_count": sum(counts.values()),

        "finding_counts": dict(sorted(counts.items())),

        "cross_split_pairs": dict(sorted(cross_split.items())),

    }





def build_audit_report(result: AuditResult) -> dict:

    dataset = result.dataset
    redactions = path_redactions(dataset)



    splits = Counter(

        sample.split

        for sample in dataset.samples

        if sample.split is not None

    )



    coverage = {

        "samples": len(dataset.samples),

        "image_paths": len({

            sample.image_path

            for sample in dataset.samples

        }),

        "readable_paths": len(

            result.integrity.readable_paths

        ),

        "hashed_paths": len(result.exact.hashes),

        "distinct_content_groups": len(

            set(result.exact.hashes.values())

        ),

        "perceptual_hashed_groups": len(

            result.near.hashes

        ),

        "supplied_footprints": sum(

            sample.footprint is not None

            for sample in dataset.samples

        ),

        "projected_footprints": len(

            result.spatial.footprints

        ),

    }



    return {

        "schema_version": SCHEMA_VERSION,

        "geoleak_version": __version__,

        "report_type": "dataset_audit",

        "dataset": {

            "image_directory": dataset.image_root.name,

            "metadata": (

                dataset.metadata_path.name

                if dataset.metadata_path

                else None

            ),

            "input_crs": crs_name(dataset.crs),

            "metric_crs": crs_name(result.spatial.crs),

        },

        "settings": {

            "max_hamming_distance": result.max_distance,
            "rgb_bands": (
                list(result.rgb_bands)
                if result.rgb_bands is not None else None
            ),
            "value_range": (
                list(result.value_range)
                if result.value_range is not None else None
            ),

            "proximity_m": result.proximity_m,

        },

        "coverage": coverage,

        "split_counts": dict(sorted(splits.items())),

        "unknown_split_count": (

            len(dataset.samples) - sum(splits.values())

        ),

        "summary": summarize_findings(result.findings),

        "findings": [

            finding_record(finding, redactions)

            for finding in result.findings

        ],

    }





def _preview_ids(footprints, limit):
    """Select a bounded, spatially distributed preview."""
    ids = sorted(footprints)

    if limit <= 0:
        return []

    if len(ids) <= limit:
        return ids

    bounds = {key: footprints[key].bounds for key in ids}

    minx = min(b[0] for b in bounds.values())
    miny = min(b[1] for b in bounds.values())
    maxx = max(b[2] for b in bounds.values())
    maxy = max(b[3] for b in bounds.values())

    extremes = (
        min(ids, key=lambda key: bounds[key][0]),
        min(ids, key=lambda key: bounds[key][1]),
        max(ids, key=lambda key: bounds[key][2]),
        max(ids, key=lambda key: bounds[key][3]),
    )

    selected = set()

    for key in extremes:
        if len(selected) == limit:
            break
        selected.add(key)

    side = max(1, int(limit ** 0.5))
    span_x = max(maxx - minx, 1e-9)
    span_y = max(maxy - miny, 1e-9)

    cells = {}

    for key in ids:
        if key in selected:
            continue

        x1, y1, x2, y2 = bounds[key]

        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2

        col = min(
            side - 1,
            int(side * (cx - minx) / span_x)
        )

        row = min(
            side - 1,
            int(side * (cy - miny) / span_y)
        )

        cells.setdefault((row, col), []).append(key)

    active = [iter(cells[cell]) for cell in sorted(cells)]

    while active and len(selected) < limit:
        remaining = []

        for cell in active:
            key = next(cell, None)

            if key is None:
                continue

            selected.add(key)

            if len(selected) == limit:
                break

            remaining.append(cell)

        active = remaining

    return sorted(selected)


def footprint_preview(

    result: AuditResult,

    limit: int = 400,

) -> list[dict]:



    footprints = result.spatial.footprints

    ids = _preview_ids(footprints, limit)



    if not ids:

        return []



    samples = {

        sample.sample_id: sample

        for sample in result.dataset.samples

    }



    bounds = [

        footprints[sample_id].bounds

        for sample_id in ids

    ]



    minx = min(b[0] for b in bounds)

    miny = min(b[1] for b in bounds)

    maxx = max(b[2] for b in bounds)

    maxy = max(b[3] for b in bounds)



    point = preview_transform((minx, miny, maxx, maxy))

    colors = {

        "train": "#2563eb",

        "val": "#d97706",

        "test": "#059669",

    }



    def ring_path(ring):
        return "M " + " L ".join(
            f"{x:.6f} {y:.6f}"
            for x, y in (
                point(x, y) for x, y in ring.coords
            )
        ) + " Z"

    preview = []



    for sample_id in ids:

        geometry = footprints[sample_id]



        polygons = (

            [geometry]

            if geometry.geom_type == "Polygon"

            else list(geometry.geoms)

        )



        paths = []



        for polygon in polygons:

            paths.append(

                ring_path(polygon.exterior)

            )



            paths.extend(

                ring_path(ring)

                for ring in polygon.interiors

            )



        split = samples[sample_id].split



        preview.append({

            "sample_id": sample_id,

            "split": split or "unknown",

            "color": colors.get(split, "#64748b"),

            "path": " ".join(paths),

        })



    return preview





def json_text(data) -> str:

    return json.dumps(

        data,

        indent=2,

        ensure_ascii=False,

        allow_nan=False,

    ) + "\n"





def csv_text(headers, rows) -> str:

    stream = io.StringIO(newline="")



    writer = csv.writer(

        stream,

        lineterminator="\n",

    )



    writer.writerow(headers)

    writer.writerows(rows)



    return stream.getvalue()





def write_outputs(

    output: str | Path,

    image_root: Path,

    contents: dict[str, str],

) -> tuple[Path, ...]:



    directory = Path(output).resolve()



    if directory.is_relative_to(image_root.resolve()):

        raise ValueError(

            "Output directory must be outside the image directory"

        )



    paths = [

        directory / name

        for name in contents

    ]



    existing = [

        path for path in paths

        if path.exists() or path.is_symlink()

    ]



    if existing:

        raise FileExistsError(

            "Refusing to overwrite existing outputs: "

            + ", ".join(str(path) for path in existing)

        )



    directory.mkdir(parents=True, exist_ok=True)



    for name, content in contents.items():

        with (directory / name).open(

            "x",

            encoding="utf-8",

            newline="\n",

        ) as f:

            f.write(content)



    return tuple(paths)





def write_audit_reports(

    result: AuditResult,

    output: str | Path,

) -> tuple[Path, ...]:



    report = build_audit_report(result)



    environment = Environment(

        loader=PackageLoader("geoleak", "templates"),

        autoescape=select_autoescape(["html"]),

    )



    template = environment.get_template(

        "report.html"

    )



    preview = footprint_preview(result)
    html = template.render(

        report=report,

        preview=preview,
        basemap=basemap_preview(result, preview),

    )



    return write_outputs(

        output,

        result.dataset.image_root,

        {

            "audit.json": json_text(report),

            "audit.html": html,

        },

    )





def suggested_metadata(

    dataset: Dataset,

    result: SplitResult,

) -> tuple[str, str]:



    is_geojson = (

        dataset.metadata_path is not None

        and dataset.metadata_path.suffix.lower()

        in {".json", ".geojson"}

    )



    if is_geojson:

        features = []



        for sample in dataset.samples:

            features.append({

                "type": "Feature",

                "properties": {

                    "sample_id": sample.sample_id,

                    "image_path": sample.image_path.as_posix(),

                    "split": result.assignments[sample.sample_id],

                    "original_split": sample.split,

                },

                "geometry": (

                    mapping(sample.footprint)

                    if sample.footprint is not None

                    else None

                ),

            })



        document = {

            "type": "FeatureCollection",

            "features": features,

        }



        return (

            "suggested_metadata.geojson",

            json_text(document),

        )



    rows = []



    for sample in dataset.samples:

        bounds = (

            sample.footprint.bounds

            if sample.footprint is not None

            else ("", "", "", "")

        )



        rows.append([

            sample.sample_id,

            sample.image_path.as_posix(),

            result.assignments[sample.sample_id],

            sample.split,

            *bounds,

        ])



    return (

        "suggested_metadata.csv",

        csv_text(

            [

                "sample_id", "image_path", "split",

                "original_split",

                "minx", "miny", "maxx", "maxy",

            ],

            rows,

        ),

    )





def write_split_reports(

    dataset: Dataset,

    result: SplitResult,

    output: str | Path,

) -> tuple[Path, ...]:



    rows = [

        [

            sample.sample_id,

            sample.image_path.as_posix(),

            sample.split,

            result.assignments[sample.sample_id],

        ]

        for sample in dataset.samples

    ]



    metadata_name, metadata_content = suggested_metadata(

        dataset,

        result,

    )



    redactions = path_redactions(dataset)
    summary = {

        "schema_version": SCHEMA_VERSION,

        "geoleak_version": __version__,

        "report_type": "split_suggestion",

        "input_crs": crs_name(dataset.crs),

        "metric_crs": crs_name(result.crs),

        "block_size_m": result.block_size_m,

        "seed": result.seed,

        "proximity_m": result.proximity_m,

        "group_count": result.group_count,

        "counts": result.counts,

        "requested_ratios": result.requested_ratios,

        "achieved_ratios": result.achieved_ratios,

        "suggested_metadata": metadata_name,

        "summary": summarize_findings(result.findings),

        "findings": [

            finding_record(finding, redactions)

            for finding in result.findings

        ],

    }



    return write_outputs(

        output,

        dataset.image_root,

        {

            "suggested_splits.csv": csv_text(

                [

                    "sample_id",

                    "image_path",

                    "original_split",

                    "split",

                ],

                rows,

            ),

            metadata_name: metadata_content,

            "split.json": json_text(summary),

        },

    )
