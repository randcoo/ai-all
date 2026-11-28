# 自我辩论记录：Remote PR Review 闭环

日期：2026-11-28

## 第 1 轮：是否必须引入 `gh` CLI？

**正方：使用 `gh` CLI 轮询和发布**

- 当前环境无法使用 GitHub Webhook，只能主动轮询。
- `gh api --include` 能直接获得 ETag、RateLimit 和 Retry-After headers。
- 认证、分页和 API 调用由同一工具链处理，减少手写 HTTP 客户端。
- inline comment 可以精确提交 `commit_id`、`path`、`line`、`side`。

**反方：继续使用 `git` + 标准库 REST 客户端**

- 减少镜像体积和运行时工具。
- 不依赖 `gh` 的退出码和输出格式。
- 早期 Webhook 方案确实不需要高频轮询。

**结论**

- 最终需求明确不使用 Webhook，因此运行时必须安装 `gh` CLI。
- 使用 REST core API 低频轮询 open PR，不使用 Search API。
- SQLite 保存逐页 ETag、页面快照、Head SHA 和退避状态；304 不重复入队。
- 真实测试发现 `gh api --include` 对 304/4xx 返回非零退出码，因此保留 HTTP 响应交给业务层判断，而不是统一视为调用失败。

## 第 2 轮：Review 结果用 Markdown 还是结构化 Findings？

**正方：直接保存模型输出的 Markdown**

- 实现简单，展示成本低。
- 不依赖模型严格遵守 JSON。
- 可以保留完整推理和总结。

**反方：必须结构化才能可靠闭环**

- inline comment 需要稳定的 `severity`、`path`、`line`、`side`、`title`、`suggestion`。
- 从自由 Markdown 解析字段会产生歧义，后续人工编辑和幂等发布都不可靠。
- P 等级和统一格式无法仅靠展示层保证。

**结论**

- 使用 Qoder CLI 非交互执行，通过 Prompt 和 Schema 约束内层 JSON。
- Qoder 不保证 JSON Schema 强制输出，因此先解析外层 `--output-format json` envelope，再校验文本 `result` 中的 StructuredReview。
- Schema 校验失败时任务标记为失败，不发布任何评论。
- 工具允许列表不等于文件系统边界；可信 `PreToolUse` Hook 负责阻断仓库外路径，克隆后还会拒绝逃逸符号链接。
- 旧任务没有结构化 findings 时，后台仍展示原始结果，但不可直接发布 inline comment。

## 第 3 轮：高风险意见自动发布，还是全部人工审核？

**正方：P0/P1 自动发布，其余人工审核**

- 减少人工工作量。
- 严重问题可以更快通知作者。

**反方：所有 findings 都必须人工批准后发布**

- 自动评论会产生噪声、误报和团队信任问题。
- P 等级只是优先级，不代表准确性。
- 一旦自动发布，撤回和修复成本高。
- 用户明确要求“review 的意见需要人类审核通过后才发原来的 PR 的 inline comment”。

**结论**

- 所有 findings 初始状态为 `pending`。
- 人类可以编辑、批准或拒绝。
- 只有 `approved` 的 findings 才能发布。
- 发布按 finding 粒度记录成功、失败和 GitHub comment ID，支持失败重试。
- Review 本身失败与评论发布失败分离，避免把成功的 Review 误判为失败。

## 第 4 轮：多语言内容与发布时机

**正方：发布时实时翻译**

- 不增加 Review 输出和 SQLite 存储。
- 人类编辑英文后总能得到最新翻译。

**反方：Review 时生成三语内容**

- 发布是确定性的，不依赖额外模型调用。
- 翻译与原始 finding 一起保存，UI 和 GitHub 使用同一份内容。
- Review 已经需要模型理解代码，同时输出翻译的边际成本更低。

**结论**

- Qoder 在 Review 时生成英文、简体中文和韩文标题、正文和建议。
- UI Tab 与发布语言共享存储的翻译；缺失时显示英文回退，发布非英文则明确失败。
- 单条 Approve + Publish 减少回到首页批量发布的操作，但仍保留二次确认。
- 二次确认使用居中的自定义 Modal，避免浏览器原生弹框破坏 Console 视觉与交互一致性。
- Worker 状态属于单实例进程状态，与 SQLite 队列统计一起展示，不引入外部监控服务。
- Request changes 使用 GitHub Review API，不把 inline comment 当作审核决议。
- GitHub 禁止对自己创建的 PR 请求修改；系统检测作者与登录账号后，自动回退为带说明的 COMMENT Review，并在 API/UI 明确反馈。

## 最终闭环

```text
GitHub CLI 轮询（ETag / 304 / Head SHA / 限流退避）
  -> 创建 Review Job
  -> Worker 拉取 PR Head
  -> Qoder 输出结构化 Findings
  -> 后台展示 PR / 进度 / P 等级 / 三语 Findings
  -> 人类编辑并 Approve / Reject / Request changes
  -> 单条或批量发布 Approved Findings
  -> GitHub Inline Comments / Request changes Review
  -> 后台记录 Comment URL / 失败原因 / 重试
```
