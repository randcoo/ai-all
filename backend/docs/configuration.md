# 后端配置参考

[返回后端总览](../README.md) · [运行手册](../../docs/RUNBOOK.md) · [安全模型](security.md)

## 1. 配置加载方式

后端通过环境变量读取配置，不会自动加载 `.env` 文件。本地开发可以手动导出，容器或 Kubernetes 通过环境变量/Secret 注入。

```mermaid
flowchart LR
    Env[Environment Variables] --> Config[core/config.py]
    Example[.env.example] --> Docs[人工参考]
    Config --> API[FastAPI / CORS / Public URL]
    Config --> DB[SQLite Demo / PostgreSQL Baseline]
    Config --> Worker[Worker Count / Timeout]
    Config --> Poller[GitHub Polling]
    Config --> Qoder[Qoder CLI]
    Secret[Kubernetes Secret] --> Env
```

不要把真实 Token 写进 `.env.example`、Kubernetes 示例或命令行历史。

## 2. 核心配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_NAME` | `Nexa` | 应用名称 |
| `API_KEY` | 空，启动时必需 | 管理 API 鉴权 Key |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | 创建 Job 返回的 status URL 前缀 |
| `SQLITE_PATH` | `./data/nexa.db` | 仅旧 Demo/offline 运行时使用；配置 `DATABASE_URL` 后不访问 SQLite |
| `DATABASE_URL` | 空 | PostgreSQL Runtime DSN；PostgreSQL 模式必需 |
| `MIGRATOR_DATABASE_URL` | 空 | Alembic Migrator DSN，只注入 Migration Job |
| `RETENTION_DATABASE_URL` | 空 | Audit Retention DSN |
| `BOOTSTRAP_USER_ID` | 空 | Provider Credential API 的受信任 User 身份；不接受客户端传入 |
| `NEXA_KEK_FILE` | 空 | 生产本地 KEK 的只读文件路径，必须 32 字节且权限不宽于 0600 |
| `NEXA_KEK_HEX` | 空 | 仅用于本地测试的 32 字节 KEK hex |
| `NEXA_KEK_REF` | `local` | KEK Registry 引用 |
| `NEXA_KEK_VERSION` | `1` | KEK Registry 版本 |
| `WORK_ROOT` | `/tmp/nexa` | clone/fetch 临时目录；Provider Execution 的仓库必须解析在该目录内 |
| `COMMAND_TIMEOUT_SECONDS` | `900` | Git/Qoder/Codex 子进程超时 |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 允许的前端 Origin，逗号分隔 |

`API_KEY` 为空时应用启动失败。生产环境应使用足够长的随机值，并通过 Secret 注入。

### 2.1 Execution Feature Gates

- Global Setting `platform.feature.agent_runner.enabled` 是模块 master，默认 `false`。
- Workspace Feature Flag `agent_runner.review.enabled` 控制 Review Job 创建、Task Claim 与 Provider 执行，默认 `false`。
- Workspace Feature Flag `agent_runner.synthesis.enabled` 控制强模型 Synthesis，默认 `false`；manual Final Finding authoring 只受 module master 控制。

这些值通过 PostgreSQL Settings API 配置，API 与 Worker 会直接强制执行，不是仅前端显隐。必须先启用 module master，再启用 Review/Synthesis；读取已有 Job、Finding、Audit 与 Publisher stale recovery 在执行关闭时仍可用。Flag/Settings 存储不可用时执行 fail closed，不使用环境变量或默认值回退。

## 3. GitHub 配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `GITHUB_TOKEN` | 空 | 仅 `github.com` 公共仓库的 Git/CLI 凭据；不发送到 GHES |
| `NEXA_GITHUB_GIT_ALLOWED_HOSTS` | 空 | GHES Git clone 的 Operator allowlist，逗号分隔；内部 GHES 必须显式加入 |
| `GITHUB_WEBHOOK_SECRET` | 空 | 可选 Webhook HMAC Secret |
| `GITHUB_POLL_ENABLED` | `0` | 只有值为 `1` 时启动 Poller |
| `GITHUB_POLL_REPOSITORIES` | 空 | 逗号分隔的 `owner/repo` |
| `GITHUB_POLL_INTERVAL_SECONDS` | `300` | 正常轮询间隔，最小 30 秒 |
| `GITHUB_POLL_BACKOFF_SECONDS` | `900` | 无明确 reset 时的退避，最小 60 秒 |

