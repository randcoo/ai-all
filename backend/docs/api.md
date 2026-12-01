# Backend API 参考

[返回后端总览](../README.md) · [数据模型](data-model.md) · [运行手册](../../docs/RUNBOOK.md)

## 1. 基本信息

- Base URL：`/api/agent-runner/v1`
- 数据格式：JSON
- 鉴权：除 `/healthz` 和可选 Webhook 外，请求头需要 `X-API-Key`
- 在线文档：`/docs`
- OpenAPI：`/openapi.json`

```mermaid
sequenceDiagram
    participant C as Console / Client
    participant A as FastAPI
    participant S as Service Layer
    participant D as SQLite
    C->>A: Request + X-API-Key
    A->>A: require_api_key
    A->>A: Pydantic validation
    A->>S: business operation
    S->>D: transaction / query
    D-->>S: result
    S-->>A: domain result
    A-->>C: JSON or HTTP error
```

## 2. 路由总览

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| `GET` | `/healthz` | 否 | 健康检查 |
| `POST` | `/reviews` | 是 | 创建 Review Job |
| `GET` | `/reviews/{job_id}` | 是 | 查询基础 Job 信息 |
| `POST` | `/webhooks/github` | HMAC | 可选兼容 Webhook，当前主流程不使用 |
| `POST` | `/admin/poll` | 是 | 手动轮询配置仓库 |
| `GET` | `/admin/jobs` | 是 | Job 列表、P 等级与审核统计 |
| `GET` | `/admin/workers` | 是 | Worker 与队列状态 |
| `GET` | `/admin/jobs/{job_id}` | 是 | Job 详情与 findings |
| `PATCH` | `/admin/findings/{finding_id}` | 是 | 编辑 finding |
| `POST` | `/admin/findings/{finding_id}/decision` | 是 | 批准、拒绝或要求修改 |
| `POST` | `/admin/findings/{finding_id}/publish` | 是 | 批准并发布单条 finding |
| `POST` | `/admin/jobs/{job_id}/publish` | 是 | 批量发布 approved findings |
| `POST` | `/admin/jobs/{job_id}/retry-failed` | 是 | 重试发布失败的 findings |
| `POST` | `/admin/jobs/{job_id}/request-changes` | 是 | 提交 Request changes Review |

## 3. 创建 Review

```http
POST /api/agent-runner/v1/reviews
X-API-Key: dev-key
Idempotency-Key: review-1
Content-Type: application/json
```

```json
{
  "repository": "randcoo/ai-factory",
  "pr_number": 1,
  "base_branch": "main",
  "head_sha": "9e08588d1cc3e2c47dc923b54bc1b171de631825",
  "mode": "standard",
  "custom_prompt": null,
  "source": "api",
  "comment_enabled": false
}
```

`head_sha` 是可选的；轮询和 Webhook 会传入真实 Head SHA。`Idempotency-Key` 相同且 API Key 相同时返回同一个 Job。

成功响应：

```json
{
  "id": "549f22c8-f763-4797-a960-98d5230ba476",
  "status": "queued",
  "status_url": "http://localhost:8000/api/agent-runner/v1/reviews/549f22c8-f763-4797-a960-98d5230ba476"
}
```

## 4. 查询 Job 与 Findings

```http
GET /api/agent-runner/v1/admin/jobs/{job_id}
X-API-Key: dev-key
```

详情响应除 Job 字段外还包含：

- `findings[]`
- `finding_count`
- `p0_count`–`p3_count`
- `pending_count`
- `approved_count`
- `changes_requested_count`
- `published_count`
- `failed_count`

每个 finding 包含英文内容和 `translations.zh` / `translations.ko`。

## 5. Worker 状态

```http
GET /api/agent-runner/v1/admin/workers
X-API-Key: dev-key
```

