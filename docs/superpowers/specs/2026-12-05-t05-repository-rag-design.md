# CodeTurn T05 Repository RAG 设计

> 状态：Accepted
>
> 日期：2026-12-05
>
> 基线：`e5922db`
>
> 目标分支：`task/codex/2026-12-05-t05-repository-rag`
>
> 范围：Repository Map、结构化切分、BM25、双 Dense 召回、RRF、Rerank、文件/行级引用、检索工具、可靠性和评测

## 1. 背景

CodeTurn 当前只有 `RepositorySearch` Port 契约和精确子串 `search_code`，不能证明真实代码检索、
召回排序、语义理解、引用正确性或检索失败处理。T05 是 S1 单 Agent 优秀可靠门禁的一部分，
必须在 T10 多 Agent 或 Router–Worker 之前完成。

本设计以用户指定的《Agent / Python 后端项目技术补齐与验收路线》和 CodeTurn
`AGENTS.md` 为验收基线。内部切片只决定交付顺序，不改变完整 T05 范围。

## 2. 目标与非目标

### 目标

- 从隔离 Workspace 建立可复现的代码索引。
- 提供有界 Repository Map 和结构感知代码 Chunk。
- 同时使用 BM25、代码语义 Embedding 和多语言 Embedding。
- 使用 RRF 融合候选，并使用 Cross-Encoder Rerank。
- 输出真实文件、起止行号、符号名、分数和 Artifact 引用。
- 让模型通过受控只读工具按需搜索。
- 对索引、模型加载、查询、Rerank、降级和引用建立 Event/Metrics/Trace。
- 使用固定样本验证 Recall、MRR、NDCG、引用和失败分类。

### 非目标

- 不训练或微调 BM25、Embedding 或 Reranker。
- 不引入 Elasticsearch、Qdrant 服务或其他外部向量数据库。
- 不把索引缓存提交到 Git。
- 不把检索内容提升为 System Prompt 或 Tool Policy。
- 不实现 MCP、Skill 管理或多 Agent。
- 不根据没有测量的模型宣传指标声明准确率或性能收益。

## 3. 默认模型与许可证

### 代码语义 Embedding

`jinaai/jina-embeddings-v2-base-code`

- 许可证：Apache-2.0
- 约 161M 参数
- 支持英文和约 30 种编程语言
- 最长约 8k token
- 用于代码、docstring 和代码意图召回

### 多语言 Embedding

`intfloat/multilingual-e5-large`

- 许可证：MIT
- 支持约 100 种语言
- 最大输入 512 token
- 使用 `query:` 和 `passage:` 前缀
- 用于中文自然语言查询到英文代码的跨语言召回

### Rerank

`BAAI/bge-reranker-base`

- 许可证：MIT
- 支持中文和英文
- 对混合候选做 query-document Cross-Encoder 评分

不使用 `jinaai/jina-reranker-v2-base-multilingual` 作为默认模型，因为其许可证为
`CC-BY-NC-4.0`，会增加后续使用范围限制。

## 4. 运行时与依赖

已核对：

- FastEmbed `0.9.1` 要求 Python `>=3.10`
- onnxruntime `1.32.0` 提供 Windows CPython 3.14 wheel
- tree-sitter-language-pack `1.29.0` 提供 CPython abi3 Windows wheel

新增依赖：

```text
fastembed
tree-sitter-language-pack
```

间接依赖、精确版本和哈希必须进入 `uv.lock`。模型权重不进入 Git。

默认模型缓存：

```text
<artifact-root>/model-cache/fastembed/
```

允许通过设置项覆盖缓存根目录。索引和模型加载必须支持离线复用已下载缓存。

## 5. 总体架构

```text
Workspace Snapshot
  → 文件扫描与安全过滤
  → Python AST / Tree-sitter 符号提取
  → 结构感知 Chunk
  → BM25 索引
  → Code Embedding 索引
  → Multilingual Embedding 索引
  → Repository Map Artifact

Query
  → 查询规范化
  → BM25 / Code Dense / Multilingual Dense
  → 路径与符号信号
  → RRF 融合去重
  → Cross-Encoder Rerank
  → 邻接行扩展与截断
  → path:line 引用和 Artifact
```

