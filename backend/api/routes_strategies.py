from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from backend.api.auth import assert_strategy_access, get_current_user
from backend.database.models import User
from backend.database.repositories import GovernanceRepository, StrategyRepository, TelemetryRepository
from backend.database.schemas import (
    AlertOut,
    DecayDetectorOut,
    HealthSnapshotOut,
    RegimePredictionOut,
    StrategyCreate,
    StrategyOut,
    StrategyUpdate,
)
from backend.database.session import get_db
from backend.features.engineering import compute_causal_strategy_features
from backend.ingestion.ingestor import IngestionService
from backend.intelligence.pipeline import StrategyMonitoringPipeline
from backend.models.decay.calibration import calibrate_decay_thresholds
from backend.validation.validators import DatasetType, load_dataframe_from_bytes

import pandas as pd

router = APIRouter(prefix="/api/v1", tags=["Strategies & Telemetry"])


@router.get("/strategies")
def list_strategies(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    instrument: Optional[str] = None,
    search: Optional[str] = None,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    items, total = repo.list_strategies(
        owner_id=None if current_user.role == "admin" else current_user.id,
        status=status_filter,
        instrument=instrument,
        search=search,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    enriched = []
    for s in items:
        latest_h = trepo.get_latest_health(s.id)
        latest_r = trepo.get_latest_regime(s.id)
        latest_d = trepo.get_latest_decay(s.id)
        enriched.append(
            {
                **StrategyOut.model_validate(s).model_dump(),
                "latest_health": HealthSnapshotOut.model_validate(latest_h).model_dump() if latest_h else None,
                "latest_regime": latest_r.predicted_regime if latest_r else None,
                "latest_drawdown_pct": latest_d.drawdown_pct if latest_d else 0.0,
            }
        )
    return {"items": enriched, "total": total, "limit": limit, "offset": offset}


@router.post("/strategies", status_code=status.HTTP_201_CREATED)
def create_strategy(
    payload: StrategyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    if repo.get_by_identifier(payload.strategy_identifier):
        raise HTTPException(status_code=409, detail="Strategy identifier already exists.")

    strategy = repo.create(
        owner_id=current_user.id,
        name=payload.name,
        description=payload.description,
        exchange=payload.exchange,
        instrument=payload.instrument,
        strategy_type=payload.strategy_type,
        timeframe=payload.timeframe,
        data_provider=payload.data_provider,
        monitoring_mode=payload.monitoring_mode,
        strategy_identifier=payload.strategy_identifier,
        status="ACTIVE",
        is_synthetic=payload.is_synthetic,
        risk_config_json=payload.risk_config.model_dump(),
    )
    GovernanceRepository(db).record_audit(
        event_type="STRATEGY_REGISTERED",
        user_id=current_user.id,
        strategy_id=strategy.id,
        details={"identifier": strategy.strategy_identifier, "instrument": strategy.instrument},
    )
    return StrategyOut.model_validate(strategy)


@router.get("/strategies/{strategy_id}")
def get_strategy(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    gov = GovernanceRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    baseline = repo.get_latest_baseline(strategy.id)
    latest_h = trepo.get_latest_health(strategy.id)
    trades = trepo.get_trades(strategy.id, limit=5000)
    bars = trepo.get_market_bars(strategy.id, limit=5000)
    policies = gov.list_policy_decisions(strategy.id, limit=10)
    actions = gov.list_actions(strategy.id, limit=10)

    perf = {"rolling_win_rate": 0.0, "rolling_mean_return": 0.0, "rolling_profit_factor": 1.0, "drawdown_pct": 0.0, "loss_streak": 0}
    if trades:
        tdf = pd.DataFrame([{"timestamp": t.timestamp, "trade_return": t.trade_return, "slippage": t.slippage} for t in trades])
        sf = compute_causal_strategy_features(tdf, window=20)
        if not sf.empty:
            last = sf.iloc[-1]
            perf = {
                "rolling_win_rate": round(float(last["rolling_win_rate"]), 4),
                "rolling_mean_return": round(float(last["rolling_mean_return"]), 6),
                "rolling_profit_factor": round(float(last["rolling_profit_factor"]), 3),
                "drawdown_pct": round(float(last["drawdown_pct"]), 3),
                "loss_streak": int(last["loss_streak"]),
            }

    return {
        "strategy": StrategyOut.model_validate(strategy).model_dump(),
        "baseline": {
            "version": baseline.version,
            "baseline_mean_return": baseline.baseline_mean_return,
            "baseline_std_return": baseline.baseline_std_return,
            "baseline_win_rate": baseline.baseline_win_rate,
            "baseline_profit_factor": baseline.baseline_profit_factor,
            "baseline_max_drawdown": baseline.baseline_max_drawdown,
            "sample_count": baseline.sample_count,
        }
        if baseline
        else None,
        "latest_health": HealthSnapshotOut.model_validate(latest_h).model_dump() if latest_h else None,
        "performance": perf,
        "counts": {"market_bars": len(bars), "trades": len(trades)},
        "recent_policies": [
            {
                "id": p.id,
                "timestamp": p.timestamp.isoformat(),
                "recommended_action": p.recommended_action,
                "reason": p.reason,
                "hard_override": p.hard_override,
            }
            for p in policies
        ],
        "recent_actions": [
            {
                "id": a.id,
                "action_type": a.action_type,
                "status": a.status,
                "execution_mode": a.execution_mode,
                "target_size_multiplier": a.target_size_multiplier,
                "requested_at": a.requested_at.isoformat(),
            }
            for a in actions
        ],
    }


@router.put("/strategies/{strategy_id}")
def update_strategy(
    strategy_id: str,
    payload: StrategyUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    updates: Dict[str, Any] = payload.model_dump(exclude_none=True, exclude={"risk_config"})
    if payload.risk_config is not None:
        updates["risk_config_json"] = payload.risk_config.model_dump()
    if payload.status == "ARCHIVED":
        updates["archived_at"] = datetime.now(timezone.utc)
    updated = repo.update(strategy, **updates)
    GovernanceRepository(db).record_audit(
        event_type="STRATEGY_UPDATED",
        user_id=current_user.id,
        strategy_id=strategy.id,
        details=updates,
    )
    return StrategyOut.model_validate(updated)


@router.delete("/strategies/{strategy_id}")
def archive_strategy(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    updated = repo.update(strategy, status="ARCHIVED", archived_at=datetime.now(timezone.utc))
    GovernanceRepository(db).record_audit(
        event_type="STRATEGY_ARCHIVED",
        user_id=current_user.id,
        strategy_id=strategy.id,
        details={"status": "ARCHIVED"},
    )
    return {"archived": True, "strategy": StrategyOut.model_validate(updated)}


@router.get("/strategies/{strategy_id}/health")
def get_strategy_health(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    latest = trepo.get_latest_health(strategy.id)
    history = trepo.get_health_history(strategy.id, limit=250)

    transitions = []
    prev_g = None
    for h in history:
        if prev_g is not None and h.grade != prev_g:
            transitions.append({"timestamp": h.timestamp.isoformat(), "from": prev_g, "to": h.grade, "score": h.health_score})
        prev_g = h.grade

    return {
        "latest": HealthSnapshotOut.model_validate(latest).model_dump() if latest else None,
        "history": [HealthSnapshotOut.model_validate(h).model_dump() for h in history],
        "grade_transitions": transitions,
    }


@router.get("/strategies/{strategy_id}/history")
def get_strategy_history(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    health_hist = trepo.get_health_history(strategy.id, limit=500)
    trades = trepo.get_trades(strategy.id, limit=1000)

    equity = 100.0
    peak = 100.0
    trade_curve = []
    for t in trades:
        equity *= 1.0 + t.trade_return
        peak = max(peak, equity)
        dd = ((peak - equity) / max(peak, 1e-9)) * 100.0
        trade_curve.append(
            {
                "trade_id": t.trade_id,
                "timestamp": t.timestamp.isoformat(),
                "trade_return": t.trade_return,
                "net_pnl": t.net_pnl,
                "equity": round(equity, 3),
                "drawdown_pct": round(dd, 3),
            }
        )

    return {
        "health_history": [HealthSnapshotOut.model_validate(h).model_dump() for h in health_hist],
        "trade_curve": trade_curve,
    }


@router.get("/strategies/{strategy_id}/regime")
def get_strategy_regime(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    preds = trepo.get_regime_history(strategy.id, limit=500)
    mv = trepo.get_latest_model_version(strategy.id, "HMM")
    gmm_mv = trepo.get_latest_model_version(strategy.id, "GMM")
    feats = trepo.get_market_features(strategy.id, limit=250)

    return {
        "model_version": {
            "version": mv.version,
            "converged": mv.converged,
            "n_iter": mv.n_iter,
            "log_likelihood": mv.log_likelihood,
            "state_mapping": mv.state_mapping_json,
            "state_occupancy": mv.state_occupancy_json,
            "created_at": mv.created_at.isoformat(),
        }
        if mv
        else None,
        "gmm_benchmark": {
            "version": gmm_mv.version,
            "log_likelihood": gmm_mv.log_likelihood,
            "state_mapping": gmm_mv.state_mapping_json,
        }
        if gmm_mv
        else None,
        "latest": RegimePredictionOut.model_validate(preds[-1]).model_dump() if preds else None,
        "timeline": [RegimePredictionOut.model_validate(p).model_dump() for p in preds],
        "latest_features": {
            "log_return": feats[-1].log_return,
            "realized_vol": feats[-1].realized_vol,
            "atr": feats[-1].atr,
            "rsi": feats[-1].rsi,
            "volume_zscore": feats[-1].volume_zscore,
            "trend_strength": feats[-1].trend_strength,
        }
        if feats
        else None,
    }


@router.get("/strategies/{strategy_id}/decay")
def get_strategy_decay(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    baseline = repo.get_latest_baseline(strategy.id)
    states = trepo.get_decay_history(strategy.id, limit=500)
    trades = trepo.get_trades(strategy.id, limit=500)

    return {
        "baseline": {
            "version": baseline.version,
            "mean_return": baseline.baseline_mean_return,
            "std_return": baseline.baseline_std_return,
            "win_rate": baseline.baseline_win_rate,
            "profit_factor": baseline.baseline_profit_factor,
        }
        if baseline
        else None,
        "latest": DecayDetectorOut.model_validate(states[-1]).model_dump() if states else None,
        "timeline": [DecayDetectorOut.model_validate(s).model_dump() for s in states],
        "trades": [
            {
                "id": t.id,
                "trade_id": t.trade_id,
                "timestamp": t.timestamp.isoformat(),
                "trade_return": t.trade_return,
                "net_pnl": t.net_pnl,
                "slippage": t.slippage,
            }
            for t in trades[-100:]
        ],
    }


@router.get("/strategies/{strategy_id}/alerts")
def get_strategy_alerts(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    items, total = GovernanceRepository(db).list_alerts(strategy_id=strategy.id, limit=200)
    return {"items": [AlertOut.model_validate(a).model_dump() for a in items], "total": total}


@router.post("/strategies/{strategy_id}/train-regime")
def train_strategy_regime(
    strategy_id: str,
    train_fraction: float = Query(default=0.45, ge=0.2, le=0.8),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    pipeline = StrategyMonitoringPipeline(db)
    try:
        mv = pipeline.train_regime_model(strategy, train_fraction=train_fraction, user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"model_version": mv.version, "converged": mv.converged, "state_mapping": mv.state_mapping_json}


@router.post("/strategies/{strategy_id}/evaluate")
def evaluate_strategy_endpoint(
    strategy_id: str,
    force_stale_check: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    pipeline = StrategyMonitoringPipeline(db)
    res = pipeline.evaluate_strategy(strategy, user_id=current_user.id, force_stale_check=force_stale_check)
    return {
        "health": HealthSnapshotOut.model_validate(res["health_snapshot"]).model_dump(),
        "recommended_action": res["policy_decision"].recommended_action,
        "incident_id": res["incident"].id if res["incident"] else None,
        "action_request_id": res["action_request"].id if res["action_request"] else None,
    }


@router.post("/strategies/{strategy_id}/calibrate-decay")
def calibrate_strategy_decay(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = StrategyRepository(db)
    trepo = TelemetryRepository(db)
    strategy = assert_strategy_access(repo.get(strategy_id), current_user)
    trades = trepo.get_trades(strategy.id, limit=5000)
    if len(trades) < 12:
        raise HTTPException(status_code=400, detail="At least 12 trades are required to calibrate decay thresholds.")
    rets = [t.trade_return for t in trades]
    split = max(5, int(len(rets) * 0.4))
    return calibrate_decay_thresholds(rets[:split], rets[split:])


# --- Ingestion Routes ---

@router.post("/ingest/preview")
async def preview_dataset(
    file: UploadFile = File(...),
    dataset_type: Optional[DatasetType] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        report = IngestionService(db).preview_file(content, file.filename or "upload.csv", dataset_type=dataset_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return report.to_dict()


@router.post("/ingest/market/{strategy_id}")
async def ingest_market_data(
    strategy_id: str,
    file: UploadFile = File(...),
    is_synthetic: bool = Form(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    content = await file.read()
    try:
        df = load_dataframe_from_bytes(content, file.filename or "market.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    inserted, report = IngestionService(db).ingest_market_dataframe(
        strategy, df, user_id=current_user.id, is_synthetic=is_synthetic
    )
    if not report.valid:
        raise HTTPException(status_code=400, detail={"message": "Market CSV validation failed", "report": report.to_dict()})
    return {"inserted_bars": inserted, "report": report.to_dict()}


@router.post("/ingest/trades/{strategy_id}")
async def ingest_trade_data(
    strategy_id: str,
    file: UploadFile = File(...),
    is_synthetic: bool = Form(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    content = await file.read()
    try:
        df = load_dataframe_from_bytes(content, file.filename or "trades.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    inserted, report = IngestionService(db).ingest_trades_dataframe(
        strategy, df, user_id=current_user.id, is_synthetic=is_synthetic
    )
    if not report.valid:
        raise HTTPException(status_code=400, detail={"message": "Trade CSV validation failed", "report": report.to_dict()})
    return {"inserted_trades": inserted, "report": report.to_dict()}


@router.post("/ingest/executions/{strategy_id}")
async def ingest_execution_data(
    strategy_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    strategy = assert_strategy_access(StrategyRepository(db).get(strategy_id), current_user)
    content = await file.read()
    try:
        df = load_dataframe_from_bytes(content, file.filename or "executions.csv")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    inserted, report = IngestionService(db).ingest_executions_dataframe(strategy, df, user_id=current_user.id)
    if not report.valid:
        raise HTTPException(status_code=400, detail={"message": "Execution CSV validation failed", "report": report.to_dict()})
    return {"inserted_events": inserted, "report": report.to_dict()}