```json
{
  "configured": 2,
  "alive": 2,
  "idle": 2,
  "busy": 0,
  "queued_jobs": 0,
  "running_jobs": 0,
  "workers": [
    {"name": "review-worker-1", "status": "idle", "job_id": null},
    {"name": "review-worker-2", "status": "idle", "job_id": null}
  ]
}
```

`status` 可能为 `starting`、`idle`、`busy`、`stopped`。`queued_jobs` 与 `running_jobs` 来自最近 100 条 Job，不是无限历史计数。

## 6. 编辑与审核 Finding

### 6.1 编辑

```http
PATCH /api/agent-runner/v1/admin/findings/{finding_id}
X-API-Key: dev-key
Content-Type: application/json
```

```json
{
  "title": "Handle zero divisor before division",
  "body": "The demo crashes when divisor is zero.",
  "suggestion": "Validate divisor and raise ValueError.",
  "reviewer_note": "Tightened wording."
}
```

编辑后 finding 会重置为 `pending`，旧翻译会被清除，必须重新审核。

### 6.2 审核决策

```http
POST /api/agent-runner/v1/admin/findings/{finding_id}/decision
X-API-Key: dev-key
Content-Type: application/json
```

```json
{
  "decision": "approved",
  "reviewer_note": "Confirmed valid."
}
```

`decision` 支持：

- `approved`
- `rejected`
- `request_changes`

## 7. 发布

### 7.1 单条 Approve + Publish

```http
POST /api/agent-runner/v1/admin/findings/{finding_id}/publish
X-API-Key: dev-key
Content-Type: application/json
```

```json
{"language": "zh"}
```

该接口会先批准 finding，再原子 Claim 并发布。语言支持 `en`、`zh`、`ko`，默认 `en`。

### 7.2 批量发布

```http
POST /api/agent-runner/v1/admin/jobs/{job_id}/publish
X-API-Key: dev-key
Content-Type: application/json
```

```json
{"language": "en"}
```

响应：

```json
{"claimed": 2, "published": 2, "failed": 0}
```

未批准的 finding 不会被发布。

### 7.3 重试失败发布

```http
POST /api/agent-runner/v1/admin/jobs/{job_id}/retry-failed
X-API-Key: dev-key
Content-Type: application/json
```

```json
{"language": "ko"}
```

## 8. Request changes

先标记至少一条 finding：

```http
POST /api/agent-runner/v1/admin/findings/{finding_id}/decision
X-API-Key: dev-key
Content-Type: application/json
```

```json
{
  "decision": "request_changes",
  "reviewer_note": "Please handle the zero divisor."
}
```

再提交 Review：

```http
POST /api/agent-runner/v1/admin/jobs/{job_id}/request-changes
X-API-Key: dev-key
Content-Type: application/json
```

```json
{"language": "en"}
```

非自建 PR 使用 `REQUEST_CHANGES`。如果 PR 作者就是当前 GitHub 用户，则自动回退：

```json
{
  "id": 78,
  "html_url": "https://github.com/owner/repo/pull/1#review-78",
  "event": "COMMENT",
  "fallback": "self_authored_comment",
  "already_requested": false
}
```

同一 Job 重复提交会返回已有 Review，不产生重复请求。

## 9. 错误码

| 状态码 | 含义 | 常见原因 |
| --- | --- | --- |
| `401` | 未鉴权 | 缺少或错误 `X-API-Key` |
| `404` | 资源不存在 | Job/Finding ID 不存在 |
| `409` | 状态冲突 | Job 未完成、finding 已发布、无 approved 内容、无 changes_requested |
| `422` | 参数非法 | 仓库名、SHA、语言、路径或行号不合法 |
| `503` | 存储不可用 | SQLite 不可访问 |

错误响应格式：

```json
{"detail": "Finding is already published"}
```

## 10. 调用示例

