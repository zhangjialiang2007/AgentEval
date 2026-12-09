/** 最小原生 DOM 演示：使用 TypeScript SDK 走通一次完整评测。 */

import { AgentEvalClient, ApiError } from './client';
import type { JudgeRef } from './contracts';

const client = new AgentEvalClient();
const output = document.getElementById('output') as HTMLPreElement | null;
const status = document.getElementById('status');
const button = document.getElementById('run-demo') as HTMLButtonElement | null;

function show(message: string): void {
  if (status) {
    status.textContent = message;
  }
}

function render(payload: unknown): void {
  if (output) {
    output.textContent = JSON.stringify(payload, null, 2);
  }
}

async function runDemo(): Promise<void> {
  const suffix = Date.now().toString(36);
  const agentA = {
    id: `demo-a-${suffix}`,
    version: 'v1',
    protocol: 'echo',
    parameters: { prefix: 'A:', cost: 0.02 },
    input_mapping: { prompt: 'input' },
    output_mapping: { output: 'text', cost: 'usage.cost' },
    dimensions: ['quality', 'correctness'],
  };
  const agentB = {
    id: `demo-b-${suffix}`,
    version: 'v1',
    protocol: 'echo',
    parameters: { prefix: 'B:', cost: 0.01 },
    input_mapping: { prompt: 'input' },
    output_mapping: { output: 'text', cost: 'usage.cost' },
    dimensions: ['quality', 'correctness'],
  };
  const datasetName = `demo-${suffix}`;
  const cases = [
    { id: 'c1', input: 'hello', expected_output: 'A:hello', tags: ['smoke'] },
    { id: 'c2', input: 'world', expected_output: 'A:world', tags: ['smoke'] },
  ];
  const goldenId = `golden-${suffix}`;
  const judgeRef: JudgeRef = { config_id: goldenId, version: 'v1' };

  show('正在注册智能体、数据集与判定配置…');
  await client.registerAgent(agentA);
  await client.registerAgent(agentB);
  await client.createDataset(datasetName, 'v1', cases);
  await client.registerJudgeConfig({
    id: goldenId,
    version: 'v1',
    method: 'golden',
    config: {},
  });

  show('正在执行两个智能体的评测…');
  const config = {
    name: `demo-run-${suffix}`,
    goal: '演示同一平台评测不同智能体',
    agent_id: agentA.id,
    agent_version: 'v1',
    dataset_name: datasetName,
    dataset_version: 'v1',
    judge_configs: [judgeRef],
    metrics: ['success_rate', 'avg_latency_ms'],
    case_ids: ['c1', 'c2'],
  };
  const runA = await client.executeRun((await client.createRun(config)).id);
  const runB = await client.executeRun(
    (await client.createRun({ ...config, name: `${config.name}-b`, agent_id: agentB.id })).id,
  );
  const reportA = await client.generateReport(runA.id);
  const reportB = await client.generateReport(runB.id);
  const comparison = await client.compareReports(runA.id, runB.id);

  show('完成');
  render({ runA, runB, reportA, reportB, comparison });
}

button?.addEventListener('click', () => {
  runDemo().catch((error: unknown) => {
    const message = error instanceof ApiError ? error.message : String(error);
    show(`失败：${message}`);
    render(error);
  });
});
