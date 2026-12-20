# Methodology

## Integrity checks

GeoLeak checks whether referenced files exist, are readable and
match their expected image formats.

PNG and JPEG files are decoded using Pillow. TIFF raster bands
are evaluated in windows using Rasterio.

Successful decoding does not establish that an image is
scientifically valid or that its labels are correct.

## Exact duplicate detection

Each readable image file is hashed using SHA-256.

Samples sharing a file fingerprint are grouped. The report
distinguishes within-split pairs, cross-split pairs and pairs
with unknown split membership.

This detects byte-level file duplication. Re-encoding an image
can change its SHA-256 fingerprint even when the displayed
pixels remain identical.

## Perceptual hashing

GeoLeak computes perceptual fingerprints from reduced grayscale
images using a discrete cosine transform.

Orientation variants account for rotations and reflections.
A BK-tree supports searching within a configurable Hamming
distance threshold.

The default distance threshold is four bits.

Perceptual similarity is a candidate signal, not proof of
shared source imagery. Low-texture or unsupported imagery may
be skipped, and partial overlap can be missed.

## Geographic overlap

Supplied footprints are transformed into a suitable projected
coordinate reference system.

A spatial index identifies candidate geometry pairs. Positive
intersection areas are calculated for intersecting polygons.

For footprints A and B:

- Intersection area: area(A intersect B)
- Intersection over union: area(A intersect B) / area(A union B)
- Overlap coefficient: area(A intersect B) / min(area(A), area(B))

Overlap confirms an intersection of the supplied footprint
geometries, subject to metadata and projection accuracy.

Repeated observations of a location do not automatically
constitute inappropriate leakage. The intended temporal or
geographic evaluation design determines their interpretation.

## Spatial proximity

Pairs in different splits may be flagged when their footprint
distance is within the requested threshold.

This identifies possible spatial dependence. It does not prove
that either image has been reused or that performance estimates
are inflated.

## Suggested spatial splits

GeoLeak constructs groups using projected grid blocks, exact
duplicate fingerprints and positive-area footprint overlaps.

Groups are assigned to splits using a seeded assignment
procedure that aims to approximate the requested sample ratios.

Group integrity takes priority over exact ratio matching.

Samples without sufficient valid information can remain
unassigned. Proximity risks and perceptual similarity are not
guaranteed to be eliminated by the assignment procedure.

Re-audit suggested metadata before training a model.

## Partial image reuse verifier

An optional pairwise tool evaluates overlap-normalized
cross-correlation over translations and eight orientations.

It evaluates 128 x 128 RGB patches, with a minimum overlapping
area of 20 percent and a local texture requirement.

The threshold was selected on a controlled SpaceNet 7 patch
benchmark. It is not universally calibrated.

The verifier supports explicit downsampling of larger,
equal-sized square images. Downsampled results are exploratory.

It does not perform exhaustive dataset-wide partial reuse
search, arbitrary rotation, scale recovery or source
provenance verification.

## Reports

The JSON report contains all recorded findings. The HTML report
provides an interactive overview with up to 500 findings and
400 projected footprint previews.

Different methods may flag the same pair. Summing counts across
methods does not give the number of unique leakage events.

Known local directory prefixes are redacted from finding
messages and details, but reports are not anonymized datasets.
Review identifiers and geographic information before sharing.

## Scope

GeoLeak v0.1 does not establish annotation quality, detect every
type of spatial dependence, guarantee leakage-free evaluation,
or estimate the effect of leakage on model performance.

It is a diagnostic and split-assistance toolkit.

## Multispectral imagery

Optional RGB band selection supports TIFF imagery with
additional or unlabeled spectral channels.

The selected bands are resampled to a 32 x 32 thumbnail.
When a value range is provided, values are clipped to that
range and linearly normalized to [0, 255].

The existing grayscale conversion, DCT fingerprint and
orientation-aware comparison remain unchanged.

Invalid, masked and low-texture thumbnails may be excluded.
The selected band indices and normalization range are
recorded in the audit reports.

These settings do not affect file hashing, geographic
analysis or JPEG/PNG processing.

## Geographic visualization

Footprints are displayed in the projected coordinate system
used by the spatial audit. The viewer preserves relative
geometry and adapts to the available screen dimensions.

For datasets exceeding 400 footprints, deterministic spatial
sampling preserves geographic extremes and distributes
preview samples across occupied grid cells.

Small footprints are represented by location markers.
Numbered groups are based on screen-space proximity and
do not represent confirmed leakage or measured geographic
clusters.

Country boundaries are derived from bundled Natural Earth
1:110m data, projected into the same coordinate system
as the footprints and embedded in the HTML report.

The basemap provides generalized geographic context only.
It does not participate in any audit calculation.
