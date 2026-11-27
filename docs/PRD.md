# Remote PR Review 人工审核闭环 PRD

版本：0.1（Demo / 可行性验证版）  
日期：2026-11-27

## 1. 背景

现有服务已经能够通过 GitHub Webhook 创建 Review 任务，使用 SQLite 队列和最多两个 Worker 执行 Codex Review，并把整段结果作为普通 PR Comment 自动发布。

该方式存在三个问题：

1. 自动发布整段 Review，缺少人工审核，容易产生误报和噪声。
2. 自由 Markdown 无法稳定映射到 GitHub inline comment 所需的文件和行号。
3. 缺少后台界面，无法查看 PR、Review 进度、 findings 和发布状态。

本 PRD 定义一个新的闭环：**Review 自动生成结构化意见，人工审核后仅将批准的意见发布为原 PR 的 inline comment。**

## 2. 目标

- PR 打开或更新后自动触发 Review。
- 后台展示 PR、Review 进度、错误和重试次数。
- Review 输出统一的 P0-P3 等级 findings。
- 人类可以编辑、批准或拒绝每个 finding。
- 只有批准后的 finding 才能发布为 GitHub inline comment。
- 发布结果、GitHub Comment ID/URL、失败原因可追踪。
- 不引入 Redis、RQ、数据库服务或前端构建链。
- 保持单副本 Kubernetes + SQLite + 两个内置 Worker。

## 3. 非目标

- 不自动修改 PR 代码。
- 不自动批准或合并 PR。
- 不在 MVP 中实现多副本部署。
- 不实现 GitHub App，使用 Fine-grained PAT。
- 不强制要求 `gh` CLI；`git` + GitHub REST API 已足够。
- 不实现复杂的组织级权限系统，MVP 使用 API Key 保护后台。

## 4. 用户与场景

### 4.1 Reviewer / Maintainer

- 查看待审核 PR 和 Review 进度。
- 按 P 等级筛选 findings。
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
| 创建 inline comment | `POST /repos/{owner}/{repo}/pulls/{pr}/comments` | 否 |
| 本地手工排障 | 可选使用 `gh` | 可选 |

`GITHUB_TOKEN` 需要：

- 私有仓库：Contents: Read。
- 发布评论：Pull requests: Write。
-  Public 仓库拉取代码可以不授权，但发布评论仍需要 token。

## 6. 闭环状态机

### 6.1 Job 状态

```text
queued -> running -> completed
                  -> failed
```

- `completed` 表示 Codex 已成功生成结构化 Review。
- `failed` 表示克隆、Codex 调用或结构化输出校验失败。
- 后台根据 findings 状态展示“待审核 / 审核中 / 已发布 / 部分失败”。

### 6.2 Finding 状态

```text
pending -> approved -> publishing -> published
    |          |                     |
    |          |                     +-> failed -> approved（重试）
    |          +-> rejected
    +-> rejected
```

约束：

- 只有 `approved` 可以进入 `publishing`。
- `published` 不可重复发布。
- `rejected` 不发布。
- `failed` 保留错误信息，可由人类重试。
- 编辑已发布 finding 不自动更新 GitHub Comment；MVP 中发布后只读。

## 7. Review 输出 Schema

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
- `path` 必须是仓库相对路径。
- `line` 必须大于 0。
- `side` 只能是 `LEFT` 或 `RIGHT`，默认 `RIGHT`。
- `findings` 可以为空数组。
- 保留原始输出用于审计。

## 8. P 等级定义

| 等级 | 定义 | 处理要求 |
| --- | --- | --- |
| P0 | 严重安全漏洞、数据丢失、核心流程不可用 | 合并前必须修复 |
| P1 | 高风险 Bug、明显回归、重要边界条件缺失 | 合并前应修复 |
| P2 | 中等风险、可维护性、错误处理不足 | 尽快修复 |
| P3 | 低风险、命名、文档、小型改进 | 可选修复 |

P 等级只表示优先级，不代表模型结论一定正确，因此仍需人工审核。

## 9. 统一 Inline Comment 格式

每条发布的评论使用统一模板：

```markdown
### [P1] 短标题

**位置**：`src/example.py:42`
**等级**：P1

**问题**
问题及影响。

**建议**
具体修复建议。

<!-- pr-review-service:finding:<finding-id> -->
```

要求：

