"""HTTP API 冒烟测试。"""

import http.client
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from agenteval.api import create_server
from support import AGENT_A, GOLDEN_REF, LLM_REF, build_platform, run_config


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server("127.0.0.1", 0)
        cls.server.platform = build_platform()
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": "application/json"} if body is not None else {}
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, data

    def test_health_and_meta(self):
        status, data = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        status, meta = self.request("GET", "/meta")
        self.assertIn("agents", meta)

    def test_agent_routes(self):
        config = dict(AGENT_A, id="api-agent", version="v1")
        status, agent = self.request("POST", "/agents", config)
        self.assertEqual(status, 200)
        self.assertEqual(agent["id"], "api-agent")
        status, versions = self.request("GET", "/agents/api-agent/versions")
        self.assertEqual(status, 200)
        self.assertEqual(len(versions["versions"]), 1)

    def test_run_and_report_routes(self):
        status, run = self.request("POST", "/runs", run_config("api-run"))
        self.assertEqual(status, 200)
        status, executed = self.request("POST", "/runs/{}/execute".format(run["id"]), {})
        self.assertEqual(status, 200)
        self.assertEqual(executed["status"], "completed")
        status, report = self.request("POST", "/reports/generate", {"run_id": run["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(report["summary"]["case_count"], 3)
        status, metrics = self.request(
            "GET", "/observability/metrics?run_id={}&agent_id=agent-a".format(run["id"])
        )
        self.assertEqual(status, 200)
        self.assertEqual(metrics["overall"]["case_count"], 3)

    def test_error_format(self):
        status, data = self.request("GET", "/unknown")
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "NOT_FOUND")
        status, data = self.request("POST", "/agents", {"id": "invalid"})
        self.assertEqual(status, 400)
        self.assertEqual(data["code"], "INVALID_CONFIG")


if __name__ == "__main__":
    unittest.main()
