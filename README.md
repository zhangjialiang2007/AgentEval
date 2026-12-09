# AgentEval

通用智能体评测平台。平台把通用评测流程沉淀在后端，把不同智能体的调用差异收敛到配置与适配器，支持 Golden 测试、LLM-as-a-Judge、人工盲评、A/B 实验，以及 metrics、tracing、logging 可观测性。

## 目录结构

- `backend/`：Python 后端，使用标准库实现核心能力与 HTTP API，无第三方运行时依赖。
- `frontend/`：TypeScript 前端，包含框架无关的 SDK 与原生 DOM 演示页。
- `openspec/`：OpenSpec 规格与变更管理目录。
- `docs/`：契约、用户指南与运维说明。

## 快速开始

```bash
# 后端 API
$env:PYTHONPATH = "d:\zhangjialiang\AI\AgentEval\backend\src"
python -m agenteval.api

# 前端构建
cd frontend
npm install
npm run build
# 用任意静态服务器托管 frontend/，打开 index.html

# 测试
$env:PYTHONPATH = "d:\zhangjialiang\AI\AgentEval\backend\src"
python -m unittest discover -s backend/tests -v
cd frontend && npm run typecheck
```

详细配置示例与流程说明见 `docs/user-guide.md`，运行与部署说明见 `docs/operations.md`。
