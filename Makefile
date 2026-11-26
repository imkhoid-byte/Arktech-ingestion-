.PHONY: install test lint demo serve docker samples

install:
	pip install -e ".[dev]"

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

samples:
	python scripts/make_samples.py

demo:
	rm -f data/arktech.db*
	arktech ingest samples/customer_drop --report data/report.json
	arktech search "temperature excursion credit"

serve:
	arktech serve

docker:
	docker build -t arktech-ingest . && docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY arktech-ingest
