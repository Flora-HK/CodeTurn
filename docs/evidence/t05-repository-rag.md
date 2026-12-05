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