```bash
curl http://localhost:8000/api/agent-runner/v1/admin/workers \
  -H "X-API-Key: $API_KEY"

curl -X POST http://localhost:8000/api/agent-runner/v1/admin/poll \
  -H "X-API-Key: $API_KEY"

curl -X POST http://localhost:8000/api/agent-runner/v1/admin/findings/<finding-id>/publish \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"language":"zh"}'
```

## 11. Settings API

Base URL：`/api/settings/v1`。Settings 使用 PostgreSQL Runtime DSN，未配置 `DATABASE_URL` 时返回 `503 settings.unavailable`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/definitions` | 列出代码定义的 Setting 与 Feature Flag |
| `GET` | `/effective?key=...&workspace_id=...` | 解析 Workspace → Global → default，并返回 `ETag` |
| `PATCH` | `/global/{key}` | 更新 Global Setting，要求 `If-Match` |
| `DELETE` | `/global/{key}` | 删除 Global override |
| `PATCH` | `/workspaces/{workspace_id}/{key}` | 更新 Workspace Setting |
| `DELETE` | `/workspaces/{workspace_id}/{key}` | 删除 Workspace override |
| `GET` | `/feature-flags?workspace_id=...` | 列出有效 Feature Flags |
| `PATCH` | `/feature-flags/{code}` | 更新 Global/Workspace Feature Flag，必须提供 reason |
| `POST` | `/snapshots` | 生成不可变 Review Job 配置快照 |

更新示例：

```http
PATCH /api/settings/v1/global/agent_runner.review.default_language
X-API-Key: dev-key
If-Match: "<etag-from-effective>"
Content-Type: application/json

{"value":"zh"}
```

Settings 错误使用 `application/problem+json`：

```json
{
  "type": "urn:nexa:problem:settings.version_conflict",
  "title": "Settings version conflict",
  "status": 409,
  "code": "settings.version_conflict",
  "detail": "If-Match does not match current Setting state"
}
```

缺少 `If-Match` 返回 428；未知 key 返回 404；类型/Secret 校验失败返回 400；角色不允许返回 403。当前单 API Key 作为 Bootstrap Owner，未来角色边界已在模块接口中保留。

## 12. Provider Credentials API

Base URL：`/api/integrations/v1/provider-credentials`。User 身份来自受信任 `BOOTSTRAP_USER_ID`，不接受客户端传入 User ID。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/` | 创建并激活首个版本 |
| `POST` | `/rotate` | 校验并原子轮换新版本 |
| `GET` | `/` | 列出当前 User 的 credential metadata |
| `GET` | `/{credential_id}` | 读取 metadata |
| `POST` | `/{credential_id}/revoke` | 撤销未来使用 |

创建示例：

```http
POST /api/integrations/v1/provider-credentials
X-API-Key: dev-key
Content-Type: application/json

{"provider":"qoder","secret":"<provider-secret>"}
```

响应只包含 metadata：

```json
{
  "id": "credential-uuid",
  "user_id": "user-uuid",
  "provider": "qoder",
  "version": 1,
  "status": "active",
  "masked_hint": "qod...abcd",
  "key_version": "1"
}
```

Secret、ciphertext、nonce、wrapped DEK、DEK ID 和 KEK material 永不出现在响应或 Audit。创建/轮换默认需要真实 Provider validator；未配置时返回 `503 credential.validation_unavailable`，不会激活未校验 Secret。

## 13. Model Profiles API

