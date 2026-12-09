"""标准库 HTTP API。

不依赖任何 Web 框架，便于在不同环境中部署，也便于前端通过 TypeScript SDK 调用。
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .errors import ConfigError, ConflictError, NotFoundError, StateError
from .platform import AgentEvalPlatform


def create_server(host="127.0.0.1", port=8000, store_path=None):
    """创建并返回一个已绑定平台实例的 HTTP 服务。"""
    server = ThreadingHTTPServer((host, port), AgentEvalHandler)
    server.platform = AgentEvalPlatform(store_path)
    return server


class AgentEvalHandler(BaseHTTPRequestHandler):
    """把 HTTP 请求转发到平台门面，并统一错误格式。"""

    server_version = "AgentEval/0.1"

    def log_message(self, format, *args):
        """保留默认访问日志格式，避免额外依赖。"""
        super().log_message(format, *args)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError([{"field": "body", "message": "请求体不是有效 JSON: {}".format(exc)}])

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        parsed = urlparse(self.path)
        path = unquote(parsed.path).rstrip("/") or "/"
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        try:
            body = self._read_json() if method == "POST" else {}
            status, payload = self._route(method, path, query, body)
            self._send_json(status, payload)
        except (ConfigError, ConflictError, NotFoundError, StateError) as exc:
            self._send_json(400, exc.to_dict())
        except Exception as exc:  # 未预期错误也返回统一结构
            self._send_json(500, {"code": "INTERNAL_ERROR", "message": str(exc)})

    def _route(self, method, path, query, body):
        platform = self.server.platform
        parts = path.strip("/").split("/") if path != "/" else []

        if method == "GET" and path == "/health":
            return 200, {"status": "ok", "platform": platform.meta()}
        if method == "GET" and path == "/meta":
            return 200, platform.meta()

        if method == "POST" and path == "/agents":
            return 200, platform.agents.register(body)
        if method == "GET" and len(parts) == 2 and parts[0] == "agents":
            return 200, platform.agents.get(parts[1])
        if method == "GET" and len(parts) == 3 and parts[0] == "agents" \
                and parts[2] == "versions":
            return 200, platform.agents.list_versions(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "agents" \
                and parts[2] == "current":
            return 200, platform.agents.set_current(parts[1], body.get("version"))

        if method == "POST" and path == "/datasets":
            return 200, platform.datasets.create(
                body.get("name"), body.get("version"), body.get("cases"),
                body.get("parent_version"),
            )
        if method == "GET" and len(parts) == 2 and parts[0] == "datasets":
            entry = platform.store.datasets.get(parts[1])
            if not entry:
                raise NotFoundError("数据集不存在: {}".format(parts[1]), target=parts[1])
            return 200, entry
        if method == "GET" and len(parts) == 3 and parts[0] == "datasets":
            return 200, platform.datasets.get(parts[1], parts[2])
        if method == "POST" and len(parts) == 4 and parts[0] == "datasets" \
                and parts[3] == "select":
            return 200, platform.datasets.select(parts[1], parts[2], body)

        if method == "POST" and path == "/judges/configs":
            return 200, platform.judges.register_config(body)

        if method == "POST" and path == "/runs":
            return 200, platform.evaluator.create_run(body)
        if method == "GET" and len(parts) == 2 and parts[0] == "runs":
            return 200, platform.evaluator.get_run(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "runs" \
                and parts[2] == "execute":
            return 200, platform.evaluator.execute_run(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "runs" \
                and parts[2] == "reproduce":
            return 200, platform.evaluator.reproduce(parts[1])
        if method == "GET" and len(parts) == 3 and parts[0] == "runs" \
                and parts[2] == "reproducibility":
            return 200, platform.evaluator.reproducibility(parts[1])

        if method == "POST" and path == "/blind-tasks":
            return 200, platform.judges.create_blind_task(
                body.get("run_id"), body.get("agent_id"),
                body.get("case_results", []), body.get("dimensions"),
                body.get("config_id", "human_blind"), body.get("version"),
            )
        if method == "GET" and len(parts) == 2 and parts[0] == "blind-tasks":
            task = platform.store.blind_tasks.get(parts[1])
            if not task:
                raise NotFoundError("盲评任务不存在: {}".format(parts[1]), target=parts[1])
            return 200, platform.judges._sanitize_task(task)
        if method == "GET" and len(parts) == 4 and parts[0] == "blind-tasks" \
                and parts[2] == "cases":
            include_source = query.get("include_source", "").lower() == "true"
            return 200, platform.judges.get_blind_case(parts[1], parts[3], include_source)
        if method == "POST" and len(parts) == 3 and parts[0] == "blind-tasks" \
                and parts[2] == "reviews":
            return 200, platform.evaluator.add_human_judgment(
                parts[1], body.get("case_id"), body.get("reviewer"),
                body.get("scores"), body.get("reason", ""),
            )

        if method == "POST" and path == "/experiments":
            return 200, platform.experiments.create(body)
        if method == "GET" and len(parts) == 2 and parts[0] == "experiments":
            return 200, platform.experiments.get(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "experiments" \
                and parts[2] == "execute":
            return 200, platform.experiments.execute(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "experiments" \
                and parts[2] == "analyze":
            return 200, platform.experiments.analyze(parts[1])
        if method == "GET" and len(parts) == 3 and parts[0] == "experiments" \
                and parts[2] == "retrospective":
            return 200, platform.experiments.retrospective(parts[1])

        if method == "GET" and path == "/observability/metrics":
            return 200, platform.observability.get_metrics(
                query.get("run_id"), query.get("agent_id")
            )
        if method == "GET" and len(parts) == 3 and parts[0] == "observability" \
                and parts[1] == "traces":
            trace = platform.observability.get_trace(parts[2])
            if not trace:
                raise NotFoundError("链路不存在: {}".format(parts[2]), target=parts[2])
            return 200, trace
        if method == "GET" and path == "/observability/logs":
            return 200, platform.observability.get_logs(
                query.get("run_id"), query.get("case_id")
            )
        if method == "POST" and path == "/observability/drilldown":
            return 200, platform.observability.drilldown(
                body.get("run_id"), body.get("metric", "exception"),
                float(body.get("threshold", 0.0)),
            )

        if method == "POST" and path == "/reports/generate":
            return 200, platform.reports.generate(body.get("run_id"))
        if method == "GET" and len(parts) == 2 and parts[0] == "reports":
            return 200, platform.reports.get(parts[1])
        if method == "POST" and path == "/reports/compare":
            return 200, platform.reports.compare(
                body.get("run_id_a"), body.get("run_id_b"), bool(body.get("confirm"))
            )
        if method == "GET" and len(parts) == 3 and parts[0] == "reports" \
                and parts[2] == "export":
            return 200, platform.reports.export(parts[1])
        if method == "POST" and len(parts) == 3 and parts[0] == "reports" \
                and parts[2] == "retrospective":
            return 200, platform.reports.add_retrospective(
                parts[1], body.get("conclusion"), body.get("owner"), body.get("actions", [])
            )

        raise NotFoundError("未知路由: {}".format(path), target=path)


def main():
    """启动 API 服务。"""
    host = os.environ.get("AGENTEVAL_HOST", "127.0.0.1")
    port = int(os.environ.get("AGENTEVAL_PORT", "8000"))
    store_path = os.environ.get("AGENTEVAL_STORE")
    server = create_server(host, port, store_path)
    print("AgentEval API listening on http://{}:{}".format(host, port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
