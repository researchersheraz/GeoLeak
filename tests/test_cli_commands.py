import json



from geoleak.cli import main

from geoleak.demo import DEMO_CRS, generate_demo_dataset





def dataset_arguments(tmp_path):

    images, metadata = generate_demo_dataset(

        tmp_path / "demo"

    )



    return [

        "--images", str(images),

        "--metadata", str(metadata),

        "--input-crs", DEMO_CRS,

    ]





def test_cli_demo(tmp_path):

    output = tmp_path / "demo"



    assert main([

        "demo",

        "--output", str(output),

    ]) == 0



    assert (output / "images").is_dir()

    assert (output / "metadata.csv").is_file()

    assert (output / "expected_findings.json").is_file()





def test_cli_audit(tmp_path):

    args = dataset_arguments(tmp_path)

    output = tmp_path / "reports"



    assert main([

        "audit",

        *args,

        "--output", str(output),

    ]) == 0



    assert (output / "audit.html").is_file()

    assert (output / "audit.json").is_file()





def test_cli_split(tmp_path):

    args = dataset_arguments(tmp_path)

    output = tmp_path / "splits"



    assert main([

        "split",

        *args,

        "--output", str(output),

        "--block-size-m", "1000",

    ]) == 0



    report = json.loads(

        (output / "split.json").read_text(

            encoding="utf-8"

        )

    )



    assert report["counts"]["unassigned"] == 3

    assert sum(report["counts"].values()) == 11





def test_cli_missing_directory(tmp_path, capsys):

    assert main([

        "audit",

        "--images", str(tmp_path / "missing"),

        "--output", str(tmp_path / "reports"),

    ]) == 2



    assert "geoleak:" in capsys.readouterr().err





def test_cli_demo_refuses_overwrite(tmp_path):

    output = tmp_path / "demo"

    output.mkdir()



    sentinel = output / "existing.txt"

    sentinel.write_text("preserve", encoding="utf-8")



    assert main([

        "demo",

        "--output", str(output),

    ]) == 2



    assert sentinel.read_text(

        encoding="utf-8"

    ) == "preserve"





def test_cli_invalid_ratios(tmp_path, capsys):

    args = dataset_arguments(tmp_path)



    assert main([

        "split",

        *args,

        "--output", str(tmp_path / "splits"),

        "--ratios", "0.7", "0.2", "0.2",

    ]) == 2



    assert "ratios" in capsys.readouterr().err
