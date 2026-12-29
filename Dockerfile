FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY relay relay
COPY data/oslo.json.gz data/
COPY web web
USER 65532:65532
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn relay.api:app --host 0.0.0.0 --port ${PORT:-8000} --limit-concurrency 64 --timeout-keep-alive 5 --no-access-log --no-server-header"]
