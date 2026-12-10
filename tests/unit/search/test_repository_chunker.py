from codeturn.adapters.search.chunker import RepositoryChunkConfig, RepositoryChunker


def test_python_chunks_follow_ast_symbols_and_keep_real_line_ranges() -> None:
    source = (
        "from pathlib import Path\n"
        "\n"
        "class Service:\n"
        "    def run(self) -> int:\n"
        "        return 1\n"
        "\n"
        "def helper(value: int) -> int:\n"
        "    return value + 1\n"
        "\n"
        "RESULT = helper(1)\n"
    )

    chunks = RepositoryChunker().chunk_file("src/service.py", "python", source)

    assert {(chunk.symbol, chunk.start_line, chunk.end_line) for chunk in chunks} == {
        (None, 1, 2),
        ("Service", 3, 5),
        ("Service.run", 4, 5),
        ("helper", 7, 8),
        (None, 10, 10),
    }
    assert all(chunk.path == "src/service.py" for chunk in chunks)
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)


def test_large_function_is_split_into_bounded_overlapping_chunks() -> None:
    body = "\n".join(f"    value_{index} = {index}" for index in range(240))
    source = f"def large() -> None:\n{body}\n"
    config = RepositoryChunkConfig(max_chunk_tokens=120, overlap_tokens=20)

    chunks = RepositoryChunker(config).chunk_file("large.py", "python", source)

    assert len(chunks) > 1
    assert all(chunk.symbol == "large" for chunk in chunks)
    assert chunks[0].start_line == 1
    assert all(chunk.end_line <= 241 for chunk in chunks)
    assert all(chunk.end_line - chunk.start_line + 1 < 241 for chunk in chunks)
    assert chunks[1].start_line <= chunks[0].end_line


def test_typescript_symbols_include_classes_methods_and_functions() -> None:
    source = (
        "export class SearchService {\n"
        "  async run(): Promise<number> {\n"
        "    return 1;\n"
        "  }\n"
        "}\n"
        "\n"
        "export function stable(): number {\n"
        "  return 2;\n"
        "}\n"
        "\n"
        "const handler = () => 3;\n"
    )

    chunks = RepositoryChunker().chunk_file("src/search.ts", "typescript", source)

    symbols = {chunk.symbol for chunk in chunks}
    assert {"SearchService", "SearchService.run", "stable", "handler"} <= symbols
    assert all(chunk.start_line <= chunk.end_line for chunk in chunks)


def test_markdown_chunks_follow_heading_hierarchy() -> None:
    source = (
        "# Repository\n"
        "Intro.\n"
        "## Search\n"
        "Details.\n"
        "### Ranking\n"
        "More details.\n"
    )

    chunks = RepositoryChunker().chunk_file("README.md", "markdown", source)

    assert {(chunk.symbol, chunk.start_line, chunk.end_line) for chunk in chunks} == {
        ("Repository", 1, 2),
        ("Repository > Search", 3, 4),
        ("Repository > Search > Ranking", 5, 6),
    }
