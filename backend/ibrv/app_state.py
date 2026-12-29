from __future__ import annotations

from pathlib import Path

from ibrv.aws_adapters import AwsCloudAdapters
from ibrv.brain.context import TenantContextService
from ibrv.brain.knowledge import KnowledgeService
from ibrv.engines.config_engine import ConfigureEngine
from ibrv.engines.connect_engine import ConnectEngine
from ibrv.engines.migration_engine import MigrationPreviewEngine
from ibrv.engines.reconcile_engine import ReconciliationEngine
from ibrv.msiv_core.client import MsivCoreClient
from ibrv.msiv_core.simulator import MsivCoreSimulator
from ibrv.runtime.model_gateway import ModelGateway
from ibrv.runtime.safe_executor import SafeExecutor
from ibrv.runtime.workflows import DurableWorkflowStore
from ibrv.trust.approvals import ApprovalService
from ibrv.trust.audit import AuditLedger
from ibrv.trust.identity import IdentityService
from ibrv.trust.limits import LimitsAndMeteringService
from ibrv.trust.policy import PolicyEngine


class IbrvContainer:
    """Wires all Ibrv Platform services with clean dependency injection (supports isolated test DBs)."""

    def __init__(self, *, data_dir: Path | None = None, config_dir: Path | None = None) -> None:
        if data_dir is not None:
            data_dir.mkdir(parents=True, exist_ok=True)
        self.aws = AwsCloudAdapters()
        self.identity = IdentityService()
        self.policy = PolicyEngine(config_dir=config_dir)
        self.limits = LimitsAndMeteringService()
        self.approvals = ApprovalService(db_path=(data_dir / "approvals.db") if data_dir else None)
        self.audit = AuditLedger(db_path=(data_dir / "audit_ledger.db") if data_dir else None, aws=self.aws)
        self.workflows = DurableWorkflowStore(db_path=(data_dir / "workflows.db") if data_dir else None, aws=self.aws)

        self.simulator = MsivCoreSimulator(db_path=(data_dir / "msiv_core.db") if data_dir else None)
        self.msiv = MsivCoreClient(simulator=self.simulator)

        self.knowledge = KnowledgeService()
        self.context = TenantContextService(self.policy, self.simulator)
        self.gateway = ModelGateway(self.limits)
        self.executor = SafeExecutor(
            policy=self.policy,
            limits=self.limits,
            approvals=self.approvals,
            audit=self.audit,
            workflows=self.workflows,
        )

        self.configure = ConfigureEngine(
            msiv=self.msiv,
            context=self.context,
            gateway=self.gateway,
            executor=self.executor,
        )
        self.reconcile = ReconciliationEngine(
            simulator=self.simulator,
            gateway=self.gateway,
            executor=self.executor,
        )
        self.connect = ConnectEngine(
            identity=self.identity,
            msiv=self.msiv,
            executor=self.executor,
        )
        self.migrate = MigrationPreviewEngine()


_default_container: IbrvContainer | None = None


def get_container() -> IbrvContainer:
    global _default_container
    if _default_container is None:
        _default_container = IbrvContainer()
    return _default_container
