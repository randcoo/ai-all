# 自我辩论记录：Remote PR Review 闭环

日期：2026-11-27

## 第 1 轮：是否必须引入 `gh` CLI？

**正方：使用 `gh` CLI**

- `gh auth login` 可以统一管理 GitHub 登录态。
- `gh pr view`、`gh pr comment`、`gh api` 能减少手写 REST 请求。
- 对本地开发者更直观。

**反方：不把 `gh` CLI 作为服务运行时依赖**

- 当前需求是拉取 PR 代码并回写 inline comment，`git` + Fine-grained PAT + GitHub REST API 已足够。
- 服务运行在容器中，额外安装 `gh` 会增加镜像体积、认证状态管理和升级成本。
- 当前环境实际没有 `gh`，但现有 `git clone/fetch` 方案已经可以工作。
- REST API 能精确控制 inline comment 的 `commit_id`、`path`、`line`、`side`，更适合程序化发布。

**结论**

- 服务运行时**不要求**安装 `gh` CLI。
- 继续使用 `git` 拉取代码，使用标准库 `urllib` 调用 GitHub REST API。
- `gh` 仅作为开发者的可选本地工具，不进入关键路径。

## 第 2 轮：Review 结果用 Markdown 还是结构化 Findings？

**正方：直接保存 Codex 输出的 Markdown**

- 实现简单，展示成本低。
- 不依赖模型严格遵守 JSON。
- 可以保留完整推理和总结。

**反方：必须结构化才能可靠闭环**

- inline comment 需要稳定的 `severity`、`path`、`line`、`side`、`title`、`suggestion`。
- 从自由 Markdown 解析字段会产生歧义，后续人工编辑和幂等发布都不可靠。
- P 等级和统一格式无法仅靠展示层保证。

**结论**

- 使用 `codex exec --output-schema` 生成结构化 JSON。
- 同时保留原始 Markdown/JSON 结果用于审计和展示。
- Schema 校验失败时任务标记为失败，不发布任何评论。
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

## 最终闭环

```text
GitHub Webhook
  -> 创建 Review Job
  -> Worker 拉取 PR Head
  -> Codex 输出结构化 Findings
  -> 后台展示 PR / 进度 / P 等级 / Findings
  -> 人类编辑并 Approve / Reject
  -> 仅发布 Approved Findings
  -> GitHub Inline Comments
  -> 后台记录 Comment URL / 失败原因 / 重试
```
