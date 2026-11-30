# CodeTurn 统一新聊天、自动命名与仓库选择设计

> 状态：设计已确认，等待 spec 审阅
> 日期：2026-11-30
> 范围：Session 创建体验、默认 Workspace、自动标题、会话重命名、本地仓库选择器
> 约束：最终前端页面文案为中文；不得绕过 Workspace 隔离和允许根目录

## 1. 目标

将当前“普通会话 / 仓库会话”两种产品模式收敛为唯一的新聊天流程：

- 新聊天页只有一个首条提示词输入区。
- 首条提示词发送后创建 Session，并立即进入普通会话页。
- 会话默认获得独立 Workspace；可选绑定允许根目录内的 Git 仓库。
- 第一条提示词触发自动标题；失败时降级为确定性的首句摘要。
- 用户可以在后续手动重命名会话。
- 新聊天页的未发送提示词和仓库选择会保留，下次打开时恢复。
- 仓库可以通过本地后端唤起 Windows 系统文件夹选择器。

## 2. 非目标

- 不新增多操作员、远程桌面控制或多用户草稿同步。
- 不开放宿主机任意路径。
- 不修改 Sandbox 安全策略、审批语义或 Event 顺序模型。
- 不为旧 `CHAT` 会话伪造 Workspace。
- 不引入新的前端状态管理库。
- 不新增多份新聊天草稿。
- 不自动操作原仓库；所有工具仍在隔离 Workspace 中运行。

## 3. 已确认交互

### 3.1 新聊天页

路由继续使用 `/sessions`，页面和侧栏入口统一使用“新聊天”。

页面由一个居中的首条提示词输入区组成：

- 可选“选择仓库”按钮。
- 未选择仓库时显示“默认工作区”。
- 已选择仓库时显示仓库相对路径，并提供“更换”和“清除”操作。
- 不显示 `普通 / 仓库` 模式切换。
- 支持 `Enter` 发送和 `Shift + Enter` 换行。

发送成功后：

1. 通过一个原子启动请求创建 Session 并持久化首条用户消息、Turn 和初始事件。
2. 服务端确认事务提交。
3. 使用替换导航进入 `/sessions/:sessionId`。
4. 会话页输入框位于底部。
5. 新会话使用临时首句标题立即出现在历史栏。
6. 自动标题完成后，历史栏和会话标题同步更新。

原子启动请求失败时留在新聊天页，提示词和仓库选择都保留，不留下孤立空会话。

### 3.2 单份草稿

新聊天草稿写入：

```text
localStorage key: codeturn.new-chat-draft.v1
```

草稿结构：

```json
{
  "prompt": "",
  "repositoryPath": null
}
```

规则：

- 提示词变化时保存。
- 仓库选择变化时保存。
- 离开新聊天页、切换历史会话或刷新页面后，重新进入 `/sessions` 恢复草稿。
- Session 创建及首条消息发送成功后清空草稿。
- 任一步失败都不清空草稿。
- 合法但损坏或旧版本的 JSON 被忽略并回退为空草稿。

### 3.3 历史会话

- 所有新会话在历史栏使用同一视觉类型。
- 不再显示“普通会话 / 仓库会话”标签。
- 有仓库的会话可以显示仓库相对路径；默认 Workspace 显示“默认工作区”。
- 旧 `CHAT` 会话仍可打开、归档、恢复和继续对话，但新界面不再创建新的 `CHAT` 会话。

## 4. 统一 Session 与 Workspace

### 4.1 产品层单一模式

新前端始终创建 Workspace Session。内部继续复用现有 `PROJECT` 模式，避免改变已持久化枚举：

- 前端不显示模式选择。
- 新会话请求发送 `mode=PROJECT`。
- `repository_path` 变为可选。
- `CHAT` 仅保留为历史数据和 API 兼容值，不再由新前端创建。

### 4.2 有仓库会话

选择仓库时：

1. 仓库必须位于 `CODETURN_ALLOWED_WORKSPACE_ROOT`。
2. 仓库路径必须是允许根目录内的相对 POSIX 路径。
3. 后端在该目录建立隔离 Git 快照。
4. Session 保存 `repository_ref`、`base_commit` 和 `workspace_ref`。
5. 工具继续只操作隔离 Workspace。

### 4.3 默认 Workspace 会话

未选择仓库时：

1. 在 `CODETURN_WORKSPACE_ROOT/<workspace-id>` 下创建独立目录。
2. 在 `repo/` 内初始化空 Git 仓库。
3. 创建一个空的初始提交，作为可恢复的 `base_commit`。
4. 创建 `tmp/`。
5. Session 的 `repository_ref` 为 `None`，但保留 `base_commit` 和 `workspace_ref`。
6. 会话能力为 `EDIT`，允许使用文件、Git、测试和 Sandbox 工具。

初始空提交使用仓库级临时身份，不改写用户全局 Git 配置：

```text
user.name=CodeTurn
user.email=codeturn@example.invalid
```

默认 Workspace 不自动创建 README 或其他业务文件。

