from codeturn.adapters.search.fusion import RankedChannel, reciprocal_rank_fusion


def test_rrf_merges_channels_by_weighted_reciprocal_rank() -> None:
    fused = reciprocal_rank_fusion(
        (
            RankedChannel("bm25", ("a", "b", "c")),
            RankedChannel("code_dense", ("b", "a")),
            RankedChannel("multilingual_dense", ("c", "b")),
        ),
        k=60,
    )

    assert list(fused) == ["b", "a", "c"]
    assert fused["b"] == round(1 / 62 + 1 / 61 + 1 / 62, 9)
