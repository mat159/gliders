FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data WATCH_DIR=/watch
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY VERSION ./VERSION
RUN mkdir -p /data /watch && chmod 777 /data /watch
EXPOSE 8000
# Lekki test: samo gniazdo zamiast urllib, którego import za każdym razem kompilował od nowa
# moduły biblioteki standardowej (ok. 1,6 s procesora co 30 s na małym serwerze).
HEALTHCHECK --interval=120s --timeout=5s --start-period=15s \
  CMD ["python", "-S", "-E", "-c", "import _socket as s; c=s.socket(); c.settimeout(3); c.connect(('127.0.0.1',8000)); c.send(b'GET /healthz HTTP/1.0\\r\\n\\r\\n'); assert b' 200 ' in c.recv(64)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
