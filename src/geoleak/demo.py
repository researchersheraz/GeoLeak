import csv

import json

import shutil

from pathlib import Path



import numpy as np

from PIL import Image, ImageDraw

from PIL.PngImagePlugin import PngInfo





DEMO_CRS = "EPSG:32652"



EXPECTED_CODES = [

    "missing_metadata",

    "missing_file",

    "unreadable_image",

    "exact_duplicate",

    "near_duplicate",

    "footprint_overlap",

    "spatial_proximity",

]





def synthetic_tile(seed: int) -> Image.Image:

    rng = np.random.default_rng(seed)



    pixels = rng.integers(

        40,

        190,

        size=(64, 64, 3),

        dtype=np.uint8,

    )



    image = Image.fromarray(pixels)

    draw = ImageDraw.Draw(image)



    offset = int(rng.integers(5, 25))



    draw.line(

        [(0, offset), (63, offset + 10)],

        fill=(170, 170, 160),

        width=5,

    )



    for _ in range(7):

        x, y = map(

            int,

            rng.integers(2, 53, size=2),

        )



        width, height = map(

            int,

            rng.integers(4, 12, size=2),

        )



        color = tuple(

            map(int, rng.integers(80, 240, size=3))

        )



        draw.rectangle(

            (x, y, x + width, y + height),

            fill=color,

        )



    return image





def generate_demo_dataset(

    output: str | Path,

    *,

    seed: int = 42,

) -> tuple[Path, Path]:



    root = Path(output).resolve()



    if root.exists() and (

        not root.is_dir()

        or any(root.iterdir())

    ):

        raise FileExistsError(

            f"Demo output must be empty: {root}"

        )



    images = root / "images"

    images.mkdir(parents=True)



    original = synthetic_tile(seed)

    original.save(images / "tile_a.png")



    shutil.copyfile(

        images / "tile_a.png",

        images / "tile_copy.png",

    )



    info = PngInfo()

    info.add_text("source", "Different PNG encoding")



    original.save(

        images / "tile_reencoded.png",

        pnginfo=info,

    )



    filenames = [

        "overlap.png",

        "nearby.png",

        "remote1.png",

        "remote2.png",

        "remote3.png",

        "unlisted.png",

    ]



    for index, name in enumerate(filenames, start=1):

        synthetic_tile(seed + index).save(

            images / name

        )



    (images / "corrupt.png").write_bytes(

        b"This file is deliberately corrupted."

    )



    records = [

        ("001", "tile_a.png", "train", 0),

        ("002", "tile_copy.png", "test", 0),

        ("003", "tile_reencoded.png", "val", 0),

        ("004", "overlap.png", "test", 50),

        ("005", "nearby.png", "train", 170),

        ("006", "remote1.png", "train", 2000),

        ("007", "remote2.png", "val", 4000),

        ("008", "remote3.png", "test", 6000),

        ("009", "corrupt.png", "val", 8000),

        ("010", "missing.png", "test", 10000),

    ]



    metadata = root / "metadata.csv"



    with metadata.open(

        "w",

        newline="",

        encoding="utf-8",

    ) as f:



        writer = csv.writer(f)



        writer.writerow([

            "sample_id", "image_path", "split",

            "minx", "miny", "maxx", "maxy",

        ])



        for sample_id, name, split, offset in records:

            writer.writerow([

                sample_id,

                name,

                split,

                500000 + offset,

                3900000,

                500100 + offset,

                3900100,

            ])



    (root / "expected_findings.json").write_text(

        json.dumps({

            "dataset_type": "synthetic demonstration",

            "seed": seed,

            "input_crs": DEMO_CRS,

            "expected_finding_codes": EXPECTED_CODES,

        }, indent=2) + "\n",

        encoding="utf-8",

    )



    return images, metadata
