# Nexa Agent Runner — 人工审核闭环 PRD

版本：0.5（Worker 状态与确认交互）
日期：2026-11-28

## 1. 背景

Nexa 是一个可扩展的智能助手平台。第一个业务模块 `agent-runner` 负责远程执行 Qoder PR Review，并将模型输出转化为可审核、可发布的结构化 findings。

自动把整段模型结果发布为 PR Comment 存在三个问题：

1. 缺少人工审核，容易产生误报和噪声。
2. 自由 Markdown 无法稳定映射到 GitHub inline comment 所需的文件和行号。
3. 缺少后台界面，无法查看 PR、Review 进度、findings 和发布状态。

本 PRD 定义的闭环是：**Review 自动生成结构化意见，人工审核后仅将批准的意见发布为原 PR 的 inline comment。**

## 2. 平台目标

- 前端使用 React + TypeScript，后端统一使用 Python。
- 前后端代码分离，前端测试放在 `frontend/tests/`。
- 后端采用模块化单体，当前模块为 `app/modules/agent_runner/`。
- 平台 Shell 预留 `works-bot`、`message-platform`、`graphify` 等未来模块。
- API 通过 FastAPI 自动生成 Swagger UI 和 OpenAPI。
- 不引入 Redis、RQ、外部数据库或前端运行时服务。
- 保持单副本 Kubernetes + SQLite + 最多两个内置 Worker。

## 3. 非目标

- 不自动修改 PR 代码。
- 不自动批准、拒绝、合并 PR。
- 不在 MVP 中实现多副本部署。
- 不实现 GitHub App，使用 GitHub Token。
- 运行时必须使用 `gh` CLI 轮询和发布；不依赖 GitHub Webhook。
- 不实现复杂组织级权限，MVP 使用 API Key 保护 API。

## 4. 用户与场景

### 4.1 Reviewer / Maintainer

- 查看 PR 和 Review 进度。
- 按 P 等级、审核状态筛选 findings。
- 编辑 finding 的标题、等级、位置、问题和建议。
- 批准或拒绝 finding。
- 发布批准的 findings，并在失败后重试。

### 4.2 PR Author

- 在原 PR diff 上看到经过人工审核的 inline comments。
- 不会收到未审核的模型原始输出。

### 4.3 Service Operator

- 配置 `API_KEY`、`GITHUB_TOKEN`、`QODER_PERSONAL_ACCESS_TOKEN`。
- 配置 `GITHUB_POLL_REPOSITORIES`、轮询间隔和限流退避时间。
- 查看任务失败、Review 失败和评论发布失败。
- 通过 K8s Secret 管理凭据。

## 5. 运行时依赖结论

| 能力 | 方案 | 是否需要 `gh` |
| --- | --- | --- |
| 拉取仓库和 PR Head | `git clone` + `git fetch refs/pull/<n>/head` | 否 |
| 轮询 open PR | `gh api` + ETag / 304 / Head SHA 去重 | 是 |
| 限流保护 | RateLimit headers、Reset、Retry-After 与 SQLite 退避 | 是 |
| 创建 inline comment | `gh api POST /repos/{owner}/{repo}/pulls/{pull_number}/comments` | 是 |
| Review 生成 | Qoder CLI 非交互模式 | 否 |

`GITHUB_TOKEN` 需要：

- 私有仓库：Contents: Read。
- 发布评论：Pull requests: Write。
- Public 仓库拉取代码可以不授权，但轮询和发布评论仍需要有效凭据。

轮询默认每 300 秒扫描每个仓库的全部 open PR，每页最多 100 条并跟随 `Link: rel="next"`，使用 REST core API 而非 Search API。主限流和次级限流都触发持久化退避，避免持续消耗额度。

## 6. 架构

```text
GitHub CLI 轮询 / 手工 API
        |
        v
FastAPI modular monolith
  app/core         配置、鉴权
  app/api          聚合路由
  app/modules/agent_runner
        |
        +--> SQLite WAL 队列与轮询状态（BEGIN IMMEDIATE）
        |
        +--> 两个 Worker 线程
        |      -> git clone/fetch PR head
        |      -> qoder --print --output-format json
        |      -> 解析外层传输 JSON，校验内层 StructuredReview
        |
        +--> 人工审核 API
               -> 编辑 / Approve / Reject
               -> 发布 approved findings
               -> gh api GitHub inline comments

React + TypeScript Console
  platform shell
  agent-runner module
  live API / interactive demo
```

单副本 Kubernetes 使用 `Recreate` 策略和 PVC 承载 SQLite。进程重启后：

- `running` Job 重新入队。
- `publishing` Finding 标记为失败，等待人工重试。
- ETag、PR Head SHA 和限流退避时间继续保留。
- 已发布 Finding 保留 GitHub Comment ID/URL，不重复发布。

