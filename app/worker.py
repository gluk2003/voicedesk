import json
import os
import threading
import time
from pathlib import Path
import pika
import numpy as np
import av
from app.common import db, broker, QUEUE, log, UPLOADS
from app.predict import classify

ASR_REV = "536b0662742c02347bc0e980a01041f333bce120"
ASR_PATH = Path(os.getenv("ASR_PATH", "/models/whisper-small"))
_asr = None


def decode_bounded(path):
    """Decode incrementally; stop decompression of long/oversized audio early."""
    chunks = []
    length = 0
    with av.open(path) as container:
        if not container.streams.audio:
            raise ValueError("В файле нет аудиодорожки")
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                a = out.to_ndarray().reshape(-1)
                length += len(a)
                if length > 60 * 16000:
                    raise ValueError("Максимальная длительность 60 секунд")
                chunks.append(a)
        for out in resampler.resample(None):
            a = out.to_ndarray().reshape(-1)
            length += len(a)
            if length > 60 * 16000:
                raise ValueError("Максимальная длительность 60 секунд")
            chunks.append(a)
    if length < 1600:
        raise ValueError("Аудио слишком короткое")
    return np.concatenate(chunks).astype(np.float32)


def transcribe(path):
    global _asr
    audio = decode_bounded(path)
    if _asr is None:
        from faster_whisper import WhisperModel

        _asr = WhisperModel(
            str(ASR_PATH),
            device="cpu",
            compute_type="int8",
            cpu_threads=2,
            num_workers=1,
            local_files_only=True,
        )
    segments, info = _asr.transcribe(
        audio,
        language="ru",
        beam_size=1,
        temperature=0,
        condition_on_previous_text=False,
        vad_filter=True,
    )
    text = " ".join(s.text.strip() for s in segments).strip()
    if not text:
        raise ValueError("Не удалось распознать речь")
    return text, len(audio) / 16000


def publish_outbox():
    while True:
        conn = None
        try:
            conn, ch = broker()
            ch.confirm_delivery()
            while True:
                with db() as sql:
                    rows = sql.execute(
                        "SELECT request_id FROM outbox WHERE published_at IS NULL FOR UPDATE SKIP LOCKED LIMIT 20"
                    ).fetchall()
                    for row in rows:
                        rid = str(row["request_id"])
                        ch.basic_publish(
                            exchange="",
                            routing_key=QUEUE,
                            body=json.dumps({"id": rid}),
                            mandatory=True,
                            properties=pika.BasicProperties(
                                delivery_mode=2,
                                content_type="application/json",
                                message_id=rid,
                            ),
                        )
                        sql.execute(
                            "UPDATE outbox SET published_at=now() WHERE request_id=%s",
                            (rid,),
                        )
                conn.process_data_events(time_limit=0.5)
        except Exception as e:
            log("outbox_retry", error=type(e).__name__)
            time.sleep(3)
        finally:
            if conn and conn.is_open:
                conn.close()


def process(rid):
    with db() as conn:
        row = conn.execute("SELECT * FROM requests WHERE id=%s", (rid,)).fetchone()
        if not row or row["status"] in ("done", "failed"):
            return
        conn.execute(
            "UPDATE requests SET status='processing',started_at=now(),error=NULL WHERE id=%s",
            (rid,),
        )
    start = time.perf_counter()
    duration = None
    try:
        text = row["input_text"]
        if row["kind"] == "audio":
            text, duration = transcribe(row["audio_path"])
        result = classify(text)
    except Exception as e:
        # Terminal input/model errors are visible; infrastructure DB errors propagate and requeue.
        error = str(e)[:500]
        with db() as conn:
            conn.execute(
                "UPDATE requests SET status='failed',completed_at=now(),error=%s WHERE id=%s",
                (error, rid),
            )
        log("inference_failed", request_id=rid, error=error)
    else:
        elapsed = (time.perf_counter() - start) * 1000
        with db() as conn:
            conn.execute(
                """UPDATE requests SET status='done',completed_at=now(),transcript=%s,intent=%s,intent_name=%s,
                confidence=%s,needs_review=%s,model_version=%s,asr_version=%s,latency_ms=%s,audio_seconds=%s WHERE id=%s""",
                (
                    text,
                    result["intent"],
                    result["intent_name"],
                    result["confidence"],
                    result["needs_review"],
                    result["model_version"],
                    ASR_REV if duration else None,
                    elapsed,
                    duration,
                    rid,
                ),
            )
        log(
            "inference_done",
            request_id=rid,
            intent=result["intent"],
            needs_review=result["needs_review"],
            latency_ms=round(elapsed, 2),
        )
    # Uploaded audio is removed after processing; built-in licensed samples are retained.
    if row["audio_path"] and Path(row["audio_path"]).parent == UPLOADS:
        Path(row["audio_path"]).unlink(missing_ok=True)


def main():
    threading.Thread(target=publish_outbox, daemon=True).start()
    while True:
        conn = None
        try:
            conn, ch = broker()
            ch.basic_qos(prefetch_count=1)
            for method, properties, body in ch.consume(QUEUE, inactivity_timeout=1):
                if method is None:
                    continue
                try:
                    payload = json.loads(body)
                    rid = payload["id"]
                    from uuid import UUID

                    UUID(rid)
                except (ValueError, TypeError, KeyError):
                    log("invalid_message")
                    ch.basic_reject(method.delivery_tag, requeue=False)
                    continue
                try:
                    process(rid)
                except Exception as e:
                    log("worker_retry", request_id=rid, error=type(e).__name__)
                    ch.basic_nack(method.delivery_tag, requeue=True)
                    time.sleep(2)
                else:
                    ch.basic_ack(method.delivery_tag)
        except Exception as e:
            log("broker_reconnect", error=type(e).__name__)
            time.sleep(3)
        finally:
            if conn and conn.is_open:
                conn.close()


if __name__ == "__main__":
    main()
