import React, { useState } from 'react';
import { api } from '../api';

interface Props {
  tenant: string;
  onRefreshGlobal: () => void;
  onNavigate: (page: string) => void;
}

export default function ConfigureCopilot({ tenant, onRefreshGlobal, onNavigate }: Props) {
  const [journeyId, setJourneyId] = useState('launch-revolving-credit');
  const [prompt, setPrompt] = useState('Help me launch a revolving credit product with $50,000 corporate shared limit and 12x installments');
  const [programName, setProgramName] = useState('Revolving Credit Visa Classic');
  const [sharedLimit, setSharedLimit] = useState(50000);
  const [annualFee, setAnnualFee] = useState(0);
  const [maxInst, setMaxInst] = useState(12);
  const [draft, setDraft] = useState<Record<string, any> | null>(null);
  const [wfRun, setWfRun] = useState<Record<string, any> | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function handleDraft() {
    setBusy(true);
    setErr('');
    setWfRun(null);
    try {
      const res = await api.configurePlan({
        tenant,
        sub: 'pm-alice',
        role: 'product_manager',
        journey_id: journeyId,
        prompt,
        overrides: {
          name: programName,
          shared_limit: { mode: 'corporate', amount: Number(sharedLimit) },
          fees: { annual: Number(annualFee), late_payment: { percent: 2.0 } },
          installments: { max: Number(maxInst), interest: { monthly_percent: 1.99 } },
        },
      });
      setDraft(res);
      onRefreshGlobal();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSandbox() {
    if (!draft) return;
    setBusy(true);
    setErr('');
    try {
      const res = await api.configureSandbox({
        tenant,
        sub: 'pm-alice',
        role: 'product_manager',
        manifest: draft.manifest,
      });
      setWfRun(res);
      onRefreshGlobal();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function handlePromote() {
    if (!draft) return;
    setBusy(true);
    setErr('');
    try {
      const res = await api.configurePromote({
        tenant,
        sub: 'pm-alice',
        role: 'product_manager',
        manifest: draft.manifest,
      });
      setWfRun(res);
      onRefreshGlobal();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Launch &amp; Configure Copilot</h1>
          <p>Guided journeys from business intent to a sandbox-tested MSIV product, promoted via maker-checker approval.</p>
        </div>
        <span className="badge badge-navy">Pillar 1 · Safe Executor (R1 Sandbox → R2 Prod)</span>
      </div>

      {err && <div className="banner banner-err">{err}</div>}

      <div className="grid-2">
        <div className="card">
          <div className="card-title">1. Guided Journey Input</div>
          <div className="form-grid">
            <div className="field">
              <label>Curated Journey</label>
              <select value={journeyId} onChange={(e) => setJourneyId(e.target.value)}>
                <option value="launch-revolving-credit">launch-revolving-credit (v1.3)</option>
                <option value="onboard-corporate-program">onboard-corporate-program (v1.1)</option>
                <option value="configure-fees-installments">configure-fees-installments (v1.0)</option>
              </select>
            </div>
            <div className="field">
              <label>Program Name</label>
              <input value={programName} onChange={(e) => setProgramName(e.target.value)} />
            </div>
            <div className="field">
              <label>Shared Limit (USD)</label>
              <input type="number" value={sharedLimit} onChange={(e) => setSharedLimit(Number(e.target.value))} />
            </div>
            <div className="field">
              <label>Annual Fee / Max Installments</label>
              <div style={{ display: 'flex', gap: 6 }}>
                <input type="number" value={annualFee} onChange={(e) => setAnnualFee(Number(e.target.value))} title="Annual fee" />
                <input type="number" value={maxInst} onChange={(e) => setMaxInst(Number(e.target.value))} title="Max installments" />
              </div>
            </div>
          </div>
          <div className="field" style={{ marginBottom: 12 }}>
            <label>Business Intent</label>
            <textarea rows={2} value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          </div>
          <div className="btn-row">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handleDraft}>
              {busy ? 'Working...' : 'Draft Plan via Capability Graph'}
            </button>
            <button type="button" className="btn" disabled={busy || !draft} onClick={handleSandbox}>
              Apply &amp; Test in Sandbox (R1)
            </button>
            <button type="button" className="btn btn-gold" disabled={busy || !draft} onClick={handlePromote}>
              Promote to Production (R2)
            </button>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>2. Ibrv Brain · Capability Graph Expansion</span>
            {draft && <span className="badge badge-blue">{draft.model_meta.provider}</span>}
          </div>
          {!draft ? (
            <p style={{ color: 'var(--muted)' }}>Click <strong>Draft Plan via Capability Graph</strong> to map your intent across MSIV products, features, configuration schemas, APIs, events, and accounting entries.</p>
          ) : (
            <>
              <div className="banner banner-info">{draft.assistant_guidance}</div>
              <div className="cg-chain">
                <div className="cg-row"><strong>Intent</strong><span>{draft.capability_path.intent}</span></div>
                <div className="cg-row"><strong>Products</strong><span>{draft.capability_path.products.join(' · ')}</span></div>
                <div className="cg-row"><strong>Features</strong><span>{draft.capability_path.features.join(' · ')}</span></div>
                <div className="cg-row"><strong>MSIV APIs</strong><span>{draft.capability_path.apis.join(' · ')}</span></div>
                <div className="cg-row"><strong>Events</strong><span>{draft.capability_path.events.join(' · ')}</span></div>
                <div className="cg-row accent"><strong>Accounting</strong><span>{draft.capability_path.accounting.join(' · ')}</span></div>
              </div>
            </>
          )}
        </div>
      </div>

      {draft && (
        <div className="card">
          <div className="card-title">3. Typed Configuration Manifest (YAML)</div>
          <pre className="code-pre">{draft.manifest_yaml}</pre>
        </div>
      )}

      {wfRun && (
        <div className="card">
          <div className="card-title">
            <span>4. Safe Executor Pipeline · {wfRun.workflow_id}</span>
            <span className={`badge ${wfRun.status === 'COMPLETED' ? 'badge-green' : wfRun.status === 'WAITING_APPROVAL' ? 'badge-amber' : 'badge-red'}`}>
              {wfRun.status}
            </span>
          </div>
          <div className="steps-strip">
            {wfRun.steps.map((s: any) => (
              <div key={s.step_num} className={`step-tile ${s.status}`}>
                <div style={{ color: 'var(--muted)' }}>{s.step_num} · {s.done_by}</div>
                <strong>{s.step_name}</strong>
                <div>{s.status}</div>
              </div>
            ))}
          </div>

          {wfRun.status === 'WAITING_APPROVAL' && (
            <div className="banner banner-warn">
              <strong>Maker-Checker Gate Paused ({wfRun.approval_id}):</strong> {wfRun.result.reason}. Plan Hash: <code>{wfRun.plan_hash.slice(0, 16)}…</code>{' '}
              <button type="button" className="btn btn-primary" style={{ marginLeft: 10 }} onClick={() => onNavigate('approvals')}>
                Open Approvals Inbox →
              </button>
            </div>
          )}

          {wfRun.result?.execution?.synthetic_tests && (
            <div className="banner banner-ok">
              <strong>Sandbox Applied &amp; Verified:</strong> Program <code>{wfRun.result.execution.program.program_id}</code> passed all{' '}
              {wfRun.result.execution.synthetic_tests.scenarios.length} synthetic scenarios (
              {wfRun.result.execution.synthetic_tests.scenarios.map((x: any) => x.scenario).join(', ')}).
            </div>
          )}
        </div>
      )}
    </div>
  );
}
