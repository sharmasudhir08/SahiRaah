"""Frozen v3 model interface (one contract for every external use: locked test, KTAS, TITCO, Paper-2 simulation, app).

`proba(df)` takes raw, un-imputed inputs. The development-data imputer inside fills missing vitals (deployment-like), the
seed models are averaged, and for binary outcomes the optional isotonic recalibrator (fitted on development
out-of-fold predictions) is applied. For the 4-level severity model, `proba_matrix(df)` returns P(low, medium, high, critical).
"""
import numpy as np


class FinalModel:
    def __init__(self, algo, feats, num, imputer, models, calibrator=None, meta=None, n_classes=2):
        self.algo, self.feats, self.num = algo, list(feats), list(num)
        self.imputer, self.models, self.calibrator, self.meta = imputer, list(models), calibrator, dict(meta or {})
        self.n_classes = n_classes

    def design(self, df):
        """Raw feature matrix in the model's column order; absent columns (e.g. temperature in TITCO) become NaN."""
        return np.column_stack([df[c].astype(float).values if c in df else np.full(len(df), np.nan) for c in self.feats])

    def impute(self, X):
        k = len(self.num); Z = np.array(X, float, copy=True)
        if k and self.imputer is not None: Z[:, :k] = self.imputer.transform(Z[:, :k])   # D-77: the call-time model has no imputed inputs
        return Z

    def proba_matrix(self, df):
        Z = self.impute(self.design(df)); return np.mean([m.predict_proba(Z) for m in self.models], axis=0)

    def proba_raw(self, df):
        P = self.proba_matrix(df); return P[:, 1] if self.n_classes == 2 else P

    def proba(self, df):
        p = self.proba_raw(df)
        if self.n_classes == 2 and self.calibrator is not None: return np.clip(self.calibrator.predict(p), 0, 1)
        return p
