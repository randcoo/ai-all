# Nexa 平台架构

## 1. 模块化单体后端

后端使用 Python + FastAPI，采用“模块化单体”而不是微服务：

```text
backend/app/
  main.py                     应用入口、lifespan、静态文件
  api/router.py               聚合所有模块路由
  core/
    config.py                 平台配置
    security.py               API Key 鉴权
  modules/
    agent_runner/
      router.py               Agent Runner HTTP API
      models.py               请求模型
      reviews.py              Finding Schema 与解析
      review_schema.json      Qoder Review JSON Schema
      tasks.py                git/Qoder 执行
      qoder_path_guard.py     Qoder 只读工具仓库路径约束
      worker.py               两个内置 Worker
      db.py                   SQLite 队列、轮询状态与状态机
      github.py               gh CLI、ETag/限流解析与评论发布
      polling.py              GitHub PR 轮询与 head SHA 去重
      publication.py          人工批准后的 inline 发布
```

新增模块时：

1. 在 `app/modules/<module>/` 中实现独立路由、模型和存储。
2. 在 `app/api/router.py` 中注册模块路由。
3. 在前端 `src/modules/<module>/` 中实现对应页面。
4. 在平台 Shell 的模块导航中添加入口。

当前所有模块共享同一个进程和 SQLite 数据库，避免引入消息队列、服务发现和分布式事务。

## 2. 前端模块化 Console

```text
frontend/src/
  app/                        平台 Shell、登录、应用状态
  shared/                     跨模块组件与 API 客户端
  modules/
    agent-runner/
      pages/                  页面
      components/             业务组件
      api.ts / types.ts       模块接口与类型
      demo.ts                 浏览器内存 Demo
      format.ts               展示格式
      i18n.ts                 三语 Finding 文案与回退
  styles.css                  平台设计系统
frontend/tests/                前端测试
```

前端通过 `AgentRunnerApi` 接口访问数据。Live 模式使用 HTTP 客户端，Demo 模式使用内存实现，因此两套模式共享完全相同的 UI 和交互逻辑。

## 3. 队列与并发

- SQLite WAL 模式。
- `BEGIN IMMEDIATE` 保证 Job Claim 和 Finding 发布 Claim 的原子性。
- 两个 daemon Worker 线程，配置上限为 2。
- Worker 线程状态保存在进程内注册表，`/admin/workers` 返回配置/存活数量、idle/busy、当前 Job 与 SQLite 队列统计。
- Job 按创建时间顺序领取。
- 单副本 Kubernetes 使用 `Recreate`，避免多个 Pod 同时写入同一个 SQLite PVC。

## 4. 人工审核发布

1. Qoder 生成结构化 findings 及中文/韩文翻译，全部保存为 `pending`。
2. 人类编辑、批准、拒绝或要求修改。
3. 单条 Approve + Publish 和批量发布都只 Claim `approved` findings，并原子转换为 `publishing`。
4. 每条 finding 按选择的语言生成简洁 inline comment，并调用 GitHub inline comment API。
5. 成功保存 Comment ID/URL；失败保存错误并进入 `failed`。
6. 重试接口把 `failed` 恢复为 `approved` 后重新发布。
7. `changes_requested` findings 可汇总为 GitHub `REQUEST_CHANGES` Review，并保存 Review ID/URL 防止重复提交；自建 PR 自动回退为 `COMMENT` Review。

该设计确保未审核内容不会进入 PR，且单条发布失败不会阻塞其他 finding。

## 5. 部署拓扑

```text
Kubernetes Deployment (replicas=1, Recreate)
  Nexa container
    FastAPI / React static assets
    SQLite on PVC
    Qoder CLI + GitHub CLI
    GitHub PR poller（ETag / 304 / head SHA / 限流退避）
    2 Worker threads
        |
        +--> GitHub git/API
```

容器以非 Root 用户运行。后端以固定参数生成 PR diff，Qoder 仅使用 Read/Grep/Glob，不获得 Bash 权限；可信 `PreToolUse` Hook 拒绝仓库外路径，克隆后还会拒绝任何逃逸仓库的符号链接。GitHub Token 通过 K8s Secret 注入。Qoder 不接收 GitHub/API 密钥，`gh` 不接收 Qoder PAT。

轮询状态保存在 SQLite：`poll_state` 保存分页 ETag、页面快照、最后状态与退避时间，`pull_request_state` 保存每个 open PR 的 Head SHA。确认空尾页后会清理前页链接并剪枝旧页面快照。评论发布仍必须等待人工批准。
