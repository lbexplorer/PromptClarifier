# code_TASK.md

## 当前阶段

阶段 1：MVP 主流程开发

## 当前任务

初始化项目结构，并完成 FastAPI 后端 Mock 接口。

## 任务目标

搭建后端基础结构，实现 `POST /api/optimize` 接口，暂时返回 Mock 数据，为后续前端联调做准备。

## 开发要求

1. 创建或整理基础目录：`backend/`、`frontend/`、`docs/`。
2. 在 `backend/` 中搭建 FastAPI 项目。
3. 实现 `POST /api/optimize` 接口。
4. 请求体包含：
   - `raw_prompt`
   - `mode`，默认 `auto`
5. 响应体包含：
   - `task_type`
   - `optimized_prompt`
   - `clarification`
   - `full_text`
6. 当前只返回 Mock 数据，不接入真实大模型。
7. 添加 `backend/requirements.txt`。
8. 添加 `backend/.env.example`。
9. 添加必要的 `.gitignore`。
10. 创建或更新 `docs/项目规划.md` 和 `docs/开发记录.md`。

## 本次不做

- 不做前端页面。
- 不接入真实大模型 API。
- 不做数据库。
- 不做历史记录。
- 不做登录注册。
- 不做浏览器插件。
- 不做多模型切换。

## 验收标准

1. 后端可以正常启动。
2. `POST /api/optimize` 可以返回 Mock JSON。
3. 响应结果包含 `task_type`、`optimized_prompt`、`clarification`、`full_text`。
4. 空输入有合理错误提示。
5. `.env` 不会被提交到 Git。
6. `docs/开发记录.md` 已记录本次开发内容。

## 推荐测试方式

启动后端：

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

测试接口：

```powershell
Invoke-RestMethod `
  -Uri "http://localhost:8000/api/optimize" `
  -Method POST `
  -ContentType "application/json" `
  -Body '{"raw_prompt":"根据模板把报告内容填进去，生成 doc 文件，保持格式","mode":"auto"}'
```

## 完成后输出

请说明：

1. 修改文件列表；
2. 后端启动方式；
3. 接口测试方式；
4. 验证结果；
5. 遗留问题；
6. 下一步建议。