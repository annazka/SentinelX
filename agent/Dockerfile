FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sentinelx_agent ./sentinelx_agent
RUN mkdir -p /state && chown 10002:10002 /state
USER 10002:10002
CMD ["python", "-m", "sentinelx_agent.main"]

