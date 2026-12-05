"""Train the dispense-fault forest on synthetic rows only."""

import argparse
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split

from app.feature_extraction import FEATURE_NAMES, extract_features, vector


def _row(rng: np.random.Generator, label: str) -> dict:
    if label == "NORMAL":
        return {
            "motor_duration_ms": float(rng.uniform(800, 2500)),
            "motor_current_ma": float(rng.uniform(120, 320)),
            "drop_detected": True,
            "attempt_count": 1,
            "weight_g": float(rng.uniform(80, 250)),
            "slot_code": "A01",
            "product_sku": "WATER",
        }
    if label == "JAM_SUSPECTED":
        return {
            "motor_duration_ms": float(rng.uniform(5000, 12000)),
            "motor_current_ma": float(rng.uniform(450, 900)),
            "drop_detected": False,
            "attempt_count": int(rng.integers(1, 4)),
            "weight_g": float(rng.uniform(80, 250)),
            "slot_code": "A02",
            "product_sku": "COFFEE",
        }
    if label == "MOTOR_FAULT":
        return {
            "motor_duration_ms": float(rng.uniform(50, 500)),
            "motor_current_ma": float(rng.uniform(0, 40)),
            "drop_detected": False,
            "attempt_count": 1,
            "weight_g": float(rng.uniform(80, 250)),
            "slot_code": "A03",
            "product_sku": "SNACK",
        }
    return {
        "motor_duration_ms": float(rng.uniform(900, 2000)),
        "motor_current_ma": float(rng.uniform(80, 180)),
        "drop_detected": False,
        "attempt_count": 1,
        "weight_g": 0.0,
        "slot_code": "B01",
        "product_sku": "WATER",
    }


def build_dataset(seed: int = 42, per_class: int = 80):
    rng = np.random.default_rng(seed)
    labels = ["NORMAL", "JAM_SUSPECTED", "MOTOR_FAULT", "EMPTY_SLOT"]
    rows = []
    targets = []
    for label in labels:
        for _ in range(per_class):
            raw = _row(rng, label)
            rows.append(vector(extract_features(raw)))
            targets.append(label)
    return np.array(rows), np.array(targets)


def train(output: Path, seed: int = 42) -> dict:
    features, targets = build_dataset(seed)
    x_train, x_test, y_train, y_test = train_test_split(
        features, targets, test_size=0.25, random_state=seed, stratify=targets
    )
    model = RandomForestClassifier(n_estimators=40, random_state=seed)
    model.fit(x_train, y_train)
    predicted = model.predict(x_test)
    precision, recall, f1, _ = precision_recall_fscore_support(y_test, predicted, average="macro", zero_division=0)
    metrics = {
        "accuracy": float(accuracy_score(y_test, predicted)),
        "precision_macro": float(precision),
        "recall_macro": float(recall),
        "f1_macro": float(f1),
        "holdout_rows": int(len(y_test)),
        "disclaimer": "Computed on synthetic holdout data. This is not real-world accuracy.",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model": model,
        "model_name": "dispense_fault_rf",
        "model_version": "1.0.0",
        "feature_names": FEATURE_NAMES,
        "trained_on": "synthetic",
        "metrics": metrics,
    }
    joblib.dump(bundle, output)
    output.with_suffix(".json").write_text(__import__("json").dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="models/dispense_fault_rf.joblib")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    metrics = train(Path(args.output), args.seed)
    print(metrics)


if __name__ == "__main__":
    main()
