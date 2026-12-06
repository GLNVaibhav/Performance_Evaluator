# syntax=docker/dockerfile:1.7
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS k6-fetch
ARG TARGETARCH
ARG K6_VERSION=2.4.0
RUN set -eux; \
    case "$TARGETARCH" in \
      amd64) checksum=5a5ecf23529ccf93135bc7e5b0c1cd5126ecf5f2672e22eed1556a0ab74abb87 ;; \
      arm64) checksum=7bb415f59d81ad649a86f6da6b3e1bd2e4e64e84909deef13e9bca70608abccb ;; \
      *) echo "Unsupported k6 architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    python -c 'import hashlib,os,sys,tarfile,urllib.request; p="/tmp/k6.tar.gz"; urllib.request.urlretrieve(sys.argv[1], p); got=hashlib.sha256(open(p,"rb").read()).hexdigest(); expected=sys.argv[2]; print("k6 archive sha256:",got); sys.exit(0 if got == expected else 1)' \
      "https://github.com/grafana/k6/releases/download/v${K6_VERSION}/k6-v${K6_VERSION}-linux-${TARGETARCH}.tar.gz" "$checksum"; \
    python -c 'import os,sys,tarfile; t=tarfile.open("/tmp/k6.tar.gz","r:gz"); m=next(m for m in t.getmembers() if m.name.endswith("/k6") and m.isfile()); src=t.extractfile(m); dst=open("/usr/local/bin/k6","wb"); dst.write(src.read()); dst.close(); os.chmod("/usr/local/bin/k6",0o755)'; \
    /usr/local/bin/k6 version | grep -F "v${K6_VERSION}"

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --only-upgrade --no-install-recommends libssl3t64 openssl openssl-provider-legacy libzstd1 \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir pip==26.3
COPY requirements-local.lock.txt /tmp/requirements-local.lock.txt
COPY backend/requirements-runtime.txt /tmp/requirements-runtime.txt
RUN python -m pip install --no-cache-dir \
      --constraint /tmp/requirements-local.lock.txt \
      --requirement /tmp/requirements-runtime.txt \
    && python -m pip uninstall --yes setuptools \
    && rm -f /usr/local/lib/python3.12/ensurepip/_bundled/*.whl \
    && python -m pip check \
    && python -m pip uninstall --yes pip
COPY --from=k6-fetch /usr/local/bin/k6 /usr/local/bin/k6
COPY backend/app ./app
COPY backend/demo_plans ./demo_plans
COPY backend/scripts ./scripts
RUN groupadd --gid 10001 evaluator \
    && useradd --uid 10001 --gid 10001 --home-dir /home/evaluator --create-home --shell /usr/sbin/nologin evaluator \
    && mkdir -p /data /artifacts /backups /restore /home/evaluator/.cache \
    && chown -R 10001:10001 /data /artifacts /backups /restore /home/evaluator
ENV HOME=/home/evaluator \
    K6_BINARY=/usr/local/bin/k6 \
    DATABASE_URL=sqlite:////data/performance-evaluator.sqlite3 \
    ARTIFACTS_DIR=/artifacts
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2).read()"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers", "--timeout-graceful-shutdown", "35"]
