# T05 Repository RAG Evidence

> 总体状态：NOT MET。本文件随 T05 切片更新，只有设计第 17、21 节全部门禁实际通过后才可标记完成。

## T05-A 索引基础与 Repository Map

实现：安全文件扫描与清单、Python AST / Tree-sitter / Markdown 结构切分、超长节点拆分、
Repository Map 构建与 Artifact 发布、版本和文件清单驱动的缓存判定。

失败路径：隐藏/凭证/vendor/generated/二进制文件排除；Workspace 外 symlink 或 Windows
junction 拒绝；空行与超长结构边界；manifest 缺失或损坏；版本不兼容触发重建。

实际验证（2026-12-05）：

```text
pytest tests/unit/search tests/component/repository -q
13 passed in 1.43s

pytest tests/unit tests/contract tests/component -q
125 passed, 1 skipped in 12.09s

ruff check <T05-A source and tests>
All checks passed!

ty check <T05-A source>
All checks passed!

pyright <T05-A source>
0 errors, 0 warnings, 0 informations

lint-imports
Contracts: 5 kept, 0 broken.
```

未满足：T05-B 至 T05-E 尚未实施；未运行真实模型、B0-B3 质量对照或 T05 完整里程碑门禁。

## T05-B BM25 与 SQLite 索引核心

实现：代码感知分词、BM25F 四字段权重、SQLite 倒排与字段统计、原子全量构建、按文件
SHA 增量更新、同 manifest 复用、损坏索引重建和同 Workspace 构建互斥。

失败路径：标识符/路径/中文分词、字段权重排序、文件修改与删除、数据库损坏、并发构建。

实际验证（2026-12-05）：

```text
pytest tests/unit/search/test_bm25.py tests/component/repository/test_local_repository_index.py -q
5 passed in 1.13s

pytest tests/unit/search tests/component/repository -q
18 passed in 1.98s

ruff / ty / pyright <search adapters>
passed
```

未满足：B1 固定查询评测将在 T05-E 的统一 60+ 查询集上执行；当前不得据此声明检索质量达标。

## T05-C 双 Dense 与 RRF 核心

实现：FastEmbed 代码/多语言模型注册、线程安全单例、批次嵌入、加载与推理超时、SQLite
向量缓存、余弦召回、三通道 RRF、单 Dense 通道失败降级。默认模型名称和维度与批准设计一致。

失败路径：同模型重复加载、批量边界、模型加载超时、代码通道不可用、无词法匹配的跨语言查询。

实际验证（2026-12-05）：

```text
pytest tests/unit/search/test_fusion.py tests/unit/search/test_embedding_models.py \
  tests/component/repository/test_hybrid_repository_search.py -q
5 passed in 3.06s

pytest tests/unit/search tests/component/repository -q
23 passed in 3.68s

ruff / ty / pyright <search and embedding contracts>
passed
```

未满足：真实模型 Integration、B2 固定查询评测和取消恢复仍需在 T05-E 门禁中执行。

## T05-D Rerank、工具与引用核心

实现：FastEmbed BGE Reranker、RRF Top 30 重排、失败回退 RRF、文件/行级引用、邻近行预览、
`search_repository` Tool Schema/Registry/Runtime/Path Guard、`SEARCH_EVIDENCE` Artifact 和
Context tool evidence 注入。

失败路径：重排模型超时、重排失败、路径越界、无 Artifact Store、恶意检索文本优先级。

实际验证（2026-12-05）：

```text
pytest tests/unit/search tests/component/repository \
  tests/component/runtime/test_repository_search_context.py \
  tests/contract/test_extension_ports.py -q
32 passed in 4.73s

ruff / ty / pyright <search, tool, composition and context contracts>
passed
```

未满足：B3 固定查询质量、真实模型 Integration、搜索 Event/Metrics/UI 证据仍在 T05-E。
