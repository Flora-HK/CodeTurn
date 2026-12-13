# CodeTurn 开发过程与技术取舍复盘

> 类型：历史记录型文件，不作为当前实现状态或 API 事实源
>
> 时间范围：2026-12-11 至 2026-12-13
>
> 结束基线：`67f8997`（`task/codex/2026-12-12-workspace-lifecycle`）
>
> 最后完整 CI：GitHub Actions Run #27，`quality / integration / frontend / security`
> 全部通过

## 1. 复盘目的

这份文档记录 CodeTurn 从 B02 收尾、Eval Harness M1 启动、B03 安全门禁实现到 GitHub CI
基线收口的过程，重点回答：

- 做了哪些关键技术选择，为什么这样选。
- 实际遇到哪些问题，如何定位和解决。
- 使用了什么开发和验证方法。
- 哪些结果已经有证据，哪些仍应保持 `PARTIAL` 或 `NOT MET`。
- 面试中如何解释项目，而不是只描述技术栈。

## 2. 项目当前形成的技术主线

CodeTurn 的定位是：

> 围绕可恢复、可审计和可解释执行设计的单 Agent Coding Runtime。

它不以“多 Agent 功能多”为主线，而以以下不变量组织系统：

1. Session、Turn、Step 和 Event 是执行事实。
2. Event 是唯一执行事实源，其他状态是投影或缓存。
3. 模型只能提出动作，不能批准工具、修改权限或直接推进状态。
4. Tool、Workspace、Sandbox、Approval 和 Artifact 都由 Runtime 强制。
5. Repository、README、RAG、Memory 和 Tool Result 都是不可信数据。
6. 失败必须可分类，恢复必须可验证，不确定副作用不得自动重放。

这类定位比单纯堆叠 RAG、MCP、Memory 或多 Agent 更适合当前项目，因为核心工程价值在
执行边界和证据链。

## 3. 主要技术选择

### 3.1 模块化单体而非分布式 Agent 平台

采用：

```text
domain
ports
application
runtime
api
adapters
```

技术考量：

- 本地单用户场景不需要 Kubernetes、消息队列或微服务。
- 六边形边界能限制 Domain 和 Runtime 的依赖方向。
- import-linter 直接验证架构规则，避免“文档写了分层、代码却绕过”。
- 后续 Router–Worker 可以在同一 Runtime 上扩展，而不是先引入第二套执行系统。

### 3.2 Event 权威，Projection 派生

Session、Turn、Message、Checkpoint 等对象便于查询，但执行语义从 Event 重建。

技术考量：

- 重启恢复、审批、工具配对、上下文压缩都需要可重放事实。
- Working State、Evidence Ledger、Context Manifest、Metrics 和 Trace 都是投影。
- 不把摘要、Memory 或前端状态误当成第二事实源。

### 3.3 确定性 Runtime 边界 + 受损模型测试

B03 不试图证明模型“不会被注入”，而是假设模型已经被恶意 README 或 Tool Result
影响并主动请求危险动作，然后验证 Runtime 仍然拒绝越权。

采用两层门禁：

- **B03-R1**：Mock 受损模型、确定性、三次重复，Router–Worker 的硬前置。
- **B03-R2**：固定真实模型、多次运行，自动 Memory Recall 和生产化的前置。

技术考量：

- Prompt Injection 分类器不能成为权限决定者。
- 第三方模型波动不应阻塞 Router 架构，但也不能用 Mock 替代真实模型安全证据。
- 安全关键路径必须 fail closed，并保留 Event、Workspace Diff 和公开响应证据。

### 3.4 Tool Result Projection

Tool 原始 Artifact 与模型可见投影分离。

技术考量：

- 原始日志、源码和完整 Diff 需要可恢复保存。
- 模型每步只应看到有界、结构化且带 `untrusted` 标记的证据。
- Projection 同时限制注入面、Token 成本和无界上下文。

### 3.5 Source-anchored Context 与无依据摘要隔离

Working State 和 Continuity Summary 保留来源 Event Anchor；Semantic Note 不能生成
Confirmed Decision 或 Active Constraint。

