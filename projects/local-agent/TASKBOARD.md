# Local Agent Task Board

Updated: `2026-08-08T10:58:02+00:00`

## stage-01 — 本地任务清单与状态机 (completed)

让项目可以用文件记录阶段、任务、依赖和状态，并能在本机查看与更新。

| Task | Status | Priority | Depends on |
|---|---|---:|---|
| `task-schema` 定义 stage/task/status 数据模型 | `done` | 1 | — |
| `task-cli` 实现本地任务清单 CLI | `done` | 1 | task-schema |
| `task-agivar-reference` 沉淀 Agivar 静态、逆向与动态分析结论 | `done` | 1 | — |

## stage-02 — 桌面感知与操作 Agent (completed)

实现截图、Accessibility 树、鼠标键盘工具和 LLM 决策循环。

| Task | Status | Priority | Depends on |
|---|---|---:|---|
| `task-agent-contract` 定义 Agent 工具与执行轨迹契约 | `done` | 1 | — |
| `task-ax-screenshot` 实现 AX 优先、截图兜底的观察工具 | `done` | 1 | task-agent-contract |
| `task-local-actions` 实现受策略约束的本地操作工具 | `done` | 1 | task-agent-contract |
| `task-agent-loop` 实现可审计的 Agent 规划循环 | `done` | 1 | — |

## stage-03 — 录屏示教与任务蒸馏 (completed)

将屏幕、操作事件和语音解释转成可复用任务。

| Task | Status | Priority | Depends on |
|---|---|---:|---|
| `task-recording-ledger` 实现本地示教事件账本 | `done` | 1 | — |

## stage-04 — 安全执行、恢复与审计 (in_progress)

加入权限边界、危险操作确认、暂停恢复和执行轨迹。

| Task | Status | Priority | Depends on |
|---|---|---:|---|
| `task-visible-demo` 提供安全的本地可视化演示 | `done` | 1 | — |
| `task-real-front-window` 在演示中显示真实前台应用 | `done` | 1 | — |
| `task-confirmed-app-launch` 实现确认后启动白名单应用 | `done` | 1 | — |
| `task-session-audit-archive` 持久化本地会话审计轨迹 | `done` | 1 | — |
| `task-pause-resume` 实现会话暂停与恢复 | `done` | 1 | — |
| `task-chat-ui` 重构聊天式本地 Agent 界面 | `done` | 1 | — |
| `task-live-observation-ui` 将真实 AX 元素树与截图接入聊天工作台 | `done` | 1 | — |

## stage-05 — GitHub 同步与协作 (completed)

把本地 JSON 清单和 Markdown 投影纳入 Git 版本控制，并可显式推送到 GitHub。

| Task | Status | Priority | Depends on |
|---|---|---:|---|
| `task-github-projection` 生成 GitHub 可审阅的任务清单投影 | `done` | 1 | — |
| `task-github-push` 提交并推送任务清单到 GitHub | `done` | 1 | task-github-projection |
