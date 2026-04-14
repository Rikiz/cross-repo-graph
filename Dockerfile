FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config/ ./config/
COPY src/ ./src/
COPY tests/ ./tests/

ENV PYTHONPATH=/app

RUN python -c "from src.cli.main import cli; print('CLI ready')"

ENTRYPOINT ["python", "-m", "src.cli.main"]
CMD ["--help"]