现有前端固定发送的测试命令继续作为新会话默认值：

```text
python -m pytest -q
```

用户将来创建测试文件后即可使用现有测试工具。

### 4.4 领域约束调整

Workspace Session 的有效条件改为：

- `mode=PROJECT`
- `base_commit` 存在
- `workspace_ref` 存在
- `test_command` 非空
- `repository_ref` 可有可无

旧 `CHAT` 约束保持不变：不得绑定仓库、提交、Workspace、允许路径或测试命令。

`WorkspaceSpec.repository_ref` 改为可选。无仓库时不得传入 `allowed_paths` 以外的仓库依赖。

## 5. 自动命名

### 5.1 临时标题

前端在创建 Session 前从首条提示词生成临时标题：

- 取第一个非空句子。
- 合并连续空白。
- 去除首尾成对引号。
- 最多 40 个 Unicode 字符。
- 为空时使用 `新聊天`。

临时标题必须立即持久化为 Session 标题，保证会话创建后能从历史栏恢复。

### 5.2 模型标题

启动事务提交后，后端异步生成模型标题：

- 使用当前配置的 `ModelProvider`。
- 输入只包含首条用户提示词和标题生成指令。
- 要求输出 JSON：`{"title":"..."}`。
- 清理空白、引号和换行。
- 最多 40 个 Unicode 字符。
- 空标题、解析失败、超时和 Provider 错误均视为生成失败。

生成失败时保留临时标题，不向会话对话插错误消息。

### 5.3 标题事件

新增事件：

```text
SESSION_TITLE_UPDATED
```

Payload：

```json
{
  "old_title": "旧标题",
  "title": "新标题",
  "source": "AUTO"
}
```

来源值：

- `AUTO`
- `MANUAL`

Session 更新和标题事件在同一持久化操作中完成。时间线摘要和 Trace 可以展示该事件，但默认对话不把它作为新的消息气泡。

### 5.4 并发保护

自动标题任务启动时记录当时的 Session 版本。更新标题必须使用 `expected_session_version`：

- 用户先手动改名，Session 版本增加。
- 较晚返回的自动标题使用旧版本更新时发生版本冲突。
- 冲突直接丢弃自动标题，不覆盖手动名称。
- 自动标题先成功，用户随后手动改名时，手动名称覆盖自动名称。

### 5.5 手动重命名

会话页标题旁提供“重命名”按钮，打开中文重命名对话框：

- 输入框预填当前标题。
- 空白标题不能提交。
- 最大 200 字符；界面显示建议长度。
- 提交携带 `expected_session_version`。
- 成功后更新 Session、历史栏和当前标题。
- 失败保留输入框内容并就近展示错误。
- 版本冲突时刷新 Session，并提示用户重新确认。

新增接口：

```text
PATCH /api/v1/sessions/{session_id}
```

请求：

```json
{
  "title": "新的会话名称",
  "expected_session_version": 3
}
```

返回更新后的 `SessionResponse`。

## 6. 本地仓库选择器

### 6.1 接口

新增接口：

```text
POST /api/v1/workspaces/pick-repository
```

该接口受现有操作员认证依赖保护，并额外要求应用以回环地址运行。

成功：

```json
{
  "repository_path": "company/service",
  "cancelled": false
}
```

取消：

```json
{
  "repository_path": null,
  "cancelled": true
}
```

### 6.2 系统选择器

后端在 Windows 宿主机启动短生命周期文件夹选择器：

- 初始目录为 `CODETURN_ALLOWED_WORKSPACE_ROOT`。
- 对话框窗口标题为“选择 CodeTurn 仓库”。
- 使用独立子进程，不在 FastAPI 事件循环中直接阻塞。
- 用户取消时返回正常取消响应。
- 选择器不可用时返回可读错误，不关闭 API 服务。

### 6.3 路径验证

后端必须完成以下验证：

1. 选中路径存在且为目录。
2. `resolve()` 后仍位于允许根目录内。
3. 选中路径是 Git 仓库根目录。
4. 转换为允许根目录内的相对 POSIX 路径。
5. 绝对路径不返回给浏览器。

错误：

- 越界路径：`400 repository path is outside allowed root`
- 非 Git 仓库：`400 selected path is not a git repository root`
- 选择器占线：`409 repository picker is already open`
- 图形环境不可用：`503 repository picker is unavailable`
- 非回环应用：`403 repository picker is local-only`

### 6.4 前端状态

- 点击“选择仓库”后按钮进入“正在选择”状态。
- 请求期间不可再次点击。
- 取消后保留之前已选仓库。
- 成功后将相对路径写入页面状态和草稿。
- 错误显示在选择按钮附近，并提供重试。
- 新聊天页和会话创建请求不得发送旧草稿中的失效路径而不经后端校验。

## 7. API 与持久化变化

