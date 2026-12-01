# Nexa

> 一个可扩展的智能助手平台。第一个业务模块 **Agent Runner** 通过 Qoder 审查 GitHub Pull Request，并由人类审核、批准和发布评论。

Nexa 把“自动 Review”拆成两个明确阶段：**Agent 负责提出结构化意见，人类负责决定是否发布**。它不会在未经批准时留下任何评论。唯一会修改代码的路径是 Findings Remediation：只对 Nexa 自己打开的 PR 生效，最多两轮，且必须所有命名 check 通过后才可合并。

| 项目状态 | 技术形态 | Review 提供方 | 发布策略 |
| --- | --- | --- | --- |
| 平台开发中，PostgreSQL 基础设施可本地验收 | Python + React + PostgreSQL | Qoder CLI / Codex CLI | 人工批准后发布 |

## 界面预览

![Nexa Console](docs/images/console.png)

上图是 `?demo=1` 的无后端交互 Demo，包含 Review 队列、Worker 状态、三语 Findings、人工审核和发布操作。

## 核心能力

- **真实 GitHub 接入**：使用 GitHub CLI 轮询 open PR，支持 ETag/304、分页、Head SHA 去重和限流退避。
- **远程 Agent 执行**：Worker 拉取 PR Head，生成 diff，并调用 Qoder CLI 非交互 Review。
- **结构化 Findings**：统一使用 P0–P3 优先级、文件路径、行号、问题描述和修复建议。
- **版本化 Prompt 与 Skill**：Job 创建时快照 published Prompt 和有界 Skill entry；Reviewer 在 Temporary Provider Home 物化 Qoder/Codex 原生 Skill，不执行脚本或读取可变 live source。
- **多语言内容**：Findings 与发布评论支持 English、简体中文、한국어。
- **人工审核闭环**：支持编辑、批准、拒绝、单条 Approve + Publish 和 Request changes。
- **可控发布**：只有 `approved` finding 能发布 inline comment；自建 PR 的 Request changes 自动回退为 COMMENT Review。
- **Findings Remediation**：仅 automation-created PR 可启动；把 actionable Final Findings 变成 `nexa/remediation/**` 分支和带 marker 的 PR，最多两轮，required checks 全绿后才合并。
- **可扩展队列**：使用 PostgreSQL `FOR UPDATE SKIP LOCKED`、Lease/Heartbeat/Reaper，固定两个 Reviewer Pod，不引入 Redis、RQ 或其他消息队列。
- **运行可观测**：后台展示 Worker 在线数量、idle/busy、当前 Job 与队列统计。

## 系统架构

```mermaid
flowchart LR
    GH[GitHub Pull Requests] -->|Webhook / API| API[FastAPI API]
    API -->|plans / jobs / tasks| DB[(PostgreSQL ai_factory)]
    DB -->|claim one Task| R1[Reviewer Pod 1]
    DB -->|claim one Task| R2[Reviewer Pod 2]
    R1 --> Git[git clone / fetch PR Head]
    R2 --> Git
    Git --> Qoder[Qoder / Codex read-only]
    Qoder -->|structured findings| DB
    UI[React Console] -->|X-API-Key| API
    DB -->|human approval| Pub[Publication Service]
    Pub -->|GHES App / PAT| GH
```

设计目标是“模块化单体控制面 + PostgreSQL 共享数据层”：

- API、Settings、Review Queue、Synthesis 与 Publication 按业务模块组织；PostgreSQL Runtime 启动不执行 DDL，Migrator 由独立 Job 执行。
- PostgreSQL 16 的 `ai_factory` 是 canonical 数据层，保存任务队列、Review 结果、审核状态、Settings 与审计事件；SQLite 仅保留为未配置 `DATABASE_URL` 时的旧 Demo 路径。
- Kubernetes 清单定义 Migration Job、API、两个固定 Reviewer 与 Publisher；真实 Provider/GHES 验收仍需有效凭据和可信 Codex profile。
- 未来模块可以在 `backend/app/modules/` 和 `frontend/src/modules/` 下独立扩展。

## 技术栈

