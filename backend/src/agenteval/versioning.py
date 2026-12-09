"""版本化上下文工具。

评测记录只保存版本引用，不保存可变的“最新版本”指针。
"""

from datetime import datetime, timezone
from uuid import uuid4


def now_iso():
    """返回 UTC ISO 时间字符串。"""
    return datetime.now(timezone.utc).isoformat()


def new_version(prefix):
    """生成短版本标识。"""
    return "{}-{}".format(prefix, uuid4().hex[:8])


def new_id(prefix):
    """生成短实体标识。"""
    return "{}-{}".format(prefix, uuid4().hex[:10])


def build_run_context(name, goal, agent_id, agent_version, dataset_name, dataset_version,
                      judge_configs, metrics, baseline, parameters, case_ids):
    """构造评测运行的版本化上下文。"""
    return {
        "name": name,
        "goal": goal,
        "agent_id": agent_id,
        "agent_version": agent_version,
        "dataset_name": dataset_name,
        "dataset_version": dataset_version,
        "judge_configs": list(judge_configs or []),
        "metrics": list(metrics or []),
        "baseline": dict(baseline or {}),
        "parameters": dict(parameters or {}),
        "case_ids": list(case_ids or []),
    }


def missing_context_refs(store, context):
    """检查上下文中所有版本引用是否仍可解析。

    返回缺失引用描述列表；为空表示可复现。
    """
    missing = []
    agent_id = context.get("agent_id")
    agent_version = context.get("agent_version")
    agent = store.agents.get(agent_id)
    if not agent:
        missing.append("agent:{}".format(agent_id))
    elif agent_version not in agent["versions"]:
        missing.append("agent:{}@{}".format(agent_id, agent_version))

    dataset_name = context.get("dataset_name")
    dataset_version = context.get("dataset_version")
    dataset = store.datasets.get(dataset_name)
    if not dataset:
        missing.append("dataset:{}".format(dataset_name))
    elif dataset_version not in dataset["versions"]:
        missing.append("dataset:{}@{}".format(dataset_name, dataset_version))

    for judge_ref in context.get("judge_configs", []):
        judge_id = judge_ref.get("config_id") or judge_ref.get("id")
        judge_version = judge_ref.get("version")
        judge = store.judges.get(judge_id) if judge_id else None
        if not judge:
            missing.append("judge:{}".format(judge_id))
        elif judge_version and judge_version not in judge["versions"]:
            missing.append("judge:{}@{}".format(judge_id, judge_version))
    return missing
