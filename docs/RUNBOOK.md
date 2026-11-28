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

Vite 将 `/api` 代理到 `http://127.0.0.1:8000`。可通过 `VITE_API_PROXY_TARGET` 覆盖。

### 无后端 Demo

直接访问：

```text
http://localhost:5173/?demo=1
```

Demo 使用浏览器内存数据，不需要 API Key、GitHub Token 或 Codex。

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

## 3. Docker

```bash
docker build -t nexa:latest .
docker run --rm -p 8000:8000 \
  -e API_KEY=dev-key \
  -e WORKER_ENABLED=0 \
  -v nexa-data:/data \
  nexa:latest
```

Console：`http://localhost:8000/console`
Swagger：`http://localhost:8000/docs`

生产运行需要额外配置：

- `GITHUB_TOKEN`
- `GITHUB_WEBHOOK_SECRET`
- `PUBLIC_BASE_URL`
- `SQLITE_PATH=/data/nexa.db`
- `CODEX_HOME=/data/codex`
- `WORK_ROOT=/tmp/nexa`

## 4. Kubernetes

```bash
kubectl apply -f k8s/secret.example.yaml
# 编辑 Secret，替换示例凭据
kubectl apply -f k8s/k8s.yaml
kubectl port-forward svc/nexa 8000:8000
```

部署约束：

- 必须保持 `replicas: 1`。
- 必须使用 `Recreate` 策略。
- SQLite PVC 使用 `ReadWriteOnce`。
- 不要把 Secret 示例文件直接提交到生产仓库。

## 5. GitHub Webhook

配置 URL：

```text
https://<nexa-host>/api/agent-runner/v1/webhooks/github
```

- Content type：`application/json`
- Secret：与 `GITHUB_WEBHOOK_SECRET` 一致
- Events：`Pull requests`

服务仅处理 `opened`、`synchronize`、`reopened`。其他事件返回 ignored。Webhook 创建 Job 后不会自动发布评论。

## 6. API 调用示例

创建 Review：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/reviews \
  -H "X-API-Key: $API_KEY" \
  -H "Idempotency-Key: review-7825" \
  -H "Content-Type: application/json" \
  -d '{
    "repository": "openai/codex",
    "pr_number": 7825,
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

发布 approved findings：

```bash
curl -X POST http://localhost:8000/api/agent-runner/v1/admin/jobs/<job-id>/publish \
  -H "X-API-Key: $API_KEY"
```

## 7. 故障排查

| 现象 | 检查 |
| --- | --- |
| API 返回 401 | `X-API-Key` 是否与后端 `API_KEY` 一致 |
| Webhook 返回 401 | 签名 Secret 是否一致，请求体是否被代理修改 |
| Review 失败 | Job error；git 是否可访问仓库；Codex 是否已登录 |
| 发布返回 409 | Job 是否 completed，是否提供 head SHA |
| Finding 发布失败 | `publish_error`；Token 权限；PR diff 行号是否仍有效 |
| 重启后 Job 卡住 | `requeue_running_jobs()` 会将 running 重新入队 |
| 重启后发布卡住 | publishing 会转为 failed，可在后台重试 |
