import React, { useEffect, useState } from 'react';
import { api } from '../api';

interface Props {
  onRefreshGlobal: () => void;
}

export default function IntegrationsConfig({ onRefreshGlobal }: Props) {
  const [status, setStatus] = useState<Record<string, any> | null>(null);
  const [awsInfo, setAwsInfo] = useState<Record<string, any> | null>(null);

  // Amazon Bedrock form state
  const [llmProvider, setLlmProvider] = useState('bedrock');
  const [bedrockModelId, setBedrockModelId] = useState('us.amazon.nova-lite-v1:0');
  const [guardrailId, setGuardrailId] = useState('');
  const [guardrailVersion, setGuardrailVersion] = useState('DRAFT');
  const [awsRegion, setAwsRegion] = useState('us-east-1');

  // MSIV Sandbox form state
  const [msivMode, setMsivMode] = useState('simulator');
  const [sandboxUrl, setSandboxUrl] = useState('https://sandbox.msivlabs.io');
  const [docsUrl, setDocsUrl] = useState('https://developers.msiv.io/msiv-docs');
  const [serverKey, setServerKey] = useState('');
  const [serverSecret, setServerSecret] = useState('');
  const [persistEnv, setPersistEnv] = useState(false);

  const [llmTest, setLlmTest] = useState<Record<string, any> | null>(null);
  const [msivTest, setMsivTest] = useState<Record<string, any> | null>(null);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [s, a] = await Promise.all([
        api.integrationsStatus(),
        fetch('/api/aws/status').then((r) => r.json()),
      ]);
      setStatus(s);
      setAwsInfo(a);
      setLlmProvider(s.llm.configured_provider || 'bedrock');
      setBedrockModelId(s.llm.active_model || 'us.amazon.nova-lite-v1:0');
      setGuardrailId(s.llm.bedrock_guardrail_id || '');
      setGuardrailVersion(s.llm.bedrock_guardrail_version || 'DRAFT');
      setAwsRegion(s.llm.aws_region || 'us-east-1');
      setMsivMode(s.msiv.configured_mode || 'simulator');
      setSandboxUrl(s.msiv.sandbox_base_url || 'https://sandbox.msivlabs.io');
      setDocsUrl(s.msiv.docs_base_url || 'https://developers.msiv.io/msiv-docs');
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function saveConfig() {
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.updateIntegrations({
        llm_provider: llmProvider,
        bedrock_model_id: bedrockModelId,
        bedrock_guardrail_id: guardrailId,
        bedrock_guardrail_version: guardrailVersion,
        aws_region: awsRegion,
        msiv_mode: msivMode,
        msiv_sandbox_base_url: sandboxUrl,
        msiv_docs_base_url: docsUrl,
        msiv_server_key: serverKey || undefined,
        msiv_server_secret: serverSecret || undefined,
        persist_to_env: persistEnv,
      });
      setServerKey('');
      setServerSecret('');
      setMsg({
        kind: 'ok',
        text: `Updated AWS Ibrv config (Provider: ${res.llm.active_provider} · Model: ${res.llm.active_model} · MSIV: ${res.msiv.active_mode}).`,
      });
      await load();
      onRefreshGlobal();
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleTestBedrock() {
    setBusy(true);
    setLlmTest(null);
    try {
      setLlmTest(await api.testLlm('Confirm Ibrv AWS Bedrock Converse connectivity in one short sentence.'));
      await load();
    } catch (e: any) {
      setLlmTest({ ok: false, error: e.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleTestMsiv() {
    setBusy(true);
    setMsivTest(null);
    try {
      setMsivTest(await api.testMsiv());
      await load();
    } catch (e: any) {
      setMsivTest({ ok: false, error: e.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>AWS Bedrock &amp; MSIV Cloud Integrations</h1>
          <p>Deployed on AWS Account <code>635891300000</code> using IAM Task Role authentication for Amazon Bedrock Converse API, Bedrock Guardrails, S3 Object Lock, DynamoDB, and per-tenant KMS keys.</p>
        </div>
        {status && (
          <div className="btn-row">
            <span className="badge badge-navy">AWS Account: {status.aws?.account_id || '635891300000'}</span>
            <span className={`badge ${status.llm.active_provider === 'bedrock' ? 'badge-green' : 'badge-amber'}`}>
              LLM: {status.llm.active_provider} ({status.llm.active_model})
            </span>
          </div>
        )}
      </div>

      {msg && <div className={`banner ${msg.kind === 'ok' ? 'banner-ok' : 'banner-err'}`}>{msg.text}</div>}

      {awsInfo && (
        <div className="grid-4" style={{ marginBottom: 16 }}>
          <div className="metric-card">
            <div className="metric-label">IAM Caller Identity</div>
            <div className="metric-value" style={{ fontSize: 16, color: awsInfo.caller_identity.authenticated ? 'var(--green-fg)' : 'var(--amber-fg)' }}>
              {awsInfo.caller_identity.authenticated ? `Acct ${awsInfo.caller_identity.account_id}` : 'Local / No AWS Creds'}
            </div>
            <div className="metric-sub">Target: {awsInfo.target_account_id} ({awsInfo.region})</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Audit S3 Object Lock</div>
            <div className="metric-value" style={{ fontSize: 15 }}>{awsInfo.stores.audit_s3_bucket}</div>
            <div className="metric-sub">Per-tenant KMS: {awsInfo.stores.per_tenant_kms_configured ? 'Active' : 'Local'}</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Workflows Store</div>
            <div className="metric-value" style={{ fontSize: 15 }}>{awsInfo.stores.workflows_ddb_table}</div>
            <div className="metric-sub">Durable state + approvals</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Bedrock Guardrail</div>
            <div className="metric-value" style={{ fontSize: 15 }}>{guardrailId || 'Not attached'}</div>
            <div className="metric-sub">PCI/PII + Prompt Attack filter</div>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card-title">1. Amazon Bedrock Model Gateway (IAM Role · Zero Static Keys)</div>
          <div className="form-grid">
            <div className="field">
              <label>Provider Mode</label>
              <select value={llmProvider} onChange={(e) => setLlmProvider(e.target.value)}>
                <option value="bedrock">Amazon Bedrock (Converse API via IAM)</option>
                <option value="mock">Deterministic Local Mock (offline)</option>
              </select>
            </div>
            <div className="field">
              <label>AWS Region</label>
              <input value={awsRegion} onChange={(e) => setAwsRegion(e.target.value)} />
            </div>
            <div className="field">
              <label>Bedrock Model / Inference Profile ID</label>
              <select value={bedrockModelId} onChange={(e) => setBedrockModelId(e.target.value)}>
                {(status?.llm?.recommended_bedrock_models || []).map((m: any) => (
                  <option key={m.id} value={m.id}>{m.label}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Bedrock Guardrail ID (auto-injected by Terraform)</label>
              <input value={guardrailId} onChange={(e) => setGuardrailId(e.target.value)} placeholder="Optional guardrail ID" />
            </div>
          </div>
          <div className="btn-row">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handleTestBedrock}>
              Test Amazon Bedrock Converse API
            </button>
          </div>
          {llmTest && (
            <div className={`banner ${llmTest.ok ? 'banner-ok' : 'banner-err'}`} style={{ marginTop: 12, marginBottom: 0 }}>
              <strong>{llmTest.ok ? 'Amazon Bedrock Connected' : 'Bedrock Check Failed'}</strong> ({llmTest.provider} · {llmTest.region} · {llmTest.latency_ms}ms)
              <div style={{ marginTop: 4 }}>{llmTest.response_preview || llmTest.error}</div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">2. MSIV Core Connector (Simulator or Live Sandbox)</div>
          <div className="form-grid">
            <div className="field">
              <label>Connector Mode</label>
              <select value={msivMode} onChange={(e) => setMsivMode(e.target.value)}>
                <option value="simulator">simulator (built-in deterministic MSIV Core + PCI Zone)</option>
                <option value="live_with_fallback">live_with_fallback</option>
                <option value="live">live (strict MSIV Sandbox REST)</option>
              </select>
            </div>
            <div className="field">
              <label>MSIV Sandbox Base URL</label>
              <input value={sandboxUrl} onChange={(e) => setSandboxUrl(e.target.value)} />
            </div>
            <div className="field">
              <label>Passport Server Key</label>
              <input type="password" value={serverKey} onChange={(e) => setServerKey(e.target.value)} placeholder="Optional live server_key" />
            </div>
            <div className="field">
              <label>Passport Server Secret</label>
              <input type="password" value={serverSecret} onChange={(e) => setServerSecret(e.target.value)} placeholder="Optional live server_secret" />
            </div>
          </div>
          <div className="btn-row">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handleTestMsiv}>
              Test MSIV Sandbox Auth
            </button>
          </div>
          {msivTest && (
            <div className={`banner ${msivTest.ok ? 'banner-ok' : 'banner-err'}`} style={{ marginTop: 12, marginBottom: 0 }}>
              <strong>{msivTest.ok ? 'MSIV Authenticated' : 'MSIV Check'}</strong> ({msivTest.latency_ms}ms)
              <div style={{ marginTop: 4 }}>{msivTest.error || `Tenant: ${msivTest.passport_tenant}`}</div>
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="btn-row" style={{ justifyContent: 'space-between' }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600 }}>
            <input type="checkbox" checked={persistEnv} onChange={(e) => setPersistEnv(e.target.checked)} />
            Save to local <code>.env</code> (optional when running locally)
          </label>
          <button type="button" className="btn btn-gold" disabled={busy} onClick={saveConfig}>
            {busy ? 'Saving...' : 'Apply Runtime Configuration'}
          </button>
        </div>
      </div>
    </div>
  );
}
