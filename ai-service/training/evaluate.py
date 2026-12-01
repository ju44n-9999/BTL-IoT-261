"""Print synthetic holdout metrics. Do not quote them as field accuracy."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from training.train_dispense_fault import train


if __name__ == "__main__":
    target = Path("models/dispense_fault_rf.joblib")
    metrics = train(target)
    print("evaluation_scope=synthetic_holdout")
    for key, value in metrics.items():
        print(f"{key}={value}")
