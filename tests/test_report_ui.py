import json

from PIL import Image

from geoleak.audit import run_audit
from geoleak.demo import DEMO_CRS, generate_demo_dataset
from geoleak.models import Finding
from geoleak.reporting import (
    build_audit_report,
    finding_record,
    path_redactions,
    write_audit_reports,
)


def demo_result(tmp_path):
    images, metadata = generate_demo_dataset(
        tmp_path / "demo"
    )

    return run_audit(
        images,
        metadata,
        input_crs=DEMO_CRS,
    )


def test_report_controls(tmp_path):
    result = demo_result(tmp_path)
    output = tmp_path / "reports"

    write_audit_reports(result, output)

    html = (output / "audit.html").read_text(
        encoding="utf-8"
    )

    assert 'id="finding-search"' in html
    assert 'id="finding-type"' in html
    assert 'id="cross-only"' in html
    assert 'id="footprint-map"' in html
    assert 'id="map-focus"' in html
    assert "Recommended action" in html
    assert "Technical details (JSON)" in html
    assert "<progress" in html
    assert "? Train</span>" not in html


def test_report_removes_decoder_directory(tmp_path):
    result = demo_result(tmp_path)

    report = build_audit_report(result)

    issue = next(
        item for item in report["findings"]
        if item["code"] == "unreadable_image"
    )

    message = issue["message"]

    assert str(result.dataset.image_root) not in message
    assert result.dataset.image_root.as_posix() not in message

    assert issue["details"]["image_path"] == "corrupt.png"

    assert "[image directory]" in message


def test_redaction_preserves_source_finding(tmp_path):
    result = demo_result(tmp_path)

    root = str(result.dataset.image_root)
    metadata = str(result.dataset.metadata_path)

    finding = Finding(
        code="unreadable_image",
        message=f"Failed to open {root}",
        details={
            "nested": [
                root.replace("\\", "\\\\"),
                metadata,
            ],
        },
    )

    record = finding_record(
        finding,
        path_redactions(result.dataset),
    )

    assert root in finding.message
    assert root not in record["message"]

    assert record["details"]["nested"] == [
        "[image directory]",
        "[metadata file]",
    ]


def test_report_without_footprints(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    Image.new("RGB", (64, 64), "blue").save(
        images / "a.png"
    )

    result = run_audit(images)
    output = tmp_path / "reports"

    write_audit_reports(result, output)

    html = (output / "audit.html").read_text(
        encoding="utf-8"
    )

    assert "No projected footprints available" in html
    assert '<svg id="footprint-map"' not in html

    report = json.loads(
        (output / "audit.json").read_text(
            encoding="utf-8"
        )
    )

    assert report["coverage"]["projected_footprints"] == 0
