import hashlib
import json
import shutil
from copy import deepcopy
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import transform_geom
from rasterio.windows import Window
from shapely.geometry import Polygon


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "final_test"

SOURCE = (
    BASE / "eurosat100" / "ds" / "images"
    / "remote_sensing" / "otherDatasets"
    / "sentinel_2" / "tif"
)

CHALLENGE = BASE / "challenge"
LOCAL = BASE / "proximity"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_metadata(path, features):
    collection = {
        "type": "FeatureCollection",
        "features": features,
    }

    with path.open("x", encoding="utf-8") as f:
        json.dump(collection, f, indent=2)


def save_raster(src, path, window=None):
    data = src.read(window=window)

    transform = (
        src.transform if window is None
        else src.window_transform(window)
    )

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=data.shape[2],
        height=data.shape[1],
        count=data.shape[0],
        dtype=data.dtype.name,
        crs=src.crs,
        transform=transform,
        nodata=src.nodata,
        compress="deflate",
    ) as dst:
        dst.write(data)
        dst.update_tags(
            geoleak_test="controlled_fixture"
        )

    return data


def prepare_challenge(features):
    images = CHALLENGE / "images"

    shutil.copytree(SOURCE, images)

    features = deepcopy(features)

    indexed = {
        feature["properties"]["sample_id"]: feature
        for feature in features
    }

    def add_copy(sample_id, suffix, reencode=False):
        original = indexed[sample_id]
        props = original["properties"]

        source = images / props["image_path"]

        destination = source.with_name(
            source.stem + suffix + source.suffix
        )

        if reencode:
            with rasterio.open(source) as src:
                pixels = save_raster(
                    src, destination
                )

            with rasterio.open(destination) as dst:
                assert np.array_equal(
                    pixels, dst.read()
                )

            assert sha256(source) != sha256(
                destination
            )

        else:
            shutil.copy2(source, destination)

            assert sha256(source) == sha256(
                destination
            )

        copied = deepcopy(original)

        copied["properties"].update({
            "sample_id": sample_id + suffix,
            "image_path": destination.relative_to(
                images
            ).as_posix(),
            "split": "test",
        })

        features.append(copied)

    add_copy(
        "AnnualCrop_1175",
        "_exact_copy",
    )

    add_copy(
        "Forest_1010",
        "_reencoded",
        reencode=True,
    )

    corrupt = indexed["Industrial_967"]

    corrupt_path = (
        images
        / corrupt["properties"]["image_path"]
    )

    corrupt_path.write_bytes(
        b"Deliberately corrupted TIFF for GeoLeak testing."
    )

    features = [
        feature for feature in features
        if feature["properties"]["sample_id"]
        != "Pasture_742"
    ]

    save_metadata(
        CHALLENGE / "metadata.geojson",
        features,
    )

    print("Challenge dataset prepared")
    print("Images:", len(list(images.rglob("*.tif"))))
    print("Metadata records:", len(features))
    print("Exact copy: AnnualCrop_1175_exact_copy")
    print("Reencoded copy: Forest_1010_reencoded")
    print("Corrupted image: Industrial_967")
    print("Missing metadata: Pasture_742")


def prepare_proximity(features):
    images = LOCAL / "images"
    images.mkdir(parents=True)

    original = next(
        feature for feature in features
        if feature["properties"]["sample_id"]
        == "AnnualCrop_1175"
    )

    path = (
        SOURCE
        / original["properties"]["image_path"]
    )

    windows = [
        ("left", "train", Window(0, 0, 28, 64)),
        ("right", "test", Window(32, 0, 28, 64)),
    ]

    records = []
    polygons = []

    with rasterio.open(path) as src:
        if src.crs.to_epsg() != 32631:
            raise ValueError("Unexpected source CRS")

        for name, split, window in windows:
            destination = images / f"{name}.tif"

            save_raster(src, destination, window)

            transform = src.window_transform(window)

            corners = [
                (0, 0),
                (window.width, 0),
                (window.width, window.height),
                (0, window.height),
                (0, 0),
            ]

            ring = [
                list(transform * corner)
                for corner in corners
            ]

            polygons.append(Polygon(ring))

            geometry = transform_geom(
                src.crs,
                "EPSG:4326",
                {
                    "type": "Polygon",
                    "coordinates": [ring],
                },
            )

            records.append({
                "type": "Feature",
                "properties": {
                    "sample_id": name,
                    "image_path": destination.name,
                    "split": split,
                },
                "geometry": geometry,
            })

    distance = polygons[0].distance(polygons[1])

    assert not polygons[0].intersects(polygons[1])
    assert 0 < distance < 100

    save_metadata(
        LOCAL / "metadata.geojson",
        records,
    )

    print("\nProximity dataset prepared")
    print("Images: 2")
    print("Footprint gap:", round(distance, 3), "m")
    print("Metric CRS: EPSG:32631")


def main():
    for destination in (CHALLENGE, LOCAL):
        if destination.exists():
            raise FileExistsError(destination)

    metadata = json.loads(
        (BASE / "metadata.geojson").read_text(
            encoding="utf-8"
        )
    )

    features = metadata["features"]

    original_hashes = {
        path: sha256(path)
        for path in SOURCE.rglob("*.tif")
    }

    prepare_challenge(features)
    prepare_proximity(features)

    assert all(
        sha256(path) == digest
        for path, digest in original_hashes.items()
    )

    print("\nAll original image files are unchanged.")


if __name__ == "__main__":
    main()