- 标题和正文必须经过人工确认。
- 隐藏 marker 用于识别本服务发布的评论，为后续去重和审计保留基础。
- 评论内容进行长度限制，避免超过 GitHub API 限制。
- MVP 只发布单行 inline comment，使用 `commit_id`、`path`、`line`、`side`。

## 10. 后台管理 Demo

### 10.1 PR / Job 列表

展示：

- 仓库和 PR 编号。
- Head SHA。
- 来源（Webhook / API）。
- Job 状态。
- 创建、开始、完成时间。
- P0-P3 数量。
- 审核状态和发布状态。

### 10.2 Review 详情

展示：

- Job 状态、错误、重试次数。
- Codex summary。
- 原始输出。
- Findings 列表。
- 每个 finding 的 P 等级、位置、问题、建议。
- 审核操作：编辑、批准、拒绝。
- 发布操作：发布已批准、重试失败。

### 10.3 交互约束

- 使用原生 HTML/CSS/JavaScript，无前端构建步骤。
- 使用 `X-API-Key` 调用后台 API。
- Demo 中 API Key 保存在浏览器 `sessionStorage`，不写入 LocalStorage。
- 所有发布操作需要二次确认。

## 11. API 设计

现有 API 保留，新增：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/admin` | 后台 Demo 页面 |
| GET | `/admin/api/jobs` | Job 列表 |
| GET | `/admin/api/jobs/{job_id}` | Job 详情和 findings |
| PATCH | `/admin/api/findings/{finding_id}` | 编辑 finding |
| POST | `/admin/api/findings/{finding_id}/decision` | 批准或拒绝 |
| POST | `/admin/api/jobs/{job_id}/publish` | 发布该 Job 已批准的 findings |
| POST | `/admin/api/jobs/{job_id}/retry-failed` | 重试发布失败的 findings |

所有 `/admin/api/*` 接口使用 `X-API-Key` 鉴权。

## 12. 数据模型

### 12.1 `jobs`

保留现有字段，新增：

- `review_status`：`pending`、`awaiting_review`、`approved`、`published`、`partial_failed`。
- `summary`：Codex 总结。
- `raw_output`：原始模型输出。

### 12.2 `findings`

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
| `created_at` | 创建时间 |
| `updated_at` | 更新时间 |

## 13. 安全性

- `GITHUB_TOKEN`、`GITHUB_WEBHOOK_SECRET`、`API_KEY` 不进入 Codex/Git 子进程环境。
- 后台 API 使用 API Key 鉴权。
- 文件路径和行号在发布前校验。
- GitHub Token 仅保存在 K8s Secret，不写入 SQLite 或日志。
- Webhook 继续使用 HMAC-SHA256 签名校验。
- SQLite 保持 WAL 和 `BEGIN IMMEDIATE` 原子操作。

## 14. 非功能要求

- 最大并发 Review 数保持为 2。
- 单副本 Kubernetes，`Recreate` 策略，SQLite 使用 PVC。
- 后台页面在无外网前端资源的情况下可用。
- 发布失败不能导致 Review Job 失败。
- 重复点击发布不能产生重复评论。
- 所有状态变化写 SQLite，进程重启后可恢复。

## 15. 可行性验证

已在当前环境验证：

1. `codex exec --help` 支持 `--output-schema`。
2. GitHub REST API 支持创建 inline comment，必需字段为 `commit_id`、`path`、`line`、`side`。
3. 当前环境没有 `gh`，但现有 `git` + token 方案可运行。
4. 现有 Docker 镜像可构建，Codex CLI 可在镜像内执行。
5. 现有测试和 Webhook 冒烟测试通过。

## 16. MVP 验收标准

- [ ] Webhook 创建 Job 后不再自动发布整段评论。
- [ ] Codex 输出通过 JSON Schema 校验并写入 findings。
- [ ] 后台展示 PR、进度、P 等级和 findings。
- [ ] 人类可以编辑、批准和拒绝 finding。
- [ ] 只有 approved finding 能发布 inline comment。
- [ ] 发布成功后保存 GitHub Comment ID/URL。
- [ ] 发布失败保留错误并支持重试。
- [ ] 重复发布不会产生重复评论。
- [ ] 评论格式统一。
- [ ] 所有新增测试通过。
- [ ] Docker Demo 可启动并完成闭环冒烟测试。
- [ ] 本地 Git 提交可追踪进度。
