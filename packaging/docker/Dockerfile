# SIGNMASTER server image: dashboard, player and API in one container.
# Build from the repository root:  docker build -f packaging/docker/Dockerfile -t signmaster .
# The web and player bundles are plain JavaScript, so build them once on the native platform.
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY player/package.json player/package-lock.json* player/
COPY web/package.json web/package-lock.json* web/
RUN cd player && npm ci --no-audit --no-fund && cd ../web && npm ci --no-audit --no-fund
COPY player player
COPY web web
COPY tools/build_fonts.mjs tools/build_fonts.mjs
COPY server/signmaster/__init__.py server/signmaster/__init__.py
RUN mkdir -p server/signmaster/static && cd player && node build.mjs && cd ../web && npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SIGNMASTER_IN_DOCKER=1 \
    SIGNMASTER_DATA_DIR=/data SIGNMASTER_PORT=8080
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg poppler-utils tini \
       libreoffice-impress fonts-dejavu-core fonts-liberation2 fonts-crosextra-carlito fonts-crosextra-caladea \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /data signmaster
WORKDIR /app
COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt paho-mqtt psycopg[binary]
COPY server/ /app/
COPY --from=frontend /src/server/signmaster/static /app/signmaster/static
RUN pip install --no-cache-dir --no-deps . && mkdir -p /data && chown signmaster /data
USER signmaster
VOLUME ["/data"]
EXPOSE 8080 8089/udp
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=4).status==200 else 1)"
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["signmaster", "run"]
