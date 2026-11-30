# Nexa Backend

> Python + FastAPI 后端，负责 GitHub PR 接入、Qoder/Codex Review、PostgreSQL 任务队列、人工审核状态机、Synthesis 与 GitHub 评论发布；SQLite 仅保留旧 Demo/offline 路径。

[返回项目首页](../README.md) · [开发代理约定](../AGENTS.md) · [运行手册](../docs/RUNBOOK.md)

## 后端解决什么问题

Nexa Backend 把一次 PR Review 拆成可追踪、可恢复、可人工控制的步骤：

1. GitHub App/GHES 或 API 提供 PR 元数据与 diff；
2. PostgreSQL Review Plan/Job/Task 原子快照执行配置；
3. 固定 Reviewer Pod Claim 一个 Task，拉取精确 PR Head；
4. Qoder/Codex 返回结构化 Findings，由强模型 Synthesis 汇总；
5. 人类审核 Final Findings；
6. 发布服务只发布 approved 内容；
7. GitHub Comment/Review ID 与 Attempt 回写 PostgreSQL。

```mermaid
flowchart LR
    GH[GitHub] --> API[FastAPI / GitHub App]
    API --> DB[(PostgreSQL ai_factory)]
    DB --> Reviewers[Two fixed Reviewer Pods]
    Reviewers --> Qoder[Qoder / Codex read-only]
    Qoder --> DB
    DB --> Synthesis[Strong-model Synthesis]
    Synthesis --> Human[Human Final Finding Review]
    Human --> Publisher[Publication Service]
    Publisher --> GH
```

## 技术栈

| 技术 | 用途 |
| --- | --- |
| Python 3.11+ | 运行语言 |
| FastAPI | REST API、依赖注入、OpenAPI |
| Pydantic 2 | 请求与 Review Schema 校验 |
| SQLite | 仅旧 Demo/offline 队列、幂等与轮询游标 |
| PostgreSQL 16 | canonical `ai_factory` 数据层 |
| SQLAlchemy 2 | PostgreSQL Core metadata |
| Alembic | advisory-locked、事务化 schema baseline |
| Uvicorn | ASGI 服务 |
| GitHub CLI | PR 轮询与 GitHub API |
| Git | 克隆仓库、拉取 PR Head、生成 diff |
| Qoder CLI | 只读代码 Review |
| Codex CLI | 可选强模型 Review/Synthesis，必须受信任 permission profile |

## 目录结构

```text
backend/
├── app/
│   ├── main.py                       FastAPI 入口与 lifespan
│   ├── api/router.py                 聚合业务模块路由
│   ├── core/
│   │   ├── config.py                 环境变量配置
│   │   └── security.py               API Key 鉴权
│   ├── db/
│   │   ├── schema.py                 PostgreSQL 三 schema Core metadata
│   │   ├── migrations.py            Alembic advisory lock
│   │   ├── verify.py                baseline drift/seed/privilege verifier
│   │   └── startup.py               Runtime migration-head guard
│   ├── modules/github_app/
│   │   ├── security.py              HMAC 与 stale-SHA
│   │   ├── service.py               GHES/Installation/Binding/webhook
│   │   └── router.py                GitHub App 管理 API 与 webhook
│   └── modules/
│       ├── agent_runner/
│       │   ├── router.py                 HTTP API
│       │   ├── models.py                 创建 Review 请求模型
│       │   ├── reviews.py                Finding / Review Schema
│       │   ├── review_schema.json        Qoder 输出 Schema
│       │   ├── db.py                     SQLite 表、迁移、事务、状态机
│       │   ├── worker.py                 两个 Review Worker 与状态监控
│       │   ├── tasks.py                  clone/fetch/diff/Qoder 调用
│       │   ├── qoder_path_guard.py       Qoder 工具路径约束
│       │   ├── polling.py                GitHub PR 轮询与限流退避
│       │   ├── github.py                 gh CLI 与评论/Review 发布
│       │   ├── model_profiles.py         Workspace Provider/model 配置
│       │   ├── model_profile_router.py   Model Profile HTTP API
│       │   ├── prompt_templates.py       Manifest、版本、变量与快照
│       │   ├── prompt_template_router.py Prompt Template HTTP API
│       │   ├── review_queue.py           Plan/Job/Task、Claim、Lease、重试
│       │   ├── review_queue_router.py    Review Queue HTTP API
│       │   ├── reviewer_runner.py       固定 Reviewer Pod 注册、Claim、心跳与退出
│       │   ├── review_repository.py     PR Head 精确 clone/fetch/checkout
│       │   ├── publisher_runner.py      stale publication recovery 长驻命令
│       │   ├── provider_execution.py     Credential/Prompt/Home/Heartbeat/适配器
│       │   ├── provider_execution_router.py Worker 执行 HTTP API
│       │   ├── synthesis_contracts.py     Synthesis 输入/输出与确定性校验
│       │   ├── synthesis_service.py       强模型聚合、修复、重试与回滚
│       │   ├── synthesis_router.py        Synthesis/Final Finding HTTP API
│       │   ├── final_findings.py          ETag、人工决策与 manual 来源链
│       │   ├── publication_contracts.py   marker、多语言渲染与发布错误
│       │   ├── final_finding_publication.py PostgreSQL 原子发布与 Request changes
│       │   ├── final_finding_publication_router.py 发布 HTTP API
│       │   ├── github_publication_adapter.py GHES App/PAT REST 发布适配器
│       │   ├── skill_bundles.py          Manifest、本地源验证、版本与快照
│       │   ├── skill_bundle_router.py    Skill Bundle HTTP API
│       │   └── publication.py            人工批准后的发布编排
│       ├── settings/
│           ├── definitions.py            Setting / Feature Flag Registry
│           ├── validation.py             类型与 Secret 校验
│           ├── service.py                 precedence、ETag、审计、快照
│           └── router.py                 /api/settings/v1
│       └── provider_credentials/
│           ├── crypto.py                  AES-256-GCM envelope 与 AAD
│           ├── kek.py                    本地 KEK 加载
│           ├── service.py                 创建、轮换、撤销、精确版本解析
│           ├── isolation.py               Temporary Provider Home
│           └── router.py                 metadata-only credential API
├── tests/                            自动化测试
├── alembic/                          PostgreSQL 迁移环境与 baseline
├── db/bootstrap_roles.sql            Migrator/Runtime/Retention bootstrap
├── requirements.txt                  运行时依赖
└── requirements-dev.txt              测试依赖
```

