# PromptClarifier：AI 需求澄清与提示词优化助手

## 项目简介

PromptClarifier 是一个面向日常 AI 使用场景的需求澄清与提示词优化工具。

它用于将用户输入的模糊、混乱、不完整的原始需求，优化为更清晰、简洁、可执行的 AI 提示词，并同时指出当前需求中可能遗漏的信息。将模糊需求转化为清晰、可执行、带有合适提示策略的 AI 指令。帮助用户提升与大模型交互的稳定性和执行效果。

本项目适合用于 ChatGPT、Claude、豆包、Codex 等 AI 工具的提示词优化场景。

当前版本包含稳定的本地 Web 应用和 Chrome 浏览器扩展 MVP。Web 前端支持手动选择优化方向；浏览器扩展首期仅支持 ChatGPT，在当前输入框上方提供右对齐的 `basic` 快速优化按钮，窄输入区域自动降级为图标按钮。两端均复用 `POST /api/optimize`，后端通过 LangGraph 完成 mode/task 检测、需求解析、策略路由、提示词生成、本地 SelfCheck 和响应组装，并保持现有 API 响应结构。后端可通过 `.env` 接入 OpenAI-compatible 大模型服务；未配置模型时仍可使用 Mock 结果调试。

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+
- npm

### 0. 配置大模型

复制项目根目录的 `.env.example` 为 `.env`，并填写实际模型参数：

```powershell
Copy-Item .env.example .env
```

核心配置：

```text
LLM_PROVIDER=deepseek
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=your_api_key
LLM_MODEL=your_default_model
LLM_PRO_MODEL=your_pro_model
LLM_TEMPERATURE=0.3
LLM_MAX_TOKENS=1500
LLM_TIMEOUT=90
ENABLE_PRO_MODEL_ROUTING=false
PRO_MODEL_TASK_TYPES=structured_task,engineering_task

# 可选：LangSmith 调试追踪
LANGSMITH_TRACING=false
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=prompt-clarifier
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
```

说明：

- `LLM_PROVIDER=mock` 或缺少 `LLM_API_KEY` / `LLM_MODEL` 时，后端使用本地 Mock 结果。
- 其他 `LLM_PROVIDER` 值会按 OpenAI-compatible `POST /chat/completions` 调用真实模型。
- 真实模型已配置但调用失败时，接口返回 `502`，前端会展示错误，避免误把 Mock 回退当作真实接入成功。
- `ENABLE_PRO_MODEL_ROUTING=true` 时，命中 `PRO_MODEL_TASK_TYPES` 的任务会使用 `LLM_PRO_MODEL`。
- `LANGSMITH_API_KEY` 配置后可开启 LangSmith 调试追踪；若只填写 API key 且未显式设置 `LANGSMITH_TRACING=false`，后端会自动启用 tracing，并默认使用 `prompt-clarifier` 项目名。
- 快速优化统一使用 `/api/optimize` 完整响应，不再默认使用流式输出；LangSmith 记录摘要化输入、输出、节点耗时和关键决策，避免分段 token 日志干扰调试。

### 1. 一键启动（推荐开发）

Windows 下可直接双击项目根目录的：

```text
启动项目.bat
```

该脚本会调用 `start-dev.ps1`，分别打开后端和前端终端窗口。

在项目根目录执行：

```powershell
.\start-dev.ps1
```

默认会同时启动后端和前端，并分别打开独立终端窗口，便于查看各自日志。

也可以按需只启动其中一端：

```powershell
.\start-dev.ps1 -Target backend
.\start-dev.ps1 -Target frontend
```

如果本机 PowerShell 执行策略阻止脚本运行，可使用：

```powershell
powershell -ExecutionPolicy Bypass -File .\start-dev.ps1
```

脚本会在缺少 `backend/.venv` 或 `frontend/node_modules` 时执行基础依赖安装。若只想启动已有环境，可加：

```powershell
.\start-dev.ps1 -SkipInstall
```

### 2. 手动启动后端

在第一个终端执行：

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

后端默认地址：

```text
http://127.0.0.1:8000
```

可用浏览器或接口工具验证：

