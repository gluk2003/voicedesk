"""Exercise the real Compose stack and save every observed result."""

import concurrent.futures
import io
import json
import math
import os
from pathlib import Path
import re
import statistics
import time
import wave
import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = os.getenv("VOICEDESK_URL", "http://localhost:8000")


def call(method, path, **kwargs):
    r = requests.request(method, BASE + path, timeout=30, **kwargs)
    r.raise_for_status()
    return r.json()


def wait(rid, timeout=180):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = call("GET", "/api/requests/" + rid)
        if r["status"] in ["done", "failed"]:
            return r
        time.sleep(0.15)
    raise TimeoutError(rid)


def words(s):
    return re.findall(r"\w+", s.lower().replace("ё", "е"))


def distance(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nxt = [i]
        for j, y in enumerate(b, 1):
            nxt.append(min(nxt[-1] + 1, d[j] + 1, d[j - 1] + (x != y)))
        d = nxt
    return d[-1]


def main():
    start = time.time()
    result = {
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "base_url": BASE,
    }
    result["health"] = call("GET", "/health")
    assert requests.get(BASE + "/docs", timeout=10).status_code == 200
    assert requests.get(BASE + "/", timeout=10).status_code == 200
    for text in ["", "  ", "a"]:
        assert (
            requests.post(
                BASE + "/api/requests/text", json={"text": text}, timeout=10
            ).status_code
            == 422
        )
    result["text"] = wait(
        call(
            "POST",
            "/api/requests/text",
            json={"text": "Я потерял карту и хочу её заблокировать"},
        )["id"]
    )
    assert result["text"]["status"] == "done"
    assert result["text"]["intent"] == "freeze"
    result["unknown"] = wait(
        call("POST", "/api/requests/text", json={"text": "zzzzzzzzzzzz"})["id"]
    )
    assert result["unknown"]["needs_review"] is True
    # Bad media and long recordings must become terminal failures, without blocking the queue.
    result["invalid_audio"] = wait(
        call(
            "POST",
            "/api/requests/audio",
            files={"file": ("bad.wav", b"invalid audio", "audio/wav")},
        )["id"]
    )
    assert result["invalid_audio"]["status"] == "failed"
    b = io.BytesIO()
    with wave.open(b, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(b"\0\0" * (61 * 16000))
    result["long_audio"] = wait(
        call(
            "POST",
            "/api/requests/audio",
            files={"file": ("long.wav", b.getvalue(), "audio/wav")},
        )["id"]
    )
    assert result["long_audio"]["status"] == "failed"
    assert "60" in result["long_audio"]["error"]
    samples = call("GET", "/api/samples")
    audio = []
    for sample in samples:
        t = time.perf_counter()
        r = wait(call("POST", f"/api/samples/{sample['id']}")["id"])
        assert r["status"] == "done", r
        r["client_elapsed_ms"] = (time.perf_counter() - t) * 1000
        r["reference_text"] = sample["text"]
        r["reference_label"] = sample["label"]
        r["sample_id"] = sample["id"]
        r["word_errors"] = distance(words(sample["text"]), words(r["transcript"]))
        r["reference_words"] = len(words(sample["text"]))
        audio.append(r)
    result["audio"] = audio
    result["audio_summary"] = {
        "n": len(audio),
        "intent_accuracy": sum(r["intent"] == r["reference_label"] for r in audio)
        / len(audio),
        "wer": sum(r["word_errors"] for r in audio)
        / sum(r["reference_words"] for r in audio),
        "mean_processing_ms": statistics.mean(r["latency_ms"] for r in audio),
        "warm_mean_processing_ms": statistics.mean(r["latency_ms"] for r in audio[1:]),
        "mean_real_time_factor": statistics.mean(
            r["latency_ms"] / 1000 / r["audio_seconds"] for r in audio
        ),
        "note": "Six fixed demo test clips, inspected during ASR selection; first includes lazy model loading. Exploratory smoke test, not an unbiased ASR benchmark. WER is relative to dataset ASR transcripts, not manual ground truth.",
    }
    test = json.loads((ROOT / "data/splits.json").read_text())["test"][:20]

    def request_one(row):
        t = time.perf_counter()
        r = wait(call("POST", "/api/requests/text", json={"text": row["text"]})["id"])
        r["client_elapsed_ms"] = (time.perf_counter() - t) * 1000
        return r

    t = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        bench = list(pool.map(request_one, test))
    elapsed = time.perf_counter() - t
    assert all(r["status"] == "done" for r in bench)
    times = sorted(r["client_elapsed_ms"] for r in bench)
    result["text_benchmark"] = {
        "n": len(bench),
        "concurrency": 4,
        "elapsed_seconds": elapsed,
        "throughput_requests_s": len(bench) / elapsed,
        "mean_end_to_end_ms": statistics.mean(times),
        "p95_end_to_end_ms": times[math.ceil(0.95 * len(times)) - 1],
        "mean_processing_ms": statistics.mean(r["latency_ms"] for r in bench),
        "poll_interval_ms": 150,
        "requests": bench,
    }
    call(
        "POST",
        f"/api/requests/{result['text']['id']}/feedback",
        json={"intent": "freeze"},
    )
    assert (
        requests.post(
            BASE + f"/api/requests/{result['text']['id']}/feedback",
            json={"intent": "unknown"},
            timeout=10,
        ).status_code
        == 422
    )
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        a = call("GET", "/api/analytics")
        if (
            a["etl"]
            and a["hourly"]
            and sum(r["total"] for r in a["hourly"]) == a["summary"]["total"]
        ):
            break
        time.sleep(2)
    else:
        raise AssertionError("Scheduled ETL did not refresh the complete data")
    result["analytics"] = a
    result["duration_seconds"] = time.time() - start
    (ROOT / "results/smoke.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2)
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k in ["audio_summary", "duration_seconds"]
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print("All integration checks passed")


if __name__ == "__main__":
    main()
