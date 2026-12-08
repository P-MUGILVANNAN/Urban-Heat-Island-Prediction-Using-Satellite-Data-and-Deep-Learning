from pathlib import Path
from typing import Any, Dict, Optional

import joblib
import numpy as np
from sklearn.ensemble import RandomForestRegressor


class RandomForestLSTModel:
    """Pixel-wise Random Forest regression baseline for spatial LST estimation."""

    def __init__(self, n_estimators: int = 100, max_depth: int = 16, random_state: int = 42):
        self.model = RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=max_depth,
            random_state=random_state,
            n_jobs=-1,
        )
        self.is_fitted = False

    def fit(self, X_flat: np.ndarray, y_flat: np.ndarray, max_samples: int = 80000, seed: int = 42) -> None:
        if len(y_flat) > max_samples:
            rng = np.random.default_rng(seed)
            idx = rng.choice(len(y_flat), size=max_samples, replace=False)
            X_flat = X_flat[idx]
            y_flat = y_flat[idx]
        self.model.fit(X_flat, y_flat)
        self.is_fitted = True

    def predict(self, X_flat: np.ndarray) -> np.ndarray:
        if not self.is_fitted:
            raise RuntimeError("Baseline RandomForest model is not fitted.")
        return self.model.predict(X_flat).astype(np.float32)

    def predict_raster(self, X_tensor: np.ndarray) -> np.ndarray:
        """Predict (H, W) LST raster from (C, H, W) normalized feature tensor."""
        c, h, w = X_tensor.shape
        X_flat = np.transpose(X_tensor, (1, 2, 0)).reshape(-1, c)
        preds = self.predict(X_flat)
        return preds.reshape(h, w)

    def feature_importances(self) -> Dict[str, float]:
        names = ["ndvi", "ndbi", "ndwi", "sr_red", "air_temp_c", "relative_humidity_pct"]
        if not self.is_fitted:
            return {}
        return {name: round(float(imp), 4) for name, imp in zip(names, self.model.feature_importances_)}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.model, "is_fitted": self.is_fitted}, path)

    @classmethod
    def load(cls, path: Path) -> "RandomForestLSTModel":
        payload = joblib.load(path)
        obj = cls()
        obj.model = payload["model"]
        obj.is_fitted = payload["is_fitted"]
        return obj
