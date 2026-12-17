import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="risk_manager", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    strategies: Mapped[list["Strategy"]] = relationship("Strategy", back_populates="owner")


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), default="NSE", nullable=False)
    instrument: Mapped[str] = mapped_column(String(64), default="NIFTY 50", nullable=False)
    strategy_type: Mapped[str] = mapped_column(String(32), default="Options", nullable=False)
    timeframe: Mapped[str] = mapped_column(String(16), default="5m", nullable=False)
    data_provider: Mapped[str] = mapped_column(String(64), default="CSV_HISTORICAL", nullable=False)
    monitoring_mode: Mapped[str] = mapped_column(String(32), default="PAPER", nullable=False)
    strategy_identifier: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False, index=True)
    risk_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped["User"] = relationship("User", back_populates="strategies")


class StrategyBaseline(Base):
    __tablename__ = "strategy_baselines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    baseline_mean_return: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_std_return: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_win_rate: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_profit_factor: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_max_drawdown: Mapped[float] = mapped_column(Float, nullable=False)
    train_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    train_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketBar(Base):
    __tablename__ = "market_bars"
    __table_args__ = (
        UniqueConstraint(
            "strategy_id", "timestamp", "symbol", "expiry_date", "strike", "option_type",
            name="uq_market_bar_contract_ts"
        ),
        Index("ix_market_bars_strategy_ts", "strategy_id", "timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(64), default="NIFTY", nullable=False)
    instrument_type: Mapped[str] = mapped_column(String(16), default="INDEX", nullable=False)
    expiry_date: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    strike: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    option_type: Mapped[str] = mapped_column(String(8), default="", nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    implied_volatility: Mapped[float | None] = mapped_column(Float, nullable=True)
    open_interest: Mapped[float | None] = mapped_column(Float, nullable=True)
    bid_ask_spread: Mapped[float | None] = mapped_column(Float, nullable=True)
    india_vix: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class MarketFeature(Base):
    __tablename__ = "market_features"
    __table_args__ = (Index("ix_market_features_strategy_ts", "strategy_id", "timestamp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    market_bar_id: Mapped[str] = mapped_column(String(36), ForeignKey("market_bars.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    log_return: Mapped[float] = mapped_column(Float, nullable=False)
    abs_return: Mapped[float] = mapped_column(Float, nullable=False)
    realized_vol: Mapped[float] = mapped_column(Float, nullable=False)
    atr: Mapped[float] = mapped_column(Float, nullable=False)
    rsi: Mapped[float] = mapped_column(Float, nullable=False)
    volume_zscore: Mapped[float] = mapped_column(Float, nullable=False)
    ema_diff: Mapped[float] = mapped_column(Float, nullable=False)
    trend_strength: Mapped[float] = mapped_column(Float, nullable=False)
    iv_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    oi_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    extra_features_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (
        UniqueConstraint("strategy_id", "trade_id", name="uq_strategy_trade_id"),
        Index("ix_trades_strategy_ts", "strategy_id", "timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trade_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(64), default="NIFTY", nullable=False)
    side: Mapped[str] = mapped_column(String(16), default="SHORT", nullable=False)
    quantity: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    exit_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gross_pnl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_pnl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    trade_return: Mapped[float] = mapped_column(Float, nullable=False)
    fees: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    slippage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ExecutionEvent(Base):
    __tablename__ = "execution_events"
    __table_args__ = (
        UniqueConstraint("strategy_id", "event_id", name="uq_strategy_exec_event_id"),
        Index("ix_exec_events_strategy_ts", "strategy_id", "timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    filled_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    execution_price: Mapped[float] = mapped_column(Float, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    model_type: Mapped[str] = mapped_column(String(16), nullable=False)  # HMM | GMM
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)
    scaler_path: Mapped[str] = mapped_column(String(255), nullable=False)
    state_mapping_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    converged: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    n_iter: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    log_likelihood: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    state_occupancy_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    train_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    train_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RegimePrediction(Base):
    __tablename__ = "regime_predictions"
    __table_args__ = (Index("ix_regime_pred_strategy_ts", "strategy_id", "timestamp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    model_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    predicted_regime: Mapped[str] = mapped_column(String(24), nullable=False)
    prob_stable: Mapped[float] = mapped_column(Float, nullable=False)
    prob_transition: Mapped[float] = mapped_column(Float, nullable=False)
    prob_high_vol: Mapped[float] = mapped_column(Float, nullable=False)
    realized_vol: Mapped[float] = mapped_column(Float, nullable=False)
    india_vix: Mapped[float | None] = mapped_column(Float, nullable=True)
    benchmark_gmm_regime: Mapped[str | None] = mapped_column(String(24), nullable=True)
    is_forward_only: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DecayDetectorState(Base):
    __tablename__ = "decay_detector_states"
    __table_args__ = (Index("ix_decay_state_strategy_ts", "strategy_id", "timestamp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    trade_id_ref: Mapped[str | None] = mapped_column(String(36), ForeignKey("trades.id", ondelete="SET NULL"), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    standardized_return: Mapped[float] = mapped_column(Float, nullable=False)
    cusum_stat: Mapped[float] = mapped_column(Float, nullable=False)
    cusum_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    cusum_alert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ph_running_mean: Mapped[float] = mapped_column(Float, nullable=False)
    ph_stat: Mapped[float] = mapped_column(Float, nullable=False)
    ph_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    ph_alert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rolling_win_rate: Mapped[float] = mapped_column(Float, nullable=False)
    rolling_mean_return: Mapped[float] = mapped_column(Float, nullable=False)
    drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)


class HealthSnapshot(Base):
    __tablename__ = "health_snapshots"
    __table_args__ = (
        CheckConstraint("health_score >= 0.0 AND health_score <= 100.0", name="ck_health_score_range"),
        CheckConstraint("grade IN ('A', 'B', 'C', 'D', 'E')", name="ck_health_grade_enum"),
        Index("ix_health_snap_strategy_ts", "strategy_id", "timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    regime_risk: Mapped[float] = mapped_column(Float, nullable=False)
    decay_risk: Mapped[float] = mapped_column(Float, nullable=False)
    volatility_risk: Mapped[float] = mapped_column(Float, nullable=False)
    drawdown_risk: Mapped[float] = mapped_column(Float, nullable=False)
    weighted_risk: Mapped[float] = mapped_column(Float, nullable=False)
    health_score: Mapped[float] = mapped_column(Float, nullable=False)
    grade: Mapped[str] = mapped_column(String(2), nullable=False)
    hard_limit_breached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hard_limit_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    data_status: Mapped[str] = mapped_column(String(24), default="OK", nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), default="untrained", nullable=False)
    baseline_version: Mapped[str] = mapped_column(String(32), default="uninitialized", nullable=False)
    explanation_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    health_snapshot_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("health_snapshots.id", ondelete="SET NULL"), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), default=new_uuid, nullable=False, index=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[str] = mapped_column(String(64), unique=True, default=new_uuid, nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    incident_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detection_source: Mapped[str] = mapped_column(String(48), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    health_snapshot_id: Mapped[str] = mapped_column(String(36), ForeignKey("health_snapshots.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    recommended_action: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    hard_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cooldown_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deduplicated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rule_trace_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ActionRequest(Base):
    __tablename__ = "action_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_decision_id: Mapped[str] = mapped_column(String(36), ForeignKey("policy_decisions.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True)
    action_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING_APPROVAL", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    execution_mode: Mapped[str] = mapped_column(String(16), default="PAPER", nullable=False)
    target_size_multiplier: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ActionLog(Base):
    __tablename__ = "action_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    action_request_id: Mapped[str] = mapped_column(String(36), ForeignKey("action_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    execution_mode: Mapped[str] = mapped_column(String(16), default="PAPER", nullable=False)
    adapter_name: Mapped[str] = mapped_column(String(64), default="PaperActionAdapter", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ForensicReport(Base):
    __tablename__ = "forensic_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    incident_id: Mapped[str] = mapped_column(String(36), ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evidence_refs_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    report_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    raw_markdown: Mapped[str] = mapped_column(Text, nullable=False)


class ReplayRun(Base):
    __tablename__ = "replay_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    train_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    train_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    eval_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    eval_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReplayMetric(Base):
    __tablename__ = "replay_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    replay_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("replay_runs.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    detection_lead_time_bars: Mapped[float] = mapped_column(Float, nullable=False)
    drawdown_avoided_pct: Mapped[float] = mapped_column(Float, nullable=False)
    false_alarm_rate: Mapped[float] = mapped_column(Float, nullable=False)
    false_alerts_per_strategy_week: Mapped[float] = mapped_column(Float, nullable=False)
    guarded_max_drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)
    unguarded_max_drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)
    guarded_total_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    unguarded_total_return_pct: Mapped[float] = mapped_column(Float, nullable=False)
    interventions_count: Mapped[int] = mapped_column(Integer, nullable=False)
    missed_detections_count: Mapped[int] = mapped_column(Integer, nullable=False)
    timeline_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_strategy_ts", "strategy_id", "timestamp"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), default=new_uuid, nullable=False, index=True)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    value_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


# Re-export normalized Trade DNA & Position Guard entities onto shared Base.metadata
from backend.database.models_delta import (  # noqa: E402, F401
    BracketOrder,
    DeltaFill,
    DeltaProduct,
    ExchangeConnection,
    ExecutionAttempt,
    FillAttributionRule,
    FillSyncState,
    PositionSnapshot,
    ProtectionPreview,
    StrategyTelemetryEvent,
    TradeInsight,
    UserSession,
    VigilAuditEvent,
)
from backend.database.models_tuner import (  # noqa: E402, F401
    ConfigVersionHistory,
    StrategyConfigProfile,
    TuningRecommendation,
)

