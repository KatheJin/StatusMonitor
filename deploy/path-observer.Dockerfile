FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/observer
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY reporting reporting
COPY ml ml
COPY app app
ENV PYTHONDONTWRITEBYTECODE=1
USER 65532:65532
ENTRYPOINT ["python", "-m", "reporting.network_path"]
