from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.database.models import ActionLog, ActionRequest, PolicyDecision, Strategy
from backend.database.repositories import GovernanceRepository


class BaseActionAdapter(ABC):
    """Provider-independent protective action interface."""

    adapter_name: str = "BASE"

    @abstractmethod
    def execute_paper_action(self, request: ActionRequest, strategy: Strategy) -> Dict[str, Any]:
        raise NotImplementedError


class PaperActionAdapter(BaseActionAdapter):
    """
    Simulated paper-execution adapter for VIGIL v1.0.
    No real broker orders are placed. Execution status is explicitly marked PAPER.
    """

    adapter_name = "PaperActionAdapter"

    def execute_paper_action(self, request: ActionRequest, strategy: Strategy) -> Dict[str, Any]:
        return {
            "execution_mode": "PAPER",
            "simulated": True,
            "strategy_identifier": strategy.strategy_identifier,
            "action_type": request.action_type,
            "target_size_multiplier": request.target_size_multiplier,
            "reconciled": True,
            "reconciliation_note": (
                f"PAPER simulation confirmed: {request.action_type} applied to {strategy.strategy_identifier} "
                f"(size multiplier -> {request.target_size_multiplier:.2f})."
            ),
            "executed_at": datetime.now(timezone.utc).isoformat(),
        }


class DeltaBrokerAdapterStub(BaseActionAdapter):
    """
    Interface stub for future Delta / Indian Broker REST API integration.
    Intentionally unimplemented until official API specifications and user credentials are provided.
    """

    adapter_name = "DeltaBrokerAdapterStub"

    def execute_paper_action(self, request: ActionRequest, strategy: Strategy) -> Dict[str, Any]:
        raise NotImplementedError(
            "Live broker execution is disabled in VIGIL v1.0. Provide verified broker docs and credentials first."
        )


class ActionWorkflowService:
    """Manages idempotent protective action requests, human approvals, and paper execution reconciliation."""

    def __init__(self, db: Session, adapter: Optional[BaseActionAdapter] = None):
        self.db = db
        self.gov = GovernanceRepository(db)
        self.adapter = adapter or PaperActionAdapter()

    def create_action_request(
        self,
        strategy: Strategy,
        policy_decision: PolicyDecision,
        action_type: str,
        target_size_multiplier: float,
        idempotency_key: str,
        incident_id: Optional[str] = None,
    ) -> ActionRequest:
        existing = (
            self.db.query(ActionRequest).filter(ActionRequest.idempotency_key == idempotency_key).first()
        )
        if existing:
            return existing

        req = ActionRequest(
            strategy_id=strategy.id,
            policy_decision_id=policy_decision.id,
            incident_id=incident_id,
            action_type=action_type,
            status="PENDING_APPROVAL",
            idempotency_key=idempotency_key,
            execution_mode="PAPER",
            target_size_multiplier=target_size_multiplier,
        )
        self.db.add(req)
        self.db.commit()
        self.db.refresh(req)

        self.gov.record_audit(
            event_type="ACTION_REQUESTED",
            strategy_id=strategy.id,
            details={
                "action_request_id": req.id,
                "action_type": action_type,
                "execution_mode": "PAPER",
                "idempotency_key": idempotency_key,
            },
        )
        return req

    def approve_action(self, action_id: str, user_id: str, note: str = "") -> ActionRequest:
        req = self.gov.get_action_request(action_id)
        if not req:
            raise KeyError("Action request not found")
        if req.status != "PENDING_APPROVAL":
            raise ValueError(f"Action request already processed with status '{req.status}'")

        strategy = self.db.query(Strategy).filter(Strategy.id == req.strategy_id).first()
        if not strategy:
            raise KeyError("Associated strategy not found")

        now = datetime.now(timezone.utc)
        req.status = "APPROVED"
        req.reviewed_by = user_id
        req.reviewed_at = now
        req.review_note = note
        self.db.commit()

        self.gov.record_audit(
            event_type="ACTION_APPROVED",
            user_id=user_id,
            strategy_id=strategy.id,
            details={"action_request_id": req.id, "action_type": req.action_type, "note": note},
        )

        # Execute in PAPER mode & reconcile
        exec_result = self.adapter.execute_paper_action(req, strategy)
        req.status = "EXECUTED"
        log = ActionLog(
            action_request_id=req.id,
            strategy_id=strategy.id,
            timestamp=now,
            execution_mode="PAPER",
            adapter_name=self.adapter.adapter_name,
            status="EXECUTED_PAPER",
            reconciled=bool(exec_result.get("reconciled", False)),
            details_json=exec_result,
        )
        self.db.add(log)
        self.db.commit()
        self.db.refresh(req)

        self.gov.record_audit(
            event_type="ACTION_EXECUTED",
            user_id=user_id,
            strategy_id=strategy.id,
            details={
                "action_request_id": req.id,
                "execution_mode": "PAPER",
                "reconciled": log.reconciled,
                "result": exec_result,
            },
        )
        return req

    def reject_action(self, action_id: str, user_id: str, note: str = "") -> ActionRequest:
        req = self.gov.get_action_request(action_id)
        if not req:
            raise KeyError("Action request not found")
        if req.status != "PENDING_APPROVAL":
            raise ValueError(f"Action request already processed with status '{req.status}'")

        req.status = "REJECTED"
        req.reviewed_by = user_id
        req.reviewed_at = datetime.now(timezone.utc)
        req.review_note = note
        self.db.commit()
        self.db.refresh(req)

        self.gov.record_audit(
            event_type="ACTION_REJECTED",
            user_id=user_id,
            strategy_id=req.strategy_id,
            details={"action_request_id": req.id, "action_type": req.action_type, "note": note},
        )
        return req

