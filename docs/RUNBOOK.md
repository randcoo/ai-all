# Nexa 运行手册

## 1. 本地开发

### 后端

```bash
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements-dev.txt
export API_KEY=dev-key
export WORKER_ENABLED=0
../.venv/bin/uvicorn app.main:app --reload --port 8000
```

Swagger：`http://localhost:8000/docs`

### 前端

```bash
cd frontend
npm install
npm run dev
```

Console：`http://localhost:5173`

Vite 将 `/api` 代理到 `http://127.0.0.1:8000`。可通过 `VITE_API_PROXY_TARGET` 覆盖。容器或 WSL 远程访问时，用 `VITE_ALLOWED_HOSTS` 设置逗号分隔的允许主机名，例如 `VITE_ALLOWED_HOSTS=heyon,heyon.localdomain`。

### 无后端 Demo

直接访问：

```text
http://localhost:5173/?demo=1
```

Demo 使用浏览器内存数据，不需要 API Key、GitHub Token 或 Qoder。

## 2. 测试

```bash
# 后端
cd backend
../.venv/bin/python -m pytest -q

# 前端
cd frontend
npm test
npm run build
npx playwright install chromium
npm run test:e2e

# 使用已安装的系统 Chromium（可选）
CHROMIUM_PATH=/usr/bin/chromium npm run test:e2e
```

## 3. 真实 Provider 认证

Review 由 Qoder CLI 执行，GitHub 轮询和评论发布由 GitHub CLI 执行。

```bash
# GitHub CLI：交互式浏览器登录
gh auth login

# Qoder CLI：独立登录，不能复用 Qoder Desktop 登录态
qoder login
```

容器部署推荐使用 `QODER_PERSONAL_ACCESS_TOKEN`，并通过 Secret 注入。Qoder 凭据与 GitHub Token 相互隔离：

- Qoder 子进程移除 `API_KEY`、`GITHUB_TOKEN`、`GH_TOKEN` 和 Webhook Secret。
- `gh` 子进程移除 `API_KEY` 和 `QODER_PERSONAL_ACCESS_TOKEN`。
- Git 克隆仅保留 GitHub 凭据。
- PR diff 由后端固定 Git 参数生成；Qoder 仅获得 Read/Grep/Glob，不获得 Bash 权限。
- Qoder 的可信 `PreToolUse` Hook 将读取限制在本次 Review 仓库内；克隆后若发现逃逸仓库的符号链接，任务直接失败。

## 4. Docker

```bash
docker build --build-arg VITE_WORKSPACE_ID='<existing-workspace-uuid>' -t nexa:qoder-poll .
docker run --rm -p 8000:8000 \
  -e API_KEY=dev-key \
  -e GITHUB_TOKEN \
  -e QODER_PERSONAL_ACCESS_TOKEN \
  -e WORKER_ENABLED=1 \
  -e GITHUB_POLL_ENABLED=1 \
  -e GITHUB_POLL_REPOSITORIES=randcoo/ai-factory \
  -v nexa-data:/data \
  nexa:qoder-poll
```

运行前设置宿主环境变量 `GITHUB_TOKEN` 和 `QODER_PERSONAL_ACCESS_TOKEN`，不要把值写入命令行历史。

Console：`http://localhost:8000/console`
Swagger：`http://localhost:8000/docs`

关键配置：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `QODER_COMMAND` | `qoder` | 镜像内的 Qoder CLI 入口 |
| `QODER_CONFIG_DIR` | `/data/qoder` | Qoder 配置目录 |
| `QODER_MODEL` | 空 | 可选模型名称或 ID |
| `QODER_MAX_TURNS` | `20` | 单次 Review 最大轮数 |
| `GITHUB_POLL_REPOSITORIES` | 空 | 逗号分隔的 `owner/repo` |
| `GITHUB_POLL_INTERVAL_SECONDS` | `300` | 正常轮询间隔，最小 30 秒 |
| `GITHUB_POLL_BACKOFF_SECONDS` | `900` | 无明确重置时间时的退避 |
| `WORKER_THREADS` | `2` | 最大并发 Review 数，上限 2 |
| `COMMAND_TIMEOUT_SECONDS` | `900` | Git/Qoder 子进程超时 |

## 5. Kubernetes

目标拓扑是 Migration Job、API、两个固定 Reviewer 与 Publisher，全部连接 PostgreSQL `ai_factory`。应用 Pod 只接收 Runtime DSN；Migrator DSN 只注入 Migration Job。API/Reviewer/Publisher 的 init container 会读取 `public.alembic_version`，迁移未完成或版本不匹配时保持不可用。

```bash
cp k8s/secret.example.yaml /tmp/nexa-secret.yaml
# 编辑 /tmp/nexa-secret.yaml，替换全部示例凭据
kubectl create namespace nexa --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -n nexa -f /tmp/nexa-secret.yaml

docker build --build-arg VITE_WORKSPACE_ID='<existing-workspace-uuid>' -t nexa:k8s-v1 .
kind load docker-image --name <cluster-name> nexa:k8s-v1

kubectl apply -n nexa -f k8s/migration.yaml
kubectl wait --for=condition=complete job/nexa-migration -n nexa --timeout=180s
kubectl apply -n nexa -f k8s/k8s.yaml
kubectl rollout status deployment/nexa-api -n nexa --timeout=180s
kubectl rollout status deployment/nexa-reviewer -n nexa --timeout=180s
kubectl rollout status deployment/nexa-publisher -n nexa --timeout=180s
kubectl port-forward -n nexa svc/nexa-api 8000:8000
```

