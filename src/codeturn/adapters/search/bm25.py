import math
import re
from collections import Counter
from dataclasses import dataclass

from codeturn.domain.extensions import RepositoryChunk

_TOKEN_PATTERN = re.compile(
    r"[A-Za-z_][A-Za-z0-9_.:/-]*|[\u3400-\u4dbf\u4e00-\u9fff]+|\d+"
)
_CAMEL_BOUNDARY_1 = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_BOUNDARY_2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_SEPARATORS = re.compile(r"[./:_-]+")


@dataclass(frozen=True, slots=True)
class BM25Config:
    k1: float = 1.2
    b: float = 0.65
    symbol_weight: float = 3.0
    path_weight: float = 2.0
    code_weight: float = 1.0
    doc_weight: float = 0.5
    version: str = "bm25f-v1"


@dataclass(frozen=True, slots=True)
class BM25Hit:
    chunk: RepositoryChunk
    score: float
    rank: int

    @property
    def chunk_id(self) -> str:
        return self.chunk.chunk_id

    @property
    def path(self) -> str:
        return self.chunk.path

    @property
    def start_line(self) -> int:
        return self.chunk.start_line

    @property
    def end_line(self) -> int:
        return self.chunk.end_line

    @property
    def symbol(self) -> str | None:
        return self.chunk.symbol


class BM25Index:
    def __init__(
        self,
        chunks: tuple[RepositoryChunk, ...],
        *,
        config: BM25Config | None = None,
    ) -> None:
        self._config = config or BM25Config()
        self._chunks = {chunk.chunk_id: chunk for chunk in chunks}
        self._field_terms: dict[str, dict[str, Counter[str]]] = {}
        self._field_lengths: dict[str, dict[str, int]] = {}
        self._average_lengths = {
            "symbol": 0.0,
            "path": 0.0,
            "code": 0.0,
            "doc": 0.0,
        }
        totals = Counter[str]()
        for chunk in chunks:
            fields = _field_tokens(chunk)
            self._field_terms[chunk.chunk_id] = {
                field: Counter(tokens) for field, tokens in fields.items()
            }
            lengths = {
                field: len(tokens)
                for field, tokens in fields.items()
            }
            self._field_lengths[chunk.chunk_id] = lengths
            totals.update(lengths)
        if chunks:
            self._average_lengths = {
                field: totals[field] / len(chunks) for field in self._average_lengths
            }

    def search(self, query: str, *, limit: int) -> tuple[BM25Hit, ...]:
        query_terms = Counter(code_tokens(query))
        if not query_terms:
            return ()
        document_count = len(self._chunks)
        document_frequency = Counter[str]()
        for field_terms in self._field_terms.values():
            seen: set[str] = set()
            for counter in field_terms.values():
                seen.update(counter)
            document_frequency.update(seen & query_terms.keys())
        scores: list[tuple[float, RepositoryChunk]] = []
        weights = {
            "symbol": self._config.symbol_weight,
            "path": self._config.path_weight,
            "code": self._config.code_weight,
            "doc": self._config.doc_weight,
        }
        for chunk_id, field_terms in self._field_terms.items():
            score = 0.0
            matched = False
            for term, query_frequency in query_terms.items():
                weighted_tf = 0.0
                for field in weights:
                    frequency = field_terms[field][term]
                    if not frequency:
                        continue
                    matched = True
                    length = self._field_lengths[chunk_id][field]
                    average = self._average_lengths[field] or 1.0
                    normalized = frequency / (
                        1 - self._config.b + self._config.b * length / average
                    )
                    weighted_tf += weights[field] * normalized
                if not weighted_tf:
                    continue
                frequency = document_frequency[term]
                inverse_frequency = math.log(
                    1 + (document_count - frequency + 0.5) / (frequency + 0.5)
                )
                score += (
                    query_frequency
                    * inverse_frequency
                    * weighted_tf
                    * (self._config.k1 + 1)
                    / (self._config.k1 + weighted_tf)
                )
            if matched:
                scores.append((score, self._chunks[chunk_id]))
        scores.sort(key=lambda item: (-item[0], item[1].path, item[1].start_line))
        return tuple(
            BM25Hit(chunk=chunk, score=round(score, 9), rank=rank)
            for rank, (score, chunk) in enumerate(scores[:limit], start=1)
        )


def code_tokens(value: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(value):
        raw = match.group()
        if _is_cjk(raw):
            tokens.append(raw)
            if len(raw) > 1:
                tokens.extend(raw[index : index + 2] for index in range(len(raw) - 1))
            continue
        lowered = raw.casefold()
        tokens.append(lowered)
        if any(separator in lowered for separator in "./:_-"):
            parts = [part for part in _SEPARATORS.split(lowered) if part]
            tokens.extend(part for part in parts if part != lowered)
            for part in parts:
                tokens.extend(_camel_tokens(part))
        else:
            tokens.extend(_camel_tokens(raw))
    return tokens


def _camel_tokens(value: str) -> list[str]:
    separated = _CAMEL_BOUNDARY_2.sub(r"\1 \2", value)
    separated = _CAMEL_BOUNDARY_1.sub(r"\1 \2", separated)
    lowered = value.casefold()
    return [
        token.casefold()
        for token in separated.split()
        if token.casefold() != lowered
    ]


def _is_cjk(value: str) -> bool:
    return bool(value) and all("\u3400" <= character <= "\u9fff" for character in value)


def _field_tokens(chunk: RepositoryChunk) -> dict[str, list[str]]:
    doc_parts = re.findall(r"#[^\n]*|(?:'''|\"\"\")[\s\S]*?(?:'''|\"\"\")", chunk.content)
    return {
        "symbol": code_tokens(chunk.symbol or ""),
        "path": code_tokens(chunk.path),
        "code": code_tokens(chunk.content),
        "doc": code_tokens("\n".join(doc_parts)),
    }
