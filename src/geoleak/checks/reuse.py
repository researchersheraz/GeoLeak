from dataclasses import dataclass

import numpy as np


PATCH = 128
MIN_OVERLAP = 0.20
MIN_VARIANCE = 4.0

DEFAULT_THRESHOLD = 0.9723004310104688

SHIFTS = np.arange(1 - PATCH, PATCH)
LO = np.maximum(SHIFTS, 0)
HI = np.minimum(PATCH, PATCH + SHIFTS)

B_LO = LO - SHIFTS
B_HI = HI - SHIFTS

AREA = (
    (HI - LO)[:, None]
    * (HI - LO)[None, :]
)


@dataclass(frozen=True, slots=True)
class ReuseMatch:
    score: float
    overlap_fraction: float
    shift_y: int
    shift_x: int
    rotation_ccw: int
    reflected: bool


def orientations(image):
    for k in range(4):
        rotated = np.rot90(image, k)

        yield np.ascontiguousarray(rotated), k * 90, False

        yield (
            np.ascontiguousarray(np.fliplr(rotated)),
            k * 90,
            True,
        )


def rectangle_sums(image, lo, hi):
    import cv2

    integral = cv2.integral(
        image,
        sdepth=cv2.CV_64F,
    )

    return (
        integral[hi[:, None], hi[None, :]]
        - integral[lo[:, None], hi[None, :]]
        - integral[hi[:, None], lo[None, :]]
        + integral[lo[:, None], lo[None, :]]
    )


def centered_gray(image):
    import cv2

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_RGB2GRAY,
    ).astype(np.float32)

    return gray - gray.mean()


def find_reuse(a, b):
    """Find the best overlap-normalized correlation."""
    import cv2

    for image in (a, b):
        if image.shape != (PATCH, PATCH, 3):
            raise ValueError(
                "Expected two 128x128 RGB patches."
            )

        if image.dtype != np.uint8:
            raise ValueError("Expected uint8 image data.")

    first = centered_gray(a)

    padded = np.pad(
        first,
        (
            (PATCH - 1, PATCH - 1),
            (PATCH - 1, PATCH - 1),
        ),
    )

    sum_a = rectangle_sums(first, LO, HI)

    var_a = (
        rectangle_sums(first**2, LO, HI)
        - sum_a**2 / AREA
    )

    best = None

    for rotated, angle, reflected in orientations(b):
        second = centered_gray(rotated)

        sum_b = rectangle_sums(second, B_LO, B_HI)

        var_b = (
            rectangle_sums(second**2, B_LO, B_HI)
            - sum_b**2 / AREA
        )

        cross = cv2.matchTemplate(
            padded,
            second,
            cv2.TM_CCORR,
        ).astype(np.float64)

        covariance = cross - sum_a * sum_b / AREA

        denominator = np.sqrt(
            np.maximum(var_a * var_b, 1e-12)
        )

        correlation = np.clip(
            covariance / denominator,
            -1.0,
            1.0,
        )

        valid = (
            (AREA >= MIN_OVERLAP * PATCH**2)
            & (var_a / AREA >= MIN_VARIANCE)
            & (var_b / AREA >= MIN_VARIANCE)
        )

        if not valid.any():
            continue

        correlation[~valid] = -np.inf

        i, j = np.unravel_index(
            correlation.argmax(),
            correlation.shape,
        )

        score = max(0.0, float(correlation[i, j]))

        candidate = ReuseMatch(
            score=score,
            overlap_fraction=float(
                AREA[i, j] / PATCH**2
            ),
            shift_y=int(SHIFTS[i]),
            shift_x=int(SHIFTS[j]),
            rotation_ccw=angle,
            reflected=reflected,
        )

        if best is None or candidate.score > best.score:
            best = candidate

    return best
