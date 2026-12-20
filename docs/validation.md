# Validation and reproduction

## Test environment

The development validation was performed on Windows 11 using
Python 3.12, an Intel Core i7-12700H processor and 32 GB RAM.

The laptop also has an NVIDIA RTX 3060 GPU, but the GeoLeak
auditing workflow did not require GPU computation.

The final development test suite passed 167 tests in 4.90 seconds.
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

## EuroSAT100 final validation

EuroSAT100 is a tutorial subset of EuroSAT distributed
through TorchGeo.

- Source: https://github.com/phelber/EuroSAT
- Downloads: https://huggingface.co/datasets/torchgeo/eurosat

No dataset imagery is redistributed in this repository.

### Original dataset

| Check | Result |
|---|---:|
| Readable images | 100/100 |
| File hashes | 100/100 |
| Geographic footprints | 100/100 |
| Perceptual fingerprints | 97/100 |
| Low-texture skips | 3 |

Settings: RGB bands 4, 3, 2; value range 0 to 3000;
Hamming threshold 4; metric CRS EPSG:3035.
Proximity was disabled.

### Controlled defect detection

| Check | Expected | Detected |
|---|---:|---:|
| Samples | 102 | 102 |
| Readable images | 101 | 101 |
| Corrupted images | 1 | 1 |
| Missing metadata | 1 | 1 |
| Cross-split exact duplicate pairs | 1 | 1 |
| Cross-split near-duplicate pairs | 1 | 1 |
| Cross-split footprint overlap pairs | 2 | 2 |

The re-encoded image produced a Hamming distance of zero.
The overlapping footprint pairs had an IoU of 1.0.

### Local proximity validation

Two non-overlapping crops were assigned to different
splits. Using EPSG:32631 and a 100 m proximity threshold,
GeoLeak detected one pair separated by 39.9956 m.

### Suggested split verification

| Cross-split finding | Before | After |
|---|---:|---:|
| Exact duplicates | 1 | 0 |
| Near duplicates | 1 | 0 |
| Footprint overlaps | 2 | 0 |

The resulting allocation contained 70 training, 15
validation and 15 test samples, with two unassigned samples.

The near-duplicate pair was grouped through its overlapping
footprints. General near-duplicate removal is not guaranteed.

### Reproducibility

Download EuroSAT100.zip and the three eurosat-100 split
manifests from the TorchGeo dataset repository linked above.

Place the archive in data/final_test, extract it to
data/final_test/eurosat100, and save the manifests as
train.txt, val.txt and test.txt in data/final_test.

Run the following preparation scripts from the repository
root using a configured Python environment:

    python examples/prepare_eurosat100.py
    python examples/prepare_eurosat100_challenge.py

Use fresh output directories. The scripts preserve the
original imagery and create separate controlled fixtures.

These results demonstrate functional correctness on the
tested cases, not universal detection accuracy.

## Geographic visualization validation

| Dataset | Projected footprints | Displayed footprints |
|---|---:|---:|
| Synthetic demonstration | 8 | 8 |
| Large synthetic dataset | 1000 | 400 |
| EuroSAT100 | 100 | 100 |

The EuroSAT100 audit retained 100 readable images,
100 file hashes and 97 perceptual fingerprints.

The updated reports were inspected for adaptive geometry,
spatial sampling, country context and marker visibility.

The generated EuroSAT100 HTML report contains embedded
country geometry and no external script or stylesheet
dependencies.

Six additional tests cover country data availability,
preview coordinates, regional mapping, European coverage
and fallback behavior when map context is unavailable.
