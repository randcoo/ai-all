# Nexa Agent Runner — 人工审核闭环 PRD

版本：0.2（Nexa 平台模块 / Demo）
日期：2026-11-27

## 1. 背景

Nexa 是一个可扩展的智能助手平台。第一个业务模块 `agent-runner` 负责远程执行 Codex PR Review，并将模型输出转化为可审核、可发布的结构化 findings。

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
- 不实现 GitHub App，使用 Fine-grained PAT。
- 不强制要求 `gh` CLI；`git` + GitHub REST API 已足够。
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

- 配置 `API_KEY`、`GITHUB_TOKEN`、`GITHUB_WEBHOOK_SECRET`。
- 查看任务失败、Review 失败和评论发布失败。
- 通过 K8s Secret 管理凭据。

## 5. 运行时依赖结论

| 能力 | 方案 | 是否需要 `gh` |
| --- | --- | --- |
| 拉取仓库和 PR Head | `git clone` + `git fetch refs/pull/<n>/head` | 否 |
| 调用 GitHub API | Python 标准库 `urllib.request` | 否 |
| 创建 inline comment | `POST /repos/{owner}/{repo}/pulls/{pull_number}/comments` | 否 |
| 本地手工排障 | 可选使用 `gh` | 可选 |

`GITHUB_TOKEN` 需要：

- 私有仓库：Contents: Read。
- 发布评论：Pull requests: Write。
- Public 仓库拉取代码可以不授权，但发布评论仍需要 token。

## 6. 架构

```text
GitHub Webhook / API
        |
        v
FastAPI modular monolith
  app/core         配置、鉴权
  app/api          聚合路由
  app/modules/agent_runner
        |
        +--> SQLite WAL 队列（BEGIN IMMEDIATE）
        |
        +--> 两个 Worker 线程
        |      -> git clone/fetch PR head
        |      -> codex exec --output-schema
        |      -> 校验并保存 StructuredReview
        |
        +--> 人工审核 API
               -> 编辑 / Approve / Reject
               -> 发布 approved findings
               -> GitHub inline comments

React + TypeScript Console
  platform shell
  agent-runner module
  live API / interactive demo
```

单副本 Kubernetes 使用 `Recreate` 策略和 PVC 承载 SQLite。进程重启后：

- `running` Job 重新入队。
- `publishing` Finding 标记为失败，等待人工重试。
- 已发布 Finding 保留 GitHub Comment ID/URL，不重复发布。

## 7. 闭环状态机

### 7.1 Job 状态

```text
queued -> running -> completed
                  -> failed
```

- `completed` 表示 Codex 已成功生成结构化 Review。
- `failed` 表示克隆、Codex 调用或结构化输出校验失败。
- 发布失败不改变 Job 的 `completed` 状态。

### 7.2 Finding 状态

```text
pending -> approved -> publishing -> published
    |          |                     |
    |          |                     +-> failed -> approved（重试）
    |          +-> rejected
    +-> rejected
```

约束：

- 只有 `approved` 可以进入 `publishing`。
- `published` 不可重复发布或编辑。
- `rejected` 不发布。
- `failed` 保留错误信息，可由人类重试。
- 编辑 finding 会将其重置为 `pending`，必须重新审核。

## 8. Review 输出 Schema

Codex 使用 `codex exec --output-schema` 输出：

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
      "suggestion": "具体修复建议"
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
### [P1] 短标题

**位置**：`src/example.py:42`
**等级**：P1

**问题**
问题及影响。

**建议**
具体修复建议。

