# SQLite Demo 与 PostgreSQL Baseline 数据模型

[返回后端总览](../README.md) · [API 参考](api.md) · [架构](architecture.md)

## 1. 为什么 MVP demo 使用 SQLite

Nexa 的 MVP 只有一个部署副本，任务量以 PR Review 为主。SQLite 已经能提供：

- 持久化任务队列；
- 原子 Claim；
- 幂等键；
- Review 与审核状态；
- Poller ETag 和限流退避状态。

因此不引入 Redis、RQ 或其他消息中间件。数据库使用 WAL 模式，写事务使用 `BEGIN IMMEDIATE`。

> 当前运行路径仍是 SQLite Demo/offline adapter。后续 canonical 数据层是 PostgreSQL 16 `ai_factory`，通过独立 Alembic baseline 建立；本 change 不切换运行时，也不导入 SQLite 数据。

## 2. ER 图

```mermaid
erDiagram
    jobs ||--o{ findings : contains
    idempotency ||--|| jobs : returns
    poll_state ||--o{ pull_request_state : tracks

    jobs {
        TEXT id PK
        TEXT status
        TEXT request_json
        TEXT result
        TEXT error
        INTEGER attempts
        TEXT created_at
        TEXT updated_at
        TEXT started_at
        TEXT finished_at
        TEXT comment_status
        TEXT comment_error
        TEXT comment_url
        TEXT summary
        TEXT raw_output
        TEXT review_status
        INTEGER request_changes_review_id
        TEXT request_changes_review_url
        TEXT request_changes_review_event
        TEXT request_changes_review_fallback
    }

    findings {
        TEXT id PK
        TEXT job_id FK
        TEXT severity
        TEXT title
        TEXT path
        INTEGER line
        TEXT side
        TEXT body
        TEXT suggestion
        TEXT translations_json
        TEXT status
        TEXT reviewer_note
        INTEGER github_comment_id
        TEXT github_comment_url
        TEXT publish_error
        TEXT created_at
        TEXT updated_at
    }

    idempotency {
        TEXT key_hash PK
        TEXT job_id FK
        TEXT created_at
    }

    poll_state {
        TEXT repository PK
        TEXT etag
        TEXT page_state
        TEXT last_polled_at
        TEXT backoff_until
        INTEGER last_status
    }

    pull_request_state {
        TEXT repository PK
        INTEGER pr_number PK
        TEXT head_sha
        TEXT updated_at
    }
```

## 3. 表说明

### 3.1 `jobs`

一次 Review 任务的根记录。

| 字段 | 说明 |
| --- | --- |
| `id` | Job UUID |
| `status` | queued / running / completed / failed |
| `request_json` | 仓库、PR、base/head、模式、来源等 |
| `result` / `raw_output` | 结构化结果与原始输出 |
| `error` | Review 失败原因 |
| `attempts` | Worker 领取次数 |
| `review_status` | awaiting_review / approved / changes_requested / published / partial_failed |
| `request_changes_review_*` | GitHub Review ID、URL、事件与自建 PR 回退原因 |
| `comment_*` | 旧版整段 Comment 字段，当前主流程不使用 |

### 3.2 `findings`

Qoder 生成、人类审核和发布的最小单位。

| 字段 | 说明 |
| --- | --- |
| `severity` | P0 / P1 / P2 / P3 |
| `title` / `body` / `suggestion` | 英文内容 |
| `translations_json` | `zh` 与 `ko` 的标题、正文、建议 |
| `status` | pending / approved / rejected / changes_requested / publishing / published / failed |
| `reviewer_note` | 人类审核备注 |
| `github_comment_id` / `github_comment_url` | 发布成功后的 GitHub 元数据 |
| `publish_error` | 发布失败原因 |

编辑 `title`、`body` 或 `suggestion` 会清除 `translations_json`，避免使用过期翻译。

### 3.3 `idempotency`

`key_hash` 是 `API_KEY + Idempotency-Key` 的 SHA-256。相同幂等键返回同一个 Job，防止重复入队。

### 3.4 `poll_state`

保存每个仓库的轮询状态：

- `etag`：首页 ETag；
- `page_state`：逐页 ETag、PR 快照和下一页链接；
- `last_polled_at`：上次轮询时间；
- `backoff_until`：限流或 5xx 退避截止时间；
- `last_status`：最近 HTTP 状态。

### 3.5 `pull_request_state`

保存每个 open PR 最近一次 Head SHA。Head SHA 未变化时不创建新 Job。

## 4. Job 状态机

