"""可观测性：metrics、tracing、logging 及其关联。"""

import re
import statistics
from uuid import uuid4

from .versioning import now_iso

_REDACT_PATTERNS = [
    re.compile(r"(?i)\b(token|secret|password|api[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)bearer\s+\S+"),
]


def redact_text(value):
    """按内置规则脱敏，避免原始凭据进入日志。"""
    if not isinstance(value, str):
        return value
    result = value
    for pattern in _REDACT_PATTERNS:
        result = pattern.sub("<redacted>", result)
    return result


class Observability:
    """围绕评测标识、用例标识和追踪标识组织三类信号。"""

    def __init__(self, store):
        self.store = store

    def start_trace(self, run_id, case_id=None, name="run"):
        """创建链路并返回 trace_id。"""
        trace_id = "trace-{}".format(uuid4().hex[:12])
        trace = {
            "trace_id": trace_id,
            "run_id": run_id,
            "case_id": case_id,
            "name": name,
            "spans": [],
            "incomplete": False,
            "created_at": now_iso(),
        }
        self.store.observability["traces"][trace_id] = trace
        self.log("INFO", "trace_started", run_id=run_id, case_id=case_id, trace_id=trace_id,
                 attributes={"name": name})
        return trace_id

    def add_span(self, trace_id, name, start, end, status="ok", attributes=None,
                 parent_span_id=None):
        """向链路追加片段；trace_id 缺失时记录链路不完整。"""
        trace = self.store.observability["traces"].get(trace_id)
        if not trace:
            self.log("WARN", "trace_incomplete", trace_id=trace_id,
                     attributes={"missing_trace": True, "span": name})
            return None
        span = {
            "trace_id": trace_id,
            "span_id": "span-{}".format(uuid4().hex[:8]),
            "parent_span_id": parent_span_id,
            "name": name,
            "start": start,
            "end": end,
            "status": status,
            "attributes": attributes or {},
        }
        trace["spans"].append(span)
        return span

    def log(self, level, event, run_id=None, case_id=None, trace_id=None, message="",
            attributes=None):
        """写入结构化日志；消息与字符串属性先脱敏。"""
        safe_attributes = {}
        for key, value in (attributes or {}).items():
            safe_attributes[key] = redact_text(value) if isinstance(value, str) else value
        entry = {
            "timestamp": now_iso(),
            "level": level,
            "event": event,
            "run_id": run_id,
            "case_id": case_id,
            "trace_id": trace_id,
            "message": redact_text(message),
            "attributes": safe_attributes,
        }
        self.store.observability["logs"].append(entry)
        return entry

    def record_case_metric(self, run_id, case_id, agent_id, latency_ms, cost, success,
                           score=None, exception=None):
        """保存用例级指标，供聚合与下钻使用。"""
        key = "{}::{}".format(run_id, case_id)
        self.store.observability["case_metrics"][key] = {
            "run_id": run_id,
            "case_id": case_id,
            "agent_id": agent_id,
            "latency_ms": float(latency_ms),
            "cost": float(cost),
            "success": bool(success),
            "score": score,
            "exception": exception,
        }

    def snapshot(self, run_id, agent_id, case_results):
        """聚合并保存评测指标快照。"""
        latencies = [float(item.get("latency_ms", 0)) for item in case_results]
        successes = [item for item in case_results if item.get("execution_status") == "success"]
        exceptions = [item for item in case_results if item.get("execution_status") != "success"]
        scores = []
        for item in case_results:
            for judgment in item.get("judgments", []):
                if judgment.get("score") is not None:
                    scores.append(float(judgment["score"]))

        distribution = {"lt_0.5": 0, "0.5_0.8": 0, "gte_0.8": 0}
        for score in scores:
            if score < 0.5:
                distribution["lt_0.5"] += 1
            elif score < 0.8:
                distribution["0.5_0.8"] += 1
            else:
                distribution["gte_0.8"] += 1

        ordered = sorted(latencies)
        if ordered:
            index = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
            p95 = ordered[index]
            average = statistics.mean(ordered)
        else:
            p95 = 0.0
            average = 0.0

        snapshot = {
            "run_id": run_id,
            "agent_id": agent_id,
            "success_rate": len(successes) / len(case_results) if case_results else 0.0,
            "avg_latency_ms": average,
            "p95_latency_ms": p95,
            "total_cost": sum(float(item.get("cost", 0)) for item in case_results),
            "score_distribution": distribution,
            "exception_count": len(exceptions),
            "case_count": len(case_results),
        }
        self.store.observability["snapshots"]["{}::{}".format(run_id, agent_id)] = snapshot
        return snapshot

    def get_metrics(self, run_id, agent_id=None):
        """按评测与智能体维度查询指标。"""
        if agent_id:
            snapshot = self.store.observability["snapshots"].get(
                "{}::{}".format(run_id, agent_id)
            )
            if not snapshot:
                return None
            return {"overall": snapshot, "cases": self._case_metrics(run_id, agent_id)}
        snapshots = [
            value for key, value in self.store.observability["snapshots"].items()
            if key.startswith("{}::".format(run_id))
        ]
        return {"snapshots": snapshots, "cases": self._case_metrics(run_id, None)}

    def _case_metrics(self, run_id, agent_id):
        result = []
        for value in self.store.observability["case_metrics"].values():
            if value["run_id"] == run_id and (agent_id is None or value["agent_id"] == agent_id):
                result.append(dict(value))
        return sorted(result, key=lambda item: item["case_id"])

    def get_trace(self, trace_id):
        """查询链路。"""
        trace = self.store.observability["traces"].get(trace_id)
        if not trace:
            return None
        return {
            "trace_id": trace_id,
            "run_id": trace["run_id"],
            "case_id": trace["case_id"],
            "incomplete": trace["incomplete"],
            "spans": sorted(trace["spans"], key=lambda span: span["start"]),
        }

    def get_logs(self, run_id=None, case_id=None):
        """按评测和用例查询按时间排序的日志。"""
        entries = self.store.observability["logs"]
        result = [
            dict(entry) for entry in entries
            if (run_id is None or entry.get("run_id") == run_id)
            and (case_id is None or entry.get("case_id") == case_id)
        ]
        return sorted(result, key=lambda entry: entry["timestamp"])

    def drilldown(self, run_id, metric="exception", threshold=0.0):
        """从指标下钻到贡献异常的用例。"""
        items = self._case_metrics(run_id, None)
        selected = []
        for item in items:
            if metric == "latency" and item["latency_ms"] > threshold:
                selected.append(item)
            elif metric == "score" and item.get("score") is not None \
                    and item["score"] < threshold:
                selected.append(item)
            elif metric == "exception" and not item["success"]:
                selected.append(item)
        return {
            "run_id": run_id,
            "metric": metric,
            "threshold": threshold,
            "cases": [{
                "case_id": item["case_id"],
                "trace_id": self._trace_id_for_case(run_id, item["case_id"]),
                "log_query": {"run_id": run_id, "case_id": item["case_id"]},
            } for item in selected],
        }

    def _trace_id_for_case(self, run_id, case_id):
        for trace in self.store.observability["traces"].values():
            if trace["run_id"] == run_id and trace["case_id"] == case_id:
                return trace["trace_id"]
        return None
