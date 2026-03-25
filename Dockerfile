FROM python:3.11-slim

WORKDIR /app

# Install system deps for tree-sitter compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY tools/ ./tools/
COPY AGENTS.md .

# Cloud Run webhook server for Oracle indexing
CMD ["uvicorn", "tools.oracle.server:app", "--host", "0.0.0.0", "--port", "8080"]
