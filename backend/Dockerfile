FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --create-home --uid 10001 qnetra

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY seed_enterprise.py seed_neo4j.py ./

RUN chown -R qnetra:qnetra /app
USER qnetra

EXPOSE 8000

# Schema migrations run on boot (app.db.init_db), so a fresh Postgres is usable
# immediately; PORT is supplied by the platform.
# Only the platform proxy may set X-Forwarded-For. A wildcard let any client pick
# the IP that lands in the audit trail and in the login throttle key.
ENV FORWARDED_ALLOW_IPS=127.0.0.1
# One worker: the case cache in app/store.py is per process, so a second one would
# serve a stale case and fork the audit chain.
ENV WEB_CONCURRENCY=1
# Trivy DS-0026: probe /health with Python (slim has no curl) on the platform PORT.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, sys, urllib.request; port = os.environ.get('PORT', '8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=4).status == 200 else 1)"]
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS}"]
