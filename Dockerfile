FROM python:3.14-slim AS packages
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CORTEX_MODE=production CORTEX_DB=/data/cortex.sqlite
COPY requirements.txt .
COPY deploy/wheels/ wheels/
RUN pip install --no-index --find-links=wheels --prefix=/install -r requirements.txt
FROM python:3.14-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CORTEX_MODE=production CORTEX_DB=/data/cortex.sqlite
COPY --from=packages /install/ /usr/local/
RUN mkdir /data /snapshots && chown 10001:10001 /data /snapshots && chmod 700 /data /snapshots
COPY setup_model.py .
COPY models/ models/
RUN python setup_model.py
COPY cortex/ cortex/
USER 10001:10001
HEALTHCHECK --interval=20s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/health',timeout=3)"
CMD ["python","-m","uvicorn","cortex.api:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers","--limit-concurrency","48"]
