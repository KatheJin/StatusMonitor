FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 lab
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .
COPY demo/incidents/fixture.py ./demo/incidents/fixture.py
COPY demo/faultlab/node.py ./demo/faultlab/node.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER lab
