from dataclasses import dataclass, field
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM
from scipy.special import logsumexp
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

from backend.features.engineering import HMM_FEATURE_COLUMNS


REGIME_LABELS = ("STABLE", "TRANSITION", "HIGH_VOLATILITY")


@dataclass
class RegimeTrainResult:
    model_version: str
    artifact_path: str
    scaler_path: str
    state_mapping: Dict[int, str]
    converged: bool
    n_iter: int
    log_likelihood: float
    state_occupancy: Dict[str, float]
    gmm_artifact_path: str
    gmm_state_mapping: Dict[int, str]
    gmm_log_likelihood: float
    dataset_hash: str = ""
    evaluation_metrics: Dict[str, Any] = field(default_factory=dict)


class RegimeRadarModel:
    """
    3-State Gaussian HMM Regime Radar with diagonal covariance, training-only StandardScaler,
    volatility-ranked state labeling, forward-only causal filtering, and GMM benchmark comparison.
    """

    def __init__(
        self,
        n_states: int = 3,
        n_iter: int = 150,
        random_state: int = 42,
    ):
        self.n_states = n_states
        self.n_iter = n_iter
        self.random_state = random_state
        self.scaler = StandardScaler()
        self.hmm = GaussianHMM(
            n_components=n_states,
            covariance_type="diag",
            n_iter=n_iter,
            random_state=random_state,
            tol=1e-4,
            min_covar=1e-3,
            transmat_prior=1.05,
        )
        self.gmm = GaussianMixture(
            n_components=n_states,
            covariance_type="diag",
            max_iter=n_iter,
            random_state=random_state,
        )
        self.state_mapping: Dict[int, str] = {}
        self.gmm_state_mapping: Dict[int, str] = {}
        self.is_fitted: bool = False

    def fit(
        self,
        features_df: pd.DataFrame,
        models_dir: Path,
        strategy_id: str,
        version: str,
    ) -> RegimeTrainResult:
        if len(features_df) < 15:
            raise ValueError("At least 15 feature rows are required to fit the 3-state Gaussian HMM.")

        X_raw = features_df[HMM_FEATURE_COLUMNS].astype(float).fillna(0.0).to_numpy()
        # Fit scaler exclusively on chronological training data
        X_scaled = self.scaler.fit_transform(X_raw)
        # Add tiny jitter to avoid degenerate zero-variance columns
        rng = np.random.default_rng(self.random_state)
        X_fit = X_scaled + rng.normal(0.0, 1e-6, size=X_scaled.shape)

        self.hmm.fit(X_fit)
        # Ensure stochastic transition matrix rows never collapse to 0 sum
        row_sums = self.hmm.transmat_.sum(axis=1, keepdims=True)
        for i in range(self.n_states):
            if row_sums[i, 0] <= 0.0 or not np.isfinite(row_sums[i, 0]):
                self.hmm.transmat_[i, :] = 1.0 / self.n_states
            else:
                self.hmm.transmat_[i, :] = self.hmm.transmat_[i, :] / row_sums[i, 0]
        if self.hmm.startprob_.sum() <= 0.0 or not np.isfinite(self.hmm.startprob_.sum()):
            self.hmm.startprob_ = np.full(self.n_states, 1.0 / self.n_states)
        else:
            self.hmm.startprob_ = self.hmm.startprob_ / self.hmm.startprob_.sum()

        self.gmm.fit(X_fit)
        self.is_fitted = True

        # Rank latent states strictly by training-period realized_vol (col index 1) and abs_return (col index 2)
        hmm_states_train = self.hmm.predict(X_fit)
        self.state_mapping = self._rank_states_by_volatility(X_raw, hmm_states_train)

        gmm_states_train = self.gmm.predict(X_fit)
        self.gmm_state_mapping = self._rank_states_by_volatility(X_raw, gmm_states_train)

        # State occupancy + evaluation metrics (distributional separation & transition frequency)
        occupancy: Dict[str, float] = {lbl: 0.0 for lbl in REGIME_LABELS}
        for s_idx, label in self.state_mapping.items():
            occupancy[label] = float(np.mean(hmm_states_train == s_idx))

        mapped_seq = [self.state_mapping.get(int(s), "TRANSITION") for s in hmm_states_train]
        transitions = sum(1 for i in range(1, len(mapped_seq)) if mapped_seq[i] != mapped_seq[i - 1])
        transition_freq = float(transitions / max(1, len(mapped_seq) - 1))
        vols_by_label = {lbl: [] for lbl in REGIME_LABELS}
        for i, lbl in enumerate(mapped_seq):
            vols_by_label[lbl].append(float(X_raw[i, 1]))
        stable_vol = float(np.mean(vols_by_label["STABLE"])) if vols_by_label["STABLE"] else 0.0
        high_vol = float(np.mean(vols_by_label["HIGH_VOLATILITY"])) if vols_by_label["HIGH_VOLATILITY"] else 0.0
        sep_ratio = float(high_vol / max(stable_vol, 1e-6)) if high_vol > 0 else 1.0
        dataset_hash = hashlib.sha256(np.round(X_raw, 8).tobytes()).hexdigest()[:16]
        eval_metrics = {
            "dataset_hash": dataset_hash,
            "transition_frequency": round(transition_freq, 4),
            "vol_separation_ratio": round(sep_ratio, 3),
            "stable_mean_vol": round(stable_vol, 4),
            "high_vol_mean_vol": round(high_vol, 4),
        }

        models_dir.mkdir(parents=True, exist_ok=True)
        hmm_path = models_dir / f"{strategy_id}_hmm_{version}.joblib"
        scaler_path = models_dir / f"{strategy_id}_scaler_{version}.joblib"
        gmm_path = models_dir / f"{strategy_id}_gmm_{version}.joblib"

        joblib.dump(
            {"hmm": self.hmm, "state_mapping": self.state_mapping, "feature_columns": HMM_FEATURE_COLUMNS},
            hmm_path,
        )
        joblib.dump(self.scaler, scaler_path)
        joblib.dump(
            {"gmm": self.gmm, "state_mapping": self.gmm_state_mapping, "feature_columns": HMM_FEATURE_COLUMNS},
            gmm_path,
        )

        converged = bool(getattr(self.hmm.monitor_, "converged", True))
        n_iter_actual = int(getattr(self.hmm.monitor_, "iter", self.n_iter))
        ll = float(self.hmm.score(X_fit))
        gmm_ll = float(self.gmm.score(X_fit) * len(X_fit))

        return RegimeTrainResult(
            model_version=version,
            artifact_path=str(hmm_path),
            scaler_path=str(scaler_path),
            state_mapping=self.state_mapping,
            converged=converged,
            n_iter=n_iter_actual,
            log_likelihood=ll,
            state_occupancy=occupancy,
            gmm_artifact_path=str(gmm_path),
            gmm_state_mapping=self.gmm_state_mapping,
            gmm_log_likelihood=gmm_ll,
            dataset_hash=dataset_hash,
            evaluation_metrics=eval_metrics,
        )

    @classmethod
    def load(cls, hmm_path: str | Path, scaler_path: str | Path, gmm_path: Optional[str | Path] = None) -> "RegimeRadarModel":
        hmm_bundle = joblib.load(hmm_path)
        scaler = joblib.load(scaler_path)
        inst = cls()
        inst.hmm = hmm_bundle["hmm"]
        inst.state_mapping = {int(k): v for k, v in hmm_bundle["state_mapping"].items()}
        inst.scaler = scaler
        if gmm_path and Path(gmm_path).exists():
            gmm_bundle = joblib.load(gmm_path)
            inst.gmm = gmm_bundle["gmm"]
            inst.gmm_state_mapping = {int(k): v for k, v in gmm_bundle["state_mapping"].items()}
        inst.is_fitted = True
        return inst

    def _rank_states_by_volatility(self, X_raw: np.ndarray, state_seq: np.ndarray) -> Dict[int, str]:
        """
        Deterministically rank states by training-period realized_vol mean (idx 1),
        tie-breaking on abs_return mean (idx 2).
        """
        scores: List[Tuple[float, float, int]] = []
        for s in range(self.n_states):
            mask = state_seq == s
            if np.any(mask):
                vol_mean = float(np.mean(X_raw[mask, 1]))
                abs_mean = float(np.mean(X_raw[mask, 2]))
            else:
                # Fallback to model's unscaled emission mean on realized_vol feature
                unscaled_means = self.scaler.inverse_transform(self.hmm.means_)
                vol_mean = float(unscaled_means[s, 1]) if s < len(unscaled_means) else float(s)
                abs_mean = float(unscaled_means[s, 2]) if s < len(unscaled_means) else 0.0
            scores.append((vol_mean, abs_mean, s))
        scores.sort(key=lambda item: (item[0], item[1], item[2]))
        return {state_idx: REGIME_LABELS[rank] for rank, (_, _, state_idx) in enumerate(scores)}

    def forward_filter_probabilities(self, features_df: pd.DataFrame) -> pd.DataFrame:
        """
        Strictly causal forward filtering: computes P(q_t = i | O_1..O_t) for every t.
        NEVER uses backward smoothing so future observations cannot affect earlier regime probabilities.
        """
        if not self.is_fitted:
            raise RuntimeError("RegimeRadarModel must be fitted or loaded before inference.")

        raw_frame = features_df[HMM_FEATURE_COLUMNS].astype(float)
        missing_mask = raw_frame.isna().any(axis=1).to_numpy()
        X_raw = raw_frame.fillna(0.0).to_numpy()
        X_scaled = self.scaler.transform(X_raw)

        # Compute log emission likelihoods: shape (T, K)
        log_frameprob = self.hmm._compute_log_likelihood(X_scaled)
        log_startprob = np.log(np.maximum(self.hmm.startprob_, 1e-12))
        log_transmat = np.log(np.maximum(self.hmm.transmat_, 1e-12))

        T, K = log_frameprob.shape
        log_alpha = np.zeros((T, K), dtype=float)
        posteriors = np.zeros((T, K), dtype=float)

        log_alpha[0] = log_startprob + log_frameprob[0]
        posteriors[0] = np.exp(log_alpha[0] - logsumexp(log_alpha[0]))

        for t in range(1, T):
            for j in range(K):
                log_alpha[t, j] = logsumexp(log_alpha[t - 1] + log_transmat[:, j]) + log_frameprob[t, j]
            posteriors[t] = np.exp(log_alpha[t] - logsumexp(log_alpha[t]))

        # Map columns from raw HMM state indices to semantic labels
        label_to_state = {lbl: s_idx for s_idx, lbl in self.state_mapping.items()}
        prob_stable = posteriors[:, label_to_state.get("STABLE", 0)]
        prob_trans = posteriors[:, label_to_state.get("TRANSITION", 1)]
        prob_high = posteriors[:, label_to_state.get("HIGH_VOLATILITY", 2)]

        # Normalize to guarantee sum = 1.0
        total = np.maximum(prob_stable + prob_trans + prob_high, 1e-12)
        prob_stable = prob_stable / total
        prob_trans = prob_trans / total
        prob_high = prob_high / total

        probs_matrix = np.column_stack([prob_stable, prob_trans, prob_high])
        pred_indices = np.argmax(probs_matrix, axis=1)
        pred_labels = [REGIME_LABELS[i] for i in pred_indices]

        # GMM benchmark prediction (per-observation only, no temporal sequence)
        gmm_raw_preds = self.gmm.predict(X_scaled)
        gmm_labels = [self.gmm_state_mapping.get(int(s), "TRANSITION") for s in gmm_raw_preds]

        # Simple chronological volatility-threshold baseline for comparison
        vol_vals = features_df["realized_vol"].astype(float).fillna(0.0).to_numpy()
        p40 = float(np.percentile(vol_vals, 40)) if len(vol_vals) else 0.15
        p80 = float(np.percentile(vol_vals, 80)) if len(vol_vals) else 0.30
        vol_baseline = [
            "HIGH_VOLATILITY" if v >= p80 else ("TRANSITION" if v >= p40 else "STABLE")
            for v in vol_vals
        ]
        confidence_col = [
            "LOW_CONFIDENCE" if (missing_mask[i] or float(np.max(probs_matrix[i])) < 0.55) else "HIGH"
            for i in range(T)
        ]

        return pd.DataFrame(
            {
                "timestamp": features_df["timestamp"].values,
                "predicted_regime": pred_labels,
                "prob_stable": prob_stable,
                "prob_transition": prob_trans,
                "prob_high_vol": prob_high,
                "realized_vol": features_df["realized_vol"].values,
                "benchmark_gmm_regime": gmm_labels,
                "baseline_vol_regime": vol_baseline,
                "inference_confidence": confidence_col,
            }
        )

