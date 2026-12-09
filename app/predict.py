from functools import lru_cache
import joblib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def artifact():
    return joblib.load(ROOT / "models/intent.joblib")


def classify(text):
    a = artifact()
    p = a["pipeline"].predict_proba([text])[0]
    k = int(p.argmax())
    idx = int(a["pipeline"].classes_[k])
    confidence = float(p[k])
    return {
        "intent": a["labels"][idx],
        "intent_name": a["names"][idx],
        "confidence": confidence,
        "needs_review": confidence < a["threshold"],
        "model_version": a["version"],
    }
