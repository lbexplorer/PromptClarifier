# PromptClarifier：AI 需求澄清与提示词优化助手

## 项目简介

PromptClarifier 是一个面向日常 AI 使用场景的需求澄清与提示词优化工具。

它用于将用户输入的模糊、混乱、不完整的原始需求，优化为更清晰、简洁、可执行的 AI 提示词，并同时指出当前需求中可能遗漏的信息。将模糊需求转化为清晰、可执行、带有合适提示策略的 AI 指令。帮助用户提升与大模型交互的稳定性和执行效果。

本项目适合用于 ChatGPT、Claude、豆包、Codex 等 AI 工具的提示词优化场景。

当前版本进入第二阶段稳定版：前端输入原始需求并手动选择优化方向，调用后端 `POST /api/optimize`，后端可通过 `.env` 接入 OpenAI-compatible 大模型服务，返回真实提示词优化结果和需求澄清；未配置模型时仍可使用 Mock 结果进行本地调试。后端已拆分稳定的模式提示词模板，并会根据内部任务类型追加工程、文档等增强模板。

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
```

说明：

- `LLM_PROVIDER=mock` 或缺少 `LLM_API_KEY` / `LLM_MODEL` 时，后端使用本地 Mock 结果。
- 其他 `LLM_PROVIDER` 值会按 OpenAI-compatible `POST /chat/completions` 调用真实模型。
- 真实模型已配置但调用失败时，接口返回 `502`，前端会展示错误，避免误把 Mock 回退当作真实接入成功。
- `ENABLE_PRO_MODEL_ROUTING=true` 时，命中 `PRO_MODEL_TASK_TYPES` 的任务会使用 `LLM_PRO_MODEL`。

### 1. 一键启动（推荐开发）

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

### 4. 验证命令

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

## 核心功能

| 功能 | 说明 |
|---|---|
| 原始需求输入 | 输入需要优化的原始提示词或任务描述 |
| 优化方式选择 | 手动选择自动判断、基础优化、专业改写、步骤规划 |
| 提示词优化 | 生成更清晰、可复制使用的优化后提示词 |
| 需求澄清 | 输出已明确的信息和仍需补充的信息 |
| 模式切换 | 前端将选择的 `mode` 传给后端，后端按优化方式加载对应提示词模板 |
| 一键复制 | 支持复制完整结果或仅复制优化后提示词 |

## 优化方式

当前版本先不做复杂自动任务分类，由用户在前端选择优化方式。工程任务、文档任务等类型不作为主选项展示，后端保留轻量内部识别能力，便于后续模板增强。

| 前端选项 | `mode` | 说明 | 后端模板 |
|---|---|---|---|
| 自动判断 | `auto` | 自动选择合适的优化方式 | `basic_clarify.md` |
| 基础优化 | `basic` | 适合快速的日常优化，消除模糊表达，补充关键信息 | `basic_clarify.md` |
| 专业改写 | `professional` | 将宽泛需求改写为专业、可执行、可验收的指令 | `professional_rewrite.md` |
| 步骤规划 | `planning` | 把复杂需求拆成阶段、步骤、交付物与验收标准 | `step_planning.md` |

兼容旧 mode：`concise` 会映射到 `basic_clarify.md`，`structured` 会映射到 `professional_rewrite.md`。如果指定模板不存在，后端会回退到 `basic_clarify.md`，并在服务器日志中输出 warning 和 error，便于开发调试时快速定位模板缺失。

真实大模型调用会通过 `build_messages(raw_prompt, mode, task_type)` 构建 OpenAI-compatible `messages`：`system` 读取 `system_prompt.md`，`user` 由模式模板、可选任务增强模板和用户上下文 JSON 组成。当前可选任务增强模板包括 `engineering_task.md` 和 `document_task.md`，仅作为后端内部增强逻辑，不作为前端主选项展示。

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

第一阶段 MVP 采用：

| 模块 | 技术 |
|---|---|
| 前端 | React + Vite |
| 后端 | FastAPI |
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
├── docs/
└── README.md
```

## 当前开发目标

当前阶段优先实现最小可用版本：

```text
输入原始需求
→ 手动选择优化方向
→ 输出优化后提示词
→ 输出需求澄清
→ 支持一键复制
```

第一版暂不实现用户登录、历史记录、浏览器插件、多模型对比等复杂功能。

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
4. 开发浏览器插件，直接优化网页输入框内容；
5. 扩展为 CLI 工具或 Codex / Claude Code 辅助工具。

## 文档说明

详细开发方案、模块划分、接口设计、测试用例和阶段规划见：

```text
项目开发文档.md
docs/项目开发文档.md
```

README 仅用于快速了解项目定位、启动方式、核心功能和运行状态。
