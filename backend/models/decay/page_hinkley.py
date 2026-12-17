from dataclasses import dataclass
from typing import Dict, List


@dataclass
class PageHinkleyStepResult:
    running_mean: float
    ph_stat: float
    delta: float
    threshold: float
    alert: bool


class NegativePageHinkleyDetector:
    """
    Persistent one-sided negative-shift Page-Hinkley detector.
    Tracks running mean and cumulative negative shift deviation without resetting on every event.

    At step t:
      running_mean_t = running_mean_{t-1} + (r_t - running_mean_{t-1}) / count
      cumulative_t   = cumulative_{t-1} + (running_mean_t - r_t - delta)
      min_cum_t      = min(min_cum_{t-1}, cumulative_t)
      PH_t           = cumulative_t - min_cum_t
    """

    def __init__(
        self,
        delta: float = 0.002,
        threshold: float = 0.03,
        running_mean: float = 0.0,
        cumulative_sum: float = 0.0,
        min_cumulative: float = 0.0,
        count: int = 0,
    ):
        self.delta = float(delta)
        self.threshold = float(threshold)
        self.running_mean = float(running_mean)
        self.cumulative_sum = float(cumulative_sum)
        self.min_cumulative = float(min_cumulative)
        self.count = int(count)

    def update(self, trade_return: float) -> PageHinkleyStepResult:
        r = float(trade_return)
        self.count += 1
        if self.count == 1:
            self.running_mean = r
        else:
            self.running_mean = self.running_mean + (r - self.running_mean) / self.count

        self.cumulative_sum = self.cumulative_sum + (self.running_mean - r - self.delta)
        self.min_cumulative = min(self.min_cumulative, self.cumulative_sum)
        ph_stat = max(0.0, self.cumulative_sum - self.min_cumulative)

        return PageHinkleyStepResult(
            running_mean=float(self.running_mean),
            ph_stat=float(ph_stat),
            delta=self.delta,
            threshold=self.threshold,
            alert=bool(ph_stat >= self.threshold),
        )

    def run_sequence(self, returns: List[float]) -> List[PageHinkleyStepResult]:
        return [self.update(r) for r in returns]

    def state_dict(self) -> Dict[str, float]:
        return {
            "delta": self.delta,
            "threshold": self.threshold,
            "running_mean": self.running_mean,
            "cumulative_sum": self.cumulative_sum,
            "min_cumulative": self.min_cumulative,
            "count": self.count,
        }

