<div align="center">

# PromptClarifier

### 先澄清需求，再生成真正可执行的提示词

把模糊、零散或缺少约束的想法，转换为结构清晰、可直接交给大模型执行的提示词；同时告诉你哪些信息已经明确、哪些仍需补充。

[下载浏览器扩展](https://github.com/lbexplorer/PromptClarifier/releases/latest) · [快速开始](#快速开始) · [功能特性](#功能特性) · [工作原理](#工作原理) · [开发指南](#开发指南)

[![Latest Release](https://img.shields.io/github/v/release/lbexplorer/PromptClarifier?display_name=tag&style=flat-square)](https://github.com/lbexplorer/PromptClarifier/releases/latest)
[![Extension Release](https://img.shields.io/github/actions/workflow/status/lbexplorer/PromptClarifier/extension-release.yml?style=flat-square&label=extension%20release)](https://github.com/lbexplorer/PromptClarifier/actions/workflows/extension-release.yml)
![Chrome MV3](https://img.shields.io/badge/Chrome-Manifest%20V3-4285F4?style=flat-square&logo=googlechrome&logoColor=white)
![LangGraph](https://img.shields.io/badge/Workflow-LangGraph-1C3C3C?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)

</div>

![PromptClarifier 在 ChatGPT 中展示优化结果](docs/浏览器扩展ui/3.png)

## 为什么需要 PromptClarifier

大模型的回答质量往往受输入质量限制，但用户通常不应该先学习一套复杂的“提示词工程”才能完成工作。PromptClarifier 把这部分工作放到后台：识别任务、提取关键需求、选择合适策略、生成提示词并进行本地规则检查。

你只需要输入原始想法，例如：

```text
根据上传的模板，把报告内容填进去，生成 doc 文件，要求保持格式
```

PromptClarifier 会输出两部分内容：

```text
优化后提示词
请严格依据上传的模板文件格式规范，将报告内容完整填充至模板内，
保持标题层级、字体、字号、段落间距和排版结构，并输出可直接下载的 DOC 文档。

需求澄清
已明确：任务目标、模板格式要求、输出文件类型。
仍需补充：文件命名要求、是否允许调整正文表述。
```

## 功能特性

| 能力 | 浏览器扩展 | Web 应用 |
|---|:---:|:---:|
| 优化原始提示词 | ✅ | ✅ |
| 提取已明确和待补充信息 | ✅ | ✅ |
| 自动识别任务类型并路由提示策略 | ✅ | ✅ |
| 复制优化结果 | ✅ | ✅ |
| 替换原输入并支持撤销 | ✅ | — |
| 选择基础、专业或规划模式 | 固定 `basic` | ✅ |
| 展示端到端优化耗时 | ✅ | — |

### ChatGPT 中的一键优化

- 按钮绑定当前输入框容器，在新对话、历史对话和回答生成页面保持稳定。
- 点击后读取当前输入，不读取聊天历史、网页正文或附件。
- 结果可复制、替换或关闭；替换不会自动发送，并提供一次撤销机会。
- 默认连接本地 FastAPI，也可以在设置页授权并使用 HTTPS 后端。
- Windows 本地增强模式可在后端未运行时自动启动服务；空闲 20 分钟后安全退出。

### 可解释的优化结果

除了最终提示词，PromptClarifier 还会分别展示：

- `confirmed`：从原始输入中已经确认的目标、约束和输出要求；
- `missing`：可能影响执行质量、但不应被模型擅自假设的信息。

缺失信息不会混入正式提示词，也不会阻止用户先使用当前优化结果。

## 快速开始

### 方式一：下载 Windows 完整包（推荐）

前往 [GitHub Releases](https://github.com/lbexplorer/PromptClarifier/releases/latest)，下载：

```text
PromptClarifier-windows-vX.Y.Z.zip
```

解压后按以下步骤安装：

1. 打开 `chrome://extensions`，开启“开发者模式”；
2. 点击“加载已解压的扩展程序”，选择 `PromptClarifier-vX.Y.Z/extension/dist`；
3. 双击 `安装Windows本地增强模式.bat`，然后在 Chrome 中重新加载扩展；
4. 打开 [ChatGPT](https://chatgpt.com/)，在输入框上方点击“优化提示词”。

完整包包含构建好的 Chrome 扩展、FastAPI 后端、Native Host 和一键脚本，不要求安装 Node.js。没有配置模型时可先使用 Mock 链路验证安装；调用真实模型前，请复制 `.env.example` 为 `.env` 并填写模型配置。

> Windows 本地增强模式只在当前用户范围注册，不需要管理员权限。项目目录移动后需要重新运行安装脚本。

### 方式二：下载轻量扩展包

如果已经运行兼容后端，或准备使用 HTTPS 后端，可下载：

```text
PromptClarifier-extension-vX.Y.Z.zip
```

解压后直接在 Chrome 中加载该目录。轻量包不包含后端，不能独立完成优化。

详细安装、包内容和故障排查见 [浏览器扩展安装与发布文档](docs/扩展安装与发布.md)。

### 方式三：运行本地 Web 应用

克隆项目后，Windows 用户可以直接双击：

```text
启动项目.bat
```

或在 PowerShell 中执行：

```powershell
git clone https://github.com/lbexplorer/PromptClarifier.git
cd PromptClarifier
Copy-Item .env.example .env
.\start-dev.ps1
```

启动完成后访问：

- Web 前端：`http://127.0.0.1:5173`
- 后端健康检查：`http://127.0.0.1:8000/health`
- 优化接口：`POST http://127.0.0.1:8000/api/optimize`

## 模型配置

API Key 只保存在后端 `.env`，不会写入扩展、浏览器存储或 Git 仓库。

<details>
<summary>展开查看 OpenAI-compatible 模型配置</summary>

```dotenv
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

- `LLM_PROVIDER=mock`，或缺少 `LLM_API_KEY` / `LLM_MODEL` 时，后端返回本地 Mock 结果。
- 其他 provider 通过 OpenAI-compatible `POST /chat/completions` 调用真实模型。
- 真实模型调用失败时接口返回错误，不会静默伪装为真实优化成功。
- `ENABLE_PRO_MODEL_ROUTING=true` 时，指定任务类型可以使用 `LLM_PRO_MODEL`。

</details>

## 工作原理

浏览器扩展固定使用快速 `basic` 模式，但不会绕过后端处理流程：

```text
ChatGPT 当前输入框
  → Chrome 内容脚本
  → Manifest V3 Service Worker
  → POST /api/optimize
  → LangGraph 优化链路
  → 结果浮层
```

后端当前主链路：

```text
原始输入
  → Mode / Task 检测
  → 需求结构化解析
  → 提示策略路由
  → 优化提示词生成
  → 本地 SelfCheck
  → 组装 optimized_prompt + clarification
```

`basic` 只固定优化深度和输出风格；后端仍会提取意图、约束、动作和输出要求，并根据任务类型选择工程、文档或通用提示策略。

## 安全与隐私

- 扩展只读取用户当前操作的 ChatGPT 输入框。
- 不读取聊天历史、网页正文、附件、Cookie 或账户信息。
- 不持久化原始提示词、优化结果或聊天内容。
- 模型 API Key 只存在于后端 `.env`。
- 扩展不包含远程脚本或 CDN 代码。
- Manifest 不申请 `tabs`、`cookies`、`scripting` 或全站内容读取权限。
- HTTPS 远程后端需要用户在设置页主动授权。

## 当前支持范围

| 项目 | 当前状态 |
|---|---|
| Chrome / Chromium Manifest V3 | 已支持 |
| ChatGPT `https://chatgpt.com/*` | 已支持 |
| Windows 本地后端自动启动 | 已支持，可选 |
| 自定义 HTTPS 后端 | 已支持，按需授权 |
| Claude / Gemini 页面注入 | 规划中 |
| 自动发送优化结果 | 不支持，避免误操作 |
| 账户、云同步和历史记录 | 暂未实现 |
| Chrome Web Store | 暂未发布 |

## 开发指南

### 技术栈

| 模块 | 技术 |
|---|---|
| Web 前端 | React + Vite |
| 浏览器扩展 | Chrome Manifest V3 + React + Vite + Shadow DOM |
| 后端 | FastAPI |
| 工作流 | LangGraph |
| 模型接口 | OpenAI-compatible Chat Completions |
| 本地增强 | Chrome Native Messaging + C# Host |

### 项目结构

```text
PromptClarifier/
├── backend/          # FastAPI、LangGraph、提示策略和测试
├── frontend/         # 本地 Web 应用
├── extension/        # Chrome Manifest V3 扩展
├── native-host/      # Windows Native Messaging Host
├── docs/             # 设计、计划、开发记录和安装文档
├── start-dev.ps1     # Web 前后端开发启动器
└── 构建浏览器扩展.bat
```

### 手动启动

后端：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

前端：

```powershell
cd frontend
npm install
npm run dev
```

扩展开发预览：

```powershell
cd extension
npm ci
npm run dev
```

访问 `http://127.0.0.1:5173/preview.html` 可以检查扩展等待、优化中、结果和替换状态。

### 测试与构建

```powershell
# 后端测试
cd backend
python -m unittest discover -s tests

# Web 前端构建
cd ..\frontend
npm run build

# 扩展测试与生产构建
cd ..\extension
npm test
npm run build

# Native Host 验证
cd ..
powershell -NoProfile -ExecutionPolicy Bypass -File .\native-host\verify.ps1
```

从源码生成可发布 ZIP：

```powershell
.\构建浏览器扩展.bat
```

产物会生成在本地 `artifacts/`，该目录不会提交到 Git。

## API 示例

```http
POST /api/optimize
Content-Type: application/json
```

```json
{
  "raw_prompt": "帮我把研究计划写得更清楚",
  "mode": "basic"
}
```

扩展会使用响应中的：

- `optimized_prompt`
- `clarification.confirmed`
- `clarification.missing`
- `mode`、`model` 和 `task_type`

## 文档

| 文档 | 内容 |
|---|---|
| [扩展安装与发布](docs/扩展安装与发布.md) | 下载包、Chrome 加载和维护者发布流程 |
| [浏览器扩展开发计划](docs/浏览器扩展开发计划.md) | 架构边界、阶段任务与验收标准 |
| [项目规划](docs/项目规划.md) | 当前阶段和后续路线 |
| [开发记录](docs/开发记录.md) | 已完成内容、验证结果和遗留问题 |

## Roadmap

- [x] 本地 Web MVP
- [x] LangGraph 快速优化主链路
- [x] ChatGPT Chrome 扩展
- [x] Windows 本地增强模式与安全生命周期
- [x] GitHub Release 可下载扩展包
- [ ] 扩展更多 AI 对话站点
- [ ] 历史记录与收藏
- [ ] 多模型管理界面
- [ ] Chrome Web Store 发布评估

## 参与项目

欢迎通过 [Issues](https://github.com/lbexplorer/PromptClarifier/issues) 报告问题或提出建议。提交代码前，请保持改动聚焦，并运行对应模块的测试与构建检查。

如果这个项目对你有帮助，欢迎 Star，让更多需要需求澄清和提示词优化的人看到它。
