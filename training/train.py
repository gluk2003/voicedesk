"""Reproducible MINDS-14 ru-RU baseline. No test data in fitting or selection."""

import hashlib
import json
from pathlib import Path
import time
import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    classification_report,
    confusion_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
REV = "40ce77cb32a384e4d50a568e1ec39ac804019d33"
LABELS = [
    "abroad",
    "address",
    "app_error",
    "atm_limit",
    "balance",
    "business_loan",
    "card_issues",
    "cash_deposit",
    "direct_debit",
    "freeze",
    "high_value_payment",
    "joint_account",
    "latest_transactions",
    "pay_bill",
]
NAMES = [
    "Оплата за границей",
    "Изменение адреса",
    "Ошибка приложения",
    "Лимит банкомата",
    "Баланс",
    "Кредит для бизнеса",
    "Проблемы с картой",
    "Внесение наличных",
    "Автоплатёж",
    "Блокировка карты",
    "Крупный перевод",
    "Совместный счёт",
    "Последние операции",
    "Оплата счёта",
]


def main():
    started = time.perf_counter()
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    path = cache / "minds14-ru.parquet"
    url = f"https://huggingface.co/datasets/PolyAI/minds14/resolve/{REV}/ru-RU/train-00000-of-00001.parquet"
    if not path.exists():
        r = requests.get(url, timeout=180)
        r.raise_for_status()
        path.write_bytes(r.content)
    df = pd.read_parquet(path)
    df["text"] = df.transcription.str.strip()
    # Normalized duplicate texts must not cross partitions.
    norm = (
        df.text.str.lower()
        .str.replace(r"[^\w\s]", "", regex=True)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )
    df = df.loc[(norm != "") & ~norm.duplicated()].copy()
    train, hold = train_test_split(
        df.index.to_numpy(), test_size=0.4, stratify=df.intent_class, random_state=42
    )
    val, test = train_test_split(
        hold, test_size=0.5, stratify=df.loc[hold].intent_class, random_state=43
    )
    best = None
    trials = []
    for c in [1.0, 3.0, 10.0]:
        model = Pipeline(
            [
                (
                    "features",
                    FeatureUnion(
                        [
                            (
                                "word",
                                TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
                            ),
                            (
                                "char",
                                TfidfVectorizer(
                                    analyzer="char_wb",
                                    ngram_range=(3, 5),
                                    sublinear_tf=True,
                                ),
                            ),
                        ]
                    ),
                ),
                ("classifier", LogisticRegression(C=c, max_iter=1000, random_state=42)),
            ]
        )
        model.fit(df.loc[train].text, df.loc[train].intent_class)
        score = f1_score(
            df.loc[val].intent_class, model.predict(df.loc[val].text), average="macro"
        )
        trials.append({"C": c, "validation_macro_f1": score})
        if best is None or score > best[0]:
            best = (score, c, model)
    _, c, model = best
    vp = model.predict_proba(df.loc[val].text)
    vc = vp.max(axis=1)
    vy = model.classes_[vp.argmax(axis=1)]
    candidates = []
    for threshold in np.arange(0.1, 0.951, 0.01):
        mask = vc >= threshold
        if mask.sum() >= 10:
            acc = accuracy_score(df.loc[val].intent_class.to_numpy()[mask], vy[mask])
            if acc >= 0.98:
                candidates.append((float(mask.mean()), float(threshold), float(acc)))
    coverage, threshold, val_precision = max(
        candidates, default=(0.0, 1.0, None), key=lambda x: (x[0], x[1])
    )
    prob = model.predict_proba(df.loc[test].text)
    pred = model.classes_[prob.argmax(axis=1)]
    accepted = prob.max(axis=1) >= threshold
    y = df.loc[test].intent_class.to_numpy()
    version = "minds14-ru-tfidf-v1"
    artifact = {
        "pipeline": model,
        "threshold": threshold,
        "labels": LABELS,
        "names": NAMES,
        "version": version,
    }
    (ROOT / "models").mkdir(exist_ok=True)
    joblib.dump(artifact, ROOT / "models/intent.joblib", compress=3)
    manifest = {
        split: [
            {
                "row_id": int(i),
                "text": df.loc[i].text,
                "label": int(df.loc[i].intent_class),
            }
            for i in ids
        ]
        for split, ids in [("train", train), ("validation", val), ("test", test)]
    }
    (ROOT / "data/splits.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2)
    )
    samples = []
    # First six test rows, selected before inspecting ASR output or predictions.
    for k, idx in enumerate(test[:6]):
        audio = df.loc[idx].audio
        filename = f"test-{k + 1:02d}.wav"
        (ROOT / "data/samples" / filename).write_bytes(audio["bytes"])
        samples.append(
            {
                "id": k + 1,
                "file": filename,
                "row_id": int(idx),
                "text": df.loc[idx].text,
                "label": LABELS[int(df.loc[idx].intent_class)],
                "name": NAMES[int(df.loc[idx].intent_class)],
            }
        )
    (ROOT / "data/samples/index.json").write_text(
        json.dumps(samples, ensure_ascii=False, indent=2)
    )
    metrics = {
        "version": version,
        "dataset": {
            "id": "PolyAI/minds14",
            "revision": REV,
            "config": "ru-RU",
            "license": "CC-BY-4.0",
            "url": url,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
        "rows": len(df),
        "split_sizes": {k: len(v) for k, v in manifest.items()},
        "seed": [42, 43],
        "selection": trials,
        "selected_C": c,
        "threshold": threshold,
        "validation_auto_coverage": coverage,
        "validation_auto_accuracy": val_precision,
        "test_accuracy": accuracy_score(y, pred),
        "test_macro_f1": f1_score(y, pred, average="macro"),
        "test_auto_coverage": float(accepted.mean()),
        "test_auto_accuracy": float(accuracy_score(y[accepted], pred[accepted]))
        if accepted.any()
        else None,
        "test_accepted": int(accepted.sum()),
        "test_total": len(test),
        "classification_report": classification_report(
            y, pred, target_names=LABELS, output_dict=True, zero_division=0
        ),
        "confusion_matrix": confusion_matrix(y, pred).tolist(),
        "training_seconds": time.perf_counter() - started,
        "model_sha256": hashlib.sha256(
            (ROOT / "models/intent.joblib").read_bytes()
        ).hexdigest(),
    }
    (ROOT / "models/metadata.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2)
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in metrics.items()
                if k not in ["classification_report", "confusion_matrix"]
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
