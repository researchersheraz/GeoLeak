import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from geoleak.audit import run_audit
from geoleak.cli import main
from geoleak.gui_tasks import parse_options, run_audit_task
from geoleak.reporting import build_audit_report


@pytest.fixture
def multispectral_dataset(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    rng = np.random.default_rng(42)
    pixels = rng.integers(
        100, 2800,
        size=(64, 64),
        dtype=np.uint16,
    )

    data = np.stack([pixels] * 13)

    for name in ("a.tif", "b.tif"):
        image = data.copy()

        if name == "b.tif":
            image[5] = 2000

        with rasterio.open(
            images / name,
            "w",
            driver="GTiff",
            width=64,
            height=64,
            count=13,
            dtype="uint16",
            crs="EPSG:32652",
            transform=from_origin(
                500000, 3900000, 10, 10
            ),
        ) as dst:
            dst.write(image)

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split,minx,miny,maxx,maxy\n"
        "a,a.tif,train,500000,3899360,500640,3900000\n"
        "b,b.tif,test,500000,3899360,500640,3900000\n",
        encoding="utf-8",
    )

    return images, metadata


def test_multispectral_audit(multispectral_dataset):
    images, metadata = multispectral_dataset

    result = run_audit(
        images,
        metadata,
        input_crs="EPSG:32652",
        proximity_m=None,
        rgb_bands=(4, 3, 2),
        value_range=(0, 3000),
    )

    assert len(result.near.hashes) == 2
    assert result.rgb_bands == (4, 3, 2)

    findings = [
        finding for finding in result.findings
        if finding.code == "near_duplicate"
    ]

    assert len(findings) == 1
    assert findings[0].details["hamming_distance"] == 0
    assert findings[0].details["cross_split"]

    settings = build_audit_report(result)["settings"]

    assert settings["rgb_bands"] == [4, 3, 2]
    assert settings["value_range"] == [0, 3000]


def test_default_multispectral_behavior(multispectral_dataset):
    images, metadata = multispectral_dataset

    result = run_audit(
        images,
        metadata,
        input_crs="EPSG:32652",
        proximity_m=None,
    )

    assert not result.near.hashes

    skipped = [
        finding for finding in result.findings
        if finding.code == "perceptual_hash_skipped"
    ]

    assert len(skipped) == 2


def test_multispectral_gui(multispectral_dataset, tmp_path):
    images, metadata = multispectral_dataset

    options = parse_options({
        "images": str(images),
        "metadata": str(metadata),
        "output": str(tmp_path / "gui_report"),
        "input_crs": "EPSG:32652",
        "proximity_m": "",
        "rgb_bands": "4, 3, 2",
        "value_range": "0, 3000",
    })

    assert options.rgb_bands == (4, 3, 2)
    assert options.value_range == (0, 3000)

    result = run_audit_task(options)

    report = json.loads(
        (result.output / "audit.json").read_text(
            encoding="utf-8"
        )
    )

    assert report["settings"]["rgb_bands"] == [4, 3, 2]
    assert report["settings"]["value_range"] == [0, 3000]

    assert any(
        item["code"] == "near_duplicate"
        for item in report["findings"]
    )

    html = result.report.read_text(encoding="utf-8")

    assert "TIFF RGB bands" in html
    assert "4, 3, 2" in html
    assert "TIFF value range" in html


def test_multispectral_cli(multispectral_dataset, tmp_path):
    images, metadata = multispectral_dataset
    output = tmp_path / "cli_report"

    assert main([
        "audit",
        "--images", str(images),
        "--metadata", str(metadata),
        "--input-crs", "EPSG:32652",
        "--no-proximity",
        "--rgb-bands", "4", "3", "2",
        "--value-range", "0", "3000",
        "--output", str(output),
    ]) == 0

    report = json.loads(
        (output / "audit.json").read_text(
            encoding="utf-8"
        )
    )

    assert report["settings"]["rgb_bands"] == [4, 3, 2]
    assert report["settings"]["value_range"] == [0, 3000]

    assert any(
        item["code"] == "near_duplicate"
        for item in report["findings"]
    )


@pytest.mark.parametrize(
    "name,value",
    [
        ("rgb_bands", "4, 4, 2"),
        ("rgb_bands", "0, 3, 2"),
        ("rgb_bands", "4, 3"),
        ("rgb_bands", "red, green, blue"),
        ("value_range", "3000, 0"),
        ("value_range", "0, inf"),
    ],
)
def test_invalid_multispectral_settings(
    multispectral_dataset, tmp_path, name, value
):
    images, metadata = multispectral_dataset

    options = {
        "images": str(images),
        "metadata": str(metadata),
        "output": str(tmp_path / "report"),
        name: value,
    }

    with pytest.raises(ValueError):
        parse_options(options)


def test_split_ignores_hash_settings(
    multispectral_dataset, tmp_path
):
    images, metadata = multispectral_dataset

    options = parse_options({
        "images": str(images),
        "metadata": str(metadata),
        "output": str(tmp_path / "split"),
        "rgb_bands": "invalid",
    }, splitting=True)

    assert options.rgb_bands is None
    assert options.value_range is None
