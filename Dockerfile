FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir aiohttp==3.* && useradd -m bridge
COPY relay.py .
USER bridge
ENV HOST=0.0.0.0 PORT=8080
CMD ["python", "relay.py"]
