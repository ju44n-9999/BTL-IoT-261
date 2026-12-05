FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_PATH=/app/models/dispense_fault_rf.joblib \
    PYTHONPATH=/app

WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY app /app/app
COPY training /app/training
RUN pip install --no-cache-dir . \
    && python training/train_dispense_fault.py --output /app/models/dispense_fault_rf.joblib
EXPOSE 8100
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=10 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
