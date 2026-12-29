import React, { useState } from 'react';
import { api } from '../api';

interface Props {
  tenant: string;
  onRefreshGlobal: () => void;
}

export default function ResolveWorkbench({ tenant, onRefreshGlobal }: Props) {
  const [run, setRun] = useState<Record<string, any> | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  async function runReconcile() {
    setBusy(true);
    setErr('');
    try {
      const res = await api.resolveRun(tenant);
      setRun(res);
      onRefreshGlobal();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  function exportCsv() {
    const exceptions = run?.result?.execution?.exceptions || [];
    const header = 'event_id,rule_id,event_type,account_id,amount,release_tag,age_hours,severity,owner_team,missing_entries\n';
    const lines = exceptions.map((e: any) =>
      [e.event_id, e.rule_id, e.source_event_type, e.account_id, e.amount, e.release_tag, e.age_hours, e.severity, e.owner_team, `"${e.missing_entry_types.join(';')}"`].join(',')
    );
    const blob = new Blob([header + lines.join('\n')], { type: 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `ibrv-resolve-${tenant}.csv`;
    a.click();
  }

  const exec = run?.result?.execution;

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Resolve Workbench · Accounting-Event Completeness</h1>
          <p>Deterministic DuckDB rules find every missing accounting entry before close; the investigator model groups &amp; explains with evidence.</p>
        </div>
        <div className="btn-row">
          <span className="badge badge-blue">Phase 1 · READ-ONLY (No Auto-Fixes)</span>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={runReconcile}>
            {busy ? 'Running Rules...' : 'Run Nightly Reconciliation'}
          </button>
          {exec?.exceptions?.length > 0 && (
            <button type="button" className="btn" onClick={exportCsv}>Export CSV</button>
          )}
        </div>
      </div>

      {err && <div className="banner banner-err">{err}</div>}

      {!exec ? (
        <div className="card">
          <p style={{ margin: 0, color: 'var(--muted)' }}>
            Click <strong>Run Nightly Reconciliation</strong> to evaluate declarative expectation rules over tenant <code>{tenant}</code>'s OLAP lakehouse snapshot.
          </p>
        </div>
      ) : (
        <>
          <div className="grid-4" style={{ marginBottom: 16 }}>
            <div className="metric-card">
              <div className="metric-label">Events Checked</div>
              <div className="metric-value">{exec.total_events_checked}</div>
              <div className="metric-sub">Rule set: {exec.rule_set}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Exceptions Found</div>
              <div className="metric-value" style={{ color: exec.total_exceptions > 0 ? 'var(--red-fg)' : 'var(--green-fg)' }}>
                {exec.total_exceptions}
              </div>
              <div className="metric-sub">100% deterministic rules</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Root-Cause Groups</div>
              <div className="metric-value">{exec.groups.length}</div>
              <div className="metric-sub">Grouped by release &amp; rule</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">Execution Mode</div>
              <div className="metric-value" style={{ fontSize: 18 }}>{exec.mode}</div>
              <div className="metric-sub">Audit: {run.result.audit_event_id}</div>
            </div>
          </div>

          {exec.groups.length === 0 ? (
            <div className="banner banner-ok">No accounting-event completeness gaps found for tenant <strong>{tenant}</strong>. All expected double-entry postings matched within window.</div>
          ) : (
            exec.groups.map((g: any) => (
              <div key={g.group_id} className="card" style={{ borderLeft: '4px solid var(--navy)' }}>
                <div className="card-title">
                  <span>{g.source_event_type} · {g.release_tag} ({g.count} events · ${g.total_amount.toLocaleString()})</span>
                  <div className="btn-row">
                    <span className={`badge ${g.severity === 'CRITICAL' ? 'badge-red' : 'badge-amber'}`}>{g.severity}</span>
                    <span className="badge badge-blue">Owner: {g.owner_team}</span>
                    <span className="badge badge-navy">Max Age: {g.max_age_hours}h</span>
                    {g.untrusted_injection_flags_neutralized > 0 && (
                      <span className="badge badge-green">Prompt Injection Neutralized ({g.untrusted_injection_flags_neutralized})</span>
                    )}
                  </div>
                </div>
                <div className="banner banner-warn" style={{ marginBottom: 10 }}>
                  <strong>Investigator Finding (Read-Only):</strong> {g.explanation}
                </div>
                <div style={{ fontSize: 12.5, color: 'var(--muted)' }}>
                  <strong>Missing Entries:</strong> {g.missing_entry_types.join(', ')} ·{' '}
                  <strong>Sample Event IDs:</strong> <code>{g.sample_event_ids.join(', ')}</code>
                </div>
              </div>
            ))
          )}

          {exec.exceptions.length > 0 && (
            <div className="card">
              <div className="card-title">Exception Records ({exec.exceptions.length})</div>
              <div className="table-wrap" tabIndex={0} role="region" aria-label="Reconciliation exceptions">
                <table>
                  <thead>
                    <tr>
                      <th>Event ID</th>
                      <th>Type</th>
                      <th>Account</th>
                      <th>Amount</th>
                      <th>Release</th>
                      <th>Age</th>
                      <th>Missing Accounting Entries</th>
                    </tr>
                  </thead>
                  <tbody>
                    {exec.exceptions.map((e: any) => (
                      <tr key={e.event_id}>
                        <td><code>{e.event_id}</code></td>
                        <td>{e.source_event_type}</td>
                        <td>{e.account_id}</td>
                        <td>${Number(e.amount).toFixed(2)}</td>
                        <td>{e.release_tag}</td>
                        <td>{e.age_hours}h</td>
                        <td><span className="badge badge-red">{e.missing_entry_types.join(', ')}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
