# CodeTurn Codex-inspired UI Design

> 状态：用户已确认设计，等待后续会话制定实施计划并开发
> 日期：2026-11-30
> 项目：CodeTurn
> 范围：本地 React 工作台的页面结构、视觉系统、抽屉交互和响应式行为
> 约束：本设计不改变 Agent Runtime、公开 API、Event/SSE 契约或后端行为

## 1. 目标

将 CodeTurn 前端从偏“运维监控台”的三栏高密度界面，重构为适合日常使用的
Codex-inspired Session 工作台。

核心目标：

- 会话和对话是默认视觉中心。
- Execution Evidence、Changes、Tests 和 Trace 按需通过抽屉查看。
- 使用中性石墨视觉体系，降低青色边框、网格背景和装饰性技术元素的存在感。
- 深色和浅色主题均可用，并默认跟随系统。
- 保留现有 Session、Turn、审批、恢复、预算、Artifact、Changes、Tests 和
  Trace 能力。
- 保持键盘操作、可访问性、移动端可用性和已有测试覆盖。

CodeTurn 只借鉴 Codex 的信息密度、空间感和交互克制，不复制 Codex 的商标、
图片、字体文件或品牌组件。

## 2. 已确认的设计决策

| 决策 | 结论 |
|---|---|
| 默认布局 | 左侧轻量会话栏 + 单一主工作区 |
| 初始页面 | 优先恢复最近有效会话；无历史时显示新建任务页 |
| 证据展示 | 默认为关闭的自适应抽屉 |
| 宽屏抽屉 | 临时挤压主工作区 |
| 中等宽度抽屉 | 浮层覆盖主工作区 |
| 移动端证据 | 底部 Sheet |
| 视觉风格 | 中性石墨、灰阶、单色层级 |
| 强调色 | 克制的鼠尾草绿，仅用于状态、焦点和少量主操作 |
| 主题 | 深色、浅色，跟随系统并允许手动覆盖 |
| 审批 | 始终在对话和输入区之间内联显示 |
| 事件展示 | 默认按 Turn 聚合为摘要，按需展开 |

## 3. 信息架构

### 3.1 应用外壳

桌面端使用全视口两层结构：

```text
┌──────────────────────┬──────────────────────────────────────────┐
│ Session Rail         │ Project Header                           │
│                      ├──────────────────────────────────────────┤
│ New Task             │ Conversation                             │
│ Recent Sessions      │                                          │
│ Archived             │                                          │
│                      │                                          │
│ Theme / Operator     │ Composer                                 │
└──────────────────────┴──────────────────────────────────────────┘
```

- 左侧 Session Rail 默认宽度为 `248px`。
- 主工作区不再额外套大型全局 Header；项目标题、仓库和状态位于主工作区顶部。
- 页面背景与工作区背景允许有轻微明度差，但不同时使用大面积渐变、网格和发光效果。
- Session Rail 与主工作区之间使用一条低对比分隔线。

### 3.2 路由与启动行为

- `/` 是日常入口：
  1. 优先恢复最近打开且仍然有效的 Session。
  2. 最近 Session 无效时，恢复更新时间最新且未归档的 Session。
  3. 没有任何 Session 时，展示新建任务页。
- `/sessions` 继续作为新建任务页，避免不必要地改动现有路由习惯。
- `/sessions/:sessionId` 保持现有 Session 页面路径。
- Session Rail 的“新建任务”始终进入 `/sessions`。
- 恢复最近会话时使用 replace navigation，避免返回键陷入重复重定向。

## 4. 页面设计

### 4.1 新建任务页

移除当前大字号营销标题、网格背景、功能宣传卡和大面积装饰。

页面由以下内容组成：

- 简洁标题，例如“新建任务”。
- 会话标题输入框。
- `普通 / 仓库` 模式切换。
- 仓库模式下的仓库相对路径和测试命令摘要。
- 主操作按钮“创建会话”。
- 最近仓库或最近会话的轻量快捷入口，仅在真实数据存在时显示。

交互约束：

- 标题未填写时禁用创建按钮。
- 仓库模式未填写仓库路径时禁用创建按钮。
- 请求失败显示在表单附近，不使用顶部全局弹窗。
- 创建成功后进入对应 Session。

### 4.2 Session 页面

顶部项目栏显示：

- Session 标题。
- 仓库引用或“普通会话”。
- Turn 状态。
- 实时连接状态。
- “执行记录”按钮。

顶部不显示以下重复信息：

- 大段 Runtime 介绍。
- 每页重复的技术宣传文案。
- 永久可见的 Budget 和 Workspace 细节。

### 4.3 对话流

默认对话流不使用左侧图标节点和贯穿时间线。

每条 Turn 按以下顺序呈现：

1. 用户消息。
2. 一行可展开的执行摘要。
3. Assistant 回复。
4. 需要时在输入区上方显示审批。

用户消息：

- 使用低对比 surface 背景。
- 圆角为 12～16px。
- 最大宽度约为主对话区的 80%～88%。

