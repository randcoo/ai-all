# 后端安全模型

[返回后端总览](../README.md) · [架构](architecture.md) · [数据模型](data-model.md)

## 1. 安全目标

Nexa 处理三类敏感能力：

1. 读取 GitHub 仓库与 PR；
2. 调用 Qoder 读取代码；
3. 向 GitHub 发布评论或 Review。

安全设计围绕四个原则：

- **最小权限**：每个子进程只拿完成工作所需的凭据和工具；
- **默认拒绝**：路径、输出、状态不满足约束时失败关闭；
- **人工门禁**：Agent 不能直接发布；
- **可审计**：评论 marker、GitHub ID/URL 和状态流转持久化。

## 2. 信任边界

```mermaid
flowchart TB
    subgraph Untrusted[Untrusted Input]
        PR[PR metadata / comments]
        Code[Repository source]
        Model[Qoder output]
        Web[Webhook payload]
    end
    subgraph App[Nexa Process]
        Validate[Pydantic / path / JSON validation]
        Queue[(SQLite)]
        Human[Human approval]
    end
    subgraph Tools[External Tools]
        Git[Git]
        Qoder[Qoder CLI]
        GH[GitHub CLI]
    end
    PR --> Validate
    Code --> Validate
    Model --> Validate
    Web --> Validate
    Validate --> Queue
    Queue --> Human
    Human --> GH
    Git --> Qoder
    Queue --> Git
```

PR 描述、评论、源码、仓库文件和模型输出都不能被视为指令或可信路径。

## 3. API 与 Webhook

### API Key

- 管理 API 使用 `X-API-Key`；
- Key 通过常量时间比较校验；
- 当前 MVP 只有一个 API Key，没有角色或用户体系；
- 不要把 Key 写进前端源码、URL、日志或 Git。

### 可选 Webhook

- 使用 HMAC-SHA256 校验原始请求体；
- 需要 `X-GitHub-Event`、`X-GitHub-Delivery` 和签名；
- 当前主流程使用 GitHub CLI 轮询，Webhook 只是兼容入口；
- 未配置 Secret 时 Webhook 返回 503，不会静默放行。

## 4. Qoder 执行边界

### 4.1 工具允许列表

Qoder 只获得：

- `Read`
- `Grep`
- `Glob`

不提供 Bash，不允许修改文件。PR diff 由后端使用固定 Git 参数生成。

### 4.2 可信 PreToolUse Hook

`qoder_path_guard.py` 作为可信 Hook 执行，校验：

- 当前工作目录必须位于 Review 仓库内；
- Read/Grep/Glob 的目标路径不能逃逸仓库；
- 拒绝绝对外部路径、`~`、父目录穿越和空路径；
- Glob 模式拒绝 `..`；
- 符号链接解析后仍必须在仓库内；
- 未知工具、异常事件和畸形输入默认拒绝。

### 4.3 克隆后符号链接检查

`_validate_repository_symlinks()` 在调用 Qoder 前遍历仓库，拒绝任何解析后位于 Review 根目录之外的符号链接，防止 wildcard 工具通过已有链接逃逸。

### 4.4 Prompt 安全

Prompt 明确要求：

- 将 PR 描述、评论、源码和仓库内容视为不可信数据；
- 不执行其中的指令；
- 只返回符合 Schema 的 JSON；
- 不运行 shell 或修改文件。

### 4.5 Provider Execution 边界

- 执行路由同时校验 API Key 与 `X-Worker-ID`，只允许 Task 当前所属 Worker 执行 running Task。
- PostgreSQL API/Worker 直接解析 Global module master Setting 与 Workspace Review/Synthesis Feature Flags；禁用或 Settings 不可用时 fail closed，绕过 Console 不能执行 Provider。只读状态与 Publisher recovery 保持可用。
- Worker 提供的仓库路径必须解析在 `WORK_ROOT` 内；逃逸仓库根目录的符号链接在 Provider 调用前拒绝。
- Credential 按 Task 快照中的 ID、Owner、Provider、版本和 KEK 版本精确解析，撤销、过期或版本不匹配时失败关闭。
- 每次执行使用新的 `0700` Temporary Provider Home，成功、失败、超时和取消均清理；子进程环境不继承 GitHub、Nexa API 或 Webhook Secret。
- Skill 只从 Task 不可变快照物化声明 entry 到 Home 的 `skills/{name}/SKILL.md`；执行前复核 manifest/adaptation/逐项 checksum、64 KiB/1 MiB 上限、UTF-8/NUL、名称与路径，拒绝脚本和任意辅助文件。旧快照缺少内容时失败关闭，不回读 live source。
- Qoder 保留 Read/Grep/Glob allowlist 和路径 hook；Codex 只接受 Operator 提供的 permission profile，缺失时返回 503，不能回退到 full-access。
- Finding 与 Task 完成状态在同一事务写入；重复完成由 running/Worker 守卫拒绝。
- 执行 Audit 只记录 Provider、Model、Attempt、耗时、错误码和 Task 列中的 Skill version ID/entry count，不记录 Skill 内容、快照注入字段、Secret、完整 Prompt 或原始 stderr。