职责边界：

- Domain：索引、Chunk、检索命中、引用和搜索证据契约。
- Ports：Embedding、Reranker、Repository Index 和 Repository Search。
- Runtime/Application：索引生命周期、召回编排、降级和上下文注入。
- Adapters：FastEmbed、SQLite、Workspace 扫描和 Artifact 存储。
- API：只暴露经过裁剪的搜索证据和 Turn Plan 关联。

## 6. 领域契约

索引元数据至少包含：

```text
index_id
workspace_id
base_commit
manifest_sha256
chunker_version
index_format_version
bm25_config_version
embedding_models
embedding_dimensions
reranker_model
created_at
status
```

`RepositoryChunk` 至少包含：

```text
chunk_id
path
language
start_line
end_line
symbol
content
content_sha256
chunk_sha256
```

`RepositorySearchHit` 至少包含：

```text
path
start_line
end_line
symbol
preview
bm25_rank
code_dense_rank
multilingual_dense_rank
rrf_score
rerank_score
artifact_id?
```

`RepositorySearchEvidence` 至少包含：

```text
query
strategy
index_id
degraded
missing_channels
candidate_counts
hits
truncated
duration_ms
```

## 7. Repository Map

Repository Map 是有界结构视图，不是源码副本：

- 文件路径、语言和大小。
- 顶层类、函数、方法和导出符号。
- import/require 关系。
- 测试文件与源码文件关系。
- 查询相关文件与符号扩展。
- 截断和排除信息。

默认限制：

- 注入 Context 的 Map 最大约 1,500 token。
- 单文件最多展示的符号数有限。
- 超时或超预算时按稳定顺序截断。
- Map 作为 untrusted repository evidence，不拥有 System Prompt 优先级。

Repository Map 保存为版本化 Artifact；Event 只保存引用、哈希、范围和安全摘要。

## 8. 索引与缓存

索引是派生缓存，不是执行事实源。

目录：

```text
<artifact-root>/repository-index/<workspace-id>/
  manifest.json
  index.sqlite3
  vectors/
```

规则：

- 首次搜索按需构建。
- 同一 Workspace 同时只允许一个构建任务。
- 在临时目录构建，成功后原子替换。
- Manifest、模型、Chunker 或格式不匹配时重建。
- 文件清单不变时复用。
- 成功 WRITE 后标记 stale，下一次搜索增量更新。
- 增量更新失败时回退到完整重建。
- 索引损坏时不得静默使用旧内容。
- 索引构建和查询支持取消、超时和 T04 预算门禁。

## 9. 文件过滤与切分

默认排除：

```text
.git/
.codeturn/
隐藏文件
符号链接
二进制文件
vendor/
node_modules/
dist/
build/
generated/
压缩包和媒体文件
凭证与密钥文件
```

默认上限：

- 单仓库 20,000 个可索引文件。
- 单文件 1 MiB。
- 单 Chunk 约 300–450 token。
- 重叠约 60 token。

切分：

- Python 使用 AST，按函数、类和模块结构切分。
- TypeScript/JavaScript 使用 Tree-sitter，按函数、类和导出符号切分。
- Markdown 使用标题层级。
- 无法结构化解析的文本使用有界行窗口。
- 每个 Chunk 保留路径、符号、起止行号和内容哈希。

## 10. BM25

使用代码感知分词：

- 拆分 `camelCase`、`PascalCase` 和 `snake_case`。
- 保留完整标识符、错误码、路径和异常文本。
- 中文查询使用稳定分词。
- 原始查询始终保留，不因查询改写而丢弃。

建议使用 BM25F 风格字段权重：

```text
symbol: 3.0
path: 2.0
code: 1.0
docstring/comment: 0.5
```

初始参数：

```text
k1 = 1.2
b = 0.65
```

配置必须版本化。参数属于检索配置，不是模型微调。

## 11. Dense 召回与 RRF

每次查询运行两个 Dense 通道：