Poller 使用 REST core API，不使用额度较低的 Search API。手动 `/admin/poll` 与后台 Poller 共用限流和幂等逻辑。

### 3.1 GHES 发布 Secret reference

GitHub App private key、webhook Secret 和 Service Account PAT 只保存 reference。生产 resolver 支持：

- `env://NAME`：从进程环境变量读取，值不得写入仓库或文档；
- `file:///absolute/path`：读取绝对路径文件，建议权限不宽于 `0600`；
- `k8s://` 与 `secret://`：保留给集群 Secret resolver 扩展，当前生产 resolver 返回 503，不会静默跳过。

GitHub App client 使用 private key 生成 RS256 JWT，再向 `https://{GHES_HOST}/api/v3/app/installations/{id}/access_tokens` 获取 Installation token。Repository 与 Installation 必须属于同一 Enterprise，Workspace binding 必须 active primary。

## 4. Qoder 配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `QODER_COMMAND` | `qoder` | Qoder CLI 可执行文件 |
| `QODER_CONFIG_DIR` | `/data/qoder` | Qoder 配置目录 |
| `QODER_MODEL` | 空 | 可选模型名称或 ID |
| `QODER_MAX_TURNS` | `20` | 单次 Review 最大轮数，最小 1 |
| `QODER_PERSONAL_ACCESS_TOKEN` | 空 | 容器部署推荐认证方式 |

本地使用 `qoder login` 时，将 `QODER_CONFIG_DIR` 指向登录配置目录。Qoder Desktop 登录态不能直接供独立 CLI 使用。

### 4.1 Codex Provider Execution

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CODEX_COMMAND` | `codex` | Codex CLI 可执行文件 |
| `CODEX_PERMISSION_PROFILE_PATH` | 空 | Operator 管理的只读 permission profile；为空时 Codex Task 返回 503 |

Profile 会复制到每次执行的 Temporary `CODEX_HOME/nexa-review.config.toml`，并限制为 repository-only read、禁用命令网络、`approval_policy="never"`。不要把 profile 放在被 Review 的仓库内，也不要接受 PR 内容提供的路径或配置。Codex Secret 来自 Provider Credential API，不使用浏览器登录态。

## 5. Worker 配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WORKER_ENABLED` | `1` | 只有值为 `1` 时启动 Worker |
| `WORKER_THREADS` | `2` | Review 并发数，服务端限制为 1–2 |

关闭 Worker 后 API 和 Poller 仍可运行，Job 会保持 queued。Worker 状态可通过 `/admin/workers` 查看。

## 6. PostgreSQL baseline

PostgreSQL 16 的 `ai_factory` 是 canonical 数据层。greenfield baseline 不导入 SQLite 数据；Settings、Review Queue、Synthesis 与 Publication 都要求 Runtime storage 可用，不提供本地持久化回退。

```bash
export NEXA_MIGRATOR_PASSWORD='<local-only-password>'
export NEXA_RUNTIME_PASSWORD='<local-only-password>'
export NEXA_AUDIT_RETENTION_PASSWORD='<local-only-password>'
psql "$POSTGRES_ADMIN_URL" -v ON_ERROR_STOP=1 -f backend/db/bootstrap_roles.sql

export MIGRATOR_DATABASE_URL='postgresql+psycopg://nexa_migrator:<password>@127.0.0.1:5432/ai_factory'
(cd backend && alembic upgrade head)
(cd backend && python -m app.db.verify --json)
```

