"""Version parsing and comparison helpers."""
from __future__ import annotations

import re

_NUM_RE = re.compile(r"\d+")


def version_tuple(value: str | None) -> list[int]:
    if not value:
        return []
    return [int(x) for x in _NUM_RE.findall(str(value))[:10]]


def compare_versions(a: str | None, b: str | None) -> int:
    """Return 1 if a > b, -1 if a < b, 0 if equal/unknown.

    Missing trailing components count as zero, so 4.2.1 == 4.2.1.0.
    """
    va, vb = version_tuple(a), version_tuple(b)
    if not va or not vb:
        return 0
    n = max(len(va), len(vb))
    va = va + [0] * (n - len(va))
    vb = vb + [0] * (n - len(vb))
    if va > vb:
        return 1
    if va < vb:
        return -1
    return 0


def is_newer(latest: str | None, installed: str | None) -> bool:
    return compare_versions(latest, installed) > 0
