import json

import pytest

from geoleak.gui_tasks import (
    parse_options,
    run_audit_task,
    run_demo_task,
    run_split_task,
)


@pytest.fixture
def form(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    return {
        "images": str(images),
        "output": str(tmp_path / "output"),
    }


def test_default_options(form):
    options = parse_options(form)

    assert options.max_distance == 4
    assert options.proximity_m == 100
    assert options.metadata is None
    assert options.input_crs is None


@pytest.mark.parametrize(
    "name,value",
    [
        ("images", ""),
        ("output", ""),
        ("proximity_m", "-1"),
        ("proximity_m", "nan"),
        ("proximity_m", "inf"),
        ("max_distance", "-1"),
        ("max_distance", "64"),
        ("max_distance", "1.5"),
    ],
)
def test_invalid_audit_options(form, name, value):
    form[name] = value

    with pytest.raises(ValueError):
        parse_options(form)


@pytest.mark.parametrize(
    "name,value",
    [
        ("block_size_m", "0"),
        ("block_size_m", "nan"),
        ("ratios", "0.8 0.2 0.2"),
        ("ratios", "0.7 0.3"),
        ("ratios", "1.1 -0.1 0"),
        ("seed", "abc"),
    ],
)
def test_invalid_split_options(form, name, value):
    form[name] = value

    with pytest.raises(ValueError):
        parse_options(form, splitting=True)


def test_missing_metadata_file(form):
    form["metadata"] = "missing.csv"

    with pytest.raises(ValueError, match="metadata"):
        parse_options(form)


def test_output_inside_images(form):
    form["output"] = form["images"] + "/reports"

    with pytest.raises(ValueError, match="outside"):
        parse_options(form)


def test_custom_split_options(form):
    form.update({
        "ratios": "0.6, 0.2, 0.2",
        "seed": "21",
        "block_size_m": "500",
    })

    options = parse_options(form, splitting=True)

    assert options.ratios == (0.6, 0.2, 0.2)
    assert options.seed == 21
    assert options.block_size_m == 500


def test_demo_task(tmp_path):
    result = run_demo_task(tmp_path / "demo")

    assert result.images.is_dir()
    assert result.metadata.is_file()
    assert result.report is None


def test_audit_task(tmp_path):
    demo = run_demo_task(tmp_path / "demo")

    options = parse_options({
        "images": str(demo.images),
        "metadata": str(demo.metadata),
        "input_crs": "EPSG:32652",
        "output": str(tmp_path / "audit"),
    })

    original = demo.metadata.read_bytes()

    result = run_audit_task(options)

    assert result.report.is_file()

    report = json.loads(
        (result.output / "audit.json").read_text(encoding="utf-8")
    )

    codes = {finding["code"] for finding in report["findings"]}

    assert "exact_duplicate" in codes
    assert "footprint_overlap" in codes
    assert "unreadable_image" in codes

    assert demo.metadata.read_bytes() == original


def test_split_task(tmp_path):
    demo = run_demo_task(tmp_path / "demo")

    options = parse_options({
        "images": str(demo.images),
        "metadata": str(demo.metadata),
        "input_crs": "EPSG:32652",
        "output": str(tmp_path / "split"),
    }, splitting=True)

    original = demo.metadata.read_bytes()

    result = run_split_task(options)

    assert (result.output / "split.json").is_file()
    assert (result.output / "suggested_splits.csv").is_file()
    assert (result.output / "suggested_metadata.csv").is_file()

    assert demo.metadata.read_bytes() == original

def test_disabled_proximity(form):
    form["proximity_m"] = ""

    options = parse_options(form)

    assert options.proximity_m is None