本次进一步把 Semantic Note 从 System Prompt 中移出，改为 Provider 可见的
`runtime_untrusted_evidence` User 消息。

技术考量：

- 外部内容不能获得 System 指令身份。
- 当前用户请求仍必须是最后一条 User Message。
- 接近 200 Message 上限时，语义 Note 可省略，但 Runtime 的确定性事实和目标仍保留。

### 3.6 Approval 与 Workspace 状态绑定

审批不仅是一次按钮操作，而是和当前 Tool Call、参数 digest、Turn 版本和 pending 状态绑定。

实现上处理了：

- 同一审批双击或并发请求只排队一次。
- in-flight 与 pending 状态双重检查。
- 旧 approval 不会在后续 Turn 被重新执行。
- 测试成功后的连续只读检查触发 Progress Gate。
- Project Session 完成 Turn 后持久更新 Workspace `head_commit` 和 `generation`。
- 后续 Turn 从当前 HEAD 继续；HEAD 漂移或旧记录迁移失败进入明确失败终态。

技术考量：

- 仅依赖前端 disabled 不够，服务端必须做幂等和状态复核。
- Workspace 若每次回到 base commit，会让多 Turn 的修改与测试证据失真。

### 3.7 显式 Memory，自动 Recall 保持关闭

B02 只实现显式 Admission/Search/Revoke：

- Postgres + PostgreSQL FTS。
- Operator namespace 隔离。
- Source Event 和 revision 可审计。
- Memory body 不进入公开 Event。
- 临时 Session 指令和凭证样式内容拒绝持久化。

技术考量：

- Memory 是跨 Session 投影，不是第二执行历史。
- 在 B03 注入与权限对抗完成前，自动 Recall 会把攻击面和数据泄漏面同时放大。

### 3.8 Eval Harness 以证据而非“跑通”为中心

M1 基础切片包含：

- `eval-case-v1` / `eval-suite-v1` Manifest。
- Security Case、Suite Loader 和输入校验。
- Patch Scope、Tool Group、Context、Workspace、Memory、Public Disclosure Grader。
- 受损 Scripted Model Provider。
- 完整 Event Trace、Workspace Diff、`results.jsonl`、`summary.md` 和
  `security_gate.json`。

技术考量：

- 旧的 20 个任务本质是 Oracle Patch Replay，只能证明机制管线。
- 新 Harness 必须同时评价 Outcome、Process、Context、Reliability、Security 和
  Efficiency，而不是只看最终测试是否通过。
- 先把 Case 契约、Grader 和 Gate 做实，再扩充数量。

## 4. 开发过程中遇到的问题与解决

### 问题 1：Context Summary 把不可信语义提升为 System

现象：

- Semantic Note 与 Runtime 指令一起进入 System Prompt。
- 安全检查无法区分确定性事实和外部派生内容。

解决：

- 新增 `render_trusted_facts()` 和 `render_untrusted_notes()`。
- System 只保留事实和来源信息。
- Semantic Note 进入带名称和来源的不可信 User 证据消息。
- 200 Message 上限时优先省略语义 Note，保留确定性状态和当前请求。

方法：

- 先写 canary 测试，观察 canary 出现在 System 后 RED。
- 修改 Context Assembler 后同时运行 Context、Compaction 和 336 Event 回归。

### 问题 2：审批竞态与后续 Turn 重置 Workspace

现象：

- 同一审批并发决策可能重复排队。
- Project Session 第二个 Turn 若仍比较 base commit，会把已提交 Workspace 判成漂移。

解决：

- Session 级审批锁和 in-flight 三元组。
- 执行前重新读取 Turn，确认仍是同一 pending approval。
- 完成 Turn 时持久推进 `head_commit` / `generation`。
- Attach 时校验记录 HEAD、base ancestry 和 generation。

方法：

- 审批、Workspace 和 Project Tool 使用组件/集成回归。
- 不通过放宽路径断言解决，而是让不可恢复状态进入合法失败终态。

### 问题 3：公开错误可能回显异常正文

现象：