Secret 键：

- `runtime-dsn`、`migrator-dsn`、`retention-dsn`：三个独立 PostgreSQL role；
- `api-key`、`kek-hex`、`bootstrap-user-id`：API 鉴权、Provider Credential KEK 与受信任 User；
- 可选 `github-token`：仅用于 `github.com` 公共仓库；GHES 使用 GitHub App Installation。
- 可选 `github-git-allowed-hosts`：GHES Git clone 的 Operator allowlist，逗号分隔。

默认 `REVIEWER_EXECUTION_ENABLED=0`，Reviewer 只注册和空闲心跳，不Claim Task，用于验证基础设施。真实执行前必须创建 active Provider Credential、配置 GHES App 或公共仓库 Token；Codex 还需挂载 Operator 管理的可信 permission profile 并设置 `CODEX_PERMISSION_PROFILE_PATH`。Publisher 只恢复 stale publication Attempt，不会批准或发布未人工批准的 Finding。

所有 Pod 使用 UID/GID 10001、只读根文件系统、`emptyDir` 工作目录、dropped capabilities 与 `RuntimeDefault` seccomp，不挂载 ServiceAccount Token，也不使用 SQLite PVC 或嵌套容器运行时。

## 6. GitHub CLI 轮询

当前接入方式不使用 Webhook。后台线程按配置轮询仓库的 open PR：

```text
GET repos/{owner}/{repo}/pulls?state=open&sort=updated&direction=desc&per_page=100
```

实现约束：

- 使用 REST core API，不使用额度较低的 Search API。
- 跟随 GitHub `Link: rel="next"` 扫描全部 open PR，每页最多 100 条。
- 按页保存 ETag 和页面快照，后续请求携带对应的 `If-None-Match`；304 复用该页快照，不重复入队。
- 确认空尾页后清理前页链接并剪枝旧快照，避免分页缩减后继续请求不存在的页。
- 使用 `github-poll:<repository>:<pr_number>:<head_sha>` 作为幂等键。
- Head SHA 未变化时不重复入队。
- 主限流按 `X-RateLimit-Reset` 退避；次级限流优先遵循 `Retry-After`。
- 5xx 使用 `GITHUB_POLL_BACKOFF_SECONDS` 退避。
- 退避状态保存在 SQLite，重启后继续生效。
- 手动触发与后台轮询共用同一套幂等和限流逻辑。

手动轮询：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/poll \
  -H "X-API-Key: $API_KEY"
```

未配置仓库时返回 409。轮询只创建 Review Job，不会自动发布评论。

## 7. API 调用示例

查看 Worker 与队列状态：

```bash
curl http://localhost:8000/api/agent-runner/v1/admin/workers \
  -H "X-API-Key: $API_KEY"
```

创建 Review：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/reviews \
  -H "X-API-Key: $API_KEY" \
  -H "Idempotency-Key: review-1" \
  -H "Content-Type: application/json" \
  -d '{
    "repository": "randcoo/ai-factory",
    "pr_number": 1,
    "base_branch": "main",
    "head_sha": "<40-character-sha>"
  }'
```

查看 Job 和 findings：

```bash
curl http://localhost:8000/api/agent-runner/v1/admin/jobs/<job-id> \
  -H "X-API-Key: $API_KEY"
```

批准 finding：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/findings/<finding-id>/decision \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"decision":"approved","reviewer_note":"Confirmed valid."}'
```

发布 approved findings（默认英文，可改为 zh 或 ko）：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/jobs/<job-id>/publish \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"language":"en"}'
```

批准并发布单条 finding：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/findings/<finding-id>/publish \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"language":"zh"}'
```

要求修改并提交 GitHub Request changes Review：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/findings/<finding-id>/decision \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"decision":"request_changes","reviewer_note":"Please handle the zero divisor."}'

curl -X POST http://localhost:8000/api/agent-runner/v1/admin/jobs/<job-id>/request-changes \
  -H "X-API-Key: $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"language":"en"}'
```

如果 PR 作者就是当前 GitHub 登录用户，GitHub 会拒绝 `REQUEST_CHANGES`。Nexa 会自动改用 `COMMENT` Review，并在响应中返回 `fallback: "self_authored_comment"`，界面也会显示回退提示。

## 8. 故障排查

| 现象 | 检查 |
| --- | --- |
| API 返回 401 | `X-API-Key` 是否与后端 `API_KEY` 一致 |
| 轮询返回 authentication failed | `GITHUB_TOKEN` 是否有效且有目标仓库读取权限 |
| 轮询返回 rate_limited/backing_off | 查看 reset/Retry-After；降低轮询频率或仓库数量 |
| Review 提示未登录 | Qoder CLI 是否已独立登录，容器是否注入 PAT |
| Qoder 输出无法解析 | Job error；外层 JSON 的 `result` 是否为文本，内层是否符合 Schema |
| 发布返回 409 | Job 是否 completed，是否提供 head SHA |
| Finding 发布失败 | `publish_error`；Token 权限；PR diff 行号是否仍有效 |
| 中文/韩文发布失败 | 检查 finding 是否有 `translations.zh` / `translations.ko`；编辑英文内容后需要重新生成翻译 |
| Request changes 返回 409 | 确认至少一条 finding 已标记为 changes requested |
| 重启后 Job 卡住 | `requeue_running_jobs()` 会将 running 重新入队 |
| 重启后发布卡住 | publishing 会转为 failed，可在后台重试 |