- `CreateSessionRequest.repository_path` 保持可选。
- `PROJECT` 请求允许省略 `repository_path`。
- `PROJECT` 仍要求 Workspace Runtime 和测试命令。
- 新增 `POST /api/v1/sessions/start`，原子创建 Session、首条用户消息、首个 Turn 和对应初始事件。
- `StartSessionRequest` 包含临时标题、可选仓库、测试命令和 `initial_message`。
- `StartSessionResponse` 返回新建的 Session 与 Turn。
- 旧 `POST /api/v1/sessions` 保持兼容，供不携带首条消息的现有客户端使用。
- `SessionResponse` 结构不变。
- `SessionMode` 不变；`CHAT` 成为兼容读取值。
- 新增 `RenameSessionRequest`。
- 新增 `PickRepositoryResponse`。
- 新增 `EventType.SESSION_TITLE_UPDATED`。
- 不需要数据库列迁移；现有 `repository_ref` 已可空。

## 8. 组件边界

后端：

- `migrations` 不新增结构迁移。
- `domain/session` 放宽 Workspace Session 的仓库绑定。
- `domain/workspace` 允许无仓库 WorkspaceSpec。
- `adapters/workspace` 增加空 Workspace 初始化和本地文件夹选择器。
- `application/session_service` 增加标题生成、重命名和首条消息触发逻辑。
- `api/routes` 增加仓库选择与重命名接口。

前端：

- 新聊天页改为中央 Composer。
- Session Rail 使用“新聊天”。
- 新聊天草稿使用独立 localStorage 工具。
- 会话页标题增加重命名入口。
- Session Header、历史栏和路由查询在 `SESSION_TITLE_UPDATED` 后刷新。
- 所有新增可见文案使用中文。

## 9. 错误与恢复

- 仓库选择取消不是错误。
- 仓库选择失败不清除提示词和已有仓库。
- Session、首条消息和首个 Turn 的启动要么全部提交，要么全部失败；失败时不留下空会话。
- 标题生成失败不影响 Turn。
- 浏览器刷新后进行中的标题生成可能丢失；刷新后继续显示临时标题，用户可手动重命名。
- 自动标题事件到达时，如果会话已归档仍允许更新标题。
- 旧 `CHAT` 会话重命名同样支持。

## 10. 安全

- 文件选择器接口仅在回环地址运行。
- 不接受浏览器提交的绝对路径。
- 不接受 `..`、盘符、反斜杠或允许根目录外路径。
- 图形选择器只返回规范化相对路径。
- 默认 Workspace 与仓库 Workspace 都位于 `CODETURN_WORKSPACE_ROOT`。
- 不记录模型密钥、完整环境变量或用户仓库绝对路径。

## 11. 测试策略

### 11.1 后端

- 无仓库可以创建默认 Workspace Session。
- 默认 Workspace 是独立目录、有效 Git 仓库，并有可恢复 base commit。
- 启动请求在一个数据库事务中写入 Session、首条消息和首个 Turn。
- 启动事务任一步失败时，不产生 Session、Message 或 Turn。
- 旧 `CHAT` 会话仍可读取、归档、恢复和发送消息。
- 有仓库创建行为保持不变。
- 首条消息后启动一次标题生成，后续消息不重复启动。
- 自动标题成功追加 `SESSION_TITLE_UPDATED(source=AUTO)`。
- 自动标题失败保留临时标题。
- 手动重命名追加 `SESSION_TITLE_UPDATED(source=MANUAL)`。
- 自动与手动标题竞争时，旧版本自动更新被丢弃。
- 选择器接受允许根目录内的 Git 根目录。
- 选择器拒绝越界、非目录和非 Git 根目录。
- 非回环模式调用选择器返回 403。
- 同一时间只允许一个选择器请求。

### 11.2 前端

- 新聊天页不显示模式切换。
- 草稿提示词和仓库选择可恢复。
- 成功发送后草稿清空。
- 创建或发送失败时草稿保留。
- 选择器取消保留原仓库。
- 自动标题更新会话页和历史栏。
- 手动重命名成功后立即更新两处。
- 版本冲突提示后可重试。
- 旧 CHAT 会话仍能打开和重命名。

### 11.3 E2E

- 新聊天页输入提示词 → 创建会话 → 进入会话页 → 会话出现在历史栏。
- 模拟首条消息持久化失败时仍停留在新聊天页，草稿不丢失，历史栏不出现空会话。
- 输入未发送提示词并离开 → 再点击“新聊天” → 提示词和仓库恢复。
- 本地后端选择器接口使用测试替身，验证取消和错误状态。
- 自动标题事件到达后标题更新。
- 手动重命名成功。
- 桌面和移动端 axe、无横向溢出、深色和浅色主题继续通过。

## 12. 验收标准

- 产品界面只保留“新聊天”，不出现模式切换。
- 无仓库和选择仓库都能创建一个可执行工具的会话。
- 新聊天草稿按单份草稿规则恢复。
- 标题自动生成成功时更新 UI；失败时保留首句摘要。
- 手动重命名持久化，且不会被较晚的自动标题覆盖。
- 文件夹选择器只能选择允许根目录内的 Git 仓库。
- 旧会话数据保持可读。
- 现有 lint、unit、build、E2E、axe 和响应式门禁全部通过。