- `nexa_migrator`：拥有 schema 并执行 DDL、种子和 grants。
- `nexa_runtime`：只有业务表 DML，不能执行 DDL。
- `nexa_audit_retention`：只能读取和删除 `platform.audit_events`，不能修改业务表或 Audit 内容；
- `RETENTION_DATABASE_URL`：仅注入执行 Audit purge 的 API/Job；未配置时查询和导出仍可用，purge 返回 503；
- Alembic 使用 `public.alembic_version` 和事务级 advisory lock。
- 正常应用启动不执行 DDL；baseline 通过 roll-forward 恢复。

## 7. 本地开发示例

```bash
export API_KEY=dev-key
export DATABASE_URL='postgresql+psycopg://nexa_runtime:<password>@127.0.0.1:5432/ai_factory'
export WORK_ROOT=/tmp/nexa
export WORKER_ENABLED=0
export GITHUB_POLL_ENABLED=0
export CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

真实 Review：

```bash
export GITHUB_TOKEN="$(gh auth token)"
export QODER_CONFIG_DIR="$HOME/.qoder"
export WORKER_ENABLED=1
export GITHUB_POLL_ENABLED=1
export GITHUB_POLL_REPOSITORIES="randcoo/ai-factory"
```

## 8. Kubernetes 配置

`k8s/k8s.yaml` 定义 Migration Job、API、两个 Reviewer 与 Publisher。`k8s/secret.example.yaml` 包含：

- `runtime-dsn`、`migrator-dsn`、`retention-dsn`
- `api-key`、`kek-hex`、`bootstrap-user-id`
- 可选 `github-token`

Migration Job 的 `k8s/migration.yaml` 必须单独 apply 并等待 Complete 后再 apply `k8s/k8s.yaml`；Deployment init container 仍校验迁移 head。Migration Job 只接收 Migrator DSN；API/Reviewer/Publisher 只接收 Runtime DSN。三者的 init container 通过 `python -m app.db.startup` 校验迁移 head，Runtime 对 `public.alembic_version` 只有 SELECT 权限。PostgreSQL 启动路径不初始化 SQLite，也不启动旧进程内 Worker/Poller。

GHES clone 要求 Repository 的 `github_app` Installation 与 Workspace primary active binding、Enterprise 完全匹配，并且 host 出现在 `NEXA_GITHUB_GIT_ALLOWED_HOSTS`。`github.com` 公共仓库可显式使用 `GITHUB_TOKEN`，该 Token 不会发送到 GHES。

Reviewer 默认 `REVIEWER_EXECUTION_ENABLED=0`，用于注册和心跳验收。开启真实执行前需配置 Provider Credential、GHES App/公共仓库 Token 和可信 Codex profile；基础设施健康不代表真实 Provider/GHES 已验收。部署命令见 [运行手册](../../docs/RUNBOOK.md#5-kubernetes)。

## 9. 配置检查清单

- `API_KEY` 已设置且不是示例值；
- `DATABASE_URL` 指向 PostgreSQL Runtime role；Settings API 需要该变量，Demo 使用显式内存 adapter；
- Provider Credential API 还需要 `BOOTSTRAP_USER_ID` 和可用 KEK；缺失时返回 503；
- `MIGRATOR_DATABASE_URL` 只用于 Migration Job，不注入 API/Reviewer；
- `RETENTION_DATABASE_URL` 只用于 Audit purge，不注入普通 Reviewer；
- `NEXA_SKILL_BUNDLE_ROOT` 可写且不在被 Review 的仓库内；Git source 默认只允许公网 HTTPS/SSH，私有 GHES host 必须显式加入 `NEXA_SKILL_GIT_ALLOWED_HOSTS`；
- PostgreSQL Runtime 无 DDL，Retention 只能删除 Audit Events；
- `WORK_ROOT` 可写且不在仓库内；
- Worker 数量不超过 2；
- Poller 仓库格式为 `owner/repo`；
- Qoder 已独立登录或注入 PAT；
- GitHub Token 有仓库读取与 PR 评论写入权限；
- CORS Origin 与实际前端地址一致；
- 日志和错误响应中没有凭据。