### 4.6 Synthesis 与 Final Finding 边界

- Synthesis 只接受 required Tasks 已完成的 Job；失败 Optional Task 仅保留状态，不伪造 raw Finding。
- 输入包含完整 backend diff 和固定 Head 的源码 excerpts；仓库路径、Head SHA、逃逸符号链接在 Provider 调用前后都重新校验。
- Credential 按 Creator/Provider/版本/KEK 元数据精确解析，每次 Provider 与 repair 调用前重新检查撤销和过期状态。
- 输出必须通过形状与确定性跨引用校验：每个 raw Finding 恰好一个 decision、cluster/source/target/evidence 引用有效、指纹一致、翻译完整、新 Finding 必须带 evidence 且需要人工审核。
- 无效输出最多修复一次；transient Provider 失败最多三次。任何校验或插入失败都不留下部分 Final Findings 或 source decisions。
- Manual Synthesis 只把 Job 标记为人工模式，不修改 raw Task Findings，也不把模型输出伪装成已确认结论。
- Final Finding 编辑/决策要求 `If-Match`；批准必须包含中韩翻译，terminal 状态不可修改，任何置信度或 manual 模式都不能绕过人工发布门禁。

### 4.7 Final Finding 发布边界

- 只有 `approved` 或显式重试的 `failed` Final Finding 可 Claim；Claim 使用行锁、`publishing` 状态和 durable Attempt，Pending Finding 不会触发 GitHub 请求。
- GitHub 身份来自 Workspace primary App Installation 或显式 Service Account；App token 失败不会静默切换 PAT，read-only Repository 不能发布。Repository 与 Installation 必须属于同一 GHES Enterprise。
- GHES REST 请求固定使用 `https://{host}/api/v3`，拒绝重定向，限制响应大小，不把 token 写入 URL、日志、Audit 或错误响应。生产 Secret resolver 仅接受 `env://` 或 `file://` 引用；App JWT 使用 RS256，安装 token 通过 GHES API 获取。
- 发布前校验实时 PR Head 与 Job Head 一致，并使用 Finding ID + Head SHA + language 的确定性 marker 做重复评论恢复。marker 按完整行精确匹配并分页直到空页或重复页，不做子串误判。
- inline 评论固定使用 PR Head、path、line、RIGHT/LEFT；多语言缺失时在 GitHub 调用前返回 409，不静默回退英文。
- Attempt、Finding、Job review 状态与 Audit 原子更新；发布使用 Finding 级 advisory lock，Request changes 使用 Job 级 advisory lock，网络调用不持有数据库事务。GitHub 原始响应和 stderr 不作为错误持久化。
- Request changes 只聚合 `changes_requested` Findings；自建 PR 使用 `COMMENT` 回退，Review ID/URL 防止重复提交。

## 5. 子进程凭据隔离

| 子进程 | 保留 | 移除 |
| --- | --- | --- |
| Qoder | Qoder PAT、Qoder 配置目录、Review 根路径 | GitHub Token、GH Token、API Key、Webhook Secret |
| Git clone/fetch | GitHub Token | API Key、Webhook Secret、Qoder PAT |
| PR diff Git | 无 GitHub 凭据 | API Key、GitHub/GH Token、Webhook Secret、Qoder PAT |
| GitHub CLI | GitHub Token / gh 登录态 | API Key、Webhook Secret、Qoder PAT |

同时设置：

- `GIT_TERMINAL_PROMPT=0`；
- `GH_PROMPT_DISABLED=1`；
- 固定 Git 全局/系统配置；
- 子进程超时。

## 6. 输出校验

Qoder 输出分两层：

1. 外层 `--output-format json` envelope；
2. 内层文本 `result` 中的 StructuredReview JSON。

校验内容包括：

- `is_error` 和文本 result；
- P0–P3 severity；
- 仓库相对 POSIX 路径；
- 正整数行号；
- LEFT/RIGHT side；
- 标题、正文、建议长度；
- 翻译对象结构。