<!-- nexa-agent-runner:finding:<finding-id> -->
```

要求：

- 标题和正文必须经过人工确认。
- 隐藏 marker 用于识别本服务发布的评论，为后续去重和审计保留基础。
- 评论内容限制为 60,000 字符；截断时仍保留 marker。
- MVP 只发布单行 inline comment，使用 `commit_id`、`path`、`line`、`side`。

## 11. 后台管理 Demo

### 11.1 PR / Job 列表

展示：

- 仓库和 PR 编号。
- Head SHA。
- 来源（Webhook / API）。
- Job 状态。
- 创建时间。
- P0-P3 数量。
- 审核状态和发布状态。

### 11.2 Review 详情

展示：

- Job 状态、错误、重试次数。
- Codex summary。
- 原始结构化输出。
- Findings 列表。
- 每个 finding 的 P 等级、位置、问题、建议。
- 审核操作：编辑、批准、拒绝。
- 发布操作：发布已批准、重试失败。
- GitHub Comment URL。

### 11.3 交互约束

- 使用 React + TypeScript，前端代码位于 `frontend/`。
- 使用 `X-API-Key` 调用 API。
- API Key 保存在浏览器 `sessionStorage`，不写入 LocalStorage。
- 所有发布操作需要二次确认。
- 提供 `?demo=1` 和登录页 Demo 入口，使用浏览器内存数据演示完整闭环。
- Demo 不调用 GitHub、Codex 或后端，不会留下真实评论。

## 12. API 设计

统一前缀：`/api/agent-runner/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/reviews` | 创建 Review Job，支持 `Idempotency-Key` Header |
| POST | `/webhooks/github` | GitHub Webhook，HMAC-SHA256 验签 |
| GET | `/reviews/{job_id}` | 查询 Job |
| GET | `/admin/jobs` | Job 列表和统计 |
| GET | `/admin/jobs/{job_id}` | Job 详情和 findings |
| PATCH | `/admin/findings/{finding_id}` | 编辑 finding |
| POST | `/admin/findings/{finding_id}/decision` | 批准或拒绝 |
| POST | `/admin/jobs/{job_id}/publish` | 发布该 Job 已批准的 findings |
| POST | `/admin/jobs/{job_id}/retry-failed` | 重试发布失败的 findings |

除 Webhook 外，所有 API 使用 `X-API-Key` 鉴权。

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
- `summary`：Codex 总结。
- `review_status`：pending/awaiting_review/approved/published/partial_failed。
- `attempts`、时间戳、错误信息。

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
| `suggestion` | 修复建议 |
| `status` | pending/approved/rejected/publishing/published/failed |
| `reviewer_note` | 人类审核备注 |
| `github_comment_id` | GitHub Comment ID |
| `github_comment_url` | GitHub Comment URL |
| `publish_error` | 发布错误 |
| `created_at` / `updated_at` | 时间戳 |

## 14. 安全性

- `GITHUB_TOKEN`、`GITHUB_WEBHOOK_SECRET`、`API_KEY` 不进入 Codex 子进程环境。
- Git 子进程保留 `GITHUB_TOKEN` 用于拉取私有仓库，但移除 `API_KEY` 和 Webhook Secret。
- 后台 API 使用 API Key 鉴权。
- 文件路径和行号在模型输出和人工编辑时校验。
- GitHub Token 仅保存在 K8s Secret，不写入 SQLite 或日志。
- Webhook 使用 HMAC-SHA256 签名校验。
- Codex Prompt 明确将 PR 描述、评论、源码和仓库内容视为不可信数据。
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

1. `codex exec --help` 支持 `--output-schema`。
2. GitHub REST API 支持创建 inline comment，必需字段为 `commit_id`、`path`、`line`、`side`。
3. 当前环境没有 `gh`，但现有 `git` + token 方案可运行。
4. Docker 镜像可构建，Codex CLI 可在镜像内执行。
5. Webhook、结构化输出、人工审核、发布和重试均有自动化测试。
6. React Console 提供无外部依赖的交互式 Demo。
7. Docker 冒烟测试通过 `/healthz`、Swagger、认证 API、`/console/` 及相对静态资源检查。

## 17. MVP 验收标准

- [x] Webhook 创建 Job 后不再自动发布整段评论。
- [x] Codex 输出通过 JSON Schema 校验并写入 findings。
- [x] 后台展示 PR、进度、P 等级和 findings。
- [x] 人类可以编辑、批准和拒绝 finding。
- [x] 只有 approved finding 能发布 inline comment。
- [x] 发布成功后保存 GitHub Comment ID/URL。
- [x] 发布失败保留错误并支持重试。
- [x] 重复发布不会产生重复评论。
- [x] 评论格式统一，截断时保留 marker。
- [x] 后端测试覆盖解析、持久化、状态流转和发布。
- [x] 前端测试覆盖 Demo 审核发布、登录和 API 客户端。
- [x] Playwright 浏览器测试覆盖人工批准到发布的 Demo 路径。
- [x] Docker Demo 可启动并完成闭环冒烟测试。
- [x] 本地 Git 提交可追踪进度。
