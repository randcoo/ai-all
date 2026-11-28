# Nexa

> 一个可扩展的智能助手平台。第一个业务模块 **Agent Runner** 通过 Qoder 审查 GitHub Pull Request，并由人类审核、批准和发布评论。

Nexa 把“自动 Review”拆成两个明确阶段：**Agent 负责提出结构化意见，人类负责决定是否发布**。它不自动修改代码、不自动合并 PR，也不会在未经批准时留下任何评论。

| 项目状态 | 技术形态 | Review 提供方 | 发布策略 |
| --- | --- | --- | --- |
| MVP，可本地端到端运行 | Python + React + SQLite | Qoder CLI | 人工批准后发布 |

## 界面预览

![Nexa Console](docs/images/console.png)

上图是 `?demo=1` 的无后端交互 Demo，包含 Review 队列、Worker 状态、三语 Findings、人工审核和发布操作。

## 核心能力

- **真实 GitHub 接入**：使用 GitHub CLI 轮询 open PR，支持 ETag/304、分页、Head SHA 去重和限流退避。
- **远程 Agent 执行**：Worker 拉取 PR Head，生成 diff，并调用 Qoder CLI 非交互 Review。
- **结构化 Findings**：统一使用 P0–P3 优先级、文件路径、行号、问题描述和修复建议。
- **多语言内容**：Findings 与发布评论支持 English、简体中文、한국어。
- **人工审核闭环**：支持编辑、批准、拒绝、单条 Approve + Publish 和 Request changes。
- **可控发布**：只有 `approved` finding 能发布 inline comment；自建 PR 的 Request changes 自动回退为 COMMENT Review。
- **轻量队列**：直接使用 SQLite WAL 和 `BEGIN IMMEDIATE`，最多两个 Worker，不引入 Redis、RQ 或其他消息队列。
- **运行可观测**：后台展示 Worker 在线数量、idle/busy、当前 Job 与队列统计。

## 系统架构

```mermaid
flowchart LR
    GH[GitHub Pull Requests] -->|gh api polling| API[FastAPI API]
    API -->|jobs / findings / poll state| DB[(SQLite WAL)]
    DB -->|claim job| W1[Review Worker 1]
    DB -->|claim job| W2[Review Worker 2]
    W1 --> Git[git clone / fetch]
    W2 --> Git
    Git --> Qoder[Qoder CLI]
    Qoder -->|structured JSON + zh/ko| DB
    UI[React Console] -->|X-API-Key| API
    API -->|human decision| DB
    DB -->|approved findings| Pub[Publication Service]
    Pub -->|gh api| GH
    API -->|REQUEST_CHANGES or COMMENT| GH
```

设计目标是“单进程、单数据库、单副本”的模块化单体：

- API、轮询器、Worker 和发布服务运行在同一个 FastAPI 进程中。
- SQLite 同时保存任务队列、Review 结果、审核状态和轮询游标。
- Kubernetes 只运行一个副本，并使用 `Recreate` 策略避免多 Pod 同时写 SQLite。
- 未来模块可以在 `backend/app/modules/` 和 `frontend/src/modules/` 下独立扩展。

## 技术栈

| 层 | 技术 | 用途 |
| --- | --- | --- |
| 后端 API | Python 3.11+、FastAPI、Pydantic | REST API、Schema 校验、OpenAPI |
| 任务与存储 | SQLite、WAL、`BEGIN IMMEDIATE` | 持久化队列、幂等和状态机 |
| Agent 执行 | Qoder CLI 1.1.100、Git | 拉取 PR、读取 diff、生成结构化 Review |
| GitHub 接入 | GitHub CLI、GitHub REST API | 轮询 PR、发布 inline comment 和 Review |
| 前端 | React 18、TypeScript、Vite | 管理 Console 与交互 Demo |
| 前端测试 | Vitest、Testing Library、Playwright | 单测、组件测试、浏览器流程 |
| 部署 | Docker、Kubernetes、PVC | 单副本容器化部署 |

## 项目结构

```text
nexa/
├── backend/
│   ├── app/
│   │   ├── api/                 聚合业务模块路由
│   │   ├── core/                配置与 API Key 鉴权
│   │   ├── modules/
│   │   │   └── agent_runner/    PR Review 模块
│   │   └── main.py              应用入口与生命周期
│   ├── tests/                   后端测试
│   └── requirements*.txt        Python 依赖
├── frontend/
│   ├── src/
│   │   ├── app/                 平台 Shell、登录、Demo 切换
│   │   ├── shared/              通用组件与 API 客户端
│   │   └── modules/agent-runner/ Review 页面、类型、三语文案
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
npm run dev
```

前端默认把 `/api` 代理到 `127.0.0.1:8000`。在 Console 中输入与后端一致的 `API_KEY` 即可访问真实 API。

### 3. 启用真实 Qoder Review

先准备两个独立登录态：

```bash
gh auth login
qoder login
```

Qoder Desktop 的登录态不能直接供独立 CLI 使用。容器部署推荐注入 `QODER_PERSONAL_ACCESS_TOKEN`，本地开发也可以使用 `qoder login` 生成的配置目录。

```bash
export GITHUB_TOKEN="$(gh auth token)"
export QODER_CONFIG_DIR="$HOME/.qoder"
export WORKER_ENABLED=1
export GITHUB_POLL_ENABLED=1
export GITHUB_POLL_REPOSITORIES="owner/repository"
export GITHUB_POLL_INTERVAL_SECONDS=300
export SQLITE_PATH="./data/nexa.db"
```

然后重新启动后端。Worker 会自动领取队列任务，但 Review 结果只会保存为 `pending`，必须由人类审核后才能发布。

## 开发规范

### 必须遵守的架构约束

1. **不引入外部队列**：继续使用 SQLite，不增加 Redis、RQ、RabbitMQ 等依赖。
2. **最多两个 Review Worker**：通过 `WORKER_THREADS` 配置，服务端限制上限为 2。
3. **人工发布门禁不可绕过**：任何自动任务都只能生成 findings，不能直接发布评论。
4. **单实例部署**：Kubernetes 保持 `replicas: 1`、`Recreate` 和 SQLite PVC。
5. **Qoder 只读**：只允许 `Read`、`Grep`、`Glob`，不提供 Bash，也不允许修改仓库。
6. **凭据隔离**：GitHub Token、Qoder PAT、API Key 和 Webhook Secret 不串用到其他子进程。
7. **结构化输出**：新增 Review 字段时同步更新 Pydantic、JSON Schema、SQLite、前端类型和测试。

### 代码风格

- Python：使用类型注解、Pydantic 模型和清晰的模块边界；数据库迁移集中在 `init_db()`。
- TypeScript：保持严格类型检查；API 调用统一通过 `AgentRunnerApi`，Demo 与 Live 行为一致。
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
docker build -t nexa:qoder-poll .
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