## 本地启动

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt

export API_KEY=dev-key
export DATABASE_URL='postgresql+psycopg://nexa_runtime:<password>@127.0.0.1:5432/ai_factory'
export WORKER_ENABLED=0
export GITHUB_POLL_ENABLED=0

(cd backend && uvicorn app.main:app --reload --port 8000)
```

- Swagger：`http://localhost:8000/docs`
- OpenAPI：`http://localhost:8000/openapi.json`
- 健康检查：`http://localhost:8000/healthz`

除 `/healthz` 和可选 Webhook 外，业务 API 都需要：

```http
X-API-Key: <API_KEY>
```

## 运行模式

| 模式 | Worker | Poller | 适用场景 |
| --- | --- | --- | --- |
| API 开发 | 关闭 | 关闭 | 调试接口、Swagger、前端联调 |
| 本地真实 Review | 开启 | 可关闭 | 手动创建 Job 并执行 Qoder |
| 完整本地流程 | 开启 | 开启 | 轮询真实 GitHub PR 并人工发布 |
| Kubernetes PostgreSQL | API 关闭旧 Worker/Poller | 独立 Reviewer/Publisher | Migration/API/双 Reviewer/Publisher |

启用真实 Provider 前需要分别认证：

```bash
gh auth login
qoder login
```

Qoder Desktop 登录态不能直接供独立 CLI 使用。容器环境推荐注入 `QODER_PERSONAL_ACCESS_TOKEN`。

## 核心设计

### 1. PostgreSQL canonical 数据层与旧 Demo

配置 `DATABASE_URL` 后，Review Queue、Provider Execution、Synthesis、Settings、Credentials 与 Publication 都使用 PostgreSQL 16 `ai_factory`。Claim 使用 `FOR UPDATE SKIP LOCKED`，Lease/Heartbeat/Reaper 管理超时，Publisher Attempt 保证恢复与幂等。Migrator/Runtime/Retention role 分离，Runtime 只读迁移版本，应用启动不执行 DDL。

未配置 `DATABASE_URL` 时才进入旧 SQLite Demo 路径。Kubernetes 不使用 SQLite PVC，也不在 API 进程内启动旧 Worker/Poller。

### 2. Worker 上限为 2

`WORKER_THREADS` 默认是 2，配置层强制限制在 1–2。`/admin/workers` 返回每个 Worker 的 `idle`、`busy`、`stopped` 状态和当前 Job；队列统计基于最近 100 条 Job。

### 3. Review 与发布分离

