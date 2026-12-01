FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --create-home --shell /usr/sbin/nologin app
COPY backend/pyproject.toml /app/pyproject.toml
COPY backend/app /app/app
COPY backend/alembic /app/alembic
COPY backend/alembic.ini /app/alembic.ini
COPY backend/entrypoint.py /app/entrypoint.py
RUN pip install --no-cache-dir .
COPY simulator /simulator
COPY scripts /scripts
RUN mkdir -p /data/firmware && chown -R app:app /app /data /simulator /scripts
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=25s --retries=10 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live')"
CMD ["python", "entrypoint.py"]
