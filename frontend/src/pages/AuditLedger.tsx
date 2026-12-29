import React, { useEffect, useState } from 'react';
import { api } from '../api';

interface Props {
  tenant: string;
}

export default function AuditLedger({ tenant }: Props) {
  const [entries, setEntries] = useState<Array<Record<string, any>>>([]);
  const [verify, setVerify] = useState<Record<string, any> | null>(null);

  async function load() {
    const [e, v] = await Promise.all([api.audit(tenant), api.verifyAudit(tenant)]);
    setEntries(e);
    setVerify(v);
  }

  useEffect(() => {
    load();
  }, [tenant]);

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Tamper-Evident Audit &amp; Evidence Ledger</h1>
          <p>Append-only SHA-256 hash-chained record of every plan, policy decision, approval, tool call, and verification (PII &amp; PCI redacted before storage).</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={load}>Verify SHA-256 Hash Chain</button>
      </div>

      {verify && (
        <div className={`banner ${verify.valid ? 'banner-ok' : 'banner-err'}`}>
          <strong>Hash Chain Integrity: {verify.valid ? 'VALID' : 'BROKEN'}</strong> · Checked {verify.checked_entries} entries for tenant <code>{tenant}</code>
          {verify.head_hash && <> · Head Hash: <code>{verify.head_hash.slice(0, 24)}…</code></>}
        </div>
      )}

      <div className="card">
        <div className="card-title">Evidence Records ({entries.length})</div>
        {entries.length === 0 ? (
          <p style={{ margin: 0, color: 'var(--muted)' }}>No audit entries yet for <code>{tenant}</code>. Run any Configure, Resolve, or Connect journey to generate cryptographic evidence.</p>
        ) : (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Audit ledger entries">
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Actor &amp; Act Chain</th>
                  <th>Risk</th>
                  <th>Outcome</th>
                  <th>Entry Hash</th>
                  <th>Redacted Payload</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((r) => (
                  <tr key={r.event_id}>
                    <td>
                      <strong>{r.event_type}</strong>
                      <div style={{ fontSize: 11, color: 'var(--muted)' }}>{r.workflow_id} · {r.created_at.slice(11, 19)}Z</div>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      <strong>{r.actor_sub}</strong> ({r.actor_role})
                      <div style={{ color: 'var(--muted)' }}>act: {r.act_chain.join(' → ')}</div>
                    </td>
                    <td><span className="badge badge-blue">{r.risk_class}</span></td>
                    <td>
                      <span className={`badge ${r.outcome === 'ALLOW' ? 'badge-green' : r.outcome === 'ALLOW_WITH_APPROVAL' ? 'badge-amber' : 'badge-red'}`}>
                        {r.outcome}
                      </span>
                    </td>
                    <td><code>{r.entry_hash.slice(0, 14)}…</code></td>
                    <td style={{ maxWidth: 340 }}>
                      <pre className="code-pre" style={{ fontSize: 10.5, padding: 8 }}>{JSON.stringify(r.payload, null, 2)}</pre>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
