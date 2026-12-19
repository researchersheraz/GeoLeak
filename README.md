# GeoLeak

Dataset integrity and data leakage auditing for geospatial
machine learning.

## Development status

GeoLeak is under active development. The initial package
currently provides a command-line interface foundation.

## Planned features

- Dataset integrity checks
- Exact and near-duplicate detection
- Geographic footprint overlap detection
- Cross-split spatial proximity analysis
- Optional partial image reuse verification
- Spatially blocked dataset splitting
- HTML and JSON audit reports
- Desktop graphical interface

## Development installation

```bash
python -m pip install -e ".[dev]"
```

## Tests

```bash
python -m pytest
```

## License

MIT
