import json
import time
from pathlib import Path

import joblib

from app.anomaly_detection import rule_predict
from app.feature_extraction import extract_features, vector


class ModelStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.bundle = None
        self.error = None
        self.load()

    def load(self) -> None:
        self.bundle = None
        self.error = None
        if not self.path.is_file():
            self.error = "MODEL_UNAVAILABLE"
            return
        try:
            bundle = joblib.load(self.path)
            if "model" not in bundle or bundle.get("trained_on") != "synthetic":
                self.error = "MODEL_UNAVAILABLE"
                return
            self.bundle = bundle
        except Exception:
            self.error = "MODEL_UNAVAILABLE"

    def describe(self) -> dict:
        if self.bundle is None:
            return {
                "models": [],
                "ready": False,
                "detail": "MODEL_UNAVAILABLE",
                "evaluation_scope": None,
                "disclaimer": "No validated model is loaded. Synthetic training is not real-world accuracy.",
            }
        metrics = self.bundle.get("metrics") or {}
        return {
            "models": [
                {
                    "model_name": self.bundle.get("model_name", "dispense_fault_rf"),
                    "model_version": self.bundle.get("model_version", "1.0.0"),
                    "trained_on": "synthetic",
                    "metrics": metrics,
                }
            ],
            "ready": True,
            "detail": None,
            "evaluation_scope": "synthetic_holdout",
            "disclaimer": "Metrics were computed on synthetic data and are not real-world accuracy.",
        }

    def predict(self, raw: dict, fallback: str | None = None) -> dict:
        features = extract_features(raw)
        if self.bundle is None:
            if fallback == "rules":
                label, confidence = rule_predict(raw)
                return _result(raw, label, confidence, "rule_based_detector", "rules", 0.0, "rule", features)
            return _result(raw, "MODEL_UNAVAILABLE", 0.0, "dispense_fault_rf", "0", 0.0, "unavailable", features)
        started = time.perf_counter()
        model = self.bundle["model"]
        probabilities = model.predict_proba([vector(features)])[0]
        index = int(probabilities.argmax())
        label = str(model.classes_[index])
        latency = (time.perf_counter() - started) * 1000
        return _result(
            raw,
            label,
            float(probabilities[index]),
            self.bundle.get("model_name", "dispense_fault_rf"),
            self.bundle.get("model_version", "1.0.0"),
            latency,
            "model",
            features,
        )


def _result(raw, prediction, confidence, name, version, latency, source, features) -> dict:
    return {
        "transaction_id": raw.get("transaction_id"),
        "prediction": prediction,
        "confidence": round(confidence, 4),
        "model_name": name,
        "model_version": version,
        "inference_latency_ms": round(latency, 3),
        "source": source,
        "features": features,
        "disclaimer": "Synthetic-data models are not real-world accuracy." if source == "model" else None,
    }


def write_metadata(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