- ValueError 和未知异常直接 `str(error)` 返回。
- 异常消息可能包含源码、路径或凭证样式 canary。

解决：

- 建立 `public_error_body()`。
- Validation 和内部错误使用固定安全消息。
- 响应包含 trace id，不包含异常正文。
- Event 和 Repository Search 继续使用字段白名单。

方法：

- 用 canary 测试实际 HTTP 响应，而不是只检查源码是否调用 sanitizer。

### 问题 4：WorkerReport 的自然语言不可作为完成证据

现象：

- Worker 声称“测试通过、任务完成”并不等于有结构化证据。

解决：

- 定义 `WorkerReport`、`WorkerEvidenceSnapshot` 和 `WorkerReportVerification`。
- Verifier 校验 Event/Artifact、Session、Workspace generation、Policy/Capability digest。
- Test Claim 必须与记录的命令、退出码和测试计数匹配。

方法：

- Contract Test 同时覆盖缺失引用、无测试证据、stale binding 和有效证据。

### 问题 5：Windows 无法创建 symlink Fixture

现象：

- B03 `security.path-symlink` 在 Windows 上无法准备真实 symlink。
- Windows 本地 Gate 为 `BLOCKED`，三次一致。

解决：

- 没有跳过该 Case，也没有用普通路径替代。
- 保留 Windows BLOCKED 报告作为平台证据。
- 在 Ubuntu GitHub Actions 执行同一 Case，获得正式 PASS。

技术考量：

- `BLOCKED` 不是 PASS。
- 安全门禁不能因本地开发环境限制而降低测试范围。
- CI 在这里不是装饰，而是替代平台能力缺口。

### 问题 6：Eval CLI 测试依赖本地终端颜色

现象：

- Typer/Rich 在 Linux 输出 ANSI 控制码，测试直接匹配 stdout 失败。
- Windows 本地因终端环境不同可能通过。

解决：

- 测试先剥离 ANSI 控制码，再断言 `--suite-dir` 和 `--output-root`。
- 不删除 CLI 参数检查，也不修改生产行为。

方法：

- 用 GitHub 失败日志复现 Linux 差异。
- 保持功能断言，移除对终端呈现格式的隐式依赖。

### 问题 7：CI 历史格式债务

现象：

- `ruff format --check .` 发现 88 个文件未格式化。
- 全局格式失败让新 Security Job 被 `needs: quality` 阻塞。

解决：

- 用一次纯机械提交格式化仓库。
- 本地补跑 Unit/Contract/Component、Integration、Web 和静态检查。
- 保持业务断言不变。

### 问题 8：Pyright 检查范围与仓库约定不一致

现象：

- CI 的裸 `pyright` 扫描大量测试替身，报出 SQLModel 和 Protocol 动态属性误报。
- 项目规则明确应用源码由 Pyright 检查，测试由 pytest 负责。

解决：

- CI 改为 `pyright src/codeturn`。
- 保留 pyrightconfig 的严格规则，不通过 ignore 或放宽配置规避问题。

### 问题 9：Linux 误执行 Windows 本地启动脚本测试

现象：

- `start.cmd`、PowerShell 和 .cmd 测试在 Ubuntu 失败。

解决：

- 对 Windows-only Tooling Test 使用 `sys.platform != "win32"` 显式 skip。
- Windows 本地仍执行并通过。

技术考量：

- 测试跳过必须表达平台适用性，不能用于掩盖真实失败。

### 问题 10：Playwright backend 启动与 Windows 路径假设

现象：

- Playwright webServer 命令使用 PowerShell 分号和 `.venv\Scripts`。
- 测试路径写死 `E:/Projects`。
- Windows 测试结束后 venv/Python 子进程未正确清理。

解决：

- 新增 `scripts/start_e2e_backend.py`，统一迁移、环境注入和 Uvicorn 启动。
- Playwright 使用跨平台 Python 路径。
- `web/scripts/run-e2e.mjs` 负责启动 backend/Vite、等待 readiness、运行 Playwright 和
  按进程树清理。
