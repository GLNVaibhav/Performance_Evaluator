FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --only-upgrade --no-install-recommends libssl3t64 openssl openssl-provider-legacy libzstd1 \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir pip==26.3
COPY requirements-local.lock.txt /tmp/requirements-local.lock.txt
COPY demo-api/requirements-runtime.txt /tmp/requirements-runtime.txt
RUN python -m pip install --no-cache-dir \
      --constraint /tmp/requirements-local.lock.txt \
      --requirement /tmp/requirements-runtime.txt \
    && python -m pip uninstall --yes setuptools \
    && rm -f /usr/local/lib/python3.12/ensurepip/_bundled/*.whl \
    && python -m pip check \
    && python -m pip uninstall --yes pip
COPY demo-api/app ./app
RUN groupadd --gid 10002 demo \
    && useradd --uid 10002 --gid 10002 --home-dir /home/demo --create-home --shell /usr/sbin/nologin demo \
    && chown -R 10002:10002 /app /home/demo
USER 10002:10002
EXPOSE 8080
HEALTHCHECK --interval=5s --timeout=2s --start-period=10s --retries=10 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=1).read()"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-proxy-headers", "--timeout-graceful-shutdown", "5"]
