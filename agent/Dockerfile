# AgentCore Runtime container for the agent. Build from the REPO ROOT so shared/ is in context:
#   docker buildx build --platform linux/arm64 -f agent/Dockerfile -t ppb-agent .
# AgentCore Runtime runs linux/arm64 images; CDK sets the platform when it builds the asset.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY agent/requirements.txt agent/requirements.txt
RUN pip install --no-cache-dir -r agent/requirements.txt

COPY shared/ shared/
COPY agent/ agent/

EXPOSE 8080
CMD ["python", "-m", "agent.app"]
