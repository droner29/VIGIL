"""FastAPI endpoints for VIGIL One-Click Strategy Tuner."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.api.auth import assert_strategy_access, get_current_user
from backend.database.models import User
from backend.database.models_tuner import TuningRecommendation
from backend.database.repositories import StrategyRepository
from backend.database.session import get_db
from backend.tuner.registry import get_registry_catalog
from backend.tuner.service import StrategyTunerService

router = APIRouter(prefix="/api/v1/tuner", tags=["Strategy Tuner"])


class AdapterConfigPayload(BaseModel):
    adapter_type: Literal["VIGIL_AGENT_SDK", "REST_WEBHOOK", "STRATEGY_ADAPTER", "DELTA_READONLY"]
    environment: Literal["PAPER", "TESTNET", "LIVE"] = "PAPER"
    supported_parameters: List[str] = Field(min_length=1)
    adapter_endpoint: Optional[str] = Field(default=None, max_length=255)
    adapter_secret: Optional[str] = Field(default=None, max_length=512)
    current_config_overrides: Optional[Dict[str, Any]] = None


class AutoApplyPolicyPayload(BaseModel):
    enabled: bool = False
    permitted_parameters: List[str] = Field(default_factory=list)
    min_values: Dict[str, float] = Field(default_factory=dict)
    max_values: Dict[str, float] = Field(default_factory=dict)
    max_risk_budget_pct: Optional[float] = Field(default=None, ge=0.1, le=50.0)
    scope: str = Field(default="NONE", max_length=64)
    operating_conditions: str = Field(default="REQUIRE_EXPLICIT_APPROVAL", max_length=255)


class ApplyRecommendationPayload(BaseModel):
    expected_config_version: int = Field(ge=1)
    explicit_approval: bool = True
    note: str = Field(default="", max_length=500)


class RejectRecommendationPayload(BaseModel):
    note: str = Field(default="", max_length=500)


class RollbackPayload(BaseModel):
    note: str = Field(default="", max_length=500)


@router.get("/registry")
def list_tuner_registry(current_user: User = Depends(get_current_user)):
    return {"parameters": get_registry_catalog()}


@router.get("/strategies/{strategy_id}")
def get_strategy_tuner_state(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    svc = StrategyTunerService(db)
    return svc.get_tuner_state(strategy, current_user.id)


@router.put("/strategies/{strategy_id}/adapter")
def configure_strategy_adapter(
    strategy_id: str,
    payload: AdapterConfigPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    svc = StrategyTunerService(db)
    try:
        svc.configure_adapter(
            strategy,
            current_user.id,
            adapter_type=payload.adapter_type,
            environment=payload.environment,
            supported_parameters=payload.supported_parameters,
            adapter_endpoint=payload.adapter_endpoint,
            adapter_secret=payload.adapter_secret,
            current_config_overrides=payload.current_config_overrides,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return svc.get_tuner_state(strategy, current_user.id)


@router.put("/strategies/{strategy_id}/auto-apply-policy")
def configure_auto_apply_policy(
    strategy_id: str,
    payload: AutoApplyPolicyPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    svc = StrategyTunerService(db)
    try:
        svc.configure_auto_apply_policy(
            strategy,
            current_user.id,
            enabled=payload.enabled,
            permitted_parameters=payload.permitted_parameters,
            min_values=payload.min_values,
            max_values=payload.max_values,
            max_risk_budget_pct=payload.max_risk_budget_pct,
            scope=payload.scope,
            operating_conditions=payload.operating_conditions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return svc.get_tuner_state(strategy, current_user.id)


@router.post("/strategies/{strategy_id}/improve")
def improve_strategy_settings(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    svc = StrategyTunerService(db)
    rec = svc.improve_settings(strategy, current_user.id)
    return {
        "recommendation": svc._serialize_recommendation(rec),
        "state": svc.get_tuner_state(strategy, current_user.id),
    }


def _load_recommendation(db: Session, rec_id: str, current_user: User):
    rec = db.query(TuningRecommendation).filter(TuningRecommendation.id == rec_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Tuning recommendation not found.")
    strategy = assert_strategy_access(StrategyRepository(db).get(rec.strategy_id), current_user)
    return rec, strategy


@router.post("/recommendations/{rec_id}/apply")
def apply_tuning_recommendation(
    rec_id: str,
    payload: ApplyRecommendationPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec, strategy = _load_recommendation(db, rec_id, current_user)
    svc = StrategyTunerService(db)
    try:
        res = svc.apply_recommendation(
            strategy,
            rec,
            current_user.id,
            expected_config_version=payload.expected_config_version,
            explicit_approval=payload.explicit_approval,
            note=payload.note,
        )
        return {**res, "state": svc.get_tuner_state(strategy, current_user.id)}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        code = 409 if "version" in msg.lower() or "stale" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg) from exc


@router.post("/recommendations/{rec_id}/reject")
def reject_tuning_recommendation(
    rec_id: str,
    payload: RejectRecommendationPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec, strategy = _load_recommendation(db, rec_id, current_user)
    svc = StrategyTunerService(db)
    try:
        out = svc.reject_recommendation(strategy, rec, current_user.id, note=payload.note)
        return {"recommendation": out, "state": svc.get_tuner_state(strategy, current_user.id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/recommendations/{rec_id}/export")
def export_tuning_recommendation(
    rec_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec, strategy = _load_recommendation(db, rec_id, current_user)
    return StrategyTunerService(db).export_recommendation_config(strategy, rec)


@router.post("/strategies/{strategy_id}/rollback/{version_number}")
def rollback_strategy_config(
    strategy_id: str,
    version_number: int,
    payload: RollbackPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    svc = StrategyTunerService(db)
    try:
        out = svc.rollback_to_version(strategy, current_user.id, target_version=version_number, note=payload.note)
        return {**out, "state": svc.get_tuner_state(strategy, current_user.id)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

