import shutil

import numpy as np
from PIL import Image

from geoleak.audit import run_audit


def test_complete_audit(tmp_path):
    pixels = np.random.default_rng(42).integers(
        20,
        236,
        size=(32, 32),
        dtype=np.uint8,
    )

    Image.fromarray(pixels).save(
        tmp_path / "a.png"
    )

    shutil.copyfile(
        tmp_path / "a.png",
        tmp_path / "b.png",
    )

    Image.fromarray(np.rot90(pixels)).save(
        tmp_path / "c.png"
    )

    metadata = tmp_path / "metadata.csv"

    metadata.write_text(
        "sample_id,image_path,split,minx,miny,maxx,maxy\n"
        "001,a.png,train,500000,3900000,500100,3900100\n"
        "002,b.png,test,500050,3900000,500150,3900100\n"
        "003,c.png,val,500160,3900000,500260,3900100\n"
        "004,missing.png,test,500000,3900000,500100,3900100\n",
        encoding="utf-8",
    )

    result = run_audit(
        tmp_path,
        metadata,
        input_crs="EPSG:32652",
    )

    codes = {
        finding.code
        for finding in result.findings
    }

    assert {
        "missing_file",
        "exact_duplicate",
        "near_duplicate",
        "footprint_overlap",
        "spatial_proximity",
    }.issubset(codes)

    assert len(result.dataset.samples) == 4
    assert len(result.integrity.readable_paths) == 3
    assert len(result.exact.hashes) == 3
    assert len(result.spatial.footprints) == 3
