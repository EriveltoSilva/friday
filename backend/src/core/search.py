"""Weighted reciprocal rank fusion (OpenJarvis' tools/storage/hybrid.py, in our terms):
several rankings of the same things, fused into one.

    fuse({"text": [a, b], "vector": [b, c]}, {"text": 0.5, "vector": 0.5})
        -> [(b, 0.5/62 + 0.5/61), (a, ...), (c, ...)]

score = Σ weight / (k + rank), rank from 1, k = 60: something high in two lists beats
something first in only one; a ranker that found nothing simply adds nothing.
"""

from collections.abc import Hashable

RRF_K = 60


def fuse[K: Hashable](
    rankings: dict[str, list[K]], weights: dict[str, float], k: int = RRF_K
) -> list[tuple[K, float]]:
    scores: dict[K, float] = {}
    for name, keys in rankings.items():
        for rank, key in enumerate(keys, 1):
            scores[key] = scores.get(key, 0.0) + weights.get(name, 0.5) / (k + rank)
    return sorted(scores.items(), key=lambda kv: -kv[1])
