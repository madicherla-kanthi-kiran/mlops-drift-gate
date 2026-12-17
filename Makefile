PY ?= python3

test:
	$(PY) -m pytest tests -q

bench:
	$(PY) scripts/benchmark.py

demo:
	$(PY) -m driftgate evaluate --reference examples/reference.csv \
		--current examples/current.csv --name churn --version 1.1.0 \
		--metric accuracy=0.931 --min-metric accuracy=0.90

serve:
	$(PY) -m driftgate serve --port 8080

clean:
	rm -rf .pytest_cache driftgate/__pycache__ tests/__pycache__
