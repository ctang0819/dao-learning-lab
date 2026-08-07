# Agivar 实现研究与本地 Agent 基础

本文件记录对 `/Applications/Agivar.app` 的只读静态、逆向与受控动态分析结果，并将**可验证事实**转换为本地 Agent 的设计约束。它是行为与架构参考，不复制、反编译还原或复用 Agivar 的专有实现。

范围：仅讨论**本机 macOS Agent**。虚拟桌面与云桌面明确不在本项目范围内。

## 证据等级与边界

| 等级 | 含义 | 本次来源 |
|---|---|---|
| S | 静态证据：应用清单、打包依赖、JS 模块名 | `Info.plist`、`app.asar`、`package.json` |
| R | 逆向证据：公开原生符号、链接框架、源码字符串 | `libagivar_computer_use_macos.dylib`、`artifact_manifest.json` |
| D | 动态证据：运行中进程、文件类型、连接形态 | 2026-08-07 的只读 `ps`/`lsof`/目录观察 |

不读取用户对话、录屏、令牌或账号内容；不把静态字符串本身当成某项功能已实际被用户启用的证明。

## 已确认的 Agivar 架构

### 1. Electron 外壳负责交互和进程隔离

- [S] `Info.plist` 的主类为 `AtomApplication`，包内主进程为 `out/main/index.js`，预加载层为 `out/preload/index.js`。
- [D] 运行时包含浏览器进程、GPU 进程、Network Service 和多个 renderer 进程；renderer 加载 `app.asar`。
- [D] 进程打开了 ScreenCaptureKit 相关 Chromium 功能开关；应用数据位于 `~/Library/Application Support/agivar/`，可见缓存、会话存储、崩溃和 Sentry 队列目录。

**本项目结论**：UI 与高权限自动化 runtime 必须分层。UI 不直接拥有鼠标、键盘或文件写入能力；所有高权限动作走受校验的本地工具边界。

### 2. 它采用“结构化 UI + 视觉”的双通道观察

- [S] 权限声明要求屏幕录制和辅助功能权限。
- [R] 原生 ABI 提供 `get_state`、`inspect`、`screen_ax_trees`、`cursor_ax_element`、`front_window_app`、`capture_window`。
- [R] 原生库链接 `AppKit`、`ApplicationServices`、`CoreGraphics` 与 `ScreenCaptureKit`。

这表示 Agent 不只看截图：先读 macOS Accessibility（AX）元素树、当前窗口和指针元素；当 AX 不完整、Canvas/游戏类界面或语义冲突时，再用窗口截图作为视觉兜底。

**本项目决策**：观察工具按以下优先级实现：

```text
front_window + AX snapshot  →  targeted AX inspect  →  screenshot
```

每个观察结果必须带上 `timestamp`、前台 app 标识、窗口标识和屏幕/窗口坐标系，避免模型使用过期坐标。

### 3. 动作不是录制坐标的盲回放，而是受控工具调用

- [R] 原生 ABI 公开 `click_point`、`move_point`、`drag_point`、`key`、`scroll`、`open_app`、`bring_to_front` 和 `action`。
- [S] 主进程存在 `ToolRegistry`、`computer_use_trace` 和工具调用流；包内含 MCP SDK。
- [R] `drain_trace_events` 是原生层的公开接口。

**本项目决策**：模型只能输出声明式 tool call；runtime 负责坐标验证、应用/窗口约束、策略检查、执行和结果归档。最小工具契约：

```json
{
  "tool": "click | type | key | scroll | drag | open_app | observe",
  "target": {"bundle_id": "...", "window_id": 0, "ax_id": "..."},
  "args": {},
  "precondition": {"observation_id": "..."},
  "risk": "read | write | destructive"
}
```

`precondition.observation_id` 使操作绑定到一次新鲜观察；状态变化后必须重新观察。每次调用写入 append-only trace，记录请求、验证结果、执行结果和后续观察摘要。

### 4. 示教录制是多模态数据集，不是普通视频

