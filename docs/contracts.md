# 平台数据契约

本文件描述前后端共享的 JSON 契约，对应 `backend/src/agenteval/contracts.py` 与 `frontend/src/contracts.ts`。所有会影响评测结果的对象都带可引用版本，评测记录只保存版本引用，不保存可变的“最新版本”指针。

## 智能体配置

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 智能体唯一标识 |
| `version` | string | 配置版本；缺省时自动生成 |
| `protocol` | string | 适配器协议名，如 `echo` 或注册过的自定义协议 |
| `parameters` | object | 调用参数，可为空对象 |
| `input_mapping` | object | 平台用例字段到智能体输入字段的点号路径映射 |
| `output_mapping` | object | 智能体输出字段到平台统一字段的点号路径映射 |
| `dimensions` | string[] | 适用的评测维度 |
| `created_at` | string | 创建时间 |

## 数据集与 Golden 用例

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` / `version` | string | 数据集标识与版本 |
| `parent_version` | string? | 基于旧版本创建新版本时记录父版本 |
| `cases` | array | 用例集合 |
| `published` | boolean | 已发布版本不可覆盖修改 |
| `case.id` | string | 用例唯一标识 |
| `case.input` | any | 用例输入 |
| `case.context` | any | 上下文信息 |
| `case.expected_output` | any | Golden 期望输出 |
| `case.judgment_rule` | object | 判定规则，如 `{"type":"contains"}` |
| `case.tags` / `difficulty` / `scenario` | string[] / string / string | 切片条件 |

每个用例必须至少具备 `expected_output` 或 `judgment_rule`。

## 判定配置

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` / `version` | string | 配置标识与版本 |
| `method` | enum | `golden`、`llm`、`human_blind` |
| `config` | object | 方法配置，如裁判维度、阈值、提示词版本、响应映射 |

## 评测上下文与运行

| 字段 | 说明 |
| --- | --- |
| `goal` | 评测目标 |
| `agent_id` / `agent_version` | 目标智能体及其配置版本 |
| `dataset_name` / `dataset_version` | 数据集及其版本 |
| `judge_configs` | 判定配置引用列表，每项含 `config_id` 与 `version` |
| `metrics` | 指标口径列表 |
| `baseline` | 基线信息 |
| `parameters` | 运行参数，可包含 `selector` |
| `case_ids` | 本次实际执行的用例清单 |

运行记录还包含八阶段状态 `stages`、用例结果 `case_results`、异常清单 `exceptions` 与可复现性 `reproducibility`。

## 用例结果、判定与证据

- `case_result`：用例标识、数据集版本、用例快照、智能体输出、原始输出、执行状态、判定列表、是否需复核、追踪标识、延迟与成本。
- `judgment`：用例标识、判定方法与版本、结论、分数、理由、证据、原始输出和错误状态。
- `evidence_refs`：报告中的证据引用，包含运行标识、用例标识、判定版本、追踪标识和日志查询条件。

## 报告与实验

- `report`：上下文、摘要、分维度结果、异常、证据引用、生成时间与复盘记录。
- `experiment`：目标、共享数据集版本、指标、分组、样本分配、停止条件、分析结果与复盘信息。

## 八阶段生命周期

`goal_definition` → `dataset_preparation` → `baseline_setup` → `execution` → `judging` → `human_review` → `statistical_analysis` → `report_review`。

任一阶段缺少后续所需输出时，后续阶段被标记为 `skipped`，运行被标记为 `failed`。