Base URL：`/api/agent-runner/v1/workspaces/{workspace_id}/model-profiles`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/` | 创建 Profile，可同时设为默认 |
| `GET` | `/` | 列出 Workspace Profiles，可按 Provider 过滤 |
| `GET` | `/{profile_id}` | 读取 metadata 与 ETag |
| `PATCH` | `/{profile_id}` | 更新名称、模型、参数或默认状态 |
| `POST` | `/{profile_id}/default` | 原子切换默认 Profile |
| `DELETE` | `/{profile_id}` | 软删除并清除默认状态 |
| `POST` | `/{profile_id}/snapshot` | 生成 credential-free Task 快照引用 |

参数仅允许：

```json
{
  "temperature": 0.2,
  "max_turns": 20,
  "reasoning_effort": "high",
  "tool_policy": "read_only"
}
```

更新/删除/默认切换要求 `If-Match`；缺失返回 428，stale 返回 409。每个 Workspace+Provider 最多一个默认 Profile。响应和快照不包含 Provider Credential 或 Secret。

## 14. Prompt Templates API

Base URL：`/api/agent-runner/v1/workspaces/{workspace_id}/prompt-templates`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/` | 创建 Template 与 draft v1 |
| `GET` | `/` | 列出 Templates |
| `GET` | `/{template_id}` | 读取 Template metadata 与 ETag |
| `DELETE` | `/{template_id}` | 软删除 |
| `GET` | `/{template_id}/versions` | 列出版本 |
| `POST` | `/{template_id}/versions` | 创建下一个 draft |
| `GET/PATCH` | `/versions/{version_id}` | 读取/更新 draft |
| `POST` | `/versions/{version_id}/publish` | 发布并归档旧 published 版本 |
| `POST` | `/versions/{version_id}/archive` | 归档 published 版本 |
| `POST` | `/versions/{version_id}/snapshot` | 绑定变量并生成 Task snapshot |

Manifest 示例：

```json
{
  "kind": "PromptTemplate",
  "schema_version": 1,
  "key": "review-default",
  "version": 1,
  "status": "draft",
  "variables": {
    "repository": {"type": "string", "required": true},
    "pull_request_number": {"type": "integer", "required": true}
  },
  "content": "Review {{repository}} PR #{{pull_request_number}}."
}
```

发布/归档/更新/删除要求 `If-Match`。published/archived 内容不可修改；snapshot 只接受 published version，返回 manifest、canonical checksum、resolved variables 和 rendered-content hash。修正迁移 `0002_prompt_lifecycle` 允许 status 生命周期变更但不放宽内容不可变性。

## 15. Skill Bundles API

