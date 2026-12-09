"""跨能力集成验证：判定组合、A/B 实验、可观测性闭环与报告证据链。"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from support import GOLDEN_REF, HUMAN_REF, LLM_REF, build_platform


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_full_pipeline(self):
        def mixed_runner(parameters, inputs):
            if inputs.get("prompt") == "bad":
                raise RuntimeError("模拟异常用例")
            return {
                "text": "{}:{}".format(parameters.get("prefix", ""), inputs.get("prompt", "")),
                "usage": {"cost": 0.01},
            }

        self.platform.register_runner("mixed", mixed_runner)
        self.platform.agents.register({
            "id": "agent-mixed", "version": "v1", "protocol": "mixed",
            "parameters": {"prefix": "M"},
            "input_mapping": {"prompt": "input"},
            "output_mapping": {"output": "text", "cost": "usage.cost"},
            "dimensions": ["quality"],
        })
        self.platform.datasets.create("mix", "v1", [
            {"id": "good", "input": "hello", "expected_output": "M:hello"},
            {"id": "bad", "input": "bad", "expected_output": "M:bad"},
        ])

        run = self.platform.evaluator.create_run({
            "name": "combined-run",
            "goal": "验证组合流程",
            "agent_id": "agent-mixed",
            "agent_version": "v1",
            "dataset_name": "mix",
            "dataset_version": "v1",
            "judge_configs": [GOLDEN_REF, LLM_REF, HUMAN_REF],
            "metrics": ["success_rate", "judge_score"],
            "case_ids": ["good", "bad"],
        })
        self.platform.evaluator.execute_run(run["id"])
        self.assertEqual(run["status"], "completed")
        good = next(item for item in run["case_results"] if item["case_id"] == "good")
        methods = {judgment["method"] for judgment in good["judgments"]}
        self.assertEqual(methods, {"golden", "llm"})

        task_id = run["stages"]["human_review"]["output"]["blind_task_id"]
        self.platform.evaluator.add_human_judgment(
            task_id, "good", "reviewer", {"quality": 0.9}
        )
        methods = {judgment["method"] for judgment in good["judgments"]}
        self.assertIn("human_blind", methods)

        experiment = self.platform.experiments.create({
            "name": "combined-ab",
            "goal": "验证 A/B 与多判定共存",
            "dataset_name": "smoke",
            "dataset_version": "v1",
            "metrics": ["success_rate", "judge_score"],
            "judge_configs": [GOLDEN_REF, LLM_REF],
            "groups": [
                {"name": "control", "role": "control",
                 "agent_id": "agent-a", "agent_version": "v1"},
                {"name": "treatment", "role": "treatment",
                 "agent_id": "agent-b", "agent_version": "v1"},
            ],
        })
        self.platform.experiments.execute(experiment["id"])
        analyzed = self.platform.experiments.analyze(experiment["id"])
        self.assertIn("judge_score", analyzed["analysis"]["comparisons"])

        drilldown = self.platform.observability.drilldown(run["id"], "exception")
        self.assertEqual(len(drilldown["cases"]), 1)
        trace = self.platform.observability.get_trace(drilldown["cases"][0]["trace_id"])
        self.assertIsNotNone(trace)
        logs = self.platform.observability.get_logs(
            run_id=run["id"], case_id=drilldown["cases"][0]["case_id"]
        )
        self.assertGreater(len(logs), 0)

        report = self.platform.reports.generate(run["id"])
        evidence = next(item for item in report["evidence_refs"]
                        if item["case_id"] == "bad")
        self.assertIsNotNone(self.platform.observability.get_trace(evidence["trace_id"]))
        self.assertIn("golden@{}".format("v1"), str(good["judgments"][0]["method_version"]))


if __name__ == "__main__":
    unittest.main()
