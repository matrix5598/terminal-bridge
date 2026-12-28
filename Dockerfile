FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m bridge
COPY relay.py version.py ./
USER bridge
# Cloud Run needs 0.0.0.0 inside the container; TLS is terminated by Cloud Run
ENV HOST=0.0.0.0 PORT=8080 PYTHONUNBUFFERED=1
CMD ["python", "relay.py"]