| 层 | 技术 | 用途 |
| --- | --- | --- |
| 后端 API | Python 3.11+、FastAPI、Pydantic | REST API、Schema 校验、OpenAPI |
| 任务与存储 | PostgreSQL 16、SQLAlchemy 2、Alembic | 队列、Lease、幂等、状态机、Settings 与审计 |
| Agent 执行 | Qoder CLI、Codex CLI、Git | 只读拉取 PR、读取 diff、生成结构化 Review |
| GitHub 接入 | GitHub App/GHES、GitHub CLI、REST API | 路由、轮询补充、inline comment 与 Review |
| 前端 | React 18、TypeScript、Vite | Agent Runner、全局 Settings 与交互 Demo |
| 前端测试 | Vitest、Testing Library、Playwright | 单测、组件测试、浏览器流程 |
| 部署 | Docker、Kubernetes、PostgreSQL | 容器化与固定 Reviewer/Publisher Pod 目标拓扑 |

## 项目结构

```text
nexa/
├── backend/
│   ├── app/
│   │   ├── api/                 聚合业务模块路由
│   │   ├── core/                配置与 API Key 鉴权
│   │   ├── modules/
│   │   │   ├── agent_runner/     Review Queue、Provider、Synthesis、Publication
│   │   │   ├── settings/         Settings Registry 与 Feature Flags
│   │   │   ├── provider_credentials/
│   │   │   ├── github_app/
│   │   │   └── ...
│   │   └── main.py              应用入口与生命周期
│   ├── tests/                   后端测试
│   └── requirements*.txt        Python 依赖
├── frontend/
│   ├── src/
│   │   ├── app/                 平台 Shell、登录、Demo 切换
│   │   ├── shared/              通用组件与 API 客户端
│   │   └── modules/
│   │       ├── agent-runner/     Review 页面、类型、三语文案
│   │       └── settings/         全局 Settings Console
│   ├── tests/                   前端单元与组件测试
│   └── e2e/                     Playwright 测试
├── docs/                        架构、PRD、运行手册与截图
├── k8s/                         Kubernetes Deployment 与 Secret 示例
├── Dockerfile                   前后端一体化镜像
└── .env.example                 环境变量示例
```

## 快速开始

### 1. 运行无后端 Demo

适合先体验完整界面，不需要 GitHub Token、Qoder 登录或数据库。

```bash
cd frontend
npm ci
npm run dev
```

打开：

```text
http://localhost:5173/?demo=1
```

Demo 数据只保存在浏览器内存中，不会调用真实 GitHub 或后端 API。

### 2. 本地启动后端

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt

export API_KEY=dev-key
export DATABASE_URL='postgresql+psycopg://nexa_runtime:<password>@127.0.0.1:5432/ai_factory'
export WORKER_ENABLED=0
export GITHUB_POLL_ENABLED=0

cd backend
uvicorn app.main:app --reload --port 8000
```

访问：

- Swagger：`http://localhost:8000/docs`
- OpenAPI：`http://localhost:8000/openapi.json`
- Console：`http://localhost:8000/console`

另一个终端启动前端：

```bash
cd frontend
npm ci
export VITE_API_PROXY_TARGET=http://127.0.0.1:8000
export VITE_WORKSPACE_ID='<existing-workspace-uuid>'
npm run dev
```

前端默认把 `/api` 代理到 `127.0.0.1:8000`。在 Console 中输入与后端一致的 `API_KEY` 即可访问真实 API。

PostgreSQL 必须先由 Migrator 执行 `cd backend && DATABASE_URL='postgresql+psycopg://nexa_migrator:<password>@127.0.0.1:5432/ai_factory' alembic upgrade head`，Runtime 不会自动建表。Live Agent Runner 只展示 `VITE_WORKSPACE_ID` 对应 Workspace 的已有 Review Jobs，通过 API、GitHub 轮询或 Webhook 创建；没有 Job 时显示空状态，不回退到 SQLite 或 Demo 数据。编辑、批准、拒绝和发布都使用 canonical PostgreSQL Final Finding API；PATCH/Decision 携带当前 ETag，冲突时保留草稿并刷新最新版本。真实 Provider/GHES 执行与发布仍需单独配置有效凭据，本地 Console 验收不代表真实 GitHub 闭环。