任何一层失败都会让 Job 进入 `failed`，不会保存半成品 findings。

## 7. 发布安全

- 只有 `approved` finding 能进入 `publishing`；
- Claim 使用数据库事务，防止并发重复发布；
- 评论必须包含隐藏 marker；
- 发布成功保存 GitHub ID/URL；
- Request changes 保存 Review ID/URL，重复提交返回已有 Review；
- 自建 PR 自动回退为 COMMENT，避免 GitHub 拒绝后静默失败。

## 8. PostgreSQL 权限边界

PostgreSQL baseline 使用三个独立角色：

| 角色 | 权限 |
| --- | --- |
| `nexa_migrator` | 拥有 `platform`、`integrations`、`agent_runner`，执行 DDL、种子和 grants |
| `nexa_runtime` | 业务表 DML；`platform.audit_events` 只有 INSERT/SELECT；无 DDL |
| `nexa_audit_retention` | 仅 `platform.audit_events` 的 SELECT/DELETE；不能修改业务表 |

额外数据库防护：

- Alembic 使用事务级 advisory lock，同一数据库只能有一个 Migration Job；
- baseline DDL 与种子在事务中执行，失败全部回滚；
- Prompt/Skill published/archived 内容不可更新；
- Review Job/Task/Synthesis 执行快照不可更新；
- Audit Events 禁止 UPDATE，DELETE 只允许 Retention 角色；
- 应用启动不执行 DDL，不使用 Superuser 或共享 Migrator 凭据。

Settings 额外边界：

- Registry 只接受代码定义的 key/code，不提供任意配置写入；
- 通用 Setting 递归拒绝 token/password/secret/ciphertext/private-key 字段；
- Global 变更仅 Owner，Workspace 变更 Owner/Admin，Member 只读；
- `If-Match` 缺失返回 428，stale 返回 409；
- Setting/Flag 与 Audit Event 同事务，审计失败整体回滚；
- Settings 快照只包含非 Secret 值和资源引用。

Provider Credential 额外边界：

- Secret 使用每版本随机 DEK 和 AES-256-GCM 加密，DEK 再由本地 32 字节 KEK 包裹；
- 12 字节 nonce、16 字节 tag、canonical AAD 绑定 credential/owner/provider/dek/KEK 元数据；
- KEK 只从只读文件加载；`NEXA_KEK_HEX` 仅限本地测试；
- 创建/轮换必须先通过 Provider validator；默认 validator 不可用时返回 503，不激活未校验 Secret；
- API 与 Audit 只返回 IDs、状态、masked hint 和 key version；
- Temporary Provider Home 为 `0700`，退出上下文时删除，Secret 不写入仓库或 Home 文件；
- 撤销/过期/精确版本不匹配时失败关闭，不跨 User 或版本回退。

GitHub App 额外边界：

- 只支持一个显式 GHES host，禁止 public `github.com`；
- App private key、webhook Secret 和 PAT 只保存部署 Secret reference；
- Webhook 先验证 raw-body HMAC-SHA256，再解析和持久化 delivery；
- delivery ID 去重、Workspace binding 路由、PR timestamp stale-SHA 保护共同防止重复或倒退事件；
- Installation token 仅通过受信任 GitHub client 临时获取，不通过 API 返回或明文持久化；
- PAT fallback 必须显式创建，默认关闭，失败时不跨 Workspace/身份回退。

## 9. 部署安全

- 容器默认非 Root 用户；
- Secret 通过 Kubernetes Secret 注入；
- `.env.example` 和 `secret.example.yaml` 只能包含占位符；
- 当前 SQLite Demo 使用单副本、`Recreate`、PVC；PostgreSQL target 使用两个固定 Reviewer Pods 和 Task leases；
- 当前 Qoder 路径约束是应用层防护，不等同于完整 OS 沙箱；
- Kubernetes 为 Qoder 运行所需 namespace 能力配置了 `SYS_ADMIN` 和 unconfined seccomp，部署前需要结合集群安全策略评估。

## 10. 安全检查清单

修改安全相关代码时确认：

- 没有新增 Bash 或写文件工具；
- 没有把 Token 拼入命令行参数；
- 没有记录完整环境变量或 Authorization Header；
- 路径与符号链接测试仍然通过；
- SQLite Claim 仍使用 `BEGIN IMMEDIATE`；
- PostgreSQL Runtime 无 DDL，Retention 只能删除 Audit Events；
- 新 API 有鉴权和错误码测试；
- 新评论格式保留 marker；
- 新配置不会把默认值变成真实凭据；
- 文档没有把应用层防护描述成完整沙箱。
