from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RankedChannel:
    name: str
    chunk_ids: tuple[str, ...]
    weight: float = 1.0


def reciprocal_rank_fusion(
    channels: tuple[RankedChannel, ...],
    *,
    k: int = 60,
) -> dict[str, float]:
    scores: dict[str, float] = {}
    for channel in channels:
        for rank, chunk_id in enumerate(channel.chunk_ids, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + channel.weight / (k + rank)
    return {
        chunk_id: round(score, 9)
        for chunk_id, score in sorted(
            scores.items(),
            key=lambda item: (-item[1], item[0]),
        )
    }
