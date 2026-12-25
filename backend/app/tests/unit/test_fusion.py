"""Reciprocal Rank Fusion."""

from __future__ import annotations

import pytest

from app.services.retrieval.fusion import reciprocal_rank_fusion


def test_items_in_both_lists_win() -> None:
    dense = ["a", "b", "c"]
    keyword = ["c", "d", "a"]
    fused = reciprocal_rank_fusion([dense, keyword], k=60)
    order = [item for item, _ in fused]
    assert order[:2] == ["a", "c"]  # in both lists
    assert set(order) == {"a", "b", "c", "d"}
    scores = dict(fused)
    assert scores["a"] == pytest.approx(1 / 61 + 1 / 63)
    assert scores["d"] == pytest.approx(1 / 62)


def test_ties_keep_first_seen_order_and_duplicates_vote_once() -> None:
    fused = reciprocal_rank_fusion([["x", "x", "y"], ["y", "x"]], k=0)
    # The repeated "x" does not vote again (it still occupies rank 2 in list 1).
    assert dict(fused) == {"x": 1 + 1 / 2, "y": 1 / 3 + 1}
    assert [item for item, _ in fused] == ["x", "y"]


def test_empty_and_invalid() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[], []]) == []
    with pytest.raises(ValueError, match="k"):
        reciprocal_rank_fusion([["a"]], k=-1)


def test_select_sources_keeps_the_top_passages_of_a_multi_part_question() -> None:
    from types import SimpleNamespace
    from typing import Any, cast

    from app.services.retrieval.service import RetrievalConfig, RetrievedChunk, select_sources

    def chunk(score: float) -> RetrievedChunk:
        return RetrievedChunk(cast(Any, SimpleNamespace(id=score)), score)

    # Business class passage (0.34), hotel passage (0.001), noise below.
    scored = [chunk(0.34), chunk(0.001), chunk(0.0008), chunk(0.0005), chunk(0.0001)]
    cfg = RetrievalConfig(top_k=6, min_sources=3)
    assert [c.score for c in select_sources(scored, 0.2, cfg)] == [0.34, 0.001, 0.0008]

    # Strong extra passages beyond the floor still count; top_k caps everything.
    strong = [chunk(s) for s in (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3)]
    assert len(select_sources(strong, 0.2, cfg)) == 6
    assert len(select_sources(scored, 0.2, RetrievalConfig(top_k=2, min_sources=3))) == 2
    assert len(select_sources(scored, 0.2, RetrievalConfig(top_k=6, min_sources=1))) == 1