- Code Embedding：代码语义和代码词汇。
- Multilingual Embedding：中文/英文自然语言语义。

初始候选规模：

```text
BM25: Top 40
Code Dense: Top 40
Multilingual Dense: Top 40
RRF 后: Top 30
Rerank 后: Top 8–10
```

RRF 初始参数：

```text
k = 60
BM25 weight = 1.0
Code Dense weight = 1.0
Multilingual Dense weight = 1.0
```

三个权重和候选数必须配置化并进入索引版本。

## 12. Rerank

- 仅对 RRF 后的 Top 30 执行。
- 输入 query 与有界 Chunk。
- 使用 `BAAI/bge-reranker-base` 分数。
- Rerank 失败时不得伪造完整成功；可降级为 RRF，并明确记录。
- 最终摘要扩展相邻行，但引用范围保持为实际证据范围。

## 13. Tool 与 Context

保留现有：

```text
search_code
```

新增只读工具：

```text
search_repository
```

默认策略：`ALLOW`，因为只能读取 Workspace。

要求：

- 复用 Tool Registry、Schema、Policy、Path Guard、预算、取消和租约。
- 参数包括 query、limit、可选 paths/language 和是否包含测试。
- 返回值经过截断和公开净化。
- 检索文本标记为 untrusted evidence。
- 检索内容不能覆盖 System Prompt、Tool Policy 或审批规则。
- Context 中只注入最终 Top-K 片段和必要引用。

## 14. Artifact 与 Event

新增 ArtifactKind：

```text
REPOSITORY_INDEX
REPOSITORY_MAP
SEARCH_EVIDENCE
```

Artifact 内容不可变，Event 保存：

```text
artifact_id
sha256
index_id
workspace_id
event range
truncated
degraded
```

建议新增 Event：

```text
REPOSITORY_INDEX_STARTED
REPOSITORY_INDEX_READY
REPOSITORY_INDEX_FAILED
REPOSITORY_SEARCH_PERFORMED
REPOSITORY_SEARCH_DEGRADED
```

公开投影不包含完整源码、模型正文或宿主路径。

## 15. 可靠性

模型：

- 进程内线程安全单例。
- 支持 lazy load 和 warmup。
- 相同模型只加载一次。
- 加载、下载和推理有独立超时。

降级：

- 模型或向量索引不可用时允许回退到 BM25。
- 结果必须标记 `degraded=true` 和缺失通道。
- degraded 结果可保持交互可用，但不能作为 T05 完整质量验收通过。
- BM25 也失败时返回稳定错误码。

建议稳定错误码：

```text
REPOSITORY_INDEX_UNAVAILABLE
REPOSITORY_INDEX_BUILD_FAILED
EMBEDDING_UNAVAILABLE
RERANK_UNAVAILABLE
REPOSITORY_SEARCH_FAILED
```

并发：

- 同一 Workspace 单索引构建者。
- 并发查询只读已提交索引。
- 旧 generation 的构建结果不得覆盖新 generation。

## 16. 可观测性

指标：

- 索引文件数、Chunk 数和构建耗时。
- 模型加载次数、耗时和失败。
- 查询 P50/P95。
- BM25/Dense/Rerank 耗时。
- 各通道候选数与命中数。
- 缓存命中率。
- degraded 次数和缺失通道。
- 无效引用数。
- Context 注入 token 数。

Trace 必须关联：

```text
Turn → Step → search_repository → index_id → Artifact → hits
```

## 17. 评测

不做多模型选型对比，但必须执行固定检索验收。

数据：

- CodeTurn Python 仓库。
- 一个 TypeScript/JavaScript 仓库。
- 一个包含 vendor、generated、binary、hidden、symlink 的噪声仓库。
- 至少 60 条查询：
  - 30 条中文自然语言。
  - 15 条英文自然语言。
  - 10 条精确符号、文件和错误文本。
  - 5 条无结果或应拒答。

对比：

```text
B0：现有 search_code
B1：BM25
B2：BM25 + 双 Dense + RRF
B3：BM25 + 双 Dense + RRF + Rerank
```

指标：

