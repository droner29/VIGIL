"""SQLAlchemy ORM models for VIGIL Strategy Tuner: adapter profiles, recommendations, and immutable config history."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.models import Base, new_uuid, utcnow


class StrategyConfigProfile(Base):
    """Stores a strategy's registered configuration adapter, supported schema, current config, and version."""

    __tablename__ = "strategy_config_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategies.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    adapter_type: Mapped[str] = mapped_column(
        String(32), default="VIGIL_AGENT_SDK", nullable=False
    )  # VIGIL_AGENT_SDK | REST_WEBHOOK | STRATEGY_ADAPTER | DELTA_READONLY
    environment: Mapped[str] = mapped_column(String(16), default="PAPER", nullable=False)  # PAPER | TESTNET | LIVE
    adapter_endpoint: Mapped[str | None] = mapped_column(String(255), nullable=True)
    encrypted_adapter_secret: Mapped[str] = mapped_column(Text, default="", nullable=False)
    key_nonce_adapter_secret: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    supported_parameters_json: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    current_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    config_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    auto_apply_policy_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(String(32), default="INITIALIZED", nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class TuningRecommendation(Base):
    """Stores an analytical risk configuration recommendation and its historical replay comparison."""

    __tablename__ = "tuning_recommendations"
    __table_args__ = (Index("ix_tuning_rec_strategy_created", "strategy_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    correlation_id: Mapped[str] = mapped_column(String(64), default=new_uuid, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), default="PENDING", nullable=False, index=True
    )  # PENDING | APPLIED | REJECTED | FAILED | STALE | READ_ONLY_EXPORT
    base_config_version: Mapped[int] = mapped_column(Integer, nullable=False)
    data_quality_status: Mapped[str] = mapped_column(String(24), default="OK", nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(24), default="HIGH", nullable=False)
    refusal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_snapshot_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    model_versions_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    current_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    proposed_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    changes_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    replay_comparison_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    what_changes_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    explanation_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    requires_explicit_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ConfigVersionHistory(Base):
    """Immutable append-only history of applied, failed/reconciled, or rolled-back strategy configurations."""

    __tablename__ = "config_version_history"
    __table_args__ = (Index("ix_cfg_hist_strategy_ver", "strategy_id", "version_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recommendation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tuning_recommendations.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_kind: Mapped[str] = mapped_column(String(24), nullable=False)  # INITIAL | APPLIED | ROLLBACK | FAILED_RECONCILED
    previous_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    new_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    changed_fields_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    model_versions_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    supporting_evidence_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    adapter_type: Mapped[str] = mapped_column(String(32), nullable=False)
    application_status: Mapped[str] = mapped_column(String(24), nullable=False)  # VERIFIED | READ_ONLY | FAILED | RECONCILED
    adapter_response_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    verified_config_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

