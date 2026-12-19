import json



import pytest

from PIL import Image



from geoleak.audit import run_audit

from geoleak.dataset import load_dataset

from geoleak.demo import (

    DEMO_CRS,

    EXPECTED_CODES,

    generate_demo_dataset,

)

from geoleak.reporting import (

    write_audit_reports,

    write_split_reports,

)

from geoleak.splitting import generate_spatial_splits





def demo_audit(tmp_path):

    images, metadata = generate_demo_dataset(

        tmp_path / "demo"

    )



    return run_audit(

        images,

        metadata,

        input_crs=DEMO_CRS,

    )





def test_audit_reports(tmp_path):

    result = demo_audit(tmp_path)

    output = tmp_path / "reports"



    write_audit_reports(result, output)



    report = json.loads(

        (output / "audit.json").read_text(

            encoding="utf-8"

        )

    )



    assert report["coverage"]["samples"] == 11

    assert report["coverage"]["readable_paths"] == 9



    assert set(EXPECTED_CODES).issubset(

        report["summary"]["finding_counts"]

    )



    assert report["summary"]["cross_split_pairs"][

        "exact_duplicate"

    ] == 1



    categories = {

        finding["code"]: finding["classification"]

        for finding in report["findings"]

    }



    assert categories["exact_duplicate"] == "confirmed"

    assert categories["near_duplicate"] == "potential"



    html = (output / "audit.html").read_text(

        encoding="utf-8"

    )



    assert "GeoLeak" in html

    assert "<svg" in html

    assert "audit.json" in html





def test_html_escaping(tmp_path):

    images = tmp_path / "images"

    images.mkdir()



    metadata = tmp_path / "metadata.csv"



    metadata.write_text(

        "sample_id,image_path,split\n"

        "<script>alert(1)</script>,missing.png,train\n",

        encoding="utf-8",

    )



    result = run_audit(images, metadata)

    output = tmp_path / "reports"



    write_audit_reports(result, output)



    html = (output / "audit.html").read_text(

        encoding="utf-8"

    )



    assert "<script>" not in html

    assert "&lt;script&gt;" in html





def test_report_refuses_overwrite(tmp_path):

    result = demo_audit(tmp_path)

    output = tmp_path / "reports"



    write_audit_reports(result, output)



    before = (output / "audit.json").read_bytes()



    with pytest.raises(FileExistsError):

        write_audit_reports(result, output)



    assert (output / "audit.json").read_bytes() == before





def test_output_inside_images_rejected(tmp_path):

    result = demo_audit(tmp_path)



    with pytest.raises(ValueError, match="outside"):

        write_audit_reports(

            result,

            result.dataset.image_root / "reports",

        )





def test_split_csv_roundtrip(tmp_path):

    audit = demo_audit(tmp_path)



    result = generate_spatial_splits(

        audit.dataset,

        audit.exact,

    )



    output = tmp_path / "splits"



    write_split_reports(

        audit.dataset,

        result,

        output,

    )



    assert (output / "suggested_splits.csv").is_file()



    proposed = load_dataset(

        audit.dataset.image_root,

        output / "suggested_metadata.csv",

        input_crs=DEMO_CRS,

    )



    original = {

        sample.sample_id: sample

        for sample in audit.dataset.samples

    }



    for sample in proposed.samples:

        assert sample.split == (

            result.assignments[sample.sample_id]

        )



        previous = original[sample.sample_id]



        if previous.footprint is None:

            assert sample.footprint is None



        else:

            assert sample.footprint.equals(

                previous.footprint

            )



    summary = json.loads(

        (output / "split.json").read_text(

            encoding="utf-8"

        )

    )



    assert summary["counts"] == result.counts

    assert summary["seed"] == 42





def test_split_geojson_roundtrip(tmp_path):

    images = tmp_path / "images"

    images.mkdir()



    Image.new("RGB", (32, 32), "blue").save(

        images / "a.png"

    )



    metadata = tmp_path / "metadata.geojson"



    metadata.write_text(json.dumps({

        "type": "FeatureCollection",

        "features": [{

            "type": "Feature",

            "properties": {

                "sample_id": "001",

                "image_path": "a.png",

                "split": "test",

            },

            "geometry": {

                "type": "Polygon",

                "coordinates": [[

                    [126.80, 35.10],

                    [126.81, 35.10],

                    [126.805, 35.11],

                    [126.80, 35.10],

                ]],

            },

        }],

    }), encoding="utf-8")



    audit = run_audit(images, metadata)



    result = generate_spatial_splits(

        audit.dataset,

        audit.exact,

    )



    output = tmp_path / "splits"



    write_split_reports(

        audit.dataset,

        result,

        output,

    )



    proposed = load_dataset(

        images,

        output / "suggested_metadata.geojson",

    )



    assert proposed.samples[0].footprint.equals(

        audit.dataset.samples[0].footprint

    )



    assert proposed.samples[0].split == "train"
