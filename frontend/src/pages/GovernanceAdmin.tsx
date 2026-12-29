import React, { useEffect, useState } from 'react';
import { api } from '../api';

interface Props {
  tenant: string;
}

export default function GovernanceAdmin({ tenant }: Props) {
  const [ctx, setCtx] = useState<Record<string, any> | null>(null);
  const [usage, setUsage] = useState<Record<string, any> | null>(null);
  const [olap, setOlap] = useState<Record<string, any> | null>(null);
  const [mig, setMig] = useState<Record<string, any> | null>(null);
  const [capAmount, setCapAmount] = useState(500);
  const [dailyCount, setDailyCount] = useState(20);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  async function load() {
    try {
      const [c, u, o, m] = await Promise.all([
        api.context(tenant),
        api.usage(tenant),
        api.analytics(tenant, 'Summarize event volume by event type'),
        api.migratePreview(tenant),
      ]);
      setCtx(c);
      setUsage(u);
      setOlap(o);
      setMig(m);
      const ta = u.registered_agents?.['travel-assistant']?.limits;
      if (ta) {
        setCapAmount(ta.single_use_card_max_amount ?? 500);
        setDailyCount(ta.single_use_card_daily_count ?? 20);
      }
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    }
  }

  useEffect(() => {
    load();
  }, [tenant]);

  async function saveLimits() {
    setMsg(null);
    try {
      await api.updateAgentLimits({
        tenant,
        agent_id: 'travel-assistant',
        limits: {
          single_use_card_max_amount: Number(capAmount),
          single_use_card_daily_count: Number(dailyCount),
        },
      });
      setMsg({ kind: 'ok', text: `Updated bank limits for travel-assistant ($${capAmount} max, ${dailyCount}/day) inside MSIV ceiling.` });
      await load();
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Governance, Tenant Context, BrAIn OLAP &amp; Metering</h1>
          <p>Bank admins configure agent caps inside the MSIV platform ceiling ($2,500 max). Every store is isolated per tenant &amp; KMS key.</p>
        </div>
        {ctx && <span className="badge badge-navy">Home Cell: {ctx.home_cell} · KMS: {ctx.kms_key_id}</span>}
      </div>

      {msg && <div className={`banner ${msg.kind === 'ok' ? 'banner-ok' : 'banner-err'}`}>{msg.text}</div>}

      {usage && ctx && (
        <div className="grid-4" style={{ marginBottom: 16 }}>
          <div className="metric-card">
            <div className="metric-label">Tokens Metered</div>
            <div className="metric-value">{usage.usage.tokens_used.toLocaleString()}</div>
            <div className="metric-sub">Budget: {usage.budgets.monthly_tokens.toLocaleString()}</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Spend (Pay-per-Use)</div>
            <div className="metric-value">${usage.usage.spend_usd.toFixed(4)}</div>
            <div className="metric-sub">80% alert at ${(usage.budgets.monthly_spend_usd * 0.8).toFixed(0)}</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Sandbox / Prod Programs</div>
            <div className="metric-value">{ctx.config_diff.sandbox_count} / {ctx.config_diff.production_count}</div>
            <div className="metric-sub">Org: {ctx.org_id}</div>
          </div>
          <div className="metric-card">
            <div className="metric-label">Virtual Cards Issued</div>
            <div className="metric-value">{ctx.portfolio.virtual_cards_issued}</div>
            <div className="metric-sub">PCI Zone isolated</div>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card-title">Bank Policy · Registered Agent Limits (Layer 3 ∩ Layer 1)</div>
          {usage?.registered_agents?.['travel-assistant'] ? (
            <>
              <div className="form-grid">
                <div className="field">
                  <label>travel-assistant Max Single-Use Card (USD)</label>
                  <input type="number" value={capAmount} onChange={(e) => setCapAmount(Number(e.target.value))} />
                </div>
                <div className="field">
                  <label>Max Cards / Day</label>
                  <input type="number" value={dailyCount} onChange={(e) => setDailyCount(Number(e.target.value))} />
                </div>
              </div>
              <div className="btn-row">
                <button type="button" className="btn btn-primary" onClick={saveLimits}>Save Bank Policy</button>
                <button type="button" className="btn btn-danger" onClick={() => { setCapAmount(5000); }}>
                  Try $5,000 (Exceeds MSIV Ceiling)
                </button>
              </div>
            </>
          ) : (
            <p style={{ color: 'var(--muted)' }}>Tenant <code>{tenant}</code> does not have <code>travel-assistant</code> registered (Connect MCP not entitled).</p>
          )}
          {ctx && (
            <div style={{ marginTop: 14, fontSize: 12.5 }}>
              <strong>Entitled Products:</strong> {ctx.entitlements.products.join(', ')}<br />
              <strong>Entitled Ibrv Features:</strong> {ctx.entitlements.ibrv_features.join(', ')}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">BrAIn OLAP Analytics (DuckDB · Tenant Row-Filtered)</div>
          {olap && (
            <>
              <pre className="code-pre" style={{ marginBottom: 10 }}>{olap.sql}</pre>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Event Type</th><th>Count</th><th>Total Volume</th></tr></thead>
                  <tbody>
                    {olap.rows.map((r: any) => (
                      <tr key={r.event_type}>
                        <td><code>{r.event_type}</code></td>
                        <td>{r.event_count}</td>
                        <td>${Number(r.total_volume).toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </div>

      {mig && (
        <div className="card">
          <div className="card-title">
            <span>Migrate Preview · {mig.portfolio_name}</span>
            <span className="badge badge-blue">{mig.accounts_count.toLocaleString()} accounts · {mig.cards_count.toLocaleString()} cards · {mig.legacy_products_count} products</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Legacy Code</th><th>Proposed MSIV Program</th><th>Confidence</th><th>Status</th><th>Evidence</th></tr></thead>
              <tbody>
                {mig.mappings.map((m: any) => (
                  <tr key={m.legacy_code}>
                    <td><strong>{m.legacy_code}</strong><div style={{ fontSize: 11.5, color: 'var(--muted)' }}>{m.legacy_name}</div></td>
                    <td>{m.proposed_msiv_program}</td>
                    <td>{Math.round(m.confidence * 100)}%</td>
                    <td><span className={`badge ${m.status === 'AUTO_MAPPED' ? 'badge-green' : 'badge-amber'}`}>{m.status}</span></td>
                    <td style={{ fontSize: 12 }}>{m.evidence}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