Base URL：`/api/agent-runner/v1/workspaces/{workspace_id}/skill-bundles`。支持 `NEXA_SKILL_BUNDLE_ROOT` 下的本地源，以及无凭据 HTTPS/SSH Git 源的不可变 commit 安装。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/` | 验证 local/Git 源并创建 Bundle + draft v1 |
| `GET` | `/` | 列出 Bundles |
| `GET` | `/{bundle_id}` | 读取 metadata 与 ETag |
| `DELETE` | `/{bundle_id}` | 软删除 |
| `GET` | `/{bundle_id}/versions` | 列出版本 |
| `POST` | `/{bundle_id}/versions` | 重新验证源并创建 draft |
| `GET/PATCH` | `/versions/{version_id}` | 读取/更新 draft manifest |
| `POST` | `/versions/{version_id}/publish` | 发布并归档旧版本 |
| `POST` | `/versions/{version_id}/archive` | 归档 published 版本 |
| `POST` | `/versions/{version_id}/snapshot` | 生成含 Provider adaptation 的 Task snapshot |

Git 创建请求示例：

```json
{
  "key": "read-only-review",
  "name": "Review",
  "description": "Read-only review skills",
  "source_uri": "https://github.com/example/skills.git",
  "source_type": "git",
  "source_ref": "<40-character-lowercase-commit-sha>",
  "manifest": { "kind": "SkillBundle", "schema_version": 1 }
}
```

完整 manifest 仍必须通过封闭 v1 schema；示例仅展示 source 字段。`source_type` 缺省为 `local`，已有本地调用保持兼容。

安全约束：

- 源路径必须解析在配置 root 内，禁止符号链接、路径逃逸和非普通文件；
- Git 源只接受无 userinfo/query/fragment/percent-encoding 的 HTTPS/SSH URI 和 40 位小写 commit；拒绝 file/ext/http、分支名与 option-like ref；
- Git 目标必须解析到公网地址，除非 Operator 在 `NEXA_SKILL_GIT_ALLOWED_HOSTS` 显式允许；HTTP redirect 关闭；
- Git 使用固定 argv、无 shell、60 秒进程组超时、禁用 hooks/credential helper/SSH agent/交互式 SSH，并在 detached checkout 后精确验证 Head；
- Git tree 通过同一 path/symlink/entry/checksum 校验后才原子激活；`.git` 不参与 source checksum 且不能作为 skill entry；
- 每个 version 持久化自己的 source type/path 与 commit/tree reference，旧 published version 的 publish/snapshot 不受后续 draft 源变化影响；
- 每个声明的 `SKILL.md` entry 必须存在；Job 创建时会重新验证完整 source-tree checksum，并捕获声明 entry 的 UTF-8 内容与逐项 SHA-256；
- 每个 entry 最大 64 KiB、总计最大 1 MiB，拒绝 NUL、非 UTF-8、重复 Skill 名和超过 64 字符的 Provider Skill 名；
- 工具仅允许 `Read`、`Grep`、`Glob`；
- MCP 仅允许 `trust=workspace` 的 server ID；
- Provider adaptation 只接受封闭枚举，不接受 raw flag、command、URL 或 hook；
- Bundle snapshot API 只接受 published version，包含 manifest checksum、source checksum、source URI 和所选 Provider adaptation；Job Task snapshot 保留版本级 source reference 与有界 checksummed `skill_entries`，不保留 API 本地 source path，Provider Execution 不读取可变 live source。

修正迁移 `0003_version_immutability` 让共享不可变触发器同时支持 Prompt 与 Skill Bundle 版本表；`0004_review_synthesis_integrity` 增加 Final Finding 版本、Synthesis 配置快照、冲突聚簇来源表和单活跃 Run 约束。

## 16. GitHub App Routing API

Base URL：`/api/integrations/v1/github`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/enterprises` | 配置一个 GHES host |
| `POST` | `/enterprises/{id}/app-config` | 配置 Internal App 与 Secret references |
| `POST` | `/app-configs/{id}/installations` | 记录 Installation；需要 `X-GitHub-Enterprise-ID` |
| `POST` | `/workspaces/{workspace_id}/bindings` | 绑定 Installation，可切换 primary |
| `GET` | `/workspaces/{workspace_id}/bindings` | 列出绑定 |
| `POST` | `/workspaces/{workspace_id}/service-accounts` | 显式创建 PAT/read-only fallback |
| `POST` | `/workspaces/{workspace_id}/repositories` | 注册 Repository access mode |
| `POST` | `/webhooks/{enterprise_id}` | 无需 API Key；需要 GitHub 签名与 delivery headers |

Webhook 必需 headers：

```http
X-GitHub-Delivery: unique-delivery-id
X-GitHub-Event: pull_request
X-Hub-Signature-256: sha256=<hmac>
```

安全行为：

- 原始 body 先做 HMAC-SHA256 常量时间比较，再解析 JSON；
- delivery ID 唯一，重复投递不重复路由；
- 只有 active Workspace binding 才处理 Repository 事件；
- PR `updated_at` 不新于已存状态时忽略，Head SHA 不回退；
- App private key、webhook Secret、PAT 只保存 Secret reference；
- Installation token 不通过 HTTP API 返回，也不写入 domain row；
- PAT fallback 默认关闭，App token 失败不会静默切换身份。

## 17. Review Task Queue API

