"""Evaluate remaining 99 test clips, excluding six development/demo clips."""

import json
import hashlib
import requests
import statistics
import time
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, classification_report
from smoke import call, wait, words, distance, ROOT


def main():
    splits = json.loads((ROOT / "data/splits.json").read_text())
    examples = json.loads((ROOT / "data/samples/index.json").read_text())
    exclude = {r["row_id"] for r in examples}
    rows = [r for r in splits["test"] if r["row_id"] not in exclude]
    source = ROOT / ".cache/minds14-ru.parquet"
    meta = json.loads((ROOT / "models/metadata.json").read_text())["dataset"]
    if not source.exists():
        source.parent.mkdir(exist_ok=True)
        response = requests.get(meta["url"], timeout=180)
        response.raise_for_status()
        source.write_bytes(response.content)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == meta["sha256"], (
        "Dataset checksum mismatch"
    )
    df = pd.read_parquet(source)
    labels = [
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
    records = []
    start = time.perf_counter()
    for n, row in enumerate(rows, 1):
        audio = df.loc[row["row_id"]].audio["bytes"]
        t = time.perf_counter()
        r = wait(
            call(
                "POST",
                "/api/requests/audio",
                files={"file": ("evaluation.wav", audio, "audio/wav")},
            )["id"],
            timeout=180,
        )
        r["client_elapsed_ms"] = (time.perf_counter() - t) * 1000
        r["row_id"] = row["row_id"]
        r["reference_text"] = row["text"]
        r["reference_label"] = labels[row["label"]]
        r["word_errors"] = distance(words(row["text"]), words(r["transcript"] or ""))
        r["reference_words"] = len(words(row["text"]))
        records.append(r)
        # Save progress so an interrupted evaluation is auditable.
        (ROOT / "results/audio-evaluation-progress.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2)
        )
        if n % 10 == 0:
            print(
                f"{n}/{len(rows)} completed; elapsed {time.perf_counter() - start:.1f}s",
                flush=True,
            )
    y = [r["reference_label"] for r in records]
    pred = [r["intent"] if r["status"] == "done" else "__failed__" for r in records]
    ok = [r for r in records if r["status"] == "done"]
    accepted = [r for r in ok if not r["needs_review"]]
    summary = {
        "evaluation": "Remaining held-out audio after excluding six exploratory demo clips used to select ASR size",
        "n": len(rows),
        "excluded_demo_row_ids": sorted(exclude),
        "failed": len(rows) - len(ok),
        "accuracy": accuracy_score(y, pred),
        "macro_f1": f1_score(y, pred, labels=labels, average="macro", zero_division=0),
        "auto_coverage": len(accepted) / len(rows),
        "auto_accuracy": sum(r["intent"] == r["reference_label"] for r in accepted)
        / len(accepted)
        if accepted
        else None,
        "review_count": sum(r["needs_review"] for r in ok),
        "wer_vs_dataset_transcripts": sum(r["word_errors"] for r in records)
        / sum(r["reference_words"] for r in records),
        "mean_processing_ms": statistics.mean(r["latency_ms"] for r in ok),
        "median_processing_ms": statistics.median(r["latency_ms"] for r in ok),
        "p95_processing_ms": sorted(r["latency_ms"] for r in ok)[
            int(0.95 * (len(ok) - 1))
        ],
        "mean_real_time_factor": statistics.mean(
            r["latency_ms"] / 1000 / r["audio_seconds"] for r in ok
        ),
        "elapsed_seconds": time.perf_counter() - start,
        "asr_revisions": sorted({r["asr_version"] for r in ok}),
        "model_versions": sorted({r["model_version"] for r in ok}),
        "reference_note": "Dataset transcripts come from ASR and are not manual ground truth; WER is a disagreement measure. Intent labels are the task target. Failed requests count as incorrect.",
    }
    output = {
        "summary": summary,
        "classification_report": classification_report(
            y, pred, labels=labels, output_dict=True, zero_division=0
        ),
        "requests": records,
    }
    (ROOT / "results/audio-evaluation.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2)
    )
    (ROOT / "results/audio-evaluation-progress.json").unlink()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
