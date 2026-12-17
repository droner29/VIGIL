from dataclasses import dataclass
from typing import Dict, List

import numpy as np


@dataclass
class CusumStepResult:
    standardized_return: float
    cusum_stat: float
    threshold: float
    alert: bool


class NegativeCusumDetector:
    """
    One-sided negative-shift CUSUM detector on standardized trade returns:
      z_t = (r_t - baseline_mean) / baseline_std
      S_t = max(0, S_{t-1} - z_t - k)
    Detects sustained negative strategy return drift.
    """

    def __init__(
        self,
        baseline_mean: float,
        baseline_std: float,
        k: float = 0.5,
        threshold: float = 4.0,
        initial_stat: float = 0.0,
    ):
        self.baseline_mean = float(baseline_mean)
        self.baseline_std = float(max(baseline_std, 1e-6))
        self.k = float(k)
        self.threshold = float(threshold)
        self.stat = float(max(0.0, initial_stat))

    def update(self, trade_return: float) -> CusumStepResult:
        z_t = (float(trade_return) - self.baseline_mean) / self.baseline_std
        self.stat = max(0.0, self.stat - z_t - self.k)
        return CusumStepResult(
            standardized_return=float(z_t),
            cusum_stat=float(self.stat),
            threshold=self.threshold,
            alert=bool(self.stat >= self.threshold),
        )

    def run_sequence(self, returns: List[float]) -> List[CusumStepResult]:
        return [self.update(r) for r in returns]

    def state_dict(self) -> Dict[str, float]:
        return {
            "baseline_mean": self.baseline_mean,
            "baseline_std": self.baseline_std,
            "k": self.k,
            "threshold": self.threshold,
            "stat": self.stat,
        }

