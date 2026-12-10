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
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