```text
GET http://127.0.0.1:8000/health
POST http://127.0.0.1:8000/api/optimize
```

`/health` 不只检查端口，还返回稳定服务身份和受管状态：

```json
{
  "status": "ok",
  "service": "promptclarifier",
  "managed": false,
  "active_requests": 0,
  "idle_remaining_seconds": null
}
```

`POST /api/optimize` 请求示例：

```json
{
  "raw_prompt": "根据上传的模板，把报告内容填进去，生成 doc 文件，保持格式",
  "mode": "auto"
}
```

### 3. 手动启动前端

在第二个终端执行：

```bash
cd frontend
npm install
npm run dev
```

前端默认地址：

```text
http://127.0.0.1:5173
```

打开该地址后，即可输入原始需求、选择优化方向、点击优化，并复制完整结果或仅复制优化后提示词。

前端已在 `frontend/vite.config.js` 中配置 `/api` 代理到本地 FastAPI 后端：

```text
/api -> http://127.0.0.1:8000
```

因此本地联调时需要同时保持后端和前端运行。

### 4. 安装并加载浏览器扩展

#### 4.1 从 GitHub Release 安装（普通用户推荐）

Windows 用户可打开 [GitHub Releases](https://github.com/lbexplorer/PromptClarifier/releases)，下载最新版：

```text
PromptClarifier-windows-vX.Y.Z.zip
```

该完整包已经包含构建好的 Chrome 扩展、FastAPI 后端、Native Host 和一键启动脚本，不要求用户安装 Node.js。解压后：

1. 打开 `chrome://extensions`，开启“开发者模式”；
2. 点击“加载已解压的扩展程序”；
3. 选择完整包中的 `PromptClarifier-vX.Y.Z/extension/dist`；
4. 根据需要复制 `.env.example` 为 `.env` 并配置模型；未配置时可使用 Mock 链路验证安装；
5. 双击 `安装Windows本地增强模式.bat`，然后在 Chrome 中重新加载一次扩展；
6. 打开 `https://chatgpt.com/`，点击输入框上方的“优化提示词”。

Release 同时提供轻量包：

```text
PromptClarifier-extension-vX.Y.Z.zip
```

轻量包只包含扩展本身，解压后直接选择该目录加载。它适用于已经单独运行本地后端，或准备在扩展设置页配置 HTTPS 后端的用户；没有可用后端时，扩展无法完成优化。

#### 4.2 从源码一键构建

从 GitHub 下载或克隆源码后，Windows 用户可直接双击：

```text
构建浏览器扩展.bat
```

脚本会在需要时安装扩展依赖，执行测试过的生产构建和 Manifest 权限检查，并生成：

```text
extension/dist
artifacts/PromptClarifier-extension-vX.Y.Z.zip
artifacts/PromptClarifier-windows-vX.Y.Z.zip
```

源码构建需要 Node.js 18+；`extension/dist` 和 `artifacts` 都是可重复生成的本地产物，因此不会提交到 Git。

也可以手动执行：

```powershell
cd extension
npm ci
npm run build
powershell -ExecutionPolicy Bypass -File scripts/package-extension.ps1
```

然后在 Chrome 中加载项目中的 `extension/dist`。

#### 4.3 后端与 Windows 本地增强模式

扩展提供三种后端状态，Windows 本地增强模式是可选能力，不是唯一运行方式：

1. 本地后端已经运行：扩展直接调用，不触发本地启动器；
2. 已安装 Windows 本地增强模式但后端未运行：点击“优化提示词”后自动后台启动无热重载的单进程后端，健康检查通过后继续本次优化；
3. 未安装本地增强模式：扩展提示运行一次安装程序，用户仍可手动启动本地后端或配置 HTTPS 后端。

推荐首次构建并加载扩展后，双击一次：

```text
安装Windows本地增强模式.bat
```

安装脚本在当前用户范围注册 Native Messaging Host，不需要管理员权限。安装后在 `chrome://extensions` 中重新加载一次扩展；此后本地后端未运行时会由扩展自动启动。自动启动的后端连续空闲 20 分钟后会退出；正在执行的优化请求不会被空闲计时或手动停止中断。设置页提供“停止本地后端”，活动请求存在时会拒绝停止；空闲时只停止扩展记录并校验过的受管进程，不会停止用户手动启动的后端。项目目录移动后需要重新运行安装脚本。可通过 `卸载Windows本地增强模式.bat` 移除该能力。

如果不安装本地增强模式，仍可手动双击：

```text
启动扩展后端.bat
```

该脚本只启动 FastAPI 后端，不启动 Web 前端。缺少 `backend/.venv` 时会自动创建虚拟环境，缺少后端依赖时会自动安装。使用扩展期间请保持新打开的后端终端窗口运行。

扩展默认连接 `http://127.0.0.1:8000`。自动启动、空闲退出和手动停止只适用于扩展启动的默认本地实例；如需连接远程服务，可在扩展详情中打开设置页，配置并授权 HTTPS 后端地址。扩展不保存提示词、聊天内容或模型 API Key。由于增加了可选的 Windows 本地增强能力，Manifest 会声明 `nativeMessaging` 权限，但内容脚本不能直接执行本地命令。

优化成功后，结果浮层会显示从点击“优化提示词”到收到有效结果的总体耗时。该时间包含输入读取、Native Host 自动启动、健康检查轮询、后端优化和扩展消息返回，不由后端持久化。

开发用 UI 状态预览：

```powershell
cd extension
npm run dev
```

打开 `http://127.0.0.1:5173/preview.html` 可检查等待、优化中、结果和已替换四种状态。

### 5. 验证命令

后端单元测试：

```bash
cd backend
python -m unittest discover -s tests
```

前端构建检查：

```bash
cd frontend
npm run build
```

扩展测试和构建检查：

```bash
cd extension
npm test
npm run build
```

Windows Native Host 源码和安装脚本检查：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\native-host\verify.ps1
```

## 核心功能

| 功能 | 说明 |
|---|---|
| 原始需求输入 | 输入需要优化的原始提示词或任务描述 |
| 优化方式选择 | 手动选择自动判断、基础优化、专业改写、步骤规划 |
| 需求结构化解析 | 生成前抽取意图、约束、动作、输出、路径、术语和原文句子 |
| 提示词优化 | 生成更清晰、可复制使用的优化后提示词 |
| 需求澄清 | 输出已明确的信息和仍需补充的信息 |
| 模式切换 | 前端将选择的 `mode` 传给后端，后端按优化方式加载对应提示词模板 |
| 一键复制 | 支持复制完整结果或仅复制优化后提示词 |
| ChatGPT 浏览器扩展 | 读取当前输入框，快速优化并支持替换、复制、关闭和撤销 |

## 优化方式

Web 前端由用户选择优化方式，浏览器扩展首期固定使用 `basic`。手动 mode 锁定优化深度，但后端仍会识别 `task_type`；Requirement Parser 完成后，PromptStrategyRouter 会选择工程分析、工程实现、文档或通用结构化 task adapter 及输出形态。`auto` 还可根据输入转换为具体的 `basic`、`professional` 或 `planning`。

| 前端选项 | `mode` | 说明 | 后端模板 |
|---|---|---|---|
| 自动判断 | `auto` | 自动转换为合适的具体优化方式 | 先解析为具体 mode |
| 基础优化 | `basic` | 适合快速的日常优化，输出一段式、轻量、直接可用的提示词 | `prompts/modes/basic/system.md` |
| 专业改写 | `professional` | 生成更完整、结构化、可直接执行的专业任务提示词 | `prompts/modes/professional/system.md` |
| 步骤规划 | `planning` | 把复杂需求拆成阶段、步骤、交付物与验收标准 | `prompts/modes/planning/system.md` |

兼容旧 mode：`concise` 会映射到 `basic`，`structured`、`codex`、`document` 会映射到 `professional`。如果指定模板不存在，后端会回退到 `prompts/modes/basic/system.md`，并在服务器日志中输出 warning 和 error，便于开发调试时快速定位模板缺失。

真实大模型调用会通过分层 section 构建 OpenAI-compatible `messages`：`system` 由通用 `system_prompt.md`、当前 mode 的 `system.md` 和路由选中的 task adapter 组成；`user` 包含 `prompts/user/runtime_instructions.md`、结构化需求上下文、原始输入和运行时上下文 JSON。

`optimized_prompt` 是正式可复制使用的优化后提示词，不应包含“请先提供”“需要补充”等面向当前用户的追问；缺失材料、待确认事项和补充输入统一放入 `clarification.missing` 并在页面的“需求澄清”区域展示。

基础优化与专业改写的定位不同：基础优化保持简短的一段式提示词，不展开多项专业维度；专业改写会补足角色、处理对象、改写要求、约束边界和输出要求，形成可直接提交给模型执行的完整任务提示词。

## 输出示例

### 原始需求

```text
根据上传的模板，把报告内容填进去，生成 doc 文件，要求保持格式
```

### 优化结果

```text
【优化后提示词】
请严格依据上传的模板文件格式规范，将报告内容完整填充至模板内，尽量保持模板原有标题层级、字体样式、字号、行间距、段落间距、对齐方式和排版结构，不改动模板固定文字，并输出格式规范、可直接下载的 DOC 文档。

【需求澄清】
已明确：任务目标、模板格式要求、输出文件类型。
仍需补充：文件命名要求、是否允许调整正文表述。
```

## 技术栈

当前版本采用：

| 模块 | 技术 |
|---|---|
| 前端 | React + Vite |
| 浏览器扩展 | Chrome Manifest V3 + React + Vite + Shadow DOM |
| 后端 | FastAPI |
| 工作流编排 | LangGraph |
| 调试追踪 | LangSmith 摘要 trace，可通过 `.env` 开启 |
| 模型调用 | OpenAI-compatible Chat Completions，未配置时回退 Mock |
| 配置管理 | `.env` |
| 部署方式 | 本地运行，后续可 Docker 化 |

## 项目结构

```text
prompt-clarifier/
├── .env.example
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── graphs/
│   │   ├── schemas/
│   │   └── services/
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   └── styles/
│   ├── package.json
│   └── vite.config.js
├── extension/
│   ├── public/manifest.json
│   ├── src/background/
│   ├── src/content/
│   ├── src/options/
│   └── package.json
├── docs/
└── README.md
```

## 当前开发目标

当前 Web 和浏览器扩展分别提供以下主链路：

```text
输入原始需求
→ 手动选择优化方向
→ 输出优化后提示词
→ 输出需求澄清
→ 支持一键复制

ChatGPT 当前输入框
→ basic 快速优化
→ 展示提示词和需求澄清
→ 替换、复制、关闭或撤销
```

浏览器扩展首期暂不支持其他 AI 站点、自动发送、模式菜单、账户同步或 Chrome Web Store 发布。

## 适用场景

PromptClarifier 可用于以下场景：

- 日常 AI 提问优化；
- ChatGPT / Claude / 豆包提示词改写；
- Codex / Claude Code 开发任务描述优化；
- Word、PDF、PPT 等文档处理任务描述优化；
- 论文润色、翻译、降重等学术任务提示词优化；
- 图片、图表、页面优化等多模态任务需求澄清。

## 核心设计思路

PromptClarifier 当前优先降低用户选择成本：前端只展示优化方式，用户不用先判断任务属于工程、文档或其他类型。

基础优化强调需求澄清，输出一段式优化后提示词，并明确“已明确的信息”和“仍需补充的信息”。

后端仍保留轻量任务类型识别，例如 `engineering_task`、`document_task`，但这些只作为内部增强信息，不作为前端主选择项。

## 后续规划

后续可逐步扩展：

1. 增加历史记录与收藏功能；
2. 增加文档任务、Codex 任务、PPT 任务、论文任务等专用模板；
3. 支持多模型切换；
4. 扩展 Claude、Gemini 等站点适配，并评估 Chrome Web Store 发布；
5. 扩展为 CLI 工具或 Codex / Claude Code 辅助工具。

## 文档说明

详细开发方案、模块划分、接口设计、测试用例和阶段规划见：

```text
项目开发文档.md
docs/项目开发文档.md
docs/浏览器扩展开发计划.md
```

README 仅用于快速了解项目定位、启动方式、核心功能和运行状态。
