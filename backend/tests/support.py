"""测试辅助：构造可复用的平台实例与评测配置。"""

from agenteval import AgentEvalPlatform

AGENT_A = {
    "id": "agent-a",
    "version": "v1",
    "protocol": "echo",
    "parameters": {"prefix": "A:", "cost": 0.02},
    "input_mapping": {"prompt": "input"},
    "output_mapping": {"output": "text", "cost": "usage.cost"},
    "dimensions": ["quality", "correctness"],
}

AGENT_B = {
    "id": "agent-b",
    "version": "v1",
    "protocol": "echo",
    "parameters": {"prefix": "B:", "cost": 0.01},
    "input_mapping": {"prompt": "input"},
    "output_mapping": {"output": "text", "cost": "usage.cost"},
    "dimensions": ["quality", "correctness"],
}

CASES = [
    {
        "id": "c1",
        "input": "hello",
        "context": "greeting",
        "expected_output": "A:hello",
        "tags": ["smoke"],
        "difficulty": "easy",
        "scenario": "greeting",
    },
    {
        "id": "c2",
        "input": "world",
        "context": "greeting",
        "expected_output": "A:world",
        "tags": ["smoke", "core"],
        "difficulty": "easy",
        "scenario": "greeting",
    },
    {
        "id": "c3",
        "input": "agent",
        "context": "domain",
        "judgment_rule": {"type": "contains", "value": "agent"},
        "tags": ["core"],
        "difficulty": "medium",
        "scenario": "domain",
    },
]

GOLDEN_CONFIG = {"id": "golden", "version": "v1", "method": "golden", "config": {}}
LLM_CONFIG = {
    "id": "llm",
    "version": "v1",
    "method": "llm",
    "config": {"dimensions": ["quality"], "default_score": 0.8, "pass_threshold": 0.7},
}
HUMAN_CONFIG = {
    "id": "human",
    "version": "v1",
    "method": "human_blind",
    "config": {"dimensions": ["quality"]},
}

GOLDEN_REF = {"config_id": "golden", "version": "v1"}
LLM_REF = {"config_id": "llm", "version": "v1"}
HUMAN_REF = {"config_id": "human", "version": "v1"}


def build_platform(store_path=None):
    """注册两个智能体、一个 Golden 数据集和三类判定配置。"""
    platform = AgentEvalPlatform(store_path)
    platform.agents.register(AGENT_A)
    platform.agents.register(AGENT_B)
    platform.datasets.create("smoke", "v1", CASES)
    platform.judges.register_config(GOLDEN_CONFIG)
    platform.judges.register_config(LLM_CONFIG)
    platform.judges.register_config(HUMAN_CONFIG)
    return platform


def run_config(name="run-a", agent_id="agent-a", judge_configs=None, case_ids=None):
    """构造标准评测任务配置。"""
    return {
        "name": name,
        "goal": "验证通用评测流程",
        "agent_id": agent_id,
        "agent_version": "v1",
        "dataset_name": "smoke",
        "dataset_version": "v1",
        "judge_configs": judge_configs if judge_configs is not None else [GOLDEN_REF, LLM_REF],
        "metrics": ["success_rate", "avg_latency_ms", "judge_score"],
        "baseline": {"name": "baseline-v1"},
        "parameters": {"selector": {"tags": ["smoke", "core"]}},
        "case_ids": case_ids if case_ids is not None else ["c1", "c2", "c3"],
    }
