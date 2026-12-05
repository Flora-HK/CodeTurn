import hashlib

from codeturn.adapters.search.bm25 import BM25Config, BM25Index, code_tokens
from codeturn.domain.extensions import RepositoryChunk


def chunk(path: str, symbol: str | None, content: str) -> RepositoryChunk:
    content_sha = hashlib.sha256(content.encode()).hexdigest()
    return RepositoryChunk(
        chunk_id=content_sha,
        path=path,
        language="python",
        start_line=1,
        end_line=max(1, len(content.splitlines())),
        symbol=symbol,
        symbol_kind="function" if symbol else "symbol",
        content=content,
        content_sha256=content_sha,
        chunk_sha256=content_sha,
    )


def test_code_tokens_split_identifiers_paths_errors_and_chinese_stably() -> None:
    tokens = code_tokens(
        "HTTPServer parseHTTPResponse snake_case TOOL_ARGUMENT_INVALID "
        "src/adapters/search.py 仓库检索"
    )

    assert {"httpserver", "http", "server", "parse", "response", "snake", "case"} <= set(
        tokens
    )
    assert {"tool_argument_invalid", "tool", "argument", "invalid"} <= set(tokens)
    assert {"src/adapters/search.py", "src", "adapters", "search", "py"} <= set(tokens)
    assert {"仓库", "库检", "检索"} <= set(tokens)
    assert tokens == code_tokens(
        "HTTPServer parseHTTPResponse snake_case TOOL_ARGUMENT_INVALID "
        "src/adapters/search.py 仓库检索"
    )


def test_bm25f_uses_symbol_path_and_code_field_weights() -> None:
    documents = (
        chunk(
            "src/parser.py",
            "parse_config",
            "def parse_config():\n    return load()\n",
        ),
        chunk(
            "src/service.py",
            "service",
            "def service():\n    # parse_config appears only in a comment\n    return 1\n",
        ),
        chunk(
            "tests/test_service.py",
            "test_service",
            "def test_service():\n    assert service() == 1\n",
        ),
    )
    index = BM25Index(documents, config=BM25Config())

    hits = index.search("parse_config", limit=3)

    assert [hit.chunk_id for hit in hits] == [documents[0].chunk_id, documents[1].chunk_id]
    assert hits[0].score > hits[1].score
