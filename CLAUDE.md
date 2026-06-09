# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 当前状态

这是一个**尚未开始编码的新项目**。仓库目前只包含文档：

- `README.md` — 项目定位、核心功能、技术栈概览。
- `项目开发文档.md` — 完整开发规范（需求、架构、接口、分类规则、提示词模板、阶段计划、测试用例）。**这是实现 MVP 的权威依据**，动手前先读它。

注意：`README.md` 引用的路径是 `docs/项目开发文档.md`，但该文件实际在仓库根目录。

## 项目本质

PromptClarifier 是需求澄清与提示词优化工具：把用户模糊/混乱的原始需求，改写为清晰、简洁、可执行的 AI 提示词，并指出缺失信息。

核心约束（贯穿所有提示词模板，违反即偏离产品目标）：

- **保留用户原意**，不改变任务目标。
- **绝不脑补**用户未提供的信息（文件名、路径、技术栈等）；不确定的内容只能放进“仍需补充”，不能写进优化后提示词。
- 简单任务用**一段式精炼改写**，不扩写；复杂任务才用结构化说明。
- “需求澄清”中“仍需补充”项**不超过 3—5 项**。

## 计划架构（来自开发文档第 6—7 节）

请求流：`React 前端 → FastAPI /api/optimize → 任务分类 → 提示词优化 → LLM 调用 → 大模型 API`

目录结构：`backend/`（FastAPI）+ `frontend/`（React + Vite）。后端分层强制分离：

- `backend/app/api/` — 路由（不写复杂业务逻辑）
- `backend/app/services/` — `task_classifier.py`（分类）、`prompt_optimizer.py`（编排）、`llm_client.py`（模型调用，便于换供应商）
- `backend/app/schemas/` — 请求/响应数据结构
- `backend/app/prompts/` — 提示词模板，**与业务代码分离**（每种模式一个 .md 文件）

## 两个最关键的领域机制

理解这两点需要交叉阅读文档多个章节，是本项目的核心，不要简化掉：

### 1. 任务分类与优先级（文档第 9 节）

按关键词命中判定任务类型，**优先级从高到低固定为**：
`engineering_task（工程）> document_task（文档）> structured_task（结构化）> simple_task（简单）> question（普通问题）`

工程信号（代码/项目/文件/运行/报错/终端/测试/接口/Codex/Claude Code）和文档信号（模板/Word/docx/PDF/格式/字体/排版/可下载）优先级高，是因为它们对“修改范围+验证”和“格式约束”更敏感。第一版用规则分类即可，后续再加模型判断。

### 2. 模式 × 输出模板（文档第 4.2、第 10 节）

模式：`auto`（默认，自动判断）、`concise`、`structured`、`codex`、`document`。第一版至少实现 auto/concise/structured。每个任务类型对应不同输出骨架（结构化任务保留“角色/任务/要求”结构；工程任务必含“验证要求”；文档任务强调格式/模板/输出文件）。

**固定输出格式**（前端依赖此格式解析，不可随意改）：

```
【优化后提示词】
……

【需求澄清】
已明确：……
仍需补充：……
```

## API 契约（文档第 8 节）

`POST /api/optimize` 请求 `{ raw_prompt: string(必填), mode: string(默认 auto) }`

响应 `{ task_type, optimized_prompt, clarification: { confirmed[], missing[] }, full_text }`

错误：空输入 → `raw_prompt cannot be empty`；模型失败 → `LLM service unavailable`。

## 配置

密钥只放后端 `.env`（不提交，须在 `.gitignore` 中），前端只调用本地后端、不直接持有 API Key。环境变量：`LLM_PROVIDER` / `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`。

## 命令（项目脚手架搭好后适用）

后端依赖：`fastapi uvicorn python-dotenv pydantic requests`（用 OpenAI SDK 时加 `openai`）。

```bash
# 后端（在 backend/ 下）
pip install -r requirements.txt
uvicorn app.main:app --reload

# 前端
npm create vite@latest frontend -- --template react   # 仅首次脚手架
cd frontend && npm install && npm run dev
```

测试框架尚未确定；新增分类逻辑/优化逻辑时按文档第 13 节的四类用例（简单/结构化/文档/工程）补测试。

## 推荐实现顺序（文档第 17 节）

搭 FastAPI 后端 → 实现 `/api/optimize` → 接入大模型 → 搭 React 前端（输入/输出/模式/复制）→ 加规则分类器 → 拆分提示词模板 → 补测试。先跑通主流程并验证优化质量，再加功能。
