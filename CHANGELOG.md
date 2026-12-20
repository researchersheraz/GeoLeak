# Changelog

## 0.1.0 - 2026-12-20

Initial release.

### Added

- Offline geographic basemap with country labels.
- Responsive footprint visualization and regional overview.
- Deterministic spatial sampling for large previews.

- CSV and GeoJSON dataset metadata support.
- Image integrity and metadata validation.
- SHA-256 exact duplicate detection.
- Orientation-aware perceptual image hashing.
- Geographic footprint overlap and spatial proximity analysis.
- Deterministic spatially blocked split suggestions.
- Offline HTML and JSON audit reports.
- Command-line and responsive desktop interfaces.
- Multispectral TIFF band selection and normalization.
- Reproducible EuroSAT100 validation examples.
- Optional pairwise image reuse verification.
- Synthetic dataset generation.
- Reproducible SpaceNet 7 validation example.
- Automated tests and cross-platform CI workflow.

### Validation

- 167 automated tests passed on the development laptop.
- EuroSAT100 multispectral and controlled defect tests passed.
- EuroSAT100 spatial split correction verified.
- Synthetic dataset and SpaceNet 7 split validation completed.
- Source image hashes and metadata remained unchanged.
- A controlled 1,000-image test detected all 1,935 expected
  cross-split proximity pairs.

### Known limitations

- Country boundaries are generalized and may be clipped.
- Displayed marker groups are not leakage findings.

- Perceptual similarity and spatial proximity are potential
  risk indicators, not proven leakage.
- Suggested splits do not guarantee leakage-free evaluation.
- Geographic analysis depends on valid supplied footprints
  and an appropriate coordinate reference system.
- Partial image reuse verification operates on individual pairs.
- Large-image downsampling results are exploratory.
