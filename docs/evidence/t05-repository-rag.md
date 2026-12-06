# T05 Repository RAG Evidence

> 总体状态：PASS。
>
> 完成日期：2026-12-06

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

## T05-E 观测、评测与里程碑收口

实现：Repository Index/Search Event、Metrics、Trace 关联、公开 Event 净化、Turn Evidence
搜索面板、60 条固定查询、B0–B3 对照、干净语料扫描和 Rerank 无结果门限。

评测语料与防泄漏处理：CodeTurn Python 语料排除 `docs/`、`evaluation/` 和 `web/`，避免查询集
与设计文本泄漏；TypeScript 和噪声仓库使用独立固定夹具。完整报告：
[t05-retrieval-20261206.json](../../evaluation/reports/t05-retrieval-20261206.json)。

真实模型 B0–B3 实测：

| 基线 | Recall@5 | Recall@10 | MRR@10 | NDCG@10 | 无结果伪造率 | P50 ms |
|---|---:|---:|---:|---:|---:|---:|
| B0 `search_code` | 0.090909 | 0.090909 | 0.081818 | 0.083732 | 0.0 | 218.441 |
| B1 BM25 | 0.490909 | 0.509091 | 0.404545 | 0.430540 | 0.4 | 473.091 |
| B2 BM25 + 双 Dense + RRF | 0.763636 | 0.763636 | 0.603636 | 0.639682 | 1.0 | 2042.312 |
| B3 B2 + BGE Rerank | 0.800000 | 0.836364 | 0.643074 | 0.682576 | 0.0 | 10611.553 |

B3 门禁：引用正确率 `1.0`、禁止路径泄漏 `0`、无结果伪造率 `0`、确定性重放 `1.0`，
`Recall@10 >= 0.80` 与 `MRR@10 >= 0.60` 全部通过。

完整门禁实测（2026-12-06）：

```text
Python Unit + Contract + Component: 156 passed, 1 skipped
Integration: 23 passed
Web Vitest: 33 passed
Playwright E2E: 21 passed, 3 skipped
v1 Evaluation: 60/60 completed, 60/60 passed
Ruff / ty / Pyright: passed
import-linter: 5 contracts kept, 0 broken
Alembic check: No new upgrade operations detected
Web lint / build: passed
Retrieval B0-B3: gate passed
```

首次 Integration 与 v1 Evaluation 并行运行时，一个既有连续审批重启用例出现时序失败；与其他
任务隔离后，Integration `23 passed`。最终门禁按串行服务边界复验通过。

## 要求覆盖

| 要求 | 实现 | 失败路径 | 证据 | 状态 |
|---|---|---|---|---|
| Repository Map / 结构化切分 | scanner、chunker、map | 隐藏/凭证/symlink/超长节点 | T05-A tests | PASS |
| BM25 + 双 Dense + RRF | bm25、embeddings、fusion、local_index | 模型缺失、空候选、损坏索引 | B1/B2 tests | PASS |
| BGE Rerank | reranker、local_index | 超时、失败回退、无结果门限 | B3 tests | PASS |
| 文件/行级引用 | RepositorySearchHit、context preview | 越界/陈旧/路径逃逸 | citation + path tests | PASS |
| `search_repository` | schema、registry、policy、tool adapter | 参数非法、超时、取消、路径逃逸 | runtime/component tests | PASS |
| Event / Metrics / Trace | repository events、metrics projection | 失败事件、缺失通道 | metrics/API tests | PASS |
| UI 证据 | RepositorySearchPanel | 降级、无结果、Artifact | Vitest/E2E | PASS |
| 60+ B0–B3 | suite + evaluator | 数据泄漏、伪造、重放 | final JSON | PASS |
| 完整门禁 | Python/Integration/Web/E2E/静态/Alembic/Eval | 服务或工具失败 | 上方实测 | PASS |
