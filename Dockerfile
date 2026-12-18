FROM python:3.11-slim
WORKDIR /app
COPY nas_agent.py dashboard.html /app/
RUN pip install --no-cache-dir fastapi uvicorn psutil
EXPOSE 9595
ENV NAS_AGENT_PORT=9595
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9595/health', timeout=4)"
CMD ["python", "/app/nas_agent.py"]
