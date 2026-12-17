from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np

from backend.models.decay.cusum import NegativeCusumDetector
from backend.models.decay.page_hinkley import NegativePageHinkleyDetector


@dataclass
class CalibrationPoint:
    cusum_k: float
    cusum_threshold: float
    ph_delta: float
    ph_threshold: float
    false_alarm_rate: float
    detection_delay: Optional[int]
    detected: bool
    precision: float
    recall: float
    score: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cusum_k": self.cusum_k,
            "cusum_threshold": self.cusum_threshold,
            "ph_delta": self.ph_delta,
            "ph_threshold": self.ph_threshold,
            "false_alarm_rate": round(self.false_alarm_rate, 4),
            "detection_delay": self.detection_delay,
            "detected": self.detected,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "score": round(self.score, 4),
        }


def calibrate_decay_thresholds(
    train_returns: List[float],
    eval_returns: List[float],
    known_decay_start_idx: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Calibrate CUSUM and Page-Hinkley thresholds via chronological sensitivity sweep.
    Measures false-alarm rate on the baseline regime and detection delay on the evaluation window.
    Distinguishes fixed hyperparameters (k, delta) from calibrated thresholds (h_cusum, h_ph).
    """
    if len(train_returns) < 5 or len(eval_returns) < 5:
        raise ValueError("Need at least 5 train and 5 eval returns for calibration.")

    mu0 = float(np.mean(train_returns))
    sigma0 = float(max(np.std(train_returns, ddof=1), 1e-4))

    decay_idx = known_decay_start_idx if known_decay_start_idx is not None else max(1, len(eval_returns) // 3)
    k_grid = [0.25, 0.5, 0.75]
    h_cusum_grid = [2.5, 3.5, 4.0, 5.0, 6.0]
    delta_grid = [0.001, 0.002]
    h_ph_grid = [0.015, 0.03, 0.05]

    candidates: List[CalibrationPoint] = []
    for k in k_grid:
        for h_c in h_cusum_grid:
            for d in delta_grid:
                for h_p in h_ph_grid:
                    cusum = NegativeCusumDetector(mu0, sigma0, k=k, threshold=h_c)
                    ph = NegativePageHinkleyDetector(delta=d, threshold=h_p)

                    # Measure false alarms during clean training period
                    train_alerts = 0
                    for r in train_returns:
                        c_res = cusum.update(r)
                        p_res = ph.update(r)
                        if c_res.alert or p_res.alert:
                            train_alerts += 1
                    far = train_alerts / len(train_returns)

                    # Reset detector statistics after baseline calibration window
                    cusum_eval = NegativeCusumDetector(mu0, sigma0, k=k, threshold=h_c)
                    ph_eval = NegativePageHinkleyDetector(delta=d, threshold=h_p, running_mean=mu0)

                    first_detect: Optional[int] = None
                    pre_decay_fa = 0
                    tp = 0
                    fp = 0
                    post_count = max(1, len(eval_returns) - decay_idx)
                    for idx, r in enumerate(eval_returns):
                        c_res = cusum_eval.update(r)
                        p_res = ph_eval.update(r)
                        triggered = c_res.alert or p_res.alert
                        if idx < decay_idx and triggered:
                            pre_decay_fa += 1
                            fp += 1
                        elif idx >= decay_idx and triggered:
                            tp += 1
                            if first_detect is None:
                                first_detect = idx - decay_idx

                    total_far = 0.5 * far + 0.5 * (pre_decay_fa / max(decay_idx, 1))
                    delay = first_detect
                    detected = delay is not None
                    prec = float(tp / max(1, tp + fp)) if (tp + fp) > 0 else 0.0
                    rec = float(tp / post_count) if post_count > 0 else 0.0
                    # Lower score is better: balance low false alarms + fast detection
                    penalty_delay = float(delay) if delay is not None else float(len(eval_returns) * 2)
                    score = total_far * 100.0 + penalty_delay * 0.5 - rec * 10.0
                    candidates.append(
                        CalibrationPoint(
                            cusum_k=k,
                            cusum_threshold=h_c,
                            ph_delta=d,
                            ph_threshold=h_p,
                            false_alarm_rate=total_far,
                            detection_delay=delay,
                            detected=detected,
                            precision=prec,
                            recall=rec,
                            score=score,
                        )
                    )

    candidates.sort(key=lambda c: c.score)
    best = candidates[0]
    # Simple 5-trade rolling negative mean baseline for comparison
    base_tp = 0
    base_fp = 0
    for idx in range(len(eval_returns)):
        win = eval_returns[max(0, idx - 4) : idx + 1]
        if len(win) >= 3 and (sum(win) / len(win)) < (mu0 - 0.75 * sigma0):
            if idx < decay_idx:
                base_fp += 1
            else:
                base_tp += 1
    return {
        "recommended": best.to_dict(),
        "baseline_mean": round(mu0, 6),
        "baseline_std": round(sigma0, 6),
        "baseline_detector": {
            "name": "5-Trade Rolling Mean (-0.75 sigma)",
            "false_alarm_rate": round(base_fp / max(1, decay_idx), 4),
            "recall": round(base_tp / max(1, len(eval_returns) - decay_idx), 4),
        },
        "sensitivity_grid": [c.to_dict() for c in candidates[:12]],
    }