### 3. 使用全局 Settings Console

打开 `http://localhost:5173/#/settings`（生产静态控制台为 `http://localhost:8000/console#/settings`），在平台侧栏进入 **Settings**。Console 从 Registry 加载代码定义的 Setting 与 Feature Flag，支持 Global/Workspace 编辑、ETag 冲突恢复、override 删除、变更理由和配置快照。

- `VITE_WORKSPACE_ID` 必须指向 PostgreSQL 中已存在的 Workspace；当前单 Workspace 选择器只显示该上下文。
- `platform.ui.menu.agent_runner.visible` 控制 Agent Runner 菜单；`platform.feature.agent_runner.enabled` 控制模块 master；`agent_runner.review.enabled` 控制 Review 执行；`agent_runner.synthesis.enabled` 控制强模型 Synthesis。PostgreSQL API/Worker 会直接强制执行，不仅依赖前端显隐。
- Secret 材料不会进入通用 Setting 编辑器，请使用 Provider Credentials/GitHub App 专用 API。
- Settings API 不可用时显示 503/Retry，不会回退到 SQLite、环境变量或浏览器持久化。

### 4. 启用真实 Qoder Review

PostgreSQL 路径通过 Provider Credentials API 获取版本化 Qoder PAT，并在 Temporary Provider Home 中注入 `QODER_PERSONAL_ACCESS_TOKEN`；不读取 Qoder Desktop/浏览器登录态。创建 active Credential 前需要接入真实 Provider validator，当前未配置时 API 会明确返回 503。开始前还必须在 Settings 中启用 Global module master 与 Workspace Review Flag，否则 Job 创建/Claim/Provider 执行会直接返回 403。

准备好 Credential、Model/Worker Profile、Review Plan 和 GitHub 访问后，在单独终端启动 Reviewer：

```bash
export DATABASE_URL='postgresql+psycopg://nexa_runtime:<password>@127.0.0.1:5432/ai_factory'
export NEXA_KEK_HEX='<64-hex-characters>'
export GITHUB_TOKEN="$(gh auth token)"  # 仅 github.com 公共仓库；GHES 使用 App Installation
export REVIEWER_EXECUTION_ENABLED=1
export WORK_ROOT=/tmp/nexa
(cd backend && python -m app.modules.agent_runner.reviewer_runner)
```

Reviewer 每次最多领取一个 Task，结果保存为 raw Findings，再进入 Synthesis 与人工 Final Finding 审核；不会自动发布 GitHub 评论。未配置 `DATABASE_URL` 的旧 SQLite Demo 才使用 `WORKER_ENABLED=1` 和 `qoder login`。

## 开发规范

### 必须遵守的架构约束

1. **不引入外部队列**：使用 PostgreSQL `FOR UPDATE SKIP LOCKED`、Lease/Heartbeat/Reaper，不增加 Redis、RQ、RabbitMQ。
2. **固定 Reviewer 容量**：Kubernetes 使用两个固定 Reviewer Pod，每个 Pod 同时最多Claim一个 Task；旧 SQLite Demo 的进程内并发限制为 1–2。
3. **人工发布门禁不可绕过**：任何自动任务只能生成 Findings，只有人工批准后才能发布。
4. **PostgreSQL 角色分离**：Migrator 执行 DDL，Runtime 只执行业务 DML，Retention 只能删除 Audit Events；正常启动不执行 DDL。
5. **Qoder/Codex 只读**：Provider 只能读取被 Review 的仓库，不能修改文件或执行任意命令。
6. **凭据隔离**：Provider Credentials 按用户版本化并以 AES-256-GCM envelope 加密，Generic Settings 不保存 Secret。
7. **结构化输出**：新增 Review 字段时同步更新 Pydantic、JSON Schema、PostgreSQL migration、前端类型和测试。

### 代码风格

