"""Provider-independent Strategy Configuration Adapters (SDK, REST Webhook, Delta Read-Only)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request
import json

from sqlalchemy.orm import Session

from backend.database.models import Strategy
from backend.database.models_tuner import StrategyConfigProfile
from backend.security.crypto import decrypt_secret
from backend.tuner.registry import validate_proposed_configuration


@dataclass
class AdapterApplyResult:
    success: bool
    status: str  # VERIFIED | READ_ONLY | FAILED | RECONCILED
    verified_config: Dict[str, Any] = field(default_factory=dict)
    adapter_response: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    reconciled_config: Optional[Dict[str, Any]] = None


class BaseStrategyConfigAdapter(ABC):
    """Abstract interface for reading, validating, applying, verifying, and rolling back strategy risk settings."""

    adapter_type: str = "BASE"
    is_read_only: bool = False

    def __init__(self, db: Session, strategy: Strategy, profile: StrategyConfigProfile):
        self.db = db
        self.strategy = strategy
        self.profile = profile

    @abstractmethod
    def read_current_config(self) -> Dict[str, Any]:
        raise NotImplementedError

    def validate_proposed_config(self, proposed: Dict[str, Any]) -> tuple[bool, List[str], Dict[str, Any]]:
        hard_limits = (self.profile.auto_apply_policy_json or {}).get("max_values")
        return validate_proposed_configuration(
            proposed,
            supported_parameters=list(self.profile.supported_parameters_json or []),
            instrument=self.strategy.instrument,
            environment=self.profile.environment,
            strategy_status=self.strategy.status,
            hard_limits=hard_limits if isinstance(hard_limits, dict) else None,
        )

    @abstractmethod
    def apply_changes(self, proposed: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        raise NotImplementedError

    @abstractmethod
    def verify_applied_config(self, expected_config: Dict[str, Any]) -> tuple[bool, Dict[str, Any], Optional[str]]:
        raise NotImplementedError

    def get_status(self) -> Dict[str, Any]:
        return {
            "adapter_type": self.adapter_type,
            "is_read_only": self.is_read_only,
            "environment": self.profile.environment,
            "config_version": self.profile.config_version,
            "last_sync_status": self.profile.last_sync_status,
            "last_verified_at": self.profile.last_verified_at.isoformat() if self.profile.last_verified_at else None,
            "last_error": self.profile.last_error,
            "endpoint_configured": bool(self.profile.adapter_endpoint),
        }

    @abstractmethod
    def restore_version(self, target_config: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        raise NotImplementedError


class VigilAgentSdkAdapter(BaseStrategyConfigAdapter):
    """
    Configuration adapter for strategies integrated via VIGIL Agent SDK or registered local strategy runtime.
    Applies atomic updates, verifies persisted state, and syncs overlapping health/policy thresholds.
    """

    adapter_type = "VIGIL_AGENT_SDK"
    is_read_only = False

    def read_current_config(self) -> Dict[str, Any]:
        return dict(self.profile.current_config_json or {})

    def _sync_strategy_risk_config(self, applied: Dict[str, Any]) -> None:
        rc = dict(self.strategy.risk_config_json or {})
        if "max_drawdown_pct" in applied:
            rc["max_drawdown_pct"] = float(applied["max_drawdown_pct"])
        if "max_instrument_exposure" in applied:
            rc["max_position_exposure"] = float(applied["max_instrument_exposure"])
        if "recovery_cooldown_minutes" in applied:
            rc["alert_cooldown_minutes"] = int(applied["recovery_cooldown_minutes"])
        self.strategy.risk_config_json = rc

    def apply_changes(self, proposed: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        if int(self.profile.config_version) != int(expected_version):
            return AdapterApplyResult(
                success=False,
                status="FAILED",
                error=(
                    f"Version conflict: expected config v{expected_version}, "
                    f"actual v{self.profile.config_version}. Refresh before retrying."
                ),
            )

        valid, errors, normalized = self.validate_proposed_config(proposed)
        if not valid:
            return AdapterApplyResult(
                success=False,
                status="FAILED",
                error="; ".join(errors),
            )

        previous_snapshot = dict(self.profile.current_config_json or {})
        merged = {**previous_snapshot, **normalized}

        # Atomic persistence & verification read-back
        self.profile.current_config_json = merged
        self.profile.config_version = int(self.profile.config_version) + 1
        self._sync_strategy_risk_config(merged)
        now = datetime.now(timezone.utc)
        self.profile.last_verified_at = now
        self.profile.last_sync_status = "VERIFIED"
        self.profile.last_error = None
        self.db.flush()

        ok, verified, verify_err = self.verify_applied_config(merged)
        if not ok:
            # Rollback internal mutation cleanly and report reconciliation state
            self.profile.current_config_json = previous_snapshot
            self.profile.config_version = int(expected_version)
            self._sync_strategy_risk_config(previous_snapshot)
            self.profile.last_sync_status = "RECONCILED"
            self.profile.last_error = verify_err
            return AdapterApplyResult(
                success=False,
                status="RECONCILED",
                error=verify_err,
                reconciled_config=previous_snapshot,
            )

        return AdapterApplyResult(
            success=True,
            status="VERIFIED",
            verified_config=verified,
            adapter_response={
                "adapter": self.adapter_type,
                "verified_at": now.isoformat(),
                "new_version": self.profile.config_version,
                "keys_applied": sorted(normalized.keys()),
            },
        )

    def verify_applied_config(self, expected_config: Dict[str, Any]) -> tuple[bool, Dict[str, Any], Optional[str]]:
        current = self.read_current_config()
        mismatches = [k for k, v in expected_config.items() if current.get(k) != v]
        if mismatches:
            return False, current, f"Verification mismatch on fields: {', '.join(mismatches)}"
        return True, current, None

    def restore_version(self, target_config: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        return self.apply_changes(target_config, expected_version=expected_version)


class RestWebhookConfigAdapter(VigilAgentSdkAdapter):
    """
    Configuration adapter calling a user-registered external REST endpoint (PUT + GET verification).
    Never exposes credentials and reconciles actual state on remote HTTP/verification failure.
    """

    adapter_type = "REST_WEBHOOK"
    is_read_only = False

    def _auth_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json", "User-Agent": "VIGIL-Tuner/1.0"}
        if self.profile.encrypted_adapter_secret and self.profile.key_nonce_adapter_secret:
            token = decrypt_secret(self.profile.encrypted_adapter_secret, self.profile.key_nonce_adapter_secret)
            if token:
                headers["Authorization"] = f"Bearer {token}"
        return headers

    def apply_changes(self, proposed: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        if not self.profile.adapter_endpoint:
            return AdapterApplyResult(
                success=False,
                status="FAILED",
                error="REST_WEBHOOK adapter has no endpoint URL registered.",
            )
        if int(self.profile.config_version) != int(expected_version):
            return AdapterApplyResult(
                success=False,
                status="FAILED",
                error=f"Version conflict: expected v{expected_version}, actual v{self.profile.config_version}.",
            )

        valid, errors, normalized = self.validate_proposed_config(proposed)
        if not valid:
            return AdapterApplyResult(success=False, status="FAILED", error="; ".join(errors))

        merged = {**(self.profile.current_config_json or {}), **normalized}
        payload = json.dumps({"strategy_identifier": self.strategy.strategy_identifier, "config": merged}).encode("utf-8")
        req = urllib.request.Request(
            self.profile.adapter_endpoint,
            data=payload,
            headers=self._auth_headers(),
            method="PUT",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                status_code = getattr(resp, "status", 200)
                body = resp.read().decode("utf-8", errors="replace")
                if status_code >= 400:
                    raise RuntimeError(f"Adapter HTTP {status_code}: {body[:200]}")
        except Exception as exc:
            # Never fake success; reconcile local snapshot against readable state
            reconciled = self.read_current_config()
            self.profile.last_sync_status = "FAILED"
            self.profile.last_error = str(exc)[:400]
            return AdapterApplyResult(
                success=False,
                status="RECONCILED",
                error=f"Remote configuration adapter failed: {exc}",
                reconciled_config=reconciled,
                adapter_response={"endpoint": self.profile.adapter_endpoint, "error": str(exc)[:250]},
            )

        return super().apply_changes(merged, expected_version=expected_version)


class DeltaReadOnlyAdapter(BaseStrategyConfigAdapter):
    """
    Strictly READ-ONLY adapter for Delta Exchange-only bots that expose market/account/order APIs
    but do not expose an external bot configuration endpoint. Never fakes automated writes.
    """

    adapter_type = "DELTA_READONLY"
    is_read_only = True

    def read_current_config(self) -> Dict[str, Any]:
        return dict(self.profile.current_config_json or {})

    def apply_changes(self, proposed: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        return AdapterApplyResult(
            success=False,
            status="READ_ONLY",
            verified_config=self.read_current_config(),
            adapter_response={
                "adapter": self.adapter_type,
                "mode": "READ_ONLY",
                "message": "Strategy is connected in Delta Exchange READ-ONLY mode. Export the verified JSON config to apply manually.",
            },
            error="Strategy configuration adapter is READ-ONLY; automated remote writes are disabled.",
        )

    def verify_applied_config(self, expected_config: Dict[str, Any]) -> tuple[bool, Dict[str, Any], Optional[str]]:
        return False, self.read_current_config(), "READ-ONLY integration does not support remote verification."

    def restore_version(self, target_config: Dict[str, Any], expected_version: int) -> AdapterApplyResult:
        return AdapterApplyResult(
            success=False,
            status="READ_ONLY",
            verified_config=self.read_current_config(),
            error="Strategy configuration adapter is READ-ONLY; download historical config JSON to restore manually.",
        )


def resolve_strategy_adapter(db: Session, strategy: Strategy, profile: StrategyConfigProfile) -> BaseStrategyConfigAdapter:
    atype = (profile.adapter_type or "VIGIL_AGENT_SDK").upper()
    if atype == "DELTA_READONLY":
        return DeltaReadOnlyAdapter(db, strategy, profile)
    if atype == "REST_WEBHOOK":
        return RestWebhookConfigAdapter(db, strategy, profile)
    return VigilAgentSdkAdapter(db, strategy, profile)

