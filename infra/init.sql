CREATE TABLE requests (
 id uuid PRIMARY KEY,
 created_at timestamptz NOT NULL DEFAULT now(),
 started_at timestamptz,
 completed_at timestamptz,
 kind text NOT NULL CHECK(kind IN ('text','audio')),
 source text NOT NULL DEFAULT 'user',
 input_text text,
 audio_path text,
 status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','processing','done','failed')),
 transcript text,
 intent text,
 intent_name text,
 confidence double precision,
 needs_review boolean,
 model_version text,
 asr_version text,
 latency_ms double precision,
 audio_seconds double precision,
 error text,
 reference_intent text,
 feedback_intent text
);
CREATE INDEX requests_created ON requests(created_at DESC);
CREATE TABLE outbox (
 request_id uuid PRIMARY KEY REFERENCES requests(id),
 published_at timestamptz
);
CREATE TABLE hourly_metrics (
 hour timestamptz PRIMARY KEY,
 total integer NOT NULL,
 completed integer NOT NULL,
 failed integer NOT NULL,
 review integer NOT NULL,
 avg_latency_ms double precision,
 p95_latency_ms double precision,
 labeled integer NOT NULL,
 correct integer NOT NULL,
 refreshed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE etl_runs (
 id bigserial PRIMARY KEY, completed_at timestamptz NOT NULL DEFAULT now(), rows_updated integer NOT NULL
);
CREATE ROLE grafana LOGIN PASSWORD 'grafana_demo';
GRANT CONNECT ON DATABASE voicedesk TO grafana;
GRANT USAGE ON SCHEMA public TO grafana;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO grafana;
