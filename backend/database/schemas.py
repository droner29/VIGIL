from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegister(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RiskConfig(BaseModel):
    max_drawdown_pct: float = Field(default=8.0, gt=0.1, le=100.0)
    max_position_exposure: float = Field(default=1.0, gt=0.0, le=10.0)
    cusum_k: float = Field(default=0.5, ge=0.05, le=5.0)
    cusum_threshold: float = Field(default=4.0, ge=0.5, le=30.0)
    ph_delta: float = Field(default=0.002, ge=0.0, le=0.5)
    ph_threshold: float = Field(default=0.03, ge=0.001, le=5.0)
    alert_cooldown_minutes: int = Field(default=30, ge=0, le=1440)
    weight_regime: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_decay: float = Field(default=0.35, ge=0.0, le=1.0)
    weight_volatility: float = Field(default=0.15, ge=0.0, le=1.0)
    weight_drawdown: float = Field(default=0.25, ge=0.0, le=1.0)
    grade_a_min: float = Field(default=85.0, ge=50.0, le=100.0)
    grade_b_min: float = Field(default=70.0, ge=30.0, le=95.0)
    grade_c_min: float = Field(default=50.0, ge=15.0, le=85.0)
    grade_d_min: float = Field(default=30.0, ge=5.0, le=70.0)


class StrategyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    exchange: str = Field(default="NSE", max_length=32)
    instrument: str = Field(default="NIFTY 50", max_length=64)
    strategy_type: Literal["Equity intraday", "Equity swing", "Index futures", "Options", "Derivatives", "Other"] = "Options"
    timeframe: str = Field(default="5m", max_length=16)
    data_provider: str = Field(default="CSV_HISTORICAL", max_length=64)
    monitoring_mode: Literal["PAPER", "SHADOW"] = "PAPER"
    strategy_identifier: str = Field(min_length=2, max_length=64)
    is_synthetic: bool = False
    risk_config: RiskConfig = Field(default_factory=RiskConfig)


class StrategyUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    exchange: Optional[str] = None
    instrument: Optional[str] = None
    strategy_type: Optional[Literal["Equity intraday", "Equity swing", "Index futures", "Options", "Derivatives", "Other"]] = None
    timeframe: Optional[str] = None
    data_provider: Optional[str] = None
    monitoring_mode: Optional[Literal["PAPER", "SHADOW"]] = None
    status: Optional[Literal["ACTIVE", "PAUSED", "STOPPED", "ARCHIVED"]] = None
    risk_config: Optional[RiskConfig] = None


class StrategyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_id: str
    name: str
    description: str
    exchange: str
    instrument: str
    strategy_type: str
    timeframe: str
    data_provider: str
    monitoring_mode: str
    strategy_identifier: str
    status: str
    risk_config_json: Dict[str, Any]
    is_synthetic: bool
    last_heartbeat_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class HealthSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    strategy_id: str
    timestamp: datetime
    regime_risk: float
    decay_risk: float
    volatility_risk: float
    drawdown_risk: float
    weighted_risk: float
    health_score: float
    grade: str
    hard_limit_breached: bool
    hard_limit_reason: Optional[str]
    data_status: str
    model_version: str
    baseline_version: str
    explanation_json: Dict[str, Any]


class RegimePredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    strategy_id: str
    model_version_id: str
    timestamp: datetime
    predicted_regime: str
    prob_stable: float
    prob_transition: float
    prob_high_vol: float
    realized_vol: float
    india_vix: Optional[float]
    benchmark_gmm_regime: Optional[str]
    is_forward_only: bool


class DecayDetectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    strategy_id: str
    timestamp: datetime
    standardized_return: float
    cusum_stat: float
    cusum_threshold: float
    cusum_alert: bool
    ph_running_mean: float
    ph_stat: float
    ph_threshold: float
    ph_alert: bool
    rolling_win_rate: float
    rolling_mean_return: float
    drawdown_pct: float


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    alert_id: str
    strategy_id: str
    incident_id: Optional[str]
    category: str
    severity: str
    detection_source: str
    message: str
    suppressed: bool
    cooldown_until: Optional[datetime]
    acknowledged: bool
    resolved: bool
    timestamp: datetime


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    strategy_id: str
    category: str
    severity: str
    status: str
    title: str
    summary: str
    opened_at: datetime
    acknowledged_at: Optional[datetime]
    resolved_at: Optional[datetime]
    acknowledged_by: Optional[str]
    health_snapshot_id: Optional[str]
    correlation_id: str


class ActionReviewRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class ReplayRequest(BaseModel):
    strategy_id: str
    name: str = Field(default="Historical Replay Run", min_length=2, max_length=160)
    train_ratio: float = Field(default=0.4, ge=0.15, le=0.8)
    train_start: Optional[datetime] = None
    train_end: Optional[datetime] = None
    eval_start: Optional[datetime] = None
    eval_end: Optional[datetime] = None
    slippage_bps: float = Field(default=5.0, ge=0.0, le=200.0)
    transaction_cost_bps: float = Field(default=3.0, ge=0.0, le=200.0)
    size_down_multiplier: float = Field(default=0.5, ge=0.1, le=0.95)
    run_calibration: bool = False


class SystemSettingsUpdate(BaseModel):
    default_weights: Optional[Dict[str, float]] = None
    grade_boundaries: Optional[Dict[str, float]] = None
    alert_cooldown_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    stale_feed_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    ai_explanations_enabled: Optional[bool] = None
    notification_preferences: Optional[Dict[str, Any]] = None
    model_defaults: Optional[Dict[str, Any]] = None
    data_provider_config: Optional[Dict[str, Any]] = None

