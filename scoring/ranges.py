"""Show a score as a count with its likely range, never as a percentage alone.

A score on a few questions is partly luck. The range is the 95% range from the Wilson method,
which suits small sets: it never goes below 0% or above 100%, and a full score still gets a
range.
"""

from math import sqrt
from statistics import NormalDist

# How far each side of the middle to go, so that 95% of the curve is covered.
WIDTH = NormalDist().inv_cdf(0.975)


def likely_range(count: int, total: int) -> tuple[float, float]:
    """Return the lowest and highest share that fit this count, each from 0 to 1."""
    if not 0 <= count <= total or total == 0:
        raise ValueError(f"{count} of {total} is not a score")
    share, extra = count / total, WIDTH**2 / total
    middle = share + extra / 2
    reach = WIDTH * sqrt((share * (1 - share) + extra / 4) / total)
    return max(0.0, (middle - reach) / (1 + extra)), min(1.0, (middle + reach) / (1 + extra))


def with_range(count: int, total: int) -> str:
    """Return a score in words, such as "20 of 24 (likely range 64% to 93%)"."""
    if total == 0:
        return "0 of 0"
    low, high = likely_range(count, total)
    return f"{count} of {total} (likely range {low:.0%} to {high:.0%})"
