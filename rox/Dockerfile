FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ROX_SERVER_HOST=0.0.0.0

WORKDIR /app
COPY rox ./rox
RUN pip install --no-cache-dir --upgrade pip "stripe>=11,<12"

EXPOSE 8765
CMD ["python", "-m", "rox.server"]
