import json
import logging
import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
import pika

ROOT = Path(__file__).resolve().parents[1]
UPLOADS = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
DB_URL = os.getenv(
    "DATABASE_URL", "postgresql://voicedesk:voicedesk_demo@postgres:5432/voicedesk"
)
BROKER_URL = os.getenv(
    "BROKER_URL", "amqp://voicedesk:voicedesk_demo@rabbitmq:5672/%2F"
)
QUEUE = "voice.jobs"
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("pika").setLevel(logging.WARNING)


def log(event, **fields):
    logging.info(
        json.dumps({"event": event, **fields}, ensure_ascii=False, default=str)
    )


def db():
    return psycopg.connect(DB_URL, row_factory=dict_row, connect_timeout=5)


def broker():
    params = pika.URLParameters(BROKER_URL)
    params.heartbeat = 300
    params.blocked_connection_timeout = 30
    conn = pika.BlockingConnection(params)
    channel = conn.channel()
    channel.queue_declare(queue=QUEUE, durable=True)
    return conn, channel
