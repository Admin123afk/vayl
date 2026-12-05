FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000 \
    WEB_CONCURRENCY=2 \
    GUNICORN_TIMEOUT=300 \
    PYTHONPATH=/opt/pyupdates \
    VAYL_TMP=/tmp/vayl \
    VAYL_PYUPDATES=/opt/pyupdates

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin vayl \
    && mkdir -p /tmp/vayl /opt/pyupdates \
    && chown vayl:vayl /tmp/vayl /opt/pyupdates

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# TIKTOK_COOKIEFILE, X_COOKIEFILE, INSTAGRAM_COOKIEFILE y VAYL_COOKIEFILE
# son opcionales. No copies cookies dentro de la imagen: móntalas al arrancar.
EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["sh", "-c", "exec gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w ${WEB_CONCURRENCY:-1} -b 0.0.0.0:${PORT:-8000} --timeout ${GUNICORN_TIMEOUT:-300} --graceful-timeout 30 --access-logfile -"]
