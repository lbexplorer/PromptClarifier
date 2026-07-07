# Requirement Parser Template

本文记录 Phase 2 引入的需求解析模板。实际运行模板位于：

```text
backend/app/prompts/parser/requirement_parser.md
```

## 目标

Requirement Parser Agent 在提示词生成前，从用户原始提示词中抽取轻量上下文槽位，减少路径、术语、约束、动作和原文句子在基础优化中丢失的风险，同时避免把完整解析 JSON 注入生成阶段。

## 字段模板

```json
{
  "intent": "用户要完成的核心目标",
  "task_type": "simple_task | document_task | engineering_task | structured_task | question",
  "key_facts": [
    {
      "key": "简短字段名",
      "value": "必须保留的关键信息",
      "role": "target | term | location | global_context | exact_text | constraint | other",
      "source_text": "原文证据片段",
      "preserve": "exact | meaning | optional",
      "importance": "high | medium | low"
    }
  ],
  "actions": [
    {
      "type": "insert_text | modify_text | analyze | verify | generate | compare | check | other",
      "target": "动作对象",
      "position": "动作位置",
      "content": "动作内容或需要插入/保留/引用的原句",
      "preserve": "exact | meaning | optional"
    }
  ],
  "constraints": [
    {
      "type": "workflow | prohibition | quality | scope | format | compatibility | other",
      "value": "约束内容",
      "importance": "high | medium | low"
    }
  ],
  "outputs": ["用户期望的输出、交付物或结果形式"],
  "variables": [
    {
      "key": "theme | style | role | output_format | other",
      "value": "可替换变量值",
      "source_text": "原文证据片段"
    }
  ],
  "missing": [
    {
      "field": "缺失字段",
      "level": "blocking | optional",
      "question": "需要向用户确认的问题"
    }
  ],
  "summary": "不超过 120 字的抽取摘要"
}
```

## 模板规则

- 只抽取用户原文中已经出现的信息，不编造、扩写或推测事实。
- 路径、文件名、代码、原句、章节编号、专有术语优先进入 `key_facts`，并设置 `preserve=exact`。
- 用户要求插入、保留、引用的原句放入 `actions.content`。
- 动作进入 `actions`；流程、限制、禁止事项和质量要求进入 `constraints`。
- 可替换主题、风格、角色、输出格式进入 `variables`。
- 缺失信息进入 `missing`，并区分 `blocking` 与 `optional`；optional missing 不阻断基础优化。
- 输出必须是 JSON，不返回 Markdown 或解释文字。

## 样例

### 样例 1：代码任务

原始提示词：

```text
请修改 backend\app\services\auth_service.py 中的 validate_token 函数，修复错误 Invalid token signature，必须保持现有 API 兼容，完成后运行 pytest tests/test_auth.py。
```

解析结果示例：

```json
{
  "intent": "修改 validate_token 函数并修复错误",
  "task_type": "engineering_task",
  "key_facts": [
    {
      "key": "target_path",
      "value": "backend\\app\\services\\auth_service.py",
      "role": "target",
      "source_text": "backend\\app\\services\\auth_service.py",
      "preserve": "exact",
      "importance": "high"
    },
    {
      "key": "function",
      "value": "validate_token",
      "role": "term",
      "source_text": "validate_token",
      "preserve": "exact",
      "importance": "high"
    },
    {
      "key": "error",
      "value": "Invalid token signature",
      "role": "term",
      "source_text": "错误 Invalid token signature",
      "preserve": "exact",
      "importance": "high"
    }
  ],
  "actions": [
    {
      "type": "modify_text",
      "target": "validate_token 函数",
      "position": "",
      "content": "修改 validate_token 函数，修复错误 Invalid token signature",
      "preserve": "meaning"
    }
  ],
  "constraints": [
    {
      "type": "compatibility",
      "value": "必须保持现有 API 兼容",
      "importance": "high"
    },
    {
      "type": "workflow",
      "value": "完成后运行 pytest tests/test_auth.py",
      "importance": "high"
    }
  ],
  "outputs": [],
  "variables": [],
  "missing": [],
  "summary": "修改 validate_token 函数并修复错误；保持 API 兼容；完成后运行测试"
}
```

### 样例 2：文档任务

原始提示词：

```text
请根据 C:\Reports\Q2_summary.docx 整理成 Markdown，总结背景、风险和下一步，保留原有编号，不要改变事实。输出格式：Markdown 表格。
```

解析结果示例：

```json
{
  "intent": "将文档整理为 Markdown 总结",
  "task_type": "document_task",
  "key_facts": [
    {
      "key": "target_path",
      "value": "C:\\Reports\\Q2_summary.docx",
      "role": "target",
      "source_text": "C:\\Reports\\Q2_summary.docx",
      "preserve": "exact",
      "importance": "high"
    }
  ],
  "actions": [
    {
      "type": "generate",
      "target": "Markdown 总结",
      "position": "",
      "content": "整理成 Markdown，总结背景、风险和下一步",
      "preserve": "meaning"
    }
  ],
  "constraints": [
    {
      "type": "quality",
      "value": "保留原有编号",
      "importance": "high"
    },
    {
      "type": "prohibition",
      "value": "不要改变事实",
      "importance": "high"
    }
  ],
  "outputs": ["Markdown 表格"],
  "variables": [
    {
      "key": "output_format",
      "value": "Markdown 表格",
      "source_text": "输出格式：Markdown 表格"
    }
  ],
  "missing": [],
  "summary": "根据指定文档生成 Markdown 表格总结，并保留编号和事实"
}
```
