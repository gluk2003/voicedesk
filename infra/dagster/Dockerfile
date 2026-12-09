FROM python:3.11.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DAGSTER_HOME=/dagster
WORKDIR /app
COPY infra/dagster/requirements.txt infra/dagster/requirements.lock ./
RUN pip install -r requirements.lock
COPY infra/dagster/jobs.py /app/jobs.py
COPY infra/dagster/dagster.yaml /etc/dagster.yaml
CMD ["sh","-c","cp /etc/dagster.yaml /dagster/dagster.yaml && dagster dev -m jobs -h 0.0.0.0 -p 3000"]
