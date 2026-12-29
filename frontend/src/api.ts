const BASE = '/api';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    const msg = (data as { detail?: string } | null)?.detail || `HTTP ${resp.status}`;
    throw new Error(msg);
  }
  return data as T;
}

export const api = {
  health: () => request<Record<string, any>>('/health'),
  tenants: () => request<Array<Record<string, any>>>('/tenants'),
  registries: () => request<Record<string, any>>('/registries'),
  context: (tenant: string) => request<Record<string, any>>(`/brain/context/${tenant}`),
  knowledge: (q: string, role: string) =>
    request<Record<string, any>>(`/brain/knowledge?q=${encodeURIComponent(q)}&role=${encodeURIComponent(role)}`),
  analytics: (tenant: string, question: string) =>
    request<Record<string, any>>('/brain/analytics', {
      method: 'POST',
      body: JSON.stringify({ tenant, question }),
    }),
  configurePlan: (payload: Record<string, any>) =>
    request<Record<string, any>>('/configure/plan', { method: 'POST', body: JSON.stringify(payload) }),
  configureSandbox: (payload: Record<string, any>) =>
    request<Record<string, any>>('/configure/sandbox', { method: 'POST', body: JSON.stringify(payload) }),
  configurePromote: (payload: Record<string, any>) =>
    request<Record<string, any>>('/configure/promote', { method: 'POST', body: JSON.stringify(payload) }),
  resolveRun: (tenant: string) =>
    request<Record<string, any>>('/resolve/run', { method: 'POST', body: JSON.stringify({ tenant }) }),
  connectVirtualCard: (payload: Record<string, any>) =>
    request<Record<string, any>>('/connect/virtual-card', { method: 'POST', body: JSON.stringify(payload) }),
  migratePreview: (tenant: string) => request<Record<string, any>>(`/migrate/preview/${tenant}`),
  approvals: (tenant: string) => request<Array<Record<string, any>>>(`/approvals?tenant=${tenant}`),
  decideApproval: (approvalId: string, payload: Record<string, any>) =>
    request<Record<string, any>>(`/approvals/${approvalId}/decide`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  usage: (tenant: string) => request<Record<string, any>>(`/governance/usage/${tenant}`),
  updateAgentLimits: (payload: Record<string, any>) =>
    request<Record<string, any>>('/governance/agent-limits', { method: 'PUT', body: JSON.stringify(payload) }),
  audit: (tenant: string) => request<Array<Record<string, any>>>(`/audit?tenant=${tenant}`),
  verifyAudit: (tenant: string) => request<Record<string, any>>(`/audit/verify/${tenant}`),
  workflows: (tenant: string) => request<Array<Record<string, any>>>(`/workflows?tenant=${tenant}`),
  integrationsStatus: () => request<Record<string, any>>('/integrations/status'),
  updateIntegrations: (payload: Record<string, any>) =>
    request<Record<string, any>>('/integrations/config', { method: 'POST', body: JSON.stringify(payload) }),
  testLlm: (prompt?: string) =>
    request<Record<string, any>>('/integrations/llm/test', {
      method: 'POST',
      body: JSON.stringify({ prompt: prompt || 'Confirm Ibrv Model Gateway connectivity in one sentence.' }),
    }),
  testMsiv: () => request<Record<string, any>>('/integrations/msiv/test', { method: 'POST' }),
  syncKnowledge: (baseUrl?: string) =>
    request<Record<string, any>>(
      `/brain/knowledge/sync${baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : ''}`,
      { method: 'POST' },
    ),
};