Base URL：`/api/agent-runner/v1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/workspaces/{workspace_id}/review-plans` | 创建 Review Plan |
| `POST` | `/review-plans/{plan_id}/items` | 添加 Plan Item；需要 `X-Workspace-ID` |
| `POST` | `/workspaces/{workspace_id}/review-jobs` | 原子创建 Job/Task 快照；User 来自 `BOOTSTRAP_USER_ID` |
| `GET` | `/review-jobs/{job_id}` | 读取 Job |
| `GET` | `/review-jobs/{job_id}/tasks` | 读取 Tasks 与快照 |
| `POST` | `/workers/register` | 注册 Reviewer Pod |
| `POST` | `/workers/{worker_id}/claim` | SKIP LOCKED Claim |
| `POST` | `/workers/{worker_id}/heartbeat` | 续租 |
| `POST` | `/tasks/{task_id}/complete` | 完成 Task；需要 `X-Worker-ID` |
| `POST` | `/tasks/{task_id}/fail` | 失败分类；需要 `X-Worker-ID` |
| `POST` | `/tasks/{task_id}/retry` | 人工重试并重置预算 |
| `POST` | `/admin/review-queue/reap` | 回收过期 Lease |
| `POST` | `/tasks/{task_id}/execute` | 执行 Worker 已 Claim 的 Task；需要 `X-Worker-ID` |
队列约束：

- required Task 优先，其次按 Plan order、retry time、queue time、ID；
- 同一 Worker 同时只能持有一个 running Task；
- Lease 为 60 秒，heartbeat 只接受当前 Worker；
- 每次 Claim 创建 durable Attempt；
- transient failure 最多自动重试三次，human retry 重置为三次；
- required Task 永久失败使 Job `partial_failed`，Optional Task 失败不阻止 required 完成后的 `aggregating`；
- Task/Job 响应只包含 snapshot metadata，不返回 Credential Secret 或 ciphertext。

## 18. Provider Execution API

`POST /api/agent-runner/v1/tasks/{task_id}/execute` 只接受当前 Worker 已 Claim 且仍在 Lease 内的 running Task。请求同时需要 `X-API-Key` 和 `X-Worker-ID`。执行前会重新解析 Global `platform.feature.agent_runner.enabled` Setting 与 Workspace `agent_runner.review.enabled` Feature Flag；禁用时返回 403，Provider CLI 不启动。

```http
POST /api/agent-runner/v1/tasks/{task_id}/execute
X-API-Key: dev-key
X-Worker-ID: {worker_id}
Content-Type: application/json
```

```json
{"repository_path":"/tmp/nexa/review-abc/repo"}
```

仓库路径必须真实存在并解析在 `WORK_ROOT` 内；逃逸符号链接会在 Provider 调用前拒绝。执行模块按 Task 快照解析精确 Credential 版本、渲染 Prompt、创建 `0700` Temporary Provider Home、物化已校验的原生 Skill、维持 Lease heartbeat、校验结构化输出，并在同一事务内保存 raw Findings 与 Task 完成状态。

- Skill 写入 Temporary Home 的 `skills/{name}/SKILL.md`，Qoder/Codex 自动 Skill 使用同一布局；Nexa 生成最小 frontmatter，Qoder explicit Skill 设置 `disable-model-invocation`，Codex explicit Skill 同时生成 `agents/openai.yaml` 的 `policy.allow_implicit_invocation: false`。不复制脚本、辅助文件、MCP、hook 或命令。
- 旧 Task 缺少 `skill_entries` 返回 `execution.skill_snapshot_incomplete`；manifest/adaptation/path/内容 checksum 被篡改返回 `execution.skill_snapshot_invalid`，Provider 不启动。

- Qoder 使用固定 Read/Grep/Glob 参数与受信任路径 hook；Codex 必须配置 `CODEX_PERMISSION_PROFILE_PATH`，否则失败关闭。
- 成功返回更新后的 Task；重复执行、Worker 不匹配或 Lease 丢失返回 `409`。
- 撤销/过期 Credential、无效输出、危险路径和缺失 Provider 配置按永久失败处理；超时与传输失败按 transient 处理。
- Feature Gate 禁用返回 `feature_flag.module_disabled`、`feature_flag.review_disabled` 或 `feature_flag.synthesis_disabled`；Settings 不可用返回 503 `feature_gates.unavailable`，不回退默认值。
- 错误使用 `application/problem+json`，不包含 Secret、完整 Prompt 或原始 Provider stderr。
- 该接口不会自动发布 GitHub Comment 或 Request changes，仍必须经过人工审核。