## 7. 闭环状态机

### 7.1 Job 状态

```text
queued -> running -> completed
                  -> failed
```

- `completed` 表示 Qoder 已成功生成结构化 Review。
- `failed` 表示克隆、Qoder 调用或结构化输出校验失败。
- 发布失败不改变 Job 的 `completed` 状态。

### 7.2 Finding 状态

```text
pending -> approved -> publishing -> published
   |          |                     |
   |          |                     +-> failed -> approved（重试）
   |          +-> rejected
   +-> rejected
   +-> changes_requested
```

约束：

- 只有 `approved` 可以进入 `publishing`。
- `published` 不可重复发布或编辑。
- `rejected` 不发布。
- `changes_requested` 表示人类要求修改，可汇总为 GitHub `REQUEST_CHANGES` Review。
- GitHub 不允许对自己创建的 PR 请求修改；检测到作者为当前登录用户时，自动回退为 `COMMENT` Review，并在正文、API 返回和 UI 提示中明确说明。
- `failed` 保留错误信息，可由人类重试。
- 编辑 finding 会将其重置为 `pending`，必须重新审核。

## 8. Review 输出 Schema

Qoder 不提供本服务可依赖的 JSON Schema 强制输出保证，因此采用两层解析：先解析 `--output-format json` 的外层传输 envelope，读取文本 `result`，再校验内层 Review JSON：

```json
{
  "summary": "本次 PR 的整体评价",
  "findings": [
    {
      "severity": "P1",
      "title": "短标题",
      "path": "src/example.py",
      "line": 42,
      "side": "RIGHT",
      "body": "问题及影响",
      "suggestion": "具体修复建议",
      "translations": {
        "zh": { "title": "中文标题", "body": "中文问题", "suggestion": "中文建议" },
        "ko": { "title": "한국어 제목", "body": "한국어 문제", "suggestion": "한국어 제안" }
      }
    }
  ]
}
```

约束：

- `severity` 只能是 `P0`、`P1`、`P2`、`P3`。
- `path` 必须是仓库相对 POSIX 路径，禁止绝对路径、`..`、`.` 和空段。
- `line` 必须大于 0。
- `side` 只能是 `LEFT` 或 `RIGHT`，默认 `RIGHT`。
- `findings` 可以为空数组。
- 保留原始 JSON 输出用于审计。

## 9. P 等级定义

| 等级 | 定义 | 处理要求 |
| --- | --- | --- |
| P0 | 严重安全漏洞、数据丢失、核心流程不可用 | 合并前必须修复 |
| P1 | 高风险 Bug、明显回归、重要边界条件缺失 | 合并前应修复 |
| P2 | 中等风险、可维护性、错误处理不足 | 尽快修复 |
| P3 | 低风险、命名、文档、小型改进 | 可选修复 |

P 等级只表示优先级，不代表模型结论一定正确，因此仍需人工审核。

## 10. 统一 Inline Comment 格式

每条发布的评论使用统一模板：

```markdown
🟠 **P1** — 短标题

问题及影响。

**Suggested fix**
具体修复建议。

<!-- nexa-agent-runner:finding:<finding-id> -->
```

P0-P3 分别使用 🔴、🟠、🟡、🔵 区分。评论不重复展示文件路径、行号和等级说明，因为 inline comment 已经包含位置上下文。

要求：

- 标题和正文必须经过人工确认。
- 隐藏 marker 用于识别本服务发布的评论，为后续去重和审计保留基础。
- 评论内容限制为 60,000 字符；截断时仍保留 marker。
- MVP 只发布单行 inline comment，使用 `commit_id`、`path`、`line`、`side`。
- 发布语言可选英文、简体中文、韩文，默认英文；评论标题、正文和建议使用对应翻译。
- 评论不重复展示 inline 位置信息，P 等级使用不同颜色 emoji。

## 11. 后台管理 Demo

### 11.1 PR / Job 列表

展示：

- 仓库和 PR 编号。
- Head SHA。
- 来源（GitHub CLI 轮询 / 手工 API / 可选 Webhook）。
- Job 状态。
- 创建时间。
- P0-P3 数量。
- 审核状态和发布状态。

### 11.2 Review 详情

展示：

- Job 状态、错误、重试次数。
- Qoder summary。
- 原始结构化输出。
- Findings 列表。
- 每个 finding 的 P 等级、位置、问题、建议。
- Findings 区域提供 English / 简体中文 / 한국어 Tab，默认英文。
- 每个 finding 显示当前语言的标题、问题、建议和审核状态。
- 单条审核操作：编辑、批准、批准并发布、拒绝、要求修改。
- Job 发布操作：按选择语言批量发布、重试失败、提交 GitHub Request changes Review。
- GitHub Comment URL。

