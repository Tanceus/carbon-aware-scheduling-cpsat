"""Global seed control.

Every random draw in this repository comes from a ``random.Random`` seeded by
``derive_seed(base_seed, *keys)``. The derivation uses SHA-256 (not Python's
salted ``hash``), so a given (base seed, keys) pair maps to the same integer on
every machine and every run.

Draws use only ``Random.random()``, the one method whose output sequence
Python guarantees across versions for a given seed; integers and weighted
choices are built from it here rather than with ``randint``/``choices``.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from typing import TypeVar

BASE_SEED = 20260101

T = TypeVar("T")


def derive_seed(base: int, *keys: object) -> int:
    """Stable 63-bit seed from a base seed and any printable keys."""
    text = "|".join([str(base), *(repr(k) for k in keys)])
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") >> 1


def rng(seed: int) -> random.Random:
    return random.Random(seed)


def rand_int(r: random.Random, lo: int, hi: int) -> int:
    """Uniform integer in ``[lo, hi]`` (inclusive)."""
    if hi < lo:
        raise ValueError("empty range")
    return lo + int(r.random() * (hi - lo + 1))


def rand_uniform(r: random.Random, lo: float, hi: float) -> float:
    return lo + (hi - lo) * r.random()


def rand_choice(r: random.Random, items: Sequence[T], weights: Sequence[float] | None = None) -> T:
    if not items:
        raise ValueError("empty choice")
    if weights is None:
        return items[int(r.random() * len(items))]
    total = float(sum(weights))
    u = r.random() * total
    acc = 0.0
    for item, w in zip(items, weights, strict=True):
        acc += w
        if u < acc:
            return item
    return items[-1]


def shuffled(r: random.Random, items: Sequence[T]) -> list[T]:
    """Fisher-Yates shuffle driven by ``random()`` only."""
    out = list(items)
    for i in range(len(out) - 1, 0, -1):
        j = int(r.random() * (i + 1))
        out[i], out[j] = out[j], out[i]
    return out
