FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
COPY evals ./evals

RUN pip install --no-cache-dir ".[postgres,deploy]" && useradd --create-home --uid 10001 thoth \
    && mkdir -p /app/data && chown -R thoth:thoth /app
USER thoth

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4)"

CMD ["python3", "-m", "uvicorn", "thoth.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
