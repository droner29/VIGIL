from dataclasses import dataclass
from typing import Any, Dict, List, Optional


GRADE_LABELS = {
    "A": "Intact",
    "B": "Stable",
    "C": "Drift",
    "D": "Weak",
    "E": "Dead",
}


@dataclass
class HealthEvaluation:
    regime_risk: float
    decay_risk: float
    volatility_risk: float
    drawdown_risk: float
    weighted_risk: float
    health_score: float
    grade: str
    grade_label: str
    hard_limit_breached: bool
    hard_limit_reason: Optional[str]
    data_status: str
    explanation: Dict[str, Any]


def clamp(val: float, low: float = 0.0, high: float = 100.0) -> float:
    return float(max(low, min(high, val)))


def classify_grade(health_score: float, risk_config: Dict[str, Any]) -> str:
    a_min = float(risk_config.get("grade_a_min", 85.0))
    b_min = float(risk_config.get("grade_b_min", 70.0))
    c_min = float(risk_config.get("grade_c_min", 50.0))
    d_min = float(risk_config.get("grade_d_min", 30.0))

    if health_score >= a_min:
        return "A"
    if health_score >= b_min:
        return "B"
    if health_score >= c_min:
        return "C"
    if health_score >= d_min:
        return "D"
    return "E"


