"""Reciprocal Rank Fusion (Cormack et al., 2009)."""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from typing import TypeVar

T = TypeVar("T", bound=Hashable)


def reciprocal_rank_fusion(  # noqa: UP047 (runs on 3.11 in local tooling)
    rankings: Sequence[Sequence[T]], *, k: int = 60
) -> list[tuple[T, float]]:
    """Merge ranked lists: ``score(d) = sum(1 / (k + rank_i(d)))`` over lists containing d.

    RRF needs no score calibration, so cosine distances and ``ts_rank`` values can be
    combined directly. ``k`` damps the influence of top ranks (60 is the standard).
    Ties keep the order in which items were first seen.
    """
    if k < 0:
        raise ValueError("k must be non-negative")
    scores: dict[T, float] = {}
    first_seen: dict[T, int] = {}
    for ranking in rankings:
        seen: set[T] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:  # a list should not vote twice for the same item
                continue
            seen.add(item)
            first_seen.setdefault(item, len(first_seen))
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], first_seen[pair[0]]))
