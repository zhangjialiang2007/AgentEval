"""评测执行编排：八阶段生命周期、用例级隔离与可复现上下文。"""

from time import perf_counter

from .contracts import LIFECYCLE_STAGES, STAGE_LABELS
from .errors import ConfigError, NotFoundError
from .versioning import build_run_context, missing_context_refs, new_id, now_iso


class Evaluator:
    """在所有能力层之上提供统一评测流程。"""

    def __init__(self, store, agent_registry, dataset_registry, judge_registry, observability):
        self.store = store
        self.agents = agent_registry
        self.datasets = dataset_registry
        self.judges = judge_registry
        self.observability = observability

    def _validate_config(self, config):
        """校验创建评测任务的必填字段与版本引用。"""
        errors = []
        for field in ("name", "goal", "agent_id", "agent_version",
                      "dataset_name", "dataset_version"):
            if not config.get(field):
                errors.append({"field": field, "message": "缺少必填字段"})
        if errors:
            raise ConfigError(errors)

        context = build_run_context(
            name=config["name"],
            goal=config["goal"],
            agent_id=config["agent_id"],
            agent_version=config["agent_version"],
            dataset_name=config["dataset_name"],
            dataset_version=config["dataset_version"],
            judge_configs=config.get("judge_configs", []),
            metrics=config.get("metrics", []),
            baseline=config.get("baseline", {}),
            parameters=config.get("parameters", {}),
            case_ids=config.get("case_ids", []),
        )
        missing = missing_context_refs(self.store, context)
        if missing:
            raise NotFoundError("评测引用无法解析: {}".format(", ".join(missing)),
                                target=missing)
        return context, missing

    def create_run(self, config):
        """创建评测任务并返回可查看的阶段状态。"""
        context, missing = self._validate_config(config)
        if not context["case_ids"]:
            selected = self.datasets.select(
                context["dataset_name"], context["dataset_version"], config.get("selector")
            )
            context["case_ids"] = selected["case_ids"]
        run_id = new_id("run")
        stages = {
            stage: {
                "name": stage,
                "label": STAGE_LABELS[stage],
                "status": "pending",
                "input": {},
                "output": {},
                "error": None,
            }
            for stage in LIFECYCLE_STAGES
        }
        run = {
            "id": run_id,
            "name": context["name"],
            "goal": context["goal"],
            "context": context,
            "stages": stages,
            "case_results": [],
            "status": "created",
            "current_stage": LIFECYCLE_STAGES[0],
            "exceptions": [],
            "created_at": now_iso(),
            "finished_at": None,
            "reproducibility": {"reproducible": not missing, "missing": missing},
        }
        self.store.runs[run_id] = run
        self.store.save()
        self.observability.log("INFO", "run_created", run_id=run_id,
                               message="评测任务已创建", attributes={"name": context["name"]})
        return run

    def get_run(self, run_id):
        """获取评测记录。"""
        run = self.store.runs.get(run_id)
        if not run:
            raise NotFoundError("评测不存在: {}".format(run_id), target=run_id)
        return run

    def _set_stage(self, run, stage, status, input_data=None, output_data=None, error=None):
        """更新阶段状态，并记录输入输出。"""
        run["stages"][stage].update({
            "status": status,
            "input": input_data or {},
            "output": output_data or {},
            "error": error,
        })
        run["current_stage"] = stage

    def _stop_pipeline(self, run, stage, message):
        """阶段输出缺失时停止后续阶段并保留已有输出。"""
        self._set_stage(run, stage, "error", error=message)
        index = LIFECYCLE_STAGES.index(stage)
        for remaining in LIFECYCLE_STAGES[index + 1:]:
            self._set_stage(run, remaining, "skipped", error="前置阶段输出缺失")
        run["status"] = "failed"
        run["exceptions"].append({"stage": stage, "reason": message, "timestamp": now_iso()})
        self.observability.log("ERROR", "stage_output_missing", run_id=run["id"],
                               message=message, attributes={"stage": stage})

    def execute_run(self, run_id):
        """执行八阶段评测流程。"""
        run = self.get_run(run_id)
        run["status"] = "running"
        context = run["context"]
        run_trace = self.observability.start_trace(run_id, None, "evaluation_run")
        self.observability.add_span(
            run_trace, "run.start", context["created_at"] if "created_at" in context else now_iso(),
            now_iso(), attributes={"run_id": run_id},
        )

        self._set_stage(run, "goal_definition", "completed",
                        {"goal": context["goal"], "metrics": context["metrics"]},
                        {"goal": context["goal"], "success_criteria": context["metrics"]})

        try:
            dataset = self.datasets.get(context["dataset_name"], context["dataset_version"])
        except NotFoundError as exc:
            self._stop_pipeline(run, "dataset_preparation", str(exc))
            self.store.save()
            return run
        cases = {case["id"]: case for case in dataset["cases"]
                 if case["id"] in context["case_ids"]}
        if not cases:
            self._stop_pipeline(run, "dataset_preparation", "数据集切片结果为空")
            self.store.save()
            return run
        self._set_stage(run, "dataset_preparation", "completed",
                        {"dataset": "{}@{}".format(context["dataset_name"],
                                                   context["dataset_version"]),
                         "selector": context["parameters"].get("selector", {})},
                        {"case_ids": list(cases.keys()), "case_count": len(cases)})

        self._set_stage(run, "baseline_setup", "completed",
                        {"baseline": context["baseline"]},
                        {"baseline": context["baseline"]})

        case_results = self._execute_cases(run, cases)
        if not case_results:
            self._stop_pipeline(run, "execution", "没有可执行的用例结果")
            self.store.save()
            return run
        run["case_results"] = case_results
        self._set_stage(run, "execution", "completed",
                        {"case_ids": list(cases.keys())},
                        {"case_count": len(case_results),
                         "exception_count": len(run["exceptions"])})

        judgment_count = self._judge_cases(run, cases)
        self._set_stage(run, "judging", "completed",
                        {"judge_configs": context["judge_configs"]},
                        {"judgment_count": judgment_count})

        blind_task_id = self._prepare_human_review(run)
        self._set_stage(run, "human_review", "completed",
                        {"judge_configs": context["judge_configs"]},
                        {"blind_task_id": blind_task_id})

        snapshot = self.observability.snapshot(
            run["id"], context["agent_id"], case_results
        )
        self._set_stage(run, "statistical_analysis", "completed",
                        {"metrics": context["metrics"]}, {"metrics": snapshot})

        self._set_stage(run, "report_review", "completed",
                        {"run_id": run["id"]}, {"status": "ready_for_report"})
        run["status"] = "completed"
        run["finished_at"] = now_iso()
        run["reproducibility"] = {
            "reproducible": not missing_context_refs(self.store, context),
            "missing": missing_context_refs(self.store, context),
        }
        self.observability.add_span(
            run_trace, "run.finish", now_iso(), now_iso(),
            attributes={"status": run["status"]},
        )
        self.store.save()
        return run

    def _execute_cases(self, run, cases):
        """逐用例执行并隔离失败。"""
        results = []
        context = run["context"]
        agent = self.agents.get(context["agent_id"], context["agent_version"])
        for case_id, case in cases.items():
            trace_id = self.observability.start_trace(run["id"], case_id, "case")
            start = perf_counter()
            raw_output = None
            output = None
            status = "success"
            error = None
            try:
                inputs = self.agents.map_input(agent, case)
                raw_output = self.agents.call(agent, inputs)
                output = self.agents.map_output(agent, raw_output)
            except Exception as exc:  # 单用例失败不影响同批次其他用例
                status = "error"
                error = str(exc)
                run["exceptions"].append({
                    "case_id": case_id,
                    "stage": "execution",
                    "reason": error,
                    "timestamp": now_iso(),
                })
            latency = (perf_counter() - start) * 1000
            end = now_iso()
            self.observability.add_span(
                trace_id, "agent.call", end, end, status=status,
                attributes={"case_id": case_id, "agent_id": context["agent_id"]},
            )
            if status == "success":
                self.observability.add_span(trace_id, "output.map", end, end)
            self.observability.log(
                "INFO" if status == "success" else "ERROR", "case_executed",
                run_id=run["id"], case_id=case_id, trace_id=trace_id,
                message=error or "用例执行完成", attributes={"status": status},
            )
            cost = 0.0
            if isinstance(output, dict):
                cost = float(output.get("cost") or 0.0)
            elif isinstance(raw_output, dict):
                cost = float((raw_output.get("usage") or {}).get("cost") or 0.0)
            self.observability.record_case_metric(
                run["id"], case_id, context["agent_id"], latency, cost,
                status == "success", exception=error,
            )
            results.append({
                "case_id": case_id,
                "dataset_version": context["dataset_version"],
                "case_snapshot": dict(case),
                "agent_id": context["agent_id"],
                "output": output,
                "raw_output": raw_output,
                "execution_status": status,
                "error": error,
                "judgments": [],
                "needs_review": False,
                "trace_id": trace_id,
                "latency_ms": latency,
                "cost": cost,
            })
        return results

    def _judge_cases(self, run, cases):
        """对成功执行的用例运行已配置判定方式。"""
        count = 0
        for case_result in run["case_results"]:
            if case_result["execution_status"] != "success":
                continue
            case = cases[case_result["case_id"]]
            for judge_ref in run["context"]["judge_configs"]:
                judgment = self.judges.judge_case(case_result, case, judge_ref)
                if judgment:
                    case_result["judgments"].append(judgment)
                    count += 1
                    score = judgment.get("score")
                    self.observability.record_case_metric(
                        run["id"], case_result["case_id"],
                        run["context"]["agent_id"], case_result["latency_ms"],
                        case_result["cost"], True, score=score,
                    )
            self.judges.summarize(case_result)
        return count

    def _prepare_human_review(self, run):
        """若配置了人工盲评，创建盲评任务并隐藏来源。"""
        for judge_ref in run["context"]["judge_configs"]:
            config_id, config = self.judges.resolve_ref(judge_ref)
            if config["method"] != "human_blind":
                continue
            dimensions = config.get("config", {}).get("dimensions", ["quality"])
            task = self.judges.create_blind_task(
                run["id"], run["context"]["agent_id"],
                [item for item in run["case_results"] if item["execution_status"] == "success"],
                dimensions=dimensions, config_id=config_id, version=config["version"],
            )
            return task["id"]
        return None

    def add_human_judgment(self, task_id, case_id, reviewer, scores, reason=""):
        """把人工盲评结果写回对应用例并重新汇总。"""
        judgment = self.judges.submit_blind_review(
            task_id, case_id, reviewer, scores, reason
        )
        task = self.store.blind_tasks[task_id]
        run = self.get_run(task["run_id"])
        for case_result in run["case_results"]:
            if case_result["case_id"] == case_id:
                case_result["judgments"].append(judgment)
                self.judges.summarize(case_result)
                break
        self.observability.snapshot(run["id"], run["context"]["agent_id"], run["case_results"])
        self.store.save()
        return judgment

    def reproduce(self, run_id):
        """按历史版本上下文创建新评测。"""
        run = self.get_run(run_id)
        missing = missing_context_refs(self.store, run["context"])
        if missing:
            raise NotFoundError("该记录不可直接复现，缺失版本: {}".format(", ".join(missing)),
                                target=missing)
        context = run["context"]
        return self.create_run({
            "name": context["name"] + "-repro",
            "goal": context["goal"],
            "agent_id": context["agent_id"],
            "agent_version": context["agent_version"],
            "dataset_name": context["dataset_name"],
            "dataset_version": context["dataset_version"],
            "judge_configs": context["judge_configs"],
            "metrics": context["metrics"],
            "baseline": context["baseline"],
            "parameters": context["parameters"],
            "case_ids": context["case_ids"],
        })

    def reproducibility(self, run_id):
        """返回历史评测的可复现状态。"""
        run = self.get_run(run_id)
        missing = missing_context_refs(self.store, run["context"])
        return {"run_id": run_id, "reproducible": not missing, "missing": missing}
