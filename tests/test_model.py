import json
import re
from pathlib import Path
import joblib
import numpy as np
from sklearn.metrics import accuracy_score, f1_score
from app.predict import classify

ROOT = Path(__file__).resolve().parents[1]


def test_partition_integrity():
    splits = json.loads((ROOT / "data/splits.json").read_text())

    def normal(s):
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", s.lower())).strip()

    sets = [{normal(x["text"]) for x in rows} for rows in splits.values()]
    for i in range(len(sets)):
        for j in range(i):
            assert not (sets[i] & sets[j])
    assert all(len({x["label"] for x in rows}) == 14 for rows in splits.values())


def test_saved_metrics_reproduce():
    a = joblib.load(ROOT / "models/intent.joblib")
    meta = json.loads((ROOT / "models/metadata.json").read_text())
    test = json.loads((ROOT / "data/splits.json").read_text())["test"]
    y = [r["label"] for r in test]
    p = a["pipeline"].predict([r["text"] for r in test])
    assert np.isclose(accuracy_score(y, p), meta["test_accuracy"])
    assert np.isclose(f1_score(y, p, average="macro"), meta["test_macro_f1"])
    assert len(test) == meta["test_total"]


def test_unknown_vocabulary_goes_to_review():
    result = classify("zzzzzzzzzzzz")
    assert result["needs_review"]
    assert 0 <= result["confidence"] <= 1


def test_prediction_label_uses_classifier_class_order():
    a = joblib.load(ROOT / "models/intent.joblib")
    for text in [
        "Какой баланс на моём счёте?",
        "Я потерял карту и хочу её заблокировать",
    ]:
        result = classify(text)
        expected = int(a["pipeline"].predict([text])[0])
        assert result["intent"] == a["labels"][expected]
        assert result["intent_name"] == a["names"][expected]
