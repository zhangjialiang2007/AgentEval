/** 框架无关的 TypeScript API 客户端，可在任意前端框架中复用。 */

import type {
  AgentConfig,
  DatasetVersion,
  EvalRun,
  Experiment,
  ExperimentConfig,
  GoldenCase,
  JudgeConfig,
  JudgeRef,
  MetricSnapshot,
  Report,
  RunConfig,
} from './contracts';

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly details: unknown;

  constructor(status: number, message: string, code?: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export class AgentEvalClient {
  constructor(private readonly baseUrl: string = 'http://127.0.0.1:8000') {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) },
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = payload as { message?: string; code?: string };
      throw new ApiError(
        response.status,
        error.message ?? `请求失败: ${response.status}`,
        error.code,
        payload,
      );
    }
    return payload as T;
  }

  private post<T>(path: string, body: unknown = {}): Promise<T> {
    return this.request<T>(path, { method: 'POST', body: JSON.stringify(body) });
  }

  health(): Promise<{ status: string }> {
    return this.request('/health');
  }

  registerAgent(config: AgentConfig): Promise<AgentConfig> {
    return this.post('/agents', config);
  }

  getAgent(id: string): Promise<AgentConfig> {
    return this.request(`/agents/${encodeURIComponent(id)}`);
  }

  listAgentVersions(id: string): Promise<{ current: string; versions: AgentConfig[] }> {
    return this.request(`/agents/${encodeURIComponent(id)}/versions`);
  }

  createDataset(name: string, version: string, cases: GoldenCase[],
                parentVersion?: string): Promise<DatasetVersion> {
    return this.post('/datasets', { name, version, cases, parent_version: parentVersion });
  }

  getDataset(name: string, version?: string): Promise<DatasetVersion> {
    const suffix = version ? `/${encodeURIComponent(version)}` : '';
    return this.request(`/datasets/${encodeURIComponent(name)}${suffix}`);
  }

  selectDataset(name: string, version: string, selector: Record<string, unknown>) {
    return this.post(`/datasets/${encodeURIComponent(name)}/${encodeURIComponent(version)}/select`,
      selector);
  }

  registerJudgeConfig(config: JudgeConfig): Promise<JudgeConfig> {
    return this.post('/judges/configs', config);
  }

  createRun(config: RunConfig): Promise<EvalRun> {
    return this.post('/runs', config);
  }

  getRun(id: string): Promise<EvalRun> {
    return this.request(`/runs/${encodeURIComponent(id)}`);
  }

  executeRun(id: string): Promise<EvalRun> {
    return this.post(`/runs/${encodeURIComponent(id)}/execute`);
  }

  reproduceRun(id: string): Promise<EvalRun> {
    return this.post(`/runs/${encodeURIComponent(id)}/reproduce`);
  }

  getReproducibility(id: string): Promise<{ reproducible: boolean; missing: string[] }> {
    return this.request(`/runs/${encodeURIComponent(id)}/reproducibility`);
  }

  createBlindTask(payload: {
    run_id: string;
    agent_id: string;
    case_results: unknown[];
    dimensions?: string[];
    config_id?: string;
    version?: string;
  }): Promise<{ id: string; run_id: string; items: Record<string, unknown>[] }> {
    return this.post('/blind-tasks', payload);
  }

  getBlindCase(taskId: string, caseId: string) {
    return this.request(`/blind-tasks/${encodeURIComponent(taskId)}/cases/${encodeURIComponent(caseId)}`);
  }

  submitBlindReview(taskId: string, payload: {
    case_id: string;
    reviewer: string;
    scores: Record<string, number>;
    reason?: string;
  }): Promise<Record<string, unknown>> {
    return this.post(`/blind-tasks/${encodeURIComponent(taskId)}/reviews`, payload);
  }

  createExperiment(config: ExperimentConfig): Promise<Experiment> {
    return this.post('/experiments', config);
  }

  getExperiment(id: string): Promise<Experiment> {
    return this.request(`/experiments/${encodeURIComponent(id)}`);
  }

  executeExperiment(id: string): Promise<Experiment> {
    return this.post(`/experiments/${encodeURIComponent(id)}/execute`);
  }

  analyzeExperiment(id: string): Promise<Experiment> {
    return this.post(`/experiments/${encodeURIComponent(id)}/analyze`);
  }

  getExperimentRetrospective(id: string): Promise<Record<string, unknown>> {
    return this.request(`/experiments/${encodeURIComponent(id)}/retrospective`);
  }

  getMetrics(runId: string, agentId?: string) {
    const params = new URLSearchParams({ run_id: runId });
    if (agentId) {
      params.set('agent_id', agentId);
    }
    return this.request<{ overall?: MetricSnapshot; snapshots?: MetricSnapshot[]; cases?: unknown[] }>(
      `/observability/metrics?${params.toString()}`,
    );
  }

  getTrace(traceId: string): Promise<Record<string, unknown>> {
    return this.request(`/observability/traces/${encodeURIComponent(traceId)}`);
  }

  getLogs(runId: string, caseId?: string): Promise<Record<string, unknown>[]> {
    const params = new URLSearchParams({ run_id: runId });
    if (caseId) {
      params.set('case_id', caseId);
    }
    return this.request(`/observability/logs?${params.toString()}`);
  }

  drilldown(runId: string, metric: 'exception' | 'latency' | 'score', threshold = 0) {
    return this.post('/observability/drilldown', { run_id: runId, metric, threshold });
  }

  generateReport(runId: string): Promise<Report> {
    return this.post('/reports/generate', { run_id: runId });
  }

  getReport(runId: string): Promise<Report> {
    return this.request(`/reports/${encodeURIComponent(runId)}`);
  }

  compareReports(runIdA: string, runIdB: string, confirm = false) {
    return this.post('/reports/compare', {
      run_id_a: runIdA,
      run_id_b: runIdB,
      confirm,
    });
  }

  exportReport(runId: string): Promise<Record<string, unknown>> {
    return this.request(`/reports/${encodeURIComponent(runId)}/export`);
  }

  addRetrospective(runId: string, payload: {
    conclusion: string;
    owner: string;
    actions: string[];
  }): Promise<Report> {
    return this.post(`/reports/${encodeURIComponent(runId)}/retrospective`, payload);
  }
}
