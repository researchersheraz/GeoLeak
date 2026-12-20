from types import SimpleNamespace

from geoleak.reporting import _preview_ids


def footprint(x, y):
    return SimpleNamespace(bounds=(x, y, x + 1, y + 1))


def test_preview_keeps_all_small_dataset():
    data = {
        "b": footprint(10, 20),
        "a": footprint(0, 0),
    }

    assert _preview_ids(data, 400) == ["a", "b"]
    assert _preview_ids(data, 0) == []
    assert _preview_ids({}, 400) == []


def test_preview_preserves_extent_and_is_deterministic():
    data = {
        f"{i:04d}": footprint(i % 25, i // 25)
        for i in range(1000)
    }

    data["z-west"] = footprint(-10000, 0)
    data["z-east"] = footprint(10000, 0)
    data["z-north"] = footprint(0, 10000)
    data["z-south"] = footprint(0, -10000)

    selected = _preview_ids(data, 400)

    assert len(selected) == len(set(selected)) == 400

    assert all(key in selected for key in (
        "z-west", "z-east", "z-north", "z-south"
    ))

    assert selected == _preview_ids(
        dict(reversed(list(data.items()))), 400
    )


def test_preview_distributes_samples_across_regions():
    data = {}

    for region in range(4):
        for i in range(300):
            data[f"{region}-{i:03d}"] = footprint(
                region * 1000 + i % 10,
                i // 10
            )

    selected = _preview_ids(data, 400)

    assert len(selected) == 400

    assert all(
        sum(
            key.startswith(f"{region}-")
            for key in selected
        ) >= 50
        for region in range(4)
    )


def test_preview_handles_coincident_footprints():
    data = {
        str(i): footprint(0, 0)
        for i in range(600)
    }

    assert len(_preview_ids(data, 400)) == 400
