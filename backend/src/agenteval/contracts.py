"""平台通用数据契约。

所有对外返回的对象均为 JSON 可序列化字典，便于前端与 API 直接消费。
本模块只声明结构，不绑定任何具体框架或存储实现。
"""

from typing import Any, Dict, List, Optional, TypedDict


class AgentConfig(TypedDict, total=False):
    """智能体接入配置：描述如何调用以及输入输出的映射方式。"""

    id: str
    version: str
    protocol: str
    parameters: Dict[str, Any]
    input_mapping: Dict[str, str]
    output_mapping: Dict[str, str]
    dimensions: List[str]
    created_at: str


class GoldenCase(TypedDict, total=False):
    """评测用例：必须携带期望输出或判定规则之一。"""

    id: str
    input: Any
    context: Any
    expected_output: Any
    judgment_rule: Dict[str, Any]
    tags: List[str]
    difficulty: str
    scenario: str


class DatasetVersion(TypedDict, total=False):
    """不可变数据集版本。"""

    name: str
    version: str
    parent_version: Optional[str]
    cases: List[GoldenCase]
    created_at: str
    published: bool


class JudgeConfig(TypedDict, total=False):
    """判定配置：golden、llm、human_blind 共享同一注册入口。"""

    id: str
    version: str
    method: str
    config: Dict[str, Any]
    created_at: str


class RunContext(TypedDict, total=False):
    """评测运行的版本化上下文，决定一次评测是否可复现。"""

    goal: str
    agent_id: str
    agent_version: str
    dataset_name: str
    dataset_version: str
    judge_configs: List[Dict[str, Any]]
    metrics: List[str]
    baseline: Dict[str, Any]
    parameters: Dict[str, Any]
    case_ids: List[str]


class StageState(TypedDict, total=False):
    """生命周期阶段状态。"""

    name: str
    status: str
    input: Dict[str, Any]
    output: Dict[str, Any]
    error: Optional[str]


class Judgment(TypedDict, total=False):
    """统一判定记录：不同判定方式共用，便于汇总与复核。"""

    case_id: str
    method: str
    method_version: str
    conclusion: str
    score: Optional[float]
    reason: str
    evidence: Dict[str, Any]
    raw_output: Any
    error: Optional[str]
    created_at: str


class CaseResult(TypedDict, total=False):
    """单用例执行与判定结果。"""

    case_id: str
    dataset_version: str
    case_snapshot: Dict[str, Any]
    output: Any
    raw_output: Any
    execution_status: str
    error: Optional[str]
    judgments: List[Judgment]
    needs_review: bool
    trace_id: str
    latency_ms: float
    cost: float


class EvalRun(TypedDict, total=False):
    """一次完整评测。"""

    id: str
    name: str
    goal: str
    context: RunContext
    stages: Dict[str, StageState]
    case_results: List[CaseResult]
    status: str
    current_stage: str
    exceptions: List[Dict[str, Any]]
    created_at: str
    finished_at: Optional[str]
    reproducibility: Dict[str, Any]


class TraceSpan(TypedDict, total=False):
    """链路片段。"""

    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    name: str
    start: str
    end: str
    status: str
    attributes: Dict[str, Any]


class LogEntry(TypedDict, total=False):
    """结构化日志。"""

    timestamp: str
    level: str
    event: str
    run_id: Optional[str]
    case_id: Optional[str]
    trace_id: Optional[str]
    message: str
    attributes: Dict[str, Any]


class MetricSnapshot(TypedDict, total=False):
    """评测指标快照。"""

    run_id: str
    agent_id: Optional[str]
    success_rate: float
    avg_latency_ms: float
    p95_latency_ms: float
    total_cost: float
    score_distribution: Dict[str, float]
    exception_count: int
    case_count: int


class Report(TypedDict, total=False):
    """评测报告：以证据链为核心。"""

    run_id: str
    context: Dict[str, Any]
    summary: Dict[str, Any]
    dimensions: Dict[str, Any]
    exceptions: List[Dict[str, Any]]
    evidence_refs: List[Dict[str, Any]]
    generated_at: str
    retrospective: Optional[Dict[str, Any]]


class Experiment(TypedDict, total=False):
    """A/B 实验。"""

    id: str
    name: str
    goal: str
    dataset_name: str
    dataset_version: str
    metrics: List[str]
    groups: List[Dict[str, Any]]
    assignments: List[Dict[str, Any]]
    stop_condition: Dict[str, Any]
    status: str
    analysis: Dict[str, Any]
    report_generated_at: Optional[str]
    created_at: str


# 统一的八阶段评测生命周期，顺序即执行顺序。
LIFECYCLE_STAGES = [
    "goal_definition",
    "dataset_preparation",
    "baseline_setup",
    "execution",
    "judging",
    "human_review",
    "statistical_analysis",
    "report_review",
]

# 阶段中文说明，供 API 与文档展示。
STAGE_LABELS = {
    "goal_definition": "目标定义",
    "dataset_preparation": "数据集准备",
    "baseline_setup": "基线设定",
    "execution": "评测执行",
    "judging": "结果判定",
    "human_review": "人工复核",
    "statistical_analysis": "统计分析",
    "report_review": "报告复盘",
}
