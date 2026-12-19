# Validation and reproduction

## Test environment

The development validation was performed on Windows 11 using
Python 3.12, an Intel Core i7-12700H processor and 32 GB RAM.

The laptop also has an NVIDIA RTX 3060 GPU, but the GeoLeak
auditing workflow did not require GPU computation.

The development test suite passed 129 tests in 3.98 seconds.
These are local results. Cross-platform verification is
handled separately by the release test workflow.

## Synthetic dataset

Generate the dataset:

```bash
geoleak demo --output data/geoleak_demo
```

The synthetic dataset includes 11 sample records, nine readable
images, an unreadable image, a missing file and missing metadata.
It also contains exact and perceptual duplicates, overlapping
footprints and geographically close cross-split samples.

The original audit recorded 14 findings.

After spatial splitting, all detected cross-split pair counts
were zero. Three samples remained unassigned because they lacked
sufficient valid information.

## SpaceNet 7

Dataset source:

https://www.spacenet.ai/sn7-challenge/

The SpaceNet dataset is licensed under CC BY-SA 4.0 by SpaceNet
Partners. Obtain the dataset from its official distribution
rather than from this repository.

Download the training archive if not already available:

```bash
aws s3 cp --no-sign-request s3://spacenet-dataset/spacenet/SN7_buildings/tarballs/SN7_buildings_train.tar.gz .
```

Prepare the exact 21-area validation subset:

```bash
python examples/prepare_spacenet7.py --source SN7_buildings_train.tar.gz --output data/processed/spacenet7_audit
```

An extracted training directory can also be used:

```bash
python examples/prepare_spacenet7.py --source data/raw/train --output data/processed/spacenet7_audit
```

The script uses the original GeoTIFF images, excluding masked
variants. It extracts geographic boundaries from raster headers
and writes WGS84 GeoJSON footprints.

June 2018 observations are initially assigned to training and
June 2019 observations to testing. This is an intentionally
constructed experiment, not the official SpaceNet 7 split.

Audit:

```bash
geoleak audit --images data/processed/spacenet7_audit/images --metadata data/processed/spacenet7_audit/metadata.geojson --metric-crs EPSG:6933 --no-proximity --output results/spacenet7_initial
```

Generate suggested splits:

```bash
geoleak split --images data/processed/spacenet7_audit/images --metadata data/processed/spacenet7_audit/metadata.geojson --metric-crs EPSG:6933 --no-proximity --block-size-m 100000 --ratios 0.7 0.15 0.15 --seed 42 --output results/spacenet7_split
```

Re-audit the suggested metadata:

```bash
geoleak audit --images data/processed/spacenet7_audit/images --metadata results/spacenet7_split/suggested_metadata.geojson --metric-crs EPSG:6933 --no-proximity --output results/spacenet7_corrected
```

The global equal-area projection supports the footprint area
analysis. Proximity evaluation was disabled because projected
distances are not uniformly preserved.

The 100,000-metre grid is defined in projected coordinates and
does not imply a guaranteed physical separation buffer.

### Observed results

| Metric | Initial | Corrected |
|---|---:|---:|
| Samples | 42 | 42 |
| Cross-split footprint overlap pairs | 21 | 0 |
| Cross-split potential near-duplicate pairs | 9 | 0 |
| Cross-split exact duplicate pairs | 0 | 0 |
| Unassigned samples | 0 | 0 |

The corrected splits contain 30 training, six validation and
six testing samples.

All original geographic overlap relationships remain present,
but the corresponding samples are assigned to the same split.

## Performance check

The controlled workload contains 1,000 independently generated
64 x 64 RGB images arranged in a 25-by-40 spatial grid.

Footprints are 100 x 100 metres, separated by 20-metre gaps.
Alternating split assignments and a 100-metre proximity
threshold produce 1,935 expected cross-split proximity pairs.

| Quantity | Observed |
|---|---:|
| Expected proximity pairs | 1,935 |
| Detected proximity pairs | 1,935 |
| Audit runtime | 12.90 s |
| Report creation runtime | 0.114 s |
| Throughput | 77.52 images/s |

This is a small-tile CPU workload and does not represent
general throughput for large satellite rasters.

## Complete validation

After preparing both datasets, run:

```bash
python examples/validate_release.py
```

The script repeats the synthetic and SpaceNet 7 experiments,
verifies deterministic assignments and source-file preservation,
and runs the controlled performance workload.

Its generated reports are written to a new directory under
`results/`.

These experiments establish behavior for the tested examples.
They do not establish universal leakage detection accuracy.
