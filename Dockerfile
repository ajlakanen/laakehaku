# Lääkehaku web-sovelluksena. Vaiheet: base (riippuvuudet + koodi) → test (ajaa testit) → runner.
#   docker build --target test .      # testit
#   docker build --target runner .    # tuotantokuva (deploy/compose.yaml tekee tämän)
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY laakehaku.py web.py ./
COPY templates ./templates
COPY static ./static

FROM base AS test
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
RUN python -m pytest -q

FROM base AS runner
RUN useradd --system --uid 1000 --no-create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "16", "--timeout", "150", "--access-logfile", "-", "web:app"]