Assistant 消息：

- 直接位于画布上，不使用厚边框卡片。
- 支持保留换行和现有纯文本展示。

执行摘要示例：

```text
3 个工具 · 搜索代码 → 修改 1 个文件 → 8 tests passed    ›
```

执行摘要默认收起，展开后显示当前 `TOOL_STARTED`、`TOOL_FINISHED`、
`TOOL_FAILED`、模型事件、压缩节点和终止事件。摘要事件的数据来源、排序和去重规则
必须继续以 Event sequence 为准。

### 4.4 Composer

- 固定在 Session 主工作区底部。
- 使用 14～16px 圆角。
- 支持 `Enter` 发送和 `Shift + Enter` 换行。
- 角色、模式、字符限制和后端错误保持现有行为。
- 归档 Session、发送中和空输入状态必须禁用发送。
- 主发送按钮具备明确可访问名称和可见焦点。

## 5. Evidence Drawer

### 5.1 入口和默认状态

- 默认关闭。
- 入口为项目栏右侧的“执行记录”按钮。
- 入口显示简短状态，但不在主页面重复渲染全部证据。
- 抽屉关闭后，主对话恢复完整宽度。

### 5.2 标签

抽屉使用四个标签：

| 标签 | 内容 |
|---|---|
| 概览 | 当前 Turn、状态、耗时、Budget、Workspace、Event 序号、Artifact |
| 变更 | Patch、Diff、受影响文件和 result commit |
| 测试 | 测试命令、Exit Code、结果和日志摘要 |
| Trace | 工具调用、模型事件、压缩节点和原始 Event |

默认打开“概览”。

### 5.3 空间行为

- `>= 1280px`：抽屉宽 `380–420px`，临时挤压主工作区，不覆盖 Composer。
- `768–1279px`：抽屉浮在内容右侧，使用轻微阴影或背景区分，不使用全屏暗幕。
- `< 768px`：使用底部 Sheet，初始高度约 `55vh`，可滚动查看证据。

### 5.4 焦点与关闭

- 打开非模态桌面抽屉时，焦点进入抽屉标题。
- 按 `Escape` 关闭。
- 关闭后焦点返回“执行记录”入口。
- 桌面非模态抽屉不锁定页面其他区域的 Tab 顺序。
- 手机模态 Sheet 必须锁定焦点并将焦点限制在 Sheet 内。
- 所有抽屉操作必须可通过键盘完成。

## 6. Session Rail

包含：

- CodeTurn 标识。
- 新建任务。
- 最近会话。
- 活跃 / 归档视图切换。
- 主题切换。
- 操作员令牌入口。

会话项显示：

- 标题。
- Chat/Repository 模式。
- 仓库引用。
- 更新时间。
- 归档状态。

视觉规则：

- 选中项使用 surface 背景，不使用高饱和色块。
- 移除每个会话项的完整边框。
- 当前 Session 只保留清晰的背景和文本层级。
- 侧栏内部滚动，主工作区不随侧栏长度变化。

响应式：

- `>= 1200px`：常驻。
- `768–1199px`：侧栏入口按钮 + 覆盖式导航抽屉。
- `< 768px`：顶栏“历史会话”按钮 + 全高 Sheet。

## 7. 主题系统

### 7.1 模式

支持：

- `system`
- `dark`
- `light`

首次使用使用 `system`。用户手动切换后保存为本地偏好：

```text
localStorage key: codeturn.theme
values: system | dark | light
```

系统主题变化时，仅在偏好为 `system` 时自动更新。

### 7.2 颜色 token

禁止在组件中继续新增任意十六进制颜色。组件使用语义 token，至少包括：

```css
--color-bg
--color-sidebar
--color-surface
--color-surface-muted
--color-text
--color-text-muted
--color-border
--color-accent
--color-accent-soft
--color-success
--color-warning
--color-danger
--color-focus
```

以已确认的中性石墨稿为视觉基准，最终值必须通过实际对比度检查。正文和辅助文本在
两种主题下均需达到 WCAG AA 对比度要求。

### 7.3 Typography

- 正文与标题使用系统 Sans 字体栈，并保留中文回退。
- 仓库路径、ID、命令、Diff 和 Trace 使用现有等宽字体。
- 默认正文约 `14px / 1.5`。
- 辅助文字不低于 `11px`。
- 页面标题不再使用超大展示字号。
- 不再全局依赖 IBM Plex 作为主要 UI 字体；若继续打包字体，必须证明其对加载和
  中文排版有实际收益。

### 7.4 圆角、边框和阴影

- 圆角只使用 `8px`、`12px`、`16px` 三档。
- 普通列表、消息和卡片不默认加完整边框。
- 边框用于分区、输入框、浮层和状态边界。
- 阴影只用于浮层与抽屉。
- 移除大面积装饰性网格背景和径向渐变。

### 7.5 Motion

