# GeoLeak

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25445247.svg)](https://doi.org/10.5281/zenodo.25445247)
[![PyPI](https://img.shields.io/pypi/v/geoleak)](https://pypi.org/project/geoleak/)
[![Tests](https://github.com/researchersheraz/GeoLeak/actions/workflows/tests.yml/badge.svg)](https://github.com/researchersheraz/GeoLeak/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

GeoLeak is an open-source Python toolkit for auditing geospatial
machine learning datasets. It detects dataset integrity problems,
duplicate imagery, overlapping geographic footprints and potential
spatial dependence between dataset splits.

The toolkit also generates suggested spatially blocked splits and
non-destructive audit reports.

## How GeoLeak works

![GeoLeak dataset auditing workflow](docs/assets/graphical_abstract.png)

## Features

- Image integrity and metadata validation
- Exact duplicate detection using SHA-256
- Perceptual image hashing with orientation-aware comparison
- Geographic footprint overlap analysis
- Cross-split spatial proximity checks
- Spatially blocked split generation
- Interactive, offline HTML reports and structured JSON output
- Command-line and desktop interfaces
- Optional pairwise partial image reuse verification

GeoLeak does not require a GPU, a trained model or an external API.

## Installation

Python 3.12 or newer is required.

### Install from PyPI (recommended)

```bash
python -m pip install geoleak
```

### Launch the desktop interface

```bash
geoleak-gui
```

### Command-line interface

```bash
geoleak --help
```

### Optional image reuse verification

```bash
python -m pip install "geoleak[reuse]"
```

### Install from source

```bash
git clone https://github.com/researchersheraz/GeoLeak.git
cd GeoLeak
python -m pip install .
```

### Development installation

```bash
python -m pip install -e ".[dev]"
```

## Quick start

Generate a small synthetic dataset with deliberately introduced
integrity problems and cross-split risks:

```bash
geoleak demo --output data/geoleak_demo
```

Audit the dataset:

```bash
geoleak audit --images data/geoleak_demo/images --metadata data/geoleak_demo/metadata.csv --input-crs EPSG:32652 --output results/demo_audit
```

Open `results/demo_audit/audit.html` in a web browser.

The JSON report contains the complete machine-readable findings.

### Suggest spatially blocked splits

```bash
geoleak split --images data/geoleak_demo/images --metadata data/geoleak_demo/metadata.csv --input-crs EPSG:32652 --block-size-m 1000 --output results/demo_split
```

This generates:

- `suggested_splits.csv`
- `suggested_metadata.csv`
- `split.json`

The input files are not modified. Re-audit the suggested metadata
to evaluate the remaining cross-split risks.

### Desktop interface

```bash
geoleak-gui
```

Alternatively:

```bash
python -m geoleak.gui
```

Select the image directory, metadata and output directory.
The desktop application uses the same auditing engine as the CLI.

Tkinter is required for the desktop interface. It is not required
to use the command-line interface.

### Example report

An example generated from the synthetic dataset is available in
[examples/demo_report](examples/demo_report/).

Download `audit.html` and `audit.json` into the same directory and
open the HTML file locally.

## Supported datasets

GeoLeak accepts JPEG, PNG and TIFF image directories with optional
CSV or GeoJSON metadata.

Example CSV:

```csv
sample_id,image_path,split,minx,miny,maxx,maxy
001,tile_a.png,train,300000,3900000,300100,3900100
002,tile_b.png,test,300050,3900000,300150,3900100
```

CSV coordinates require an explicitly supplied CRS. GeoJSON
footprints use WGS84 longitude and latitude.

GeoLeak does not automatically infer geographic footprints from
arbitrary images. A reproducible GeoTIFF metadata preparation
example is provided for SpaceNet 7.

See [metadata requirements](docs/metadata.md).

## Validation

The initial release was evaluated using a synthetic dataset and
a subset of SpaceNet 7 containing 42 images from 21 geographic
areas, observed in June 2018 and June 2019.

| Cross-split finding | Synthetic before | Synthetic after | SpaceNet 7 before | SpaceNet 7 after |
|---|---:|---:|---:|---:|
| Exact duplicate pairs | 1 | 0 | 0 | 0 |
| Potential near-duplicate pairs | 2 | 0 | 9 | 0 |
| Footprint overlap pairs | 5 | 0 | 21 | 0 |
| Spatial proximity pairs | 3 | 0 | Not evaluated | Not evaluated |

The SpaceNet 7 experiment uses a deliberately constructed
temporal split, not the official dataset evaluation split.

All 42 satellite images were retained. Source image hashes and
original metadata remained unchanged in both experiments.

A separate controlled test involving 1,000 synthetic 64 x 64
images detected all 1,935 expected proximity pairs in 12.90 seconds
on the development laptop.

These are controlled validation results, not universal accuracy
or performance guarantees.

See [validation methodology and reproduction](docs/validation.md).

## Interpretation and limitations

Matching file fingerprints and overlapping supplied footprints
are different forms of evidence. Perceptual similarity and
geographic proximity identify potential risks requiring review.

Suggested splits group exact duplicates and overlapping footprints,
but do not guarantee that every remaining form of data leakage
has been removed.

GeoLeak should be used alongside knowledge of the dataset,
acquisition process and intended evaluation task.

See [methodology and limitations](docs/methodology.md).

## Optional image reuse verification

Two square images can be compared using overlap-normalized
cross-correlation:

```bash
python -m geoleak.reuse first.png second.png
```

The default threshold was calibrated on 128 x 128 imagery patches.
Larger equal-sized square images require explicit `--resize`.
Scores on resized images are exploratory.

This verifier operates on individual image pairs and is separate
from the main dataset audit.

## Testing

```bash
python -m pytest
```

Tests cover input validation, image integrity, hashing, spatial
analysis, split generation, reporting, GUI task functions and
the optional image reuse verifier.

## License

See [LICENSE](LICENSE) for the software license.

The SpaceNet dataset is separately licensed by SpaceNet Partners.
The repository does not redistribute SpaceNet imagery, annotations
or trained model weights.

## Multispectral GeoTIFFs

GeoLeak supports explicit RGB band selection and intensity
normalization for multispectral and higher bit-depth TIFFs.

For EuroSAT100, use `--rgb-bands 4 3 2 --value-range 0 3000`
with the audit command.

These settings are also available in the desktop interface.
Band indices are one-based and intensity ranges are
dataset-specific.

Perceptual fingerprints represent visual similarity in the
selected channels, not similarity across all spectral bands.

See [EuroSAT100 validation](docs/validation.md) for a
reproducible example.

## Offline geographic visualization

GeoLeak reports include an interactive geographic footprint
preview with bundled Natural Earth country boundaries.

The preview supports zooming, panning, individual sample
selection and a regional overview. Large datasets use a
deterministic, spatially distributed preview of up to 400
footprints, while the full dataset remains subject to audit.

Country context is embedded in the HTML report. No map
server, API key or internet connection is required.

Natural Earth cartographic data is in the public domain.
See `src/geoleak/assets/NATURAL_EARTH.txt` for provenance.

## Citation

If you use GeoLeak in your research, please cite:

Ahmad, S. (2026). GeoLeak: A Dataset Integrity and Data Leakage Auditing Toolkit for Geospatial Machine Learning (Version 0.1.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25445247

### BibTeX

```bibtex
@software{ahmad2026geoleak,
  author    = {Ahmad, Sheraz},
  title     = {GeoLeak: A Dataset Integrity and Data Leakage Auditing Toolkit for Geospatial Machine Learning},
  year      = {2026},
  version   = {0.1.0},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25445247},
  url       = {https://doi.org/10.5281/zenodo.25445247}
}
```