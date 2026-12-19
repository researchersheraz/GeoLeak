import argparse
import json
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

import rasterio
from rasterio.warp import transform
from shapely.geometry import Polygon, mapping


AOIS = (
    "L15-0357E-1223N_1429_3296_13",
    "L15-0361E-1300N_1446_2989_13",
    "L15-0434E-1218N_1736_3318_13",
    "L15-0457E-1135N_1831_3648_13",
    "L15-0487E-1246N_1950_3207_13",
    "L15-0544E-1228N_2176_3279_13",
    "L15-0577E-1243N_2309_3217_13",
    "L15-0614E-0946N_2459_4406_13",
    "L15-0683E-1006N_2732_4164_13",
    "L15-0760E-0887N_3041_4643_13",
    "L15-0924E-1108N_3699_3757_13",
    "L15-0977E-1187N_3911_3441_13",
    "L15-1014E-1375N_4056_2688_13",
    "L15-1025E-1366N_4102_2726_13",
    "L15-1200E-0847N_4802_4803_13",
    "L15-1210E-1025N_4840_4088_13",
    "L15-1276E-1107N_5105_3761_13",
    "L15-1289E-1169N_5156_3514_13",
    "L15-1615E-1205N_6460_3370_13",
    "L15-1691E-1211N_6764_3347_13",
    "L15-1716E-1211N_6864_3345_13",
)

DATES = ("2018_06", "2019_06")


def filename(aoi, date):
    return f"global_monthly_{date}_mosaic_{aoi}.tif"


def get_footprint(path):
    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"Missing CRS: {path}")

        corners = [
            (0, 0),
            (src.width, 0),
            (src.width, src.height),
            (0, src.height),
        ]

        boundary = []

        for i, start in enumerate(corners):
            end = corners[(i + 1) % 4]

            for j in range(16):
                t = j / 16

                col = start[0] + t * (end[0] - start[0])
                row = start[1] + t * (end[1] - start[1])

                boundary.append(
                    src.transform * (col, row)
                )

        boundary.append(boundary[0])

        xs, ys = zip(*boundary)

        lons, lats = transform(
            src.crs,
            "EPSG:4326",
            list(xs),
            list(ys),
        )

    if max(lons) - min(lons) > 180:
        raise ValueError(
            f"Antimeridian crossing: {path}"
        )

    if any(abs(lat) > 86 for lat in lats):
        raise ValueError(
            f"Outside projection coverage: {path}"
        )

    polygon = Polygon(zip(lons, lats))

    if not polygon.is_valid or polygon.area <= 0:
        raise ValueError(f"Invalid footprint: {path}")

    return mapping(polygon)


def copy_from_directory(source, destination):
    for aoi in AOIS:
        for date in DATES:
            name = filename(aoi, date)

            original = source / aoi / "images" / name

            target = destination / "images" / aoi / name

            if not original.is_file():
                raise FileNotFoundError(original)

            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            shutil.copy2(original, target)


def copy_from_archive(source, destination):
    expected = {
        f"train/{aoi}/images/{filename(aoi, date)}":
            destination / "images" / aoi / filename(aoi, date)
        for aoi in AOIS
        for date in DATES
    }

    found = set()

    with tarfile.open(source, mode="r|*") as archive:
        for member in archive:
            key = PurePosixPath(member.name).as_posix()

            if key not in expected:
                continue

            if not member.isfile():
                raise ValueError(
                    f"Expected regular archive member: {key}"
                )

            if key in found:
                raise ValueError(
                    f"Duplicate archive member: {key}"
                )

            target = expected[key]

            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            stream = archive.extractfile(member)

            if stream is None:
                raise RuntimeError(
                    f"Cannot read archive member: {key}"
                )

            with stream, target.open("xb") as output:
                shutil.copyfileobj(stream, output)

            found.add(key)

            print(
                f"Extracted {len(found)}/{len(expected)}"
            )

            if len(found) == len(expected):
                break

    missing = sorted(set(expected) - found)

    if missing:
        raise FileNotFoundError(
            "Missing archive members:\n"
            + "\n".join(missing)
        )


def prepare(source, output):
    source = source.resolve()
    output = output.resolve()

    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}"
        )

    if not source.exists():
        raise FileNotFoundError(source)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with tempfile.TemporaryDirectory(
        dir=output.parent,
        prefix="spacenet_prepare_",
    ) as directory:

        staged = Path(directory) / "dataset"

        if source.is_dir():
            copy_from_directory(source, staged)
        else:
            copy_from_archive(source, staged)

        features = []

        for aoi in AOIS:
            for date in DATES:
                relative = (
                    Path(aoi) / filename(aoi, date)
                )

                path = staged / "images" / relative

                features.append({
                    "type": "Feature",
                    "geometry": get_footprint(path),
                    "properties": {
                        "sample_id": f"{aoi}_{date}",
                        "image_path": relative.as_posix(),
                        "split": (
                            "train"
                            if date == DATES[0]
                            else "test"
                        ),
                        "aoi": aoi,
                        "date": date,
                    },
                })

        metadata = {
            "type": "FeatureCollection",
            "features": features,
        }

        (staged / "metadata.geojson").write_text(
            json.dumps(metadata, indent=2),
            encoding="utf-8",
        )

        staged.rename(output)

    print(f"Prepared {len(features)} images.")
    print(f"Output: {output}")


def main():
    parser = argparse.ArgumentParser(
        description="Prepare the GeoLeak SpaceNet 7 example."
    )

    parser.add_argument(
        "--source",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    prepare(args.source, args.output)


if __name__ == "__main__":
    main()