- [S] 包含 `uiohook-napi`，并申请输入监控权限，说明可采集全局鼠标/键盘事件。
- [S] 录制栏存在 `voice_realtime_start`、`voice_realtime_pcm`、`voice_realtime_end`；应用申请麦克风权限。
- [S] 主进程有 `save_recording`、`recording_frame_meta`、`archive_original_dir`、`recording_upload_rz` 和 `processed_meta` 相关路径。
- [S] 存在 `VideoQAAgent`、`video_qa_tool` 与 `quick_task_distill`；`MAX_QA_ITERATIONS` 为 30。

可验证的产品模式是：录屏帧、时间、输入事件、语音/文字标注先落为可处理资料，再由视频问答和任务蒸馏生成可编辑任务。不能据此断言其具体模型、提示词或服务端处理细节。

**本项目决策**：录制阶段先做本地、可解释的事件账本：

```text
Recording = frame references + input events + annotations + environment fingerprint
TaskDraft = purpose + reusable steps + parameters + safety policy
```

第一版不上传原始录制；任务蒸馏先允许人工编辑和确认。视频/语音理解是后续增强，不是本地操作 Agent 的前置依赖。

### 5. 可靠性来自会话、检查点与可追踪性

- [R] 原生 ABI 提供 `create_session`、`end_session`、`lock_state` 和 trace drain。
- [S] UI/IPC 有暂停、恢复、停止、任务历史和录制继续相关能力。
- [S] 代码包含本地归档、处理后的元数据、同步队列和重试逻辑。

**本项目决策**：一次任务运行是持久化 session，不是一次性 LLM 请求。必须保存：任务输入、工具版本、观察快照摘要、动作 trace、检查点、暂停原因和最终结果。恢复时先重新观察，不直接重放未确认动作。

### 6. 隐私与网络必须默认可见

- [S] 包中包含 Sentry、PostHog、视频/对话预签名上传和 CDN 缩略图相关实现。
- [D] 本次运行的网络服务进程只显示到本机 `127.0.0.1:33331` 的已建立连接；该端口属于用户已运行的 `clash-ver` 代理，因此**不能由此推断 Agivar 的远端服务地址或上传内容**。

**本项目决策**：默认本地保存；每一类外发（模型、遥测、任务同步、附件）独立 opt-in，并在 UI 中展示目标、数据摘要和失败重试状态。绝不把键盘原文、密码字段、屏幕快照或录音静默上传。

## 本地 Agent 的分层蓝图

```text
SwiftUI / Electron UI
        │ IPC: typed request + event stream
Local Agent Runtime
  ├─ Policy engine        (risk / confirmation / allow-list)
  ├─ Session & trace      (SQLite + append-only events)
  ├─ Planner adapter      (local or configured LLM)
  ├─ Observation service  (AX-first, screenshot fallback)
  └─ Action service       (CGEvent / AX actions)
        │
macOS bridge (Swift)
  ├─ AXUIElement / ApplicationServices
  ├─ ScreenCaptureKit
  └─ CoreGraphics input events
```

硬规则：LLM 永远不直接执行系统调用；bridge 永远不信任来自 UI 或模型的坐标/窗口信息；策略引擎拥有最终拒绝权。

## 后续开发顺序

1. **工具与 trace 契约**：定义 session、observation、action、policy、checkpoint 的 schema，并写 round-trip 测试。
2. **AX-first 观察**：前台应用、窗口、可交互元素、截图；为每项数据提供 freshness 标识。
3. **受策略约束的动作**：点击、输入、快捷键、滚动、拖拽、打开应用；把 destructive/write 动作拆开确认。
4. **Agent 循环**：observe → plan → validate → act → observe；无进展时停止并报告，而非无限重试。
5. **示教与蒸馏**：事件账本、注释、任务草稿、人工确认；最后才加入多模态视频理解。

## 不采用的做法

- 不以绝对坐标录制回放作为主要自动化机制。
- 不让 renderer 或模型直接拥有 Accessibility/CGEvent 权限。
- 不默认启用外部上传、产品分析或错误报告。
- 不在本项目实现虚拟桌面、云桌面或远程桌面调度。