### 11.3 交互约束

- 使用 React + TypeScript，前端代码位于 `frontend/`。
- 使用 `X-API-Key` 调用 API。
- API Key 保存在浏览器 `sessionStorage`，不写入 LocalStorage。
- 所有发布操作需要二次确认，并使用与 Console 风格一致的居中 Modal，不使用浏览器原生 `window.confirm`。
- Worker 状态卡片展示配置数量、存活数量、idle/busy、queued/running 和每个 Worker 当前 Job。
- 提供 `?demo=1` 和登录页 Demo 入口，使用浏览器内存数据演示完整闭环。
- Demo 不调用 GitHub、Qoder 或后端，不会留下真实评论。

## 12. API 设计

统一前缀：`/api/agent-runner/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/reviews` | 创建 Review Job，支持 `Idempotency-Key` Header |
| POST | `/admin/poll` | 手动轮询配置仓库，需要 API Key |
| POST | `/webhooks/github` | 可选兼容入口，当前流程不使用 |
| GET | `/reviews/{job_id}` | 查询 Job |
| GET | `/admin/jobs` | Job 列表和统计 |
| GET | `/admin/workers` | Worker 配置/存活数量、idle/busy 与队列状态 |
| GET | `/admin/jobs/{job_id}` | Job 详情和 findings |
| PATCH | `/admin/findings/{finding_id}` | 编辑 finding |
| POST | `/admin/findings/{finding_id}/decision` | 批准、拒绝或要求修改 |
| POST | `/admin/findings/{finding_id}/publish` | 批准并发布单条 finding，body 可指定 language |
| POST | `/admin/jobs/{job_id}/publish` | 按 language 发布该 Job 已批准的 findings |
| POST | `/admin/jobs/{job_id}/retry-failed` | 按 language 重试发布失败的 findings |
| POST | `/admin/jobs/{job_id}/request-changes` | 提交 GitHub `REQUEST_CHANGES` Review；自建 PR 回退为 `COMMENT` Review |

除可选 Webhook 外，所有 API 使用 `X-API-Key` 鉴权；当前轮询流程不依赖 Webhook。

文档入口：

- Swagger UI：`/docs`
- ReDoc：`/redoc`
- OpenAPI：`/openapi.json`

## 13. 数据模型

### 13.1 `jobs`

关键字段：

- `status`：queued/running/completed/failed。
- `request_json`：仓库、PR、base branch、head SHA、模式等。
- `result`、`raw_output`：原始输出。
- `summary`：Qoder 总结。
- `review_status`：pending/awaiting_review/approved/changes_requested/published/partial_failed。
- `request_changes_review_id` / `request_changes_review_url`：GitHub Review 元数据。
- `request_changes_review_event` / `request_changes_review_fallback`：实际 Review 事件与自建 PR 回退原因。
- `attempts`、时间戳、错误信息。

### 13.3 轮询状态

- `poll_state`：repository、首页 ETag、逐页 ETag 与页面快照、最后轮询时间、退避截止时间、最后 HTTP 状态。
- `pull_request_state`：repository、PR number、Head SHA、更新时间。
- 轮询幂等键与 Job 幂等表共同防止重复入队。

### 13.2 `findings`

| 字段 | 说明 |
| --- | --- |
| `id` | Finding ID |
| `job_id` | 关联 Job |
| `severity` | P0-P3 |
| `title` | 短标题 |
| `path` | 文件相对路径 |
| `line` | 行号 |
| `side` | LEFT / RIGHT |
| `body` | 问题描述 |
| `suggestion` | 英文修复建议 |
| `translations_json` | 中文和韩文标题、正文、建议 |
| `status` | pending/approved/rejected/changes_requested/publishing/published/failed |
| `reviewer_note` | 人类审核备注 |
| `github_comment_id` | GitHub Comment ID |
| `github_comment_url` | GitHub Comment URL |
| `publish_error` | 发布错误 |
| `created_at` / `updated_at` | 时间戳 |

## 14. 安全性

- `GITHUB_TOKEN`、`GH_TOKEN`、`GITHUB_WEBHOOK_SECRET`、`API_KEY` 不进入 Qoder 子进程环境。
- Git 子进程保留 `GITHUB_TOKEN` 用于拉取私有仓库，但移除 `API_KEY`、Webhook Secret 和 Qoder PAT。
- `gh` 子进程移除 `API_KEY`、Webhook Secret 和 Qoder PAT，同时保留 GitHub 登录凭据。
- 后台 API 使用 API Key 鉴权。
- 文件路径和行号在模型输出和人工编辑时校验。
- GitHub Token 和 Qoder PAT 仅保存在 K8s Secret，不写入 SQLite 或日志。
- 可选 Webhook 使用 HMAC-SHA256 签名校验。
- Qoder Prompt 明确将 PR 描述、评论、源码和仓库内容视为不可信数据。
- 后端以固定 Git 参数生成 diff；Qoder 只允许 Read/Grep/Glob，不获得 Bash 权限，也不能修改仓库。
- 可信 `PreToolUse` Hook 校验 Read/Grep/Glob 的目标路径，拒绝仓库外路径、父目录穿越和符号链接逃逸；克隆后还会预先拒绝逃逸仓库的符号链接。
- SQLite 保持 WAL 和 `BEGIN IMMEDIATE` 原子操作。