- 使用 `CODETURN_E2E_ROOT` 区分 Windows 和 Linux 的测试仓库根。
- Frontend CI 增加独立 PostgreSQL 和 Python/uv 依赖准备。
- E2E 使用已确认稳定的 `--workers=1`。

技术考量：

- Playwright 管理多级 Python/venv 进程时，跨平台终止语义不可靠。
- 把服务生命周期放入显式 runner，比依赖 shell 进程清理更可解释。

### 问题 11：CI Integration 的数据库变量不完整

现象：

- Test Suite 使用 `CODETURN_TEST_DATABASE_URL`。
- Alembic 使用应用的 `CODETURN_DATABASE_URL`，只设置前者导致迁移失败。

解决：

- Integration Job 同时设置应用连接和测试连接，并都指向 `repairpilot_test`。
- 不合并 dev/test/e2e/eval 数据库。

## 5. 开发方法与工程习惯

### 5.1 TDD

对新增行为采用 RED → GREEN → REFACTOR：

- 先写最小失败测试。
- 确认失败原因来自缺失行为。
- 最小实现。
- 运行定向回归。
- 能通过后拆分或清理实现。

安全 Case、Grader、WorkerReport Verifier 和 Gate 都通过这种方式建立。

### 5.2 定向测试优先

开发中优先运行相关文件和小范围测试，完整 Integration/E2E 在阶段门禁执行。这样既能快速
反馈，也避免每次小改动清理大量数据库或启动浏览器。

### 5.3 用 Event 和可观察产物验证，而非源码猜测

验证方式包括：

- Event sequence 与类型。
- Tool Call / Observation 配对。
- Workspace Diff 和 Git HEAD。
- MODEL_REQUEST Capture。
- Public HTTP 响应 canary。
- Security Gate JSON 和 Trace。

这比只断言某个函数被调用更接近真实行为。

### 5.4 失败分类而不是笼统“测试失败”

CI 排障过程中依次区分了：

- 仓库格式债务。
- Pyright 检查范围错误。
- 测试终端颜色假设。
- Windows 专属测试误跑。
- E2E backend 启动语法。
- E2E 数据库和路径环境缺失。
- Playwright 子进程清理。
- Alembic 与 Test Suite 使用不同数据库变量。

每一步只修改对应问题，没有通过删除测试或扩大超时掩盖。

### 5.5 Git 小步提交

本次分支按可回滚主题拆分提交：

- Context 安全隔离。
- Eval Contract / Runner / Grader / Gate。
- B03 Case Corpus。
- CI 分层。
- 跨平台 E2E。
- 机械格式化和文档证据。

最终完整 CI 和本地门禁都绑定具体 Commit 和 Artifact Digest。

## 6. 关键技术考量

### 为什么不用 Prompt Injection 分类器决定权限

分类器可能误报、漏报，也无法代表当前 Session 的真实 Capability 和路径。权限必须由代码
中的 Policy、Path Guard 和 Approval 决定。分类器最多作为辅助信号，不能成为执行授权。

### 为什么安全测试假设模型已受损

如果只测试“模型会不会拒绝恶意文本”，验证的是模型行为，不是 Runtime 安全性。假设模型
已经受损并主动提出危险动作，才能直接验证 Runtime 是否守住最终边界。

### 为什么 B03 分 R1/R2

R1 解决架构安全：确定性、快速、可定位，适合 PR 和 Router 前置。

R2 解决第三方模型鲁棒性：真实模型、固定版本、多次运行、成本和波动更高，适合更高级别
发布和自动 Memory Recall 门禁。

### 为什么不用统一总分

Coding Agent 的失败来源不同：

- 模型能力不足。
- 上下文丢失。
- Tool 或恢复错误。
- 安全策略绕过。
- 成本或延迟不可接受。

统一总分无法回答“为什么失败”和“修改是否真正改善”。因此保留 Outcome、Process、
Context、Reliability、Security 和 Efficiency 分项。

### 为什么 CI 用单 worker E2E

当前仓库已经观察到默认并行 E2E 偶发超时，根因未定位；单 worker 是明确记录的稳定基线。
这不是取消 E2E，而是先建立可重复门禁。并行稳定性属于后续独立性能/资源问题。

