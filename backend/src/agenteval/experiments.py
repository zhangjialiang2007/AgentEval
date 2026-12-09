"""A/B 实验：共享数据集口径、分组可追溯与对照分析。"""

import math
import statistics

from .errors import ConfigError, NotFoundError, StateError
from .versioning import new_id, now_iso

DEFAULT_METRICS = ["success_rate", "avg_latency_ms", "judge_score"]


class ExperimentService:
    """在统一评测生命周期之上提供实验对照能力。"""

    def __init__(self, store, evaluator):
        self.store = store
        self.evaluator = evaluator

    def create(self, config):
        """创建实验；各组必须共享同一数据集版本和指标口径。"""
        errors = []
        for field in ("name", "goal", "dataset_name", "dataset_version"):
            if not config.get(field):
                errors.append({"field": field, "message": "缺少必填字段"})
        groups = config.get("groups", [])
        if len(groups) < 2:
            errors.append({"field": "groups", "message": "至少需要一个对照组和一个实验组"})
        roles = [group.get("role") for group in groups]
        if "control" not in roles:
            errors.append({"field": "groups", "message": "缺少对照组"})
        if not any(role == "treatment" for role in roles):
            errors.append({"field": "groups", "message": "缺少实验组"})
        for index, group in enumerate(groups):
            for field in ("name", "role", "agent_id", "agent_version"):
                if not group.get(field):
                    errors.append({"field": "groups[{}].{}".format(index, field),
                                   "message": "缺少必填字段"})
            if group.get("dataset_version") and group["dataset_version"] != config.get("dataset_version"):
                errors.append({
                    "field": "groups[{}].dataset_version".format(index),
                    "message": "实验组数据集版本必须与对照组一致",
                })
        if errors:
            raise ConfigError(errors)

        dataset = self.evaluator.datasets.get(
            config["dataset_name"], config["dataset_version"]
        )
        assignments = []
        case_ids = [case["id"] for case in dataset["cases"]]
        for index, case_id in enumerate(case_ids):
            group = groups[index % len(groups)]
            assignments.append({
                "case_id": case_id,
                "group": group["name"],
                "method": "round-robin",
                "index": index,
            })

        experiment_id = new_id("exp")
        experiment = {
            "id": experiment_id,
            "name": config["name"],
            "goal": config["goal"],
            "dataset_name": config["dataset_name"],
            "dataset_version": config["dataset_version"],
            "metrics": list(config.get("metrics") or DEFAULT_METRICS),
            "groups": [dict(group) for group in groups],
            "assignments": assignments,
            "judge_configs": list(config.get("judge_configs", [])),
            "stop_condition": dict(config.get("stop_condition") or {"min_samples": 1}),
            "status": "draft",
            "analysis": {},
            "report_generated_at": None,
            "created_at": now_iso(),
        }
        self.store.experiments[experiment_id] = experiment
        self.store.save()
        return experiment

    def get(self, experiment_id):
        """获取实验记录。"""
        experiment = self.store.experiments.get(experiment_id)
        if not experiment:
            raise NotFoundError("实验不存在: {}".format(experiment_id), target=experiment_id)
        return experiment

    def update(self, experiment_id, patch):
        """仅草稿状态允许修改分组，避免影响已执行样本。"""
        experiment = self.get(experiment_id)
        if experiment["status"] != "draft":
            raise StateError("实验已启动，修改分组会影响已执行样本；请创建新实验或新版本")
        for key in ("name", "goal", "stop_condition"):
            if key in patch:
                experiment[key] = patch[key]
        self.store.save()
        return experiment

    def execute(self, experiment_id):
        """为每个实验组创建并执行评测。"""
        experiment = self.get(experiment_id)
        if experiment["status"] != "draft":
            raise StateError("实验已启动，不能重复执行")
        experiment["status"] = "running"
        for group in experiment["groups"]:
            case_ids = [
                item["case_id"] for item in experiment["assignments"]
                if item["group"] == group["name"]
            ]
            run = self.evaluator.create_run({
                "name": "{} - {}".format(experiment["name"], group["name"]),
                "goal": experiment["goal"],
                "agent_id": group["agent_id"],
                "agent_version": group["agent_version"],
                "dataset_name": experiment["dataset_name"],
                "dataset_version": experiment["dataset_version"],
                "judge_configs": experiment["judge_configs"],
                "metrics": experiment["metrics"],
                "case_ids": case_ids,
            })
            self.evaluator.execute_run(run["id"])
            group["run_id"] = run["id"]
        experiment["status"] = "completed"
        self.store.save()
        return experiment

    @staticmethod
    def _metric_values(run, metric):
        """从用例结果中提取指标样本。"""
        values = []
        for item in run.get("case_results", []):
            if metric == "success_rate":
                values.append(1.0 if item.get("execution_status") == "success" else 0.0)
            elif metric == "avg_latency_ms":
                values.append(float(item.get("latency_ms", 0)))
            elif metric == "total_cost":
                values.append(float(item.get("cost", 0)))
            elif metric == "judge_score":
                scores = [float(judgment["score"]) for judgment in item.get("judgments", [])
                          if judgment.get("score") is not None]
                if scores:
                    values.append(sum(scores) / len(scores))
        return values

    def analyze(self, experiment_id):
        """计算各组对照结果、置信区间与显著性提示。"""
        experiment = self.get(experiment_id)
        if experiment["status"] != "completed":
            raise StateError("实验尚未完成，不能分析")
        runs = {group["name"]: self.evaluator.get_run(group["run_id"])
                for group in experiment["groups"] if group.get("run_id")}
        control = next(group for group in experiment["groups"] if group["role"] == "control")
        control_run = runs[control["name"]]
        min_samples = int(experiment["stop_condition"].get("min_samples", 1))
        comparisons = {}

        for metric in experiment["metrics"]:
            control_values = self._metric_values(control_run, metric)
            comparisons[metric] = []
            for group in experiment["groups"]:
                if group["role"] != "treatment":
                    continue
                treatment_values = self._metric_values(runs[group["name"]], metric)
                control_mean = statistics.mean(control_values) if control_values else 0.0
                treatment_mean = statistics.mean(treatment_values) if treatment_values else 0.0
                difference = treatment_mean - control_mean
                se_control = statistics.stdev(control_values) / math.sqrt(len(control_values)) \
                    if len(control_values) > 1 else 0.0
                se_treatment = statistics.stdev(treatment_values) / math.sqrt(len(treatment_values)) \
                    if len(treatment_values) > 1 else 0.0
                standard_error = math.sqrt(se_control ** 2 + se_treatment ** 2)
                insufficient = len(control_values) < min_samples \
                    or len(treatment_values) < min_samples
                comparisons[metric].append({
                    "group": group["name"],
                    "control_value": control_mean,
                    "treatment_value": treatment_mean,
                    "difference": difference,
                    "direction": "higher" if difference > 0 else "lower" if difference < 0 else "same",
                    "confidence_interval": [
                        difference - 1.96 * standard_error,
                        difference + 1.96 * standard_error,
                    ],
                    "significant": standard_error > 0 and abs(difference) > 1.96 * standard_error,
                    "sample_size": len(treatment_values),
                    "insufficient_samples": insufficient,
                })
        experiment["analysis"] = {
            "comparisons": comparisons,
            "analyzed_at": now_iso(),
        }
        experiment["report_generated_at"] = now_iso()
        self.store.save()
        return experiment

    def retrospective(self, experiment_id):
        """返回实验复盘所需上下文。"""
        experiment = self.get(experiment_id)
        return {
            "id": experiment["id"],
            "name": experiment["name"],
            "goal": experiment["goal"],
            "dataset": "{}@{}".format(experiment["dataset_name"],
                                      experiment["dataset_version"]),
            "groups": experiment["groups"],
            "stop_condition": experiment["stop_condition"],
            "analysis": experiment["analysis"],
            "report_generated_at": experiment["report_generated_at"],
        }
