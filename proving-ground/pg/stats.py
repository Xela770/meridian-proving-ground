"""Small-sample honesty: Wilson 95% interval and a three-way verdict."""
import math


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def verdict(k: int, n: int, threshold: float, at_least: bool = True) -> str:
    """PASS / FAIL, or TOO CLOSE TO CALL when the interval straddles the threshold."""
    if n == 0:
        return "NO DATA"
    lo, hi = wilson(k, n)
    if at_least:
        if lo >= threshold:
            return "PASS"
        if hi < threshold:
            return "FAIL"
    else:
        if hi <= threshold:
            return "PASS"
        if lo > threshold:
            return "FAIL"
    return "TOO CLOSE TO CALL"