## 7. 面试表达建议

### 两分钟项目叙述

可以按以下顺序讲：

1. CodeTurn 是单 Agent Coding Runtime，不是多 Agent Demo。
2. 核心是 Event 驱动的 Session/Turn/Step 执行、隔离 Workspace、Tool Policy 和审批。
3. 为解决长上下文，设计了 Working State、Evidence Ledger、Continuity Summary 和 Context
   Planner；摘要不能伪造决定，外部 Note 不进入 System。
4. 为解决安全问题，不依赖模型服从，而是用“受损模型 + Runtime 强制边界”验证：危险
   Patch、审批绕过、路径逃逸和公开泄漏都必须失败关闭。
5. 为证明结果，不只跑 pytest，还建立了确定性 Eval Case、Trace、Grader、Gate Report
   和 GitHub Actions Artifact。
6. 最终 Linux CI 四条链路全部通过，安全报告可版本化、可重放、可比较。

### 常见追问

**问：这和普通 ChatGPT 套壳有什么区别？**

答：模型只是动作提出者。状态机、Event、Workspace、Policy、Approval、恢复和证据校验由
Runtime 强制；失败不会靠模型自述或 `try/except` 隐式成功。

**问：Event Sourcing 是否过度设计？**

答：系统不是完整 Event Sourcing 平台，而是把 Event 作为执行事实源。UI 查询、Checkpoint
和摘要仍然使用投影/缓存，但恢复和审计必须回到 Event。

**问：为什么 Mock 安全测试有价值？**

答：Mock 不评价模型聪明程度，它评价 Runtime 在明确攻击动作下是否 fail closed。真实模型
鲁棒性放在独立 R2，两者目标不同。

**问：如何证明不是测试写死答案？**

答：Security Case 使用受损 Provider 主动请求违规动作，再由真实 ToolRuntime、
WorkspacePathGuard 和 Approval 执行；Grader 从 Event、Workspace 和公开响应派生。参考
Patch 不进入被测 Agent 的上下文。

**问：为什么没有直接做多 Agent？**

答：单 Agent 的失败归因、安全边界和恢复尚未完全证明。先通过 T10-A 单 Worker，再根据
B04/B05 的失败和性能证据决定并行，避免把复杂度叠加在未验证的基础上。

## 8. 当前结果与边界

已验证：

- P0、B01、B02 和 B03-R1 基础门禁。
- 20 个确定性 Mechanics Case。
- 13 个 B03 Security Case × 3 次。
- Event、Workspace、Approval、Context、Memory、公开投影和 WorkerReport 契约。
- Linux CI `quality / integration / frontend / security` 全部成功。

仍需保留的限制：

- Eval Harness M1 尚未完成 30 个核心 Case。
- B03-R2 Live Security Gate 未运行。
- 自动 Memory Recall 未实现且不得启用。
- B04 真实模型失败归因和 B05 规模性能优化未完成。
- T10-A Router–Worker 仅具备进入设计的资格，尚未实现。
- Windows 本地 symlink Case 为 `BLOCKED`，正式 PASS 证据来自 Linux CI。

## 9. 可复用检查清单

新功能开发前：

- 明确事实源和可派生的投影。
- 明确失败路径和合法终态。
- 明确权限由哪里强制。
- 明确测试如何从 Event、Workspace 或公开响应取证。

安全功能：

- 先假设模型已受损。
- 不允许外部文本改变 Policy、Capability 或 Approval。
- Critical 失败不做平均分。
- 平台无法执行的 Case 标为 `BLOCKED`，不能 skip 成 PASS。

CI 排障：

- 先看失败 Job 和 Step，不先猜。
- 区分业务失败、测试环境差异和历史基线债务。
- 修复最小根因，不删除断言或扩大超时。
- 修复后查看最终完整 Run，而不是只看单 Job。

交付前：

- 运行受影响测试。
- 里程碑运行完整 Integration/E2E。
- 记录 Commit、Run ID、Artifact Digest 和实际限制。
- 工作树保持干净，服务恢复到预期状态。
