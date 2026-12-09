"""评测报告：生成、对比、下钻、导出与复盘记录。"""

from .errors import NotFoundError, StateError
from .versioning import now_iso


class ReportService:
    """以证据链为核心汇聚评测结果。"""

    def __init__(self, store, evaluator, observability):
        self.store = store
        self.evaluator = evaluator
        self.observability = observability

    def generate(self, run_id):
        """为已完成的评测生成最终报告。"""
        run = self.evaluator.get_run(run_id)
        if run["status"] != "completed":
            raise StateError("评测尚未完成，不能生成最终报告")
        context = run["context"]
        agent = self.evaluator.agents.get(context["agent_id"], context["agent_version"])
        metrics = self.observability.get_metrics(run_id, context["agent_id"])["overall"]

        scores = []
        dimensions = agent.get("dimensions", [])
        dimension_scores = {dimension: [] for dimension in dimensions}
        for item in run["case_results"]:
            for judgment in item.get("judgments", []):
                if judgment.get("score") is None:
                    continue
                scores.append(float(judgment["score"]))
                evidence_scores = judgment.get("evidence", {}).get("scores", {})
                for dimension in dimensions:
                    if dimension in evidence_scores:
                        dimension_scores[dimension].append(float(evidence_scores[dimension]))

        exceptions = list(run["exceptions"])
        for item in run["case_results"]:
            if item["execution_status"] != "success":
                exceptions.append({
                    "case_id": item["case_id"],
                    "stage": "execution",
                    "reason": item.get("error"),
                })
            for judgment in item.get("judgments", []):
                if judgment.get("error"):
                    exceptions.append({
                        "case_id": item["case_id"],
                        "stage": "judging",
                        "reason": judgment["error"],
                    })

        evidence_refs = []
        for item in run["case_results"]:
            evidence_refs.append({
                "run_id": run_id,
                "case_id": item["case_id"],
                "judgment_ids": [judgment.get("method_version")
                                 for judgment in item.get("judgments", [])],
                "trace_id": item.get("trace_id"),
                "log_query": {"run_id": run_id, "case_id": item["case_id"]},
            })

        report = {
            "run_id": run_id,
            "name": run["name"],
            "context": {
                "goal": context["goal"],
                "agent": "{}@{}".format(context["agent_id"], context["agent_version"]),
                "dataset": "{}@{}".format(context["dataset_name"], context["dataset_version"]),
                "judge_configs": context["judge_configs"],
                "metrics": context["metrics"],
                "baseline": context["baseline"],
                "parameters": context["parameters"],
            },
            "summary": {
                "success_rate": metrics["success_rate"],
                "avg_score": sum(scores) / len(scores) if scores else 0.0,
                "exception_count": len(exceptions),
                "case_count": len(run["case_results"]),
                "metrics": metrics,
            },
            "dimensions": {
                dimension: sum(values) / len(values) if values else 0.0
                for dimension, values in dimension_scores.items()
            },
            "exceptions": exceptions,
            "evidence_refs": evidence_refs,
            "generated_at": now_iso(),
            "retrospective": None,
        }
        self.store.reports[run_id] = report
        self.store.save()
        return report

    def get(self, run_id):
        """获取报告。"""
        report = self.store.reports.get(run_id)
        if not report:
            raise NotFoundError("报告不存在: {}".format(run_id), target=run_id)
        return report

    def compare(self, run_id_a, run_id_b, confirm=False):
        """比较两份报告；口径不一致时要求确认。"""
        left = self.get(run_id_a)
        right = self.get(run_id_b)
        left_context = left["context"]
        right_context = right["context"]
        mismatches = []
        if left_context["dataset"] != right_context["dataset"]:
            mismatches.append("数据集版本不一致")
        if left_context["metrics"] != right_context["metrics"]:
            mismatches.append("指标口径不一致")
        if mismatches and not confirm:
            return {
                "requires_confirmation": True,
                "mismatches": mismatches,
                "message": "对比条件不一致，请确认后继续或取消",
            }

        left_summary = left["summary"]
        right_summary = right["summary"]
        comparable_metrics = [
            "success_rate", "avg_score", "avg_latency_ms", "p95_latency_ms",
            "total_cost", "exception_count", "case_count",
        ]
        advantages, disadvantages = [], []
        for metric in comparable_metrics:
            left_value = left_summary.get(metric, left_summary["metrics"].get(metric, 0))
            right_value = right_summary.get(metric, right_summary["metrics"].get(metric, 0))
            item = {
                "metric": metric,
                "left": left_value,
                "right": right_value,
                "difference": left_value - right_value,
            }
            if metric in ("exception_count", "avg_latency_ms", "p95_latency_ms", "total_cost"):
                (advantages if left_value < right_value else disadvantages).append(item)
            else:
                (advantages if left_value > right_value else disadvantages).append(item)
        return {
            "requires_confirmation": False,
            "mismatches": mismatches,
            "left": run_id_a,
            "right": run_id_b,
            "advantages": advantages,
            "disadvantages": disadvantages,
        }

    def drilldown(self, run_id, kind, value=None):
        """从汇总指标下钻到用例、判定、追踪与日志。"""
        run = self.evaluator.get_run(run_id)
        selected = []
        for item in run["case_results"]:
            if kind == "exception" and (item["execution_status"] != "success"
                                        or item.get("needs_review")):
                selected.append(item)
            elif kind == "score_range" and isinstance(value, list) and len(value) == 2:
                for judgment in item.get("judgments", []):
                    score = judgment.get("score")
                    if score is not None and value[0] <= score <= value[1]:
                        selected.append(item)
                        break
        return {
            "run_id": run_id,
            "kind": kind,
            "value": value,
            "cases": [{
                "case_id": item["case_id"],
                "case_snapshot": item.get("case_snapshot"),
                "judgments": item.get("judgments", []),
                "trace": self.observability.get_trace(item.get("trace_id")),
                "logs": self.observability.get_logs(run_id=run_id, case_id=item["case_id"]),
            } for item in selected],
        }

    def export(self, run_id):
        """导出报告文件。"""
        report = self.get(run_id)
        return {
            "format": "agenteval-report/v1",
            "exported_at": now_iso(),
            "report": dict(report),
        }

    def add_retrospective(self, run_id, conclusion, owner, actions):
        """补充复盘结论、负责人和行动项。"""
        report = self.get(run_id)
        report["retrospective"] = {
            "conclusion": conclusion,
            "owner": owner,
            "actions": list(actions or []),
            "recorded_at": now_iso(),
        }
        self.store.save()
        return report