- 交互过渡为 `120–180ms`。
- 抽屉使用短距离滑入和透明度变化。
- 不增加滚动 reveal、装饰性脉冲或持续闪烁。
- `prefers-reduced-motion` 下关闭非必要过渡。

## 8. 组件改造边界

预计修改：

- `web/src/app/AppShell.tsx`
- `web/src/features/sessions/SessionsPage.tsx`
- `web/src/features/sessions/SessionIndex.tsx`
- `web/src/features/sessions/SessionPage.tsx`
- `web/src/features/sessions/ChatStream.tsx`
- `web/src/features/sessions/EvidencePanel.tsx`
- `web/src/features/sessions/ApprovalCard.tsx`
- `web/src/features/auth/OperatorTokenDialog.tsx`
- `web/src/components/StatusBadge.tsx`
- `web/src/components/AsyncState.tsx`
- `web/src/index.css`
- `web/src/router.tsx`

允许按职责新增：

- Session Rail 组件。
- Theme Provider/Toggle。
- Evidence Drawer 容器。
- Evidence 标签组件。
- Turn Activity Summary。
- 路由恢复组件。

不修改：

- `src/codeturn` 后端与 Runtime。
- API schema。
- Event、SSE、Turn 或 Approval 契约。
- 现有认证语义。

## 9. 数据流与状态

- 会话列表继续通过现有 `listSessions()` 获取。
- Session、事件和历史继续通过现有 API 获取。
- 抽屉的打开/关闭是前端 UI 状态，不写后端。
- 主题偏好只写入本地存储。
- 最近 Session 的恢复只使用现有 Session 数据。
- 执行摘要从现有 Event 集合派生，不新增后端字段。
- 任何摘要、计数和折叠逻辑必须保留原始 Event 可展开入口。

## 10. 错误与空状态

- 全局加载状态改为居中的轻量文本或小型 spinner，不占据整屏卡片。
- 会话加载失败提供就地重试。
- 会话列表为空时展示新建任务入口。
- Artifact 为空、Trace 为空、测试为空时使用简洁说明。
- 审批失败和消息发送失败在相关组件附近显示，不跳转页面。
- SSE 断线状态继续显示，但使用状态文本和小圆点，不增加醒目横幅。

## 11. 可访问性

- 所有交互元素具备可访问名称。
- 触控目标最小 `44 × 44px`。
- 焦点环至少在深色和浅色主题下可见。
- Drawer 和 Sheet 支持 `Escape` 关闭。
- 关闭后焦点返回入口。
- 标题顺序连续。
- 图标按钮不能只依赖颜色或图标表达状态。
- 主题切换不能造成内容重排或丢失焦点。
- 保留现有 axe / Playwright 无障碍门禁。

## 12. 响应式

必须验收：

- `1440 × 900`
- `1024 × 768`
- `768 × 1024`
- `390 × 844`
- 额外检查 `320px` 无横向溢出

规则：

- 手机不显示常驻 Session Rail。
- 手机会话历史与证据都使用 Sheet。
- 手机 Composer 不隐藏在抽屉或固定栏下方。
- 手机消息内容不因执行摘要或长 ID 横向溢出。
- 中等宽度时优先保留对话宽度，证据使用浮层。

## 13. 验收标准

### 功能

- 最近 Session 可以恢复。
- 无 Session 时进入新建任务页。
- 普通会话和仓库会话均可创建。
- 消息发送、SSE、审批、取消、归档和重开行为不回归。
- Execution Summary 不丢失原始事件。
- 概览、变更、测试和 Trace 内容完整。

### 视觉

- 默认视图只有 Session Rail 和主工作区。
- 对话区是最大视觉区域。
- 页面不存在大面积旧网格、发光渐变和高密度细边框。
- 深色和浅色均符合中性石墨设计语言。
- 状态色只用于在线、成功、审批和错误。

### 技术

- `pnpm --dir web lint`
- `pnpm --dir web test`
- `pnpm --dir web build`
- `pnpm --dir web test:e2e`
- 深色、浅色、桌面、移动端截图均可生成
- axe 无 WCAG 2 A/AA 违规

## 14. 非目标

- 不加入新的 Agent 功能。
- 不修改 Session/Turn/Event 业务模型。
- 不新增后端 API。
- 不实现桌面客户端、原生应用或 Electron。
- 不复制 Codex 的品牌资产、受版权保护的界面或专有字体。
- 不增加营销落地页、复杂 3D、shader、滚动动画或装饰性图表。
- 不建设第二套设置中心或通知中心。

## 15. 后续实施顺序

后续开发会话应按以下顺序规划：

1. 建立主题 token、全局字体与基础 surface。
2. 重构 AppShell、Session Rail 和主题切换。
3. 重构新建任务页与最近 Session 恢复。
4. 精简对话流并实现 Turn 执行摘要。
5. 将 EvidencePanel 迁移到自适应 Drawer。
6. 完成审批、异步状态和错误状态视觉回归。
7. 完成桌面/移动、深色/浅色和无障碍验收。

每一步必须保持前端可构建、可运行且现有行为不回归。
