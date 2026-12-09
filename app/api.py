import json
from pathlib import Path
from uuid import UUID, uuid4
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from app.common import ROOT, UPLOADS, db, log

SAMPLES = json.loads((ROOT / "data/samples/index.json").read_text())
META = json.loads((ROOT / "models/metadata.json").read_text())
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


@asynccontextmanager
async def lifespan(app):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="VoiceDesk",
    version="1.0.0",
    description="Асинхронная маршрутизация русскоязычных обращений",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")


class TextRequest(BaseModel):
    text: str = Field(min_length=3, max_length=4000)

    @field_validator("text")
    @classmethod
    def meaningful(cls, value):
        if len(value.strip()) < 3:
            raise ValueError("Введите минимум 3 символа")
        return value.strip()


class Feedback(BaseModel):
    intent: str

    @field_validator("intent")
    @classmethod
    def known(cls, value):
        if value not in LABELS:
            raise ValueError("Неизвестная тема")
        return value


def create_request(
    kind, text=None, audio_path=None, source="user", reference=None, request_id=None
):
    rid = request_id or uuid4()
    with db() as conn:
        conn.execute(
            "INSERT INTO requests(id,kind,input_text,audio_path,source,reference_intent) VALUES(%s,%s,%s,%s,%s,%s)",
            (rid, kind, text, audio_path, source, reference),
        )
        conn.execute("INSERT INTO outbox(request_id) VALUES(%s)", (rid,))
    log("request_accepted", request_id=rid, kind=kind, source=source)
    return {"id": str(rid), "status": "queued"}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "app/static/index.html")


@app.get("/health")
def health():
    with db() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok", "model_version": META["version"]}


@app.get("/api/model")
def model_info():
    return {
        k: META[k]
        for k in (
            "version",
            "test_accuracy",
            "test_macro_f1",
            "test_auto_coverage",
            "test_auto_accuracy",
            "test_total",
            "threshold",
            "split_sizes",
        )
    }


@app.post("/api/requests/text", status_code=202)
def submit_text(body: TextRequest):
    return create_request("text", text=body.text)


@app.post("/api/requests/audio", status_code=202)
async def submit_audio(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}:
        raise HTTPException(415, "Поддерживаются WAV, MP3, M4A, OGG, FLAC, WebM")
    # Bound memory and disk consumption before accepting a task.
    content = await file.read(10 * 1024 * 1024 + 1)
    await file.close()
    if not content:
        raise HTTPException(400, "Пустой файл")
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "Максимум 10 МБ")
    rid = uuid4()
    path = UPLOADS / f"{rid}{ext}"
    path.write_bytes(content)
    try:
        return create_request("audio", audio_path=str(path), request_id=rid)
    except Exception:
        path.unlink(missing_ok=True)
        raise


@app.get("/api/samples")
def samples():
    return SAMPLES


@app.get("/api/samples/{sample_id}/audio")
def sample_audio(sample_id: int):
    sample = next((x for x in SAMPLES if x["id"] == sample_id), None)
    if not sample:
        raise HTTPException(404, "Пример не найден")
    return FileResponse(ROOT / "data/samples" / sample["file"], media_type="audio/wav")


@app.post("/api/samples/{sample_id}", status_code=202)
def submit_sample(sample_id: int):
    sample = next((x for x in SAMPLES if x["id"] == sample_id), None)
    if not sample:
        raise HTTPException(404, "Пример не найден")
    return create_request(
        "audio",
        audio_path=str(ROOT / "data/samples" / sample["file"]),
        source="demo",
        reference=sample["label"],
    )


@app.get("/api/requests")
def history(
    status: str | None = None,
    intent: str | None = None,
    limit: int = Query(30, ge=1, le=200),
):
    with db() as conn:
        return conn.execute(
            "SELECT * FROM requests WHERE (%s::text IS NULL OR status=%s) AND (%s::text IS NULL OR intent=%s) ORDER BY created_at DESC LIMIT %s",
            (status, status, intent, intent, limit),
        ).fetchall()


@app.get("/api/requests/{request_id}")
def get_request(request_id: UUID):
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM requests WHERE id=%s", (request_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Обращение не найдено")
    return row


@app.post("/api/requests/{request_id}/feedback")
def feedback(request_id: UUID, body: Feedback):
    with db() as conn:
        row = conn.execute(
            "UPDATE requests SET feedback_intent=%s WHERE id=%s AND status='done' RETURNING id",
            (body.intent, request_id),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Готовое обращение не найдено")
    log("feedback_saved", request_id=request_id, intent=body.intent)
    return {"saved": True}


@app.get("/api/analytics")
def analytics():
    with db() as conn:
        summary = conn.execute("""SELECT count(*) AS total, count(*) FILTER(WHERE status='done') AS completed,
        count(*) FILTER(WHERE status='failed') AS failed, count(*) FILTER(WHERE status IN ('queued','processing')) AS pending,
        count(*) FILTER(WHERE needs_review) AS review,
        avg(latency_ms) FILTER(WHERE status='done') AS avg_latency_ms,
        count(*) FILTER(WHERE feedback_intent IS NOT NULL AND status='done') AS feedback_count,
        avg((intent=feedback_intent)::int) FILTER(WHERE feedback_intent IS NOT NULL AND status='done') AS feedback_accuracy
        FROM requests""").fetchone()
        by_intent = conn.execute(
            "SELECT intent_name, count(*) AS count FROM requests WHERE status='done' GROUP BY intent_name ORDER BY count DESC"
        ).fetchall()
        hourly = conn.execute(
            "SELECT * FROM hourly_metrics ORDER BY hour DESC LIMIT 24"
        ).fetchall()
        etl = conn.execute("SELECT * FROM etl_runs ORDER BY id DESC LIMIT 1").fetchone()
    return {"summary": summary, "by_intent": by_intent, "hourly": hourly, "etl": etl}
