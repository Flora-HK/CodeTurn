# ADR 0008：Repository RAG 使用本地派生索引

> 状态：Accepted
>
> 日期：2026-12-06

## 背景

CodeTurn 需要从隔离 Workspace 按需检索代码，同时保留文件/行号引用、失败降级和可复现评测。
方案不得微调模型或引入外部向量数据库。

## 决策

- Repository Map、Chunk、BM25、双 Dense 向量和 Rerank 结果均属于 Workspace 派生缓存，不是执行
  事实源；Event、Artifact 和 Workspace 仍是恢复依据。
- 使用 SQLite 保存正文索引和向量，索引、模型权重和评测报告位于 Workspace 外的 Artifact/数据根。
- 代码与多语言 Embedding 使用 `jinaai/jina-embeddings-v2-base-code` 和
  `intfloat/multilingual-e5-large`；Reranker 使用 `BAAI/bge-reranker-base`，通过 FastEmbed/ONNX
  本地运行。
- BM25、两个 Dense 通道先各自召回，再由加权 RRF 融合；BGE Reranker 只处理 RRF Top 30。
- Rerank 分数低于 `-3.0` 的候选不作为证据返回。该门限与干净语料扫描一起保证无结果查询不伪造命中；
  降级到 RRF/BM25 时明确设置 `degraded=true`，不计为完整 T05 质量通过。
- 检索评测语料排除 `docs/`、`evaluation/` 和 `web/`，防止查询集或设计文本泄漏到 CodeTurn Python
  代码语料；TypeScript 与噪声仓库使用独立固定夹具。

## 后果

- 索引可增量更新并在 manifest/模型/Chunker 版本变化时重建或失效。
- 首次双 Dense 建索引成本高，但模型缓存和向量可复用；查询必须支持取消、超时和降级。
- 搜索结果是非可信 Repository Evidence，不能覆盖 System Prompt、Tool Policy 或审批规则。
- 更改 Chunker、Embedding 模型维度、BM25 或 RRF 配置会使旧缓存不符合当前质量证据。
