# Local Agent Taskboard

这是本地桌面 Agent 的阶段化任务清单。`taskboard.json` 是事实来源，`TASKBOARD.md` 是给人和 GitHub review 使用的可读投影。

## 当前阶段

- Stage 01：本地任务清单与状态机
- Stage 02：桌面感知与操作 Agent
- Stage 03：录屏示教与任务蒸馏
- Stage 04：安全执行、恢复与审计
- Stage 05：GitHub 同步与协作

设计和实施中遇到问题时，遵循 [Agivar 参考实现原则](AGIVAR_REFERENCE.md)：借鉴可验证的产品机制，不复制其专有代码。

## 使用

```bash
python3 taskboard.py list
python3 taskboard.py stage-add "新的阶段" --id stage-06 --goal "阶段目标"
python3 taskboard.py task-add stage-02 "实现截图工具" --id task-screen --priority 1
python3 taskboard.py status task task-screen in_progress
python3 taskboard.py status stage stage-02 in_progress
python3 taskboard.py sync
```

`sync` 默认只生成 `TASKBOARD.md`，不会访问远程仓库。确认当前 Git remote、分支和变更后，才使用 `sync --push` 执行提交和推送。

## 可视化演示

双击 Finder 中的 `start_local_agent.command`，或启动本地交互演示：

    cd projects/local-agent
    python3 demo_app.py

在浏览器打开 `http://127.0.0.1:8765`。点击“读取当前桌面”后，页面会优先展示真实 Accessibility（AX）元素树；若 AX 未获授权或不可用，则尝试在本机截取可见屏幕并作为兜底展示。页面会明确显示 Accessibility 与屏幕录制状态，截图不会上传，也不会在 AX 成功时额外采集。选择 TextEdit、Calculator 或 Safari 后，必须先读取真实前台应用并明确确认，才会实际启动该应用；鼠标和键盘注入仍被禁用。

## 设计约束

- JSON 是唯一事实来源，避免 Markdown 手工编辑造成漂移。
- 每个 stage 可以包含任意数量 task，后续版本可以追加 stage，不破坏旧数据。
- task 通过 `depends_on` 表达依赖，状态保留 `todo/in_progress/blocked/done/cancelled`。
- GitHub 同步先走普通 Git 版本控制；未来再增加 Issue/Project API 适配器。
