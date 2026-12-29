import React, { useEffect, useState } from 'react';
import { api } from './api';
import ConfigureCopilot from './pages/ConfigureCopilot';
import ResolveWorkbench from './pages/ResolveWorkbench';
import ConnectPortal from './pages/ConnectPortal';
import ApprovalsInbox from './pages/ApprovalsInbox';
import GovernanceAdmin from './pages/GovernanceAdmin';
import AuditLedger from './pages/AuditLedger';
import IntegrationsConfig from './pages/IntegrationsConfig';

type PageKey = 'configure' | 'resolve' | 'connect' | 'approvals' | 'governance' | 'audit' | 'integrations';

export default function App() {
  const [page, setPage] = useState<PageKey>('configure');
  const [tenant, setTenant] = useState('bank-123');
  const [tenants, setTenants] = useState<Array<Record<string, any>>>([]);
  const [health, setHealth] = useState<Record<string, any> | null>(null);
  const [pendingApprovals, setPendingApprovals] = useState(0);

  async function refreshGlobal(t = tenant) {
    try {
      const [h, ts, aprs] = await Promise.all([api.health(), api.tenants(), api.approvals(t)]);
      setHealth(h);
      setTenants(ts);
      setPendingApprovals(aprs.filter((a) => a.status === 'PENDING').length);
    } catch {
      // Backend may still be starting
    }
  }

  useEffect(() => {
    refreshGlobal(tenant);
  }, [tenant]);

  const navItems: Array<{ key: PageKey; label: string; badge?: number }> = [
    { key: 'configure', label: 'Configure Copilot' },
    { key: 'resolve', label: 'Resolve Workbench' },
    { key: 'connect', label: 'Connect & MCP Portal' },
    { key: 'approvals', label: 'Approvals Inbox', badge: pendingApprovals },
    { key: 'governance', label: 'Governance & OLAP' },
    { key: 'audit', label: 'Audit & Evidence' },
    { key: 'integrations', label: 'Live Integrations' },
  ];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">I</span>
          <div>
            <span className="brand-title">Ibrv Platform · MSIV Control Center</span>
            <span className="brand-sub">MSIV executes. Ibrv reasons. One trust layer on every call.</span>
          </div>
        </div>
        <div className="topbar-controls">
          <select
            className="tenant-select"
            value={tenant}
            onChange={(e) => setTenant(e.target.value)}
            aria-label="Active tenant"
          >
            {tenants.length > 0 ? (
              tenants.map((t) => (
                <option key={t.tenant_id} value={t.tenant_id}>
                  Tenant: {t.tenant_id} ({t.display_name})
                </option>
              ))
            ) : (
              <option value="bank-123">Tenant: bank-123</option>
            )}
          </select>
          {health && (
            <>
              <span className="status-pill">Core: {health.msiv_mode}</span>
              <span className="status-pill">LLM: {health.llm_provider}</span>
              <span className="status-pill">{health.cell_id}</span>
            </>
          )}
        </div>
      </header>

      <nav className="nav-bar" aria-label="Ibrv workspaces">
        {navItems.map((item) => (
          <button
            key={item.key}
            type="button"
            className="nav-btn"
            aria-current={page === item.key ? 'page' : undefined}
            onClick={() => setPage(item.key)}
          >
            {item.label}
            {item.badge ? <span className="nav-badge">{item.badge}</span> : null}
          </button>
        ))}
      </nav>

      <main className="main-wrap">
        {page === 'configure' && (
          <ConfigureCopilot
            tenant={tenant}
            onRefreshGlobal={() => refreshGlobal(tenant)}
            onNavigate={(p) => setPage(p as PageKey)}
          />
        )}
        {page === 'resolve' && (
          <ResolveWorkbench tenant={tenant} onRefreshGlobal={() => refreshGlobal(tenant)} />
        )}
        {page === 'connect' && (
          <ConnectPortal
            tenant={tenant}
            onRefreshGlobal={() => refreshGlobal(tenant)}
            onNavigate={(p) => setPage(p as PageKey)}
          />
        )}
        {page === 'approvals' && (
          <ApprovalsInbox tenant={tenant} onRefreshGlobal={() => refreshGlobal(tenant)} />
        )}
        {page === 'governance' && <GovernanceAdmin tenant={tenant} />}
        {page === 'audit' && <AuditLedger tenant={tenant} />}
        {page === 'integrations' && <IntegrationsConfig onRefreshGlobal={() => refreshGlobal(tenant)} />}
      </main>
    </div>
  );
}
