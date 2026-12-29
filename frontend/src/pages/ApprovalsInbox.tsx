import React, { useEffect, useState } from 'react';
import { api } from '../api';

interface Props {
  tenant: string;
  onRefreshGlobal: () => void;
}

export default function ApprovalsInbox({ tenant, onRefreshGlobal }: Props) {
  const [items, setItems] = useState<Array<Record<string, any>>>([]);
  const [approverId, setApproverId] = useState('admin-priya');
  const [approverRole, setApproverRole] = useState('admin');
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setItems(await api.approvals(tenant));
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    }
  }

  useEffect(() => {
    load();
  }, [tenant]);

  async function decide(approvalId: string, approve: boolean) {
    setBusyId(approvalId);
    setMsg(null);
    try {
      const res = await api.decideApproval(approvalId, {
        tenant,
        approver_id: approverId,
        approver_role: approverRole,
        approve,
        note: approve ? 'Verified diff and plan hash in Control Center' : 'Rejected during review',
      });
      setMsg({
        kind: 'ok',
        text: approve
          ? `Approved ${approvalId}! Durable workflow ${res.workflow?.workflow_id} resumed and completed (${res.workflow?.status}).`
          : `Rejected ${approvalId}. Workflow terminated and recorded in audit ledger.`,
      });
      await load();
      onRefreshGlobal();
    } catch (e: any) {
      setMsg({ kind: 'err', text: e.message });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Approvals Inbox · Maker-Checker &amp; R3 Escalations</h1>
          <p>Approvers sign off on the exact SHA-256 plan hash and target. Self-approval is strictly blocked for maker-checker changes.</p>
        </div>
        <div className="btn-row">
          <div className="field">
            <select
              value={`${approverId}|${approverRole}`}
              onChange={(e) => {
                const [id, role] = e.target.value.split('|');
                setApproverId(id);
                setApproverRole(role);
              }}
              aria-label="Active approver persona"
            >
              <option value="admin-priya|admin">Acting as: admin-priya (Admin — can approve R2 &amp; R3)</option>
              <option value="pm-alice|product_manager">Acting as: pm-alice (Requester — test maker-checker block)</option>
              <option value="ops-marcus|operations_analyst">Acting as: ops-marcus (Ops Analyst — cannot approve R2/R3)</option>
            </select>
          </div>
          <button type="button" className="btn" onClick={load}>Refresh</button>
        </div>
      </div>

      {msg && <div className={`banner ${msg.kind === 'ok' ? 'banner-ok' : 'banner-err'}`}>{msg.text}</div>}

      {items.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, color: 'var(--muted)' }}>
            No approval requests yet for <code>{tenant}</code>. Promote a configuration in <strong>Configure Copilot</strong> or request an over-cap virtual card ($850) in <strong>Connect</strong> to see durable approval gates in action.
          </p>
        </div>
      ) : (
        items.map((a) => (
          <div key={a.approval_id} className="card">
            <div className="card-title">
              <span>{a.action_summary}</span>
              <div className="btn-row">
                <span className="badge badge-navy">{a.risk_class}</span>
                {a.requires_maker_checker && <span className="badge badge-blue">Maker-Checker</span>}
                <span className={`badge ${a.status === 'PENDING' ? 'badge-amber' : a.status === 'APPROVED' ? 'badge-green' : 'badge-red'}`}>
                  {a.status}
                </span>
              </div>
            </div>
            <div style={{ fontSize: 12.5, color: 'var(--muted)', marginBottom: 10 }}>
              <strong>Target:</strong> {a.target_summary} · <strong>Requester:</strong> {a.requester_id} ({a.requester_role}) ·{' '}
              <strong>Plan Hash:</strong> <code>{a.plan_hash.slice(0, 20)}…</code> · <strong>Expires:</strong> {a.expires_at.slice(0, 19)}Z
            </div>
            <pre className="code-pre" style={{ marginBottom: 10 }}>{JSON.stringify(a.diff_preview, null, 2)}</pre>
            {a.status === 'PENDING' ? (
              <div className="btn-row">
                <button type="button" className="btn btn-primary" disabled={busyId === a.approval_id} onClick={() => decide(a.approval_id, true)}>
                  Approve &amp; Resume Workflow
                </button>
                <button type="button" className="btn btn-danger" disabled={busyId === a.approval_id} onClick={() => decide(a.approval_id, false)}>
                  Reject
                </button>
              </div>
            ) : (
              <div style={{ fontSize: 12.5, color: 'var(--muted)' }}>
                Decided by <strong>{a.approver_id}</strong> ({a.approver_role}) — {a.decision_note}
              </div>
            )}
          </div>
        ))
      )}
    </div>
  );
}