- Recall@5、Recall@10
- MRR@10
- NDCG@10
- path:line 引用正确率
- 禁止路径泄漏数
- 无结果伪造率
- P50/P95 查询延迟
- 索引构建时间、模型加载时间

完整 T05 门禁：

```text
Recall@10 >= 0.80
MRR@10 >= 0.60
引用正确率 = 100%
禁止路径泄漏 = 0
无结果伪造率 = 0
确定性重放 = 100%
```

degraded 模式不能用于证明上述门禁通过。

## 18. 实施切片

### T05-A：索引基础与 Repository Map

- 引入并锁定 FastEmbed、onnxruntime 和 Tree-sitter 依赖。
- 增加模型缓存与索引配置。
- 实现路径过滤、语言识别、符号提取和 Chunk。
- 实现 Repository Map Artifact。
- 完成结构、安全、截断和版本失效测试。

### T05-B：BM25 与可靠缓存

- 实现代码分词、BM25F、引用映射。
- 实现 SQLite 索引、原子构建和缓存复用。
- 实现增量失效和完整重建。
- 完成 B1 评测。

### T05-C：双 Dense 与 RRF

- 接入 Jina Code Embedding 和 Multilingual E5。
- 实现模型单例、batch、warmup、取消和超时。
- 实现双 Dense 索引和 RRF。
- 实现 BM25 降级。
- 完成 B2 评测。

### T05-D：Rerank、工具与引用

- 接入 BGE Reranker。
- 新增 `search_repository`。
- 实现邻接行扩展、截断和 Artifact 引用。
- 接入 ContextPipeline。
- 完成 B3 评测和引用测试。

### T05-E：观测、UI 证据与里程碑收口

- 增加索引/搜索 Event、Metrics 和 Trace。
- 在 Turn Evidence 中展示通道、命中、降级和引用。
- 完成并发、取消、索引损坏、模型缺失和路径安全测试。
- 更新协议、ADR、OpenAPI、进度和 T05 证据。
- 运行完整 Python、Integration、Web 和 E2E 门禁。

## 19. 预计修改范围

```text
pyproject.toml
uv.lock
src/codeturn/domain/extensions.py
src/codeturn/domain/enums.py
src/codeturn/domain/errors.py
src/codeturn/ports/repository_search.py
src/codeturn/ports/embedding.py
src/codeturn/ports/reranker.py
src/codeturn/adapters/search/
src/codeturn/application/repository_index_service.py
src/codeturn/runtime/tools/registry.py
src/codeturn/runtime/context_pipeline.py
src/codeturn/api/
tests/unit、tests/contract、tests/component、tests/integration
evaluation/retrieval/
docs/adr/
docs/engineering/
docs/evidence/
```

具体文件在实施计划中细化，不在本设计阶段提前锁定无必要结构。

## 20. 风险

- 双 Dense 模型增加内存、索引体积和 CPU 延迟。
- E5 和 Reranker 的 512 token 限制会影响 Chunk 设计。
- 中文查询与英文代码存在跨语言检索偏差。
- 首次模型下载依赖网络，普通 CI 不得依赖实时下载。
- 模型升级后旧向量索引必须失效。
- 索引缓存与 Workspace 写入之间必须可靠失效。
- 检索内容本身可能包含提示注入，需要明确的 untrusted evidence 边界。

## 21. 完成定义

T05 只有同时满足以下条件才可标记完成：

- Repository Map、BM25、双 Dense、RRF 和 Rerank 全部实现。
- `search_repository` 经过统一 Tool Policy 和路径安全。
- 文件/行号引用可追溯。
- 固定样本评测达到第 17 节门禁。
- 普通 CI 使用 Fake Provider 且确定性通过。
- 本地 ONNX 真实模型 Integration 和评测结果单独记录。
- 索引、模型缓存、降级、取消和损坏路径均有测试。
- Event、Metrics、Trace、Artifact 和 UI 证据可关联。
- 协议、ADR、进度、路线图和 T05 证据已更新。
- 用户能够解释检索链路、失败语义、模型许可证和评测口径。
