FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RTFS_CACHE_URL=redis://redis:6379/0

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Every dependency, the build backend included, is locked with hashes: `make docker-lock`.
COPY requirements-docker.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-docker.txt

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps --no-build-isolation -w /tmp/dist . \
    && pip install --no-cache-dir --no-deps /tmp/dist/*.whl \
    && rm -r /tmp/dist

EXPOSE 8000

CMD ["rtfs", "serve", "--host", "0.0.0.0", "--port", "8000"]