Qoder 完成后，Job 状态为 `completed`，findings 状态为 `pending`。只有人类明确批准后，发布服务才能 Claim 内容。

### 4. 发布语言与 Review 语言一致

Qoder 在 Review 时生成英文、简体中文和韩文内容。发布接口使用 `language=en|zh|ko` 选择对应文本，缺失翻译时明确失败，不静默混用语言。

### 5. 最小权限与凭据隔离

Qoder 只获得 `Read`、`Grep`、`Glob`，没有 Bash。GitHub/API 密钥不会进入 Qoder 环境，Qoder PAT 也不会进入 GitHub CLI 或 Git 环境。

### 6. Settings Registry

`/api/settings/v1` 提供代码定义的 Setting/Feature Flag、Global/Workspace/default precedence、ETag/If-Match、RFC 9457 错误、事务审计和 Review Job 配置快照。Settings 只使用 PostgreSQL Runtime DSN；未配置 `DATABASE_URL` 时返回 503，不回退到 SQLite 或环境变量。Global module master、Review 与 Synthesis gates 由 PostgreSQL API/Worker 直接强制执行，Job snapshot 保存 effective gate 元数据。

### 7. Provider Credentials

`/api/integrations/v1/provider-credentials` 提供每 User、每 Provider 的版本化 Secret metadata。Secret 通过 AES-256-GCM envelope 加密，KEK/DEK 分离，AAD 绑定身份与密钥元数据；创建/轮换需要 Provider validator，默认未配置时返回 503。响应和 Audit 不包含 Secret、ciphertext、nonce、DEK 或 KEK material。

### 8. Model Profiles

`/api/agent-runner/v1/workspaces/{workspace_id}/model-profiles` 管理 Workspace 的 Qoder/Codex Model Profile。参数仅允许 temperature、max_turns、reasoning_effort 和 read-only tool policy；每个 Workspace+Provider 只能有一个默认 Profile。Profile 不嵌入 Credential，快照仅包含 model_profile_id、Provider、model_id 和已验证参数。

### 9. Prompt Templates

`/api/agent-runner/v1/workspaces/{workspace_id}/prompt-templates` 管理 JSON Manifest、draft/published/archived 版本、typed variables、canonical checksum 和 ETag。发布新版本会自动归档旧版本；Task snapshot 只接受 published version，并包含 manifest、checksum、resolved variables 和 rendered-content hash。

### 10. Skill Bundles

`/api/agent-runner/v1/workspaces/{workspace_id}/skill-bundles` 管理本地受验证的 JSON Manifest。源必须位于 `NEXA_SKILL_BUNDLE_ROOT` 内，禁止符号链接、路径逃逸和缺失 entry；工具仅允许 Read/Grep/Glob，MCP 仅允许 Workspace 引用，Provider adaptation 使用封闭枚举。Job 创建时重新验证 exact version source tree，并快照有界 UTF-8 声明 entry 与逐项 checksum；后续源变化不影响 Task。

### 11. GitHub App Routing

`/api/integrations/v1/github` 管理一个 GHES Enterprise Instance、Internal App、Installation、Workspace binding、Service Account connection 和 Repository registration。Webhook 先验证 raw-body HMAC-SHA256，再按 delivery ID 去重、Workspace binding 路由和 PR timestamp 做 stale-SHA 保护。App private key、webhook Secret 和 PAT 只保存 Secret reference；真实 token/PAT 操作需要配置 GitHub client 与 Secret resolver。

### 12. Review Task Queue

`/api/agent-runner/v1` 提供 Review Plan、Job、Task、Worker 注册、Claim、Heartbeat、complete/fail、human retry 和 Reaper。Job 创建时原子快照 Model/Prompt/Skill/Credential 与 effective execution gates；Claim 使用 `FOR UPDATE SKIP LOCKED`，required-first FIFO，只选择当前 Review 开启的 Workspace，一个 Worker 同时只持有一个 Task。Lease 为 60 秒，过期按 transient failure 进入重试预算；永久失败或预算耗尽后进入人工 retry。

### 13. Provider Execution

`POST /api/agent-runner/v1/tasks/{task_id}/execute` 将已 Claim 的 running Task 收敛到一个执行模块：精确 Credential 版本解析、当前 Review Feature Gate 校验、Prompt 渲染、仓库路径/符号链接检查、Temporary Provider Home、原生 Skill 物化、Lease heartbeat、固定 Qoder/Codex adapter、结构化输出校验和原子 raw Finding 持久化。Skill 仅复制快照中声明 entry，自动 Skill 加入 Prompt 列表，旧/篡改快照在 Provider 启动前失败。Qoder 仅允许 Read/Grep/Glob；Codex 缺少受信任 permission profile 时返回 503。执行失败不会泄露 Secret、Prompt、Skill 内容或原始 stderr，也不会绕过人工 GitHub 发布审核。

