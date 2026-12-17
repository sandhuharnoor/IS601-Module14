FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* && useradd --create-home api
COPY requirements-runtime.txt .
RUN python -m pip install --upgrade pip && python -m pip install -r requirements-runtime.txt && python -m pip check

FROM base AS tests
COPY requirements.txt .
RUN python -m pip install -r requirements.txt && python -m playwright install --with-deps chromium
COPY app ./app
COPY static ./static
COPY templates ./templates
COPY tests ./tests
COPY pytest.ini .
CMD ["python","-m","pytest","--run-slow","-v","--cov-fail-under=100"]

FROM base AS runtime
RUN python -m pip uninstall -y pip
COPY app ./app
COPY static ./static
COPY templates ./templates
USER api
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