## 15. 非功能要求

- 最大并发 Review 数保持为 2。
- 单副本 Kubernetes，`Recreate` 策略，SQLite 使用 PVC。
- 前端构建产物由后端静态文件服务提供，无外部前端运行时资源。
- 发布失败不能导致 Review Job 失败。
- 重复点击发布不能产生重复评论。
- 所有状态变化写 SQLite，进程重启后可恢复。
- 后端测试位于 `backend/tests/`，前端测试位于 `frontend/tests/`。

## 16. 可行性验证

已在当前环境验证：

1. Qoder CLI 1.1.100 支持非交互 `--print`、JSON 输出、工具允许列表和自定义配置目录。
2. GitHub CLI 已登录 `randcoo`，目标仓库具有 admin 权限，REST core 额度为 5000。
3. Docker 镜像可构建，Qoder CLI 与 GitHub CLI 均可在非 Root 容器内执行。
4. 后端 106 项测试覆盖 Qoder envelope、`gh api`、全量分页、逐页 ETag/304、空尾页剪枝、主/次级限流、路径 Hook、符号链接逃逸、三语内容、单条发布、自建 PR Request changes 回退、Worker 状态和重试。
5. 已初始化 `randcoo/ai-factory` 的 `main`，并创建真实 Python PR #1（除零）、#2（shell=True）、#3（mutable default）、#4（输入验证），用于真实 Review 实验。
6. React Console 提供无外部依赖的交互式 Demo。
7. 当前环境没有 Kubernetes context，集群部署尚未执行。
8. 真实 `gh api --include` 已验证 200、ETag 和 304；`gh` 对 304/4xx 返回非零退出码，服务保留 HTTP 响应交由轮询逻辑处理。
9. 真实 PR #1 已通过轮询入队，第二次轮询返回 unchanged，未产生重复 Job。
10. Qoder 独立登录已验证，真实 PR #1 已生成 P1/P2 findings，并完成人工批准后的 inline 发布。
11. 现有真实 findings 已补齐简体中文和韩文翻译；Playwright 验证语言 Tab 与单条 Approve + Publish 路径。
12. 真实 PR #2、#3、#4 已完成 Qoder Review，分别生成 4、2、2 条 findings，均未自动发布评论。

## 17. MVP 验收标准

- [x] GitHub CLI 轮询创建 Job 后不自动发布整段评论。
- [x] 轮询支持 ETag/304、Head SHA 去重、主/次级限流退避和手动触发。
- [x] 单元测试覆盖 Qoder envelope 解析、内层 Schema 校验与 findings 持久化。
- [x] Qoder 只读工具通过可信 Hook 限制在 Review 仓库内，逃逸符号链接会在调用前阻断。
- [x] 已认证的真实 Qoder Review 生成 findings。
- [x] Findings 支持 English / 简体中文 / 한국어 Tab，默认英文。
- [x] 单条 finding 支持 Approve + Publish，无需回首页批量发布。
- [x] 发布可选择语言，评论移除冗余位置信息并使用 P 等级颜色 emoji。
- [x] 支持 finding 级 Request changes 与 GitHub `REQUEST_CHANGES` Review。
- [x] 所有发布确认使用居中的自定义 Modal。
- [x] 后台实时展示 Worker 数量、idle/busy、当前 Job 与队列状态。
- [x] 后台展示 PR、进度、P 等级和 findings。
- [x] 人类可以编辑、批准和拒绝 finding。
- [x] 只有 approved finding 能发布 inline comment。
- [x] 发布成功后保存 GitHub Comment ID/URL。
- [x] 发布失败保留错误并支持重试。
- [x] 重复发布不会产生重复评论。
- [x] 评论格式统一，截断时保留 marker。
- [x] 后端测试覆盖解析、持久化、状态流转和发布。
- [x] 前端 10 项测试覆盖语言切换、单条发布、Request changes、Worker 状态、登录和 API 客户端。
- [x] Playwright 浏览器测试覆盖人工批准到发布的 Demo 路径（使用已下载的 Chromium，1 项通过）。
- [x] Docker Demo 可启动并完成闭环冒烟测试。
- [x] 本地 Git 提交可追踪进度。
