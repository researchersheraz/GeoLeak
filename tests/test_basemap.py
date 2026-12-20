import re

from pyproj import Transformer

from geoleak.basemap import (
    build_basemap,
    countries,
    preview_transform,
)


def test_preview_transform():
    point = preview_transform((0, 0, 100, 100))

    assert point(50, 50) == (400, 200)
    assert point(0, 0) == (220, 380)
    assert point(100, 100) == (580, 20)


def test_country_data_bundled():
    data = countries()

    assert len(data) >= 150
    assert any(name == "France" for name, _ in data)


def paris_bounds():
    transformer = Transformer.from_crs(
        4326, 3035, always_xy=True
    )

    x, y = transformer.transform(2.35, 48.85)

    return x - 100, y - 100, x + 100, y + 100


def test_local_regional_context():
    result = build_basemap(
        paris_bounds(), "EPSG:3035"
    )

    assert result is not None

    names = {
        item["name"]
        for item in result["countries"]
    }

    assert "France" in names

    x, y, w, h = result["region"]

    assert x < 400 < x + w
    assert y < 200 < y + h


def test_europe_basemap():
    transformer = Transformer.from_crs(
        4326, 3035, always_xy=True
    )

    bounds = transformer.transform_bounds(
        -10, 36, 25, 60
    )

    result = build_basemap(bounds, "EPSG:3035")

    assert result is not None

    names = {
        item["name"]
        for item in result["countries"]
    }

    assert {"France", "Spain", "Germany"} <= names

    for country in result["countries"]:
        assert country["fill"].startswith("M ")
        assert not re.search(
            r"\b(?:inf|nan)\b",
            country["fill"],
            re.I,
        )


def test_unsupported_context():
    assert build_basemap(
        (0, 0, 1, 1), None
    ) is None

    assert build_basemap(
        (0, 0, 1, 1), "EPSG:4326"
    ) is None


def test_missing_basemap_resource(monkeypatch):
    def unavailable():
        raise FileNotFoundError("countries.geojson")

    monkeypatch.setattr(
        "geoleak.basemap.countries",
        unavailable,
    )

    assert build_basemap(
        paris_bounds(), "EPSG:3035"
    ) is None