## 19. Review Synthesis 与 Final Finding API

Base URL：`/api/agent-runner/v1`。所有路由需要 `X-API-Key`；人工身份来自 `BOOTSTRAP_USER_ID`。强模型 Synthesis 需要 Global module master 与 Workspace Synthesis Flag 同时开启；manual Final Finding authoring 只要求 module master 开启。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/review-jobs/{job_id}/synthesis` | 执行强模型 Synthesis |
| `GET` | `/review-jobs/{job_id}/synthesis-runs` | 列出 Runs |
| `GET` | `/synthesis-runs/{run_id}` | 读取 Run、输入/输出哈希与校验结果 |
| `POST` | `/review-jobs/{job_id}/manual-synthesis` | 失败后启用人工 fallback |
| `GET` | `/review-jobs/{job_id}/final-findings` | 列出 Final Findings 与来源链 |
| `POST` | `/review-jobs/{job_id}/final-findings` | manual 模式创建 Final Finding |
| `GET` | `/final-findings/{finding_id}` | 读取详情与 ETag |
| `PATCH` | `/final-findings/{finding_id}` | ETag 守卫编辑 |
| `POST` | `/final-findings/{finding_id}/decision` | approved/rejected/request_changes |

Synthesis 请求：

```json
{
  "model_profile_id": "<model-profile-id>",
  "prompt_version_id": "<published-prompt-version-id>",
  "repository_path": "/tmp/nexa/review-abc/repo"
}
```

仓库必须位于 `WORK_ROOT` 内且 Head SHA 与 Job 一致。编辑与决策请求必须带 `If-Match: "<etag>"`；响应同时返回 `ETag` Header。编辑会重置为 `pending` 并清除旧翻译；批准必须包含完整 `zh` 和 `ko` 翻译。`publishing`/`published` 等 terminal 状态不可编辑。

Synthesis 与 Final Finding 错误使用 `application/problem+json`。Run 只记录配置引用、输入/输出哈希、重试/修复次数、耗时和脱敏错误码，不返回 Credential Secret、完整 Prompt 或原始 Provider stderr。所有接口均不自动发布 GitHub。

## 20. PostgreSQL Final Finding 发布 API

以下路由只操作 PostgreSQL `agent_runner.findings`，与旧 SQLite demo 发布路由分开。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/final-findings/{finding_id}/publish` | 发布 approved/failed Finding |
| `POST` | `/final-findings/{finding_id}/approve-and-publish` | 人工批准并发布 |
| `GET` | `/final-findings/{finding_id}/publication` | Finding 与 Attempt 状态 |
| `POST` | `/review-jobs/{job_id}/publish` | 批量发布 approved Findings |
| `POST` | `/review-jobs/{job_id}/retry-failed` | 重试 failed Findings |
| `POST` | `/review-jobs/{job_id}/request-changes` | 聚合提交 Request changes |
| `POST` | `/admin/final-finding-publications/recover` | 回收超时 publishing Attempt |

发布请求：

```json
{"language":"en"}
```

`language` 支持 `en`、`zh`、`ko`，默认 `en`。只有 approved Finding 可首次发布；failed Finding 只能通过显式 retry 再 Claim。每次 Claim 创建新 Attempt，成功写入 GitHub comment ID/URL，失败只写脱敏错误码。

发布前会校验实时 PR Head 与 Job Head 一致，并使用确定性 marker 检查已有 inline comment。`zh`/`ko` 翻译缺失时返回 409，不静默回退英文。Request changes 只处理 `changes_requested` Findings；自建 PR 返回 `event=COMMENT` 与 `fallback=self_authored_comment`。

