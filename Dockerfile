FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NEXUS_DATA_DIR=/data NEXUS_STATIC_DIR=/opt/nexus/web/dist
WORKDIR /opt/nexus
COPY server/requirements*.txt ./server/
RUN python -m pip install --no-cache-dir --only-binary=:all: -r server/requirements.txt \
    && python -m pip check \
    && mkdir -p /data \
    && chown 10001:10001 /data && chmod 700 /data
COPY server/ ./server/
COPY web/dist/ ./web/dist/
USER 10001:10001
EXPOSE 8731
HEALTHCHECK --interval=18s --timeout=5s --start-period=15s --retries=3 CMD python -c "from urllib.request import urlopen;urlopen('http://127.0.0.1:8731/api/health', timeout=4)"
CMD ["python","-m","uvicorn","server.main:app","--host","0.0.0.0","--port","8731","--workers","1","--no-proxy-headers","--no-server-header","--no-access-log"]
