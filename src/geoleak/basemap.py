"""Offline geographic context for the footprint viewer."""

import json
import math
from functools import lru_cache
from importlib.resources import files

import numpy as np
from pyproj import CRS, Transformer
from pyproj.exceptions import ProjError
from shapely import make_valid, segmentize, transform
from shapely.errors import GEOSException
from shapely.geometry import box, shape


def preview_transform(bounds):
    minx, miny, maxx, maxy = bounds

    scale = min(
        760 / max(maxx - minx, 1e-9),
        360 / max(maxy - miny, 1e-9),
    )

    ox = (800 - (maxx - minx) * scale) / 2
    oy = (400 - (maxy - miny) * scale) / 2

    def point(x, y):
        return (
            ox + (x - minx) * scale,
            400 - oy - (y - miny) * scale,
        )

    return point


def parts(geometry, kind):
    if geometry.is_empty:
        return

    if geometry.geom_type == kind:
        yield geometry

    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from parts(part, kind)


def svg_path(geometry, point, kind):
    def path(coords, close=False):
        values = [point(x, y) for x, y in coords]

        if not all(
            math.isfinite(v)
            for xy in values
            for v in xy
        ):
            return ""

        return "M " + " L ".join(
            f"{x:.6f} {y:.6f}"
            for x, y in values
        ) + (" Z" if close else "")

    paths = []

    for geom in parts(geometry, kind):
        if kind == "Polygon":
            paths.append(
                path(geom.exterior.coords, True)
            )

            paths.extend(
                path(ring.coords, True)
                for ring in geom.interiors
            )

        else:
            paths.append(path(geom.coords))

    return " ".join(p for p in paths if p)


@lru_cache(maxsize=1)
def countries():
    resource = files("geoleak").joinpath(
        "assets", "countries.geojson"
    )

    data = json.loads(
        resource.read_text(encoding="utf-8")
    )

    return tuple(
        (
            feature["properties"]["name"],
            make_valid(shape(feature["geometry"])),
        )
        for feature in data["features"]
    )


def expanded(bounds, width, height):
    x1, y1, x2, y2 = bounds

    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2

    return (
        cx - width / 2,
        cy - height / 2,
        cx + width / 2,
        cy + height / 2,
    )


def project_geometry(geometry, forward):
    def convert(coords):
        x, y = forward.transform(
            coords[:, 0],
            coords[:, 1],
            errcheck=True,
        )

        values = np.column_stack((x, y))

        if not np.isfinite(values).all():
            raise ValueError(
                "Non-finite projected coordinates"
            )

        return values

    return transform(
        segmentize(geometry, 0.5),
        convert,
    )


def build_basemap(bounds, crs):
    """Build country context in the same coordinates as the preview."""

    if crs is None:
        return None

    try:
        target = CRS.from_user_input(crs)

        if not target.is_projected:
            return None

        unit = target.axis_info[0].unit_conversion_factor

        if not unit or unit <= 0:
            return None

        x1, y1, x2, y2 = bounds

        w = max(
            (x2 - x1) * 1.25,
            600000 / unit,
        )

        h = max(
            (y2 - y1) * 1.25,
            400000 / unit,
        )

        region = expanded(bounds, w, h)
        render = expanded(bounds, w * 2, h * 2)

        clipping = box(*render)

        inverse = Transformer.from_crs(
            target, "EPSG:4326", always_xy=True
        )

        forward = Transformer.from_crs(
            "EPSG:4326", target, always_xy=True
        )

        west, south, east, north = (
            inverse.transform_bounds(
                *render, densify_pts=41
            )
        )

        if not all(map(
            math.isfinite,
            (west, south, east, north)
        )):
            return None

        south = max(-89.99, south)
        north = min(89.99, north)

        if south >= north:
            return None

        if west > east:
            windows = [
                box(west, south, 180, north),
                box(-180, south, east, north),
            ]

            lon_span = 360 - west + east

        else:
            windows = [
                box(west, south, east, north)
            ]

            lon_span = east - west

        # Avoid projecting nearly global geometry into a local UTM zone.
        if target.utm_zone and lon_span > 60:
            return None

        point = preview_transform(bounds)
        region_box = box(*region)

        records = []

        for name, country in countries():
            for window in windows:
                if not country.intersects(window):
                    continue

                try:
                    land = country.intersection(window)

                    if land.is_empty:
                        continue

                    projected = make_valid(
                        project_geometry(land, forward)
                    ).intersection(clipping)

                    fill = svg_path(
                        projected, point, "Polygon"
                    )

                    if not fill:
                        continue

                    boundary = country.boundary.intersection(
                        window
                    )

                    line = ""

                    if not boundary.is_empty:
                        line = svg_path(
                            project_geometry(
                                boundary, forward
                            ).intersection(clipping),
                            point,
                            "LineString",
                        )

                    label = None

                    polygons = list(parts(
                        projected.intersection(region_box),
                        "Polygon",
                    ))

                    if polygons:
                        main = max(
                            polygons,
                            key=lambda g: g.area,
                        )

                        p = main.representative_point()

                        lx, ly = point(p.x, p.y)

                        label = {
                            "x": lx,
                            "y": ly,
                            "area": main.area,
                        }

                    records.append({
                        "name": name,
                        "fill": fill,
                        "line": line,
                        "label": label,
                    })

                except (
                    GEOSException,
                    ProjError,
                    ValueError,
                ):
                    continue

        if not records:
            return None

        ax, ay = point(region[0], region[3])
        bx, by = point(region[2], region[1])

        return {
            "countries": records,
            "region": (
                ax, ay, bx - ax, by - ay
            ),
        }

    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        GEOSException,
        ProjError,
    ):
        # Missing or unsupported map context cannot stop an audit.
        return None


def basemap_preview(result, preview):
    if not preview:
        return None

    bounds = [
        result.spatial.footprints[
            item["sample_id"]
        ].bounds
        for item in preview
    ]

    extent = (
        min(b[0] for b in bounds),
        min(b[1] for b in bounds),
        max(b[2] for b in bounds),
        max(b[3] for b in bounds),
    )

    return build_basemap(
        extent, result.spatial.crs
    )
