from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.database.models import (
    ActionLog,
    ActionRequest,
    Alert,
    AuditLog,
    DecayDetectorState,
    ExecutionEvent,
    ForensicReport,
    HealthSnapshot,
    Incident,
    MarketBar,
    MarketFeature,
    ModelVersion,
    PolicyDecision,
    RegimePrediction,
    ReplayMetric,
    ReplayRun,
    Strategy,
    StrategyBaseline,
    SystemSetting,
    Trade,
    User,
)


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> Optional[User]:
        return self.db.execute(select(User).where(User.email == email.lower())).scalar_one_or_none()

    def get_by_id(self, user_id: str) -> Optional[User]:
        return self.db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()

    def create(self, email: str, full_name: str, password_hash: str, role: str = "risk_manager") -> User:
        user = User(email=email.lower(), full_name=full_name, password_hash=password_hash, role=role)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user


class StrategyRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_strategies(
        self,
        owner_id: Optional[str] = None,
        status: Optional[str] = None,
        instrument: Optional[str] = None,
        search: Optional[str] = None,
        include_archived: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Strategy], int]:
        stmt = select(Strategy)
        if owner_id:
            stmt = stmt.where(Strategy.owner_id == owner_id)
        if status:
            stmt = stmt.where(Strategy.status == status)
        elif not include_archived:
            stmt = stmt.where(Strategy.status != "ARCHIVED")
        if instrument:
            stmt = stmt.where(Strategy.instrument.ilike(f"%{instrument}%"))
        if search:
            stmt = stmt.where(
                Strategy.name.ilike(f"%{search}%") | Strategy.strategy_identifier.ilike(f"%{search}%")
            )
        total = self.db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        items = self.db.execute(stmt.order_by(desc(Strategy.created_at)).limit(limit).offset(offset)).scalars().all()
        return list(items), int(total)

    def get(self, strategy_id: str) -> Optional[Strategy]:
        return self.db.execute(select(Strategy).where(Strategy.id == strategy_id)).scalar_one_or_none()

    def get_by_identifier(self, identifier: str) -> Optional[Strategy]:
        return self.db.execute(
            select(Strategy).where(Strategy.strategy_identifier == identifier)
        ).scalar_one_or_none()

    def create(self, **kwargs: Any) -> Strategy:
        strategy = Strategy(**kwargs)
        self.db.add(strategy)
        self.db.commit()
        self.db.refresh(strategy)
        return strategy

    def update(self, strategy: Strategy, **kwargs: Any) -> Strategy:
        for k, v in kwargs.items():
            if v is not None:
                setattr(strategy, k, v)
        self.db.commit()
        self.db.refresh(strategy)
        return strategy

    def get_latest_baseline(self, strategy_id: str) -> Optional[StrategyBaseline]:
        return self.db.execute(
            select(StrategyBaseline)
            .where(StrategyBaseline.strategy_id == strategy_id)
            .order_by(desc(StrategyBaseline.created_at))
            .limit(1)
        ).scalar_one_or_none()


class TelemetryRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_market_bars(self, strategy_id: str, limit: int = 5000) -> List[MarketBar]:
        rows = self.db.execute(
            select(MarketBar)
            .where(MarketBar.strategy_id == strategy_id)
            .order_by(desc(MarketBar.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_market_features(self, strategy_id: str, limit: int = 5000) -> List[MarketFeature]:
        rows = self.db.execute(
            select(MarketFeature)
            .where(MarketFeature.strategy_id == strategy_id)
            .order_by(desc(MarketFeature.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_trades(self, strategy_id: str, limit: int = 5000) -> List[Trade]:
        rows = self.db.execute(
            select(Trade)
            .where(Trade.strategy_id == strategy_id)
            .order_by(desc(Trade.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_execution_events(self, strategy_id: str, limit: int = 2000) -> List[ExecutionEvent]:
        rows = self.db.execute(
            select(ExecutionEvent)
            .where(ExecutionEvent.strategy_id == strategy_id)
            .order_by(desc(ExecutionEvent.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_latest_model_version(self, strategy_id: str, model_type: str = "HMM") -> Optional[ModelVersion]:
        return self.db.execute(
            select(ModelVersion)
            .where(ModelVersion.strategy_id == strategy_id, ModelVersion.model_type == model_type)
            .order_by(desc(ModelVersion.created_at))
            .limit(1)
        ).scalar_one_or_none()

    def get_latest_health(self, strategy_id: str) -> Optional[HealthSnapshot]:
        return self.db.execute(
            select(HealthSnapshot)
            .where(HealthSnapshot.strategy_id == strategy_id)
            .order_by(desc(HealthSnapshot.timestamp))
            .limit(1)
        ).scalar_one_or_none()

    def get_latest_regime(self, strategy_id: str) -> Optional[RegimePrediction]:
        return self.db.execute(
            select(RegimePrediction)
            .where(RegimePrediction.strategy_id == strategy_id)
            .order_by(desc(RegimePrediction.timestamp))
            .limit(1)
        ).scalar_one_or_none()

    def get_latest_decay(self, strategy_id: str) -> Optional[DecayDetectorState]:
        return self.db.execute(
            select(DecayDetectorState)
            .where(DecayDetectorState.strategy_id == strategy_id)
            .order_by(desc(DecayDetectorState.timestamp))
            .limit(1)
        ).scalar_one_or_none()

    def get_health_history(self, strategy_id: str, limit: int = 500) -> List[HealthSnapshot]:
        rows = self.db.execute(
            select(HealthSnapshot)
            .where(HealthSnapshot.strategy_id == strategy_id)
            .order_by(desc(HealthSnapshot.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_regime_history(self, strategy_id: str, limit: int = 500) -> List[RegimePrediction]:
        rows = self.db.execute(
            select(RegimePrediction)
            .where(RegimePrediction.strategy_id == strategy_id)
            .order_by(desc(RegimePrediction.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))

    def get_decay_history(self, strategy_id: str, limit: int = 500) -> List[DecayDetectorState]:
        rows = self.db.execute(
            select(DecayDetectorState)
            .where(DecayDetectorState.strategy_id == strategy_id)
            .order_by(desc(DecayDetectorState.timestamp))
            .limit(limit)
        ).scalars().all()
        return list(reversed(rows))


class GovernanceRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_alerts(
        self,
        strategy_id: Optional[str] = None,
        severity: Optional[str] = None,
        category: Optional[str] = None,
        resolved: Optional[bool] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Alert], int]:
        stmt = select(Alert)
        if strategy_id:
            stmt = stmt.where(Alert.strategy_id == strategy_id)
        if severity:
            stmt = stmt.where(Alert.severity == severity)
        if category:
            stmt = stmt.where(Alert.category == category)
        if resolved is not None:
            stmt = stmt.where(Alert.resolved == resolved)
        total = self.db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        items = self.db.execute(stmt.order_by(desc(Alert.timestamp)).limit(limit).offset(offset)).scalars().all()
        return list(items), int(total)

    def list_incidents(
        self,
        strategy_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[Incident], int]:
        stmt = select(Incident)
        if strategy_id:
            stmt = stmt.where(Incident.strategy_id == strategy_id)
        if status:
            stmt = stmt.where(Incident.status == status)
        total = self.db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        items = self.db.execute(stmt.order_by(desc(Incident.opened_at)).limit(limit).offset(offset)).scalars().all()
        return list(items), int(total)

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        return self.db.execute(select(Incident).where(Incident.id == incident_id)).scalar_one_or_none()

    def list_actions(self, strategy_id: Optional[str] = None, limit: int = 100) -> List[ActionRequest]:
        stmt = select(ActionRequest)
        if strategy_id:
            stmt = stmt.where(ActionRequest.strategy_id == strategy_id)
        return list(self.db.execute(stmt.order_by(desc(ActionRequest.requested_at)).limit(limit)).scalars().all())

    def get_action_request(self, action_id: str) -> Optional[ActionRequest]:
        return self.db.execute(select(ActionRequest).where(ActionRequest.id == action_id)).scalar_one_or_none()

    def list_audit_logs(
        self,
        strategy_id: Optional[str] = None,
        event_type: Optional[str] = None,
        correlation_id: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Tuple[List[AuditLog], int]:
        stmt = select(AuditLog)
        if strategy_id:
            stmt = stmt.where(AuditLog.strategy_id == strategy_id)
        if event_type:
            stmt = stmt.where(AuditLog.event_type == event_type)
        if correlation_id:
            stmt = stmt.where(AuditLog.correlation_id == correlation_id)
        total = self.db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        items = self.db.execute(stmt.order_by(desc(AuditLog.timestamp)).limit(limit).offset(offset)).scalars().all()
        return list(items), int(total)

    def record_audit(
        self,
        event_type: str,
        details: Dict[str, Any],
        user_id: Optional[str] = None,
        strategy_id: Optional[str] = None,
        model_version: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> AuditLog:
        entry = AuditLog(
            timestamp=datetime.now(timezone.utc),
            user_id=user_id,
            strategy_id=strategy_id,
            event_type=event_type,
            model_version=model_version,
            details_json=details,
            **({"correlation_id": correlation_id} if correlation_id else {}),
        )
        self.db.add(entry)
        self.db.commit()
        self.db.refresh(entry)
        return entry

    def get_setting(self, key: str) -> Optional[SystemSetting]:
        return self.db.execute(select(SystemSetting).where(SystemSetting.key == key)).scalar_one_or_none()

    def upsert_setting(self, key: str, value: Dict[str, Any], user_id: Optional[str] = None) -> SystemSetting:
        existing = self.get_setting(key)
        if existing:
            existing.value_json = value
            existing.updated_by = user_id
            self.db.commit()
            self.db.refresh(existing)
            return existing
        row = SystemSetting(key=key, value_json=value, updated_by=user_id)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def list_replays(self, strategy_id: Optional[str] = None) -> List[Tuple[ReplayRun, Optional[ReplayMetric]]]:
        stmt = select(ReplayRun)
        if strategy_id:
            stmt = stmt.where(ReplayRun.strategy_id == strategy_id)
        runs = self.db.execute(stmt.order_by(desc(ReplayRun.created_at))).scalars().all()
        results = []
        for r in runs:
            metric = self.db.execute(select(ReplayMetric).where(ReplayMetric.replay_run_id == r.id)).scalar_one_or_none()
            results.append((r, metric))
        return results

    def get_forensic_report(self, incident_id: str) -> Optional[ForensicReport]:
        return self.db.execute(
            select(ForensicReport)
            .where(ForensicReport.incident_id == incident_id)
            .order_by(desc(ForensicReport.generated_at))
            .limit(1)
        ).scalar_one_or_none()

    def list_policy_decisions(self, strategy_id: str, limit: int = 50) -> List[PolicyDecision]:
        return list(
            self.db.execute(
                select(PolicyDecision)
                .where(PolicyDecision.strategy_id == strategy_id)
                .order_by(desc(PolicyDecision.timestamp))
                .limit(limit)
            ).scalars().all()
        )

    def list_action_logs(self, strategy_id: Optional[str] = None, limit: int = 100) -> List[ActionLog]:
        stmt = select(ActionLog)
        if strategy_id:
            stmt = stmt.where(ActionLog.strategy_id == strategy_id)
        return list(self.db.execute(stmt.order_by(desc(ActionLog.timestamp)).limit(limit)).scalars().all())

