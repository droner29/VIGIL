"""Service orchestration for VIGIL Strategy Tuner workflow, versioning, rollback, and audit logging."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.database.models import Strategy
from backend.database.models_tuner import (
    ConfigVersionHistory,
    StrategyConfigProfile,
    TuningRecommendation,
)
from backend.database.repositories import GovernanceRepository, StrategyRepository, TelemetryRepository
from backend.security.crypto import encrypt_secret
from backend.tuner.adapters import resolve_strategy_adapter
from backend.tuner.engine import compute_strategy_tuning
from backend.tuner.registry import (
    DEFAULT_SUPPORTED_PARAMETERS,
    PARAMETER_REGISTRY,
    build_default_config,
)


DEFAULT_AUTO_APPLY_POLICY: Dict[str, Any] = {
    "enabled": False,
    "permitted_parameters": [],
    "min_values": {},
    "max_values": {},
    "max_risk_budget_pct": None,
    "scope": "NONE",
    "operating_conditions": "REQUIRE_EXPLICIT_APPROVAL",
}


class StrategyTunerService:
    """Coordinates per-strategy tuning recommendations, validation, adapter application, and immutable rollback."""

    def __init__(self, db: Session):
        self.db = db
        self.srepo = StrategyRepository(db)
        self.trepo = TelemetryRepository(db)
        self.gov = GovernanceRepository(db)

    def ensure_profile(self, strategy: Strategy, user_id: str) -> StrategyConfigProfile:
        profile = (
            self.db.query(StrategyConfigProfile)
            .filter(StrategyConfigProfile.strategy_id == strategy.id)
            .first()
        )
        if profile is not None:
            return profile

        # Delta Exchange-only live strategies default to READ-ONLY unless a config endpoint/SDK is registered
        is_delta_only = "DELTA" in (strategy.data_provider or "").upper() and "SDK" not in (strategy.data_provider or "").upper()
        default_adapter = "DELTA_READONLY" if is_delta_only else "VIGIL_AGENT_SDK"
        supported = list(DEFAULT_SUPPORTED_PARAMETERS)
        initial_cfg = build_default_config(strategy.risk_config_json, supported)

        profile = StrategyConfigProfile(
            strategy_id=strategy.id,
            user_id=user_id,
            adapter_type=default_adapter,
            environment="TESTNET" if "TESTNET" in (strategy.data_provider or "").upper() else ("PAPER" if strategy.monitoring_mode in ("PAPER", "SHADOW") else "LIVE"),
            supported_parameters_json=supported,
            current_config_json=initial_cfg,
            config_version=1,
            auto_apply_policy_json=dict(DEFAULT_AUTO_APPLY_POLICY),
            last_sync_status="READ_ONLY" if default_adapter == "DELTA_READONLY" else "INITIALIZED",
        )
        self.db.add(profile)
        self.db.commit()
        self.db.refresh(profile)

        # Record immutable v1 baseline history entry
        hist = ConfigVersionHistory(
            strategy_id=strategy.id,
            user_id=user_id,
            recommendation_id=None,
            version_number=1,
            event_kind="INITIAL",
            previous_config_json={},
            new_config_json=initial_cfg,
            changed_fields_json=[],
            model_versions_json={},
            supporting_evidence_json={"source": "Strategy initialization"},
            approved_by=user_id,
            approved_at=datetime.now(timezone.utc),
            adapter_type=default_adapter,
            application_status="READ_ONLY" if default_adapter == "DELTA_READONLY" else "VERIFIED",
            adapter_response_json={"initialized": True},
            verified_config_json=initial_cfg,
            note="Initial registered configuration snapshot",
        )
        self.db.add(hist)
        self.db.commit()
        return profile

    def get_tuner_state(self, strategy: Strategy, user_id: str) -> Dict[str, Any]:
        profile = self.ensure_profile(strategy, user_id)
        adapter = resolve_strategy_adapter(self.db, strategy, profile)

        recs = (
            self.db.query(TuningRecommendation)
            .filter(TuningRecommendation.strategy_id == strategy.id)
            .order_by(desc(TuningRecommendation.created_at))
            .limit(20)
            .all()
        )
        versions = (
            self.db.query(ConfigVersionHistory)
            .filter(ConfigVersionHistory.strategy_id == strategy.id)
            .order_by(desc(ConfigVersionHistory.version_number), desc(ConfigVersionHistory.created_at))
            .limit(30)
            .all()
        )
        health = self.trepo.get_latest_health(strategy.id)
        regime = self.trepo.get_latest_regime(strategy.id)
        decay = self.trepo.get_latest_decay(strategy.id)

        return {
            "strategy": {
                "id": strategy.id,
                "name": strategy.name,
                "strategy_identifier": strategy.strategy_identifier,
                "instrument": strategy.instrument,
                "strategy_type": strategy.strategy_type,
                "timeframe": strategy.timeframe,
                "status": strategy.status,
                "data_provider": strategy.data_provider,
                "monitoring_mode": strategy.monitoring_mode,
                "is_synthetic": strategy.is_synthetic,
            },
            "status_context": {
                "health_score": health.health_score if health else None,
                "health_grade": health.grade if health else None,
                "data_status": health.data_status if health else "DATA_UNAVAILABLE",
                "regime": regime.predicted_regime if regime else None,
                "realized_vol": regime.realized_vol if regime else None,
                "drawdown_pct": decay.drawdown_pct if decay else 0.0,
                "cusum_alert": bool(decay.cusum_alert) if decay else False,
                "ph_alert": bool(decay.ph_alert) if decay else False,
            },
            "profile": self._serialize_profile(profile, adapter.get_status()),
            "latest_recommendation": self._serialize_recommendation(recs[0]) if recs else None,
            "recommendations": [self._serialize_recommendation(r) for r in recs],
            "version_history": [self._serialize_version(v) for v in versions],
        }

    def configure_adapter(
        self,
        strategy: Strategy,
        user_id: str,
        *,
        adapter_type: str,
        environment: str,
        supported_parameters: List[str],
        adapter_endpoint: Optional[str] = None,
        adapter_secret: Optional[str] = None,
        current_config_overrides: Optional[Dict[str, Any]] = None,
    ) -> StrategyConfigProfile:
        profile = self.ensure_profile(strategy, user_id)
        filtered_params = [k for k in supported_parameters if k in PARAMETER_REGISTRY]
        if not filtered_params:
            raise ValueError("At least one valid parameter from the VIGIL Parameter Registry must be supported.")

        profile.adapter_type = adapter_type
        profile.environment = environment
        profile.supported_parameters_json = filtered_params
        if adapter_endpoint is not None:
            profile.adapter_endpoint = adapter_endpoint.strip() or None
        if adapter_secret:
            enc, nonce = encrypt_secret(adapter_secret.strip())
            profile.encrypted_adapter_secret = enc
            profile.key_nonce_adapter_secret = nonce

        # Realign current_config_json cleanly so only registered parameters are exposed
        base_cfg = build_default_config(strategy.risk_config_json, filtered_params)
        existing_cfg = dict(profile.current_config_json or {})
        merged = {k: existing_cfg.get(k, base_cfg[k]) for k in filtered_params}
        if current_config_overrides:
            for k, v in current_config_overrides.items():
                if k in filtered_params:
                    merged[k] = v

        adapter = resolve_strategy_adapter(self.db, strategy, profile)
        if not adapter.is_read_only:
            valid, errs, norm = adapter.validate_proposed_config(merged)
            if not valid:
                raise ValueError("; ".join(errs))
            merged = norm

        profile.current_config_json = merged
        profile.last_sync_status = "READ_ONLY" if adapter_type == "DELTA_READONLY" else "INITIALIZED"
        profile.last_error = None
        self.db.commit()
        self.db.refresh(profile)

        self.gov.record_audit(
            event_type="TUNER_ADAPTER_CONFIGURED",
            user_id=user_id,
            strategy_id=strategy.id,
            details={
                "adapter_type": adapter_type,
                "environment": environment,
                "supported_parameters_count": len(filtered_params),
                "endpoint_set": bool(profile.adapter_endpoint),
            },
        )
        return profile

    def configure_auto_apply_policy(
        self,
        strategy: Strategy,
        user_id: str,
        *,
        enabled: bool,
        permitted_parameters: List[str],
        min_values: Dict[str, float],
        max_values: Dict[str, float],
        max_risk_budget_pct: Optional[float],
        scope: str,
        operating_conditions: str,
    ) -> StrategyConfigProfile:
        profile = self.ensure_profile(strategy, user_id)
        supported = set(profile.supported_parameters_json or [])
        invalid = [p for p in permitted_parameters if p not in supported]
        if invalid:
            raise ValueError(f"Auto-apply policy references unsupported parameters: {', '.join(invalid)}")

        for key in permitted_parameters:
            lo = min_values.get(key)
            hi = max_values.get(key)
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"Invalid auto-apply bounds for '{key}': min ({lo}) > max ({hi}).")

        policy = {
            "enabled": bool(enabled),
            "permitted_parameters": list(permitted_parameters),
            "min_values": dict(min_values),
            "max_values": dict(max_values),
            "max_risk_budget_pct": max_risk_budget_pct,
            "scope": scope,
            "operating_conditions": operating_conditions,
        }
        profile.auto_apply_policy_json = policy
        self.db.commit()
        self.db.refresh(profile)

        self.gov.record_audit(
            event_type="TUNER_AUTO_APPLY_POLICY_UPDATED",
            user_id=user_id,
            strategy_id=strategy.id,
            details={"enabled": bool(enabled), "permitted_count": len(permitted_parameters), "scope": scope},
        )
        return profile

    def improve_settings(self, strategy: Strategy, user_id: str) -> TuningRecommendation:
        """Step 1: 'Improve my settings' — analyzes this strategy independently and persists recommendation."""
        profile = self.ensure_profile(strategy, user_id)
        corr_id = str(uuid.uuid4())

        baseline = self.srepo.get_latest_baseline(strategy.id)
        health = self.trepo.get_latest_health(strategy.id)
        regime = self.trepo.get_latest_regime(strategy.id)
        decay = self.trepo.get_latest_decay(strategy.id)
        trades = self.trepo.get_trades(strategy.id, limit=2000)
        executions = self.trepo.get_execution_events(strategy.id, limit=1000)
        bars = self.trepo.get_market_bars(strategy.id, limit=5000)

        analysis = compute_strategy_tuning(
            strategy=strategy,
            profile=profile,
            baseline=baseline,
            health=health,
            regime=regime,
            decay=decay,
            trades=trades,
            executions=executions,
            bars=bars,
        )

        # Mark older pending recommendations as STALE when a fresh analysis is generated
        self.db.query(TuningRecommendation).filter(
            TuningRecommendation.strategy_id == strategy.id,
            TuningRecommendation.status == "PENDING",
        ).update({"status": "STALE"})

        adapter = resolve_strategy_adapter(self.db, strategy, profile)
        initial_status = "READ_ONLY_EXPORT" if (adapter.is_read_only and not analysis.refusal_reason) else "PENDING"

        rec = TuningRecommendation(
            strategy_id=strategy.id,
            user_id=user_id,
            correlation_id=corr_id,
            status=initial_status,
            base_config_version=profile.config_version,
            data_quality_status=analysis.data_quality_status,
            confidence_level=analysis.confidence_level,
            refusal_reason=analysis.refusal_reason,
            input_snapshot_json=analysis.input_snapshot,
            model_versions_json=analysis.model_versions,
            current_config_json=analysis.current_config,
            proposed_config_json=analysis.proposed_config,
            changes_json=analysis.changes,
            replay_comparison_json=analysis.replay_comparison,
            what_changes_json=analysis.what_changes,
            explanation_summary=analysis.explanation_summary,
            requires_explicit_approval=analysis.requires_explicit_approval,
        )
        self.db.add(rec)
        self.db.commit()
        self.db.refresh(rec)

        self.gov.record_audit(
            event_type="TUNER_RECOMMENDATION_GENERATED",
            user_id=user_id,
            strategy_id=strategy.id,
            model_version=analysis.model_versions.get("hmm"),
            correlation_id=corr_id,
            details={
                "recommendation_id": rec.id,
                "base_config_version": profile.config_version,
                "confidence_level": rec.confidence_level,
                "changes_count": len(rec.changes_json),
                "refusal_reason": rec.refusal_reason,
                "replay_status": rec.replay_comparison_json.get("status"),
            },
        )
        return rec

    def _within_auto_apply_bounds(self, profile: StrategyConfigProfile, rec: TuningRecommendation) -> bool:
        policy = profile.auto_apply_policy_json or {}
        if not policy.get("enabled"):
            return False
        if rec.data_quality_status != "OK" or rec.confidence_level == "INSUFFICIENT_DATA":
            return False
        permitted = set(policy.get("permitted_parameters") or [])
        min_bounds = policy.get("min_values") or {}
        max_bounds = policy.get("max_values") or {}
        for ch in rec.changes_json:
            key = ch["parameter"]
            val = ch["proposed_value"]
            if key not in permitted:
                return False
            if isinstance(val, (int, float)):
                if key in min_bounds and float(val) < float(min_bounds[key]):
                    return False
                if key in max_bounds and float(val) > float(max_bounds[key]):
                    return False
        return len(rec.changes_json) > 0

    def apply_recommendation(
        self,
        strategy: Strategy,
        rec: TuningRecommendation,
        user_id: str,
        *,
        expected_config_version: int,
        explicit_approval: bool = True,
        note: str = "",
    ) -> Dict[str, Any]:
        """Step 2: 'Apply approved settings' — validates concurrency, approval, applies & verifies atomically."""
        profile = self.ensure_profile(strategy, user_id)

        if rec.status == "APPLIED":
            raise ValueError("Recommendation has already been applied.")
        if rec.status in ("REJECTED", "STALE"):
            raise ValueError(f"Cannot apply recommendation with status '{rec.status}'. Regenerate with 'Improve my settings'.")
        if rec.refusal_reason or rec.confidence_level == "INSUFFICIENT_DATA":
            raise ValueError(f"Cannot apply refused recommendation: {rec.refusal_reason}")
        if not rec.changes_json:
            raise ValueError("Recommendation proposes zero configuration changes.")

        # Optimistic concurrency / stale config version check
        if int(expected_config_version) != int(profile.config_version) or int(rec.base_config_version) != int(profile.config_version):
            rec.status = "STALE"
            self.db.commit()
            raise ValueError(
                f"Stale configuration version: recommendation targeted v{rec.base_config_version} "
                f"(client expected v{expected_config_version}), but strategy is now at v{profile.config_version}."
            )

        # Consequential live/running approval gate (unless pre-authorized bounded policy permits it)
        if not explicit_approval and not self._within_auto_apply_bounds(profile, rec):
            raise PermissionError(
                "Explicit trader approval is required before modifying risk settings on a running strategy."
            )

        prev_cfg = dict(profile.current_config_json or {})
        adapter = resolve_strategy_adapter(self.db, strategy, profile)

        # Record intent attempt cleanly in audit log
        self.gov.record_audit(
            event_type="TUNER_APPLY_ATTEMPTED",
            user_id=user_id,
            strategy_id=strategy.id,
            correlation_id=rec.correlation_id,
            details={
                "recommendation_id": rec.id,
                "adapter_type": adapter.adapter_type,
                "expected_version": expected_config_version,
                "explicit_approval": explicit_approval,
            },
        )

        result = adapter.apply_changes(rec.proposed_config_json, expected_version=expected_config_version)
        now = datetime.now(timezone.utc)

        if not result.success:
            rec.status = "READ_ONLY_EXPORT" if result.status == "READ_ONLY" else "FAILED"
            rec.reviewed_by = user_id
            rec.reviewed_at = now
            rec.review_note = note or result.error

            if result.status != "READ_ONLY":
                hist = ConfigVersionHistory(
                    strategy_id=strategy.id,
                    user_id=user_id,
                    recommendation_id=rec.id,
                    version_number=profile.config_version,
                    event_kind="FAILED_RECONCILED",
                    previous_config_json=prev_cfg,
                    new_config_json=rec.proposed_config_json,
                    changed_fields_json=rec.changes_json,
                    model_versions_json=rec.model_versions_json,
                    supporting_evidence_json=rec.input_snapshot_json,
                    approved_by=user_id,
                    approved_at=now,
                    adapter_type=adapter.adapter_type,
                    application_status=result.status,
                    adapter_response_json=result.adapter_response,
                    verified_config_json=result.reconciled_config or prev_cfg,
                    note=result.error or "Configuration update failed; state reconciled.",
                )
                self.db.add(hist)

            self.db.commit()
            self.gov.record_audit(
                event_type="TUNER_CONFIG_APPLY_FAILED",
                user_id=user_id,
                strategy_id=strategy.id,
                correlation_id=rec.correlation_id,
                details={
                    "recommendation_id": rec.id,
                    "status": result.status,
                    "error": result.error,
                    "adapter_type": adapter.adapter_type,
                },
            )
            raise ValueError(result.error or "Adapter rejected configuration update.")

        # Success — immutable version recorded + verified state saved
        rec.status = "APPLIED"
        rec.reviewed_by = user_id
        rec.reviewed_at = now
        rec.review_note = note or "Approved and verified by Strategy Tuner."

        hist = ConfigVersionHistory(
            strategy_id=strategy.id,
            user_id=user_id,
            recommendation_id=rec.id,
            version_number=profile.config_version,
            event_kind="APPLIED",
            previous_config_json=prev_cfg,
            new_config_json=result.verified_config,
            changed_fields_json=rec.changes_json,
            model_versions_json=rec.model_versions_json,
            supporting_evidence_json=rec.input_snapshot_json,
            approved_by=user_id,
            approved_at=now,
            adapter_type=adapter.adapter_type,
            application_status="VERIFIED",
            adapter_response_json=result.adapter_response,
            verified_config_json=result.verified_config,
            note=note or "Applied via one-click Strategy Tuner approval.",
        )
        self.db.add(hist)
        self.db.commit()
        self.db.refresh(rec)
        self.db.refresh(profile)

        self.gov.record_audit(
            event_type="TUNER_CONFIG_APPLIED",
            user_id=user_id,
            strategy_id=strategy.id,
            model_version=rec.model_versions_json.get("hmm"),
            correlation_id=rec.correlation_id,
            details={
                "recommendation_id": rec.id,
                "new_version": profile.config_version,
                "changed_keys": [c["parameter"] for c in rec.changes_json],
                "verified_config": result.verified_config,
                "adapter_type": adapter.adapter_type,
            },
        )
        return {
            "status": "APPLIED",
            "new_version": profile.config_version,
            "verified_config": result.verified_config,
            "adapter_response": result.adapter_response,
            "recommendation": self._serialize_recommendation(rec),
        }

    def reject_recommendation(self, strategy: Strategy, rec: TuningRecommendation, user_id: str, note: str = "") -> Dict[str, Any]:
        if rec.status == "APPLIED":
            raise ValueError("Cannot reject an already applied recommendation.")
        rec.status = "REJECTED"
        rec.reviewed_by = user_id
        rec.reviewed_at = datetime.now(timezone.utc)
        rec.review_note = note or "Rejected by trader."
        self.db.commit()
        self.db.refresh(rec)

        self.gov.record_audit(
            event_type="TUNER_RECOMMENDATION_REJECTED",
            user_id=user_id,
            strategy_id=strategy.id,
            correlation_id=rec.correlation_id,
            details={"recommendation_id": rec.id, "note": rec.review_note},
        )
        return self._serialize_recommendation(rec)

    def rollback_to_version(
        self,
        strategy: Strategy,
        user_id: str,
        target_version: int,
        note: str = "",
    ) -> Dict[str, Any]:
        """Restore a prior configuration version by creating a new immutable ROLLBACK version entry."""
        profile = self.ensure_profile(strategy, user_id)
        target_row = (
            self.db.query(ConfigVersionHistory)
            .filter(
                ConfigVersionHistory.strategy_id == strategy.id,
                ConfigVersionHistory.version_number == int(target_version),
                ConfigVersionHistory.application_status.in_(("VERIFIED", "READ_ONLY")),
            )
            .order_by(desc(ConfigVersionHistory.created_at))
            .first()
        )
        if target_row is None:
            raise KeyError(f"Verified configuration version v{target_version} not found for strategy '{strategy.name}'.")

        adapter = resolve_strategy_adapter(self.db, strategy, profile)
        if adapter.is_read_only:
            raise ValueError("Adapter is READ-ONLY; download the historical version JSON to restore manually.")

        prev_cfg = dict(profile.current_config_json or {})
        target_cfg = dict(target_row.verified_config_json or target_row.new_config_json or {})
        res = adapter.restore_version(target_cfg, expected_version=profile.config_version)
        if not res.success:
            self.db.commit()
            raise ValueError(res.error or "Rollback failed.")

        # Any pending recommendations were based on older config version -> mark stale
        self.db.query(TuningRecommendation).filter(
            TuningRecommendation.strategy_id == strategy.id,
            TuningRecommendation.status == "PENDING",
        ).update({"status": "STALE"})

        now = datetime.now(timezone.utc)
        diffs = [
            {
                "parameter": k,
                "label": PARAMETER_REGISTRY[k].label if k in PARAMETER_REGISTRY else k,
                "current_value": prev_cfg.get(k),
                "proposed_value": res.verified_config.get(k),
            }
            for k in sorted(set(prev_cfg.keys()) | set(res.verified_config.keys()))
            if prev_cfg.get(k) != res.verified_config.get(k)
        ]

        hist = ConfigVersionHistory(
            strategy_id=strategy.id,
            user_id=user_id,
            recommendation_id=None,
            version_number=profile.config_version,
            event_kind="ROLLBACK",
            previous_config_json=prev_cfg,
            new_config_json=res.verified_config,
            changed_fields_json=diffs,
            model_versions_json={},
            supporting_evidence_json={"restored_from_version": int(target_version)},
            approved_by=user_id,
            approved_at=now,
            adapter_type=adapter.adapter_type,
            application_status="VERIFIED",
            adapter_response_json=res.adapter_response,
            verified_config_json=res.verified_config,
            note=note or f"Rolled back to configuration snapshot v{target_version}.",
        )
        self.db.add(hist)
        self.db.commit()

        self.gov.record_audit(
            event_type="TUNER_CONFIG_ROLLED_BACK",
            user_id=user_id,
            strategy_id=strategy.id,
            details={
                "restored_from_version": int(target_version),
                "new_version": profile.config_version,
                "reverted_fields": [d["parameter"] for d in diffs],
            },
        )
        return {
            "status": "ROLLED_BACK",
            "restored_from_version": int(target_version),
            "new_version": profile.config_version,
            "verified_config": res.verified_config,
        }

    def export_recommendation_config(self, strategy: Strategy, rec: TuningRecommendation) -> Dict[str, Any]:
        return {
            "export_format": "vigil-strategy-risk-config/v1",
            "strategy_id": strategy.id,
            "strategy_identifier": strategy.strategy_identifier,
            "strategy_name": strategy.name,
            "instrument": strategy.instrument,
            "recommendation_id": rec.id,
            "base_config_version": rec.base_config_version,
            "confidence_level": rec.confidence_level,
            "generated_at": rec.created_at.isoformat(),
            "proposed_risk_configuration": rec.proposed_config_json,
            "changes": [
                {
                    "parameter": c["parameter"],
                    "from": c["current_value"],
                    "to": c["proposed_value"],
                    "reason": c["reason"],
                }
                for c in rec.changes_json
            ],
            "note": "Manual configuration export generated by VIGIL Strategy Tuner. Apply to external bot runtime.",
        }

    @staticmethod
    def _serialize_profile(profile: StrategyConfigProfile, status: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": profile.id,
            "strategy_id": profile.strategy_id,
            "adapter_type": profile.adapter_type,
            "is_read_only": status["is_read_only"],
            "environment": profile.environment,
            "adapter_endpoint": profile.adapter_endpoint,
            "supported_parameters": list(profile.supported_parameters_json or []),
            "current_config": dict(profile.current_config_json or {}),
            "config_version": profile.config_version,
            "auto_apply_policy": dict(profile.auto_apply_policy_json or {}),
            "last_verified_at": profile.last_verified_at.isoformat() if profile.last_verified_at else None,
            "last_sync_status": profile.last_sync_status,
            "last_error": profile.last_error,
        }

    @staticmethod
    def _serialize_recommendation(rec: TuningRecommendation) -> Dict[str, Any]:
        return {
            "id": rec.id,
            "strategy_id": rec.strategy_id,
            "correlation_id": rec.correlation_id,
            "status": rec.status,
            "base_config_version": rec.base_config_version,
            "data_quality_status": rec.data_quality_status,
            "confidence_level": rec.confidence_level,
            "refusal_reason": rec.refusal_reason,
            "input_snapshot": rec.input_snapshot_json,
            "model_versions": rec.model_versions_json,
            "current_config": rec.current_config_json,
            "proposed_config": rec.proposed_config_json,
            "changes": rec.changes_json,
            "replay_comparison": rec.replay_comparison_json,
            "what_changes": rec.what_changes_json,
            "explanation_summary": rec.explanation_summary,
            "requires_explicit_approval": rec.requires_explicit_approval,
            "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
            "review_note": rec.review_note,
            "created_at": rec.created_at.isoformat(),
        }

    @staticmethod
    def _serialize_version(ver: ConfigVersionHistory) -> Dict[str, Any]:
        return {
            "id": ver.id,
            "strategy_id": ver.strategy_id,
            "recommendation_id": ver.recommendation_id,
            "version_number": ver.version_number,
            "event_kind": ver.event_kind,
            "previous_config": ver.previous_config_json,
            "new_config": ver.new_config_json,
            "changed_fields": ver.changed_fields_json,
            "model_versions": ver.model_versions_json,
            "supporting_evidence": ver.supporting_evidence_json,
            "adapter_type": ver.adapter_type,
            "application_status": ver.application_status,
            "adapter_response": ver.adapter_response_json,
            "verified_config": ver.verified_config_json,
            "note": ver.note,
            "approved_at": ver.approved_at.isoformat() if ver.approved_at else None,
            "created_at": ver.created_at.isoformat(),
        }

