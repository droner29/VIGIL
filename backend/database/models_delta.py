"""Normalized SQLAlchemy ORM models for Trade DNA, Position Guard, and Delta Exchange integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models import Base, new_uuid, utcnow


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    user_agent: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExchangeConnection(Base):
    __tablename__ = "exchange_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "environment", name="uq_user_exchange_env"),
        Index("ix_exchange_conn_user_env", "user_id", "environment"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    exchange: Mapped[str] = mapped_column(String(32), default="delta", nullable=False)
    environment: Mapped[str] = mapped_column(String(24), default="india_testnet", nullable=False)
    label: Mapped[str] = mapped_column(String(120), default="Delta Exchange India", nullable=False)
    api_key_masked: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    encrypted_api_key: Mapped[str] = mapped_column(Text, default="", nullable=False)
    key_nonce_api_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    encrypted_api_secret: Mapped[str] = mapped_column(Text, default="", nullable=False)
    key_nonce_api_secret: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    dry_run_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DISCONNECTED", nullable=False)
    permissions_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_balances_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DeltaProduct(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("environment", "product_id", name="uq_delta_env_product_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    environment: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_type: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_value: Mapped[str] = mapped_column(String(48), default="1", nullable=False)
    tick_size: Mapped[str] = mapped_column(String(48), default="0.01", nullable=False)
    settling_asset: Mapped[str] = mapped_column(String(16), default="USD", nullable=False)
    quoting_asset: Mapped[str] = mapped_column(String(16), default="USD", nullable=False)
    underlying_asset: Mapped[str] = mapped_column(String(16), default="BTC", nullable=False)
    is_quanto: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    state: Mapped[str] = mapped_column(String(24), default="live", nullable=False)
    raw_meta_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FillSyncState(Base):
    __tablename__ = "fill_sync_state"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    last_cursor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_fill_timestamp_us: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(String(32), default="NEVER_SYNCED", nullable=False)
    total_fills_synced: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DeltaFill(Base):
    __tablename__ = "fills"
    __table_args__ = (
        UniqueConstraint("connection_id", "exchange_fill_id", name="uq_conn_exchange_fill_id"),
        Index("ix_fills_user_executed_at", "user_id", "executed_at"),
        Index("ix_fills_user_symbol", "user_id", "symbol"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    exchange_fill_id: Mapped[str] = mapped_column(String(96), nullable=False)
    exchange_order_id: Mapped[str] = mapped_column(String(96), default="", nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_type: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    side: Mapped[str] = mapped_column(String(12), nullable=False)  # buy | sell
    size_str: Mapped[str] = mapped_column(String(48), nullable=False)
    price_str: Mapped[str] = mapped_column(String(48), nullable=False)
    order_price_str: Mapped[str | None] = mapped_column(String(48), nullable=True)
    commission_str: Mapped[str] = mapped_column(String(48), default="0", nullable=False)
    settling_asset: Mapped[str] = mapped_column(String(16), default="USD", nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="taker", nullable=False)  # maker | taker
    fill_type: Mapped[str] = mapped_column(String(32), default="normal", nullable=False)
    exchange_pnl_str: Mapped[str | None] = mapped_column(String(48), nullable=True)
    is_liquidation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    executed_at_us: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    # Reconstructed accounting fields
    accounting_mode: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    accounting_status: Mapped[str] = mapped_column(String(24), default="VALIDATED", nullable=False)  # VALIDATED | UNSUPPORTED
    notional_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reconstructed_gross_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    commission_float: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    resulting_position_size: Mapped[str] = mapped_column(String(48), default="0", nullable=False)


class PositionSnapshot(Base):
    __tablename__ = "position_snapshots"
    __table_args__ = (Index("ix_pos_snap_user_conn_ts", "user_id", "connection_id", "snapshot_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)  # LONG | SHORT
    size_str: Mapped[str] = mapped_column(String(48), nullable=False)
    entry_price_str: Mapped[str] = mapped_column(String(48), nullable=False)
    mark_price_str: Mapped[str] = mapped_column(String(48), nullable=False)
    spot_price_str: Mapped[str] = mapped_column(String(48), default="0", nullable=False)
    unrealized_pnl: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    margin: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    has_existing_bracket: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    existing_bracket_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    raw_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class TradeInsight(Base):
    __tablename__ = "trade_insights"
    __table_args__ = (Index("ix_trade_insight_user_ts", "user_id", "generated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    insight_code: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)  # HIGH | MEDIUM | LOW
    period_key: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    observation: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    evidence_refs_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ProtectionPreview(Base):
    __tablename__ = "protection_previews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    size_str: Mapped[str] = mapped_column(String(48), nullable=False)
    entry_price_str: Mapped[str] = mapped_column(String(48), nullable=False)
    reference_price_str: Mapped[str] = mapped_column(String(48), nullable=False)
    max_loss_usd: Mapped[str] = mapped_column(String(48), nullable=False)
    trigger_method: Mapped[str] = mapped_column(String(32), default="mark_price", nullable=False)
    stop_trigger_price: Mapped[str] = mapped_column(String(48), nullable=False)
    stop_limit_price: Mapped[str | None] = mapped_column(String(48), nullable=True)
    take_profit_trigger_price: Mapped[str] = mapped_column(String(48), nullable=False)
    take_profit_limit_price: Mapped[str | None] = mapped_column(String(48), nullable=True)
    est_loss_usd: Mapped[str] = mapped_column(String(48), nullable=False)
    est_reward_usd: Mapped[str] = mapped_column(String(48), nullable=False)
    risk_reward_ratio: Mapped[str] = mapped_column(String(24), nullable=False)
    notional_exposure_usd: Mapped[str] = mapped_column(String(48), nullable=False)
    post_protection_exposure_usd: Mapped[str] = mapped_column(String(48), nullable=False)
    warnings_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class BracketOrder(Base):
    __tablename__ = "bracket_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("exchange_connections.id", ondelete="SET NULL"), nullable=True
    )
    preview_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("protection_previews.id", ondelete="SET NULL"), nullable=True
    )
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True, default=new_uuid, nullable=False, index=True)
    exchange_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    environment: Mapped[str] = mapped_column(String(24), default="india_testnet", nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(24), default="DRY_RUN", nullable=False)  # DRY_RUN | TESTNET | PRODUCTION
    status: Mapped[str] = mapped_column(String(32), default="PENDING_CONFIRMATION", nullable=False, index=True)
    stop_loss_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    take_profit_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    trigger_method: Mapped[str] = mapped_column(String(32), default="mark_price", nullable=False)
    whole_position_ack: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    exchange_response_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ExecutionAttempt(Base):
    __tablename__ = "execution_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    bracket_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bracket_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    endpoint: Mapped[str] = mapped_column(String(64), nullable=False)
    http_method: Mapped[str] = mapped_column(String(12), nullable=False)
    request_payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)  # CONFIRMED | DRY_RUN | REJECTED | UNKNOWN_TIMEOUT
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VigilAuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_user_ts", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), default=new_uuid, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)  # CONNECTION | SYNC | PREVIEW | BRACKET | SECURITY | ERROR
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class StrategyTelemetryEvent(Base):
    """Strategy-attributed execution/order/heartbeat telemetry sent via VIGIL SDK or HTTP ingestion."""

    __tablename__ = "strategy_telemetry_events"
    __table_args__ = (
        UniqueConstraint("strategy_id", "event_id", name="uq_strat_tel_event_id"),
        Index("ix_strat_tel_strat_ts", "strategy_id", "event_timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    event_id: Mapped[str] = mapped_column(String(96), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # ORDER_INTENT | FILL | HEARTBEAT | POSITION_SNAPSHOT
    instrument: Mapped[str] = mapped_column(String(64), nullable=False)
    order_intent: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    order_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    client_order_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    fill_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    requested_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    filled_quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    position_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    execution_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    slippage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fees: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    strategy_running_status: Mapped[str] = mapped_column(String(24), default="RUNNING", nullable=False)
    attribution_source: Mapped[str] = mapped_column(String(32), default="SDK_TELEMETRY", nullable=False)
    attribution_confidence: Mapped[str] = mapped_column(String(16), default="HIGH", nullable=False)  # HIGH | MEDIUM | LOW | UNASSIGNED
    completeness_score: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    clock_skew_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    out_of_order: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class FillAttributionRule(Base):
    """Explicit mapping rules attributing Delta Exchange fills/orders to registered strategies."""

    __tablename__ = "fill_attribution_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    strategy_id: Mapped[str] = mapped_column(String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)  # CLIENT_ORDER_ID_PREFIX | EXCHANGE_ORDER_ID | INSTRUMENT_EXCLUSIVE
    match_value: Mapped[str] = mapped_column(String(96), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


