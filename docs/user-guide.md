# 用户指南

本指南展示如何用同一平台评测不同智能体。示例默认 API 地址为 `http://127.0.0.1:8000`。

## 1. 注册智能体

智能体差异通过配置与适配器协议隔离。内置 `echo` 协议用于演示，可通过 `register_runner` 注册自定义协议。

```json
POST /agents
{
  "id": "agent-a",
  "version": "v1",
  "protocol": "echo",
  "parameters": { "prefix": "A:", "cost": 0.02 },
  "input_mapping": { "prompt": "input" },
  "output_mapping": { "output": "text", "cost": "usage.cost" },
  "dimensions": ["quality", "correctness"]
}
```

`input_mapping` 把用例字段映射为智能体输入；`output_mapping` 把智能体输出映射为平台统一字段。输出字段缺失时，该用例被标记为执行异常并保留原始输出。

## 2. 准备 Golden 数据集

```json
POST /datasets
{
  "name": "smoke",
  "version": "v1",
  "cases": [
    { "id": "c1", "input": "hello", "expected_output": "A:hello", "tags": ["smoke"] },
    { "id": "c2", "input": "world", "judgment_rule": { "type": "contains", "value": "world" } }
  ]
}
```

已发布版本不可覆盖。变更用例时基于旧版本创建新版本，平台会记录 `parent_version`。可按标签、难度、场景或抽样规则选择子集。

## 3. 注册判定配置

```json
POST /judges/configs
{
  "id": "golden",
  "version": "v1",
  "method": "golden",
  "config": {}
}
```

三种判定方式：

- `golden`：用期望输出和匹配规则判定，输出通过/失败及差异明细。
- `llm`：通过裁判器输出结构化评分、理由和原始输出；可配置模型标识、评分维度、阈值和提示词版本。
- `human_blind`：创建隐藏智能体身份的盲评任务，评审人只能看到输出和评分维度。

## 4. 创建并执行评测

```json
POST /runs
{
  "name": "run-a",
  "goal": "验证通用评测流程",
  "agent_id": "agent-a",
  "agent_version": "v1",
  "dataset_name": "smoke",
  "dataset_version": "v1",
  "judge_configs": [{ "config_id": "golden", "version": "v1" }],
  "metrics": ["success_rate", "avg_latency_ms", "judge_score"],
  "case_ids": ["c1", "c2"]
}
```

执行：`POST /runs/{run_id}/execute`。平台按八阶段推进：目标定义、数据集准备、基线设定、评测执行、结果判定、人工复核、统计分析、报告复盘。单个用例失败不会影响同批其他用例。

查看进度：`GET /runs/{run_id}`。复现：`POST /runs/{run_id}/reproduce`。版本缺失时 `GET /runs/{run_id}/reproducibility` 会列出缺失项。

## 5. 人工盲评

执行包含 `human_blind` 判定配置的评测后，运行记录的 `human_review` 阶段会给出 `blind_task_id`。

- `GET /blind-tasks/{task_id}`：查看脱敏后的评审任务。
- `GET /blind-tasks/{task_id}/cases/{case_id}`：查看不含来源信息的用例。
- 请求 `include_source=true` 会被拒绝并记录违规访问。
- `POST /blind-tasks/{task_id}/reviews`：提交评分，结果写回对应用例并重新汇总。

## 6. A/B 实验

```json
POST /experiments
{
  "name": "agent-ab",
  "goal": "比较智能体 A 与 B",
  "dataset_name": "smoke",
  "dataset_version": "v1",
  "metrics": ["success_rate", "judge_score"],
  "groups": [
    { "name": "control", "role": "control", "agent_id": "agent-a", "agent_version": "v1" },
    { "name": "treatment", "role": "treatment", "agent_id": "agent-b", "agent_version": "v1" }
  ],
  "stop_condition": { "min_samples": 1 }
}
```

执行 `POST /experiments/{id}/execute`，分析 `POST /experiments/{id}/analyze`。分析结果包含指标差异、方向、置信区间、显著性提示和样本不足提示。实验启动后不允许修改分组。

## 7. 可观测性

- `GET /observability/metrics?run_id=...&agent_id=...`：成功率、平均与 P95 延迟、总成本、评分分布、异常数量。
- `GET /observability/traces/{trace_id}`：智能体调用、工具调用、裁判调用与结果写入链路。
- `GET /observability/logs?run_id=...&case_id=...`：结构化日志，敏感内容写入前脱敏。
- `POST /observability/drilldown`：从异常指标下钻到用例、追踪和日志。

## 8. 报告与复盘

执行完成后 `POST /reports/generate { "run_id": "..." }` 生成报告。报告包含版本化上下文、总体结果、分维度结果、异常、证据引用和复盘记录。

- `POST /reports/compare`：比较两个运行；口径不一致时返回 `requires_confirmation`，确认后继续。
- `GET /reports/{run_id}/export`：导出报告。
- `POST /reports/{run_id}/retrospective`：记录复盘结论、负责人和行动项。
- 报告下钻通过 `drilldown` 接口从分数区间或异常统计定位到用例证据。

## 9. TypeScript SDK

前端提供框架无关的 `AgentEvalClient`，位于 `frontend/src/client.ts`。可在任意前端框架中直接调用，无需依赖后端框架。示例见 `frontend/src/main.ts`。
