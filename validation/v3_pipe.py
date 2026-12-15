"""Importable v3 model pipeline (imputer for the vital signs + XGBoost). Kept in its own module so that the saved
v3_pipeline.joblib can be loaded by any script (2026-11-27 fix: it used to be defined in __main__ and could not be reloaded)."""
import numpy as np, xgboost as xgb
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer

class Pipe:
    """Imputer (fitted on the training data, vitals columns only) + XGBoost. Complaint one-hot columns are never imputed."""
    def __init__(self, cfg, seed, fixed, class_w, n_vitals, callbacks=None):
        self.cfg, self.seed, self.fixed, self.class_w, self.n_vit, self.cb = cfg, seed, dict(fixed), np.asarray(class_w), n_vitals, callbacks
    def _imp(self, X):
        Z = np.array(X, dtype=float, copy=True); Z[:, :self.n_vit] = self.imp.transform(Z[:, :self.n_vit]); return Z
    def fit(self, X, y):
        self.imp = IterativeImputer(max_iter=10, random_state=self.seed).fit(np.asarray(X, float)[:, :self.n_vit])
        self.m = xgb.XGBClassifier(**self.cfg, **self.fixed, random_state=self.seed, callbacks=self.cb).fit(self._imp(X), y, sample_weight=self.class_w[y])
        return self
    def proba(self, X): return self.m.predict_proba(self._imp(X))
    def imputed(self, X): return self._imp(X)