- Python：使用类型注解、Pydantic 模型和清晰的模块边界；数据库迁移集中在 `backend/alembic/versions/`。
- TypeScript：保持严格类型检查；API 调用通过各模块 client（如 `AgentRunnerApi`、`SettingsApi`），Demo 与 Live 行为一致。
- 测试：后端放在 `backend/tests/`，前端放在 `frontend/tests/` 和 `frontend/e2e/`。
- 文档：命令必须可执行，链接使用相对路径，复杂流程优先使用 Mermaid 图。
- 提交：建议使用 Conventional Commits，例如 `feat:`、`fix:`、`docs:`、`test:`。

更完整的代理开发约定见 [AGENTS.md](AGENTS.md)。

## 测试

```bash
# 后端
source .venv/bin/activate
(cd backend && python -m pytest -q)

# 前端
(cd frontend && npm test)
(cd frontend && npm run build)

# 浏览器端到端测试
(cd frontend && npx playwright install chromium)
(cd frontend && npm run test:e2e)
```

如果本机已有 Chromium，可以指定可执行文件：

```bash
CHROMIUM_PATH=/usr/bin/chromium npm run test:e2e
```

当前已验证：后端 106 项测试、前端 10 项测试、Playwright 1 项浏览器流程，以及前端类型检查和生产构建。

## Docker 与 Kubernetes

```bash
docker build --build-arg VITE_WORKSPACE_ID='<existing-workspace-uuid>' -t nexa:qoder-poll .
```

镜像包含 FastAPI、React 静态资源、Qoder CLI、GitHub CLI 和 Git，默认以非 Root 用户运行。

Kubernetes 部署需要：

- 单副本与 `Recreate` 策略；
- `ReadWriteOnce` SQLite PVC；
- `api-key`、`github-token`、`qoder-token` 三个 Secret；
- 集群可访问的镜像仓库或本地镜像加载。

完整命令与配置说明见 [运行手册](docs/RUNBOOK.md)。

## API 一览

所有业务 API 使用统一前缀 `/api/agent-runner/v1`，除可选 Webhook 外都需要 `X-API-Key`。

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `POST` | `/reviews` | 创建 Review Job |
| `GET` | `/admin/jobs` | 查看 Review 列表与统计 |
| `GET` | `/admin/jobs/{job_id}` | 查看 Job 与 findings |
| `GET` | `/admin/workers` | 查看 Worker 与队列状态 |
| `POST` | `/admin/findings/{finding_id}/decision` | 批准、拒绝或要求修改 |
| `POST` | `/admin/findings/{finding_id}/publish` | 批准并发布单条 finding |
| `POST` | `/admin/jobs/{job_id}/publish` | 批量发布 approved findings |
| `POST` | `/admin/jobs/{job_id}/request-changes` | 提交 Request changes Review |
| `POST` | `/admin/poll` | 手动触发 GitHub 轮询 |

## 文档导航

| 文档 | 适合读者 | 内容 |
| --- | --- | --- |
| [后端文档](backend/README.md) | 后端开发者 | 模块、API、SQLite、Worker、Qoder/GitHub 集成 |
| [AGENTS.md](AGENTS.md) | 人类与 AI 开发代理 | 目录约定、命令、安全约束、完成标准 |
| [系统架构](docs/ARCHITECTURE.md) | 架构评审者 | 模块化单体与部署拓扑 |
| [产品需求](docs/PRD.md) | 产品与研发 | 闭环状态机、Schema、验收标准 |
| [运行手册](docs/RUNBOOK.md) | 运维与开发者 | 本地开发、认证、Docker、K8s、排障 |
| [自我辩论](docs/SELF_DEBATE.md) | 设计评审者 | 关键技术取舍与结论 |

## 路线图

Nexa 的模块边界为未来扩展预留了空间：

- `works-bot`：内部工作流与协作机器人；
- `message-platform`：消息平台接入；
- `graphify`：知识图谱与关系分析；
- 更多 Review Provider 与组织级权限体系。

当前项目处于 MVP 阶段，尚未声明开源许可证；对外发布前需要补充许可证、贡献指南和真实生产凭据管理流程。
