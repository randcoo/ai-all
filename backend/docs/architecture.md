# 后端架构与请求生命周期

[返回后端总览](../README.md) · [API 参考](api.md) · [数据模型](data-model.md)

## 1. 架构风格

Nexa Backend 使用**模块化单体**：所有模块共享一个 FastAPI 进程和 SQLite 数据库，但业务代码按模块边界组织。

这样做的原因：

- MVP 不需要微服务、服务发现或分布式事务；
- SQLite 可以直接承担可靠队列；
- 单进程部署更容易控制 Qoder/GitHub 子进程和凭据；
- 未来新模块仍可独立扩展。

```mermaid
flowchart TB
    subgraph Process[Single FastAPI Process]
        API[HTTP Router]
        Poller[GitHub Poller Thread]
        W1[Review Worker 1]
        W2[Review Worker 2]
        Publisher[Publication Service]
    end
    API --> DB[(SQLite WAL)]
    Poller --> DB
    W1 --> DB
    W2 --> DB
    Publisher --> DB
    Poller --> GH[GitHub CLI / API]
    W1 --> Qoder[Qoder CLI]
    W2 --> Qoder
    Publisher --> GH
```

## 2. 模块职责

| 文件 | 职责 | 不应该负责 |
| --- | --- | --- |
| `main.py` | 创建应用、启动/停止 Worker 与 Poller、挂载静态文件 | 业务状态流转 |
| `api/router.py` | 聚合模块路由 | 直接写 SQL |
| `core/config.py` | 读取环境变量并限制配置范围 | 子进程调用 |
| `core/security.py` | API Key 鉴权 | GitHub/Qoder 认证 |
| `modules/agent_runner/router.py` | HTTP 参数、鉴权、错误码 | 发布编排 |
| `reviews.py` | Pydantic Review/Finding Schema | 数据库迁移 |
| `db.py` | 表、迁移、事务、Claim、状态机 | 调用 GitHub/Qoder |
| `worker.py` | 线程循环、Claim Job、状态监控 | 解析 Review 内容 |
| `tasks.py` | clone/fetch/diff/Qoder 子进程 | 人工审核决策 |
| `polling.py` | PR 分页、ETag、限流、去重 | Review 生成 |
| `github.py` | `gh api` 封装、Markdown、评论/Review 发布 | 队列状态 |
| `publication.py` | approved finding 发布与 Request changes 编排 | Review 生成 |

## 3. 一次完整 Review 的生命周期

```mermaid
sequenceDiagram
    participant GH as GitHub
    participant P as Poller
    participant DB as SQLite
    participant W as Worker
    participant Q as Qoder CLI
    participant H as Human
    participant PUB as Publisher

    P->>GH: GET open PRs + If-None-Match
    GH-->>P: 200 / 304 + headers
    P->>DB: 按 Head SHA 去重并创建 Job
    W->>DB: BEGIN IMMEDIATE Claim Job
    W->>GH: git clone / fetch PR Head
    W->>W: 固定参数生成 diff
    W->>Q: 只读 Review Prompt
    Q-->>W: JSON envelope + 三语 findings
    W->>DB: 保存 completed Job 与 pending findings
    H->>DB: 编辑 / Approve / Reject / Request changes
    H->>PUB: Publish approved
    PUB->>DB: Claim approved -> publishing
    PUB->>GH: POST inline comment / review
    GH-->>PUB: Comment / Review ID + URL
    PUB->>DB: published + GitHub 元数据
```

关键点：**Poller 只入队，Worker 只 Review，Publisher 只发布已经批准的内容。**

## 4. 线程与并发模型

### 4.1 Worker

- 默认启动两个 daemon 线程：`review-worker-1`、`review-worker-2`。
- `WORKER_THREADS` 被限制在 1–2。
- 每个线程循环调用 `claim_next_job()`。
- 没有任务时等待 0.5 秒；异常时记录日志并等待 1 秒。
- 当前状态保存进程内注册表，通过 `/admin/workers` 暴露。
- 关闭时每个 Worker 最多等待 5 秒；正在执行的 Git/Qoder 命令不会因此被强制取消，实际退出可能晚于等待时间。

### 4.2 Poller

- 独立 daemon 线程按 `GITHUB_POLL_INTERVAL_SECONDS` 运行。
- 主限流、次级限流和 5xx 都会触发持久化退避。
- 退避截止时间保存在 `poll_state`，重启后继续生效。
- 关闭时 Poller 最多等待 35 秒退出。

### 4.3 为什么 Kubernetes 只能单副本

SQLite 适合单实例写入。多个 Pod 共享同一个 PVC 会显著增加锁竞争和状态一致性风险，因此部署固定为：

- `replicas: 1`
- `strategy: Recreate`
- `ReadWriteOnce` PVC

## 5. 失败恢复

| 失败位置 | 恢复方式 |
| --- | --- |
| Worker 进程重启 | `requeue_running_jobs()` 将 running Job 重新入队 |
| 发布过程中进程重启 | `recover_interrupted_publications()` 将 publishing 转为 failed |
| GitHub 评论发布失败 | finding 进入 failed，保存 `publish_error`，可重试 |
| Qoder 输出非法 JSON | Job 进入 failed，不保存半成品 findings |
| Poller 遇到限流 | 写入 `backoff_until`，到期后继续 |
| 空尾页导致旧分页链接失效 | 清理前页 next 链接并剪枝旧快照 |

## 6. 数据流边界

```mermaid
flowchart LR
    Input[PR metadata / diff / source] --> Validate[Pydantic + path validation]
    Validate --> Store[(SQLite)]
    Store --> Review[Qoder structured output]
    Review --> Validate
    Validate --> Human[Human decision]
    Human --> Publish[Markdown + gh api]
    Publish --> Audit[Comment ID / URL / marker]
```

所有外部输入都必须在边界处校验：

- GitHub 仓库名和 PR 编号；
- Head SHA 与 base branch；
- Finding 路径、行号和 diff side；
- Qoder 外层 envelope 与内层 JSON；
- 发布语言与翻译是否存在；
- GitHub API 响应是否包含 ID 和 URL。

## 7. 如何扩展新业务模块

1. 在 `backend/app/modules/<module>/` 创建独立目录；
2. 定义模块自己的模型、路由、服务与存储；
3. 在 `backend/app/api/router.py` 注册路由；
4. 在前端 `frontend/src/modules/<module>/` 创建对应页面；
5. 在平台 Shell 添加导航；
6. 复用 API Key、错误处理、确认弹窗和设计系统；
7. 为新模块补充架构图、API 文档、数据模型和测试。

不要把所有未来业务都塞进 `agent_runner`，也不要为 MVP 提前拆成微服务。
