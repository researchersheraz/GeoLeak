import json
from collections import Counter
from pathlib import Path

import rasterio
from rasterio.warp import transform_geom


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "final_test"

IMAGES = (
    BASE / "eurosat100" / "ds" / "images"
    / "remote_sensing" / "otherDatasets"
    / "sentinel_2" / "tif"
)

OUTPUT = BASE / "metadata.geojson"


def load_splits():
    splits = {}

    for split in ("train", "val", "test"):
        path = BASE / f"{split}.txt"

        for line in path.read_text().splitlines():
            if not line.strip():
                continue

            sample_id = Path(line.strip()).stem

            if sample_id in splits:
                raise ValueError(
                    f"Repeated sample ID: {sample_id}"
                )

            splits[sample_id] = split

    return splits


def read_footprint(path):
    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"Missing CRS: {path}")

        corners = [
            (0, 0),
            (src.width, 0),
            (src.width, src.height),
            (0, src.height),
            (0, 0),
        ]

        ring = [
            list(src.transform * corner)
            for corner in corners
        ]

        geometry = {
            "type": "Polygon",
            "coordinates": [ring],
        }

        geometry = transform_geom(
            src.crs,
            "EPSG:4326",
            geometry,
        )

        src.read()

        return geometry, str(src.crs)


def main():
    splits = load_splits()
    files = sorted(IMAGES.rglob("*.tif"))

    if len(files) != 100:
        raise ValueError(
            f"Expected 100 images, found {len(files)}"
        )

    image_ids = {path.stem for path in files}

    if image_ids != set(splits):
        raise ValueError(
            "Image names do not match the split manifests"
        )

    features = []
    counts = Counter()
    crs_counts = Counter()

    for path in files:
        sample_id = path.stem
        split = splits[sample_id]

        geometry, crs = read_footprint(path)

        features.append({
            "type": "Feature",
            "properties": {
                "sample_id": sample_id,
                "image_path": path.relative_to(
                    IMAGES
                ).as_posix(),
                "split": split,
                "class": path.parent.name,
            },
            "geometry": geometry,
        })

        counts[split] += 1
        crs_counts[crs] += 1

    collection = {
        "type": "FeatureCollection",
        "features": features,
    }

    with OUTPUT.open("x", encoding="utf-8") as f:
        json.dump(collection, f, indent=2)

    print("\nDataset preparation complete")
    print("Images:", len(features))
    print("Splits:", dict(counts))
    print("Original CRS distribution:", dict(crs_counts))
    print("Metadata CRS: EPSG:4326")
    print("Image directory:", IMAGES)
    print("Metadata:", OUTPUT)


if __name__ == "__main__":
    main()