GHES 身份来自 Workspace primary App Installation 或显式 Service Account。生产 client 支持 `env://NAME` 与 `file:///absolute/path` Secret reference、RS256 App JWT 和 Installation token；Secret 缺失、Repository/Installation 跨 GHES host 或 binding inactive 时返回 503/409，不会回退到公共 GitHub CLI 登录态。

## 21. Findings Remediation API

Base URL：`/api/agent-runner/v1`。仅 automation-created PR 的 Review Job 可启动 remediation。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/review-jobs/{job_id}/remediation` | 启动（或幂等返回）一条 remediation run，body 传 `required_checks` |
| `GET` | `/review-jobs/{job_id}/remediation` | 列出该 Job 的 remediation run |
| `GET` | `/remediation-runs/{run_id}` | 读取单条 run 的 canonical 状态 |
| `POST` | `/remediation-runs/claim` | Worker 认领 queued/过期 run，body 传 `worker_name` |
| `POST` | `/remediation-runs/{run_id}/heartbeat` | 续租，body 传 `worker_name` |
| `POST` | `/remediation-runs/{run_id}/complete` | 提交改动文件与摘要，header 传 `X-Worker-Name` |
| `POST` | `/remediation-runs/{run_id}/review` | 记录 remediation PR 的 Review Job，body 传 `review_job_id` |
| `POST` | `/remediation-runs/{run_id}/merge` | 校验 required checks 后合并 |

状态机：`queued → running → awaiting_review → {queued | awaiting_checks | blocked}`，终态为 `merged` 或 `failed`。最多两轮；第二轮仍有 actionable Finding 时进入 `blocked` 并写 `remediation.round_limit`。

eligibility 由服务端从 PR body 的 `<!-- nexa:remediation -->` marker 或 `nexa/remediation/**` 分支推导，不接受客户端传入的 `automation_created`。合并要求 PR 打开、未合并、Head 与 run 一致、body 带 marker，且每个 named check 都是 `success`；未确认合并会落 `failed`。

## 22. Audit Events API

Base URL：`/api/platform/v1/audit-events`。当前 API Key 作为 Bootstrap Owner；未来 Membership 授权不在此 change 内。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | cursor 分页查询，支持 Workspace、actor、action、target、security class、时间过滤 |
| `GET` | `/{event_id}` | 读取单条脱敏事件 |
| `POST` | `/exports` | 创建最多 5,000 行的 CSV 导出，返回 202 与 export metadata |
| `GET` | `/exports/{export_id}` | 读取导出状态、filters 与 row count |
| `GET` | `/exports/{export_id}/download` | 下载 CSV |
| `POST` | `/purge` | 通过 Retention role 执行有界批量清理 |

查询示例：

```http
GET /api/platform/v1/audit-events?action=settings.updated&security_class=standard&limit=100
X-API-Key: dev-key
```

事件固定按 `(created_at DESC, id DESC)` 排序；将 `next_cursor` 原样作为下一次请求的 `cursor`，并保持 filters 不变。非法 cursor/filter 返回 400 `application/problem+json`。

导出示例：

```http
POST /api/platform/v1/audit-events/exports
X-API-Key: dev-key
Content-Type: application/json

{"action":"finding.published","security_class":"security","limit":"5000"}
```

CSV 对公式单元格做前缀中和，响应和导出内容会递归删除 Secret 字段并掩码已知 token/private-key 值。导出内容只可通过 Owner 下载端点读取。

保留清理：

```http
POST /api/platform/v1/audit-events/purge
X-API-Key: dev-key
Content-Type: application/json

{"batch_size":"1000"}
```

standard 事件使用 `platform.audit.retention_days`（默认 90 天），security 事件默认 365 天；每类最多删除 `batch_size` 条。清理通过 `RETENTION_DATABASE_URL`，Runtime 不能 DELETE Audit Events。成功删除后写入 `audit.purged` 摘要；Retention DSN 缺失或不可用时返回 503，不回退到 Runtime DELETE。
