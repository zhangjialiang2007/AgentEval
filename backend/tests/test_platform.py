"""平台能力场景测试，逐项覆盖规格中的关键行为。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from agenteval.errors import ConfigError, ConflictError, NotFoundError, StateError
from support import (
    AGENT_A,
    GOLDEN_REF,
    HUMAN_REF,
    LLM_REF,
    build_platform,
    run_config,
)


class AgentConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_register_and_duplicate(self):
        config = dict(AGENT_A, id="agent-c", version="v1")
        self.assertEqual(self.platform.agents.register(config)["id"], "agent-c")
        with self.assertRaises(ConflictError):
            self.platform.agents.register(config)

    def test_missing_field_reports_field(self):
        invalid = dict(AGENT_A)
        invalid.pop("output_mapping")
        with self.assertRaises(ConfigError) as context:
            self.platform.agents.register(dict(invalid, id="agent-d"))
        self.assertIn("output_mapping", str(context.exception.errors))

    def test_output_mapping_error(self):
        config = self.platform.agents.get("agent-a")
        with self.assertRaises(ConfigError):
            self.platform.agents.map_output(config, {"unexpected": "value"})

    def test_version_history_is_immutable(self):
        updated = dict(AGENT_A, version="v2", parameters={"prefix": "A2:", "cost": 0.03})
        self.platform.agents.register(updated)
        history = self.platform.agents.list_versions("agent-a")
        self.assertEqual([item["version"] for item in history["versions"]], ["v1", "v2"])
        self.assertEqual(self.platform.agents.get("agent-a", "v1")["parameters"]["prefix"], "A:")


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_golden_case_requires_judgment_basis(self):
        case = {"id": "bad", "input": "x"}
        with self.assertRaises(ConfigError) as context:
            self.platform.datasets.create("badset", "v1", [case])
        self.assertIn("Golden", str(context.exception.errors))

    def test_published_version_is_immutable(self):
        cases = self.platform.datasets.get("smoke", "v1")["cases"]
        with self.assertRaises(ConflictError):
            self.platform.datasets.create("smoke", "v1", cases)
        forked = self.platform.datasets.fork("smoke", "v1", "v2", cases)
        self.assertEqual(forked["parent_version"], "v1")

    def test_slice_and_export(self):
        selected = self.platform.datasets.select("smoke", "v1", {"tags": ["smoke"]})
        self.assertEqual(selected["case_ids"], ["c1", "c2"])
        exported = self.platform.datasets.export("smoke", "v1")
        self.assertEqual(exported["version"], "v1")
        self.assertEqual(len(exported["cases"]), 3)


class JudgeTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_golden_pass_and_fail(self):
        case = self.platform.datasets.get("smoke", "v1")["cases"][0]
        case_result = {"case_id": "c1", "output": {"output": "A:hello"}}
        passed = self.platform.judges.judge_case(case_result, case, GOLDEN_REF)
        self.assertEqual(passed["conclusion"], "pass")
        case_result["output"] = {"output": "wrong"}
        failed = self.platform.judges.judge_case(case_result, case, GOLDEN_REF)
        self.assertEqual(failed["conclusion"], "fail")
        self.assertIn("actual", failed["evidence"])

    def test_llm_invalid_output_keeps_raw_output(self):
        self.platform.judges.register_config({
            "id": "llm-invalid", "version": "v1", "method": "llm",
            "config": {"dimensions": ["quality"], "responses": {"c1": "bad-output"}},
        })
        case = self.platform.datasets.get("smoke", "v1")["cases"][0]
        case_result = {"case_id": "c1", "output": {"output": "A:hello"}}
        judgment = self.platform.judges.judge_case(
            case_result, case, {"config_id": "llm-invalid", "version": "v1"}
        )
        self.assertEqual(judgment["conclusion"], "error")
        self.assertEqual(judgment["raw_output"], "bad-output")

    def test_blind_review_hides_source(self):
        run = self.platform.evaluator.create_run(
            run_config("blind-run", judge_configs=[HUMAN_REF])
        )
        self.platform.evaluator.execute_run(run["id"])
        task_id = run["stages"]["human_review"]["output"]["blind_task_id"]
        case_view = self.platform.judges.get_blind_case(task_id, "c1")
        self.assertNotIn("agent_id", case_view)
        with self.assertRaises(StateError):
            self.platform.judges.get_blind_case(task_id, "c1", include_source=True)
        task = self.platform.store.blind_tasks[task_id]
        self.assertEqual(len(task["violations"]), 1)
        judgment = self.platform.evaluator.add_human_judgment(
            task_id, "c1", "reviewer-1", {"quality": 0.9}
        )
        self.assertEqual(judgment["method"], "human_blind")
        self.assertEqual(judgment["conclusion"], "pass")

    def test_summarize_marks_inconsistent_cases(self):
        result = {"judgments": [
            {"conclusion": "pass"}, {"conclusion": "fail"},
        ]}
        self.assertTrue(self.platform.judges.summarize(result)["needs_review"])


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_lifecycle_and_comparable_structure(self):
        run_a = self.platform.evaluator.create_run(run_config())
        self.platform.evaluator.execute_run(run_a["id"])
        self.assertEqual(run_a["status"], "completed")
        self.assertEqual(len(run_a["stages"]), 8)
        self.assertTrue(all(stage["status"] == "completed"
                            for stage in run_a["stages"].values()))
        run_b = self.platform.evaluator.create_run(
            run_config("run-b", agent_id="agent-b")
        )
        self.platform.evaluator.execute_run(run_b["id"])
        self.assertEqual(
            sorted(item["case_id"] for item in run_a["case_results"]),
            sorted(item["case_id"] for item in run_b["case_results"]),
        )
        self.assertEqual(
            run_a["case_results"][0]["judgments"][0]["method"],
            run_b["case_results"][0]["judgments"][0]["method"],
        )

    def test_case_level_isolation(self):
        def failing_runner(parameters, inputs):
            if inputs.get("prompt") == "boom":
                raise RuntimeError("模拟用例失败")
            return {"text": inputs.get("prompt", ""), "usage": {"cost": 0}}

        self.platform.register_runner("failing", failing_runner)
        self.platform.agents.register({
            "id": "agent-fail", "version": "v1", "protocol": "failing",
            "parameters": {}, "input_mapping": {"prompt": "input"},
            "output_mapping": {"output": "text"}, "dimensions": ["quality"],
        })
        self.platform.datasets.create("failset", "v1", [
            {"id": "ok", "input": "fine", "expected_output": "fine"},
            {"id": "bad", "input": "boom", "expected_output": "boom"},
        ])
        run = self.platform.evaluator.create_run({
            "name": "fail-run", "goal": "验证失败隔离",
            "agent_id": "agent-fail", "agent_version": "v1",
            "dataset_name": "failset", "dataset_version": "v1",
            "judge_configs": [], "metrics": ["success_rate"],
        })
        self.platform.evaluator.execute_run(run["id"])
        statuses = {item["case_id"]: item["execution_status"]
                    for item in run["case_results"]}
        self.assertEqual(statuses, {"ok": "success", "bad": "error"})
        self.assertEqual(len(run["exceptions"]), 1)

    def test_reproduce_and_missing_ref(self):
        run = self.platform.evaluator.create_run(run_config())
        self.platform.evaluator.execute_run(run["id"])
        copied = self.platform.evaluator.reproduce(run["id"])
        self.assertNotEqual(copied["id"], run["id"])
        self.platform.store.agents["agent-a"]["versions"].pop("v1")
        status = self.platform.evaluator.reproducibility(run["id"])
        self.assertFalse(status["reproducible"])
        self.assertIn("agent:agent-a@v1", status["missing"])
        with self.assertRaises(NotFoundError):
            self.platform.evaluator.reproduce(run["id"])


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def experiment_config(self):
        return {
            "name": "agent-ab", "goal": "比较 A/B 智能体",
            "dataset_name": "smoke", "dataset_version": "v1",
            "metrics": ["success_rate", "judge_score"],
            "judge_configs": [GOLDEN_REF],
            "stop_condition": {"min_samples": 1},
            "groups": [
                {"name": "control", "role": "control",
                 "agent_id": "agent-a", "agent_version": "v1"},
                {"name": "treatment", "role": "treatment",
                 "agent_id": "agent-b", "agent_version": "v1"},
            ],
        }

    def test_experiment_flow(self):
        experiment = self.platform.experiments.create(self.experiment_config())
        self.assertEqual(len(experiment["assignments"]), 3)
        self.platform.experiments.execute(experiment["id"])
        self.assertEqual(experiment["status"], "completed")
        analyzed = self.platform.experiments.analyze(experiment["id"])
        self.assertIn("success_rate", analyzed["analysis"]["comparisons"])
        retrospective = self.platform.experiments.retrospective(experiment["id"])
        self.assertEqual(retrospective["dataset"], "smoke@v1")
        with self.assertRaises(StateError):
            self.platform.experiments.update(experiment["id"], {"name": "changed"})

    def test_mismatched_dataset_version_rejected(self):
        config = self.experiment_config()
        config["groups"][1]["dataset_version"] = "v2"
        with self.assertRaises(ConfigError) as context:
            self.platform.experiments.create(config)
        self.assertIn("dataset_version", str(context.exception.errors))


class ObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_metrics_logs_traces_and_drilldown(self):
        run = self.platform.evaluator.create_run(run_config())
        self.platform.evaluator.execute_run(run["id"])
        metrics = self.platform.observability.get_metrics(run["id"], "agent-a")
        self.assertEqual(metrics["overall"]["case_count"], 3)
        self.assertIn("score_distribution", metrics["overall"])
        trace_id = run["case_results"][0]["trace_id"]
        self.assertIsNotNone(self.platform.observability.get_trace(trace_id))
        self.platform.observability.log(
            "INFO", "sensitive_event", run_id=run["id"], case_id="c1",
            message="token=abc123", attributes={"note": "password=secret"},
        )
        logs = self.platform.observability.get_logs(run_id=run["id"], case_id="c1")
        messages = " ".join(str(entry["message"]) + str(entry["attributes"]) for entry in logs)
        self.assertIn("<redacted>", messages)
        self.assertNotIn("abc123", messages)
        drilldown = self.platform.observability.drilldown(run["id"], "exception")
        self.assertEqual(drilldown["run_id"], run["id"])


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.platform = build_platform()

    def test_report_generate_compare_drilldown_export(self):
        run_a = self.platform.evaluator.create_run(run_config())
        with self.assertRaises(StateError):
            self.platform.reports.generate(run_a["id"])
        self.platform.evaluator.execute_run(run_a["id"])
        report_a = self.platform.reports.generate(run_a["id"])
        self.assertEqual(report_a["summary"]["case_count"], 3)
        self.assertEqual(len(report_a["evidence_refs"]), 3)

        run_b = self.platform.evaluator.create_run(
            run_config("run-b", agent_id="agent-b")
        )
        self.platform.evaluator.execute_run(run_b["id"])
        report_b = self.platform.reports.generate(run_b["id"])
        comparison = self.platform.reports.compare(run_a["id"], run_b["id"])
        self.assertFalse(comparison["requires_confirmation"])

        report_b["context"]["dataset"] = "other@v1"
        mismatch = self.platform.reports.compare(run_a["id"], run_b["id"])
        self.assertTrue(mismatch["requires_confirmation"])
        confirmed = self.platform.reports.compare(run_a["id"], run_b["id"], confirm=True)
        self.assertFalse(confirmed["requires_confirmation"])

        drill = self.platform.reports.drilldown(run_a["id"], "score_range", [0, 1])
        self.assertGreater(len(drill["cases"]), 0)
        exported = self.platform.reports.export(run_a["id"])
        self.assertEqual(exported["format"], "agenteval-report/v1")
        updated = self.platform.reports.add_retrospective(
            run_a["id"], "结论有效", "owner-1", ["补充样本"]
        )
        self.assertEqual(updated["retrospective"]["owner"], "owner-1")


if __name__ == "__main__":
    unittest.main()
