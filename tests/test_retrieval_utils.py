from types import SimpleNamespace

import pytest

from app.utils.retrieval_utils import reciprocal_rank_fusion


@pytest.fixture
def chunks():
    return {
        "a": SimpleNamespace(id=1, chunk_text="A"),
        "b": SimpleNamespace(id=2, chunk_text="B"),
        "c": SimpleNamespace(id=3, chunk_text="C"),
    }


def test_zero_based_first_rank_scores_and_order(chunks):
    fused = reciprocal_rank_fusion(
        [[chunks["a"], chunks["b"], chunks["c"]]],
        k=2,
    )

    assert [item["chunk_id"] for item in fused] == [1, 2, 3]
    assert [item["rrf_score"] for item in fused] == pytest.approx(
        [1 / 2, 1 / 3, 1 / 4]
    )


def test_duplicate_chunk_ids_accumulate_scores_across_lists(chunks):
    fused = reciprocal_rank_fusion(
        [
            [chunks["a"], chunks["b"]],
            [chunks["b"], chunks["c"]],
        ],
        k=2,
    )

    assert [item["chunk_id"] for item in fused] == [2, 1, 3]
    assert {
        item["chunk_id"]: item["rrf_score"] for item in fused
    } == pytest.approx({1: 1 / 2, 2: 1 / 3 + 1 / 2, 3: 1 / 3})


def test_equal_scores_preserve_first_seen_order(chunks):
    fused = reciprocal_rank_fusion(
        [
            [chunks["a"], chunks["b"]],
            [chunks["b"], chunks["a"]],
        ],
        k=2,
    )

    assert [item["chunk_id"] for item in fused] == [1, 2]
    assert [item["rrf_score"] for item in fused] == pytest.approx(
        [1 / 2 + 1 / 3, 1 / 3 + 1 / 2]
    )