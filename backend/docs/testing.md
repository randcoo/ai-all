# 后端测试指南

[返回后端总览](../README.md) · [API 参考](api.md) · [安全模型](security.md)

## 1. 测试目标

Nexa 的测试重点不是“所有函数都有覆盖率”，而是验证高风险边界：

- 并发 Claim 不重复；
- 状态机不跳过人工审核；
- 外部工具参数和环境变量安全；
- GitHub 限流与分页行为正确；
- Qoder 输出非法时不写入半成品；
- 评论发布失败可恢复；
- 自建 PR Request changes 能正确回退。

```mermaid
flowchart TB
    E2E[Playwright 浏览器流程] --> Integration[API / SQLite 集成测试]
    Integration --> Unit[Schema / 格式 / 工具单元测试]
    Unit --> Fixtures[临时 SQLite 与 mock 子进程]
    E2E --> UI[React Demo / Live 共用交互]
```

## 2. 运行命令

### 后端

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt

(cd backend && python -m pytest -q)
```

当前后端测试数量：**401**，其中包含 PostgreSQL baseline、Settings Registry、Provider Credential、Model Profile、Prompt Template、Skill Bundle、GitHub App routing、Review Task Queue、Provider Execution、Review Synthesis、Final Finding Review、PostgreSQL Publication、Kubernetes Workload 和 Findings Remediation 的单元/服务/API 集成测试。未配置 PostgreSQL URL 时，集成测试会跳过；CI 必须配置并运行。

### 前端单元与组件测试

```bash
(cd frontend && npm ci)
(cd frontend && npm test)
(cd frontend && npm run build)
```

当前前端测试数量：**51**。

### Playwright

```bash
(cd frontend && npx playwright install chromium)
(cd frontend && npm run test:e2e)
```

使用系统 Chromium：

```bash
CHROMIUM_PATH=/usr/bin/chromium npm run test:e2e
```

当前浏览器流程：**2 passed 1 skipped**，覆盖语言 Tab、单条 Approve + Publish、居中确认弹窗与 Settings Console golden path；Live PostgreSQL 流程在未配置环境变量时跳过。

## 3. 测试分层

| 层级 | 位置 | 覆盖内容 |
| --- | --- | --- |
| Schema 单测 | `backend/tests/test_models.py`、`test_tasks.py` | 请求校验、Prompt、Qoder envelope |
| SQLite 集成 | `test_db.py`、`test_publication.py` | 迁移、Claim、状态机、幂等、发布 |
| PostgreSQL baseline | `tests/postgresql/test_baseline.py` | 空库升级、schema/seed、约束、不可变性、权限、advisory lock、drift、roll-forward |
| Settings Registry | `test_settings_registry.py` | 定义目录、类型校验、Secret 拒绝、RFC 9457 错误 |
| Settings persistence/API | `tests/postgresql/test_settings_service.py`、`test_settings_api_integration.py`、`test_settings_api.py` | precedence、ETag、角色、Flag、审计回滚、快照、HTTP 契约 |
| Provider Credentials | `test_provider_credential_crypto.py`、`tests/postgresql/test_provider_credentials*.py`、`test_provider_credentials_api.py` | AES-GCM/AAD/KEK、轮换、撤销、精确版本、临时 Home、metadata-only API、审计无 Secret |
| Model Profiles | `test_model_profile_validation.py`、`tests/postgresql/test_model_profiles*.py`、`test_model_profiles_api.py` | 参数校验、ETag、默认唯一性、Workspace 隔离、软删除、credential-free snapshot、HTTP |
| Prompt Templates | `test_prompt_template_manifest.py`、`tests/postgresql/test_prompt_templates*.py`、`test_prompt_templates_api.py` | Manifest、变量、checksum、发布/归档、不可变性、ETag、snapshot、HTTP |
| Skill Bundles | `test_skill_bundle_manifest.py`、`tests/postgresql/test_skill_bundles*.py`、`test_skill_bundles_api.py` | Manifest、源路径/符号链接、工具/MCP、Provider 适配、checksum、发布/归档、snapshot、HTTP |
| GitHub App routing | `test_github_app_security.py`、`tests/postgresql/test_github_app*.py`、`test_github_app_api.py` | GHES/Secret reference、HMAC、delivery 去重、Workspace 路由、stale-SHA、PAT fallback、metadata API |
| Review Task Queue | `tests/postgresql/test_review_queue*.py`、`test_review_queue_api.py` | Plan/Job/Task 快照、SKIP LOCKED、并发 Claim、busy Worker、Heartbeat、Reaper、重试、父状态、API |
| Provider Execution | `test_provider_adapters.py`、`test_provider_execution_api.py`、`tests/postgresql/test_provider_execution.py` | 固定 argv、精确 Credential、Home 清理、路径/符号链接、Heartbeat、结构化 Finding、原子回滚、超时分类、审计脱敏、Worker API |
| Review Synthesis / Final Finding | `test_synthesis_contracts.py`、`test_synthesis_api.py`、`tests/postgresql/test_synthesis_migration.py`、`tests/postgresql/test_review_synthesis.py` | 0004 迁移、canonical hash、冲突聚簇、确定性跨引用、强模型隔离、repair/retry、原子回滚、manual fallback、ETag、人工决策、terminal 保护、无 GitHub 副作用 |
| PostgreSQL Publication | `test_publication_contracts.py`、`test_final_finding_publication_api.py`、`tests/postgresql/test_github_publication_adapter.py`、`tests/postgresql/test_final_finding_publication.py` | marker/渲染、GHES App/PAT、approved Claim、Attempt、并发、幂等恢复、Head 校验、失败重试、Request changes 自建回退、审计脱敏 |
| Skill materialization | `test_skill_execution.py`、`tests/postgresql/test_review_queue.py`、`tests/postgresql/test_provider_execution.py` | 不可变 entry 捕获、源漂移原子拒绝、原生 Qoder/Codex 布局、frontmatter/invocation、checksum/路径/重复/文本/大小边界、Provider 启动前失败、Home 清理、Audit 脱敏 |
| Kubernetes Workload | `test_workload_runners.py`、`test_workload_startup.py`、`test_review_repository.py`、`tests/postgresql/test_workload_startup_postgresql.py` | Runner 注册/Claim/空闲心跳/SIGTERM/失败清理、Publisher recovery、迁移门禁、Runtime 只读版本、Git 凭据隔离/redirect/process-group timeout、清单角色与安全约束 |
| Findings Remediation | `tests/postgresql/test_remediation.py`、`test_review_queue_api.py` | 0008 迁移、automation marker 推导、幂等启动、人工 PR 拒绝、SKIP LOCKED Claim、租约归属、路径安全、两轮上限、marker/Head 校验、failed check 阻塞、合并确认与审计 |
| GitHub CLI | `test_github.py` | `gh api` 参数、评论格式、限流 Header、自建 PR 回退 |
| Poller | `test_polling.py` | 分页、ETag/304、限流、去重、空尾页 |
| 安全 | `test_qoder_path_guard.py`、`test_tasks.py` | 路径逃逸、符号链接、凭据隔离 |
| API | `test_api.py` | 鉴权、路由、错误码、Worker 状态 |
| Worker | `test_worker.py` | idle/busy/stopped 状态统计 |
| 前端 | `frontend/tests/` | Demo、API 客户端、语言、审核、Worker 卡片 |
| 浏览器 | `frontend/e2e/` | 真实浏览器交互 |

## 4. Fixture 设计

### SQLite

数据库测试使用 `tmp_path` 和 monkeypatch 替换 `SQLITE_PATH`，每个测试创建独立数据库，不触碰开发数据。

### PostgreSQL

PostgreSQL 集成测试使用独立的 `nexa_baseline_test` 数据库，不会触碰开发库。先启动 PostgreSQL 16 并执行 `backend/db/bootstrap_roles.sql`，然后设置四个 URL：

```bash
export NEXA_TEST_POSTGRES_ADMIN_URL='postgresql+psycopg://postgres:<password>@127.0.0.1:5432/postgres'
export NEXA_TEST_POSTGRES_MIGRATOR_URL='postgresql+psycopg://nexa_migrator:<password>@127.0.0.1:5432/ai_factory'
export NEXA_TEST_POSTGRES_RUNTIME_URL='postgresql+psycopg://nexa_runtime:<password>@127.0.0.1:5432/ai_factory'
export NEXA_TEST_POSTGRES_RETENTION_URL='postgresql+psycopg://nexa_audit_retention:<password>@127.0.0.1:5432/ai_factory'
(cd backend && python -m pytest tests/postgresql -q)
```

未配置 URL 时该目录测试会跳过；CI 必须配置并运行，不能把跳过视为通过。

### 子进程

Qoder、Git 和 GitHub CLI 在单元测试中通过 mock 替换，验证：

- 固定 argv；
- 环境变量删除；
- 超时参数；
- 标准输出/错误输出解析；
- HTTP 非零退出码但带响应体的场景。

测试不会调用真实 Qoder 或发布真实 GitHub 评论。

### Worker

Worker 状态测试注入假线程对象，覆盖 alive、idle、busy 和 stopped，不启动真实后台任务。

## 5. 关键回归场景

### 队列与并发

- 两个线程同时 Claim，Job 不重复；
- running Job 重启后重新入队；
- publishing finding 重启后变 failed；
- 批量发布只 Claim approved；
- 单条发布只影响指定 finding。

### GitHub Polling

- 101 个 PR 跨页全部入队；
- 每页独立 ETag；
- 304 复用页面快照；
- 后页失败时整体回滚；
- 主限流与次级限流退避；
- 空尾页剪枝旧分页链接；
- Head SHA 不变不重复入队。

### 安全

- `/etc/passwd`、`/proc/self/environ` 等外部路径被拒绝；
- `../`、`~`、绝对外部 Glob 被拒绝；
- 符号链接逃逸被拒绝；
- Bash 工具不可用；
- Qoder、Git、GitHub CLI 凭据相互隔离。

### 发布

- P0–P3 emoji 格式正确；
- 中文/韩文使用对应翻译；
- 不重复展示路径和行号；
- 截断保留 marker；
- 自建 PR 回退 COMMENT；
- 重复 Request changes 不重复提交。

### Audit

- cursor 页按 `(created_at, id)` 稳定继续，组合过滤不重复、不漏行；
- 非法 cursor 返回 `audit.cursor_invalid` problem+json；
- 响应和 CSV 不包含 Secret 字段、token 或 private-key 值；
- CSV 公式单元格被中和；
- 导出最多 5,000 行，metadata 与 download 内容一致；
- standard/security 按不同保留天数清理，每类不超过 batch cap；
- Runtime 不能 DELETE Audit Events，Retention 缺失时 purge 返回 503；
- 清理后写入包含 class、cutoff、deleted_count 的 `audit.purged` 事件。

## 6. 手动冒烟测试

自动化测试不能替代真实环境验证。真实流程至少检查：

1. `/healthz` 返回 `{"status":"ok"}`；
2. `/docs` 和 `/openapi.json` 可访问；
3. `/admin/workers` 返回正确 Worker 数量；
4. Poller 能创建 Job 且第二次不重复；
5. Qoder 能生成结构化 findings；
6. Findings 在英文、中文、韩文 Tab 正确显示；
7. 未批准时 GitHub 评论为 0；
8. 批准并发布后 Comment ID/URL 回写；
9. 自建 PR Request changes 显示回退提示；
10. 容器重启后 PostgreSQL Audit 与 Review 数据保留。

## 7. 新增测试的要求

| 变更 | 必须补充 |
| --- | --- |
| 新数据库能力 | 空库迁移、约束、权限、drift 与回归 |
| 新 API | 鉴权、成功、404/409/422 |
| 新字段 | 新库、旧库迁移、序列化 |
| 新状态 | 合法转换、非法转换、恢复 |
| 新外部命令 | argv、env、超时、错误输出 |
| 新评论格式 | marker、语言、截断、幂等 |
| 新 UI 操作 | 单测、构建、Playwright golden path |

## 8. 常见失败排查

| 现象 | 优先检查 |
| --- | --- |
| `ModuleNotFoundError` | 是否在 `backend/` 目录运行 pytest |
| 数据库锁冲突 | 是否遗漏 `BEGIN IMMEDIATE` 或 busy_timeout |
| Qoder mock 参数不匹配 | argv 是否新增/重排 |
| GitHub mock 返回不完整 | 是否缺少 `id` 或 `html_url` |
| Playwright 浏览器启动失败 | Chromium 依赖、`CHROMIUM_PATH`、系统库 |
| 前端类型错误 | Demo API 是否同步实现新方法 |
| 状态数量不一致 | Job 列表是否只取最近 100 条 |
