"""判定方法：Golden、LLM-as-a-Judge、人工盲评及统一汇总。"""

import re

from .errors import ConfigError, ConflictError, NotFoundError, StateError
from .versioning import new_id, new_version, now_iso

SUPPORTED_METHODS = ("golden", "llm", "human_blind")


def default_llm_evaluator(case, output, config):
    """默认裁判器：框架无关，可通过 set_evaluator 替换。"""
    responses = config.get("responses", {})
    if case["id"] in responses:
        return responses[case["id"]]
    dimensions = config.get("dimensions", ["quality"])
    score = float(config.get("default_score", 0.8))
    return {
        "scores": {dimension: score for dimension in dimensions},
        "reason": "默认裁判结果",
    }


class JudgeRegistry:
    """注册判定配置并执行判定。"""

    def __init__(self, store, observability):
        self.store = store
        self.observability = observability
        self.llm_evaluator = default_llm_evaluator

    def set_evaluator(self, evaluator):
        """注入外部裁判实现；不绑定具体模型供应商。"""
        if not callable(evaluator):
            raise ConfigError([{"field": "evaluator", "message": "裁判实现必须可调用"}])
        self.llm_evaluator = evaluator

    def register_config(self, config):
        """注册判定配置。"""
        errors = []
        if not config.get("id"):
            errors.append({"field": "id", "message": "缺少配置标识"})
        if config.get("method") not in SUPPORTED_METHODS:
            errors.append({"field": "method", "message": "不支持的判定方法"})
        if errors:
            raise ConfigError(errors)
        config_id = config["id"]
        version = config.get("version") or new_version("judge")
        existing = self.store.judges.get(config_id)
        if existing and version in existing["versions"]:
            raise ConflictError("判定配置版本已存在", field="version")
        record = dict(config)
        record.update({"version": version, "created_at": now_iso()})
        entry = self.store.judges.setdefault(config_id, {"versions": {}, "current": version})
        entry["versions"][version] = record
        self.store.save()
        return record

    def get_config(self, config_id, version=None):
        """获取判定配置版本。"""
        entry = self.store.judges.get(config_id)
        if not entry:
            raise NotFoundError("判定配置不存在: {}".format(config_id), target=config_id)
        resolved = version or entry["current"]
        if resolved not in entry["versions"]:
            raise NotFoundError("判定配置版本不存在: {}@{}".format(config_id, resolved),
                                target=resolved)
        return entry["versions"][resolved]

    def resolve_ref(self, judge_ref):
        """解析运行上下文中的判定引用。"""
        config_id = judge_ref.get("config_id") or judge_ref.get("id")
        version = judge_ref.get("version")
        config = self.get_config(config_id, version)
        return config_id, config

    def judge_case(self, case_result, case, judge_ref):
        """执行一次判定并返回统一判定记录；非即时判定返回 None。"""
        config_id, config = self.resolve_ref(judge_ref)
        method = config["method"]
        if method == "golden":
            return self._golden(case_result, case, config_id, config)
        if method == "llm":
            return self._llm(case_result, case, config_id, config)
        return None

    @staticmethod
    def _actual_output(case_result):
        output = case_result.get("output")
        if isinstance(output, dict) and "output" in output:
            return output["output"]
        return output

    def _golden(self, case_result, case, config_id, config):
        """按期望输出与匹配规则判定。"""
        rule = dict(case.get("judgment_rule") or config.get("config", {}).get("rule") or {})
        rule_type = rule.get("type", "exact")
        actual = self._actual_output(case_result)
        expected = case.get("expected_output")
        if rule_type == "contains":
            passed = str(expected) in str(actual)
        elif rule_type == "regex":
            passed = re.search(str(expected), str(actual)) is not None
        else:
            passed = str(actual) == str(expected)
        return {
            "case_id": case["id"],
            "method": "golden",
            "method_version": "{}@{}".format(config_id, config["version"]),
            "conclusion": "pass" if passed else "fail",
            "score": 1.0 if passed else 0.0,
            "reason": "Golden {} 判定".format(rule_type),
            "evidence": {"expected": expected, "actual": actual, "rule": rule},
            "raw_output": actual,
            "error": None,
            "created_at": now_iso(),
        }

    def _llm(self, case_result, case, config_id, config):
        """调用裁判器并校验结构化输出。"""
        judge_config = config.get("config", {})
        raw = self.llm_evaluator(case, self._actual_output(case_result), judge_config)
        base = {
            "case_id": case["id"],
            "method": "llm",
            "method_version": "{}@{}".format(config_id, config["version"]),
            "raw_output": raw,
            "created_at": now_iso(),
        }
        dimensions = judge_config.get("dimensions", ["quality"])
        valid = (
            isinstance(raw, dict)
            and isinstance(raw.get("scores"), dict)
            and all(dimension in raw["scores"] for dimension in dimensions)
            and all(isinstance(value, (int, float)) for value in raw["scores"].values())
        )
        if not valid:
            base.update({
                "conclusion": "error",
                "score": None,
                "reason": "裁判输出不符合结构化判定契约",
                "evidence": {"dimensions": dimensions},
                "error": "invalid_judgment_output",
            })
            return base

        average = sum(raw["scores"].values()) / len(raw["scores"])
        threshold = float(judge_config.get("pass_threshold", 0.7))
        base.update({
            "conclusion": "pass" if average >= threshold else "fail",
            "score": average,
            "reason": raw.get("reason", ""),
            "evidence": {"scores": raw["scores"], "dimensions": dimensions},
            "error": None,
        })
        return base

    def create_blind_task(self, run_id, agent_id, case_results, dimensions=None,
                          config_id="human_blind", version=None):
        """创建人工盲评任务，内部保存来源映射但对外隐藏。"""
        task_id = new_id("blind")
        source_map = {item["case_id"]: agent_id for item in case_results}
        items = []
        for item in case_results:
            items.append({
                "case_id": item["case_id"],
                "output": item.get("output"),
                "dimensions": list(dimensions or ["quality"]),
                "reviews": [],
            })
        task = {
            "id": task_id,
            "run_id": run_id,
            "items": items,
            "source_map": source_map,
            "violations": [],
            "version": version or new_version("human"),
            "created_at": now_iso(),
        }
        self.store.blind_tasks[task_id] = task
        self.store.save()
        return self._sanitize_task(task)

    def _sanitize_task(self, task):
        return {
            "id": task["id"],
            "run_id": task["run_id"],
            "items": [
                {
                    "case_id": item["case_id"],
                    "output": item["output"],
                    "dimensions": item["dimensions"],
                    "reviews": item["reviews"],
                }
                for item in task["items"]
            ],
            "violations": list(task["violations"]),
            "version": task["version"],
        }

    def get_blind_case(self, task_id, case_id, include_source=False):
        """获取盲评用例；请求来源信息时拒绝并记录违规。"""
        task = self.store.blind_tasks.get(task_id)
        if not task:
            raise NotFoundError("盲评任务不存在: {}".format(task_id), target=task_id)
        if include_source:
            violation = {
                "task_id": task_id,
                "case_id": case_id,
                "timestamp": now_iso(),
            }
            task["violations"].append(violation)
            self.observability.log(
                "WARN", "blind_source_access_denied", run_id=task["run_id"], case_id=case_id,
                message="评审人尝试查看被隐藏的智能体身份", attributes=violation,
            )
            self.store.save()
            raise StateError("盲评模式下禁止查看智能体身份或来源信息")
        for item in task["items"]:
            if item["case_id"] == case_id:
                return {
                    "task_id": task_id,
                    "case_id": item["case_id"],
                    "output": item["output"],
                    "dimensions": item["dimensions"],
                    "reviews": item["reviews"],
                }
        raise NotFoundError("盲评用例不存在: {}".format(case_id), target=case_id)

    def submit_blind_review(self, task_id, case_id, reviewer, scores, reason=""):
        """提交人工评分并生成统一判定记录。"""
        task = self.store.blind_tasks.get(task_id)
        if not task:
            raise NotFoundError("盲评任务不存在: {}".format(task_id), target=task_id)
        item = next((entry for entry in task["items"] if entry["case_id"] == case_id), None)
        if not item:
            raise NotFoundError("盲评用例不存在: {}".format(case_id), target=case_id)
        if not isinstance(scores, dict) or not scores:
            raise ConfigError([{"field": "scores", "message": "评分不能为空"}])
        review = {"reviewer": reviewer, "scores": scores, "reason": reason, "at": now_iso()}
        item["reviews"].append(review)
        average = sum(float(value) for value in scores.values()) / len(scores)
        judgment = {
            "case_id": case_id,
            "method": "human_blind",
            "method_version": "human_blind@{}".format(task["version"]),
            "conclusion": "pass" if average >= 0.7 else "fail",
            "score": average,
            "reason": reason,
            "evidence": {"scores": scores, "reviewer": reviewer},
            "raw_output": item["output"],
            "error": None,
            "created_at": now_iso(),
        }
        self.store.save()
        return judgment

    def summarize(self, case_result):
        """汇总多判定结果并标记不一致用例为需复核。"""
        judgments = case_result.get("judgments", [])
        conclusions = set()
        for judgment in judgments:
            conclusion = judgment.get("conclusion")
            if conclusion in ("pass", "fail"):
                conclusions.add(conclusion)
            elif conclusion == "error":
                conclusions.add("review")
        case_result["needs_review"] = len(conclusions) > 1
        return case_result
