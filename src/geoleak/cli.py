import argparse

import csv

import sys

from pathlib import Path



from pyproj.exceptions import ProjError

from shapely.errors import ShapelyError



from geoleak import __version__

from geoleak.audit import run_audit

from geoleak.checks.duplicates import check_exact_duplicates

from geoleak.checks.integrity import check_integrity

from geoleak.dataset import load_dataset

from geoleak.demo import DEMO_CRS, generate_demo_dataset

from geoleak.reporting import (

    build_audit_report,

    write_audit_reports,

    write_split_reports,

)

from geoleak.splitting import generate_spatial_splits





def add_dataset_arguments(parser):

    parser.add_argument(

        "--images",

        required=True,

        type=Path,

        help="Image directory",

    )



    parser.add_argument(

        "--metadata",

        type=Path,

        help="CSV or GeoJSON metadata",

    )



    parser.add_argument(

        "--input-crs",

        help="Input CRS for CSV coordinates",

    )



    parser.add_argument(

        "--metric-crs",

        help="Projected CRS for spatial measurements",

    )



    parser.add_argument(

        "--proximity-m",

        type=float,

        default=100.0,

        help="Proximity threshold in metres",

    )



    parser.add_argument(

        "--no-proximity",

        action="store_true",

        help="Disable proximity checks",

    )



    parser.add_argument(

        "--output",

        required=True,

        type=Path,

        help="Output directory",

    )





def build_parser():

    parser = argparse.ArgumentParser(

        prog="geoleak",

        description="Geospatial dataset integrity auditing",

    )



    parser.add_argument(

        "--version",

        action="version",

        version=f"%(prog)s {__version__}",

    )



    commands = parser.add_subparsers(

        dest="command"

    )



    audit = commands.add_parser(

        "audit",

        help="Audit a dataset",

    )



    add_dataset_arguments(audit)



    audit.add_argument(

        "--max-distance",

        type=int,

        default=4,

        help="Maximum perceptual Hamming distance",

    )



    audit.add_argument(
        "--rgb-bands",
        type=int,
        nargs=3,
        metavar=("R", "G", "B"),
        help="One-based TIFF RGB band indices",
    )

    audit.add_argument(
        "--value-range",
        type=float,
        nargs=2,
        metavar=("MIN", "MAX"),
        help="TIFF pixel value range for 8-bit normalization",
    )

    split = commands.add_parser(

        "split",

        help="Suggest spatially blocked dataset splits",

    )



    add_dataset_arguments(split)



    split.add_argument(

        "--block-size-m",

        type=float,

        default=1000,

    )



    split.add_argument(

        "--ratios",

        type=float,

        nargs=3,

        metavar=("TRAIN", "VAL", "TEST"),

        default=(0.70, 0.15, 0.15),

    )



    split.add_argument(

        "--seed",

        type=int,

        default=42,

    )



    demo = commands.add_parser(

        "demo",

        help="Generate a synthetic demonstration dataset",

    )



    demo.add_argument(

        "--output",

        type=Path,

        required=True,

    )



    demo.add_argument(

        "--seed",

        type=int,

        default=42,

    )



    return parser





def print_outputs(paths):

    for path in paths:

        print(f"Created: {path}")





def handle_audit(args):

    result = run_audit(

        args.images,

        args.metadata,

        input_crs=args.input_crs,

        metric_crs=args.metric_crs,

        max_distance=args.max_distance,
        rgb_bands=args.rgb_bands,
        value_range=args.value_range,

        proximity_m=(

            None if args.no_proximity

            else args.proximity_m

        ),

    )



    report = build_audit_report(result)

    paths = write_audit_reports(result, args.output)



    print("\nGeoLeak audit completed")



    for key, value in report["coverage"].items():

        print(f"{key.replace('_', ' ').capitalize()}: {value}")



    print("\nFindings:")



    for code, count in (

        report["summary"]["finding_counts"].items()

    ):

        print(f"  {code}: {count}")



    print()

    print_outputs(paths)





def handle_split(args):

    dataset = load_dataset(

        args.images,

        args.metadata,

        input_crs=args.input_crs,

    )



    integrity = check_integrity(dataset)



    exact = check_exact_duplicates(

        dataset,

        integrity.readable_paths,

    )



    result = generate_spatial_splits(

        dataset,

        exact,

        block_size_m=args.block_size_m,

        ratios=tuple(args.ratios),

        seed=args.seed,

        metric_crs=args.metric_crs,

        proximity_m=(

            None if args.no_proximity

            else args.proximity_m

        ),

    )



    paths = write_split_reports(

        dataset,

        result,

        args.output,

    )



    print("\nSuggested spatial splits")



    for split, count in result.counts.items():

        print(f"{split}: {count}")



    print(f"Spatial groups: {result.group_count}")



    print()

    print_outputs(paths)





def main(argv: list[str] | None = None) -> int:

    parser = build_parser()

    args = parser.parse_args(argv)



    if args.command is None:

        parser.print_help()

        return 0



    try:

        if args.command == "audit":

            handle_audit(args)



        elif args.command == "split":

            handle_split(args)



        elif args.command == "demo":

            images, metadata = generate_demo_dataset(

                args.output,

                seed=args.seed,

            )



            print(f"Images: {images}")

            print(f"Metadata: {metadata}")

            print(f"Input CRS: {DEMO_CRS}")



    except (

        OSError,

        ValueError,

        RuntimeError,

        csv.Error,

        ProjError,

        ShapelyError,

    ) as exc:

        print(

            f"geoleak: {exc}",

            file=sys.stderr,

        )

        return 2



    return 0
