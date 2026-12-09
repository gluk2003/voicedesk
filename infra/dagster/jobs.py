import os
import psycopg
from dagster import op, job, ScheduleDefinition, DefaultScheduleStatus, Definitions


@op
def refresh_hourly(context):
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        # Rebuild small demo mart atomically: retries cannot duplicate counts.
        conn.execute("DELETE FROM hourly_metrics")
        result = conn.execute("""INSERT INTO hourly_metrics(hour,total,completed,failed,review,avg_latency_ms,p95_latency_ms,labeled,correct)
            SELECT date_trunc('hour',created_at), count(*), count(*) FILTER(WHERE status='done'),
                count(*) FILTER(WHERE status='failed'), count(*) FILTER(WHERE needs_review),
                avg(latency_ms) FILTER(WHERE status='done'),
                percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) FILTER(WHERE status='done'),
                count(*) FILTER(WHERE feedback_intent IS NOT NULL AND status='done'),
                count(*) FILTER(WHERE feedback_intent=intent AND status='done')
            FROM requests GROUP BY 1""")
        conn.execute(
            "INSERT INTO etl_runs(rows_updated) VALUES(%s)", (result.rowcount,)
        )
        context.log.info("Refreshed %s hourly rows", result.rowcount)


@job
def metrics_job():
    refresh_hourly()


schedule = ScheduleDefinition(
    job=metrics_job,
    cron_schedule="* * * * *",
    execution_timezone="UTC",
    default_status=DefaultScheduleStatus.RUNNING,
)
defs = Definitions(jobs=[metrics_job], schedules=[schedule])
