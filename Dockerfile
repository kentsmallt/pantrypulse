FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml requirements.txt ./
COPY sql/ ./sql/
COPY pantrypulse/ ./pantrypulse/
COPY scripts/ ./scripts/

ENV PANTRYPULSE_HOST=0.0.0.0
ENV PANTRYPULSE_PORT=8080
ENV PANTRYPULSE_DATA_DIR=/app/data

EXPOSE 8080

CMD ["python3", "-m", "pantrypulse.server"]