### 14. Review Synthesis 与 Final Finding

强模型 Synthesis 前校验 Global module master 与 Workspace Synthesis Feature Flag；禁用时不创建 Run 或调用 Provider，manual Final Finding authoring 只要求 module master。控制台在 required Tasks 完成后构建不可变 Synthesis 输入：PR 元数据、完整 diff、Task/raw Finding、指纹冲突聚簇和固定 Head 的源码 excerpts。强模型按精确 Credential、Model Profile 与 published Prompt 执行，输出经过确定性跨引用校验，允许一次 repair 和三次 transient Provider attempts；Final Findings、source decisions、Run 与 Job 状态在同一事务提交。

失败后保留 raw Findings，并可由人工启用 manual Synthesis。Final Finding API 提供来源链、ETag 编辑、approved/rejected/request_changes 决策和 terminal 保护；任何状态都不会自动调用 GitHub，后续发布仍必须先人工批准。

### 15. PostgreSQL Final Finding 发布

`/api/agent-runner/v1` 的 PostgreSQL 发布路由只 Claim `approved` 或显式重试的 `failed` Final Findings，使用行锁、`publishing` 状态和 durable Attempt。GHES REST 适配器从 Workspace primary App Installation 或显式 Service Account 获取身份，固定校验 PR Head、path、line、side，并用 Finding ID + Head SHA + language marker 防止重复 inline comment。

发布支持英文、中文、韩文、单条 approve-and-publish、batch、retry-failed 和状态查询。Request changes 聚合 `changes_requested` Findings；自建 PR 自动回退为 `COMMENT` Review。生产 GHES client 支持 `env://` 与 `file://` Secret reference、RS256 App JWT 和 Installation token；缺失 Secret 或 Repository binding 时失败关闭，真实验收仍需有效 GHES App/PAT。

### 16. Kubernetes 工作负载

`reviewer_runner` 使用 Pod 名注册 Worker；空闲或执行关闭时发送 idle heartbeat，开启后每次最多 Claim 一个 Task，在临时目录准备精确 PR Head，再调用 Provider Execution。SIGTERM 后停止 Claim，当前 Provider 在 900 秒超时和 960 秒 termination grace 内收敛。`publisher_runner` 每 60 秒调用 stale Attempt recovery，不改变人工批准门禁。

`k8s/migration.yaml` 定义 Migration Job；`k8s/k8s.yaml` 使用同一镜像运行 API、两个 Reviewer 和 Publisher。Operator 必须先 apply 并等待 Migration Job Complete。init container 校验 Alembic head；所有 Pod 非 root、只读根文件系统、dropped capabilities、RuntimeDefault seccomp、无 ServiceAccount Token。本地 kind 已验证迁移、API health、两个 Worker 注册/心跳与 Publisher Running；真实 Provider/GHES 执行仍需有效凭据。

## 文档导航

| 文档 | 内容 |
| --- | --- |
| [架构与请求生命周期](docs/architecture.md) | 模块边界、线程模型、端到端时序、扩展方式 |
| [API 参考](docs/api.md) | 路由、鉴权、请求/响应、错误码、调用示例 |
| [SQLite Demo 与 PostgreSQL 数据模型](docs/data-model.md) | ER 图、表字段、迁移、Job/Finding 状态机 |
| [配置参考](docs/configuration.md) | 环境变量、默认值、本地与 Kubernetes 配置 |
| [安全模型](docs/security.md) | 信任边界、路径约束、符号链接、凭据隔离 |
| [测试指南](docs/testing.md) | 测试分层、运行命令、Fixture、变更覆盖要求 |

## 常用命令

```bash
# 后端测试
(cd backend && python -m pytest -q)

# PostgreSQL baseline（先配置 MIGRATOR_DATABASE_URL）
(cd backend && alembic upgrade head)
(cd backend && python -m app.db.verify --json)

# 启动 API
(cd backend && uvicorn app.main:app --reload --port 8000)

# 查看 Worker 与队列
curl http://localhost:8000/api/agent-runner/v1/admin/workers \
  -H "X-API-Key: $API_KEY"

# 手动轮询
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/poll \
  -H "X-API-Key: $API_KEY"
```

完整认证、Docker、Kubernetes 和故障排查说明见 [运行手册](../docs/RUNBOOK.md)。
