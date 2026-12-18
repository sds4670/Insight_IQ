FROM python:3.12-slim

WORKDIR /app

# libgomp1 is required at runtime by faiss / scikit-learn / torch CPU wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Load the embedding model from the read-only mounted folder; never go online.
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    INSIGHTIQ_MODEL_DIR=/app/models

COPY app ./app

EXPOSE 8000
# Shell form so $PORT (set by Render/Railway at runtime) expands; falls back to 8000
# for docker-compose and local `docker run`, where no PORT is set.
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
