# Proposal

## Why

当前缺少一个统一的智能体评测平台，不同智能体的评测数据、调用方式、判定标准和观测手段彼此割裂，导致评测结果难以复用、比较和追溯。需要先定义平台框架与端到端流程，把通用能力沉淀到平台，把智能体差异收敛到配置与适配器，从而支持同一平台评测不同智能体。

## What Changes

- 定义平台通用分层：配置与适配器层、数据集与用例层、评测执行层、判定与实验层、可观测性层、报告与分析层。
- 定义参考主流评测实践的端到端流程：目标定义、数据集准备、基线设定、评测执行、结果判定、人工复核、统计分析与报告复盘。
- 明确 Golden 测试、LLM-as-a-Judge、人工盲评、A/B 实验在流程中的位置、输入、输出和目的。
- 明确 metrics、tracing、logging 三类可观测性数据的用途与关联方式，保证评测过程可追踪、结果可解释。
- 明确“通用部分”和“智能体相关部分”的边界：通用流程由平台负责，具体智能体通过配置与适配器接入。
- 本次变更仅产出框架文档与规格，不实现具体功能代码，不接入具体智能体或数据集。

## Capabilities

### New Capabilities
- `agent-adapter-configuration`: 智能体接入配置与适配器契约，描述平台如何以配置方式适配不同智能体。
- `evaluation-dataset-golden-cases`: 评测数据集与 Golden 用例管理，描述数据、期望输出和评测集的准备与版本管理。
- `evaluation-run-orchestration`: 评测执行编排，描述从评测任务创建到执行完成的标准流程与状态管理。
- `evaluation-judges`: 结果判定方法，覆盖 Golden 比对、LLM-as-a-Judge 和人工盲评的判定输入与输出。
- `evaluation-experiment-ab`: A/B 实验管理，描述实验分组、对照、统计比较与结论输出。
- `evaluation-observability`: 评测可观测性，描述 metrics、tracing、logging 的采集目标与关联方式。
- `evaluation-reporting`: 评测报告与分析，描述结果汇总、对比、复盘与报告产出。

### Modified Capabilities
- 无

## Impact

- 新增 OpenSpec 规划文档：`proposal.md`、`design.md`、`tasks.md` 及能力规格文件。
- 暂不修改 `frontend/` 与 `backend/` 中的实现代码。
- 暂不引入具体前端框架、后端框架、模型服务或第三方评测工具依赖。
- 后续实现阶段需基于本框架文档逐项落地各能力。
