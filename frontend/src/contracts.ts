/** 前端与 API 共享的数据契约，字段与后端 contracts.py 对齐。 */

export type JsonObject = Record<string, unknown>;

export interface AgentConfig {
  id: string;
  version?: string;
  protocol: string;
  parameters: JsonObject;
  input_mapping: Record<string, string>;
  output_mapping: Record<string, string>;
  dimensions: string[];
  created_at?: string;
}

export interface GoldenCase {
  id: string;
  input: unknown;
  context?: unknown;
  expected_output?: unknown;
  judgment_rule?: JsonObject;
  tags?: string[];
  difficulty?: string;
  scenario?: string;
}

export interface DatasetVersion {
  name: string;
  version: string;
  parent_version?: string | null;
  cases: GoldenCase[];
  created_at?: string;
  published?: boolean;
}

export interface JudgeConfig {
  id: string;
  version?: string;
  method: 'golden' | 'llm' | 'human_blind';
  config: JsonObject;
  created_at?: string;
}

export interface JudgeRef {
  config_id: string;
  version: string;
}

export interface StageState {
  name: string;
  label?: string;
  status: string;
  input: JsonObject;
  output: JsonObject;
  error?: string | null;
}

export interface Judgment {
  case_id: string;
  method: string;
  method_version: string;
  conclusion: string;
  score?: number | null;
  reason?: string;
  evidence?: JsonObject;
  raw_output?: unknown;
  error?: string | null;
  created_at?: string;
}

export interface CaseResult {
  case_id: string;
  dataset_version?: string;
  case_snapshot?: JsonObject;
  output?: unknown;
  raw_output?: unknown;
  execution_status: string;
  error?: string | null;
  judgments: Judgment[];
  needs_review: boolean;
  trace_id?: string;
  latency_ms?: number;
  cost?: number;
}

export interface EvalRun {
  id: string;
  name: string;
  goal: string;
  context: JsonObject;
  stages: Record<string, StageState>;
  case_results: CaseResult[];
  status: string;
  current_stage: string;
  exceptions: JsonObject[];
  created_at?: string;
  finished_at?: string | null;
  reproducibility?: JsonObject;
}

export interface RunConfig {
  name: string;
  goal: string;
  agent_id: string;
  agent_version: string;
  dataset_name: string;
  dataset_version: string;
  judge_configs?: JudgeRef[];
  metrics?: string[];
  baseline?: JsonObject;
  parameters?: JsonObject;
  case_ids?: string[];
  selector?: JsonObject;
}

export interface MetricSnapshot {
  run_id: string;
  agent_id?: string | null;
  success_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_cost: number;
  score_distribution: Record<string, number>;
  exception_count: number;
  case_count: number;
}

export interface Report {
  run_id: string;
  name?: string;
  context: JsonObject;
  summary: JsonObject;
  dimensions: Record<string, number>;
  exceptions: JsonObject[];
  evidence_refs: JsonObject[];
  generated_at: string;
  retrospective?: JsonObject | null;
}

export interface ExperimentConfig {
  name: string;
  goal: string;
  dataset_name: string;
  dataset_version: string;
  metrics?: string[];
  judge_configs?: JudgeRef[];
  stop_condition?: JsonObject;
  groups: Array<JsonObject & {
    name: string;
    role: 'control' | 'treatment';
    agent_id: string;
    agent_version: string;
  }>;
}

export interface Experiment {
  id: string;
  name: string;
  goal: string;
  dataset_name: string;
  dataset_version: string;
  metrics: string[];
  groups: JsonObject[];
  assignments: JsonObject[];
  stop_condition: JsonObject;
  status: string;
  analysis: JsonObject;
  report_generated_at?: string | null;
  created_at?: string;
}