def compute_strategy_health(
    risk_config: Dict[str, Any],
    prob_transition: Optional[float],
    prob_high_vol: Optional[float],
    cusum_stat: Optional[float],
    cusum_threshold: float,
    ph_stat: Optional[float],
    ph_threshold: float,
    rolling_win_rate: Optional[float],
    baseline_win_rate: Optional[float],
    realized_vol: Optional[float],
    india_vix: Optional[float],
    drawdown_pct: Optional[float],
    loss_streak: int = 0,
    exposure_ratio: float = 1.0,
    data_status: str = "OK",
) -> HealthEvaluation:
    """
    Deterministic Strategy Health Engine (S07).
    - Every risk component is normalized in [0, 100].
    - Missing inputs receive explicit non-zero uncertainty risk (never silently 0).
    - Stale or unavailable feeds cap health so monitoring failures cannot appear healthy.
    - Hard risk-limit breaches force Grade E regardless of weighted score.
    """
    factors: List[str] = []

    # 1. Regime Risk (R)
    if prob_high_vol is None or prob_transition is None:
        regime_risk = 55.0
        factors.append("Regime model probabilities missing; assigned 55.0 uncertainty regime risk.")
    else:
        regime_risk = clamp(100.0 * float(prob_high_vol) + 45.0 * float(prob_transition))
        if prob_high_vol >= 0.5:
            factors.append(f"High-volatility regime probability elevated ({prob_high_vol:.1%}).")

    # 2. Decay Risk (D)
    if cusum_stat is None or ph_stat is None:
        decay_risk = 50.0
        factors.append("Decay detector statistics unavailable; assigned 50.0 uncertainty decay risk.")
    else:
        cusum_ratio = float(cusum_stat) / max(float(cusum_threshold), 1e-6)
        ph_ratio = float(ph_stat) / max(float(ph_threshold), 1e-6)
        detector_component = max(cusum_ratio, ph_ratio) * 65.0
        if cusum_ratio >= 1.0 and ph_ratio >= 1.0:
            detector_component = max(detector_component, 85.0)

        win_drop = 0.0
        if rolling_win_rate is not None and baseline_win_rate is not None and baseline_win_rate > 0:
            win_drop = max(0.0, (baseline_win_rate - rolling_win_rate) / baseline_win_rate) * 60.0
        decay_risk = clamp(detector_component + 0.4 * win_drop)
        if cusum_ratio >= 1.0:
            factors.append(f"CUSUM statistic ({cusum_stat:.2f}) exceeded threshold ({cusum_threshold:.2f}).")
        if ph_ratio >= 1.0:
            factors.append(f"Page-Hinkley statistic ({ph_stat:.4f}) exceeded threshold ({ph_threshold:.4f}).")

    # 3. Volatility Risk (V)
    if realized_vol is None and india_vix is None:
        volatility_risk = 50.0
        factors.append("Volatility observations missing; assigned 50.0 uncertainty volatility risk.")
    else:
        rv_score = clamp(((float(realized_vol) - 0.12) / 0.35) * 100.0) if realized_vol is not None else 45.0
        vix_score = clamp(((float(india_vix) - 13.0) / 18.0) * 100.0) if india_vix is not None else rv_score
        volatility_risk = clamp(0.6 * rv_score + 0.4 * vix_score)
        if volatility_risk >= 65.0:
            factors.append(f"Market volatility elevated (V={volatility_risk:.1f}).")

    # 4. Drawdown Risk (L)
    max_dd_limit = float(risk_config.get("max_drawdown_pct", 8.0))
    max_exposure_limit = float(risk_config.get("max_position_exposure", 1.0))

    if drawdown_pct is None:
        drawdown_risk = 50.0
        dd_val = 0.0
        factors.append("Drawdown telemetry missing; assigned 50.0 uncertainty drawdown risk.")
    else:
        dd_val = float(drawdown_pct)
        dd_ratio = dd_val / max(max_dd_limit, 1e-6)
        streak_penalty = min(25.0, loss_streak * 4.5)
        drawdown_risk = clamp(dd_ratio * 85.0 + streak_penalty)
        if dd_val >= max_dd_limit * 0.7:
            factors.append(f"Drawdown ({dd_val:.2f}%) approaching hard limit ({max_dd_limit:.2f}%).")

    # Weights
    w_r = float(risk_config.get("weight_regime", 0.25))
    w_d = float(risk_config.get("weight_decay", 0.35))
    w_v = float(risk_config.get("weight_volatility", 0.15))
    w_l = float(risk_config.get("weight_drawdown", 0.25))
    w_sum = max(w_r + w_d + w_v + w_l, 1e-6)
    w_r, w_d, w_v, w_l = w_r / w_sum, w_d / w_sum, w_v / w_sum, w_l / w_sum

    weighted_risk = clamp(w_r * regime_risk + w_d * decay_risk + w_v * volatility_risk + w_l * drawdown_risk)
    health_score = clamp(100.0 - weighted_risk)

    # Stale / unavailable data must degrade health explicitly
    if data_status == "DATA_UNAVAILABLE":
        health_score = min(health_score, 35.0)
        weighted_risk = clamp(100.0 - health_score)
        factors.append("Data feed UNAVAILABLE: health capped at 35.0.")
    elif data_status == "DATA_STALE":
        health_score = min(health_score, 55.0)
        weighted_risk = clamp(100.0 - health_score)
        factors.append("Data feed STALE: health capped at 55.0.")

    # Hard risk-limit overrides
    hard_limit_breached = False
    hard_limit_reason: Optional[str] = None
    if drawdown_pct is not None and dd_val >= max_dd_limit:
        hard_limit_breached = True
        hard_limit_reason = f"Hard drawdown limit breached: {dd_val:.2f}% >= {max_dd_limit:.2f}%"
        health_score = min(health_score, 15.0)
        weighted_risk = clamp(100.0 - health_score)
        grade = "E"
        factors.insert(0, hard_limit_reason)
    elif exposure_ratio > max_exposure_limit * 1.0001:
        hard_limit_breached = True
        hard_limit_reason = (
            f"Hard position exposure limit breached: {exposure_ratio:.2f}x > {max_exposure_limit:.2f}x"
        )
        health_score = min(health_score, 20.0)
        weighted_risk = clamp(100.0 - health_score)
        grade = "E"
        factors.insert(0, hard_limit_reason)
    else:
        grade = classify_grade(health_score, risk_config)

    return HealthEvaluation(
        regime_risk=round(regime_risk, 2),
        decay_risk=round(decay_risk, 2),
        volatility_risk=round(volatility_risk, 2),
        drawdown_risk=round(drawdown_risk, 2),
        weighted_risk=round(weighted_risk, 2),
        health_score=round(health_score, 2),
        grade=grade,
        grade_label=GRADE_LABELS[grade],
        hard_limit_breached=hard_limit_breached,
        hard_limit_reason=hard_limit_reason,
        data_status=data_status,
        explanation={
            "weights": {"R": round(w_r, 3), "D": round(w_d, 3), "V": round(w_v, 3), "L": round(w_l, 3)},
            "factors": factors or ["All risk indicators within nominal baseline thresholds."],
        },
    )

