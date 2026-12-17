# Live Minutes server - CPU image (linux/amd64 and linux/arm64).
# Build from the repository root:
#   docker build -f deploy/Dockerfile -t live-minutes:0.1.0 .
#   docker buildx build --platform linux/amd64,linux/arm64 -f deploy/Dockerfile -t <registry>/live-minutes:0.1.0 --push .
FROM python:3.12-slim-bookworm

# WeasyPrint (PDF) needs Pango; Noto fonts cover Latin, Arabic and most other scripts.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      fonts-noto-core fonts-noto-ui-core fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/live-minutes
COPY server/pyproject.toml ./
COPY server/live_minutes ./live_minutes
RUN pip install --no-cache-dir ".[whisper,pdf]"

RUN useradd --system --uid 10001 --home-dir /data lm \
 && mkdir -p /data /models && chown lm:lm /data /models
USER lm
ENV LM_CONFIG=/etc/live-minutes/config.yaml \
    HF_HOME=/models/hf \
    PYTHONUNBUFFERED=1
VOLUME ["/data", "/models"]
EXPOSE 8125
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8125/health', timeout=4).status == 200 else 1)"
CMD ["live-minutes", "--host", "0.0.0.0", "--port", "8125"]
