FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 nitido

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
# Las cookies (TIKTOK_COOKIEFILE, X_COOKIEFILE, INSTAGRAM_COOKIEFILE)
# son opcionales y no van dentro de la imagen. Móntalas al arrancar.
USER nitido

ENV PORT=8000 \
    PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
