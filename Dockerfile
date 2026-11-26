FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY arktech_ingest ./arktech_ingest
RUN pip install .

COPY samples ./samples
RUN useradd --create-home app && mkdir -p data && chown app data
USER app

ENV ARKTECH_DB=/app/data/arktech.db
EXPOSE 8000

# Ingest the bundled sample drop, then serve the API. Mount your own files over
# /app/samples/customer_drop (and pass ANTHROPIC_API_KEY) to run on real data.
CMD ["sh", "-c", "arktech --db $ARKTECH_DB ingest samples/customer_drop && arktech --db $ARKTECH_DB serve --host 0.0.0.0 --port 8000"]