```mermaid
stateDiagram-v2
    [*] --> queued: create / poll
    queued --> running: worker claim
    running --> completed: structured review saved
    running --> failed: clone / Qoder / parse error
    failed --> queued: operator recovery
    running --> queued: process restart recovery
```

- `completed` 只表示 Qoder Review 成功，不表示已发布。
- 发布失败不会把 Job 从 `completed` 改回 `failed`。
- 当前没有公开的“重试 Review Job”API；failed Job 的重新入队属于受控运维操作。

## 5. Finding 状态机

```mermaid
stateDiagram-v2
    [*] --> pending: review completed
    pending --> approved: human approve
    pending --> rejected: human reject
    pending --> changes_requested: human request changes
    approved --> publishing: publish claim
    publishing --> published: GitHub success
    publishing --> failed: GitHub failure
    failed --> approved: retry
    publishing --> failed: process restart recovery
    pending --> pending: edit content
    approved --> pending: edit content
    rejected --> pending: edit content
    changes_requested --> pending: edit content
    failed --> pending: edit content
```

约束：

- 只有 `approved` 能进入 `publishing`；
- `published` 与 `publishing` 只读；
- `failed` 保留 `publish_error`；
- `changes_requested` 汇总后可提交 GitHub Review；
- 自建 PR 使用 `COMMENT` 回退，但 finding 本地状态仍是 `changes_requested`。

## 6. `review_status` 聚合规则

`refresh_job_review_status()` 根据 finding 状态计算 Job 的审核状态：

1. 没有 finding：`awaiting_review`；
2. 存在 failed：`partial_failed`；
3. 全部 published：`published`；
4. 存在 pending：`awaiting_review`；
5. 存在 changes_requested：`changes_requested`；
6. 其他：`approved`。

## 7. 事务与并发

### Job Claim

`claim_next_job()` 在 `BEGIN IMMEDIATE` 中按创建时间选择最早的 queued Job，并原子更新为 running。

### Finding 发布 Claim

- 批量发布 Claim 所有 approved findings；
- 单条发布 Claim 指定 finding；
- Claim 后状态立即变为 publishing，防止并发重复发布。

### 重启恢复

- running Job → queued；
- publishing finding → failed；
- failed finding 保存恢复原因，等待人类重试。

## 8. 数据库迁移

### 8.1 SQLite Demo

`init_db()` 先执行 `_SCHEMA`，再检查现有列并执行 `ALTER TABLE`。新增字段时必须同时支持：

- 全新数据库；
- 已有数据库升级；
- 默认值和空值行为；
- API 序列化；
- 前端类型；
- 回归测试。

不要删除旧字段或直接改列名，优先使用向后兼容迁移。

### 8.2 PostgreSQL Baseline

PostgreSQL baseline 由 `backend/alembic/versions/0001_baseline.py` 定义，使用 `backend/app/db/schema.py` 的 SQLAlchemy Core metadata：

- `platform`、`integrations`、`agent_runner` 三套 schema；
- 47 张表、原生 ENUM、JSONB、UUID、`timestamptz`；
- 外键、CHECK、partial unique、queue/lease、lineage 和 GIN 索引；
- Prompt/Skill 发布不可变、Review Job/Task/Synthesis 快照不可变触发器；
- Provider 与 Issue Catalog 种子；
- Migrator/Runtime/Audit Retention 最小权限 grants。

执行 `alembic upgrade head` 后运行 `python -m app.db.verify --json`。verifier 检查 schema、表、ENUM、索引、种子、revision 和角色权限；应用启动不得执行 DDL。

修正迁移 `0002_prompt_lifecycle` 允许 Prompt Template 从 published 过渡到 archived 时同步 manifest status，同时继续禁止内容、version、checksum 或 template 关系变更。

修正迁移 `0003_version_immutability` 将共享触发器泛化到 Prompt Template 与 Skill Bundle 两种版本表，避免引用某一专有父字段。迁移 `0004_review_synthesis_integrity` 增加 Final Finding 版本、Synthesis 配置快照、Run 级冲突聚簇/来源表和单 Job 单活跃 Run 唯一索引；冲突聚簇对 Runtime 仅开放 SELECT/INSERT，降级采用 roll-forward 而非删除数据。

## 9. 运维注意

- SQLite 文件必须放在持久化卷上。
- Kubernetes 只能单副本，不能多个 Pod 共享同一写库。
- `/admin/workers` 的 queued/running 统计来自最近 100 条 Job，不是无限历史计数。
- `comment_enabled` 和 `comment_*` 是兼容字段，不代表自动发布能力。
- 定期备份 SQLite 时使用 SQLite online backup 或一致性快照，不要直接复制正在写入的 WAL 文件。
