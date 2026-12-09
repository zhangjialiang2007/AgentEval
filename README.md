# AgentEval

智能体评测项目。当前仓库仅完成初始化，尚未实现具体评测功能。

## 目录结构

- `frontend/`：TypeScript 前端工程，具体框架待定。
- `backend/`：Python 后端工程，具体框架待定。
- `openspec/`：OpenSpec 规格与变更管理目录。

## 初始化校验

```bash
cd frontend && npm install && npm run typecheck
python -m compileall backend/src
openspec list
```
