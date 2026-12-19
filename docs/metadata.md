# Dataset metadata

## Image directory

Image paths are relative to the selected image directory.

Supported extensions:

- `.jpg` and `.jpeg`
- `.png`
- `.tif` and `.tiff`

Nested image directories are supported.

The dataset loader reports missing referenced images and images
without corresponding metadata. Absolute image paths and paths
outside the dataset directory are not supported.

## CSV format

Required columns:

| Column | Description |
|---|---|
| `sample_id` | Unique sample identifier |
| `image_path` | Image path relative to the image directory |
| `split` | Dataset split, such as train, val or test |

Optional geographic columns:

| Column | Description |
|---|---|
| `minx` | Minimum x coordinate |
| `miny` | Minimum y coordinate |
| `maxx` | Maximum x coordinate |
| `maxy` | Maximum y coordinate |

Supply all four coordinates for a geographic footprint.

Example:

```csv
sample_id,image_path,split,minx,miny,maxx,maxy
001,region_a/tile_001.png,train,300000,3900000,300100,3900100
002,region_a/tile_002.png,test,300050,3900000,300150,3900100
```

Use `--input-crs EPSG:32652` for this example.

Coordinates without a known CRS must not be interpreted as
longitude, latitude or metres by assumption.

## GeoJSON format

Supply a FeatureCollection containing Polygon or MultiPolygon
geometries in WGS84 longitude/latitude order.

Each feature contains `sample_id`, `image_path` and `split`
properties.

```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "properties": {
        "sample_id": "001",
        "image_path": "tile_001.png",
        "split": "train"
      },
      "geometry": {
        "type": "Polygon",
        "coordinates": [
          [
            [126.80, 35.10],
            [126.81, 35.10],
            [126.81, 35.11],
            [126.80, 35.11],
            [126.80, 35.10]
          ]
        ]
      }
    }
  ]
}
```

Invalid geometries and missing coordinates are reported rather
than silently repaired. Antimeridian-crossing geometries require
appropriate preprocessing.

## Coordinate reference systems

For local datasets, automatic metric CRS selection may be
available. For geographically dispersed datasets, specify an
appropriate projected CRS.

Projection choice affects both area and distance calculations.
A projected CRS with metre units does not necessarily preserve
ground distances everywhere.

Use `--no-proximity` when reliable distance interpretation is
not available.

## Output metadata

The split command writes suggested metadata as a separate CSV
or GeoJSON file. It preserves the supported sample identifiers,
image paths and footprint geometry, together with original and
suggested split information.

Additional custom metadata fields are not guaranteed to be
preserved. Keep the original metadata and join any additional
attributes by sample identifier when needed.
