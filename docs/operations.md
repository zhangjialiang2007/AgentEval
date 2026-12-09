# 运维说明

## 启动后端 API

后端仅使用 Python 标准库，支持 Python 3.9 及以上。

```powershell
$env:PYTHONPATH = "d:\zhangjialiang\AI\AgentEval\backend\src"
python -m agenteval.api
```

可通过环境变量配置：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `AGENTEVAL_HOST` | `127.0.0.1` | 监听地址 |
| `AGENTEVAL_PORT` | `8000` | 监听端口 |
| `AGENTEVAL_STORE` | 空 | JSON 持久化文件路径；为空时使用内存存储 |

若安装为包，也可使用 `agenteval-api` 命令启动。

## 构建前端

```powershell
cd frontend
npm install
npm run typecheck
npm run build
```

构建产物位于 `frontend/dist/`。用任意静态文件服务器托管 `frontend/` 目录即可打开 `index.html`。前端演示页会调用默认地址 `http://127.0.0.1:8000`，如需修改，请在 `AgentEvalClient` 构造时传入新的 `baseUrl`。

## 测试

```powershell
$env:PYTHONPATH = "d:\zhangjialiang\AI\AgentEval\backend\src"
python -m unittest discover -s backend/tests -v
python -m compileall backend/src
cd frontend && npm run typecheck
```

测试覆盖智能体配置、数据集不可变性、Golden/LLM/盲评判定、八阶段生命周期、失败隔离、A/B 对照、可观测性下钻、报告生成与 API 冒烟场景。

## 数据与状态

- 默认使用内存存储，服务重启后状态清空。
- 设置 `AGENTEVAL_STORE` 后，所有变更会写入 JSON 文件，写入采用临时文件加原子替换。
- 数据集版本、智能体配置版本和判定配置版本发布后不可覆盖。
- 评测记录保存版本引用，可复现性由 `missing_context_refs` 检查。

## API 约定

- 成功响应返回 JSON 对象，状态码 200。
- 业务错误返回 400，结构为 `{"code": "...", "message": "...", "errors": [...]}`。
- 错误码包括 `INVALID_CONFIG`、`NOT_FOUND`、`CONFLICT`、`INVALID_STATE` 和 `INTERNAL_ERROR`。
- API 开启 CORS，允许 `GET`、`POST` 和 `OPTIONS`。

## 可观测性与安全

- Metrics、Traces、Logs 通过 `run_id`、`case_id` 和 `trace_id` 关联。
- 日志中的 `token`、`secret`、`password`、`api_key` 及 Bearer 凭据会在写入前被脱敏。
- 人工盲评的任务内部保存来源映射，但对外接口不返回智能体身份；尝试访问来源会记录违规事件。

## 已知边界

- 默认 `echo` 适配器仅用于演示；生产接入需通过 `register_runner` 注册具体协议适配器。
- LLM 裁判器默认提供确定性实现；生产可注入外部裁判函数，平台只消费结构化输出。
- 统计分析使用简单正态分布近似，显著性阈值默认 1.96，可按场景调整配置。
- 当前未包含鉴权、数据库和外部部署编排，适合作为平台内核与集成基线。
